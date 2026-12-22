"""Mutation sweep: prove each conformance fixture can actually fail.

Not a test — a tool, run by hand and recorded in the changelog. Run it with
`python tests/sabotage.py` from the repository root.

## Why

All 17 fixtures passed on their first run, because the suite and the
implementation were written together. A check never observed to fail is
indistinguishable from one that cannot fail, and writing both halves at once is
the single easiest way to produce a suite that asserts only what the code
already happens to do.

So each mutation below breaks ONE clause of the contract, in the way a plausible
implementation would break it, and the sweep asserts the suite notices. A
mutation that leaves the suite green is a gap in the suite, not a victory.
"""

from __future__ import annotations

import pathlib
import subprocess
import sys

SRC = pathlib.Path(__file__).resolve().parent.parent / "src" / "fancy_inertia_server"

#: (file, find, replace, why this is a plausible mistake)
MUTATIONS = [
    (
        "middleware.py",
        'if self.config.stale_response == "location":',
        "if True:",
        "bare is ignored, so a stale version cannot be told from a redirect",
    ),
    (
        "middleware.py",
        'if self.config.stale_response == "location":',
        "if False:",
        "a stale version has no location, so every link opens an error dialog",
    ),
    (
        "middleware.py",
        "            send = _see_other(send)",
        "            pass",
        "a 302 after a DELETE is followed with a DELETE",
    ),
    (
        "inertia.py",
        "        if _covers(except_, path) or not (asked or _leads_to(only, path)):\n"
        "            continue",
        "        if _covers(except_, path):\n            continue\n"
        "        if not (asked or _leads_to(only, path)):\n            raise KeyError(path)",
        "a partial reload that names other props raises, which 500s the app-update ping",
    ),
    (
        "inertia.py",
        "asked = not only or _covers(only, path)",
        "asked = _covers(only, path)",
        "except without only gives nothing",
    ),
    (
        "inertia.py",
        "(not asked or _leads_to(except_, path))",
        "False",
        "a nested path sends its whole parent",
    ),
    (
        "inertia.py",
        'path.startswith(f"{name}.")',
        "path.startswith(name)",
        "only=auth also sends author",
    ),
    (
        "inertia.py",
        "if not self.is_inertia or self.header",
        "if self.header",
        "a plain request can get an HTML page with props missing",
    ),
    (
        "middleware.py",
        "if self._is_stale(inertia, scope):",
        "if False and self._is_stale(inertia, scope):",
        "version check never runs, so a stale client is never told to reload",
    ),
    (
        "inertia.py",
        "            if value:\n                flat[field_name] = str(value[0])",
        "            flat[field_name] = value  # type: ignore[assignment]",
        "errors left as a list -- renders [object Array] into <Input error>",
    ),
    (
        "inertia.py",
        'make_response(409, b"", {"x-inertia-location": target, "vary": "X-Inertia"})',
        'make_response(409, b"", {"vary": "X-Inertia"})',
        "external redirect loses its Location header",
    ),
    (
        "inertia.py",
        'make_response(409, b"", {"x-inertia-location": target, "vary": "X-Inertia"})',
        'make_response(409, b"", {"x-inertia-location": target})',
        "location() without Vary",
    ),
    (
        "inertia.py",
        'make_response(status, b"", {"location": target, "vary": "X-Inertia"})',
        'make_response(status, b"", {"location": target})',
        "back() without Vary",
    ),
    (
        "inertia.py",
        'self.header("x-inertia-partial-component") != component',
        "False",
        "partial reload not scoped to its component, so navigating returns a partial page",
    ),
    (
        "inertia.py",
        "{bag: errors} if bag else errors",
        "errors",
        "the error bag is ignored",
    ),
    (
        "inertia.py",
        "        if not component:\n            raise",
        "        if component is None and False:\n            raise",
        "errors go to a page without a component",
    ),
    (
        "inertia.py",
        'if "NaN" in text or "Infinity" in text:',
        "if False:",
        "NaN is sent as it is, which no browser can parse",
    ),
    (
        "inertia.py",
        '.replace("<", ',
        '.replace("\\0", ',
        "a prop can close the script the page object is in",
    ),
    (
        "url.py",
        "ord(character) < 0x20 or",
        "False or",
        "a line break in a redirect target starts a new header",
    ),
    (
        "url.py",
        "if scheme and scheme[1].lower() in NOT_A_PLACE:",
        "if scheme and scheme[1] in NOT_A_PLACE:",
        "JavaScript: in capitals is accepted",
    ),
    (
        "url.py",
        "if (page.hostname, page.port or default) != (here.hostname, here.port or default):",
        "if False:",
        "back() takes the path of a referer on another host",
    ),
    (
        "url.py",
        'if text.startswith("//"):',
        "if False:",
        "a path of two slashes is a redirect to another host",
    ),
    (
        "url.py",
        '_VISIBLE.replace("\\\\", "").replace("#", "")',
        '_VISIBLE.replace("#", "")',
        "a path of slash and backslash is a redirect to another host",
    ),
    (
        "url.py",
        'if not raw or unquote(raw.decode("latin-1")) != path:',
        "if True:",
        "raw_path is not used, so an encoded slash is lost",
    ),
    (
        "vite.py",
        'for imported in chunk.get("imports", []):',
        "for imported in []:",
        "CSS of imported chunks is missing",
    ),
    (
        "middleware.py",
        'if scope.get("method", "GET").upper() not in VERSION_CHECKED_METHODS:',
        "if False:",
        "version-gates POST too, so a stale tab cannot submit anything",
    ),
]


def run_suite() -> bool:
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--no-header"],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def main() -> int:
    if not run_suite():
        print("BASELINE IS RED -- fix the suite before sabotaging it.")
        return 1

    print(f"baseline green. applying {len(MUTATIONS)} mutations.\n")

    survived = []

    for filename, find, replace, why in MUTATIONS:
        path = SRC / filename
        original = path.read_text(encoding="utf-8")

        if find not in original:
            print(f"  SKIP  {filename}: anchor not found -- mutation is stale")
            survived.append(f"{why} (anchor missing)")
            continue

        path.write_text(original.replace(find, replace, 1), encoding="utf-8", newline="\n")
        try:
            caught = not run_suite()
        finally:
            path.write_text(original, encoding="utf-8", newline="\n")

        print(f"  {'CAUGHT' if caught else 'SURVIVED'}  {why}")
        if not caught:
            survived.append(why)

    print()
    if survived:
        print(f"{len(survived)} mutation(s) SURVIVED -- the suite does not cover these:")
        for why in survived:
            print(f"  - {why}")
        return 1

    print(f"all {len(MUTATIONS)} mutations caught.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

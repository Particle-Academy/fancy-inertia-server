"""Every URL this package puts in a header or a page object goes through here."""

from __future__ import annotations

import re
from urllib.parse import quote, unquote, urlsplit

from .asgi_types import Scope

#: Schemes that run or show the target itself instead of going to a site.
NOT_A_PLACE = frozenset({"javascript", "data", "vbscript"})

_VISIBLE = "".join(map(chr, range(0x21, 0x7F)))
# `quote` leaves these alone. A browser reads a backslash as a slash, so a path
# that starts with one could name another host.
_PATH_SAFE = _VISIBLE.replace("\\", "").replace("#", "").replace("?", "")
_QUERY_SAFE = _VISIBLE.replace("#", "")

_DEFAULT_PORTS = {"http": 80, "https": 443}


def _local(path: bytes, query: bytes) -> str:
    """An encoded path and query as a URL that always stays on this site."""
    text = quote(path, safe=_PATH_SAFE)
    if not text.startswith("/"):
        text = f"/{text}"
    if text.startswith("//"):
        # Would be read as a host (`//evil.example`). A browser drops the `/.` again.
        text = f"/.{text}"
    return f"{text}?{quote(query, safe=_QUERY_SAFE)}" if query else text


def request_url(scope: Scope) -> str:
    """The path and query of this request, encoded as the client sent them."""
    path: str = scope.get("path") or "/"
    raw: bytes = (scope.get("raw_path") or b"").split(b"?", 1)[0]

    # `path` is percent-decoded, so `/a%3Fb` cannot be told from `/a?b` there.
    # `raw_path` is optional, and wrong once something has rewritten `path`.
    if not raw or unquote(raw.decode("latin-1")) != path:
        raw = quote(path, errors="replace").encode()

    return _local(raw, scope.get("query_string", b""))


def redirect_target(target: object) -> str:
    """A redirect target that is safe in a header.

    Raises on a control character (a line break would start a new header) and on
    `javascript:`, `data:` and `vbscript:`, because the client assigns the target
    to `window.location.href`. It does NOT check which site the target is on.
    """
    text = str(target)
    if any(ord(character) < 0x20 or ord(character) == 0x7F for character in text):
        raise ValueError("A redirect target cannot contain a control character.")

    text = text.strip(" ")
    scheme = re.match(r"([a-z][a-z0-9+.-]*):", text, re.IGNORECASE)
    if scheme and scheme[1].lower() in NOT_A_PLACE:
        raise ValueError(f'A redirect cannot go to a "{scheme[1].lower()}:" URL.')

    # A header holds ASCII only.
    return quote(text, safe=_VISIBLE, errors="replace")


def referer_path(referer: str | None, host: str) -> str | None:
    """The page the visitor came from, or None when it is missing or on another host.

    Only the path is returned, so whatever this accepts cannot leave the site. The
    scheme is not compared: behind a proxy that ends TLS, this server sees `http`.
    """
    if not referer:
        return None

    try:
        page = urlsplit(referer)
        if page.scheme or page.netloc:
            if page.scheme not in _DEFAULT_PORTS:
                return None
            here = urlsplit(f"//{host}")
            default = _DEFAULT_PORTS[page.scheme]
            if (page.hostname, page.port or default) != (here.hostname, here.port or default):
                return None
        elif not page.path.startswith("/"):
            return None
    except ValueError:
        return None

    # A header value arrives as latin-1.
    return _local(page.path.encode("latin-1"), page.query.encode("latin-1"))

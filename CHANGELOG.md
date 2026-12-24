# Changelog

All notable changes to `fancy-inertia-server` are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

> **Pre-1.0: breaking changes land in MINOR releases.** `0.x` is not a promise
> the version number can keep, so read this file before upgrading a minor.

## [Unreleased]

### Changed

- **Docs:** the README and `AGENTS.md` say this package is on the Fancy MCP catalog
  server, which it now is, and no longer say it is missing from PyPI. No code
  changed; nothing to do.

## [0.3.0] - 2026-12-22

### Security

- **BREAKING: `location()` refuses an unsafe target.** A line break in the target
  could add headers to the response, and a `javascript:` URL ran in the visitor's
  page. A target with a control character, and a `javascript:`, `data:` or
  `vbscript:` URL, now raises `ValueError`. Characters a header cannot hold are
  percent-encoded. **What to do:** nothing for normal URLs. If the target comes
  from a visitor, catch `ValueError`, and still check the host yourself:
  `location()` may go to any site.
- **BREAKING: `back()` stays on this site.** It redirected to whatever host the
  `Referer` header named. It now sends only the referer's path, and only when the
  referer's host and port are those of the `Host` header; otherwise it goes to
  `fallback` (new argument, default `/`). **What to do:** nothing, unless a proxy
  in front of your app changes the `Host` header. Then every `back()` goes to
  `fallback`: make the proxy pass the original host on.
- **Partial-reload headers are ignored on a request that is not an Inertia
  request.** They could produce an HTML page with props missing, and a cache could
  give that page to everyone. Nothing to do.
- **`root_template()` escapes `title`.** A title with markup in it could add tags to
  the page. **What to do:** pass plain text. If you escaped it yourself, stop, or
  it shows `&amp;`.
- **`location()` and `back()` send `Vary: X-Inertia`**, so a cache cannot give the
  answer for an Inertia request to a normal one. Nothing to do.

### Changed

- **BREAKING: an old asset version is answered with a `409` that has
  `X-Inertia-Location` and `X-Inertia-Version`**, as Inertia documents. The client
  then loads the page again. Without the location it raises an HTTP exception, so
  after a deploy every link opened an error dialog. fancy-inertia's `useAppUpdate`
  works as before: it only looks at the status. **What to do:** nothing, unless
  your own code handles the bare `409`. Then set
  `InertiaConfig(stale_response="bare")`.
- **BREAKING: `back(errors)` for an Inertia request needs the page the form is
  on.** The request does not name it, so the answer was a page with the component
  `""`, which no client can show. **What to do:** pass
  `back(errors, component="Users/Create", props={...})` with the props that page
  needs, because the client replaces the ones it has. Without `component` it
  raises `ValueError`, except for a form sent as a partial reload, which does name
  its component. Shared props are now in the answer too.
- **BREAKING: `back()` without errors redirects an Inertia request (`303`)**
  instead of answering with that same empty page. Nothing to do.
- **BREAKING: the default `root_template()` puts the page object in two places**: in
  the `data-page` attribute, which Inertia 1 and 2 read, and in
  `<script data-page="app" type="application/json">`, the only place Inertia 3
  reads. **What to do:** nothing to keep working. To send the props once, pass
  `page_object="script"` (Inertia 3) or `page_object="attribute"` (1 and 2). If a
  Content Security Policy or a test of yours counts `<script>` elements, there is
  one more; it holds data and does not run.
- **BREAKING: the text a `root_template` receives uses JSON escapes** (`\u003c`)
  where it used HTML entities (`&lt;`), so the same text works in a single-quoted
  attribute and inside a `<script>`. **What to do:** nothing if you print it in a
  single-quoted attribute. If you unescape HTML entities first, stop doing that.

- **CI: the lab-certificate gate verifies against the lab's rotated key list.**
  The lab's first signing key is retired: certificates it already issued still
  verify, and nothing new it signs ever can. Consumers do nothing.

- **Releases need a lab-run certificate.** `publish.yml` gains a read-only
  `lab-certificate` job that every publishing job needs: a tag is published only
  when the fancy-labs lab has certified that exact version and commit. Consumers
  do nothing; this changes how releases are cut, not what the package does.

- **The Starlette response branch is now covered by the conformance suite**, not
  by a stub and a hand-check. Starlette joins the `test` dependency group (test
  only -- `dependencies` stays empty, and the `no-dependencies` CI job proves
  it), so every fixture runs against a real `starlette.responses.Response` as
  well as against the raw ASGI fallback. The known gap recorded in 0.1.0 is
  closed.
- **Docs:** `AGENTS.md` is now the guide to using this package (install, how to find it on the Fancy MCP catalog server once it is listed, API essentials, traps). The contributor notes it held moved to `CONTRIBUTING.md`, and `CLAUDE.md` is now a symlink to it. The README points to the MCP server and to `AGENTS.md`. No code changed; nothing to do.
- CI: re-pin org third-party allowlist to 2614224

### Fixed

- **`X-Inertia-Partial-Except` works on its own.** It was ignored without
  `X-Inertia-Partial-Data`, so the visitor got the props they asked to be spared.
- **Partial reloads understand paths** such as `auth.user`, in both headers. They
  gave nothing before. The rules are those of inertia-laravel.
- **Partial data without a component name gets the whole page.** It was treated as
  a partial reload.
- **`back(errors)` puts errors in the error bag** the form asked for
  (`X-Inertia-Error-Bag`).
- **`page.url` is the address the client asked for.** `/files/a%3Fb` became
  `/files/a?b`, which is another page. The URL is now percent-encoded: if you
  compare `page.url` with text that has non-ASCII characters, encode that text.
- **A query with a byte that is not UTF-8 no longer raises.** The byte is
  percent-encoded.
- **A `302` after an Inertia `PUT`, `PATCH` or `DELETE` is sent as `303`**, also
  when your framework makes the redirect. A browser repeats the method after a
  `302`, so it sent the `DELETE` again to the page it was redirected to.
- **`asset_tags()` links the CSS of the chunks the entry imports.** Styles used by
  a shared chunk were missing.
- **`NaN` and infinite numbers in props are sent as `null`**, as `JSON.stringify`
  does. They made the page invalid JSON.
- **Docs:** the README and `AGENTS.md` said that a `409` with `X-Inertia-Location`
  for an old version stops the update banner. It does not: `useAppUpdate` looks
  only at the status.
- **Docs:** the README and CONTRIBUTING heading "What 0.1.0 does not do" is now
  "What it does not do" (the package is at 0.2.0 and the list still holds), and
  the `tests/test_response_branch.py` docstring no longer calls the
  real-Starlette run an open item: Starlette is in the `test` group and the
  conformance suite runs against it. The FastAPI example in `AGENTS.md` gains
  the second blank line before `@app.get`, which `ruff format --check` (it
  formats Python blocks in Markdown) was failing CI on. No code changed;
  nothing to do.
- `test_falls_back_to_raw_asgi_when_starlette_is_absent` was asserting nothing.
  It stubbed `sys.modules["starlette"]` but not `sys.modules["starlette.responses"]`,
  and the import path is `from starlette.responses import Response` -- so it
  passed only because Starlette was absent from the environment. It was
  measuring the machine, not the code, and installing Starlette is what exposed it.

## [0.2.0] - 2026-10-05

Both items reported by the YouGene estate within a day of integrating 0.1.0 —
the first consumer finding, in an afternoon, two things the conformance fixtures
had no opinion about because they are about HTML rather than the Inertia
protocol.

### Added

- **React Fast Refresh preamble in dev mode**, on by default via
  `asset_tags(react_refresh=True)`. `@vitejs/plugin-react` installs a global it
  then requires, and without it throws *"@vitejs/plugin-react can't detect
  preamble"* from inside a component — an error that names React rather than the
  missing script tag. Transcribed from Laravel's
  `Illuminate\Foundation\Vite::reactRefresh()` so it matches the reference
  implementation rather than a recollection of it, and emitted **before** the
  entry module, because a global installed after the components that look for it
  is the same as no global.

  Default is on because the two failures are not symmetrical: omitting it breaks
  every component for a React consumer, while emitting it for a non-React one
  costs a single 404 on `/@react-refresh` in development. Pass
  `react_refresh=False` for a Vue/Svelte client or a React setup not using
  `@vitejs/plugin-react`.

- **Same-origin dev server**: `asset_tags(dev_server="/")`, for setups where
  Vite proxies pages to the backend.

### Fixed

- **Dev-server URLs no longer double the slash.** `dev_server="/"` produced
  `//@vite/client`, which a browser reads as a PROTOCOL-RELATIVE url
  (`http://@vite/client`) and so leaves the origin entirely — failing as a DNS
  error rather than a 404, a long way from where the mistake was made. A
  trailing slash on an absolute `dev_server` and a leading slash on `entry` are
  both tolerated now too; Vite config and Python config disagree about those
  constantly.

## [0.1.0] - 2026-10-05

First release. ASGI middleware speaking the Inertia **server** protocol, so a
Starlette or FastAPI backend can run `@particle-academy/fancy-inertia` — the
client half — unchanged.

### Added

- `InertiaMiddleware` + `InertiaConfig`, and `inertia(request)` for the
  per-request helper. Works from a Starlette/FastAPI `Request` or a bare ASGI
  scope.
- `render()` — the page object as first-byte HTML (`data-page`) or as
  `X-Inertia` JSON, chosen by the request.
- **Partial reloads**, scoped to the requesting component, including
  `X-Inertia-Partial-Except`.
- **Asset versioning + a bare `409`**, which is what `useAppUpdate` needs. The
  check runs in the middleware, *before* the route handler, so a stale-version
  ping costs nothing.
- `location()` — external redirect as `409` **with** `X-Inertia-Location`.
- `back()` + `flatten_errors()` — `props.errors` as a flat
  `Record<str, str>`, dotted keys intact.
- Shared props, app-wide via `InertiaConfig(share=…)` and per-request via
  `inertia(request).share(…)`. Page props win over both.
- `vite.manifest_version()`, `vite.asset_tags()`, `vite.root_template()` —
  asset version from the manifest, script tags from the dev server or the
  manifest.
- **Zero runtime dependencies.** Starlette is a soft import used only to hand
  FastAPI a type it recognises.

### Conformance

`tests/test_conformance.py` is fixtures **A1–A7** of the kit's language-agnostic
Inertia server contract (`.ai/plans/polyglot/specs/fancy-inertia.md` §7),
transcribed one test per fixture. That contract was derived by reading the
`@inertiajs/core` client source rather than the Inertia docs.

All 17 fixtures passed on their first run, because the suite and the
implementation were written together — which is the easiest way to produce a
suite that asserts only what the code already happens to do. So
`tests/sabotage.py` breaks one clause of the contract at a time, in the way a
plausible implementation would break it, and checks the suite notices.
**8 of 8 mutations caught**, including the two the spec names as the likely
silent failures: a stale version answered with `X-Inertia-Location`, and an
unknown partial key raising instead of resolving to nothing.

### Known gaps, stated rather than discovered

- **The Starlette branch of `make_response` is covered by a stub, not by
  Starlette.** It is not installed here, so the conformance suite exercised the
  raw-ASGI branch only — the branch a FastAPI consumer will *never* use. The
  stub asserts the branching contract and the call shape; it cannot prove
  Starlette behaves as documented. Running the suite against real
  Starlette/FastAPI needs a test-dependency approval and is the first thing to
  do when one is given.

  **Verified once by hand against real Starlette 1.7.0**: A1/A2/A3/A5 driven
  through a genuine Starlette app, confirming the response is a real
  `starlette.responses.Response` and that `content-length` is not duplicated.
  The branch is known to work; what is missing is automated cover that would
  catch it breaking later.
- **No SSR**, no Inertia v3 props (`deferredProps`, `mergeProps`,
  `encryptHistory`, `clearHistory`), no Django/WSGI, no server-rendered SEO
  baseline. Pin `@inertiajs/react` to `^2`.
- Not on PyPI. Install from git until a pending publisher is configured.

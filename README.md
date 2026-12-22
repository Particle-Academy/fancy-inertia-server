# fancy-inertia-server

ASGI middleware speaking the **Inertia server protocol**, so a Starlette or
FastAPI backend can run [`@particle-academy/fancy-inertia`](https://www.npmjs.com/package/@particle-academy/fancy-inertia)
— or any Inertia React client — unchanged.

`fancy-inertia` is the **client half only**. Laravel has `inertia-laravel`;
Python had nothing, which left the kit's own Python start guide pointing at an
adapter that did not exist. This is that adapter.

**Zero runtime dependencies.** ASGI is a protocol of three dicts, so none are
needed. Starlette is imported *softly*, only to hand FastAPI a response type it
recognises — see `response.py`. Nothing here makes a network call or emits
telemetry.

```bash
pip install fancy-inertia-server
```

Not on PyPI yet. Until it is:

```bash
pip install git+https://github.com/Particle-Academy/fancy-inertia-server@main
```

<!-- fancy-agents-note:start -->
> **For agents.** This package is not listed on the Fancy MCP catalog server
> yet. The server, `https://ui.particle.academy/mcp` (streamable HTTP, no API key; MCP id
> `fancy-ui`), lists the released Fancy packages with install commands and
> docs. How an agent installs and uses this package is in [AGENTS.md](https://github.com/Particle-Academy/fancy-inertia-server/blob/main/AGENTS.md).
<!-- fancy-agents-note:end -->

## Quick start

```python
from fastapi import FastAPI, Request
from fancy_inertia_server import InertiaConfig, InertiaMiddleware, inertia
from fancy_inertia_server.vite import asset_tags, manifest_version, root_template

DEBUG = True

assets = asset_tags(
    entry="resources/js/app.tsx",
    dev_server="http://localhost:5173" if DEBUG else None,
)

app = FastAPI()
app.add_middleware(
    InertiaMiddleware,
    config=InertiaConfig(
        version=manifest_version("public/build/manifest.json"),
        root_template=root_template(assets=assets, title="My app"),
    ),
)


@app.get("/users/{user_id}")
async def show_user(request: Request, user_id: int):
    return inertia(request).render("Users/Show", {"user": load(user_id)})
```

That is the whole integration. A request without `X-Inertia` gets the HTML
document with the page object in it; a request with it gets the page object as
JSON.

## What you get

| | |
|---|---|
| **Page objects** | `component` / `props` / `url` / `version`, as both first-byte HTML and `X-Inertia` JSON |
| **Partial reloads** | `X-Inertia-Partial-Data` and `X-Inertia-Partial-Except`, with paths such as `auth.user`, for the component that asked |
| **Redeploy detection** | a client with an old asset version gets a `409` and loads the page again; `useAppUpdate` works with it |
| **Validation errors** | `back(errors, component=...)`: `props.errors` with one string per field, dotted keys intact, in the error bag the form asked for |
| **External redirects** | `location(url)`: `409` with `X-Inertia-Location`, or a `302` for a normal request |
| **Redirects after a write** | a `302` after `PUT`, `PATCH` or `DELETE` becomes a `303` |
| **Shared props** | per-request via `inertia(request).share(...)`, or app-wide via `InertiaConfig(share=...)` |
| **Vite** | asset version from the manifest, script tags from the dev server or the manifest |

## Shared props

Two levels, and page props win over both:

```python
# App-wide, called once per request with the ASGI scope.
InertiaConfig(share=lambda scope: {"auth": {"user": current_user(scope)}})

# Per request, from anywhere that has the request.
inertia(request).share(flash=pop_flash(request))
```

## Forms

```python
@app.post("/users")
async def create_user(request: Request):
    page = inertia(request)
    data, errors = validate(await request.json())
    if errors:
        # The page the form is on, and the props it needs.
        return page.back(errors, component="Users/Create", props={"roles": roles()})
    save(data)
    return page.back(fallback="/users")
```

An Inertia request gets the form's page with the errors in it. A normal request is
redirected and the errors are lost.

`back()` goes to the path of the `Referer`, and only when its host is the one in the
`Host` header. Otherwise it goes to `fallback` (default `/`). A proxy in front of
your app must pass the original `Host` on.

`location(url)` leaves your Inertia app. It raises `ValueError` for a target with a
control character and for a `javascript:`, `data:` or `vbscript:` URL. It does
**not** check which site the target is on: do that yourself when the target comes
from a visitor.

## Root template

`root_template()` is a convenience, not a requirement. Pass any
`Callable[[str], str]` that returns the whole document. The page JSON it receives is
safe to print as it is, in a **single**-quoted attribute and inside a
`<script type="application/json">`:

```python
def my_template(page_json: str) -> str:
    page = f'<script data-page="app" type="application/json">{page_json}</script>'
    return f'<!DOCTYPE html>…{page}<div id="app"></div>…'


InertiaConfig(root_template=my_template)
```

**Where the page object goes depends on the client.** Inertia 1 and 2 read the
`data-page` attribute of the mount element. Inertia 3 reads only the `<script>`
above. `root_template()` prints both, so any of them works. That sends the props
twice; when you know your client, `root_template(page_object="script")` (Inertia 3)
or `page_object="attribute"` (1 and 2) sends them once.

## Three things that will bite a hand-rolled adapter

These are why this package exists rather than fifty lines in your app. Each is
covered by a conformance fixture.

1. **`useAppUpdate` pings for a prop that does not exist.** It sends
   `X-Inertia-Partial-Data: __app_update_ping__`, which no page declares. An
   adapter that errors on an unknown partial key turns the update detector into
   a permanent no-op, or makes every deploy 500. Here, unknown keys resolve to
   nothing — for any name, not just that one.

2. **A stale asset version is a `409` with `X-Inertia-Location`.** The client then
   loads the page again. Without that header it raises an HTTP exception, so after a
   deploy every link opens an error dialog. If your app handles that exception
   itself, `InertiaConfig(stale_response="bare")` leaves the header out.

3. **`props.errors` must be flat.** `{"email": "Required."}`, never
   `{"email": ["Required."]}` — a list renders as `[object Array]` into
   `<Input error={…}>`. Use `flatten_errors()` on your validator output; dotted
   keys like `address.city` pass through verbatim, because the client reads
   `form.errors[name]` with the same notation it asked with.

The version check runs in the middleware, **before** your route handler, so a
stale-version ping costs nothing.

## What it does not do

Stated rather than discovered:

- **No SSR.** `fancy-inertia`'s `createFancyServer` is a separate Node process;
  this adapter renders CSR only. The client degrades to CSR with no
  configuration.
- **No Inertia v3 props** — `deferredProps`, `mergeProps`, `encryptHistory`,
  `clearHistory`. Inertia 3 clients can read the pages this package sends, but not
  use those features with it.
- **No Django or WSGI.** ASGI only. Django support is deferred to a consumer who
  wants it, rather than guessed at now.
- **No server-rendered SEO baseline.** Set `clientOnly: false` on the client.

`X-Inertia-Partial-Except` **is** honoured despite the rest of v2 being out of
scope, because ignoring it would *invert* its meaning and return precisely the
props the caller asked to be spared. An unimplemented feature that sends more
data than requested is not a missing feature, it is a wrong answer.

## Conformance

`tests/test_conformance.py` is fixtures A1–A7 of the kit's language-agnostic
Inertia server contract, transcribed one test per fixture. The contract wants a
bare `409` for an old asset version, so those cases run with
`stale_response="bare"`. `tests/test_behaviour.py` covers the default and the rest;
its expected partial props were printed by inertia-laravel 3.1.0.

## Licence

MIT.

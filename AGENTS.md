# Using fancy-inertia-server — guide for agents

How an agent installs and uses this package in a consumer app. What the package
is, is in [README.md](./README.md). Notes for working ON this repo's code are in
[CONTRIBUTING.md](./CONTRIBUTING.md).

## Install

Not on PyPI yet. Until it is:

```bash
pip install git+https://github.com/Particle-Academy/fancy-inertia-server@main
```

Once published: `pip install fancy-inertia-server`.

- Python `>=3.11`. Zero runtime dependencies; Starlette is used when present.
- The client half is `@particle-academy/fancy-inertia` (or any Inertia React
  client). Clients 1, 2 and 3 can all read the page; Inertia 3's own props are not
  supported (see Traps).

## Find it on the Fancy MCP server

Not listed on the Fancy MCP catalog server
(`https://ui.particle.academy/mcp`, MCP id `fancy-ui`) yet; it appears there
once published. Look for it later with `search-backend-packages` (stack
`python`). The client, `fancy-inertia`, is listed: `search-components` or
`install-instructions` with the slug `fancy-inertia`.

## API essentials

```python
from fastapi import FastAPI, Request
from fancy_inertia_server import InertiaConfig, InertiaMiddleware, inertia
from fancy_inertia_server.vite import asset_tags, manifest_version, root_template

assets = asset_tags(entry="resources/js/app.tsx", dev_server="http://localhost:5173")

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

- Exports: `InertiaMiddleware`, `InertiaConfig`, `inertia(request)` (takes a
  Starlette / FastAPI `Request` or a bare ASGI scope), `flatten_errors`,
  `make_response`; Vite helpers in `fancy_inertia_server.vite`.
- `render(component, props)` answers HTML with the page object in it for a normal
  request and page-object JSON for an `X-Inertia` one.
- `back(errors, component="Users/Create", props={...})` after a failed form: the
  client gets that page with the errors in it. `props` replaces the props the client
  has, so give all the page needs. `back()` without errors is a `303` to the page
  the visitor came from, or to `fallback` (default `/`).
- `location(url)` goes to a page outside the Inertia app, on any site.
- Shared props: app-wide `InertiaConfig(share=lambda scope: {...})`, or per
  request `inertia(request).share(...)`. Page props win over both.
- `root_template` can be any `Callable[[str], str]`; the page JSON it receives is
  safe in a single-quoted attribute and in a `<script type="application/json">`.
- `root_template(page_object="both")` (the default) prints the page object where
  Inertia 1 and 2 read it (`data-page` on the mount element) and where Inertia 3
  reads it (`<script data-page="app">`). `"script"` or `"attribute"` prints one.
- `asset_tags(..., react_refresh=True)` (the default) emits the React Fast
  Refresh preamble in dev; `dev_server="/"` for a same-origin dev server.

## Traps

- **`props.errors` must be flat**: one string per field. Run validator output
  through `flatten_errors()`; dotted keys pass through verbatim.
- **No SSR, no Inertia v3 props** (`deferredProps`, `mergeProps`,
  `encryptHistory`, `clearHistory`), **no Django or WSGI**, no server-rendered
  SEO baseline. Set `clientOnly: false` on the client.
- **Pass `react_refresh=False`** for a Vue / Svelte client, or a React setup not
  using `@vitejs/plugin-react`.
- **`back(errors)` without `component` raises `ValueError`** for an Inertia request:
  a form does not say which page it is on.
- **`back()` needs the real `Host` header.** Behind a proxy that changes it, every
  `back()` goes to `fallback`.
- **`location()` raises `ValueError`** for control characters and for `javascript:`,
  `data:` and `vbscript:` URLs. It does not check the site: check a target that
  comes from a visitor yourself.
- The middleware answers an old asset version with a `409` and `X-Inertia-Location`
  before your handler runs, and the client loads the page again. `useAppUpdate`
  works with that. `InertiaConfig(stale_response="bare")` leaves the location out;
  then your app must handle the client's HTTP exception.
- `NaN` and infinite numbers in props arrive as `null`.

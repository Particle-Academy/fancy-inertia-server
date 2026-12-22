"""The Inertia server protocol, as a pure-ASGI adapter.

Zero runtime dependencies, which is a design constraint rather than an accident:
ASGI is a protocol of three dicts, so this works under Starlette, FastAPI, or any
other ASGI server without depending on any of them. Starlette is imported
*softly* in `response.py` only to hand FastAPI a type it recognises.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from .asgi_types import InertiaResponse, Scope
from .response import make_response
from .url import redirect_target, referer_path, request_url

PING_PROP = "__app_update_ping__"


def flatten_errors(errors: Mapping[str, Any]) -> dict[str, str]:
    """Framework validator output -> the flat map `useFancyForm` requires.

    `useFancyForm` types errors as `Partial<Record<keyof TData, string>>` — ONE
    string per field. A list reaches `<Input error={…}>` as "[object Array]" and
    type-checks nowhere, so flattening is the adapter's job and not the caller's.

    Dotted keys (`address.city`) pass through verbatim, because the client reads
    `form.errors[name]` with the same dot notation it asked with.
    """
    flat: dict[str, str] = {}

    for field_name, value in errors.items():
        if isinstance(value, str):
            flat[field_name] = value
        elif isinstance(value, (list, tuple)):
            # First message, matching what the Laravel adapter does — showing a
            # field's errors one at a time is the contract the UI was built for.
            if value:
                flat[field_name] = str(value[0])
        else:
            flat[field_name] = str(value)

    return flat


def _names(header: str | None) -> list[str]:
    return [name.strip() for name in (header or "").split(",") if name.strip()]


def _covers(paths: list[str], path: str) -> bool:
    """Is `path` one of these, or inside one? Whole segments: `auth` is not `author`."""
    return any(path == name or path.startswith(f"{name}.") for name in paths)


def _leads_to(paths: list[str], path: str) -> bool:
    return any(name.startswith(f"{path}.") for name in paths)


def _pick(
    node: Mapping[Any, Any], only: list[str], except_: list[str], prefix: str = ""
) -> dict[Any, Any]:
    """What a partial reload gets, by the rules of inertia-laravel's PropsResolver.

    A name that matches nothing gives nothing; it never raises. The app-update
    ping asks for `__app_update_ping__`, a prop no page declares.
    """
    picked: dict[Any, Any] = {}

    for key, value in node.items():
        path = f"{prefix}{key}"
        asked = not only or _covers(only, path)
        if _covers(except_, path) or not (asked or _leads_to(only, path)):
            continue
        # A list is sent whole: the client replaces it, so it must have no holes.
        if isinstance(value, Mapping) and (not asked or _leads_to(except_, path)):
            value = _pick(value, only, except_, f"{path}.")
        picked[key] = value

    return picked


def _finite(value: Any) -> Any:
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: _finite(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite(item) for item in value]
    return value


def _json(page: dict[str, Any]) -> str:
    """JSON has no NaN or Infinity. They become null, as in `JSON.stringify`."""
    text = json.dumps(page)
    if "NaN" in text or "Infinity" in text:
        text = json.dumps(_finite(page), allow_nan=False)
    return text


@dataclass
class InertiaConfig:
    """How this app answers the Inertia protocol.

    `version` is either a string or a zero-argument callable. A callable is the
    production shape: hash the Vite manifest so the value changes on deploy
    without a restart. A string is the test and development shape.
    """

    version: str | Callable[[], str] = ""
    root_template: Callable[[str], str] | None = None
    #: Called per request with the ASGI scope; its result is merged UNDER the
    #: page's own props, so a page can always override a shared value.
    share: Callable[[Scope], Mapping[str, Any]] | None = None
    #: Where the page object is mounted in the root template.
    root_id: str = "app"
    #: How a request with an old asset version is answered. "location" is a 409
    #: with `X-Inertia-Location`, and the client reloads the page. "bare" is a 409
    #: without it, which the client raises as an HTTP exception.
    stale_response: Literal["location", "bare"] = "location"

    def __post_init__(self) -> None:
        if self.stale_response not in ("location", "bare"):
            raise ValueError(
                f'stale_response must be "location" or "bare", not {self.stale_response!r}.'
            )

    def resolve_version(self) -> str:
        return self.version() if callable(self.version) else self.version


@dataclass
class Inertia:
    """Per-request helper. Reach it with `Inertia.from_scope(request.scope)`."""

    scope: Scope
    config: InertiaConfig
    _shared: dict[str, Any] = field(default_factory=dict)

    SCOPE_KEY = "fancy_inertia"

    @classmethod
    def from_scope(cls, scope: Mapping[str, Any]) -> Inertia:
        try:
            found: Inertia = scope[cls.SCOPE_KEY]
            return found
        except KeyError:  # pragma: no cover - defensive
            raise RuntimeError(
                "InertiaMiddleware is not installed, so there is no Inertia helper on this "
                "request. Add it with app.add_middleware(InertiaMiddleware, config=…)."
            ) from None

    # -- request facts ----------------------------------------------------

    def header(self, name: str) -> str | None:
        wanted = name.lower().encode()
        for key, value in self.scope.get("headers", []):
            if key.lower() == wanted:
                decoded: str = value.decode("latin-1")
                return decoded
        return None

    @property
    def is_inertia(self) -> bool:
        return (self.header("x-inertia") or "").lower() == "true"

    @property
    def url(self) -> str:
        """Path and query of this request, encoded, and always on this site."""
        return request_url(self.scope)

    def share(self, **values: Any) -> None:
        """Add props to every page rendered on this request."""
        self._shared.update(values)

    # -- partial reloads --------------------------------------------------

    def _partial(self, component: str, props: dict[str, Any]) -> dict[str, Any]:
        """These props, or the ones a partial reload of this component asked for."""
        # Only an Inertia request can be partial. Otherwise a plain request could
        # get an HTML page with props missing, which a cache may give everyone.
        # Another component, or none, means this is not a reload of this page.
        if not self.is_inertia or self.header("x-inertia-partial-component") != component:
            return props

        return _pick(
            props,
            _names(self.header("x-inertia-partial-data")),
            _names(self.header("x-inertia-partial-except")),
        )

    # -- responses --------------------------------------------------------

    def render(self, component: str, props: Mapping[str, Any] | None = None) -> InertiaResponse:
        """Render a page: an Inertia JSON response, or the full HTML document."""
        return self._page(component, props or {}, self.url)

    def _page(
        self,
        component: str,
        props: Mapping[str, Any],
        url: str,
        errors: dict[str, str] | None = None,
    ) -> InertiaResponse:
        merged: dict[str, Any] = {}

        if self.config.share is not None:
            merged.update(self.config.share(self.scope))

        merged.update(self._shared)
        merged.update(props)
        merged = self._partial(component, merged)

        if errors is not None:
            # The answer to this request, so no filter drops them.
            bag = self.header("x-inertia-error-bag")
            merged["errors"] = {bag: errors} if bag else errors

        page = {
            "component": component,
            "props": merged,
            "url": url,
            "version": self.config.resolve_version(),
        }

        if self.is_inertia:
            return make_response(
                200,
                _json(page).encode(),
                {
                    "content-type": "application/json; charset=utf-8",
                    "x-inertia": "true",
                    "vary": "X-Inertia",
                },
            )

        return self._html(page)

    def _html(self, page: dict[str, Any]) -> InertiaResponse:
        if self.config.root_template is None:
            raise RuntimeError(
                "No root_template configured, so the first byte of a page cannot be rendered. "
                "Set InertiaConfig(root_template=…) — see README 'Root template'."
            )

        # JSON escapes, not HTML entities: this text is the same JSON inside a
        # single-quoted attribute and inside a <script>, and no value in it can
        # close either one.
        page_json = (
            _json(page)
            .replace("&", "\\u0026")
            .replace("<", "\\u003c")
            .replace(">", "\\u003e")
            .replace("'", "\\u0027")
        )

        return make_response(
            200,
            self.config.root_template(page_json).encode(),
            {"content-type": "text/html; charset=utf-8", "vary": "X-Inertia"},
        )

    def location(self, url: str) -> InertiaResponse:
        """A redirect to a page that is not an Inertia page, on this site or another.

        For an Inertia request that is a 409 with `X-Inertia-Location`, which the
        client answers with a full page visit. Raises ValueError for a target with
        a control character in it, and for a `javascript:`, `data:` or `vbscript:`
        URL. It does not check which site the target is on.
        """
        target = redirect_target(url)
        if self.is_inertia:
            return make_response(409, b"", {"x-inertia-location": target, "vary": "X-Inertia"})

        return self._redirect(302, target)

    def back(
        self,
        errors: Mapping[str, Any] | None = None,
        status: int = 303,
        *,
        component: str | None = None,
        props: Mapping[str, Any] | None = None,
        fallback: str = "/",
    ) -> InertiaResponse:
        """Back to the page the visitor came from, if that is on this host.

        Without a usable referer it goes to `fallback`. With `errors`, an Inertia
        request gets the form's page again with the errors in it: name that page's
        `component`, and give the `props` it needs, because the client replaces the
        ones it has. Any other request is redirected and the errors are lost.
        """
        target = referer_path(self.header("referer"), self._host()) or redirect_target(fallback)
        flat = flatten_errors(errors or {})

        if not flat or not self.is_inertia:
            return self._redirect(status, target)

        component = component or self.header("x-inertia-partial-component")
        if not component:
            raise ValueError(
                "back() with errors needs the component the form is on: the request does "
                'not say. Pass back(errors, component="Users/Create", props={...}).'
            )
        return self._page(component, props or {}, target, flat)

    def _host(self) -> str:
        host = self.header("host")
        if host:
            return host
        name, port = self.scope.get("server") or ("", None)
        return f"{name}:{port}" if port else str(name)

    def _redirect(self, status: int, target: str) -> InertiaResponse:
        return make_response(status, b"", {"location": target, "vary": "X-Inertia"})

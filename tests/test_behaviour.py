"""What the conformance fixtures do not cover: headers, URLs, redirects, `back()`.

The expected props in `fixtures/laravel-partial-props.json` were printed by
inertia-laravel, never by this package.
"""

from __future__ import annotations

import json
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import pytest

from fancy_inertia_server import Inertia, InertiaConfig, InertiaMiddleware, make_response
from fancy_inertia_server.vite import root_template

from .asgi import Client

VERSION = "v1"
INERTIA = {"X-Inertia": "true", "X-Inertia-Version": VERSION}
STALE = {"X-Inertia": "true", "X-Inertia-Version": "old"}
REFERENCE = json.loads(
    (Path(__file__).parent / "fixtures" / "laravel-partial-props.json").read_text(encoding="utf-8")
)


def client(act, *, raw_path: bool = True, **config) -> Client:
    config.setdefault("version", VERSION)
    config.setdefault("root_template", root_template(assets=lambda: ""))

    async def app(scope, receive, send):
        await act(Inertia.from_scope(scope))(scope, receive, send)

    return Client(InertiaMiddleware(app, InertiaConfig(**config)), raw_path=raw_path)


def partial(only: str | None = None, **extra: str) -> dict[str, str]:
    headers = {**INERTIA, "X-Inertia-Partial-Component": "Page", **extra}
    return headers if only is None else {**headers, "X-Inertia-Partial-Data": only}


# -- location() ----------------------------------------------------------------


@pytest.mark.parametrize("headers", [INERTIA, {}], ids=["inertia", "plain"])
@pytest.mark.parametrize(
    "target",
    [
        "https://example.com/\r\nSet-Cookie: a=b",
        "/x\ny",
        "/x\n",
        "/x\0",
        "javascript:alert(1)",
        " JavaScript:alert(1)",
        "java\tscript:alert(1)",
        "\x01javascript:alert(1)",
        "data:text/html,x",
        "vbscript:x",
    ],
)
def test_location_refuses_an_unsafe_target(target, headers):
    with pytest.raises(ValueError, match="redirect"):
        client(lambda page: page.location(target)).get("/u", headers)


@pytest.mark.parametrize(
    ("target", "sent"),
    [
        ("https://example.com/sso?a=b%20c&d=[1]#e", "https://example.com/sso?a=b%20c&d=[1]#e"),
        ("/caf\u00e9 \U0001f600", "/caf%C3%A9%20%F0%9F%98%80"),
        ("myapp://open", "myapp://open"),
        ("/javascript:x", "/javascript:x"),
    ],
)
def test_location_sends_a_safe_target_as_ascii(target, sent):
    app = client(lambda page: page.location(target))
    assert app.get("/u", INERTIA).header("x-inertia-location") == sent
    assert app.get("/u").header("location") == sent


# -- back() --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("referer", "host", "sent"),
    [
        ("https://example.com/users/create?tab=2", "example.com", "/users/create?tab=2"),
        ("https://example.com", "example.com", "/"),
        ("https://Example.com:443/x", "example.com", "/x"),
        ("http://localhost:8000/x", "localhost:8000", "/x"),
        ("https://example.com/caf%C3%A9", "example.com", "/caf%C3%A9"),
        ("/x", "example.com", "/x"),
        # No Host header: the server's own name.
        ("http://testserver/x", None, "/x"),
        (None, "example.com", "/home"),
        ("https://evil.example/x", "example.com", "/home"),
        ("https://example.com.evil.example/", "example.com", "/home"),
        ("https://example.com@evil.example/", "example.com", "/home"),
        ("https://example.com:8443/", "example.com", "/home"),
        ("https://example.com:nope/", "example.com", "/home"),
        ("//evil.example/x", "example.com", "/home"),
        ("javascript:alert(1)", "example.com", "/home"),
        ("ftp://example.com/x", "example.com", "/home"),
        ("http://[", "example.com", "/home"),
    ],
)
def test_back_stays_on_this_site(referer, host, sent):
    headers = {key: value for key, value in (("Referer", referer), ("Host", host)) if value}
    app = client(lambda page: page.back(fallback="/home"))
    for request in (headers, {**headers, **INERTIA}):
        response = app.request("POST", "/users", request)
        assert (response.status, response.header("location")) == (303, sent)


def test_back_goes_to_the_root_when_there_is_no_usable_referer():
    app = client(lambda page: page.back())
    response = app.request("POST", "/users", {"Referer": "https://evil.example/x"})
    assert response.header("location") == "/"


@pytest.mark.parametrize("path", ["//evil.example/x", "/\\evil.example/x", "///evil.example"])
def test_a_path_that_looks_like_a_host_stays_on_this_site(path):
    headers = {"Host": "example.com", "Referer": f"https://example.com{path}"}
    targets = [
        client(lambda page: page.back()).request("POST", "/u", headers).header("location"),
        client(lambda page: page.back()).get(path, STALE).header("x-inertia-location"),
    ]
    for target in targets:
        # A browser reads a backslash as a slash.
        landed = urlsplit(urljoin("https://example.com/", target.replace("\\", "/")))
        assert landed.netloc == "example.com", target


def test_back_refuses_an_unsafe_fallback():
    with pytest.raises(ValueError, match="redirect"):
        client(lambda page: page.back(fallback="javascript:x")).request("POST", "/u")


def test_back_with_errors_gives_the_form_again():
    app = client(
        lambda page: page.back(
            {"email": ["Required.", "Bad."]}, component="Users/Create", props={"roles": [1]}
        ),
        share=lambda scope: {"user": "a"},
    )
    headers = {**INERTIA, "Host": "example.com", "Referer": "https://example.com/users/create"}
    response = app.request("POST", "/users", headers)

    assert response.status == 200
    assert json.loads(response.body) == {
        "component": "Users/Create",
        "props": {"user": "a", "roles": [1], "errors": {"email": "Required."}},
        "url": "/users/create",
        "version": VERSION,
    }


def test_back_with_errors_does_not_send_a_page_without_a_component():
    # A form POST carries nothing that names its page.
    with pytest.raises(ValueError, match="component"):
        client(lambda page: page.back({"email": "Bad."})).request("POST", "/users", INERTIA)


def test_back_with_errors_takes_the_component_of_a_partial_form():
    app = client(lambda page: page.back({"email": "Bad."}, props={"a": 1, "b": 2}))
    page = json.loads(app.request("POST", "/users", partial("a")).body)
    # Errors are the answer to this request, so no filter drops them.
    assert page["component"] == "Page"
    assert page["props"] == {"a": 1, "errors": {"email": "Bad."}}


def test_back_puts_errors_in_the_bag_the_form_asked_for():
    app = client(lambda page: page.back({"email": "Bad."}, component="Page"))
    page = json.loads(
        app.request("POST", "/users", {**INERTIA, "X-Inertia-Error-Bag": "createUser"}).body
    )
    assert page["props"]["errors"] == {"createUser": {"email": "Bad."}}


def test_back_without_errors_redirects_an_inertia_request():
    app = client(lambda page: page.back({"email": []}))
    assert app.request("POST", "/users", INERTIA).status == 303


# -- Vary ----------------------------------------------------------------------


@pytest.mark.parametrize("headers", [INERTIA, {}], ids=["inertia", "plain"])
@pytest.mark.parametrize(
    "act",
    [
        lambda page: page.location("/x"),
        lambda page: page.back(),
        lambda page: page.back({"a": "b"}, component="Page"),
        lambda page: page.render("Page"),
    ],
    ids=["location", "back", "back-errors", "render"],
)
def test_every_answer_varies_on_x_inertia(act, headers):
    assert client(act).get("/u", headers).header("vary") == "X-Inertia"


# -- partial reloads -----------------------------------------------------------


@pytest.mark.parametrize("row", REFERENCE["rows"], ids=lambda row: row["name"])
def test_partial_reloads_answer_as_inertia_laravel_does(row):
    app = client(lambda page: page.render("Page", row["props"]), share=lambda scope: row["shared"])
    response = app.get("/page", {**INERTIA, **row["headers"]})
    # As text, so that the order is held too.
    assert json.dumps(json.loads(response.body)["props"]) == json.dumps(row["expected"])


def test_a_plain_request_is_never_partial():
    app = client(lambda page: page.render("Page", {"a": 1}))
    headers = {
        "X-Inertia-Partial-Component": "Page",
        "X-Inertia-Partial-Data": "nothing",
        "X-Inertia-Partial-Except": "a",
    }
    assert app.get("/u", headers).data_page()["props"] == {"a": 1}


# -- page.url ------------------------------------------------------------------


@pytest.mark.parametrize("raw_path", [True, False])
@pytest.mark.parametrize(
    ("path", "url"),
    [
        ("/files/a%3Fb", "/files/a%3Fb"),
        ("/a%23b/", "/a%23b/"),
        ("/100%25", "/100%25"),
        ("/caf%C3%A9?q=%C3%A9&a[]=1", "/caf%C3%A9?q=%C3%A9&a[]=1"),
        ("/u?q=\xff", "/u?q=%FF"),
        ("/users/1?tab=2&q=a+b", "/users/1?tab=2&q=a+b"),
    ],
)
def test_the_page_url_is_the_one_that_was_asked_for(path, url, raw_path):
    app = client(lambda page: page.render("Page"), raw_path=raw_path)
    assert json.loads(app.get(path, INERTIA).body)["url"] == url


def test_an_encoded_slash_is_kept_when_the_server_gives_the_raw_path():
    app = client(lambda page: page.render("Page"))
    assert json.loads(app.get("/a%2Fb", INERTIA).body)["url"] == "/a%2Fb"


def test_a_path_that_was_rewritten_wins_over_the_raw_one():
    async def app(scope, receive, send):
        scope["path"] = "/new path"
        await Inertia.from_scope(scope).render("Page")(scope, receive, send)

    response = Client(InertiaMiddleware(app, InertiaConfig())).get("/old", INERTIA)
    assert json.loads(response.body)["url"] == "/new%20path"


# -- redirects after a write ---------------------------------------------------


def redirecting(status: int) -> Client:
    async def app(scope, receive, send):
        await make_response(status, b"", {"location": "/users"})(scope, receive, send)

    return Client(InertiaMiddleware(app, InertiaConfig(version=VERSION)))


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
def test_a_302_after_a_write_becomes_a_303(method):
    response = redirecting(302).request(method, "/users/1", INERTIA)
    assert (response.status, response.header("location")) == (303, "/users")


@pytest.mark.parametrize(
    ("status", "method", "headers"),
    [(302, "POST", INERTIA), (302, "GET", INERTIA), (307, "PUT", INERTIA), (302, "PUT", {})],
)
def test_other_redirects_are_left_alone(status, method, headers):
    assert redirecting(status).request(method, "/users/1", headers).status == status


# -- a stale asset version -----------------------------------------------------


def test_an_old_version_is_sent_to_the_same_address():
    response = client(lambda page: page.render("Page")).get("/a%3Fb/?q=%C3%A9&r=1", STALE)

    assert response.status == 409
    assert response.header("x-inertia-location") == "/a%3Fb/?q=%C3%A9&r=1"
    # Client 3 needs this to not reload the page for a request made in the background.
    assert response.header("x-inertia-version") == VERSION
    assert response.header("x-inertia") is None
    assert response.header("vary") == "X-Inertia"


def test_the_bare_answer_is_an_option():
    app = client(lambda page: page.render("Page"), stale_response="bare")
    response = app.get("/u", STALE)
    assert response.status == 409
    assert response.header("x-inertia-location") is None
    assert response.header("x-inertia-version") is None


def test_an_unknown_stale_response_is_refused():
    with pytest.raises(ValueError, match="stale_response"):
        InertiaConfig(stale_response="Bare")


# -- the page object -----------------------------------------------------------


def test_numbers_json_does_not_have_become_null():
    props = {"a": float("nan"), "b": [float("inf"), 1.5], "c": ({"d": float("-inf")},), "e": "NaN"}
    app = client(lambda page: page.render("Page", props))

    def refuse(name):
        raise AssertionError(f"{name} is not JSON")

    expected = {"a": None, "b": [None, 1.5], "c": [{"d": None}], "e": "NaN"}
    page = json.loads(app.get("/u", INERTIA).body, parse_constant=refuse)
    assert page["props"] == expected
    assert client_2(app.get("/u").body)["props"] == expected


class Document(HTMLParser):
    def __init__(self, html: str) -> None:
        super().__init__()
        self.attribute: str | None = None
        self.script: str | None = None
        self.scripts = 0
        self._in_page = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        found = dict(attrs)
        self.scripts += tag == "script"
        if found.get("id") == "app":
            self.attribute = found.get("data-page")
        self._in_page = (
            tag == "script"
            and found.get("data-page") == "app"
            and found.get("type") == "application/json"
        )

    def handle_endtag(self, tag):
        self._in_page = False

    def handle_data(self, data):
        if self._in_page:
            self.script = (self.script or "") + data


def client_2(html: str) -> dict:
    """`JSON.parse(document.getElementById(id).dataset.page)`, up to 2.2."""
    attribute = Document(html).attribute
    assert attribute is not None, "client 2 finds no page object"
    return json.loads(attribute)


def client_3(html: str) -> dict:
    """`script[data-page="app"][type="application/json"]`, and nothing else."""
    script = Document(html).script
    assert script is not None, "client 3 finds no page object"
    return json.loads(script)


HOSTILE = [
    "</script><script>alert(1)</script>",
    "<!--<script>",
    "'\"><img src=x onerror=alert(1)>",
    "&quot; &lt; &apos; \\u003c back\\slash",
    "\u2028\u2029\0",
]


@pytest.mark.parametrize("hostile", HOSTILE)
def test_clients_2_and_3_both_find_the_page_by_default(hostile):
    app = client(lambda page: page.render("Page", {hostile: hostile}))
    html = app.get("/u").body

    for page in (client_2(html), client_3(html)):
        assert page == {
            "component": "Page",
            "props": {hostile: hostile},
            "url": "/u",
            "version": VERSION,
        }
    assert Document(html).scripts == 1


@pytest.mark.parametrize("hostile", HOSTILE)
def test_a_template_of_your_own_gets_json_that_is_safe_in_both_places(hostile):
    app = client(lambda page: page.render("Page", {"a": hostile}), root_template=lambda text: text)
    text = app.get("/u").body
    assert not set("<>&'") & set(text)
    assert json.loads(text)["props"] == {"a": hostile}


@pytest.mark.parametrize(("where", "script"), [("script", True), ("attribute", False)])
def test_the_page_can_be_sent_in_one_place(where, script):
    template = root_template(assets=lambda: "", page_object=where)
    html = client(lambda page: page.render("Page"), root_template=template).get("/u").body
    found = Document(html)
    assert (found.script is not None, found.attribute is not None) == (script, not script)


def test_an_unknown_place_is_refused():
    with pytest.raises(ValueError, match="page_object"):
        root_template(assets=lambda: "", page_object="scripts")

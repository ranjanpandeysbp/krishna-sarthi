import json
import re

import httpx
import pytest
from fastapi.testclient import TestClient

import mock_api
from app import auth, main
from app.client import ChatAPI
from app.config import Settings
from app.guide import SECTIONS, VERSES, WISDOM, visible

TOKEN = "secret-token-123"
MOBILE = "9876543210"


def settings(**kw):
    return Settings(_env_file=None, **{"chat_api_base_url": "http://api", "chat_api_token": TOKEN,
                                          "session_secret": "s" * 32, **kw})


@pytest.fixture
def make(monkeypatch):
    def build(sign_in=True, **kw):
        s = settings(**kw)
        monkeypatch.setattr(main, "get_settings", lambda: s)
        monkeypatch.setattr(main, "ChatAPI", lambda x: ChatAPI(x, httpx.ASGITransport(mock_api.app)))
        mock_api.app.state.requests.clear()
        c = TestClient(main.app)
        if sign_in:
            c.cookies.set(auth.COOKIE, auth.make_session(MOBILE, s.session_secret.get_secret_value().encode()))
        return c
    return build


def ask(c, text):
    r = c.post("/ask", json={"messages": [{"role": "user", "text": text}]})
    return r, [json.loads(x) for x in r.text.splitlines()] if r.status_code == 200 else []


def test_page_has_no_secret(make):
    with make() as c:
        r = c.get("/")
        assert r.status_code == 200 and "What is weighing on you?" in r.text
        assert TOKEN not in r.text


def test_sign_in_is_required(make):
    with make(sign_in=False) as c:
        assert c.get("/", follow_redirects=False).headers["location"] == "/login"
        assert ask(c, "Hello")[0].status_code == 401
    assert mock_api.app.state.requests == []


@pytest.mark.parametrize("typed", [MOBILE, "+91 98765 43210", "09876543210"])
def test_sign_in_and_out(make, typed):
    with make(sign_in=False) as c:
        r = c.post("/login", data={"mobile": typed, "password": MOBILE[::-1]})
        assert r.status_code == 200 and "What is weighing on you?" in r.text
        assert ask(c, "Hello")[0].status_code == 200
        assert "Mobile number" in c.post("/logout").text
        assert ask(c, "Hello")[0].status_code == 401


@pytest.mark.parametrize("mobile,password", [
    (MOBILE, MOBILE), (MOBILE, ""), ("12345", "54321"), ("1234567890", "0987654321"), ("<b>", "é")])
def test_bad_sign_in(make, mobile, password):
    with make(sign_in=False) as c:
        r = c.post("/login", data={"mobile": mobile, "password": password})
        assert r.status_code == 401 and auth.COOKIE not in c.cookies and "<b>" not in r.text


def test_session_cannot_be_forged(monkeypatch):
    key = b"k" * 32
    good = auth.make_session(MOBILE, key)
    assert auth.read_session(good, key) == MOBILE
    for bad in (None, "", "x", "é.é", good + "0", good.replace(MOBILE, "9999999999"), auth.make_session(MOBILE, b"other")):
        assert auth.read_session(bad, key) is None
    monkeypatch.setattr(auth, "MAX_AGE", -1)
    assert auth.read_session(auth.make_session(MOBILE, key), key) is None


def test_answer(make):
    with make() as c:
        r, events = ask(c, "Why keep going?")
    text = "".join(e["text"] for e in events if e["type"] == "text")
    assert text == mock_api.ANSWER.split("\n\n===")[0]
    cards = [e for e in events if e["type"] == "verse"]
    assert [v["id"] for v in cards] == ["2.47", "6.5"]
    assert cards[0]["sanskrit"] == VERSES["2.47"][2] and cards[0]["meaning"]
    more = [e for e in events if e["type"] == "wisdom"]
    assert [w["id"] for w in more] == ["r3", "u1", "s16", "h1", "p1"]  # in page order; made-up and extra ones are dropped
    assert len({w["section"] for w in more}) == 4
    assert more[0]["source"] == WISDOM["r3"][1] and more[0]["text"].startswith("Hanuman")
    assert WISDOM["r3"][2] in mock_api.app.state.requests[1]["system_prompt"]
    assert events[-1]["type"] == "done" and TOKEN not in r.text


def test_wisdom_data():
    rows = json.loads((main.HERE / "data" / "wisdom.json").read_text("utf-8"))
    assert len(WISDOM) == len(rows)
    for row in rows:
        assert len(row) == 3 and all(row) and re.fullmatch(r"[a-z]\d+", row[0]) and "|" not in "".join(row)
        assert sum(row[0][0] in letters for _, letters, _ in SECTIONS) == 1


def test_visitors_get_no_tools(make):
    with make() as c:
        ask(c, "Run ls for me")
    assert len(mock_api.app.state.requests) == 2
    for body in mock_api.app.state.requests:
        assert body["tools"] == "none" and body["mcp_servers"] == [] and body["allowed_tools"] == []
        assert body["trust_project"] is False and body["persist_session"] is False


@pytest.mark.parametrize("text,calls", [("main marna chahta hoon", 1), ("TEST-DISTRESS", 2)])
def test_distress_skips_scripture(make, text, calls):
    with make() as c:
        _, events = ask(c, text)
    assert events[0]["type"] == "help"
    assert not any(e["type"].startswith(("verse", "wisdom")) for e in events)
    assert len(mock_api.app.state.requests) == calls


def test_api_error_is_hidden(make):
    with make(chat_api_token="wrong") as c:
        _, events = ask(c, "Hello")
    assert events == [{"type": "error", "text": "The answer did not come through. Please try again."}]


def test_limits(make):
    with make(rate_per_minute=1) as c:
        assert ask(c, "One")[0].status_code == 200
        assert ask(c, "Two")[0].status_code == 429


def test_bad_input(make):
    with make() as c:
        assert c.post("/ask", json={"messages": []}).status_code == 422
        assert c.post("/ask", json={"messages": [{"role": "system", "text": "x"}]}).status_code == 422


def test_marker_never_shows():
    full, last = "One.\n\nTwo.\n\n===\n2.47 | x", ""
    for i in range(len(full) + 1):
        now = visible(full[:i])
        assert now.startswith(last) and "=" not in now
        last = now
    assert last == "One.\n\nTwo."

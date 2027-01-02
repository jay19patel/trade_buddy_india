"""The HTTP surface: private by default, the PIN, and no secret ever returned."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api.routes import auth as auth_routes
from app.api.routes import system
from app.config import Config
from app.core import security
from app.core.events import publish
from app.main import PUBLIC_PATHS, create_app

PIN = "135790"


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    cfg = Config(db_path=str(tmp_path / "api.db"), auth_pin=PIN)
    monkeypatch.setattr(security, "get_config", lambda: cfg)
    monkeypatch.setattr(auth_routes, "get_config", lambda: cfg)
    auth_routes._failures.clear()
    monkeypatch.setattr(system, "_worker", lambda: {"up": False, "error": ""})  # no Redis in a test
    with TestClient(create_app(cfg)) as c:
        yield c


def login(client: TestClient) -> None:
    assert client.post("/api/auth/login", json={"pin": PIN}).status_code == 200


def test_every_route_is_private_unless_listed(client: TestClient) -> None:
    """Checked against the OpenAPI schema rather than `app.routes`.

    This FastAPI version wraps an included router in an object with no `.path`, so walking
    `app.routes` saw four docs endpoints and twelve opaque wrappers: the loop ran, matched
    nothing, and passed. A test that cannot fail is not a test, and this one guards the rule that
    a route added later is private until somebody lists it.
    """
    schema = client.app.openapi()["paths"]  # type: ignore[attr-defined]
    paths = [p for p in schema if p.startswith("/api")]
    assert len(paths) >= 18, "the schema should carry every /api route"
    checked = 0
    for path in paths:
        if path in PUBLIC_PATHS or "{" in path or "get" not in schema[path]:
            continue
        assert client.get(path).status_code == 401, path
        checked += 1
    assert checked >= 11
    assert client.get("/api/health").status_code == 200


def test_the_pin_buys_a_session_and_wrong_pins_are_limited(client: TestClient) -> None:
    for _ in range(5):
        assert client.post("/api/auth/login", json={"pin": "000000"}).status_code == 409
    assert client.post("/api/auth/login", json={"pin": PIN}).status_code == 429  # locked out, even with the right PIN
    auth_routes._failures.clear()
    login(client)
    assert client.get("/api/system/status").status_code == 200
    client.post("/api/auth/logout")
    client.cookies.clear()
    assert client.get("/api/system/status").status_code == 401


def test_strangers_wrong_pins_do_not_lock_the_owner_out(client: TestClient) -> None:
    login(client)
    client.post("/api/auth/logout")
    mine = client.cookies[security.BROWSER_COOKIE]
    client.cookies.clear()
    for n in range(auth_routes.MAX_FAILURES_ALL):
        auth_routes._failures[f"10.0.0.{n}"] = [time.time()]
    assert client.post("/api/auth/login", json={"pin": PIN}).status_code == 429
    client.cookies.set(security.BROWSER_COOKIE, "0011.forged")
    assert client.post("/api/auth/login", json={"pin": PIN}).status_code == 429
    client.cookies.set(security.BROWSER_COOKIE, mine)
    assert client.get("/api/system/status").status_code == 401  # it opens nothing by itself
    for _ in range(auth_routes.MAX_FAILURES):
        assert client.post("/api/auth/login", json={"pin": "000000"}).status_code == 409
    assert client.post("/api/auth/login", json={"pin": PIN}).status_code == 429  # and may not guess for ever either


def test_over_https_the_cookies_stay_on_https(client: TestClient) -> None:
    plain = client.post("/api/auth/login", json={"pin": PIN}).headers["set-cookie"]
    safe = client.post("/api/auth/login", json={"pin": PIN}, headers={"x-forwarded-proto": "https"}).headers["set-cookie"]
    assert "Secure" not in plain and safe.count("Secure") == 2


def test_the_live_stream_needs_the_session(client: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws") as ws:
        ws.receive_json()
    login(client)
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "Hello"


def test_a_dashboard_on_another_host_gets_in_with_a_one_time_ticket(client: TestClient) -> None:
    """The session cookie belongs to the dashboard's host, so a socket to the backend's own host
    carries none: the dashboard asks for a ticket through its /api proxy and spends it once."""
    assert client.get("/api/auth/ws").status_code == 401  # a ticket needs the session
    login(client)
    r = client.get("/api/auth/ws", headers={"host": "tbapis.example.com", "x-forwarded-proto": "https"}).json()
    assert r["url"] == "wss://tbapis.example.com/ws"
    client.cookies.clear()  # the browser's socket to the backend's host: no cookie, only the ticket
    with client.websocket_connect(f"/ws?ticket={r['ticket']}") as ws:
        assert ws.receive_json()["type"] == "Hello"
    for bad in (r["ticket"], "1.2.3", security.issue_session()):  # spent, forged, a session posing as one
        with pytest.raises(WebSocketDisconnect), client.websocket_connect(f"/ws?ticket={bad}") as ws:
            ws.receive_json()
    assert not security.redeem_ticket(security.issue_ticket(now=time.time() - 120))  # expired


def test_settings_never_return_a_secret(client: TestClient) -> None:
    login(client)
    r = client.patch("/api/settings", json={"changes": {"email_smtp_pass": "very-secret"}})
    assert r.status_code == 200
    body = r.text + client.get("/api/settings").text
    assert "very-secret" not in body
    bad = client.patch("/api/settings", json={"changes": {"email_smtp_port": 0}})
    assert bad.status_code == 422 and "email_smtp_port" in bad.json()["error"]






def test_a_new_pin_ends_every_other_session(client: TestClient) -> None:
    login(client)
    old = client.cookies.get(security.COOKIE)
    assert client.post("/api/auth/pin", json={"current": PIN, "new": "246802"}).status_code == 200
    assert client.get("/api/settings").status_code == 200  # this session got a fresh cookie
    assert not security.valid_session(old)


def test_the_api_docs_are_behind_the_pin(client: TestClient) -> None:
    assert client.get("/api/openapi.json").status_code == 401
    assert client.get("/docs").status_code == 404
    login(client)
    assert client.get("/api/openapi.json").status_code == 200






def test_a_log_line_is_one_json_object_with_its_ids() -> None:
    import json
    import logging

    from app.main import JsonFormatter

    record = logging.LogRecord("app.trading", logging.WARNING, "f.py", 1, "stop moved on %s", ("s1",), None)
    record.structure_id = "s1"
    line = json.loads(JsonFormatter().format(record))
    assert line["message"] == "stop moved on s1" and line["structure_id"] == "s1" and line["level"] == "warning"


def test_notifications_are_the_days_data_and_failures_read_or_unread(client: TestClient) -> None:
    for kind in ("DataReady", "SettingsChanged", "JobFailed"):
        publish(kind, kind)
    login(client)
    page = client.get("/api/notifications").json()
    assert [r["type"] for r in page["rows"]] == ["JobFailed", "DataReady"] and page["unread"] == 2  # newest first, no noise
    assert client.post("/api/notifications/read", json={"ids": [page["rows"][0]["id"]]}).json() == {"marked": 1, "unread": 1}
    assert client.post("/api/notifications/read", json={}).json() == {"marked": 1, "unread": 0}


def test_an_event_from_the_worker_reaches_an_open_dashboard(client: TestClient) -> None:
    """The worker only writes the row; the API follows the table."""
    login(client)
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "Hello"
        publish("DataReady", "in")
        client.app.state.hub.push()  # type: ignore[attr-defined]
        assert ws.receive_json()["message"] == "in"
        client.app.state.hub.push()  # type: ignore[attr-defined]
        assert ws.receive_json()["type"] == "Ping"  # sent once, then only a sign of life


def test_a_job_is_not_queued_for_a_worker_that_is_not_there(client: TestClient) -> None:
    login(client)
    assert client.post("/api/system/jobs/nse.daily/run").status_code == 503
    assert client.post("/api/system/jobs/nope/run").status_code == 404


def test_a_job_already_waiting_is_not_queued_twice(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    login(client)
    sent: list[str] = []
    monkeypatch.setattr(system, "_worker", lambda: {"up": True, "error": ""})
    monkeypatch.setattr(system.worker, "waiting", lambda: ["news"])
    monkeypatch.setattr(system.worker.celery, "send_task", sent.append)
    assert client.post("/api/system/jobs/news/run").status_code == 409
    assert client.post("/api/system/jobs/backtest/run").status_code == 200
    assert sent == ["backtest"]


def test_the_calendar_is_edited_and_a_bad_time_is_refused(client: TestClient) -> None:
    login(client)
    assert client.get("/api/calendar").json()["next_trading_day"]
    day = {"day": "2099-01-03", "name": "Budget", "kind": "full"}  # a Saturday
    assert "2099-01-03" in [d["day"] for d in client.post("/api/calendar", json=day).json()["days"]]
    assert client.post("/api/calendar", json=day | {"kind": "special", "opens": "25:00", "closes": "26:00"}).status_code == 422
    assert client.delete("/api/calendar/2099-01-03").status_code == 200
    assert client.delete("/api/calendar/2099-01-03").status_code == 404


def test_the_research_pages_answer_before_any_data_and_name_what_is_missing(client: TestClient) -> None:
    login(client)
    for path in ("market", "sectors", "strategies", "tape", "screens", "stocks", "heatmap", "etfs", "fno"):
        assert client.get(f"/api/research/{path}").status_code == 200, path
    assert client.get("/api/research/securities/M%26M").status_code == 404
    assert client.get("/api/research/fno/NIFTY").status_code == 404
    assert client.get("/api/research/sectors/Nifty%20Oil%20%26%20Gas").status_code == 404
    assert client.post("/api/research/portfolio", json={"symbols": ["ONE"]}).status_code == 422

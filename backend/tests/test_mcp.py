"""MCP over real HTTP with the official client: discovery, auth, ownership, and no money-moving tools."""
import asyncio
import json
import socket
import threading
import time
from datetime import UTC, datetime

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from app.core.config import Settings
from app.main import create_app

FORBIDDEN = ("approve", "execute", "pay", "book", "sign", "apply")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    db = tmp_path_factory.mktemp("mcp") / "t.db"
    app = create_app(Settings(database_url=f"sqlite:///{db}", supplier_ack_delay_seconds=0, auto_reconcile=False,
                              fixed_now=datetime(2026, 11, 26, 6, 0, tzinfo=UTC), gemini_api_key=None,
                              google_maps_api_key=None, live_data_enabled=False))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    base = f"http://127.0.0.1:{port}"
    yield base
    srv.should_exit = True
    th.join(5)


def assert_401(fn):
    """The MCP client surfaces HTTP errors inside an ExceptionGroup; require it to be exactly a 401."""
    with pytest.raises(ExceptionGroup) as ei:
        fn()
    flat = list(ei.value.exceptions)
    while any(isinstance(e, ExceptionGroup) for e in flat):
        flat = [x for e in flat for x in (e.exceptions if isinstance(e, ExceptionGroup) else [e])]
    assert any(isinstance(e, httpx.HTTPStatusError) and e.response.status_code == 401 for e in flat), flat


def token(base, name):
    return httpx.post(f"{base}/api/auth/guest", json={"name": name}).json()["token"]


async def call(base, tok, fn):
    async with streamablehttp_client(f"{base}/mcp/", headers={"Authorization": f"Bearer {tok}"}) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            return await fn(s)


def data(res):
    assert not res.isError, res.content
    return res.structuredContent.get("result", res.structuredContent) if res.structuredContent else json.loads(res.content[0].text)


def test_tools_are_discoverable_and_cannot_move_money(server):
    tools = asyncio.run(call(server, token(server, "Asha Menon"), lambda s: s.list_tools())).tools
    names = {t.name for t in tools}
    assert names == {"list_trips", "get_trip", "plan_trip", "explain_price", "check_notice"}
    assert not [n for n in names if any(f in n for f in FORBIDDEN)]
    ro = {t.name: t.annotations.readOnlyHint for t in tools}
    assert ro["get_trip"] and ro["explain_price"] and not ro["plan_trip"]


def test_plan_via_mcp_and_ownership(server):
    asha, eve = token(server, "Asha Menon"), token(server, "Eve Intruder")

    async def plan(s):
        a = data(await s.call_tool("plan_trip", {"message": "4 days in Kochi from Chennai, 2 adults, under ₹30,000"}))
        tid = a["trip"]["id"]
        b = data(await s.call_tool("plan_trip", {"trip_id": tid, "message": "11 Dec"}))
        return tid, a, b, data(await s.call_tool("list_trips", {}))
    tid, first, second, listed = asyncio.run(call(server, asha, plan))
    assert first["trip"]["intent"]["destination"] == "COK" and first["reply"]
    assert listed[0]["id"] == tid
    assert second["trip"]["approve_in_app"].endswith(f"/trips/{tid}")
    stolen = asyncio.run(call(server, eve, lambda s: s.call_tool("get_trip", {"trip_id": tid})))
    assert data(stolen)["error"]["code"] == "trip.not_found"


def test_requires_bearer_token(server):
    assert_401(lambda: asyncio.run(call(server, "not-a-token", lambda s: s.list_tools())))
    anon = httpx.post(f"{server}/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                      headers={"Accept": "application/json, text/event-stream"})
    assert anon.status_code == 401 and anon.headers["www-authenticate"].startswith("Bearer")
    r = httpx.post(f"{server}/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                   headers={"Accept": "application/json, text/event-stream", "Host": "evil.example",
                            "Authorization": f"Bearer {token(server, 'Asha Menon')}"})
    assert r.status_code in (400, 421)  # DNS-rebinding protection rejects foreign Host headers


def test_plugin_connects_with_personal_access_token(server):
    session = token(server, "Asha Menon")
    pat = httpx.post(f"{server}/api/tokens", json={"name": "Claude"}, headers={"Authorization": f"Bearer {session}"}).json()["token"]
    tools = asyncio.run(call(server, pat, lambda s: s.list_tools())).tools
    assert "plan_trip" in {t.name for t in tools}
    assert_401(lambda: asyncio.run(call(server, pat[:-3] + "xyz", lambda s: s.list_tools())))

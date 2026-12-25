import asyncio
import json
from freefall.act.executor import ExecResult
from freefall.providers.fake import FakeProvider
from freefall.server import dispatch
from test_server import client, send


def test_stale_target_allows_only_one_replan(monkeypatch):
    planner = FakeProvider(script=["click 2 3\n", "click 3 4\n", "click 4 5\n"])
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *_: planner)
    monkeypatch.setattr(dispatch, "FAIL_FAST", True)

    async def refused(self, cmd, frame):
        return ExecResult(cmd, error="stale_target")

    monkeypatch.setattr(dispatch.WireSink, "execute", refused)

    async def go():
        async with client() as (ws, s):

            async def fresh(*a, **kw):
                return True

            s.ring.wait_for = fresh
            await send(ws, "input.text.append", text="Click the control")
            async with asyncio.timeout(5):
                while True:
                    event = json.loads(await ws.recv())
                    d = event["data"]
                    if event["type"] == "task.updated" and d.get("state") == "stopped":
                        assert len(planner.calls) == 2
                        assert "one replan" in " ".join(d.get("notes", []))
                        return

    asyncio.run(go())

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from freefall.server.dispatch import WireSink
from freefall.commands import parse_line
from test_server import client, send
from freefall.providers.fake import FakeProvider
from freefall.act.executor import ExecResult


def test_failure_replaces_transcript_without_audio_or_model_retry(monkeypatch):
    planner = FakeProvider(script=['open "Microsoft Word"\n'])
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *_: planner)
    monkeypatch.setattr("freefall.server.dispatch.FAIL_FAST", True)

    async def missing(self, cmd, frame):
        return ExecResult(cmd, error="open_not_found")

    monkeypatch.setattr(WireSink, "execute", missing)

    async def go():
        async with client() as (ws, s):
            await send(ws, "input.text.append", text="Open Microsoft Word and create a document")
            async with asyncio.timeout(5):
                while True:
                    e = json.loads(await ws.recv())
                    assert e["type"] != "say"
                    if e["type"] == "live.transcript":
                        assert e["data"]["role"] == "agent"
                        assert "not found" in e["data"]["text"]
                        assert len(planner.calls) == 1
                        return

    asyncio.run(go())


def test_wait_on_held_page_waits_locally_without_ui_commands():
    async def go(recovered):
        s = SimpleNamespace(
            clock=SimpleNamespace(now=lambda: 1),
            mode="drive",
            local=False,
            scripted_ok=lambda _: True,
            validate_mode=lambda _: None,
            frame_hold=lambda _: ("loading", 1),
            ring=SimpleNamespace(wait_for=AsyncMock(return_value=recovered)),
            emit=AsyncMock(),
        )
        frame = SimpleNamespace(seq=1)
        r = await WireSink(s).execute(parse_line("wait 700"), frame)
        assert (r.error is None) == recovered
        assert s.ring.wait_for.call_args.args[1] == 6
        s.emit.assert_not_called()

    asyncio.run(go(True))
    asyncio.run(go(False))


def test_instant_missing_app_preserves_reason_without_planner(monkeypatch):
    def forbidden(*a, **kw):
        raise AssertionError("No planner should be initialized")

    monkeypatch.setattr("freefall.server.session.get_provider", forbidden)

    async def missing(self, cmd, frame):
        return ExecResult(cmd, error="open_not_found")

    monkeypatch.setattr(WireSink, "execute", missing)

    async def go():
        async with client() as (ws, s):
            await send(ws, "input.text.append", text="open MissingAppFixture")
            async with asyncio.timeout(3):
                while True:
                    e = json.loads(await ws.recv())
                    if e["type"] == "live.transcript":
                        assert "no app or folder" in e["data"]["text"]
                        assert s.last_receipt["planning_rounds"] == 0
                        assert s.last_receipt["summary"] == e["data"]["text"]
                        return

    asyncio.run(go())


def test_takeover_reports_why_instead_of_leaving_old_request(monkeypatch):
    async def go():
        async with client() as (ws, s):
            t = s.tasks.add("A running test", activate=True)
            s.current = t.id
            s.job = asyncio.create_task(asyncio.sleep(60))
            await send(ws, "computer.input.nack", scope="user-input", cmd_ids=[], released=[])
            async with asyncio.timeout(3):
                while True:
                    e = json.loads(await ws.recv())
                    if e["type"] == "live.transcript":
                        assert "mouse or keyboard input took control" in e["data"]["text"]
                        assert "mouse or keyboard" in s.last_receipt["summary"]
                        assert s.current is None
                        return

    asyncio.run(go())

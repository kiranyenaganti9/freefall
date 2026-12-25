import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from freefall.brain.loop import RunResult
from freefall.server import quick_commands
from freefall.server.session import Session
from test_server import client, send


@pytest.mark.parametrize(
    "text,kind", [("/help", "help"), ("Freefall status?", "status"), ("last result", "last"), ("/stop", "stop")]
)
def test_exact_aliases(text, kind):
    assert quick_commands.match(text) == kind


@pytest.mark.parametrize(
    "text",
    [
        "Create a file containing /stop",
        "stop after saving",
        "status of the license application",
        None,
        "last result and email it",
    ],
)
def test_task_text_is_not_misrouted(text):
    assert quick_commands.match(text) is None


def test_receipt_never_claims_independent_verification():
    r = quick_commands.receipt(1, RunResult("done", summary="Saved", turns=2, commands=4), 3.14)
    assert r["verification"] == "model_report" and r["seconds"] == 3.1
    assert "model report" in quick_commands.receipt_text(r)
    assert quick_commands.receipt(2, RunResult("asked", summary="Which folder?"), 1)["outcome"] == "needs_input"


def test_status_is_local_and_does_not_stop_an_active_task():
    s = SimpleNamespace(
        current=5,
        tasks=SimpleNamespace(get=lambda _: SimpleNamespace(title="Draft a document")),
        cfg=SimpleNamespace(provider="chatgpt:test"),
        mode="drive",
        emit=AsyncMock(),
        label=AsyncMock(),
        telemetry=None,
        stop=AsyncMock(),
    )
    r = asyncio.run(Session.quick_command(s, "/status"))
    assert "Draft a document" in r["text"]
    s.stop.assert_not_called()
    s.emit.assert_not_called()


def test_help_and_status_create_no_model_tasks(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("No model should be initialized")

    monkeypatch.setattr("freefall.server.session.get_provider", forbidden)

    async def go():
        async with client() as (ws, s):
            for text in ("/help", "Freefall status", "/stop"):
                await send(ws, "input.text.append", text=text)
                async with asyncio.timeout(2):
                    while True:
                        event = json.loads(await ws.recv())
                        if event["type"] == "ink.draw":
                            assert event["data"]["params"]["text"]
                            break
            assert not s.tasks.list()

    asyncio.run(go())


def test_model_result_receipt_is_available_without_another_model_call(monkeypatch):
    from freefall.providers.fake import FakeProvider
    from test_server import ack, until

    planner = FakeProvider(script=['done "Finished the local test"\n'])
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *_: planner)
    monkeypatch.setenv("FREEFALL_FAKE_ANSWERS", json.dumps({"step_done": 1, "risk": 0}))

    async def go():
        async with client() as (ws, s):
            await send(ws, "input.text.append", text="Describe this test")
            command = (await until(ws, "computer.commands"))["cmds"][0]
            await ack(ws, command)
            completed = await until(ws, "task.updated", state="done")
            r = await s.call("task_status", id=int(completed["task_id"]))
            assert r["receipt"]["planning_rounds"] == 1 and r["receipt"]["verification"] == "model_report"
            reply = await s.quick_command("/last")
            assert "Finished the local test" in reply["text"] and len(planner.calls) == 1

    asyncio.run(go())

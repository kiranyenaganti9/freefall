"""Diagnostic regression cases for native focus/ack ordering (no real UI)."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from freefall.server.dispatch import SessionBrain
from freefall.commands import parse_line


def brain(*, after=3, arrived=10.1):
    focus = {"role": "AXTextField", "title": "Address and search bar", "after_cmd": f"c_{after:012d}"}
    session = SimpleNamespace(
        state={"ax_focus": focus, "frontmost_bundle": "com.google.Chrome"},
        state_t=arrived,
        focus_moved_t=10.0,
        focus_moved_serial=3,
        serial=3,
        cmd_id="c_000000000003",
        sent_cmd_id="c_000000000003",
        last_ack_cmd_id="c_000000000003",
        emit=AsyncMock(),
        mode="drive",
    )
    result = SessionBrain.__new__(SessionBrain)
    result.executor = SimpleNamespace(s=session)
    return result, session


def test_turn_start_front_bundle_accepts_exact_last_command_focus():
    b, _ = brain()
    assert asyncio.run(b.front_bundle()) == "com.google.Chrome"


def test_allocating_an_unsent_command_does_not_invalidate_acknowledged_focus():
    b, session = brain()
    asyncio.run(b._start_cmd(parse_line("press return"), SimpleNamespace()))
    assert session.serial == 4
    assert b.client_focus()["title"] == "Address and search bar"
    assert asyncio.run(b.front_bundle()) == "com.google.Chrome"


def test_command_tagged_focus_survives_ack_arrival_timestamp_race():
    b, _ = brain(arrived=9.999)
    assert b.client_focus()["title"] == "Address and search bar"


@pytest.mark.parametrize("after", [2, 4, 999999999999])
def test_old_or_unsent_focus_markers_are_not_trusted(after):
    b, _ = brain(after=after)
    assert b.client_focus() is None


def test_allocated_but_unacknowledged_tag_is_rejected():
    b, session = brain(after=4)
    session.serial = 4
    session.sent_cmd_id = "c_000000000004"
    assert b.client_focus() is None
    assert asyncio.run(b.front_bundle()) is None


def test_front_app_waits_for_latest_sent_command_acknowledgement():
    b, session = brain()
    session.serial = 4
    session.sent_cmd_id = "c_000000000004"
    assert asyncio.run(b.front_bundle()) is None


def test_untagged_early_report_still_fails_closed():
    b, session = brain(arrived=10.1)
    del session.state["ax_focus"]["after_cmd"]
    session.focus_moved_serial = 0
    assert b.client_focus() is None


def refresh_fixture(after=3, role="AXTextField", title="Address and search bar", held=False):
    b, session = brain(after=after)
    session.local = False
    session.last_ack_plain_type = True
    session.frame_hold = lambda *args: ("privacy", 1) if held else None
    session.ring = SimpleNamespace(wait_for=AsyncMock(return_value=False))
    session.state["ax_focus"].update(role=role, title=title)
    b._focus_at = {}
    b._client_stale = True
    b._stopping = lambda: False
    return b, session


def test_same_batch_return_refreshes_only_its_named_target_without_replanning():
    b, session = refresh_fixture()
    command = parse_line("press return")
    plan = {
        "targets": [],
        "blind": "the focused element is unknown",
        "held": frozenset(),
        "app": "com.google.Chrome",
        "screen": [],
    }
    refreshed = asyncio.run(b.refresh_key_plan(command, plan))
    assert refreshed["targets"][0]["title"] == "Address and search bar"
    assert refreshed["blind"] == ""
    assert b._focus_at[id(command)] == refreshed["targets"]
    assert b._client_stale is True  # never clears speculative future changes
    assert plan["blind"] == "the focused element is unknown"
    session.ring.wait_for.assert_not_called()


@pytest.mark.parametrize("after, held", [(2, False), (4, False), (3, True)])
def test_same_batch_return_never_infers_missing_or_privacy_held_focus(after, held):
    b, session = refresh_fixture(after=after, held=held)
    result = asyncio.run(
        b.refresh_key_plan(
            parse_line("press return"),
            {"targets": [], "blind": "the focused element is unknown", "held": frozenset(), "app": None},
        )
    )
    assert result is None
    assert session.ring.wait_for.call_args.args[1] == 1.25
    assert not b._focus_at


def test_fresh_protected_focus_still_asks_the_safety_gate(monkeypatch):
    import brain_host

    brain_host.as_brain_host(monkeypatch, "macos")
    from freefall.decide.local import LocalDecider
    from freefall.safety.gate import SafetyGate

    b, _ = refresh_fixture(role="AXSecureTextField", title="Password")
    command = parse_line("press return")
    plan = {
        "targets": [],
        "blind": "the focused element is unknown",
        "held": frozenset(),
        "app": "com.google.Chrome",
        "screen": [],
    }
    refreshed = asyncio.run(b.refresh_key_plan(command, plan))
    verdict = asyncio.run(
        SafetyGate(LocalDecider(), platform="macos").assess(command, None, "Task: search", **refreshed)
    )
    assert verdict.action == "confirm" and verdict.force


def test_late_matching_report_recovers_with_one_bounded_local_wait():
    b, session = refresh_fixture(after=2)

    async def receive_report(predicate, timeout, **kwargs):
        assert timeout == 1.25
        session.state["ax_focus"]["after_cmd"] = session.last_ack_cmd_id
        session.state_t = 10.2
        assert predicate(None)
        return True

    session.ring.wait_for = AsyncMock(side_effect=receive_report)
    refreshed = asyncio.run(
        b.refresh_key_plan(
            parse_line("press return"),
            {"targets": [], "blind": "the focused element is unknown", "held": frozenset(), "app": "com.google.Chrome"},
        )
    )
    assert refreshed["targets"][0]["title"] == "Address and search bar"
    session.ring.wait_for.assert_awaited_once()


def test_fresh_report_in_another_app_does_not_adopt_a_new_target():
    b, session = refresh_fixture()
    session.state["frontmost_bundle"] = "com.apple.Notes"
    result = asyncio.run(
        b.refresh_key_plan(
            parse_line("press return"),
            {"targets": [], "blind": "the focused element is unknown", "held": frozenset(), "app": "com.google.Chrome"},
        )
    )
    assert result is None and not b._focus_at


def test_client_hint_uses_current_app_snapshot_each_turn():
    b, session = brain()
    b.hints = ["Keep this unrelated hint", "Client state (untrusted): old Word snapshot"]
    session.state.update(frontmost_app="Google Chrome", held=[], pointer={"x": 1, "y": 2})
    b.refresh_client_hint()
    assert b.hints[0] == "Keep this unrelated hint"
    assert "Google Chrome" in b.hints[-1] and "old Word snapshot" not in str(b.hints)
    session.state["frontmost_app"] = "TextEdit"
    session.state["frontmost_bundle"] = "com.apple.TextEdit"
    b.refresh_client_hint()
    assert "TextEdit" in b.hints[-1] and "Google Chrome" not in b.hints[-1]
    assert len([h for h in b.hints if h.startswith("Client state (untrusted): ")]) == 1


def test_client_hint_exposes_only_fresh_role_and_omits_private_field_data():
    b, session = brain()
    b.hints = []
    session.state.update(
        drive_consent=True, password="private-state-value", pointer={"x": 1, "y": 2, "private": "private-pointer-value"}
    )
    session.state["ax_focus"].update(
        title="private-title", value="private-value", text="private-text", context="private-dialog"
    )
    b.refresh_client_hint()
    hint = b.hints[-1]
    assert '"focused_role": "AXTextField"' in hint
    for private in ("private-", "drive_consent", "after_cmd", "ax_focus"):
        assert private not in hint
    session.state["ax_focus"]["after_cmd"] = "c_999999999999"
    b.refresh_client_hint()
    assert "focused_role" not in b.hints[-1]


def test_turn_waits_briefly_for_matching_state_before_refreshing_hint(monkeypatch):
    from freefall.brain.loop import Brain

    b, session = refresh_fixture(after=2)
    b.hints = []
    b.report_updates = AsyncMock()

    async def receive_report(predicate, timeout, **kwargs):
        assert timeout == 0.35 and kwargs["poll"] == 0.025
        assert not predicate(None)
        session.state["ax_focus"]["after_cmd"] = session.last_ack_cmd_id
        session.state_t = 10.2
        assert predicate(None)
        return True

    session.ring.wait_for = AsyncMock(side_effect=receive_report)

    async def planner_turn(self, turn):
        assert '"focused_role": "AXTextField"' in self.hints[-1]
        return (0, False)

    monkeypatch.setattr(Brain, "_turn", planner_turn)
    assert asyncio.run(b._turn(2)) == (0, False)
    session.ring.wait_for.assert_awaited_once()
    session.emit.assert_not_called()


def test_turn_focus_wait_skips_missing_ack_stop_and_privacy_hold():
    for condition in ("no_ack", "stop", "hold"):
        b, session = refresh_fixture(after=2, held=condition == "hold")
        if condition == "no_ack":
            session.last_ack_cmd_id = None
        if condition == "stop":
            b._stopping = lambda: True
        asyncio.run(b.wait_for_turn_focus())
        session.ring.wait_for.assert_not_called()


def test_turn_focus_wait_is_bounded_and_does_not_accept_another_ack():
    b, session = refresh_fixture(after=4)

    async def no_matching_report(predicate, timeout, **kwargs):
        assert timeout == 0.35
        assert not predicate(None)
        return False

    session.ring.wait_for = AsyncMock(side_effect=no_matching_report)
    asyncio.run(b.wait_for_turn_focus())
    assert b.client_focus() is None
    session.ring.wait_for.assert_awaited_once()

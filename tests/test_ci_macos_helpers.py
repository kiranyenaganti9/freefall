"""CI-only keychain isolation must never touch an owner's Mac or secrets."""

import importlib.util
import json
import os
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parent.parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "ci" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def keychain(monkeypatch, tmp_path):
    mod = load("macos_keychain")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("RUNNER_OS", "macOS")
    monkeypatch.setenv("RUNNER_ENVIRONMENT", "github-hosted")
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("GITHUB_ENV", str(tmp_path / "env"))
    return mod


@pytest.mark.parametrize(
    "field,value", [("GITHUB_ACTIONS", "false"), ("RUNNER_OS", "Linux"), ("RUNNER_ENVIRONMENT", "self-hosted")]
)
def test_keychain_rejects_non_disposable_hosts(keychain, monkeypatch, field, value):
    monkeypatch.setenv(field, value)
    keychain.security = Mock()
    with pytest.raises(RuntimeError):
        keychain.setup()
    keychain.security.assert_not_called()


def test_keychain_rejects_relative_directory(keychain, monkeypatch):
    monkeypatch.setenv("RUNNER_TEMP", "relative")
    with pytest.raises(RuntimeError):
        keychain.ci_paths()


def test_keychain_preserves_state_and_never_persists_password(keychain, monkeypatch, tmp_path, capsys):
    calls = []

    def security(*args):
        calls.append(args)
        if args == ("list-keychains", "-d", "user"):
            return '"/original/login.keychain-db" "path with spaces.keychain"'
        if args == ("default-keychain", "-d", "user"):
            return '"/original/login.keychain-db"'
        return ""

    monkeypatch.setattr(keychain, "security", security)
    monkeypatch.setattr(keychain.secrets, "token_hex", lambda _: "synthetic-test-only-password")
    keychain.setup()
    kc, state = keychain.ci_paths()
    saved = json.loads(state.read_text())
    assert saved["search"] == ["/original/login.keychain-db", "path with spaces.keychain"]
    assert saved["default"] == ["/original/login.keychain-db"]
    if os.name == "posix":
        assert state.stat().st_mode & 0o777 == 0o600
    assert "synthetic-test-only-password" not in state.read_text()
    assert "FREEFALL_KEYCHAIN_SERVICE=ai.freefall.ci.tests" in (tmp_path / "env").read_text()
    assert "::add-mask::synthetic-test-only-password" in capsys.readouterr().out
    keychain.cleanup()
    assert ("list-keychains", "-d", "user", "-s", *saved["search"]) in calls
    assert ("default-keychain", "-d", "user", "-s", saved["default"][0]) in calls
    assert ("delete-keychain", str(kc)) in calls
    assert not state.exists()


def test_keychain_never_overwrites_existing_state(keychain):
    _, state = keychain.ci_paths()
    state.write_text("existing")
    keychain.security = Mock()
    with pytest.raises(RuntimeError):
        keychain.setup()
    keychain.security.assert_not_called()
    assert state.read_text() == "existing"


def test_keychain_cleanup_without_setup_is_noop(keychain):
    keychain.security = Mock()
    keychain.cleanup()
    keychain.security.assert_not_called()


def test_failed_creation_never_deletes_an_unowned_keychain(keychain, monkeypatch):
    calls = []

    def security(*args):
        calls.append(args)
        if args[0] == "create-keychain":
            raise RuntimeError("synthetic failure")
        return '"/original/login.keychain-db"'

    monkeypatch.setattr(keychain, "security", security)
    with pytest.raises(RuntimeError):
        keychain.setup()
    keychain.cleanup()
    assert not any(c[0] == "delete-keychain" for c in calls)


def test_watchdog_preserves_the_test_exit_status(monkeypatch):
    mod = load("watch_macos")
    for field, value in [("GITHUB_ACTIONS", "true"), ("RUNNER_OS", "macOS"), ("RUNNER_ENVIRONMENT", "github-hosted")]:
        monkeypatch.setenv(field, value)
    proc = Mock()
    proc.wait.return_value = 7
    proc.poll.return_value = 7
    monkeypatch.setattr(mod.subprocess, "Popen", Mock(return_value=proc))
    monkeypatch.setattr(mod.sys, "argv", ["watch_macos.py", "make", "ci-swift"])
    assert mod.main() == 7
    mod.subprocess.Popen.assert_called_once_with(["make", "ci-swift"])
    proc.terminate.assert_not_called()


def test_watchdog_rejects_owner_machine(monkeypatch):
    mod = load("watch_macos")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(mod.subprocess, "Popen", Mock())
    with pytest.raises(SystemExit):
        mod.main()
    mod.subprocess.Popen.assert_not_called()


def test_watchdog_rejects_unexpected_commands(monkeypatch):
    mod = load("watch_macos")
    for field, value in [("GITHUB_ACTIONS", "true"), ("RUNNER_OS", "macOS"), ("RUNNER_ENVIRONMENT", "github-hosted")]:
        monkeypatch.setenv(field, value)
    monkeypatch.setattr(mod.sys, "argv", ["watch_macos.py", "unexpected-command"])
    monkeypatch.setattr(mod.subprocess, "Popen", Mock())
    with pytest.raises(SystemExit):
        mod.main()
    mod.subprocess.Popen.assert_not_called()


@pytest.mark.parametrize(
    "executable", ["/build/FreefallPackageTests", "/Xcode/usr/bin/swiftpm-testing", "/usr/bin/xctest"]
)
def test_watchdog_only_samples_its_test_process(monkeypatch, tmp_path, capsys, executable):
    mod = load("watch_macos")
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        if args[0] == "ps":
            return Mock(stdout=f"1 0 10:00 unrelated-process\n123 4 05:00 {executable}\n")
        Path(args[-1]).write_text("synthetic diagnostic stack")
        return Mock()

    monkeypatch.setattr(mod.subprocess, "run", run)
    mod.diagnose()
    output = capsys.readouterr().out
    assert "synthetic diagnostic stack" in output
    assert "unrelated-process" not in output
    assert calls[1][:3] == ["sample", "123", "3"]


def test_watchdog_stops_child_when_interrupted(monkeypatch):
    mod = load("watch_macos")
    for field, value in [("GITHUB_ACTIONS", "true"), ("RUNNER_OS", "macOS"), ("RUNNER_ENVIRONMENT", "github-hosted")]:
        monkeypatch.setenv(field, value)
    monkeypatch.setattr(mod.sys, "argv", ["watch_macos.py", "make", "ci-swift"])
    proc = Mock()
    proc.wait.side_effect = [KeyboardInterrupt(), 0]
    proc.poll.return_value = None
    monkeypatch.setattr(mod.subprocess, "Popen", Mock(return_value=proc))
    with pytest.raises(KeyboardInterrupt):
        mod.main()
    proc.terminate.assert_called_once()


def test_watchdog_finds_renamed_child_and_ignores_other_trees():
    mod = load("watch_macos")
    text = "10 1 05:00 make\n11 10 04:00 swift\n12 11 03:00 renamed-test-host\n99 1 02:00 unrelated\n"
    assert mod.sample_targets(text, 10) == [("12", "12 11 03:00 renamed-test-host")]


def test_watchdog_finds_truncated_and_orphan_test_hosts():
    mod = load("watch_macos")
    text = "123 1 05:00 FreefallPackageTe\n124 1 05:00 swiftpm-testing --library fixture\n"
    assert [pid for pid, _ in mod.sample_targets(text, 10)] == ["123", "124"]

"""Isolate headless Mac CI from the runner's possibly locked login keychain."""

import json
import os
from pathlib import Path
import secrets
import shlex
import subprocess
import sys


def security(*args):
    return subprocess.check_output(["security", *args], text=True, timeout=30).strip()


def ci_paths():
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("RUNNER_OS") != "macOS"
        or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
    ):
        raise RuntimeError("this helper is only for disposable GitHub-hosted Mac CI")
    temp = Path(os.environ["RUNNER_TEMP"])
    if not temp.is_absolute():
        raise RuntimeError("RUNNER_TEMP must be absolute")
    return temp / "freefall-test.keychain-db", temp / "freefall-keychain-state.json"


def setup():
    keychain, state_path = ci_paths()
    if keychain.exists() or state_path.exists():
        raise RuntimeError("refusing to replace existing CI keychain state")
    state = {
        "search": shlex.split(security("list-keychains", "-d", "user")),
        "default": shlex.split(security("default-keychain", "-d", "user")),
        "created": False,
    }
    state_path.write_text(json.dumps(state))
    state_path.chmod(0o600)
    password = secrets.token_hex(24)
    print(f"::add-mask::{password}", flush=True)
    security("create-keychain", "-p", password, str(keychain))
    state["created"] = True
    state_path.write_text(json.dumps(state))
    security("set-keychain-settings", "-lut", "3600", str(keychain))
    security("unlock-keychain", "-p", password, str(keychain))
    security("list-keychains", "-d", "user", "-s", str(keychain))
    security("default-keychain", "-d", "user", "-s", str(keychain))
    with open(os.environ["GITHUB_ENV"], "a") as env:
        env.write("FREEFALL_KEYCHAIN_SERVICE=ai.freefall.ci.tests\n")
    print("Isolated, unlocked test keychain ready (synthetic test items only).")


def cleanup():
    keychain, state_path = ci_paths()
    if not state_path.exists():
        return
    state = json.loads(state_path.read_text())
    security("list-keychains", "-d", "user", "-s", *state["search"])
    if state["default"]:
        security("default-keychain", "-d", "user", "-s", state["default"][0])
    if state["created"]:
        security("delete-keychain", str(keychain))
    state_path.unlink()
    print("Original keychain settings restored; disposable test keychain removed.")


if __name__ == "__main__":
    if sys.argv[1:] == ["setup"]:
        setup()
    elif sys.argv[1:] == ["cleanup"]:
        cleanup()
    else:
        raise SystemExit("usage: macos_keychain.py setup|cleanup")

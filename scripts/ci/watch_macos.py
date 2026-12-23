"""Keep Mac CI's existing time limit; emit stacks if a command stalls."""

import os
from pathlib import Path
import subprocess
import sys
import threading


def diagnose():
    print("\nMac CI diagnostic: command still running after five minutes", flush=True)
    result = subprocess.run(["ps", "-axo", "pid=,ppid=,etime=,comm="], capture_output=True, text=True, timeout=15)
    for line in result.stdout.splitlines():
        fields = line.split(maxsplit=3)
        if len(fields) != 4 or Path(fields[3]).name not in {
            "FreefallPackageTests",
            "FreefallPackageTests.xctest",
            "swiftpm-testing",
            "xctest",
        }:
            continue
        print(line, flush=True)
        pid = fields[0]
        out = Path(os.environ["RUNNER_TEMP"]) / f"freefall-sample-{pid}.txt"
        subprocess.run(["sample", pid, "3", "-file", str(out)], capture_output=True, timeout=15)
        if out.exists():
            print(out.read_text(), flush=True)


def main():
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("RUNNER_OS") != "macOS"
        or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
    ):
        raise SystemExit("this diagnostic wrapper is only for Mac CI")
    if sys.argv[1:] != ["make", "ci-swift"]:
        raise SystemExit("expected: make ci-swift")
    done = threading.Event()

    def watch():
        while not done.wait(300):
            try:
                diagnose()
            except (OSError, subprocess.TimeoutExpired) as exc:
                print(f"Mac CI sampling failed: {type(exc).__name__}", flush=True)

    proc = subprocess.Popen(["make", "ci-swift"])
    threading.Thread(target=watch, daemon=True).start()
    try:
        return proc.wait()
    finally:
        done.set()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    raise SystemExit(main())

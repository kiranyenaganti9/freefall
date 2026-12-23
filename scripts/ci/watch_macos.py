"""Keep Mac CI's existing time limit; emit stacks if a command stalls."""

import os
from pathlib import Path
import subprocess
import sys
import threading


def sample_targets(text, root_pid=None):
    records = {}
    for line in text.splitlines():
        fields = line.split(maxsplit=3)
        if len(fields) == 4 and fields[0].isdecimal() and fields[1].isdecimal():
            records[int(fields[0])] = (int(fields[1]), fields[3], line)
    family = {root_pid} if root_pid is not None else set()
    while True:
        expanded = family | {pid for pid, (parent, _, _) in records.items() if parent in family}
        if expanded == family:
            break
        family = expanded
    known = {
        pid
        for pid, (_, command, _) in records.items()
        if any(name in command for name in ("FreefallPackage", "swiftpm-test", "xctest", "swift-test"))
    }
    parents = {parent for parent, _, _ in records.values()}
    leaves = (family - parents) & records.keys()
    selected = known | leaves
    if not selected and root_pid in records:
        selected.add(root_pid)
    return [(str(pid), records[pid][2]) for pid in sorted(selected)[:6]]


def diagnose(root_pid=None):
    print("\nMac CI diagnostic: command still running after five minutes", flush=True)
    result = subprocess.run(
        ["ps", "-axww", "-o", "pid=,ppid=,etime=,comm="], capture_output=True, text=True, timeout=15
    )
    targets = sample_targets(result.stdout, root_pid)
    print(f"Mac CI diagnostic: {len(targets)} test/descendant processes selected", flush=True)
    for pid, line in targets:
        print(line, flush=True)
        out = Path(os.environ["RUNNER_TEMP"]) / f"freefall-sample-{pid}.txt"
        sampled = subprocess.run(["sample", pid, "3", "-file", str(out)], capture_output=True, text=True, timeout=15)
        if out.exists():
            print(out.read_text(), flush=True)
        else:
            print(f"sample {pid} returned {sampled.returncode}: {sampled.stderr}", flush=True)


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
                diagnose(proc.pid)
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

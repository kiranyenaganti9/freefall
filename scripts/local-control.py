import asyncio
import json
import sys
import time
from freefall.mcp import Bridge


async def main():
    args = sys.argv[1:]
    b = Bridge()
    try:
        await b.call("tasks")
        if b.local is not None:
            raise RuntimeError("Open the installed Freefall app first")
        if args == ["stop"]:
            r = await b.call("stop")
        elif len(args) == 1 and args[0] in {"status", "last", "help", "apps"}:
            r = await b.call("quick", text="/" + args[0])
        elif len(args) == 2 and args[0] == "status":
            r = await b.call("task_status", id=int(args[1]))
        else:
            instant_only = bool(args and args[0] == "--instant")
            if instant_only:
                args = args[1:]
            text = sys.stdin.read(8001).strip() if args == ["--stdin"] else " ".join(args)
            if not 0 < len(text) <= 2000:
                raise ValueError("Give a task of 1 to 2000 characters")
            r = await b.call("run_task", text=text, instant_only=instant_only)
            task_id = r.get("task_id", r.get("id"))
            started = time.monotonic()
            while task_id is not None and time.monotonic() - started < 150:
                r = await b.call("task_status", id=int(task_id))
                if r.get("state") not in ("active", "queued"):
                    break
                await asyncio.sleep(0.5)
        print(json.dumps(r, ensure_ascii=False))
    finally:
        await b.close()


try:
    asyncio.run(main())
except Exception as e:
    print(json.dumps({"error": str(e)}))
    sys.exit(1)

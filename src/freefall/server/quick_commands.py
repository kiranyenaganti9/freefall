"""Exact local commands: no planner, credentials, network, or OS input."""

ALIASES = {
    "/help": "help",
    "freefall help": "help",
    "/status": "status",
    "freefall status": "status",
    "/last": "last",
    "last result": "last",
    "freefall last result": "last",
    "/stop": "stop",
    "freefall stop": "stop",
    "/apps": "apps",
    "freefall apps": "apps",
}


def match(text):
    return ALIASES.get(" ".join(text.strip().casefold().rstrip(".?!").split())) if isinstance(text, str) else None


def receipt(task_id, result, elapsed):
    status = result.status
    return {
        "task_id": task_id,
        "outcome": "completed" if status == "done" else "needs_input" if status == "asked" else status,
        "summary": (result.summary or result.error or status)[:600],
        "seconds": round(max(0.0, elapsed), 1),
        "planning_rounds": result.turns,
        "commands": result.commands,
        "verification": "model_report" if status == "done" else "not_completed",
    }


def receipt_text(r):
    if not r:
        return "No task result is available in this connection yet."
    done_label = "Done (client report)" if r.get("verification") == "client_acknowledged" else "Done (model report)"
    label = {"completed": done_label, "needs_input": "Needs your input"}.get(
        r["outcome"], r["outcome"].replace("_", " ").capitalize()
    )
    metrics = ""
    if r.get("seconds") is not None:
        metrics = f" | {r['seconds']}s | {r['planning_rounds']} planning rounds | {r['commands']} commands"
    return f"{label}{metrics}\n{r.get('summary', '')}".strip()

"""Opt-in inventory of this backend host's standard macOS app folders.

This is discovery, not a promise that an app can launch or be controlled. It
never traverses user documents, launches processes, or reads credentials.
"""

import os
import plistlib
import sys
import unicodedata
from pathlib import Path
from typing import Iterable
from xml.parsers.expat import ExpatError

MAX_PLIST_BYTES = 1_048_576
MAX_APPS = 512


def enabled() -> bool:
    return os.environ.get("FREEFALL_APP_INVENTORY") == "1" and sys.platform == "darwin"


def standard_directories() -> tuple[Path, ...]:
    return (
        Path("/Applications"),
        Path("/Applications/Utilities"),
        Path("/System/Applications"),
        Path("/System/Applications/Utilities"),
        Path.home() / "Applications",
    )


def _text(value, limit=120) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join("".join(c for c in value if not unicodedata.category(c).startswith("C")).split())[:limit]


def inventory(directories: Iterable[Path] | None = None) -> list[dict]:
    """Return name, aliases, bundle_id and path records, only when enabled.

    Only immediate .app children are inspected. An unreadable or malformed
    Info.plist falls back to the bundle filename; no recursive search occurs.
    The optional directory list is for callers with a narrower scope and tests.
    """
    if not enabled():
        return []
    records = []
    seen = set()
    roots = standard_directories() if directories is None else directories
    for root in roots:
        root = Path(root)
        try:
            children = sorted(root.iterdir(), key=lambda p: p.name.casefold())
        except OSError:
            continue
        for app in children:
            if app.suffix.casefold() != ".app" or not app.is_dir():
                continue
            try:
                path = str(app.resolve(strict=True))
            except (OSError, RuntimeError):
                continue
            if path in seen:
                continue
            seen.add(path)
            info = {}
            try:
                info_path = app / "Contents" / "Info.plist"
                if info_path.resolve().is_relative_to(Path(path)) and info_path.stat().st_size <= MAX_PLIST_BYTES:
                    parsed = plistlib.loads(info_path.read_bytes())
                    if isinstance(parsed, dict):
                        info = parsed
            except (
                OSError,
                ValueError,
                TypeError,
                RuntimeError,
                OverflowError,
                ExpatError,
                plistlib.InvalidFileException,
            ):
                pass
            filename = _text(app.stem)
            display = _text(info.get("CFBundleDisplayName"))
            bundle_name = _text(info.get("CFBundleName"))
            name = filename or display or bundle_name
            if not name:
                continue
            aliases = list(dict.fromkeys(x for x in (filename, display, bundle_name) if x))
            records.append(
                {
                    "name": name,
                    "aliases": aliases,
                    "bundle_id": _text(info.get("CFBundleIdentifier"), 255),
                    "path": path,
                }
            )
            if len(records) >= MAX_APPS:
                break
        if len(records) >= MAX_APPS:
            break
    return sorted(records, key=lambda r: (r["name"].casefold(), r["path"]))


def planner_hint(max_chars=1200) -> str:
    """Concise actual app names; empty while disabled. No local paths sent."""
    if not enabled():
        return ""
    apps = inventory()
    common = {"textedit", "pages", "microsoft word", "word", "google chrome", "safari"}
    apps.sort(key=lambda a: (a["name"].casefold() not in common, a["name"].casefold()))
    prefix = "Discovered app names (untrusted metadata) on this backend host: "
    suffix = ". Partial list; other apps may exist. No launch or control verification."
    if not apps:
        return "No apps were discovered in this backend host's standard macOS app folders. Discovery is incomplete; do not invent an installed app."
    items = []
    for app in apps:
        text = app["name"]
        aliases = [n for n in app["aliases"] if n != text]
        if aliases:
            text += " (also named " + ", ".join(aliases) + ")"
        if len(prefix) + len("; ".join(items + [text])) + len(suffix) > max_chars:
            break
        items.append(text)
    if not items:
        return ""
    return prefix + "; ".join(items) + suffix


def render_apps(max_chars=3500) -> str:
    """Text for the local /apps shortcut; never invokes a model."""
    if not enabled():
        return "App inventory is off for this backend host."
    apps = inventory()
    if not apps:
        return "No apps found in this backend host's standard macOS app folders."
    lines = ["Apps found on this backend host (launch/control not verified):"]
    for app in apps:
        line = app["name"]
        if app["bundle_id"]:
            line += " [" + app["bundle_id"] + "]"
        if len("\n".join(lines + [line])) > max_chars:
            remaining = max_chars - len("\n".join(lines)) - 1
            if remaining > 0:
                lines.append("More apps omitted from this display."[:remaining])
            break
        lines.append(line)
    return "\n".join(lines)

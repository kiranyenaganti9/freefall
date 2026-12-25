import plistlib
from pathlib import Path

import pytest

from freefall.server import app_inventory as ai


def app(root, name, info=None):
    p = root / (name + ".app") / "Contents"
    p.mkdir(parents=True)
    if info is not None:
        (p / "Info.plist").write_bytes(plistlib.dumps(info, fmt=plistlib.FMT_BINARY))
    return p.parent


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setenv("FREEFALL_APP_INVENTORY", "1")
    monkeypatch.setattr(ai.sys, "platform", "darwin")


def test_disabled_inventory_does_not_touch_directories(monkeypatch):
    monkeypatch.delenv("FREEFALL_APP_INVENTORY", raising=False)
    monkeypatch.setattr(Path, "iterdir", lambda _: pytest.fail("disabled inventory scanned"))
    assert ai.inventory() == []
    assert ai.planner_hint() == ""
    assert "off" in ai.render_apps()


def test_non_macos_remains_disabled(monkeypatch):
    monkeypatch.setenv("FREEFALL_APP_INVENTORY", "1")
    monkeypatch.setattr(ai.sys, "platform", "linux")
    assert ai.inventory() == []
    assert ai.planner_hint() == ""


def test_one_level_inventory_and_allowlisted_metadata(tmp_path, enabled):
    app(
        tmp_path,
        "Microsoft Word",
        {
            "CFBundleDisplayName": "Word",
            "CFBundleName": "Microsoft Word",
            "CFBundleIdentifier": "com.microsoft.Word",
            "Secret": "never read into result",
        },
    )
    app(tmp_path / "Nested", "Hidden")
    (tmp_path / "Not An App").mkdir()
    records = ai.inventory([tmp_path])
    assert len(records) == 1
    assert records[0]["name"] == "Microsoft Word"
    assert records[0]["aliases"] == ["Microsoft Word", "Word"]
    assert records[0]["bundle_id"] == "com.microsoft.Word"
    assert records[0]["path"].endswith("Microsoft Word.app")
    assert set(records[0]) == {"name", "aliases", "bundle_id", "path"}


def test_malformed_metadata_falls_back_and_duplicate_roots_deduplicate(tmp_path, enabled):
    p = app(tmp_path, "TextEdit")
    (p / "Contents" / "Info.plist").write_bytes(b"not a plist")
    records = ai.inventory([tmp_path, tmp_path, tmp_path / "missing"])
    assert len(records) == 1
    assert records[0]["name"] == "TextEdit" and records[0]["bundle_id"] == ""


def test_hint_and_apps_are_bounded_and_do_not_send_paths(tmp_path, enabled, monkeypatch):
    for i in range(30):
        app(tmp_path, f"Example{i:02}", {"CFBundleIdentifier": f"org.example.app{i}"})
    monkeypatch.setattr(ai, "standard_directories", lambda: (tmp_path,))
    hint = ai.planner_hint(max_chars=180)
    assert str(tmp_path) not in hint
    assert "Example00" in hint
    assert "launch or control" in hint
    rendered = ai.render_apps(max_chars=180)
    assert len(hint) <= 180 and len(rendered) <= 180
    assert str(tmp_path) not in rendered


def test_names_are_single_line_and_non_string_fields_ignored(tmp_path, enabled):
    app(
        tmp_path,
        "Ordinary",
        {
            "CFBundleDisplayName": "alias\nwith\x01control",
            "CFBundleName": {"bad": "value"},
            "CFBundleIdentifier": ["bad"],
        },
    )
    record = ai.inventory([tmp_path])[0]
    assert record["aliases"] == ["Ordinary", "aliaswithcontrol"]
    assert record["bundle_id"] == ""


def test_broken_xml_and_out_of_bundle_metadata_are_not_followed(tmp_path, enabled):
    broken = app(tmp_path, "Broken")
    (broken / "Contents" / "Info.plist").write_bytes(b'<?xml version="1.0"?><plist><dict>')
    outside = tmp_path / "outside.plist"
    outside.write_bytes(plistlib.dumps({"CFBundleDisplayName": "Must not be included"}))
    linked = app(tmp_path, "Linked")
    (linked / "Contents" / "Info.plist").symlink_to(outside)
    records = ai.inventory([tmp_path])
    assert [r["name"] for r in records] == ["Broken", "Linked"]
    assert all(r["aliases"] == [r["name"]] for r in records)

import pytest
from freefall.instant import match, plan


@pytest.mark.parametrize(
    "text,keys",
    [
        ("new text document", ("cmd", "n")),
        ("Please create a new text document.", ("cmd", "n")),
        ("save this document", ("cmd", "s")),
        ("Freefall save the document please", ("cmd", "s")),
    ],
)
def test_textedit_phrases_use_existing_key_command_path(text, keys):
    intent = match(text, platform="macos", app="TextEdit")
    assert intent.kind == "press" and intent.keys == keys
    assert plan(intent, 1280, 720) == ["press " + "+".join(keys)]


@pytest.mark.parametrize("app", [None, "Google Chrome", "Pages", "Microsoft Word", "TextEdit Helper"])
def test_editor_alias_does_not_act_in_another_or_unknown_app(app):
    assert match("new text document", platform="macos", app=app) is None
    assert match("save this document", platform="macos", app=app) is None


@pytest.mark.parametrize(
    "text",
    [
        "new text document and write hello",
        "save this document as report.txt",
        "save this document then email it",
        "create a new text document containing my name",
    ],
)
def test_compound_document_requests_stay_with_planner(text):
    assert match(text, platform="macos", app="TextEdit") is None


def test_shortcuts_are_not_assumed_to_work_on_other_platforms():
    assert match("new text document", platform="windows", app="TextEdit") is None


@pytest.mark.parametrize(
    "task_args",
    [
        {"text": "write a novel", "instant_only": True},
        {"text": "save this document", "instant_only": "yes"},
        {"text": "save this document", "instant_only": True, "provider": "chatgpt:test"},
    ],
)
def test_instant_only_rejects_without_initializing_a_planner(monkeypatch, task_args):
    import asyncio
    from freefall.config import Config
    from freefall.server.session import Session

    def forbidden(*a, **kw):
        raise AssertionError("No model should be initialized")

    monkeypatch.setattr("freefall.server.session.get_provider", forbidden)

    async def go():
        s = Session(Config(provider="chatgpt:test", decider="local"))
        with pytest.raises(ValueError):
            await s.start(**task_args)
        assert not s.tasks.list()
        await s.close()

    asyncio.run(go())

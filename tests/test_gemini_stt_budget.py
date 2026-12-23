"""Synthetic audio and mocked HTTP only: never captures or sends real speech."""

import asyncio
import json

import httpx
import pytest

from freefall.audio import stt
from freefall.providers.gemini import output_budget


@pytest.mark.parametrize(
    ("model", "thinking"),
    [
        ("gemini-2.5-flash", {"thinkingBudget": 0}),
        ("gemini-3.5-flash-lite", {"thinkingLevel": "minimal"}),
        ("gemini-3.8-flash", {"thinkingLevel": "low"}),
        ("gemini-4-hydrogen", {"thinkingLevel": "low"}),
        ("gemini-2.5-pro", None),
    ],
)
def test_transcription_reserves_visible_output_after_thinking(monkeypatch, model, thinking):
    requests = []

    def reply(request):
        requests.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"thought": True, "text": "hidden"}, {"text": "hello"}]}}]},
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as c:
            monkeypatch.setattr(stt, "client", lambda _: c)
            transcriber = stt.GeminiTranscription(model, "test-key", "https://example.invalid/v1beta")
            assert await transcriber.transcribe(bytes(1600), 16000) == "hello"

    asyncio.run(run())
    gen = requests[0]["generationConfig"]
    assert gen.get("thinkingConfig") == thinking
    assert gen["maxOutputTokens"] == output_budget(256, thinking)


def test_transcription_retries_unsupported_thinking_once_and_remembers_success(monkeypatch):
    requests = []

    def reply(request):
        payload = json.loads(request.content)
        requests.append(payload)
        if "thinkingConfig" in payload["generationConfig"]:
            return httpx.Response(400, json={"error": {"message": "unsupported thinking configuration"}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "hello"}]}}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as c:
            monkeypatch.setattr(stt, "client", lambda _: c)
            t = stt.GeminiTranscription("gemini-3.5-flash-lite", "test-key", "https://example.invalid/v1beta")
            assert await t.transcribe(bytes(1600), 16000) == "hello"
            assert await t.transcribe(bytes(1600), 16000) == "hello"

    asyncio.run(run())
    assert len(requests) == 3
    assert requests[0]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "minimal"}
    for request in requests[1:]:
        assert "thinkingConfig" not in request["generationConfig"]
        assert request["generationConfig"]["maxOutputTokens"] == output_budget(256, None)


@pytest.mark.parametrize("status,expected_calls", [(400, 2), (401, 1), (429, 1), (500, 1)])
def test_transcription_does_not_retry_indefinitely_or_retry_other_http_errors(monkeypatch, status, expected_calls):
    requests = []

    def reply(request):
        requests.append(json.loads(request.content))
        return httpx.Response(status, json={"error": {"message": "request rejected"}})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as c:
            monkeypatch.setattr(stt, "client", lambda _: c)
            t = stt.GeminiTranscription("gemini-3.5-flash-lite", "test-key", "https://example.invalid/v1beta")
            with pytest.raises(RuntimeError, match=f"STT HTTP {status}"):
                await t.transcribe(bytes(1600), 16000)

    asyncio.run(run())
    assert len(requests) == expected_calls


@pytest.mark.parametrize("fallback_status,fallback_text", [(200, ""), (500, "")])
def test_unsuccessful_fallback_does_not_change_future_thinking(monkeypatch, fallback_status, fallback_text):
    requests = []

    def reply(request):
        payload = json.loads(request.content)
        requests.append(payload)
        if "thinkingConfig" in payload["generationConfig"]:
            return httpx.Response(400, json={"error": {"message": "unsupported thinking configuration"}})
        return httpx.Response(
            fallback_status,
            json={"candidates": [{"content": {"parts": [{"text": fallback_text}]}}]},
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as c:
            monkeypatch.setattr(stt, "client", lambda _: c)
            t = stt.GeminiTranscription("gemini-3.5-flash-lite", "test-key", "https://example.invalid/v1beta")
            for _ in range(2):
                if fallback_status >= 400:
                    with pytest.raises(RuntimeError, match="STT HTTP 500"):
                        await t.transcribe(bytes(1600), 16000)
                else:
                    assert await t.transcribe(bytes(1600), 16000) == ""
                assert t.thinking == {"thinkingLevel": "minimal"}

    asyncio.run(run())
    assert len(requests) == 4

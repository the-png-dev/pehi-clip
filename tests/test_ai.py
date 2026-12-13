"""Client IA : contrat OpenCode Go, JSON robuste, erreurs lisibles."""

from __future__ import annotations

import httpx
import pytest

from pehi.ai import AiClient, parse_json_loose
from pehi.errors import AiError


class FakeResponse:
    def __init__(self, payload: dict | None = None, status: int = 200, text: str = ""):
        self._payload = payload or {}
        self.status_code = status
        self.text = text

    def json(self) -> dict:
        if not self._payload:
            raise ValueError("pas de JSON")
        return self._payload


def _completion(content: str) -> dict:
    return {
        "choices": [{"message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 42, "completion_tokens": 7},
    }


@pytest.fixture
def go_settings(settings):
    settings.ai_provider = "opencode-go"
    settings.opencode_api_key = "sk-test"
    settings.ai_model = "deepseek-v4.1-flash"
    return settings


def test_parse_json_loose_tolere_les_fences() -> None:
    assert parse_json_loose('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_loose('Voici : {"a": {"b": 2}} — voilà.') == {"a": {"b": 2}}


def test_parse_json_loose_refuse_le_bruit() -> None:
    with pytest.raises(AiError):
        parse_json_loose("je ne peux pas répondre")


def test_chat_json_envoie_le_contrat_go(monkeypatch, go_settings) -> None:
    captured: dict = {}

    def fake_post(url, headers, json, timeout):  # noqa: A002 - signature httpx
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        captured["timeout"] = timeout
        return FakeResponse(_completion('{"ok": true}'))

    monkeypatch.setattr(httpx, "post", fake_post)
    client = AiClient(go_settings)
    assert client.chat_json("système", "utilisateur") == {"ok": True}

    assert captured["url"] == (
        "https://opencode.ai/inference/go/openai/v1/chat/completions"
    )
    assert captured["headers"]["Authorization"] == "Bearer sk-test"
    assert captured["headers"]["x-opencode-session"].startswith("pehi-deepseek-v4.1-flash-")
    assert captured["json"]["model"] == "deepseek-v4.1-flash"
    assert captured["json"]["reasoning_effort"] == "none"
    assert captured["json"]["response_format"] == {"type": "json_object"}
    assert client.usage == {"requests": 1, "prompt_tokens": 42, "completion_tokens": 7}


def test_chat_rejoue_sans_effort_si_refuse(monkeypatch, go_settings) -> None:
    calls: list[dict] = []

    def fake_post(url, headers, json, timeout):  # noqa: A002
        calls.append(json)
        if len(calls) == 1:
            return FakeResponse(
                {}, status=400, text='{"error":"unknown field reasoning_effort"}'
            )
        return FakeResponse(_completion('{"ok": true}'))

    monkeypatch.setattr(httpx, "post", fake_post)
    client = AiClient(go_settings)
    assert client.chat_json("s", "u") == {"ok": True}
    assert "reasoning_effort" in calls[0]
    assert "reasoning_effort" not in calls[1]
    assert client._effort is None


def test_cle_refusee_message_clair(monkeypatch, go_settings) -> None:
    monkeypatch.setattr(
        httpx, "post", lambda *args, **kwargs: FakeResponse({}, status=401, text="non")
    )
    with pytest.raises(AiError, match="clé refusée"):
        AiClient(go_settings).chat_json("s", "u")


def test_contenu_vide_explique_le_raisonnement(monkeypatch, go_settings) -> None:
    payload = {
        "choices": [
            {"message": {"content": "", "reasoning_content": "je réfléchis encore"}}
        ],
        "usage": {},
    }
    monkeypatch.setattr(httpx, "post", lambda *args, **kwargs: FakeResponse(payload))
    with pytest.raises(AiError, match="aucun contenu final"):
        AiClient(go_settings).chat_json("s", "u")

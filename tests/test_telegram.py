from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main
from app.store import Store
from app.telegram import TelegramBridge, TelegramPoller


def fresh_store(tmp_path: Path) -> Store:
    return Store(tmp_path / "test.db")


def update(text: str, chat_id: int = 555) -> dict:
    return {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "chat": {"id": chat_id, "type": "private"},
            "from": {"id": chat_id},
            "date": 1,
            "text": text,
        },
    }


def test_dry_run_answers_text_question_and_audits(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    result = TelegramBridge(store).handle_update(update("What is the status of routes today?"))
    assert result["ok"] is True
    assert result["dry_run"] is True
    assert result["sent"] is False
    assert result["intent"] == "routes_today"
    assert "active trip" in result["reply"]
    events = store.events(event_type="executive.question_answered")
    assert events and events[0]["payload"]["channel"] == "telegram"
    assert events[0]["actor_id"] == "telegram:555"


def test_start_command_returns_help(tmp_path: Path) -> None:
    result = TelegramBridge(fresh_store(tmp_path)).handle_update(update("/start"))
    assert "Fleet CEO Assistant" in result["reply"]
    assert result["sent"] is False


def test_voice_message_answered_honestly_in_dry_run(tmp_path: Path) -> None:
    message = {
        "update_id": 2,
        "message": {
            "message_id": 2,
            "chat": {"id": 555, "type": "private"},
            "date": 1,
            "voice": {"file_id": "abc", "duration": 3},
        },
    }
    result = TelegramBridge(fresh_store(tmp_path)).handle_update(message)
    assert "dry run" in result["reply"]


def test_voice_note_transcribed_and_answered(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    sent: list[tuple[str, str]] = []
    bridge = TelegramBridge(
        store,
        token="test-token-not-real",
        allowed_chat_ids={"555"},
        send=lambda chat_id, text: sent.append((chat_id, text)),
        download_voice=lambda file_id: b"fake-ogg-bytes",
        transcribe=lambda audio: "What is the status of routes today?",
    )
    message = {
        "update_id": 3,
        "message": {
            "message_id": 3,
            "chat": {"id": 555, "type": "private"},
            "date": 1,
            "voice": {"file_id": "abc", "duration": 3},
        },
    }
    result = bridge.handle_update(message)
    assert result["sent"] is True
    assert result["intent"] == "routes_today"
    assert 'Heard: "What is the status of routes today?"' in result["reply"]
    assert sent and "active trip" in sent[0][1]
    events = store.events(event_type="executive.question_answered")
    assert events and events[0]["payload"]["channel"] == "telegram_voice"


def test_voice_transcription_failure_is_honest(tmp_path: Path) -> None:
    def broken(_audio: bytes) -> str:
        raise RuntimeError("model unavailable")

    bridge = TelegramBridge(
        fresh_store(tmp_path),
        token="test-token-not-real",
        allowed_chat_ids={"555"},
        send=lambda chat_id, text: None,
        download_voice=lambda file_id: b"fake-ogg-bytes",
        transcribe=broken,
    )
    message = {
        "update_id": 4,
        "message": {
            "message_id": 4,
            "chat": {"id": 555, "type": "private"},
            "date": 1,
            "voice": {"file_id": "abc", "duration": 3},
        },
    }
    result = bridge.handle_update(message)
    assert "Voice transcription failed" in result["reply"]
    assert "please type the question" in result["reply"]


def test_decode_audio_returns_16khz_float_samples() -> None:
    import io
    import wave

    import pytest

    pytest.importorskip("av")
    pytest.importorskip("numpy")

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * 8000)  # 0.5 s of silence at 16 kHz
    samples = TelegramBridge._decode_audio(buffer.getvalue())
    assert len(samples) == 8000
    assert str(samples.dtype) == "float32"


def test_live_mode_requires_whitelisted_chat(tmp_path: Path) -> None:
    sent: list[tuple[str, str]] = []
    bridge = TelegramBridge(
        fresh_store(tmp_path),
        token="test-token-not-real",
        allowed_chat_ids={"999"},
        send=lambda chat_id, text: sent.append((chat_id, text)),
    )
    blocked = bridge.handle_update(update("Any overdue maintenance?", chat_id=555))
    assert blocked["ignored"] is True
    assert blocked["reason"] == "chat_not_allowed"
    assert sent == []

    allowed = bridge.handle_update(update("Any overdue maintenance?", chat_id=999))
    assert allowed["sent"] is True
    assert sent and sent[0][0] == "999"


def test_webhook_endpoint_dry_run_and_secret(monkeypatch) -> None:
    client = TestClient(main.app)
    response = client.post("/v1/channels/telegram/webhook", json=update("How many buses are in service?"))
    assert response.status_code == 200
    body = response.json()
    assert body["dry_run"] is True
    assert body["sent"] is False

    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "sandbox-secret")
    forbidden = client.post("/v1/channels/telegram/webhook", json=update("/start"))
    assert forbidden.status_code == 403
    allowed = client.post(
        "/v1/channels/telegram/webhook",
        json=update("/start"),
        headers={"X-Telegram-Bot-Api-Secret-Token": "sandbox-secret"},
    )
    assert allowed.status_code == 200


def test_status_endpoint_never_returns_token(monkeypatch) -> None:
    client = TestClient(main.app)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token-not-real")
    body = client.get("/v1/channels/telegram/status").json()
    assert body["configured"] is True
    assert body["dry_run"] is False
    assert body["token_value_returned"] is False
    assert "test-token-not-real" not in str(body)


def test_poller_processes_updates_and_advances_offset(tmp_path: Path) -> None:
    sent: list[tuple[str, str]] = []
    bridge = TelegramBridge(
        fresh_store(tmp_path),
        token="test-token-not-real",
        allowed_chat_ids={"555"},
        send=lambda chat_id, text: sent.append((chat_id, text)),
    )
    updates = [update("What is the status of routes today?"), update("/start")]
    updates[0]["update_id"] = 10
    updates[1]["update_id"] = 11
    calls: list[int] = []

    def fetch(offset: int, timeout: int) -> list[dict]:
        calls.append(offset)
        return [item for item in updates if item["update_id"] >= offset]

    poller = TelegramPoller(bridge, fetch_updates=fetch, delete_webhook=lambda: None)
    handled = poller.poll_once()
    assert len(handled) == 2
    assert poller.offset == 12
    assert poller.poll_once() == []
    assert len(sent) == 2
    assert calls == [0, 12]

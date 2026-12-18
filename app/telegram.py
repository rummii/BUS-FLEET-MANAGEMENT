"""Telegram channel for the CEO assistant.

A thin channel layer: Telegram messages are mapped to the same read-only
`ExecutiveAssistant` used by `/v1/executive/ask`, and the reply is sent back via the
Telegram Bot API. The bridge holds no fleet data of its own and cannot write to the
database beyond the audit trail.

Configuration (environment, never hard-coded):
    TELEGRAM_BOT_TOKEN          bot token from BotFather; when absent the bridge runs
                                in dry-run mode and only returns the reply it would send
    TELEGRAM_ALLOWED_CHAT_IDS   comma-separated chat IDs allowed to ask; required in
                                live mode (a public bot must never answer strangers)
    TELEGRAM_WEBHOOK_SECRET     optional secret token Telegram echoes in the
                                X-Telegram-Bot-Api-Secret-Token header
    STT_MODEL                   local whisper model for voice notes (default "base")

Voice notes are downloaded from Telegram, transcribed locally (faster-whisper) and
answered by the same assistant. The transcript is shown back to the sender. If speech
to text is unavailable the bridge says so honestly instead of guessing.
"""
from __future__ import annotations

import io
import json
import os
import urllib.request
from typing import Any

from .executive import ExecutiveAssistant
from .store import Store

HELP_TEXT = (
    "Fleet CEO Assistant. Ask about operations, revenue, maintenance, buses, bookings or finance.\n"
    "Examples:\n"
    "  What is the status of routes today?\n"
    "  How much revenue did we record?\n"
    "  Any overdue maintenance?\n"
    "  Are the books balanced?\n"
    "You can type or send a voice note. Answers are read-only and come from live data; unknown stays unknown."
)

_WHISPER_MODEL: Any = None


class TelegramBridge:
    def __init__(
        self,
        store: Store,
        *,
        token: str | None = None,
        allowed_chat_ids: set[str] | None = None,
        send: Any = None,
        transcribe: Any = None,
        download_voice: Any = None,
        llm: Any = None,
    ) -> None:
        self.store = store
        self.token = token or None
        self.allowed_chat_ids = allowed_chat_ids or set()
        self._send = send or self._send_via_api
        self._transcribe = transcribe or self._transcribe_local
        self._download_voice = download_voice or self._download_voice_via_api
        self.assistant = ExecutiveAssistant(store, llm=llm)

    @property
    def live(self) -> bool:
        return bool(self.token)

    def handle_update(self, update: dict[str, Any]) -> dict[str, Any]:
        message = update.get("message") or update.get("edited_message") or {}
        chat_id = str((message.get("chat") or {}).get("id") or "")
        if not chat_id:
            return {"ok": True, "ignored": True, "reason": "no_message"}

        if self.live and chat_id not in self.allowed_chat_ids:
            return {"ok": True, "ignored": True, "reason": "chat_not_allowed", "chat_id": chat_id}

        voice = message.get("voice") or message.get("audio")
        if voice:
            return self._handle_voice(chat_id, voice)

        text = str(message.get("text") or "").strip()
        if not text:
            reply = "I can only read text messages and voice notes for now."
            return self._reply(chat_id, reply, sent=self.live)

        if text.startswith("/start") or text.startswith("/help"):
            return self._reply(chat_id, HELP_TEXT, sent=self.live)

        result = self.assistant.ask(text[:500])
        self._audit(chat_id, result, text, channel="telegram")
        return self._reply(chat_id, self._format_reply(result), sent=self.live, intent=result["intent"])

    # ---------- voice ----------

    def _handle_voice(self, chat_id: str, voice: dict[str, Any]) -> dict[str, Any]:
        if not self.live:
            reply = "Voice notes need the live Telegram connection to download the audio; in dry run please type the question."
            return self._reply(chat_id, reply, sent=False)
        file_id = str(voice.get("file_id") or "")
        if not file_id:
            return self._reply(chat_id, "The voice note has no file id; nothing was transcribed.", sent=True)
        try:
            audio = self._download_voice(file_id)
            transcript = str(self._transcribe(audio)).strip()
        except Exception as error:  # honest failure; never invent a transcript
            return self._reply(
                chat_id,
                f"Voice transcription failed ({type(error).__name__}); please type the question.",
                sent=True,
            )
        if not transcript:
            return self._reply(chat_id, "The voice note could not be transcribed clearly; please type the question.", sent=True)
        result = self.assistant.ask(transcript[:500])
        self._audit(chat_id, result, transcript, channel="telegram_voice")
        reply = 'Heard: "' + transcript + '"\n\n' + self._format_reply(result)
        return self._reply(chat_id, reply, sent=True, intent=result["intent"])

    def _download_voice_via_api(self, file_id: str) -> bytes:
        if not self.token:
            raise RuntimeError("telegram token not configured")
        payload = json.dumps({"file_id": file_id}).encode("utf-8")
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{self.token}/getFile",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=15) as response:
            info = json.loads(response.read().decode("utf-8"))
        file_path = (info.get("result") or {}).get("file_path")
        if not file_path:
            raise RuntimeError("telegram file path missing")
        with urllib.request.urlopen(f"https://api.telegram.org/file/bot{self.token}/{file_path}", timeout=30) as audio:
            return audio.read()

    def _transcribe_local(self, audio: bytes) -> str:
        global _WHISPER_MODEL
        try:
            from faster_whisper import WhisperModel
        except ImportError as error:
            raise RuntimeError("local speech-to-text is not installed") from error
        if _WHISPER_MODEL is None:
            _WHISPER_MODEL = WhisperModel(os.getenv("STT_MODEL", "base"), device="cpu", compute_type="int8")
        samples = self._decode_audio(audio)
        segments, _info = _WHISPER_MODEL.transcribe(samples)
        return " ".join(segment.text.strip() for segment in segments).strip()

    @staticmethod
    def _decode_audio(audio: bytes) -> Any:
        """Decode compressed audio to 16 kHz mono float32 samples.

        Decoding here (instead of letting whisper call PyAV) keeps us working across
        PyAV API changes such as the removed `metadata_errors` argument.
        """
        import av
        import numpy as np

        with av.open(io.BytesIO(audio), mode="r") as container:
            stream = container.streams.audio[0]
            resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
            frames = []
            for frame in container.decode(stream):
                frames.extend(resampler.resample(frame))
            frames.extend(resampler.resample(None))
        if not frames:
            return np.zeros(0, dtype=np.float32)
        pcm = np.concatenate([frame.to_ndarray().reshape(-1) for frame in frames])
        return pcm.astype(np.float32) / 32768.0

    # ---------- shared helpers ----------

    def _audit(self, chat_id: str, result: dict[str, Any], question: str, *, channel: str) -> None:
        self.store.audit(
            "executive.question_answered",
            actor=f"telegram:{chat_id}",
            payload={
                "channel": channel,
                "intent": result["intent"],
                "question": question[:300],
                "tools": result["evidence"]["tools"],
                "read_only": True,
            },
        )

    def _format_reply(self, result: dict[str, Any]) -> str:
        lines = [str(result.get("answer") or "Not recorded.")]
        extra = [str(line) for line in result.get("lines", [])[1:]]
        if extra:
            lines += ["", *extra]
        unknowns = result.get("unknowns") or []
        if unknowns:
            lines += ["", "Unknown (not zero): " + ", ".join(map(str, unknowns))]
        tools = (result.get("evidence") or {}).get("tools") or []
        if tools:
            lines += ["", "Source: " + ", ".join(tools) + " · read-only, not an approval"]
        return "\n".join(lines)[:3900]

    def _reply(self, chat_id: str, text: str, *, sent: bool, intent: str | None = None) -> dict[str, Any]:
        response: dict[str, Any] = {"ok": True, "chat_id": chat_id, "reply": text, "sent": False, "dry_run": not self.live}
        if intent:
            response["intent"] = intent
        if sent:
            try:
                self._send(chat_id, text)
                response["sent"] = True
            except Exception as error:  # never leak the token in the error text
                response["ok"] = False
                response["send_error"] = type(error).__name__
        return response

    def _send_via_api(self, chat_id: str, text: str) -> None:
        if not self.token:
            raise RuntimeError("telegram token not configured")
        payload = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{self.token}/sendMessage",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            response.read()


class TelegramPoller:
    """Long-polling runner: fetches updates from Telegram and feeds the bridge.

    Polling avoids needing a public webhook URL or tunnel, which is the reliable
    choice for a local sandbox. A webhook and polling must not run at the same time
    (Telegram rejects getUpdates while a webhook is set), so start() removes it.
    """

    def __init__(self, bridge: TelegramBridge, *, timeout: int = 25, fetch_updates: Any = None, delete_webhook: Any = None) -> None:
        self.bridge = bridge
        self.timeout = timeout
        self.offset = 0
        self._fetch = fetch_updates or self._fetch_via_api
        self._delete_webhook = delete_webhook or self._delete_webhook_via_api

    def _request(self, method: str, payload: dict[str, Any], timeout: int = 35) -> dict[str, Any]:
        token = self.bridge.token
        if not token:
            raise RuntimeError("telegram token not configured")
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/{method}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    def _fetch_via_api(self, offset: int, timeout: int) -> list[dict[str, Any]]:
        data = self._request("getUpdates", {"offset": offset, "timeout": timeout}, timeout=timeout + 10)
        return list(data.get("result") or [])

    def _delete_webhook_via_api(self) -> None:
        self._request("deleteWebhook", {})

    def poll_once(self) -> list[dict[str, Any]]:
        updates = self._fetch(self.offset, self.timeout)
        handled = []
        for update in updates:
            self.offset = max(self.offset, int(update.get("update_id") or 0) + 1)
            handled.append(self.bridge.handle_update(update))
        return handled

    def run_forever(self) -> None:
        import time

        try:
            self._delete_webhook()
        except Exception:
            pass
        while True:
            try:
                self.poll_once()
            except Exception:
                time.sleep(5)

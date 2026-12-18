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
"""
from __future__ import annotations

import json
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
    "Answers are read-only and come from live data; unknown stays unknown."
)


class TelegramBridge:
    def __init__(
        self,
        store: Store,
        *,
        token: str | None = None,
        allowed_chat_ids: set[str] | None = None,
        send: Any = None,
    ) -> None:
        self.store = store
        self.token = token or None
        self.allowed_chat_ids = allowed_chat_ids or set()
        self._send = send or self._send_via_api
        self.assistant = ExecutiveAssistant(store)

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

        if message.get("voice") or message.get("audio"):
            reply = "Voice messages are not transcribed yet. Please type the question; the answer stays read-only."
            return self._reply(chat_id, reply, sent=self.live)

        text = str(message.get("text") or "").strip()
        if not text:
            reply = "I can only read text messages for now."
            return self._reply(chat_id, reply, sent=self.live)

        if text.startswith("/start") or text.startswith("/help"):
            return self._reply(chat_id, HELP_TEXT, sent=self.live)

        result = self.assistant.ask(text[:500])
        self.store.audit(
            "executive.question_answered",
            actor=f"telegram:{chat_id}",
            payload={
                "channel": "telegram",
                "intent": result["intent"],
                "question": text[:300],
                "tools": result["evidence"]["tools"],
                "read_only": True,
            },
        )
        reply = self._format_reply(result)
        return self._reply(chat_id, reply, sent=self.live, intent=result["intent"])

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

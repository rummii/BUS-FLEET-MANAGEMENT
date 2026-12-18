"""LLM adapter for the CEO assistant (OpenAI-compatible chat APIs).

Works with DeepSeek, Ollama (local, free) or any OpenAI-compatible endpoint configured
by `LLM_BASE_URL` / `LLM_MODEL` / `LLM_API_KEY`.

The model is used for two narrow jobs:
  1. routing: choose which read-only tools a question needs (validated against the
     catalog; unknown tool names are discarded);
  2. phrasing: turn the tool results into a short sentence.

It never receives database access and never runs SQL. Every number in the final answer
also appears in the deterministic tool lines returned alongside it. Without an API key
the assistant falls back to the local rules engine.
"""
from __future__ import annotations

import json
import urllib.request
from typing import Any

ROUTING_SYSTEM = (
    "You route a fleet CEO's question to read-only data tools. "
    "Call only the tools that are needed; call none if the question is unrelated. "
    "Never invent data or tool names."
)

PHRASING_SYSTEM = (
    "You summarise fleet data for a CEO using ONLY the provided tool results. "
    "Never invent numbers, names or statuses. Never call something overdue, due, paid or approved "
    "unless the tool results literally say so. If a value is missing say it is not recorded. "
    "Never say a payment, approval or release happened. Keep it to two short sentences."
)


class OpenAICompatibleClient:
    def __init__(
        self,
        *,
        api_key: str,
        model: str = "deepseek-chat",
        base_url: str = "https://api.deepseek.com",
        timeout: int = 60,
    ) -> None:
        if not api_key:
            raise ValueError("api_key required")
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    # ---------- transport (injectable for tests) ----------

    def _chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": 0.2}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        request = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    @staticmethod
    def _message(data: dict[str, Any]) -> dict[str, Any]:
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("llm returned no choices")
        return choices[0].get("message") or {}

    # ---------- assistant interface ----------

    def route(self, question: str, catalog: dict[str, str]) -> list[str]:
        tools = [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": description,
                    "parameters": {"type": "object", "properties": {}},
                },
            }
            for name, description in catalog.items()
        ]
        data = self._chat(
            [{"role": "system", "content": ROUTING_SYSTEM}, {"role": "user", "content": question}],
            tools=tools,
        )
        message = self._message(data)
        names: list[str] = []
        for call in message.get("tool_calls") or []:
            name = str(((call.get("function") or {}).get("name")) or "").strip()
            if name in catalog and name not in names:
                names.append(name)
        if not names:
            # Small local models may answer with JSON/plain text instead of tool calls.
            content = str(message.get("content") or "")
            for name in catalog:
                if name in content and name not in names:
                    names.append(name)
        return names

    def phrase(self, question: str, results: list[dict[str, Any]]) -> str:
        context = json.dumps(
            [{"tool": item.get("tool"), "lines": item.get("lines", []), "counts": item.get("counts", {})} for item in results],
            indent=1,
        )
        data = self._chat([
            {"role": "system", "content": PHRASING_SYSTEM},
            {"role": "user", "content": f"Question: {question}\nTool results:\n{context}"},
        ])
        return str(self._message(data).get("content") or "").strip()


# Backwards-compatible name used by earlier code and docs.
DeepSeekClient = OpenAICompatibleClient

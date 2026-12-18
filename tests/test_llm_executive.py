from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

import app.main as main
from app.executive import ExecutiveAssistant
from app.llm import DeepSeekClient
from app.store import Store


def fresh_store(tmp_path: Path) -> Store:
    return Store(tmp_path / "test.db")


class FakeLLM:
    """Stands in for DeepSeekClient in tests; no network."""

    model = "fake-deepseek"

    def __init__(self, tools: list[str] | None = None, answer: str = "", route_error: Exception | None = None, phrase_error: Exception | None = None) -> None:
        self.tools = tools or []
        self.answer = answer
        self.route_error = route_error
        self.phrase_error = phrase_error
        self.catalog_seen: dict[str, str] | None = None
        self.results_seen: list[dict[str, Any]] | None = None

    def route(self, question: str, catalog: dict[str, str]) -> list[str]:
        self.catalog_seen = catalog
        if self.route_error:
            raise self.route_error
        return self.tools

    def phrase(self, question: str, results: list[dict[str, Any]]) -> str:
        self.results_seen = results
        if self.phrase_error:
            raise self.phrase_error
        return self.answer


def test_llm_phrases_answer_but_lines_stay_deterministic(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    store.register_vehicle(bus_number="LLM-1", capacity=30)
    llm = FakeLLM(["routes_today"], "One bus is registered and available.")
    result = ExecutiveAssistant(store, llm=llm).ask("how are things on the road")
    assert result["intent"] == "routes_today"
    assert result["answer"] == "One bus is registered and available."
    assert any("active trip" in line for line in result["lines"])
    assert result["evidence"]["tools"] == ["read_only.routes_today"]
    assert result["evidence"]["llm"] == "fake-deepseek"
    assert result["read_only"] is True
    assert "routes_today" in (llm.catalog_seen or {})
    assert llm.results_seen and llm.results_seen[0]["tool"] == "routes_today"


def test_llm_unknown_tool_names_are_discarded(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    llm = FakeLLM(["drop_database", "routes_today"], "ok")
    result = ExecutiveAssistant(store, llm=llm).ask("status")
    assert result["intent"] == "routes_today"
    assert "drop_database" not in result["intent"]


def test_llm_routing_failure_falls_back_to_rules(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    llm = FakeLLM(route_error=RuntimeError("provider down"))
    result = ExecutiveAssistant(store, llm=llm).ask("What is the status of routes today?")
    assert result["intent"] == "routes_today"
    assert "llm" not in result["evidence"]


def test_llm_no_tools_falls_back_to_rules(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    llm = FakeLLM([], "")
    result = ExecutiveAssistant(store, llm=llm).ask("Who will win the election?")
    assert result["intent"] == "help"


def test_llm_prose_cannot_claim_unsupported_status(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    llm = FakeLLM(["maintenance"], "One component is overdue and needs replacement.")
    result = ExecutiveAssistant(store, llm=llm).ask("maintenance?")
    assert result["answer"] == result["lines"][0]
    assert "overdue" not in result["answer"].lower().split("0 overdue")[0]


def test_llm_prose_with_supported_language_is_kept(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    store.register_vehicle(bus_number="GUARD-1", capacity=30)
    llm = FakeLLM(["fleet"], "One bus is registered and available.")
    result = ExecutiveAssistant(store, llm=llm).ask("how many buses")
    assert result["answer"] == "One bus is registered and available."


def test_llm_phrasing_failure_uses_first_deterministic_line(tmp_path: Path) -> None:
    store = fresh_store(tmp_path)
    store.register_vehicle(bus_number="LLM-2", capacity=30)
    llm = FakeLLM(["fleet"], "", phrase_error=RuntimeError("timeout"))
    result = ExecutiveAssistant(store, llm=llm).ask("how many buses")
    assert result["answer"].startswith("1 buses registered")


def test_deepseek_route_parses_and_validates_tool_calls() -> None:
    client = DeepSeekClient(api_key="test-key")

    def fake_chat(messages, tools=None):
        assert tools is not None
        assert tools[0]["function"]["name"] == "routes_today"
        return {"choices": [{"message": {"tool_calls": [
            {"function": {"name": "routes_today"}},
            {"function": {"name": "unknown_tool"}},
            {"function": {"name": "routes_today"}},
        ]}}]}

    client._chat = fake_chat  # type: ignore[method-assign]
    assert client.route("question", {"routes_today": "desc"}) == ["routes_today"]


def test_deepseek_phrase_returns_trimmed_content() -> None:
    client = DeepSeekClient(api_key="test-key")
    client._chat = lambda messages, tools=None: {"choices": [{"message": {"content": "  Two buses are active.  "}}]}  # type: ignore[method-assign]
    assert client.phrase("q", [{"tool": "routes_today", "lines": ["x"]}]) == "Two buses are active."


def test_route_falls_back_to_content_for_models_without_tool_calls() -> None:
    client = DeepSeekClient(api_key="test-key")
    client._chat = lambda messages, tools=None: {"choices": [{"message": {"content": '{"tools": ["revenue"]}'}}]}  # type: ignore[method-assign]
    assert client.route("money?", {"revenue": "desc", "fleet": "desc"}) == ["revenue"]


def test_deepseek_requires_api_key() -> None:
    with pytest.raises(ValueError, match="api_key required"):
        DeepSeekClient(api_key="")


def test_executive_llm_from_environment(monkeypatch) -> None:
    monkeypatch.delenv("BUS_FLEET_LLM_PROVIDER", raising=False)
    assert main._executive_llm() is None

    monkeypatch.setenv("BUS_FLEET_LLM_PROVIDER", "deepseek")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    assert main._executive_llm() is None

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    llm = main._executive_llm()
    assert isinstance(llm, DeepSeekClient)
    assert llm.model == "deepseek-chat"

    monkeypatch.setenv("BUS_FLEET_LLM_PROVIDER", "ollama")
    local = main._executive_llm()
    assert isinstance(local, DeepSeekClient)
    assert local.base_url == "http://127.0.0.1:11434/v1"
    assert local.model == "qwen2.5:1.5b"

"""CEO chat assistant: answers questions from live sandbox data using read-only tools.

The assistant never writes to the database and never touches it directly with free-form
SQL. It matches the question to a small catalog of deterministic, read-only queries,
then phrases the answer strictly from what those queries returned. Missing data stays
unknown ("Not recorded"), never zero and never invented.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from typing import Any, Callable

from .store import Store

READ_ONLY = True


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


class ExecutiveAssistant:
    """Evidence-bound question answering over read-only fleet data."""

    TOOL_DESCRIPTIONS = {
        "routes_today": "Active trips, scheduled trips dated today and bus statuses.",
        "revenue": "Recorded money: paid reservations, cash handovers and conductor remittances.",
        "maintenance": "Component roster attention, overdue and safety-critical items, open work orders.",
        "fleet": "Registered buses and their statuses.",
        "bookings": "Reservations and their statuses.",
        "finance": "Trial balance health, posted passenger revenue and reconciliation availability.",
    }

    def __init__(self, store: Store, llm: Any = None) -> None:
        self.store = store
        self.llm = llm
        self.tools: dict[str, Callable[[], dict[str, Any]]] = {
            "routes_today": self.routes_today,
            "revenue": self.revenue,
            "maintenance": self.maintenance,
            "fleet": self.fleet,
            "bookings": self.bookings,
            "finance": self.finance,
        }

    # ---------- read-only tools ----------

    def routes_today(self) -> dict[str, Any]:
        trips = self.store.list_trips()
        active = [trip for trip in trips if trip.get("status") == "active"]
        vehicles = self.store.list_vehicles()
        by_status: dict[str, int] = {}
        for vehicle in vehicles:
            key = str(vehicle.get("status") or "unknown")
            by_status[key] = by_status.get(key, 0) + 1
        scheduled = self.store.list_scheduled_trips()
        today = _today()
        today_scheduled = [trip for trip in scheduled if str(trip.get("scheduled_start") or "").startswith(today)]
        lines = [
            f"{len(active)} active trip{'s' if len(active) != 1 else ''} on the road right now.",
            f"{len(today_scheduled)} scheduled trip{'s' if len(today_scheduled) != 1 else ''} dated today ({today}).",
            "Buses by status: " + (", ".join(f"{key} {value}" for key, value in sorted(by_status.items())) or "Not recorded") + ".",
            self.globe_line(),
        ]
        return {"lines": lines, "counts": {"active_trips": len(active), "scheduled_today": len(today_scheduled), "vehicles": len(vehicles)}, "raw_keys": ["trips", "vehicles", "scheduled_trips"]}

    def revenue(self) -> dict[str, Any]:
        reservations = self.store.list_reservations()
        paid = [r for r in reservations if str(r.get("payment_status")) == "paid"]
        paid_total: dict[str, int] = {}
        for reservation in paid:
            currency = str(reservation.get("currency") or "USD")
            paid_total[currency] = paid_total.get(currency, 0) + int(reservation.get("price_minor") or 0)

        handovers = self.store.list_cash_handovers()
        handover_total: dict[str, int] = {}
        for handover in handovers:
            currency = str(handover.get("currency") or "USD")
            handover_total[currency] = handover_total.get(currency, 0) + int(handover.get("amount_minor") or 0)

        remittance_total: dict[str, int] = {}
        with self.store.connect() as conn:
            rows = conn.execute("SELECT currency, amount_minor FROM conductor_remittances").fetchall()
        for row in rows:
            currency = str(row["currency"] or "USD")
            remittance_total[currency] = remittance_total.get(currency, 0) + int(row["amount_minor"] or 0)

        def show(totals: dict[str, int]) -> str:
            if not totals:
                return "none recorded"
            return ", ".join(f"{currency} {value / 100:,.2f}" for currency, value in sorted(totals.items()))

        lines = [
            f"Paid reservations: {len(paid)} · {show(paid_total)}.",
            f"Cash handed over by conductors: {len(handovers)} · {show(handover_total)}.",
            f"Conductor remittances: {len(rows)} · {show(remittance_total)}.",
            "These are recorded sandbox amounts, not reconciled profit. Missing entries mean not recorded, not zero.",
        ]
        return {"lines": lines, "counts": {"paid_reservations": len(paid), "handovers": len(handovers), "remittances": len(rows)}, "raw_keys": ["reservations", "cash_handover_records", "conductor_remittances"]}

    def maintenance(self) -> dict[str, Any]:
        roster = self.store.service_roster()
        due = [item for item in roster if str(item.get("due_status")) not in {"ok", "unknown"}]
        overdue = [item for item in roster if item.get("overdue_reasons")]
        safety = [item for item in roster if item.get("safety_critical")]
        work_orders = self.store.list_work_orders()
        open_orders = [order for order in work_orders if order.get("status") not in {"completed", "cancelled"}]
        lines = [
            f"{len(roster)} components tracked; {len(due)} need attention ({len(overdue)} overdue, {len(safety)} safety-critical).",
            f"{len(open_orders)} open work orders out of {len(work_orders)} total.",
        ]
        if due:
            names = ", ".join(str(item.get("service_name") or item.get("component_id")) for item in due[:5])
            lines.append("Needs attention: " + names + ("…" if len(due) > 5 else "") + ".")
        return {"lines": lines, "counts": {"components": len(roster), "due": len(due), "overdue": len(overdue), "open_work_orders": len(open_orders)}, "raw_keys": ["service_roster", "work_orders"]}

    @staticmethod
    def globe_line() -> str:
        base = os.getenv("BUS_FLEET_GEV_URL", "http://127.0.0.1:4173").rstrip("/")
        return f"See the live fleet on the 3D globe: {base} (Transit feed: Provincial Bus Fleet)."

    def fleet(self) -> dict[str, Any]:
        vehicles = self.store.list_vehicles()
        by_status: dict[str, int] = {}
        for vehicle in vehicles:
            key = str(vehicle.get("status") or "unknown")
            by_status[key] = by_status.get(key, 0) + 1
        lines = [f"{len(vehicles)} buses registered."]
        lines += [f"  · {key}: {value}" for key, value in sorted(by_status.items())] or ["Status not recorded."]
        lines.append(self.globe_line())
        return {"lines": lines, "counts": {"vehicles": len(vehicles)}, "raw_keys": ["vehicles"]}

    def bookings(self) -> dict[str, Any]:
        reservations = self.store.list_reservations()
        by_status: dict[str, int] = {}
        for reservation in reservations:
            key = str(reservation.get("status") or "unknown")
            by_status[key] = by_status.get(key, 0) + 1
        lines = [f"{len(reservations)} reservations recorded."]
        lines += [f"  · {key}: {value}" for key, value in sorted(by_status.items())] or ["No reservations yet; nothing invented."]
        return {"lines": lines, "counts": {"reservations": len(reservations)}, "raw_keys": ["reservations"]}

    def finance(self) -> dict[str, Any]:
        balance = self.store.trial_balance()
        reconciliation = self.store.reconciliation()
        totals = {account.get("account"): account for account in balance.get("accounts", [])}
        revenue = totals.get("passenger_revenue", {}).get("balance_minor")
        lines = [
            "Trial balance is " + ("balanced." if balance.get("balanced") else "NOT balanced — needs review."),
            "Total debits and credits: " + (f"{balance.get('total_debit_minor'):,} / {balance.get('total_credit_minor'):,} minor units." if balance.get("total_debit_minor") is not None else "Not recorded."),
            "Passenger revenue posted: " + (f"{revenue:,} minor units." if revenue is not None else "Not recorded."),
            f"Reconciliation report available with {len(reconciliation) if isinstance(reconciliation, (list, dict)) else 0} entries.",
        ]
        return {"lines": lines, "counts": {"accounts": len(totals)}, "raw_keys": ["trial_balance", "reconciliation"]}

    # ---------- intent routing ----------

    _INTENTS: list[tuple[str, tuple[str, ...]]] = [
        ("maintenance", ("maintenance", "repair", "breakdown", "component", "work order", "work-order", "overdue", "brake", "tire", "engine", "battery", "inspection", "mechanic")),
        ("revenue", ("revenue", "money", "earn", "sales", "income", "cash", "remittance", "collection", "payment")),
        ("bookings", ("booking", "reservation", "passenger", "ticket", "seat")),
        ("finance", ("finance", "accounting", "ledger", "balance", "reconcil", "journal", "profit", "loss")),
        ("fleet", ("bus", "buses", "fleet", "vehicle", "vehicles")),
        ("routes_today", ("route", "routes", "status", "today", "running", "active trip", "on the road", "operations", "operational", "globe", "map", "where are", "location", "live")),
    ]

    def detect_intent(self, question: str) -> str:
        text = " " + question.lower().strip() + " "
        best = "help"
        best_score = 0
        for intent, keywords in self._INTENTS:
            score = sum(3 if keyword in {"route", "routes"} else 2 if " " in keyword else 1 for keyword in keywords if keyword in text)
            if score > best_score:
                best, best_score = intent, score
        return best

    # ---------- answer ----------

    def ask(self, question: str) -> dict[str, Any]:
        question = (question or "").strip()
        if not question:
            raise ValueError("question required")
        if self.llm is not None:
            routed = self._ask_with_llm(question)
            if routed is not None:
                return routed
        intent = self.detect_intent(question)
        if intent == "help":
            return {
                "question": question,
                "intent": "help",
                "answer": "I answer from the live fleet data with read-only tools. I could not match this question to a recorded dataset, so I will not guess.",
                "lines": [
                    "Try asking about: route status today, revenue, maintenance, buses, bookings, or finance.",
                ],
                "evidence": {"tools": [], "sources": [], "counts": {}, "generated_at": _utc_now(), "read_only": True},
                "unknowns": ["question_topic_not_recognized"],
                "confidence": 0.2,
                "read_only": True,
                "not_decisions": True,
                "suggestions": [
                    "What is the status of routes today?",
                    "How much revenue did we record?",
                    "Any overdue maintenance?",
                    "How many buses are in service?",
                    "Are the books balanced?",
                ],
            }
        try:
            result = self.tools[intent]()
            unknowns: list[str] = []
        except Exception as error:  # a missing source stays unknown, never zero
            result = {"lines": ["The data source for this question is not available right now; nothing was assumed."], "counts": {}, "raw_keys": []}
            unknowns = [f"source_unavailable: {type(error).__name__}"]
        return {
            "question": question,
            "intent": intent,
            "answer": result["lines"][0] if result["lines"] else "Not recorded.",
            "lines": result["lines"],
            "evidence": {
                "tools": [f"read_only.{intent}"],
                "sources": result.get("raw_keys", []),
                "counts": result.get("counts", {}),
                "generated_at": _utc_now(),
                "read_only": True,
            },
            "unknowns": unknowns,
            "confidence": 0.9 if not unknowns else 0.4,
            "read_only": True,
            "not_decisions": True,
            "suggestions": self._suggestions(intent),
        }

    def _ask_with_llm(self, question: str) -> dict[str, Any] | None:
        """Route with the model, run the tools locally, phrase from their results only."""
        try:
            names = [name for name in (self.llm.route(question, self.TOOL_DESCRIPTIONS) or []) if name in self.tools]
        except Exception:
            return None
        if not names:
            return None
        results: list[dict[str, Any]] = []
        unknowns: list[str] = []
        for name in names:
            try:
                results.append({"tool": name, **self.tools[name]()})
            except Exception:
                unknowns.append(f"source_unavailable: {name}")
        if not results:
            return None
        try:
            answer = self.llm.phrase(question, results)
        except Exception:
            answer = ""
        lines = [line for item in results for line in item.get("lines", [])]
        answer = self._guard_answer(answer, lines)
        counts: dict[str, Any] = {}
        for item in results:
            counts.update(item.get("counts", {}))
        sources = [source for item in results for source in item.get("raw_keys", [])]
        return {
            "question": question,
            "intent": "+".join(item["tool"] for item in results),
            "answer": answer or (lines[0] if lines else "Not recorded."),
            "lines": lines,
            "evidence": {
                "tools": [f"read_only.{item['tool']}" for item in results],
                "sources": sources,
                "counts": counts,
                "generated_at": _utc_now(),
                "read_only": True,
                "llm": str(getattr(self.llm, "model", "llm")),
            },
            "unknowns": unknowns,
            "confidence": 0.9 if answer else 0.7,
            "read_only": True,
            "not_decisions": True,
            "suggestions": self._suggestions(""),
        }

    _STATUS_WORDS = ("overdue", "paid", "approved", "completed", "released", "refunded")

    def _guard_answer(self, answer: str, lines: list[str]) -> str:
        """Reject prose that claims a status the deterministic data does not support."""
        data = " ".join(lines).lower()
        prose = answer.lower()
        for word in self._STATUS_WORDS:
            if not re.search(rf"\b{word}\b", prose):
                continue
            supported = re.search(rf"(?<!0 )(?<!no )\b{word}\b", data) is not None
            if not supported:
                return lines[0] if lines else "Not recorded."
        return answer

    def _suggestions(self, intent: str) -> list[str]:
        base = ["What is the status of routes today?", "How much revenue did we record?", "Any overdue maintenance?"]
        return [question for question in base if question.lower().split()[0] not in intent][:3]

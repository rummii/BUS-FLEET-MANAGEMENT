from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.store import Store


def test_events_and_posted_double_entry_are_database_enforced_append_only(tmp_path: Path) -> None:
    store = Store(tmp_path / "immutable.db")
    inserted, event_id = store.append_event("test.event", event_id="immutable-event", payload={"original": True})
    assert inserted
    journal = store.post_journal(
        source_type="test",
        source_id="immutable-source",
        event_type="test.posted",
        created_by="finance",
        lines=[{"account": "cash", "debit_minor": 1}, {"account": "passenger_revenue", "credit_minor": 1}],
    )

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        with store.connect() as conn:
            conn.execute("UPDATE events SET event_type='tampered' WHERE event_id=?", (event_id,))
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        with store.connect() as conn:
            conn.execute("DELETE FROM events WHERE event_id=?", (event_id,))
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        with store.connect() as conn:
            conn.execute("UPDATE journals SET memo='tampered' WHERE journal_id=?", (journal["journal_id"],))
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        with store.connect() as conn:
            conn.execute("DELETE FROM journals WHERE journal_id=?", (journal["journal_id"],))
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        with store.connect() as conn:
            conn.execute("UPDATE journal_lines SET debit_minor=0 WHERE journal_id=?", (journal["journal_id"],))
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        with store.connect() as conn:
            conn.execute("DELETE FROM journal_lines WHERE journal_id=?", (journal["journal_id"],))

    assert store.trial_balance()["balanced"]
    reversal = store.reverse_journal(journal["journal_id"], reversal_reason="append-only reversal test", created_by="finance")
    assert reversal["reversal_of"] == journal["journal_id"]
    assert store.trial_balance()["balanced"]

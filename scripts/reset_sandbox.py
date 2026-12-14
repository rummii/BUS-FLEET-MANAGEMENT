"""Delete ONLY the disposable sandbox SQLite DB. Never point at production."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    if os.getenv("BUS_FLEET_ENV", "sandbox") != "sandbox":
        raise SystemExit("Refusing reset unless BUS_FLEET_ENV=sandbox")
    db = Path(os.getenv("BUS_FLEET_DB", ROOT / "sandbox.db"))
    if db.name in {"", ".", ".."} or db.resolve() == ROOT:
        raise SystemExit("Refusing dangerous DB path")
    # Require an explicit sandbox marker for custom paths.
    if db.resolve() != (ROOT / "sandbox.db").resolve() and "sandbox" not in db.name.lower():
        raise SystemExit("Custom DB filename must contain 'sandbox'")
    for suffix in ("", "-wal", "-shm"):
        target = Path(str(db) + suffix)
        if target.exists():
            target.unlink()
            print("Removed", target)


if __name__ == "__main__":
    main()

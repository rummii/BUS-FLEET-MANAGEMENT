# Production Design Plan — Remaining Items

Sandbox: `C:\Users\ahmad\Documents\bus-fleet-prototype-sandbox`, branch `main`

## Status of remaining items

| ID | Item | Feasible in sandbox? | Blocker |
|----|------|---------------------|---------|
| A | PostgreSQL + PostGIS migration | Design + SQL prep only | Docker/PostgreSQL/psql not installed; can't test |
| B | OIDC / auth hardening | Design + code stub | No OIDC provider; production deployment not set up |
| C | Concurrency handling | Design + SQLite-safe code | Needs PostgreSQL row-level locking for full test |
| D | Signed immutable report snapshots | ✅ Implementable | None |
| E | Map-matching + operator TZ/currency | Design + code stub | External map providers + API keys |
| F | Real CCTV/NVR hardware testing | ❌ Blocked | No real cameras/NVR/Android devices |
| G | Mobile app (Flutter) | ❌ Blocked | Flutter/Dart SDK not installed |
| H | Production deployment + acceptance | ❌ Blocked | No production deployment |

## Recommended order

A → B → C → D → E → (F, G, H blocked by environment)

Each item gets:
1. An ADR under `docs/DECISIONS/`
2. Design documentation under `docs/`
3. Code changes where implementable
4. Tests where runnable
5. `openapi.json` regeneration + `validate_docs.py` + `pytest -q`
6. Commit + push to `main`

## Already complete (reference)
- Trip Detail report + GPS distance — `bb5ccd4`
- AI report readability — `bb5ccd4`
- Staff + trip crew + certifications — `88bb6d6`
- CCTV camera spec (PoE + NVR + Android gateway) — `6a797da` / `6c74276` / `929a467`

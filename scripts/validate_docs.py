"""Validate local markdown links + code fences + no accidental harness tags in sandbox docs."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
T = chr(96)
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
FORBIDDEN_TAGS = ["</system-update>", "<system-update>", "CLEANUP", "REMOVE_END", "TRAILING_CLEANUP"]

failures: list[str] = []

for doc in list((ROOT / "docs").glob("*.md")) + [ROOT / "README.md"]:
    text = doc.read_text(encoding="utf-8")
    if text.count(T * 3) % 2:
        failures.append(f"{doc}: unbalanced code fences")
    for tag in FORBIDDEN_TAGS:
        if tag in text:
            failures.append(f"{doc}: forbidden tag/placeholder {tag}")
    for target in LINK_RE.findall(text):
        if target.startswith(("http://", "https://", "mailto:", "#")) or "://" in target:
            continue
        clean = target.split("#", 1)[0].split("?", 1)[0]
        if not clean:
            continue
        target_path = (doc.parent / clean).resolve()
        if not target_path.exists():
            failures.append(f"{doc}: broken local link {target}")

# Validate generated contracts.
import json

for contract in [ROOT / "packages" / "contracts" / "openapi.json", ROOT / "packages" / "contracts" / "event-envelope.schema.json", ROOT / "packages" / "contracts" / "event-catalog.json"]:
    if contract.exists():
        try:
            json.loads(contract.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            failures.append(f"{contract}: invalid JSON {error}")
    else:
        failures.append(f"{contract}: missing")

if failures:
    print("\n".join(failures))
    sys.exit(1)
print("Documentation + contract checks passed")

"""Check the regulatory data files before a demo or submission.

Usage (from the project root):  python scripts/check_regulatory.py
Exit code 0 only when no placeholders remain and every row passes the consistency checks.
"""

from __future__ import annotations

import csv
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REG = ROOT / "data" / "regulatory"


def rows(name: str) -> list[dict]:
    with (REG / name).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def num(v: str) -> Decimal | None:
    try:
        return Decimal(v)
    except (InvalidOperation, TypeError):
        return None


def check() -> tuple[list[str], list[str]]:
    errors, placeholders = [], []
    seen = set()
    for i, r in enumerate(rows("default_values.csv"), start=2):
        tag = f"default_values.csv line {i} (CN {r.get('cn8')}, {r.get('origin')})"
        key = ("".join(ch for ch in r.get("cn8", "") if ch.isdigit()), r.get("origin", "").upper())
        if key in seen:
            errors.append(f"{tag}: duplicate code and origin")
        seen.add(key)
        if len(key[0]) not in (4, 6, 8):
            errors.append(f"{tag}: code must have 4, 6 or 8 digits")
        vals = {c: num(r.get(c, "")) for c in ("direct", "indirect", "total", "dv_2026", "dv_2027", "dv_2028_plus")}
        bad = [c for c, v in vals.items() if v is None or v < 0]
        if bad:
            errors.append(f"{tag}: missing or negative {', '.join(bad)}")
            continue
        if not (vals["dv_2026"] <= vals["dv_2027"] <= vals["dv_2028_plus"]):
            errors.append(f"{tag}: year columns should not fall (mark-ups rise 10% -> 20% -> 30%)")
        if vals["total"] != vals["direct"] + vals["indirect"]:
            errors.append(f"{tag}: total is not direct + indirect; check the transcription")
        if r.get("is_placeholder", "").strip().lower() in {"true", "1", "yes"} or "PLACEHOLDER" in r.get("version", "").upper():
            placeholders.append(tag)
        elif not r.get("version", "").strip():
            errors.append(f"{tag}: record the source file and date in 'version'")
    n_of = sum(1 for r in rows("fuel_factors.csv") if r.get("oxidation_factor_verified", "").strip().lower() not in {"true", "1", "yes"})
    if n_of:
        placeholders.append(f"fuel_factors.csv: oxidation factor not yet confirmed for {n_of} fuel(s)")
    for name in ("fuel_factors.csv", "annex1_scope.csv"):
        n = sum(1 for r in rows(name) if r.get("is_placeholder", "").strip().lower() in {"true", "1", "yes"})
        if n:
            placeholders.append(f"{name}: {n} row(s) still marked is_placeholder")
    return errors, placeholders


def main() -> int:
    errors, placeholders = check()
    for e in errors:
        print("ERROR      ", e)
    for p in placeholders:
        print("PLACEHOLDER", p)
    if not errors and not placeholders:
        print("OK: regulatory data has no placeholders and passes consistency checks.")
        return 0
    print(f"\n{len(errors)} error(s), {len(placeholders)} placeholder item(s). Keep the demo banner on.")
    return 1


if __name__ == "__main__":
    sys.exit(main())

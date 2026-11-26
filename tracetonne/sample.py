"""Load and save cases as JSON (config + documents + ledger entries)."""

from __future__ import annotations

import json
from pathlib import Path

from .case import CaseConfig, PrecursorConfig  # noqa: F401  (PrecursorConfig accepts classification_note)
from .ledger import Ledger, LedgerEntry
from .registry import DATA_DIR

DEMO_CASE = DATA_DIR / "sample" / "demo_case.json"


def load_case(path: Path | str = DEMO_CASE) -> tuple[Ledger, CaseConfig, list[dict]]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    c = raw["config"]
    config = CaseConfig(
        company=c["company"], product_name=c["product_name"], product_cn8=c["product_cn8"],
        origin=c["origin"], year=int(c["year"]), reporting_period=c["reporting_period"],
        precursors=[PrecursorConfig(**p) for p in c["precursors"]],
        shared_furnace=bool(c.get("shared_furnace", False)), grid=c.get("grid", "INDIA_NATIONAL"),
        apply_precursor_markup=bool(c.get("apply_precursor_markup", False)),
    )
    ledger = Ledger(LedgerEntry(**e) for e in raw["entries"])
    return ledger, config, raw.get("documents", [])

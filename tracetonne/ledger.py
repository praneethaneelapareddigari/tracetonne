"""Evidence ledger: every number used in a calculation is an entry with a source and a status."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Iterable


class Status(str, Enum):
    DOCUMENTED = "documented"      # extracted from a document and confirmed
    NEEDS_REVIEW = "needs_review"  # extracted below the confidence threshold, or handwritten
    DEFAULT = "default"            # taken from an EU default-value table
    DERIVED = "derived"            # computed from other entries (conversion, stock balance)


class Role(str, Enum):
    FUEL = "fuel"                                  # meta: fuel, unit
    PROCESS_EMISSIONS = "process_emissions"        # tCO2 non-fuel emissions; meta allocation=shared|dedicated
    ATTRIBUTED_EMISSIONS = "attributed_emissions"  # tCO2 already attributed to this product; never re-shared
    ATTRIBUTION_SHARE = "attribution_share"        # 0..1 share of SHARED emissions; meta basis = documented method
    ATTRIBUTION_PRODUCT_MEASURE = "attribution_product_measure"  # e.g. furnace hours for this product
    ATTRIBUTION_TOTAL_MEASURE = "attribution_total_measure"      # e.g. total furnace hours, same unit
    PRECURSOR_PURCHASE = "precursor_purchase"      # meta: precursor
    PRECURSOR_OPENING_STOCK = "precursor_opening_stock"
    PRECURSOR_CLOSING_STOCK = "precursor_closing_stock"
    PRECURSOR_CONSUMED = "precursor_consumed"      # derived
    PRECURSOR_SUPPLIER_SEE = "precursor_supplier_see"
    PRODUCTION = "production"
    SHIPMENT = "shipment"
    ELECTRICITY = "electricity"
    FUEL_TONNES = "fuel_tonnes"                    # derived conversion


@dataclass
class LedgerEntry:
    id: str
    role: Role
    value: Decimal
    unit: str
    status: Status
    source: str                     # document id, or regulation/table reference
    page: int | None = None
    excerpt: str = ""               # the text the value was read from
    confidence: float | None = None
    meta: dict = field(default_factory=dict)
    derived_from: list[str] = field(default_factory=list)
    note: str = ""
    reviewed_by: str | None = None
    reviewed_at: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.value, Decimal):
            self.value = Decimal(str(self.value))
        self.role = Role(self.role)
        self.status = Status(self.status)

    def as_row(self) -> dict:
        return {
            "id": self.id,
            "role": self.role.value,
            "value": str(self.value),
            "unit": self.unit,
            "status": self.status.value,
            "source": self.source,
            "page": self.page,
            "excerpt": self.excerpt,
            "confidence": self.confidence,
            "meta": ", ".join(f"{k}={v}" for k, v in self.meta.items()),
            "derived_from": ", ".join(self.derived_from),
            "reviewed_by": self.reviewed_by or "",
        }


class Ledger:
    def __init__(self, entries: Iterable[LedgerEntry] = ()) -> None:
        self._entries: dict[str, LedgerEntry] = {}
        for e in entries:
            self.add(e)

    def add(self, entry: LedgerEntry) -> LedgerEntry:
        if entry.id in self._entries:
            raise ValueError(f"Duplicate ledger id: {entry.id}")
        self._entries[entry.id] = entry
        return entry

    def upsert(self, entry: LedgerEntry) -> LedgerEntry:
        self._entries[entry.id] = entry
        return entry

    def remove(self, entry_id: str) -> None:
        self._entries.pop(entry_id, None)

    def get(self, entry_id: str) -> LedgerEntry:
        try:
            return self._entries[entry_id]
        except KeyError as exc:
            raise KeyError(f"No ledger entry {entry_id!r}") from exc

    def __contains__(self, entry_id: str) -> bool:
        return entry_id in self._entries

    def __iter__(self):
        return iter(self._entries.values())

    def __len__(self) -> int:
        return len(self._entries)

    def by_role(self, role: Role, **meta) -> list[LedgerEntry]:
        out = []
        for e in self._entries.values():
            if e.role != role:
                continue
            if all(e.meta.get(k) == v for k, v in meta.items()):
                out.append(e)
        return out

    def confirm(self, entry_id: str, reviewer: str, corrected_value: Decimal | str | None = None) -> LedgerEntry:
        """A person confirms (and optionally corrects) a needs-review value."""
        e = self.get(entry_id)
        if corrected_value is not None and Decimal(str(corrected_value)) != e.value:
            e.note = (e.note + f" Corrected from {e.value} by {reviewer}.").strip()
            e.value = Decimal(str(corrected_value))
        e.status = Status.DOCUMENTED
        e.reviewed_by = reviewer
        e.reviewed_at = dt.datetime.now().isoformat(timespec="seconds")
        return e

    def needs_review(self, ids: Iterable[str] | None = None) -> list[LedgerEntry]:
        pool = self._entries.values() if ids is None else (self._entries[i] for i in ids if i in self._entries)
        return [e for e in pool if e.status == Status.NEEDS_REVIEW]

    def rows(self) -> list[dict]:
        return [e.as_row() for e in self._entries.values()]

"""Loads versioned regulatory and reference data files. No factor is hard-coded in Python."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _bool(v: str) -> bool:
    return str(v).strip().lower() in {"true", "1", "yes"}


def normalise_code(code: str) -> str:
    return "".join(ch for ch in str(code) if ch.isdigit())


@dataclass(frozen=True)
class FuelFactor:
    fuel: str
    ncv_tj_per_t: Decimal
    ef_tco2_per_tj: Decimal
    oxidation_factor: Decimal
    source: str
    version: str
    is_placeholder: bool
    oxidation_factor_verified: bool = False

    @property
    def reference(self) -> str:
        return f"{self.source} [{self.version}]"


@dataclass(frozen=True)
class DefaultValue:
    cn8: str
    description: str
    origin: str
    route: str
    direct: Decimal
    indirect: Decimal
    total: Decimal
    dv_2026: Decimal
    dv_2027: Decimal
    dv_2028_plus: Decimal
    source: str
    version: str
    is_placeholder: bool

    def for_year(self, year: int) -> Decimal:
        """Year-specific value as published (mark-up already included). Never multiply again."""
        if year <= 2026:
            return self.dv_2026
        if year == 2027:
            return self.dv_2027
        return self.dv_2028_plus

    @property
    def reference(self) -> str:
        return f"{self.source}, CN {self.cn8}, origin {self.origin} [{self.version}]"


@dataclass(frozen=True)
class ScopeRow:
    code: str
    description: str
    group: str
    source: str
    legal_status: str
    is_placeholder: bool


class Registry:
    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        reg = data_dir / "regulatory"
        ref = data_dir / "reference"
        self.fuels = {
            r["fuel"].upper(): FuelFactor(
                r["fuel"].upper(), Decimal(r["ncv_tj_per_t"]), Decimal(r["ef_tco2_per_tj"]),
                Decimal(r["oxidation_factor"]), r["source"], r["version"], _bool(r["is_placeholder"]),
                _bool(r.get("oxidation_factor_verified", "false")),
            )
            for r in _rows(reg / "fuel_factors.csv")
        }
        self.defaults = {
            (normalise_code(r["cn8"]), r["origin"].upper()): DefaultValue(
                normalise_code(r["cn8"]), r["description"], r["origin"].upper(), r["route"],
                Decimal(r["direct"]), Decimal(r["indirect"]), Decimal(r["total"]),
                Decimal(r["dv_2026"]), Decimal(r["dv_2027"]), Decimal(r["dv_2028_plus"]),
                r["source"], r["version"], _bool(r["is_placeholder"]),
            )
            for r in _rows(reg / "default_values.csv")
        }
        self.annex1 = [
            ScopeRow(normalise_code(r["code"]), r["description"], r["sector"], r["source"],
                     "In force", _bool(r["is_placeholder"]))
            for r in _rows(reg / "annex1_scope.csv")
        ]
        cn_path = reg / "cn_valid_codes.csv"
        self.valid_cn = {normalise_code(r["code"]): r for r in (_rows(cn_path) if cn_path.exists() else [])
                         if len(normalise_code(r["code"])) == 8}
        excl_path = reg / "annex1_exclusions.csv"
        self.exclusions = [
            ScopeRow(normalise_code(r["code"]), r["description"], "Excluded from Annex I", r["source"],
                     "Excluded", False)
            for r in (_rows(excl_path) if excl_path.exists() else [])
        ]
        self.watchlist = [
            ScopeRow(normalise_code(r["code"]), r["description"], "Proposed downstream extension",
                     r["source"], r["legal_status"], _bool(r["is_placeholder"]))
            for r in _rows(reg / "downstream_watchlist.csv")
        ]
        self.grid = {r["grid"]: r for r in _rows(ref / "grid_factors.csv")}
        self.densities = {r["fuel"].upper(): Decimal(r["t_per_kl"]) for r in _rows(ref / "densities.csv")}

    def fuel(self, fuel: str) -> FuelFactor:
        try:
            return self.fuels[fuel.upper()]
        except KeyError as exc:
            raise KeyError(f"No fuel factor for {fuel!r}. Add it to data/regulatory/fuel_factors.csv") from exc

    def default_value(self, cn8: str, origin: str) -> DefaultValue | None:
        """Exact CN code first, then the 6- and 4-digit (HS) level: 2025/2621 as corrected by 2026/1740
        gives some default values for a group of CN codes at HS level."""
        code = normalise_code(cn8)
        for n in (len(code), 6, 4):
            dv = self.defaults.get((code[:n], origin.upper()))
            if dv is not None:
                return dv
        return None

    def grid_factor(self, grid: str = "INDIA_NATIONAL") -> tuple[Decimal, str]:
        r = self.grid[grid]
        return Decimal(r["tco2_per_mwh"]), f"{r['source']} {r['year']} [{r['version']}]"

    def uses_placeholders(self) -> bool:
        return (
            any(f.is_placeholder for f in self.fuels.values())
            or any(d.is_placeholder for d in self.defaults.values())
            or any(s.is_placeholder for s in self.annex1)
        )

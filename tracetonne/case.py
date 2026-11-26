"""Turns ledger entries into calculation inputs. Every conversion is written back as a DERIVED entry."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .ledger import Ledger, LedgerEntry, Role, Status
from .registry import Registry


class CaseError(Exception):
    pass


@dataclass
class PrecursorConfig:
    key: str            # e.g. "wire_rod_supplierA"
    name: str
    cn8: str
    origin: str
    supplier: str = ""
    classification_note: str = ""            # why the CN code is uncertain, or how it was confirmed
    classification_status: str = "provisional"  # "provisional" until confirmed with cited evidence
    classification_evidence: str = ""        # e.g. "Mill test certificate MTC-4471, boron 0.0012%"
    classified_by: str = ""

    @property
    def classification_confirmed(self) -> bool:
        return self.classification_status == "confirmed" and bool(self.classification_evidence.strip())

    def confirm_classification(self, cn8: str, evidence: str, reviewer: str) -> None:
        """A person confirms the CN code; evidence is mandatory so a likely code never becomes an accepted one."""
        if not evidence.strip():
            raise ValueError("Classification evidence is required (e.g. mill test certificate number and boron content).")
        self.cn8 = cn8
        self.classification_status = "confirmed"
        self.classification_evidence = evidence.strip()
        self.classified_by = reviewer


SHARED = "shared"         # plant-level emissions: multiplied by the attribution share
DEDICATED = "dedicated"   # emissions of a process used only for this product: counted in full


@dataclass
class CaseConfig:
    company: str
    product_name: str
    product_cn8: str
    origin: str
    year: int
    reporting_period: str
    precursors: list[PrecursorConfig]
    shared_furnace: bool = False
    grid: str = "INDIA_NATIONAL"
    apply_precursor_markup: bool = False   # interpretation switch for scenario B; off until documented
    product_classification_evidence: str = ""   # e.g. "Customs broker opinion ref. 2026/114" or BTI number
    product_classified_by: str = ""

    @property
    def product_classification_confirmed(self) -> bool:
        return bool(self.product_classification_evidence.strip())

    def confirm_product_classification(self, cn8: str, evidence: str, reviewer: str) -> None:
        if not evidence.strip():
            raise ValueError("Classification evidence is required (e.g. a binding tariff information decision "
                             "or a customs broker's written opinion).")
        self.product_cn8 = cn8
        self.product_classification_evidence = evidence.strip()
        self.product_classified_by = reviewer


@dataclass
class FuelInput:
    fuel: str
    tonnes_entry: str
    allocation: str = DEDICATED


@dataclass
class PrecursorInput:
    config: PrecursorConfig
    consumed_entry: str | None
    supplier_see_entry: str | None
    supplier_see_entries: list[str] = field(default_factory=list)  # all values found for this batch
    supplier_conflict: str | None = None   # set when values differ: scenario A is blocked, never "first one wins"
    incomplete: str | None = None         # stock evidence missing or conflicting: A and B are blocked


@dataclass
class CaseInputs:
    config: CaseConfig
    fuels: list[FuelInput]
    process_emission_entries: list[tuple[str, str]]   # (entry id, SHARED | DEDICATED)
    attributed_entries: list[str]                     # already attributed to this product: never re-shared
    attribution_entry: str | None
    precursors: list[PrecursorInput]
    production_entries: list[str]
    shipment_entry: str | None
    electricity_entries: list[str]
    warnings: list[str] = field(default_factory=list)
    attribution_conflict: str | None = None   # conflicting shares block A and B; never "first one wins"
    duplicates: list[str] = field(default_factory=list)  # records that would be counted twice: block A and B


def _to_tonnes(e: LedgerEntry, registry: Registry) -> tuple[Decimal, str]:
    unit = e.unit.strip().lower()
    if unit in {"t", "tonne", "tonnes", "mt"}:
        return e.value, "already tonnes"
    if unit == "kg":
        return e.value / Decimal(1000), "kg / 1000"
    if unit in {"kl", "l", "litre", "litres"}:
        fuel = e.meta.get("fuel", "").upper()
        density = Decimal(str(e.meta["density_t_per_kl"])) if "density_t_per_kl" in e.meta else registry.densities.get(fuel)
        if density is None:
            raise CaseError(f"No density for {fuel} in entry {e.id}; record the density from the invoice.")
        kl = e.value if unit == "kl" else e.value / Decimal(1000)
        src = "invoice density" if "density_t_per_kl" in e.meta else "indicative density (data/reference/densities.csv)"
        return kl * density, f"{kl} kL x {density} t/kL ({src})"
    raise CaseError(f"Unsupported unit {e.unit!r} in entry {e.id}")


SUMMED_ROLES = {Role.FUEL, Role.PRECURSOR_PURCHASE, Role.PRODUCTION, Role.PROCESS_EMISSIONS,
                Role.ATTRIBUTED_EMISSIONS}


def _doc_fingerprint(doc: dict) -> str | None:
    if doc.get("sha256"):
        return doc["sha256"]
    pages = doc.get("page_sha256") or {}
    return "|".join(f"{k}:{v}" for k, v in sorted(pages.items())) or None


def find_duplicates(ledger: Ledger, documents: list[dict] | None = None) -> list[str]:
    """Entries that would be counted twice: same document number and line, same file stored twice,
    or the same line on the same page entered twice. Only roles that are added up are checked."""
    docs = {d["id"]: d for d in (documents or [])}
    found: list[str] = []
    entries = [e for e in ledger if e.role in SUMMED_ROLES and e.status != Status.DERIVED]

    # 1. Same document number + line (or same value when no line number) for the same role
    by_number: dict[tuple, list[LedgerEntry]] = {}
    for e in entries:
        num = str(e.meta.get("document_number", "")).strip().lower()
        if num:
            key = (e.role, num, str(e.meta.get("line_id", "")).strip().lower() or str(e.value))
            by_number.setdefault(key, []).append(e)
    for (role, num, line), group in by_number.items():
        if len({e.source for e in group}) > 1 or len(group) > 1:
            found.append(f"{role.value}: document {num} line {line} recorded {len(group)} times "
                         f"({', '.join(e.id for e in group)})")

    # 2. The same file stored under two document ids
    by_hash: dict[str, list[str]] = {}
    for d in docs.values():
        fp = _doc_fingerprint(d)
        if fp:
            by_hash.setdefault(fp, []).append(d["id"])
    for ids in by_hash.values():
        if len(ids) > 1:
            dup = [e.id for e in entries if e.source in ids]
            if dup:
                found.append(f"the same file was stored as {', '.join(ids)}; entries {', '.join(dup)} may be counted twice")

    # 3. The same line on the same page entered twice
    by_line: dict[tuple, list[LedgerEntry]] = {}
    for e in entries:
        if e.excerpt:
            by_line.setdefault((e.role, e.source, e.page, e.value, e.excerpt.strip().lower()), []).append(e)
    for group in by_line.values():
        if len(group) > 1:
            msg = f"{group[0].role.value}: the same line was entered {len(group)} times ({', '.join(e.id for e in group)})"
            if not any(all(e.id in f for e in group) for f in found):
                found.append(msg)
    return found


def build_inputs(ledger: Ledger, config: CaseConfig, registry: Registry,
                 documents: list[dict] | None = None) -> CaseInputs:
    """Derive tonnes and stock-balance consumption; returns the wiring the calculator needs."""
    for e in list(ledger):
        if e.status == Status.DERIVED:
            ledger.remove(e.id)  # rebuild derived entries from current evidence

    warnings: list[str] = []
    duplicates = find_duplicates(ledger, documents)
    for d in duplicates:
        warnings.append(f"Possible duplicate: {d}. Remove the extra record before calculating.")

    def allocation(e: LedgerEntry) -> str:
        # Single-product plant: everything belongs to the product. Otherwise plant-level unless marked dedicated.
        if not config.shared_furnace:
            return DEDICATED
        return DEDICATED if e.meta.get("allocation") == DEDICATED else SHARED

    # Fuels: one derived tonnes entry per fuel document line
    fuels: list[FuelInput] = []
    for e in ledger.by_role(Role.FUEL):
        tonnes, how = _to_tonnes(e, registry)
        d = ledger.add(LedgerEntry(
            id=f"D-{e.id}-t", role=Role.FUEL_TONNES, value=tonnes, unit="t", status=Status.DERIVED,
            source="conversion", meta={"fuel": e.meta.get("fuel", "").upper()}, derived_from=[e.id], note=how,
        ))
        if "indicative" in how:
            warnings.append(f"{e.id}: converted with an indicative density; use the invoice density.")
        fuels.append(FuelInput(e.meta.get("fuel", "").upper(), d.id, allocation(e)))

    # Precursors: consumed = opening + purchases - closing.
    # Missing stock is not zero stock: each batch needs one opening and one closing record
    # (a documented 0 is fine). Without them, scenarios A and B are blocked for the whole case.
    precursors: list[PrecursorInput] = []
    for p in config.precursors:
        purchases = ledger.by_role(Role.PRECURSOR_PURCHASE, precursor=p.key)
        opening = ledger.by_role(Role.PRECURSOR_OPENING_STOCK, precursor=p.key)
        closing = ledger.by_role(Role.PRECURSOR_CLOSING_STOCK, precursor=p.key)
        problems = []
        for label, recs in (("opening stock", opening), ("closing stock", closing)):
            if not recs:
                problems.append(f"no {label} record (enter the documented quantity, or 0 if the register shows none)")
            elif len({_to_tonnes(x, registry)[0] for x in recs}) > 1:
                problems.append(f"{len(recs)} conflicting {label} records ({', '.join(x.id for x in recs)})")
        if not purchases and not opening:
            problems.append("no purchase or stock evidence at all")
        if problems:
            reason = f"{p.name}: consumption cannot be calculated - " + "; ".join(problems) + "."
            warnings.append(reason)
            precursors.append(PrecursorInput(p, None, None, [], None, incomplete=reason))
            continue
        opening, closing = opening[:1], closing[:1]  # identical duplicates: count once
        parts = purchases + opening + closing
        total = sum((_to_tonnes(x, registry)[0] for x in purchases + opening), Decimal(0))
        total -= sum((_to_tonnes(x, registry)[0] for x in closing), Decimal(0))
        if total < 0:
            raise CaseError(f"{p.name}: negative consumption ({total} t); check stock entries.")
        consumed = ledger.add(LedgerEntry(
            id=f"D-consumed-{p.key}", role=Role.PRECURSOR_CONSUMED, value=total, unit="t",
            status=Status.DERIVED, source="stock balance", meta={"precursor": p.key},
            derived_from=[x.id for x in parts], note="opening + purchases - closing (includes offcuts and scrap)",
        ))
        see = ledger.by_role(Role.PRECURSOR_SUPPLIER_SEE, precursor=p.key)
        conflict = None
        if len({e.value for e in see}) > 1:
            conflict = (f"{p.name}: {len(see)} different supplier values "
                        f"({', '.join(f'{e.id}={e.value}' for e in see)}). Split the purchases into one precursor "
                        "batch per supplier or value, so each consumed tonne is matched to its own emissions value.")
            warnings.append(conflict)
        precursors.append(PrecursorInput(p, consumed.id, see[0].id if see and not conflict else None,
                                         [e.id for e in see], conflict))

    # Attribution share: computed from recorded measurements where available (preferred),
    # otherwise a directly entered share (accepted, but flagged as weaker evidence).
    attribution_id = None
    prod_m = ledger.by_role(Role.ATTRIBUTION_PRODUCT_MEASURE)
    total_m = ledger.by_role(Role.ATTRIBUTION_TOTAL_MEASURE)
    if prod_m and total_m:
        units = {e.unit.strip().lower() for e in prod_m + total_m}
        if len(units) != 1:
            raise CaseError(f"Attribution measurements use different units ({', '.join(sorted(units))}); use one basis.")
        num = sum((e.value for e in prod_m), Decimal(0))
        den = sum((e.value for e in total_m), Decimal(0))
        if den <= 0 or num > den:
            raise CaseError(f"Attribution measurements invalid: product {num} vs total {den} {units.pop()}.")
        unit = units.pop()
        attribution_id = ledger.add(LedgerEntry(
            id="D-attribution-share", role=Role.ATTRIBUTION_SHARE, value=num / den, unit="share",
            status=Status.DERIVED, source="attribution measurements",
            meta={"basis": f"{num} {unit} for this product / {den} {unit} total", "measured": "yes"},
            derived_from=[e.id for e in prod_m + total_m], note=f"{num} / {den} {unit}",
        )).id
    # Conflicting shares are never resolved by picking one: the conflict blocks A and B.
    attribution_conflict = None
    direct = [e for e in ledger.by_role(Role.ATTRIBUTION_SHARE) if e.status != Status.DERIVED]
    if attribution_id:
        derived_value = ledger.get(attribution_id).value
        clash = [e for e in direct if e.value != derived_value]
        if clash:
            attribution_conflict = (
                f"Attribution share entered directly ({', '.join(f'{e.id}={e.value}' for e in clash)}) disagrees "
                f"with the share from measurements ({derived_value}). Remove or correct one.")
    else:
        if len({e.value for e in direct}) > 1:
            attribution_conflict = ("Conflicting attribution shares entered "
                                    f"({', '.join(f'{e.id}={e.value}' for e in direct)}). Keep one, with its basis.")
        elif direct:
            attribution_id = direct[0].id
        if prod_m or total_m:
            warnings.append("Attribution measurements incomplete: record both this product's and the total measurement.")
    if attribution_conflict:
        warnings.append(attribution_conflict)

    shipment = ledger.by_role(Role.SHIPMENT)
    return CaseInputs(
        config=config,
        fuels=fuels,
        process_emission_entries=[(e.id, allocation(e)) for e in ledger.by_role(Role.PROCESS_EMISSIONS)],
        attributed_entries=[e.id for e in ledger.by_role(Role.ATTRIBUTED_EMISSIONS)],
        attribution_entry=attribution_id,
        attribution_conflict=attribution_conflict,
        duplicates=duplicates,
        precursors=precursors,
        production_entries=[e.id for e in ledger.by_role(Role.PRODUCTION)],
        shipment_entry=shipment[0].id if shipment else None,
        electricity_entries=[e.id for e in ledger.by_role(Role.ELECTRICITY)],
        warnings=warnings,
    )

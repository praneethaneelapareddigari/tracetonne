"""Deterministic CBAM embedded-emissions engine (Decimal arithmetic; rounding only on display).

    Em_fuel,f   = AD_f x NCV_f x EF_f x OF_f
    AttrEm      = dedicated (fuel + process)                  counted in full
                + shared (fuel + process) x attribution share  plant-level; share needs a documented basis
                + already-attributed product emissions        never multiplied again
    EE_InpMat   = sum over precursor batches i of M_i x SEE_i (M_i includes offcuts, scrap and rejects)
    SEE_good    = (AttrEm + EE_InpMat) / AL
    SEE_default = year-specific default value                 (mark-up already included; never multiplied again)

Only direct emissions count for iron and steel. Electricity appears only as context.
Supplier values are labelled verified or unverified; unverified data is never presented as verified.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from . import FORMULA_VERSION
from .case import DEDICATED, SHARED, CaseInputs
from .ledger import Ledger
from .registry import Registry


class CalculationError(Exception):
    pass


@dataclass
class ScenarioResult:
    code: str
    name: str
    available: bool
    see: Decimal | None = None                     # tCO2e per tonne of product
    shipment_emissions: Decimal | None = None      # tCO2e
    attributed_direct: Decimal | None = None       # tCO2e for the period
    precursor_emissions: Decimal | None = None     # tCO2e for the period
    data_basis: str = ""                           # e.g. "unverified supplier data"
    lines: list[dict] = field(default_factory=list)  # step-by-step working
    entries_used: list[str] = field(default_factory=list)
    references: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    blocked_reason: str | None = None


@dataclass
class CaseResult:
    product_cn8: str
    origin: str
    year: int
    reporting_period: str
    formula_version: str
    production_t: Decimal
    shipment_t: Decimal | None
    scenarios: dict[str, ScenarioResult]
    data_gaps: list[str]
    warnings: list[str]
    data_quality: list[str]          # always shown in the report; never hidden
    context: dict
    uses_placeholders: bool
    entries_used: list[str]
    unreviewed_entries: list[str]


def _add(items: list[str], msg: str) -> None:
    if msg not in items:
        items.append(msg)


def _is_verified(entry) -> bool:
    return str(entry.meta.get("verified", "")).strip().lower() in {"yes", "true", "verified"}


def calculate(ledger: Ledger, inputs: CaseInputs, registry: Registry) -> CaseResult:
    cfg = inputs.config
    warnings = list(inputs.warnings)
    data_gaps: list[str] = []
    quality: list[str] = []

    # Activity level
    if not inputs.production_entries:
        raise CalculationError("No production quantity (activity level) in the ledger.")
    al = sum((ledger.get(i).value for i in inputs.production_entries), Decimal(0))
    if al <= 0:
        raise CalculationError("Production quantity (activity level) must be greater than zero.")

    # Direct emissions, kept in three buckets so nothing is allocated twice
    lines, refs, ids = [], [], []
    bucket = {SHARED: Decimal(0), DEDICATED: Decimal(0)}
    for f in inputs.fuels:
        t = ledger.get(f.tonnes_entry)
        ff = registry.fuel(f.fuel)
        em = t.value * ff.ncv_tj_per_t * ff.ef_tco2_per_tj * ff.oxidation_factor
        bucket[f.allocation] += em
        ids += [f.tonnes_entry, *t.derived_from]
        _add(refs, f"Fuel factor {ff.fuel}: {ff.reference}")
        if ff.is_placeholder:
            _add(quality, f"Fuel factor for {ff.fuel} is not yet confirmed against 2025/2547 ({ff.version}).")
        if not ff.oxidation_factor_verified:
            _add(quality, f"Oxidation factor {ff.oxidation_factor} for {ff.fuel} is assumed, not yet confirmed "
                          "against the 2025/2547 rules for calculation factors.")
        lines.append({"step": f"Fuel {ff.fuel} ({f.tonnes_entry}, {f.allocation})",
                      "calculation": f"{t.value} t x {ff.ncv_tj_per_t} TJ/t x {ff.ef_tco2_per_tj} tCO2/TJ x {ff.oxidation_factor}",
                      "result": em, "unit": "tCO2"})
    for eid, alloc in inputs.process_emission_entries:
        v = ledger.get(eid).value
        bucket[alloc] += v
        ids.append(eid)
        lines.append({"step": f"Process emissions ({eid}, {alloc})", "calculation": "as recorded", "result": v, "unit": "tCO2"})
    already = Decimal(0)
    for eid in inputs.attributed_entries:
        already += ledger.get(eid).value
        ids.append(eid)
        lines.append({"step": f"Already attributed to this product ({eid})", "calculation": "as recorded, not re-shared",
                      "result": ledger.get(eid).value, "unit": "tCO2"})
    if not inputs.fuels and not inputs.process_emission_entries and not inputs.attributed_entries:
        warnings.append("No fuel or process evidence: direct emissions are zero. Confirm the plant burns no fuel.")

    attr_blocked = None
    share_part = Decimal(0)
    if bucket[SHARED] > 0:
        if inputs.attribution_conflict:
            attr_blocked = inputs.attribution_conflict
        elif inputs.attribution_entry is None:
            attr_blocked = ("Plant-level (shared) emissions found but no attribution share: "
                            "actual attributed emissions cannot be calculated.")
        else:
            a = ledger.get(inputs.attribution_entry)
            if not (Decimal(0) <= a.value <= Decimal(1)):
                raise CalculationError("Attribution share must be between 0 and 1.")
            if not a.meta.get("basis"):
                attr_blocked = (f"Attribution share {a.id} has no documented basis (e.g. furnace hours or heat "
                                "consumption by product). A bare percentage is not a defensible allocation.")
            else:
                share_part = bucket[SHARED] * a.value
                ids += [a.id, *a.derived_from]
                if a.meta.get("measured") != "yes":
                    _add(quality, f"Attribution share {a.id} was entered directly; the supporting measurements "
                                  "(e.g. furnace hours for this product and in total) are not recorded in the ledger.")
                lines.append({"step": f"Shared emissions attributed to this product ({a.id})",
                              "calculation": f"{bucket[SHARED]} x {a.value} [basis: {a.meta['basis']}]",
                              "result": share_part, "unit": "tCO2"})
    if attr_blocked:
        warnings.append(attr_blocked)
    attr_em = bucket[DEDICATED] + share_part + already
    if not attr_blocked and (bucket[SHARED] > 0 or already > 0):
        lines.append({"step": "Attributed direct emissions",
                      "calculation": f"{bucket[DEDICATED]} dedicated + {share_part} shared + {already} already attributed",
                      "result": attr_em, "unit": "tCO2"})

    # Precursor batches
    for p in inputs.precursors:
        if not p.config.classification_confirmed:
            _add(quality, f"{p.config.name}: CN {p.config.cn8} is PROVISIONAL - {p.config.classification_note or 'not yet confirmed'}")
    supplier_conflicts = [p.supplier_conflict for p in inputs.precursors if p.supplier_conflict]
    incomplete = [p.incomplete for p in inputs.precursors if p.incomplete]

    def precursor_block(use_supplier: bool, s: ScenarioResult):
        total = Decimal(0)
        plines, pids, prefs, bases = [], [], [], set()
        for p in inputs.precursors:
            m = ledger.get(p.consumed_entry)
            pids += [p.consumed_entry, *m.derived_from]
            if use_supplier and p.supplier_see_entry:
                se = ledger.get(p.supplier_see_entry)
                see = se.value
                pids += p.supplier_see_entries  # identical values from several documents: cite them all
                if _is_verified(se):
                    label, basis = f"supplier value, verified ({se.id})", "verified supplier data"
                else:
                    label, basis = f"supplier value, UNVERIFIED ({se.id})", "unverified supplier data"
                    msg = f"{p.config.name}: supplier value {se.id} is not verified by an accredited verifier."
                    _add(data_gaps, msg)
                    _add(s.warnings, msg)
                bases.add(basis)
            else:
                dv = registry.default_value(p.config.cn8, p.config.origin)
                if dv is None:
                    return None, plines, pids, prefs, bases, f"No default value for precursor CN {p.config.cn8} / {p.config.origin}."
                if dv.is_placeholder:
                    _add(quality, f"Default value for CN {dv.cn8} ({dv.origin}) is a PLACEHOLDER, not the official 2025/2621 figure.")
                if not p.config.classification_confirmed:
                    bases.add("provisional precursor classification")
                    _add(s.warnings, f"{p.config.name}: default looked up under PROVISIONAL CN {p.config.cn8}; "
                                     "the value may change once the classification is confirmed.")
                else:
                    _add(prefs, f"Classification of {p.config.name}: CN {p.config.cn8}, confirmed by "
                                f"{p.config.classified_by} ({p.config.classification_evidence})")
                if cfg.apply_precursor_markup:
                    see = dv.for_year(cfg.year)
                    label = f"default {cfg.year} column (mark-up switch ON - interpretation not yet documented)"
                    _add(s.warnings, "Precursor mark-up switch is ON; this interpretation is not yet documented.")
                else:
                    see = dv.direct
                    label = "default direct value, no mark-up"
                _add(prefs, f"Precursor default: {dv.reference}")
                bases.add("default values")
                if use_supplier:
                    gap = f"{p.config.name}: no supplier emissions data; default value used."
                    _add(data_gaps, gap)
                    _add(s.warnings, gap)
            em = m.value * see
            total += em
            plines.append({"step": f"Precursor {p.config.name} (CN {p.config.cn8})",
                           "calculation": f"{m.value} t x {see} tCO2e/t [{label}]", "result": em, "unit": "tCO2e"})
        return total, plines, pids, prefs, bases, None

    scenarios: dict[str, ScenarioResult] = {}
    shipment_t = ledger.get(inputs.shipment_entry).value if inputs.shipment_entry else None

    for code, base_name, use_supplier in (("A", "Actual", True), ("B", "Hybrid: own data + precursor defaults", False)):
        s = ScenarioResult(code, base_name, available=False)
        scenarios[code] = s
        if attr_blocked:
            s.blocked_reason = attr_blocked
            continue
        if incomplete:
            s.blocked_reason = " ".join(incomplete)
            continue
        if inputs.duplicates:
            s.blocked_reason = "Possible duplicate records: " + "; ".join(inputs.duplicates) + "."
            continue
        if code == "A" and supplier_conflicts:
            s.blocked_reason = " ".join(supplier_conflicts)
            continue
        ee, plines, pids, prefs, bases, err = precursor_block(use_supplier, s)
        if err:
            s.blocked_reason = err
            continue
        s.available = True
        s.data_basis = ", ".join(sorted(bases))
        if code == "A":
            if "unverified supplier data" in bases:
                s.name = "Actual (includes unverified supplier data)"
            elif "verified supplier data" in bases and bases == {"verified supplier data"}:
                s.name = "Actual (verified supplier data)"
            else:
                s.name = "Actual (partly default values)"
        s.attributed_direct = attr_em
        s.precursor_emissions = ee
        s.see = (attr_em + ee) / al
        s.lines = lines + plines + [{"step": "Specific embedded emissions",
                                     "calculation": f"({attr_em} + {ee}) / {al} t", "result": s.see, "unit": "tCO2e/t"}]
        s.entries_used = sorted(set(inputs.production_entries + ids + pids))
        s.references = refs + prefs
        if shipment_t is not None:
            s.shipment_emissions = s.see * shipment_t

    # Scenario C: final-good default for the year
    c = ScenarioResult("C", "Full default", available=False)
    dv = registry.default_value(cfg.product_cn8, cfg.origin)
    if dv is None:
        c.blocked_reason = f"No default value loaded for CN {cfg.product_cn8} / {cfg.origin}."
    else:
        if dv.is_placeholder:
            _add(quality, f"Default value for CN {dv.cn8} ({dv.origin}) is a PLACEHOLDER, not the official 2025/2621 figure.")
        c.available = True
        c.data_basis = "default values"
        c.see = dv.for_year(cfg.year)
        c.lines = [{"step": f"Default value {cfg.year}", "calculation": "year-specific column, read as published",
                    "result": c.see, "unit": "tCO2e/t"}]
        c.references = [f"Product default: {dv.reference}"]
        if shipment_t is not None:
            c.shipment_emissions = c.see * shipment_t
    scenarios["C"] = c

    # Context only: electricity footprint (never part of SEE for iron and steel)
    context = {}
    if inputs.electricity_entries:
        mwh = sum((_mwh(ledger.get(i)) for i in inputs.electricity_entries), Decimal(0))
        gf, gref = registry.grid_factor(cfg.grid)
        context = {"electricity_mwh": mwh, "grid_factor": gf, "grid_reference": gref,
                   "electricity_tco2": mwh * gf, "entries": list(inputs.electricity_entries),
                   "note": "Context only. Indirect emissions are not included for iron and steel goods."}

    if any(r.is_placeholder for r in registry.annex1):
        _add(quality, "CBAM scope list (Annex I) has not yet been verified against the consolidated regulation.")
    for w in inputs.warnings:
        if "indicative density" in w:
            _add(quality, w)

    used = sorted({i for s in scenarios.values() for i in s.entries_used})
    if inputs.shipment_entry:
        used.append(inputs.shipment_entry)
    unreviewed = [e.id for e in ledger.needs_review(used)]
    if unreviewed:
        warnings.append(f"{len(unreviewed)} input(s) still need human review: {', '.join(unreviewed)}.")

    return CaseResult(
        product_cn8=cfg.product_cn8, origin=cfg.origin, year=cfg.year, reporting_period=cfg.reporting_period,
        formula_version=FORMULA_VERSION, production_t=al, shipment_t=shipment_t, scenarios=scenarios,
        data_gaps=data_gaps, warnings=warnings, data_quality=quality, context=context,
        uses_placeholders=registry.uses_placeholders(), entries_used=used, unreviewed_entries=unreviewed,
    )


def _mwh(e) -> Decimal:
    u = e.unit.lower()
    if u == "mwh":
        return e.value
    if u == "kwh":
        return e.value / Decimal(1000)
    raise CalculationError(f"Unsupported electricity unit {e.unit!r} in {e.id}")

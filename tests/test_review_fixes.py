"""Regression tests for the code review of 23 Nov 2026."""

from decimal import Decimal

from tracetonne.calculator import calculate
from tracetonne.case import build_inputs
from tracetonne.ledger import LedgerEntry, Role, Status
from tracetonne.report import build_html


def run(ledger, config, reg):
    return calculate(ledger, build_inputs(ledger, config, reg), reg)


def _add(ledger, id, role, value, **meta):
    ledger.add(LedgerEntry(id=id, role=role, value=value, unit="t", status=Status.DOCUMENTED,
                           source="DOC-TEST", meta=meta))


# 1. Unverified supplier data is never presented as plain "Actual"
def test_unverified_supplier_data_is_labelled(demo, reg):
    ledger, config, _ = demo
    a = run(ledger, config, reg).scenarios["A"]
    assert a.name == "Actual (includes unverified supplier data)"
    assert "unverified supplier data" in a.data_basis
    assert any("not verified" in w for w in a.warnings)


def test_verified_supplier_data_is_labelled_verified(demo, reg):
    ledger, config, _ = demo
    for i in ("E-SUP-A-NA", "E-SUP-A-B"):
        ledger.get(i).meta["verified"] = "yes"
    r = run(ledger, config, reg)
    assert r.scenarios["A"].name == "Actual (verified supplier data)"
    assert not any("not verified" in g for g in r.data_gaps)


# 2. Precursor batches are calculated separately, each with its own CN code and value
def test_precursor_batches_are_separate(demo, reg):
    ledger, config, _ = demo
    ledger.get("E-SUP-A-B").value = Decimal("2.60")  # boron rod has a different supplier value
    a = run(ledger, config, reg).scenarios["A"]
    steps = [l for l in a.lines if l["step"].startswith("Precursor")]
    assert len(steps) == 2
    assert {s["result"] for s in steps} == {Decimal("660.00"), Decimal("364.000")}  # 300 x 2.20, 140 x 2.60
    assert a.see == (Decimal("105.4704") + Decimal("660") + Decimal("364")) / Decimal("400")


def test_classification_doubt_is_reported(demo, reg):
    ledger, config, _ = demo
    r = run(ledger, config, reg)
    assert any("boron" in q.lower() and "72279010" in q for q in r.data_quality)


# 3. Attribution: no double allocation, basis required
def test_attributed_emissions_are_not_reshared(demo, reg):
    ledger, config, _ = demo
    config.shared_furnace = True
    ledger.add(LedgerEntry(id="E-ATTR", role=Role.ATTRIBUTION_SHARE, value="0.5", unit="share",
                           status=Status.DOCUMENTED, source="DOC-X", meta={"basis": "heat consumption by product"}))
    _add(ledger, "E-ATTRIB-PROC", Role.ATTRIBUTED_EMISSIONS, "10")
    a = run(ledger, config, reg).scenarios["A"]
    # all fuel is shared here: 105.4704 x 0.5 + 10 already attributed (not halved)
    assert a.attributed_direct == Decimal("105.4704") * Decimal("0.5") + Decimal("10")


def test_dedicated_fuel_is_not_shared(demo, reg):
    ledger, config, _ = demo
    config.shared_furnace = True
    ledger.get("E-HSD-1").meta["allocation"] = "dedicated"
    ledger.add(LedgerEntry(id="E-ATTR", role=Role.ATTRIBUTION_SHARE, value="0.5", unit="share",
                           status=Status.DOCUMENTED, source="DOC-X", meta={"basis": "furnace hours"}))
    a = run(ledger, config, reg).scenarios["A"]
    lpg = Decimal("30") * Decimal("0.0473") * Decimal("63.1")
    hsd = Decimal("5") * Decimal("0.0430") * Decimal("74.1")
    assert a.attributed_direct == lpg * Decimal("0.5") + hsd


def test_share_without_basis_blocks_actual(demo, reg):
    ledger, config, _ = demo
    config.shared_furnace = True
    ledger.add(LedgerEntry(id="E-ATTR", role=Role.ATTRIBUTION_SHARE, value="0.5", unit="share",
                           status=Status.DOCUMENTED, source="DOC-X"))
    r = run(ledger, config, reg)
    assert not r.scenarios["A"].available
    assert "no documented basis" in r.scenarios["A"].blocked_reason


# 4. The report never says "None" while reference data is placeholder or unverified
def test_report_shows_data_quality_and_gaps(demo, reg):
    ledger, config, docs = demo
    ledger.confirm("E-PROD-Q3", "Quality head")
    r = run(ledger, config, reg)
    html = build_html(ledger, config, r, docs)
    assert r.data_quality and r.data_gaps
    assert "PLACEHOLDER" in html and "not verified" in html and "boron" in html
    assert "Data gaps and warnings</h2><p>None" not in html

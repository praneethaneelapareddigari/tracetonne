"""Tests from the calculation spec (section: Open questions and tests)."""

from decimal import Decimal

import pytest

from tracetonne.calculator import CalculationError, calculate
from tracetonne.case import build_inputs
from tracetonne.ledger import LedgerEntry, Role, Status
from tracetonne.report import ReportBlocked, build_html

Q = Decimal("0.001")


def run(ledger, config, reg):
    return calculate(ledger, build_inputs(ledger, config, reg), reg)


def test_1_worked_example_exact(demo, reg):
    ledger, config, _ = demo
    r = run(ledger, config, reg)
    a, b, c = r.scenarios["A"], r.scenarios["B"], r.scenarios["C"]
    assert a.see == Decimal("2.683676")
    assert a.see.quantize(Q) == Decimal("2.684")
    assert b.see.quantize(Q) == Decimal("3.564")
    # Scenario C reads the published year column unchanged: no second mark-up
    assert c.see == Decimal("3.52")
    config.year = 2028
    assert run(ledger, config, reg).scenarios["C"].see == Decimal("4.16")


def test_precursor_consumption_from_stock_balance(demo, reg):
    ledger, config, _ = demo
    build_inputs(ledger, config, reg)
    assert ledger.get("D-consumed-wire_rod_nonalloy").value == Decimal("300")  # 30 + 150 + 160 - 40
    assert ledger.get("D-consumed-wire_rod_boron").value == Decimal("140")     # 10 + 140 - 10


def test_2_electricity_changes_context_not_see(demo, reg):
    ledger, config, _ = demo
    before = run(ledger, config, reg)
    ledger.get("E-EB-Q3").value = Decimal("999")
    after = run(ledger, config, reg)
    assert after.scenarios["A"].see == before.scenarios["A"].see
    assert after.context["electricity_tco2"] != before.context["electricity_tco2"]


def test_3_missing_supplier_see_falls_back_with_data_gap(demo, reg):
    ledger, config, _ = demo
    ledger.remove("E-SUP-A-NA")
    ledger.remove("E-SUP-A-B")
    r = run(ledger, config, reg)
    assert r.scenarios["A"].see == r.scenarios["B"].see  # A now uses the defaults for both batches
    assert any("no supplier emissions data" in g for g in r.data_gaps)


def test_4_needs_review_blocks_report(demo, reg):
    ledger, config, docs = demo
    r = run(ledger, config, reg)
    assert r.unreviewed_entries == ["E-PROD-Q3"]
    with pytest.raises(ReportBlocked):
        build_html(ledger, config, r, docs)
    ledger.confirm("E-PROD-Q3", "Quality head")
    html = build_html(ledger, config, run(ledger, config, reg), docs)
    assert "E-PROD-Q3" in html and "DEMONSTRATION ONLY" in html


def test_4b_reviewer_correction_is_logged(demo, reg):
    ledger, config, _ = demo
    e = ledger.confirm("E-PROD-Q3", "Quality head", "410")
    assert e.value == Decimal("410") and e.status == Status.DOCUMENTED and "Corrected from 400" in e.note


def test_5_zero_production_raises(demo, reg):
    ledger, config, _ = demo
    ledger.get("E-PROD-Q3").value = Decimal("0")
    with pytest.raises(CalculationError):
        run(ledger, config, reg)


def test_6_shared_furnace_without_basis_blocks_actual(demo, reg):
    ledger, config, _ = demo
    config.shared_furnace = True
    r = run(ledger, config, reg)
    assert not r.scenarios["A"].available and not r.scenarios["B"].available
    assert r.scenarios["C"].available
    ledger.add(LedgerEntry(id="E-ATTR", role=Role.ATTRIBUTION_SHARE, value="0.5", unit="share",
                           status=Status.DOCUMENTED, source="DOC-X", meta={"basis": "furnace hours by product"}))
    r2 = run(ledger, config, reg)
    assert r2.scenarios["A"].available
    assert r2.scenarios["A"].attributed_direct == Decimal("105.4704") * Decimal("0.5")


def test_7_markup_switch_changes_only_b(demo, reg):
    ledger, config, _ = demo
    off = run(ledger, config, reg)
    config.apply_precursor_markup = True
    on = run(ledger, config, reg)
    assert on.scenarios["A"].see == off.scenarios["A"].see
    assert on.scenarios["C"].see == off.scenarios["C"].see
    assert on.scenarios["B"].see != off.scenarios["B"].see
    assert any("mark-up switch is ON" in w for w in on.scenarios["B"].warnings)


def test_8_result_lists_entries_and_metadata(demo, reg):
    ledger, config, _ = demo
    r = run(ledger, config, reg)
    a = r.scenarios["A"]
    for eid in ["E-LPG-1", "E-LPG-2", "E-HSD-1", "E-WR-1", "E-WR-2", "E-WR-3", "E-STK-OPEN-NA",
                "E-STK-CLOSE-NA", "E-STK-OPEN-B", "E-STK-CLOSE-B", "E-SUP-A-NA", "E-SUP-A-B", "E-PROD-Q3"]:
        assert eid in a.entries_used
    assert "E-EB-Q3" not in a.entries_used
    assert r.product_cn8 == "73181595" and r.origin == "IN" and r.reporting_period and r.formula_version
    assert a.references and r.uses_placeholders


def test_kl_fuel_converted_with_logged_derivation(demo, reg):
    ledger, config, _ = demo
    ledger.add(LedgerEntry(id="E-FO", role=Role.FUEL, value="2", unit="kL", status=Status.DOCUMENTED,
                           source="DOC-Y", meta={"fuel": "FURNACE_OIL", "density_t_per_kl": "0.96"}))
    inputs = build_inputs(ledger, config, reg)
    d = ledger.get("D-E-FO-t")
    assert d.value == Decimal("1.92") and d.status == Status.DERIVED and "invoice density" in d.note
    assert not any("E-FO" in w for w in inputs.warnings)

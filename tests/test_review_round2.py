"""Regression tests for the second code review (23 Nov 2026)."""

from decimal import Decimal

import pytest

from tracetonne.calculator import calculate
from tracetonne.case import CaseError, build_inputs
from tracetonne.ledger import LedgerEntry, Role, Status


def run(ledger, config, reg):
    return calculate(ledger, build_inputs(ledger, config, reg), reg)


def _entry(id, role, value, unit="t", **meta):
    return LedgerEntry(id=id, role=role, value=value, unit=unit, status=Status.DOCUMENTED, source="DOC-T", meta=meta)


# 1. Several supplier values for one precursor batch
def test_differing_supplier_values_block_actual(demo, reg):
    ledger, config, _ = demo
    ledger.add(_entry("E-SUP-A-NA-2", Role.PRECURSOR_SUPPLIER_SEE, "1.80", "tCO2e/t",
                      precursor="wire_rod_nonalloy", verified="no"))
    r = run(ledger, config, reg)
    assert not r.scenarios["A"].available
    assert "Split the purchases" in r.scenarios["A"].blocked_reason
    assert r.scenarios["B"].available and r.scenarios["C"].available  # defaults are unaffected


def test_identical_supplier_values_are_all_cited(demo, reg):
    ledger, config, _ = demo
    ledger.add(_entry("E-SUP-A-NA-COPY", Role.PRECURSOR_SUPPLIER_SEE, "2.20", "tCO2e/t",
                      precursor="wire_rod_nonalloy", verified="no"))
    a = run(ledger, config, reg).scenarios["A"]
    assert a.available and a.see.quantize(Decimal("0.001")) == Decimal("2.684")
    assert {"E-SUP-A-NA", "E-SUP-A-NA-COPY"} <= set(a.entries_used)


# 2. Attribution from recorded measurements
def test_attribution_share_from_measurements(demo, reg):
    ledger, config, _ = demo
    config.shared_furnace = True
    ledger.add(_entry("E-HRS-BOLT", Role.ATTRIBUTION_PRODUCT_MEASURE, "1500", "h"))
    ledger.add(_entry("E-HRS-TOTAL", Role.ATTRIBUTION_TOTAL_MEASURE, "2000", "h"))
    r = run(ledger, config, reg)
    a = r.scenarios["A"]
    assert ledger.get("D-attribution-share").value == Decimal("0.75")
    assert a.attributed_direct == Decimal("105.4704") * Decimal("0.75")
    assert {"E-HRS-BOLT", "E-HRS-TOTAL", "D-attribution-share"} <= set(a.entries_used)
    assert not any("entered directly" in q for q in r.data_quality)


def test_direct_share_is_flagged_as_weaker_evidence(demo, reg):
    ledger, config, _ = demo
    config.shared_furnace = True
    ledger.add(_entry("E-ATTR", Role.ATTRIBUTION_SHARE, "0.75", "share", basis="furnace hours"))
    r = run(ledger, config, reg)
    assert r.scenarios["A"].available
    assert any("entered directly" in q for q in r.data_quality)


def test_mismatched_measurement_units_rejected(demo, reg):
    ledger, config, _ = demo
    config.shared_furnace = True
    ledger.add(_entry("E-HRS-BOLT", Role.ATTRIBUTION_PRODUCT_MEASURE, "1500", "h"))
    ledger.add(_entry("E-GJ-TOTAL", Role.ATTRIBUTION_TOTAL_MEASURE, "900", "GJ"))
    with pytest.raises(CaseError):
        build_inputs(ledger, config, reg)


# 3. Classification stays provisional until confirmed with evidence
def test_classification_provisional_by_default(demo, reg):
    ledger, config, _ = demo
    r = run(ledger, config, reg)
    b = r.scenarios["B"]
    assert "provisional precursor classification" in b.data_basis
    assert any("PROVISIONAL" in q and "72279010" in q for q in r.data_quality)


def test_classification_needs_evidence(demo, reg):
    _, config, _ = demo
    boron = next(p for p in config.precursors if p.key == "wire_rod_boron")
    with pytest.raises(ValueError):
        boron.confirm_classification("72279010", "   ", "Export head")
    assert not boron.classification_confirmed


def test_confirmed_classification_is_cited(demo, reg):
    ledger, config, _ = demo
    for p in config.precursors:
        p.confirm_classification(p.cn8, f"Mill test certificate for {p.key}", "Export head")
    r = run(ledger, config, reg)
    assert not any("PROVISIONAL" in q for q in r.data_quality)
    assert "provisional" not in r.scenarios["B"].data_basis
    assert any("confirmed by Export head" in ref for ref in r.scenarios["B"].references)

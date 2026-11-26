"""Regression tests for the fifth code review (26 Nov 2026): CN-code levels and report status."""

import pytest

from tracetonne.calculator import calculate
from tracetonne.case import build_inputs
from tracetonne.ledger import LedgerEntry, Role, Status
from tracetonne.registry import Registry
from tracetonne.report import build_html
from tracetonne.scope import check_scope
from tracetonne.status import COMPLETE, DRAFT, report_status


def run(ledger, config, reg, docs=None):
    return calculate(ledger, build_inputs(ledger, config, reg, docs), reg)


@pytest.fixture
def reg_with_cn():
    r = Registry()  # own instance: tests add codes and real-looking values
    r.valid_cn = {"73181595": {"description": "test row", "version": "test"}}
    return r


# P0: CN-code validation levels
def test_heading_only_without_nomenclature(reg):
    res = check_scope("73181595", reg)
    assert res.status == "in_scope" and res.code_level == "heading"
    assert "cannot be validated" in res.code_note


def test_exact_code_when_in_nomenclature(reg_with_cn):
    res = check_scope("7318 15 95", reg_with_cn)
    assert res.code_level == "exact"


def test_unknown_code_is_pending(reg_with_cn):
    res = check_scope("73181599", reg_with_cn)  # in scope by heading, but not a listed code
    assert res.status == "in_scope" and res.code_level == "pending"


def test_short_code_is_heading_and_bad_lengths_invalid(reg):
    assert check_scope("7318", reg).code_level == "heading"
    assert check_scope("73181", reg).status == "invalid"
    assert check_scope("7318159510", reg).code == "73181595"  # TARIC 10-digit cut to CN 8


def test_product_classification_needs_evidence(demo):
    _, config, _ = demo
    with pytest.raises(ValueError):
        config.confirm_product_classification("73181595", "", "Export head")
    config.confirm_product_classification("73181595", "Broker opinion 2026/114", "Export head")
    assert config.product_classification_confirmed


# P1: evidence completeness status
def test_demo_report_is_draft_with_reasons(demo, reg):
    ledger, config, docs = demo
    ledger.confirm("E-PROD-Q3", "Quality head")
    rs = report_status(ledger, config, run(ledger, config, reg, docs), docs, reg)
    assert rs.status == DRAFT
    names = {c.name: c for c in rs.checks}
    assert names["Evidence"].ok                      # every demo input has its original page
    assert not names["Classification"].ok and not names["Regulatory data"].ok


def test_value_only_input_makes_evidence_incomplete(demo, reg):
    ledger, config, docs = demo
    docs = docs + [{"id": "DOC-MAN", "type": "Fuel invoice", "title": "typed in"}]
    ledger.add(LedgerEntry(id="M-1", role=Role.FUEL, value="1", unit="t", status=Status.DOCUMENTED,
                           source="DOC-MAN", meta={"fuel": "LPG"}))
    rs = report_status(ledger, config, run(ledger, config, reg, docs), docs, reg)
    ev = next(c for c in rs.checks if c.name == "Evidence")
    assert not ev.ok and any("M-1" in r for r in ev.reasons)


def test_everything_resolved_gives_evidence_complete(demo, reg_with_cn):
    ledger, config, docs = demo
    reg = reg_with_cn
    for dv in reg.defaults.values():  # simulate officially loaded values (test only)
        object.__setattr__(dv, "is_placeholder", False)
    ledger.confirm("E-PROD-Q3", "Quality head")
    config.confirm_product_classification("73181595", "Broker opinion 2026/114", "Export head")
    for p in config.precursors:
        p.confirm_classification(p.cn8, f"Mill test certificate for {p.key}", "Export head")
    result = run(ledger, config, reg, docs)
    rs = report_status(ledger, config, result, docs, reg)
    assert rs.status == COMPLETE, rs.reasons
    assert "Report status: EVIDENCE-COMPLETE" in build_html(ledger, config, result, docs, reg)


def test_report_shows_draft_banner(demo, reg):
    ledger, config, docs = demo
    ledger.confirm("E-PROD-Q3", "Quality head")
    html = build_html(ledger, config, run(ledger, config, reg, docs), docs, reg)
    assert "Report status: DRAFT" in html and "must not be presented as fully evidence-backed" in html

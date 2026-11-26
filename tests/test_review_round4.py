"""Regression tests for the fourth code review (26 Nov 2026)."""

import shutil
from decimal import Decimal

import pytest
from PIL import Image

from tracetonne.calculator import calculate
from tracetonne.case import build_inputs, find_duplicates
from tracetonne.documents import PROJECT_ROOT, crop_around, integrity
from tracetonne.extraction import items_to_entries, valid_bbox
from tracetonne.ledger import LedgerEntry, Role, Status
from tracetonne.report import ReportBlocked, build_html


def run(ledger, config, reg, docs=None):
    return calculate(ledger, build_inputs(ledger, config, reg, docs), reg)


def isolated_docs(docs, tmp_path):
    """Copy the demo page files into tmp so tests can damage them safely."""
    out = []
    for d in docs:
        d = dict(d)
        if d.get("page_files"):
            new = {}
            for page, rel in d["page_files"].items():
                dst = tmp_path / f"{d['id']}-p{page}.png"
                shutil.copy(PROJECT_ROOT / rel, dst)
                new[page] = str(dst)
            d["page_files"] = new
        out.append(d)
    return out


# Field-level vs page-level evidence from extraction
def test_model_bbox_is_kept_as_approximate_field_evidence():
    items = [{"role": "fuel", "value": "18", "unit": "t", "fuel": "LPG", "excerpt": "LPG 18 MT", "page": 1,
              "handwritten": False, "confidence": 0.95, "bbox": [0.1, 0.3, 0.5, 0.33],
              "document_number": "LPG/0712", "line_id": "1"}]
    (e,), _ = items_to_entries(items, "DOC-1", "Fuel invoice", None)
    assert e.meta["evidence_level"] == "field" and e.meta["bbox_source"] == "model"
    assert e.meta["document_number"] == "LPG/0712" and e.meta["line_id"] == "1"


@pytest.mark.parametrize("bad", [None, [0.5, 0.3, 0.1, 0.33], [0, 0, 1.4, 0.2], ["a", 0, 1, 1], [0.1, 0.2, 0.3]])
def test_malformed_bbox_falls_back_to_page_evidence(bad):
    assert valid_bbox(bad) is None
    items = [{"role": "fuel", "value": "18", "unit": "t", "fuel": "LPG", "excerpt": "x", "page": 1,
              "handwritten": False, "confidence": 0.95, "bbox": bad}]
    (e,), _ = items_to_entries(items, "DOC-1", "Fuel invoice", None)
    assert e.meta["evidence_level"] == "page" and "bbox" not in e.meta


# Crop follows the value, wherever it is on the page
def test_crop_keeps_a_value_near_the_bottom():
    img = Image.new("RGB", (1000, 2000), "white")
    bbox = [0.1, 0.93, 0.6, 0.95]
    crop = crop_around(img, bbox)
    top = 2000 - crop.height  # crop is clamped to the page bottom
    assert top <= 0.93 * 2000 and crop.height >= 0.25 * 2000
    assert crop_around(img, None).size == img.size  # page-level evidence: whole page


# Integrity is enforced, not just displayed
def test_altered_source_file_blocks_report(demo, reg, tmp_path):
    ledger, config, docs = demo
    docs = isolated_docs(docs, tmp_path)
    ledger.confirm("E-PROD-Q3", "Quality head")
    assert build_html(ledger, config, run(ledger, config, reg, docs), docs)  # intact: report builds
    target = next(d for d in docs if d["id"] == "DOC-WR-1240")
    Image.new("RGB", (50, 50), "black").save(target["page_files"]["1"])  # tamper
    assert integrity(target)[0] == "modified"
    with pytest.raises(ReportBlocked) as exc:
        build_html(ledger, config, run(ledger, config, reg, docs), docs)
    assert "E-WR-3" in exc.value.entry_ids and "altered" in exc.value.reason


def test_missing_source_file_blocks_report(demo, reg, tmp_path):
    ledger, config, docs = demo
    docs = isolated_docs(docs, tmp_path)
    ledger.confirm("E-PROD-Q3", "Quality head")
    target = next(d for d in docs if d["id"] == "DOC-SUP-A-EM")
    (tmp_path / "DOC-SUP-A-EM-p1.png").unlink()
    assert integrity(target)[0] == "missing"
    with pytest.raises(ReportBlocked) as exc:
        build_html(ledger, config, run(ledger, config, reg, docs), docs)
    assert {"E-SUP-A-NA", "E-SUP-A-B"} <= set(exc.value.entry_ids)


def test_value_without_original_is_allowed_but_labelled(demo, reg):
    ledger, config, docs = demo
    ledger.confirm("E-PROD-Q3", "Quality head")
    docs = docs + [{"id": "DOC-MAN", "type": "Fuel invoice", "title": "typed in"}]
    ledger.add(LedgerEntry(id="M-1", role=Role.FUEL, value="1", unit="t", status=Status.DOCUMENTED,
                           source="DOC-MAN", excerpt="LPG 1 MT", meta={"fuel": "LPG", "document_number": "LPG/1"}))
    html = build_html(ledger, config, run(ledger, config, reg, docs), docs)
    assert "value only (no original file)" in html and "field, exact" in html


# Duplicates cannot inflate consumption or fuel
def test_same_invoice_line_twice_blocks(demo, reg):
    ledger, config, docs = demo
    ledger.add(LedgerEntry(id="E-WR-1-AGAIN", role=Role.PRECURSOR_PURCHASE, value="150", unit="t",
                           status=Status.DOCUMENTED, source="DOC-NEW", excerpt="re-uploaded",
                           meta={"precursor": "wire_rod_nonalloy", "document_number": "WR/1101", "line_id": "1"}))
    r = run(ledger, config, reg, docs)
    assert not r.scenarios["A"].available and not r.scenarios["B"].available
    assert "WR/1101" in r.scenarios["A"].blocked_reason.lower() or "wr/1101" in r.scenarios["A"].blocked_reason


def test_same_file_under_two_ids_blocks(demo, reg):
    ledger, config, docs = demo
    original = next(d for d in docs if d["id"] == "DOC-LPG-0712")
    docs = docs + [{**original, "id": "DOC-LPG-COPY", "title": "LPG invoice (uploaded again)"}]
    ledger.add(LedgerEntry(id="E-LPG-COPY", role=Role.FUEL, value="18", unit="t", status=Status.DOCUMENTED,
                           source="DOC-LPG-COPY", excerpt="LPG Bulk Qty 18.000 MT", meta={"fuel": "LPG"}))
    found = find_duplicates(ledger, docs)
    assert any("DOC-LPG-0712" in f and "DOC-LPG-COPY" in f for f in found)
    assert not run(ledger, config, reg, docs).scenarios["A"].available


def test_same_line_entered_twice_blocks(demo, reg):
    ledger, config, docs = demo
    e = ledger.get("E-HSD-1")
    ledger.add(LedgerEntry(id="E-HSD-1-DUP", role=Role.FUEL, value=e.value, unit="t", status=Status.DOCUMENTED,
                           source=e.source, page=e.page, excerpt=e.excerpt, meta={"fuel": "DIESEL"}))
    assert find_duplicates(ledger, docs)
    assert not run(ledger, config, reg, docs).scenarios["A"].available


def test_demo_has_no_false_duplicates(demo, reg):
    ledger, config, docs = demo
    assert find_duplicates(ledger, docs) == []
    assert run(ledger, config, reg, docs).scenarios["A"].see.quantize(Decimal("0.001")) == Decimal("2.684")


# Annex I exclusions (checked against the published text)
@pytest.mark.parametrize("code,status", [
    ("72044110", "excluded"),      # ferrous scrap
    ("72022100", "excluded"),      # ferro-silicon (7202 2)
    ("72023000", "excluded"),      # ferro-silico-manganese
    ("72029910", "excluded"),      # other ferro-alloys
    ("72021120", "in_scope"),      # ferro-manganese is covered
    ("72139110", "in_scope"),      # wire rod
    ("73181595", "in_scope"),      # bolts
    ("73151100", "not_listed"),    # chain: chapter 73 heading not in Annex I
    ("76151010", "not_listed"),    # aluminium table articles: not in Annex I
])
def test_annex1_scope_with_exclusions(reg, code, status):
    from tracetonne.scope import check_scope
    assert check_scope(code, reg).status == status


def test_fuel_factors_and_scope_are_verified(reg):
    assert all(not f.is_placeholder and f.oxidation_factor_verified for f in reg.fuels.values())
    assert all(not s.is_placeholder for s in reg.annex1)
    assert reg.fuel("LPG").ncv_tj_per_t == Decimal("0.0473") and reg.fuel("LPG").ef_tco2_per_tj == Decimal("63.1")

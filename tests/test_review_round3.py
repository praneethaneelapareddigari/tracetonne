"""Regression tests for the third code review (26 Nov 2026)."""

from decimal import Decimal

from tracetonne.calculator import calculate
from tracetonne.case import build_inputs
from tracetonne.documents import has_original, highlight, page_image, save_upload, verify_hash
from tracetonne.ledger import LedgerEntry, Role, Status


def run(ledger, config, reg):
    return calculate(ledger, build_inputs(ledger, config, reg), reg)


def _entry(id, role, value, unit="t", **meta):
    return LedgerEntry(id=id, role=role, value=value, unit=unit, status=Status.DOCUMENTED, source="DOC-T", meta=meta)


# P0-1: missing stock is not zero stock
def test_missing_closing_stock_blocks_a_and_b(demo, reg):
    ledger, config, _ = demo
    ledger.remove("E-STK-CLOSE-B")
    r = run(ledger, config, reg)
    for code in ("A", "B"):
        assert not r.scenarios[code].available
        assert "no closing stock record" in r.scenarios[code].blocked_reason
    assert r.scenarios["C"].available  # the default scenario needs no stock data


def test_documented_zero_stock_is_accepted(demo, reg):
    ledger, config, _ = demo
    ledger.get("E-STK-CLOSE-B").value = Decimal("0")
    ledger.get("E-STK-CLOSE-B").excerpt = "Closing balance 30-Sep wire rod SAE10B21 0.0 MT"
    r = run(ledger, config, reg)
    assert r.scenarios["A"].available
    assert ledger.get("D-consumed-wire_rod_boron").value == Decimal("150")  # 10 + 140 - 0


def test_conflicting_stock_records_block(demo, reg):
    ledger, config, _ = demo
    ledger.add(_entry("E-STK-OPEN-B-2", Role.PRECURSOR_OPENING_STOCK, "25", precursor="wire_rod_boron"))
    r = run(ledger, config, reg)
    assert not r.scenarios["A"].available
    assert "conflicting opening stock" in r.scenarios["A"].blocked_reason


def test_precursor_with_no_evidence_blocks_instead_of_vanishing(demo, reg):
    ledger, config, _ = demo
    for i in ("E-WR-3", "E-STK-OPEN-B", "E-STK-CLOSE-B"):
        ledger.remove(i)
    r = run(ledger, config, reg)
    assert not r.scenarios["A"].available and not r.scenarios["B"].available


# P0-2: conflicting attribution shares are never resolved by picking one
def test_conflicting_direct_shares_block(demo, reg):
    ledger, config, _ = demo
    config.shared_furnace = True
    ledger.add(_entry("E-ATTR-1", Role.ATTRIBUTION_SHARE, "0.60", "share", basis="furnace hours"))
    ledger.add(_entry("E-ATTR-2", Role.ATTRIBUTION_SHARE, "0.75", "share", basis="heat consumption"))
    r = run(ledger, config, reg)
    assert not r.scenarios["A"].available
    assert "Conflicting attribution shares" in r.scenarios["A"].blocked_reason


def test_direct_share_disagreeing_with_measurements_blocks(demo, reg):
    ledger, config, _ = demo
    config.shared_furnace = True
    ledger.add(_entry("E-HRS-BOLT", Role.ATTRIBUTION_PRODUCT_MEASURE, "1500", "h"))
    ledger.add(_entry("E-HRS-TOTAL", Role.ATTRIBUTION_TOTAL_MEASURE, "2000", "h"))
    ledger.add(_entry("E-ATTR", Role.ATTRIBUTION_SHARE, "0.60", "share", basis="estimate"))
    r = run(ledger, config, reg)
    assert not r.scenarios["A"].available
    assert "disagrees with the share from measurements" in r.scenarios["A"].blocked_reason


def test_identical_direct_shares_are_fine(demo, reg):
    ledger, config, _ = demo
    config.shared_furnace = True
    ledger.add(_entry("E-ATTR-1", Role.ATTRIBUTION_SHARE, "0.75", "share", basis="furnace hours"))
    ledger.add(_entry("E-ATTR-2", Role.ATTRIBUTION_SHARE, "0.75", "share", basis="furnace hours"))
    assert run(ledger, config, reg).scenarios["A"].available


# HS-level defaults (2026/1740): a 4- or 6-digit row applies to the CN codes under it
def test_default_lookup_falls_back_to_hs_level():
    from tracetonne.registry import Registry
    reg = Registry()  # own instance: this test adds a row
    dv = reg.default_value("72139110", "IN")
    assert dv.cn8 == "72139110"  # exact match wins
    reg.defaults[("731814", "IN")] = reg.defaults[("73181595", "IN")]
    assert reg.default_value("73181491", "IN") is reg.defaults[("731814", "IN")]
    assert reg.default_value("99999999", "IN") is None


# P1: original documents are kept and viewable
def test_demo_pages_render_with_highlight(demo):
    ledger, _, docs = demo
    doc = next(d for d in docs if d["id"] == "DOC-PROD-Q3")
    e = ledger.get("E-PROD-Q3")
    assert has_original(doc) and e.meta.get("bbox")
    img = page_image(doc, e.page)
    assert img is not None and highlight(img, e.meta["bbox"]).size == img.size
    assert page_image(doc, 2) is None  # only page 4 is on file


def test_every_demo_entry_points_to_a_viewable_page(demo):
    ledger, _, docs = demo
    by_id = {d["id"]: d for d in docs}
    for e in ledger:
        if e.status in (Status.DOCUMENTED, Status.NEEDS_REVIEW):
            assert page_image(by_id[e.source], e.page) is not None, e.id
            assert e.meta.get("bbox"), e.id


def test_upload_is_stored_unchanged_with_hash(tmp_path, monkeypatch):
    import tracetonne.documents as d
    monkeypatch.setattr(d, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(d, "PROJECT_ROOT", tmp_path)
    from PIL import Image
    import io
    buf = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(buf, format="PNG")
    rec = {"id": "DOC-U", **save_upload("DOC-U", buf.getvalue(), "scan.png", "image/png")}
    assert (tmp_path / rec["file"]).read_bytes() == buf.getvalue()
    assert verify_hash(rec) is True and page_image(rec, 1) is not None
    (tmp_path / rec["file"]).write_bytes(b"tampered")
    assert verify_hash(rec) is False


def test_pdf_pages_render(tmp_path, monkeypatch):
    import pytest
    pytest.importorskip("pypdfium2")
    import tracetonne.documents as d
    from PIL import Image
    monkeypatch.setattr(d, "PROJECT_ROOT", tmp_path)
    pdf = tmp_path / "two_pages.pdf"
    a, b = Image.new("RGB", (600, 800), "white"), Image.new("RGB", (600, 800), "grey")
    a.save(pdf, save_all=True, append_images=[b])
    rec = {"id": "DOC-P", "file": "two_pages.pdf"}
    assert page_image(rec, 2) is not None and page_image(rec, 3) is None


def test_regulatory_check_refuses_placeholders():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        "check_regulatory", Path(__file__).resolve().parent.parent / "scripts" / "check_regulatory.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    errors, placeholders = mod.check()
    assert not errors
    assert any("73181595" in p for p in placeholders)  # stays red until official values are loaded

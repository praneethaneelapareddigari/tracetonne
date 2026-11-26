"""The accuracy harness itself must be right before its numbers mean anything."""

import json
from decimal import Decimal
from pathlib import Path

from tracetonne.evaluation import iou, score_document

ROOT = Path(__file__).resolve().parent.parent
EXP = [{"role": "fuel", "value": "18", "unit": "t", "bbox": [0.1, 0.30, 0.4, 0.32]},
       {"role": "fuel", "value": "12", "unit": "t", "bbox": [0.1, 0.35, 0.4, 0.37]}]


def test_perfect_extraction_scores_one():
    pred = [{"role": "fuel", "value": "18.000", "unit": "MT", "confidence": 0.97, "bbox": [0.1, 0.30, 0.4, 0.32]},
            {"role": "fuel", "value": "12", "unit": "t", "confidence": 0.95, "bbox": [0.11, 0.35, 0.41, 0.37]}]
    m = score_document(EXP, pred).metrics
    assert m["recall"] == m["precision"] == m["unit_accuracy"] == m["bbox_hit_rate"] == 1.0
    assert m["confident_wrong"] == 0


def test_confidently_wrong_value_is_counted():
    pred = [{"role": "fuel", "value": "81", "unit": "t", "confidence": 0.97},       # misread, high confidence
            {"role": "fuel", "value": "12", "unit": "t", "confidence": 0.95}]
    s = score_document(EXP, pred, label="x")
    assert s.metrics["confident_wrong"] == 1 and s.metrics["recall"] == 0.5
    assert any("CONFIDENT WRONG" in e for e in s.errors) and any("MISSED fuel=18" in e for e in s.errors)


def test_low_confidence_or_handwritten_wrong_is_caught_by_review():
    pred = [{"role": "fuel", "value": "81", "unit": "t", "confidence": 0.5},
            {"role": "fuel", "value": "13", "unit": "t", "confidence": 0.99, "handwritten": True}]
    m = score_document(EXP, pred).metrics
    assert m["confident_wrong"] == 0 and m["review_catch_rate"] == 1.0


def test_extra_field_lowers_precision_not_recall():
    pred = [{"role": "fuel", "value": "18", "unit": "t", "confidence": 0.9},
            {"role": "fuel", "value": "12", "unit": "t", "confidence": 0.9},
            {"role": "fuel", "value": "1", "unit": "LOT", "confidence": 0.4}]  # freight line
    m = score_document(EXP, pred).metrics
    assert m["recall"] == 1.0 and m["precision"] == round(2 / 3, 3)


def test_each_expected_field_matches_once():
    exp = [{"role": "precursor_supplier_see", "value": "2.20", "unit": "tCO2e/t"}] * 2
    pred = [{"role": "precursor_supplier_see", "value": "2.2", "unit": "tCO2e/t", "confidence": 0.9}] * 3
    s = score_document(exp, pred)
    assert s.correct == 2 and s.wrong == 1


def test_iou():
    assert iou([0, 0, 1, 1], [0, 0, 1, 1]) == 1.0
    assert iou([0, 0, 0.5, 0.5], [0.5, 0.5, 1, 1]) == 0.0
    assert iou(None, [0, 0, 1, 1]) == 0.0


def test_testset_labels_match_the_demo_evidence(demo):
    """Every label in the stress-test set agrees with the demo ledger (values and highlight positions)."""
    labels = json.loads((ROOT / "data" / "eval" / "labels.json").read_text())
    ledger, _, _ = demo
    variants = {l["variant"] for l in labels}
    assert {"clean", "rotated", "lowquality", "photo", "multiline"} <= variants
    for item in labels:
        assert (ROOT / "data" / "eval" / item["file"]).exists(), item["file"]
        for e in item["expected"]:
            if e["entry"].startswith("E-") and e["unit"] in ("t", "tCO2e/t"):
                assert ledger.get(e["entry"]).value == Decimal(e["value"]), e
            if item["variant"] == "clean" and e["entry"].startswith("E-"):
                assert e["bbox"] == ledger.get(e["entry"]).meta["bbox"], e
    multi = next(l for l in labels if l["variant"] == "multiline")
    assert [e["value"] for e in multi["expected"]] == ["42.500", "37.250", "18.000"]


def test_eval_runner_end_to_end_with_fake_extractor(monkeypatch, tmp_path):
    """Run the real runner with a fake extractor that returns the labels: everything should PASS."""
    import importlib.util
    from tracetonne.ledger import LedgerEntry, Role, Status
    spec = importlib.util.spec_from_file_location("ev", ROOT / "scripts" / "eval_extraction.py")
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    labels = {l["file"]: l for l in json.loads((ROOT / "data" / "eval" / "labels.json").read_text())}

    def fake(data, mime, doc_id, doc_type, precursor_key=None, model=None):
        item = labels[doc_id.removeprefix("EVAL-") + Path([f for f in labels if f.startswith(doc_id.removeprefix("EVAL-"))][0]).suffix]
        return [LedgerEntry(id=f"F{i}", role=Role(e["role"]), value=e["value"], unit=e["unit"],
                            status=Status.DOCUMENTED, source=doc_id, confidence=0.95,
                            meta={"bbox": e["bbox"]} if e["bbox"] else {}) for i, e in enumerate(item["expected"])], []

    monkeypatch.setattr(ev, "extract_document", fake)
    monkeypatch.setattr(ev, "llm_available", lambda: True)
    monkeypatch.setattr(ev, "ROOT", ROOT)
    out = ROOT / "docs" / "extraction_eval.md"
    before = out.read_text() if out.exists() else None
    try:
        assert ev.main() == 0
        assert "PASS: no confidently wrong values." in out.read_text()
    finally:
        if before is None:
            out.unlink(missing_ok=True)
        else:
            out.write_text(before)

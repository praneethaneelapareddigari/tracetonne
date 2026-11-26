"""Run live extraction over the labelled stress-test set and report MEASURED accuracy.

    export ANTHROPIC_API_KEY=...
    python scripts/make_extraction_testset.py      # once
    python scripts/eval_extraction.py              # writes docs/extraction_eval.md

Add your own real (anonymised) documents to data/eval with entries in labels.json to test on unseen material.
The decision rule for the demo: confident_wrong must be 0. Any confidently wrong value would skip human review.
"""

from __future__ import annotations

import datetime as dt
import json
import mimetypes
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tracetonne.evaluation import Score, score_document  # noqa: E402
from tracetonne.extraction import DEFAULT_MODEL, extract_document, llm_available  # noqa: E402


def predictions_from_entries(entries) -> list[dict]:
    return [{"role": e.role.value, "value": str(e.value), "unit": e.unit, "confidence": e.confidence,
             "handwritten": e.meta.get("handwritten") == "yes", "bbox": e.meta.get("bbox")} for e in entries]


def main() -> int:
    if not llm_available():
        print("Set ANTHROPIC_API_KEY (and pip install anthropic) to run live extraction.", file=sys.stderr)
        return 2
    labels = json.loads((ROOT / "data" / "eval" / "labels.json").read_text(encoding="utf-8"))
    total, by_variant = Score(), {}
    for item in labels:
        path = ROOT / "data" / "eval" / item["file"]
        mime = mimetypes.guess_type(path.name)[0] or "image/png"
        entries, _ = extract_document(path.read_bytes(), mime, f"EVAL-{path.stem}", item["doc_type"], "eval")
        s = score_document(item["expected"], predictions_from_entries(entries), label=item["file"])
        total.add(s)
        by_variant.setdefault(item["variant"], Score()).add(s)
        print(f"{item['file']:<45} {s.metrics}")

    rows = ["| Variant | Recall | Precision | Unit acc. | Highlight hit | Confident wrong | Wrong sent to review |",
            "| --- | --- | --- | --- | --- | --- | --- |"]
    for name, s in [*sorted(by_variant.items()), ("ALL", total)]:
        m = s.metrics
        rows.append(f"| {name} | {m['recall']} | {m['precision']} | {m['unit_accuracy']} | {m['bbox_hit_rate']} | "
                    f"{m['confident_wrong']} | {m['review_catch_rate']} |")
    verdict = ("PASS: no confidently wrong values." if total.confident_wrong == 0
               else f"FAIL: {total.confident_wrong} confidently wrong value(s) would skip human review.")
    report = [f"# Extraction evaluation ({dt.date.today().isoformat()}, model {DEFAULT_MODEL})", "",
              f"{len(labels)} labelled documents (fictitious stress-test set). {verdict}", "", *rows, "",
              "## Errors", "", *[f"- {e}" for e in total.errors]]
    (ROOT / "docs" / "extraction_eval.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n" + verdict + "  Report: docs/extraction_eval.md")
    return 0 if total.confident_wrong == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

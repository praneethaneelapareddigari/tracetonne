"""Measure extraction accuracy against labelled documents, rather than trusting the model's own confidence.

Matching: a predicted field matches an expected one when the role is the same and the value is equal
(as a Decimal, so "18" == "18.000"). Each expected field can be matched once.

Metrics (overall and per stress variant):
  recall              expected fields found with the right value
  precision           predicted fields that are correct
  unit_accuracy       matched fields with the expected unit
  bbox_hit_rate       matched fields whose predicted box overlaps the true line (IoU >= 0.3)
  confident_wrong     predictions at or above the confidence threshold that are NOT correct
                      (the dangerous case: these would skip human review)
  review_catch_rate   wrong predictions that the threshold DID send to human review
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from .extraction import CONFIDENCE_THRESHOLD


def _dec(v) -> Decimal | None:
    try:
        return Decimal(str(v).replace(",", ""))
    except (InvalidOperation, TypeError):
        return None


_UNITS = {"mt": "t", "tonne": "t", "tonnes": "t", "ton": "t", "tons": "t", "kgs": "kg", "kwh": "kwh",
          "units": "kwh", "tco2e/t": "tco2e/t", "tco2/t": "tco2e/t"}


def norm_unit(u) -> str:
    u = str(u or "").strip().lower()
    return _UNITS.get(u, u)


def iou(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b:
        return 0.0
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


@dataclass
class Score:
    expected: int = 0
    predicted: int = 0
    correct: int = 0
    unit_ok: int = 0
    bbox_scored: int = 0
    bbox_hit: int = 0
    wrong: int = 0
    confident_wrong: int = 0
    errors: list[str] = field(default_factory=list)

    def add(self, other: "Score") -> None:
        for k in ("expected", "predicted", "correct", "unit_ok", "bbox_scored", "bbox_hit", "wrong", "confident_wrong"):
            setattr(self, k, getattr(self, k) + getattr(other, k))
        self.errors += other.errors

    @staticmethod
    def _r(n: int, d: int) -> float | None:
        return round(n / d, 3) if d else None

    @property
    def metrics(self) -> dict:
        return {
            "recall": self._r(self.correct, self.expected),
            "precision": self._r(self.correct, self.predicted),
            "unit_accuracy": self._r(self.unit_ok, self.correct),
            "bbox_hit_rate": self._r(self.bbox_hit, self.bbox_scored),
            "confident_wrong": self.confident_wrong,
            "review_catch_rate": self._r(self.wrong - self.confident_wrong, self.wrong),
        }


def score_document(expected: list[dict], predicted: list[dict], threshold: float = CONFIDENCE_THRESHOLD,
                   label: str = "") -> Score:
    s = Score(expected=len(expected), predicted=len(predicted))
    unmatched = list(range(len(expected)))
    for p in predicted:
        pv = _dec(p.get("value"))
        hit = next((i for i in unmatched if expected[i]["role"] == p.get("role")
                    and pv is not None and _dec(expected[i]["value"]) == pv), None)
        conf = float(p.get("confidence", 0) or 0)
        high = conf >= threshold and not p.get("handwritten", False)
        if hit is None:
            s.wrong += 1
            if high:
                s.confident_wrong += 1
                s.errors.append(f"{label}: CONFIDENT WRONG {p.get('role')}={p.get('value')} (conf {conf})")
            else:
                s.errors.append(f"{label}: wrong but sent to review {p.get('role')}={p.get('value')} (conf {conf})")
            continue
        unmatched.remove(hit)
        e = expected[hit]
        s.correct += 1
        if norm_unit(p.get("unit")) == norm_unit(e.get("unit")):
            s.unit_ok += 1
        if e.get("bbox"):
            s.bbox_scored += 1
            if iou(p.get("bbox"), e["bbox"]) >= 0.3:
                s.bbox_hit += 1
    for i in unmatched:
        s.errors.append(f"{label}: MISSED {expected[i]['role']}={expected[i]['value']}")
    return s

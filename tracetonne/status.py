"""Report status: a report is EVIDENCE-COMPLETE only when evidence, classification and regulatory data all are.

Anything less is a DRAFT, and the report says exactly why. Unverified supplier data is reported separately
in the scenario label (it is evidence-backed, but not verified by an accredited verifier).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .calculator import CaseResult
from .case import CaseConfig
from .documents import integrity
from .ledger import Ledger, Status
from .registry import Registry
from .scope import check_scope

COMPLETE = "EVIDENCE-COMPLETE"
DRAFT = "DRAFT"


@dataclass
class Check:
    name: str
    ok: bool
    summary: str
    reasons: list[str] = field(default_factory=list)


@dataclass
class ReportStatus:
    status: str
    checks: list[Check]

    @property
    def complete(self) -> bool:
        return self.status == COMPLETE

    @property
    def reasons(self) -> list[str]:
        return [r for c in self.checks for r in c.reasons]


def report_status(ledger: Ledger, config: CaseConfig, result: CaseResult, documents: list[dict],
                  registry: Registry) -> ReportStatus:
    docs = {d["id"]: d for d in documents}

    # 1. Evidence: every non-derived input has an intact original file
    value_only = []
    for eid in result.entries_used:
        e = ledger.get(eid)
        if e.status == Status.DERIVED:
            continue
        state, _ = integrity(docs.get(e.source))
        if state != "ok":
            value_only.append(f"{e.id} ({e.role.value}) has no stored original document")
    evidence = Check("Evidence", not value_only,
                     "Every input is backed by a stored, unaltered original document." if not value_only
                     else f"{len(value_only)} input(s) are typed-in values without an original document.",
                     value_only)

    # 2. Classification: product and precursor codes confirmed, product code exact in the CN nomenclature
    cls = []
    scope = check_scope(config.product_cn8, registry)
    if scope.code_level != "exact":
        cls.append(f"Product CN {config.product_cn8}: {scope.CODE_LEVELS[scope.code_level]}")
    if not config.product_classification_confirmed:
        cls.append(f"Product CN {config.product_cn8}: classification not yet confirmed with evidence.")
    for p in config.precursors:
        if not p.classification_confirmed:
            cls.append(f"Precursor {p.name}: CN {p.cn8} is provisional.")
    classification = Check("Classification", not cls,
                           "Product and precursor codes are confirmed." if not cls
                           else f"{len(cls)} classification issue(s).", cls)

    # 3. Regulatory data: no placeholder values behind any figure
    reg = [q for q in result.data_quality if "PLACEHOLDER" in q or "not yet confirmed against" in q]
    regulatory = Check("Regulatory data", not reg,
                       "All regulatory values used are verified against the official texts." if not reg
                       else f"{len(reg)} placeholder or unverified regulatory value(s).", reg)

    checks = [evidence, classification, regulatory]
    return ReportStatus(COMPLETE if all(c.ok for c in checks) else DRAFT, checks)

"""CN-code scope check: current CBAM coverage, kept strictly separate from the proposed extension."""

from __future__ import annotations

from dataclasses import dataclass

from .registry import Registry, ScopeRow, normalise_code


@dataclass
class ScopeResult:
    code: str
    status: str                # "in_scope" | "excluded" | "proposed_watchlist" | "not_listed" | "invalid"
    message: str
    match: ScopeRow | None = None
    also_on_watchlist: ScopeRow | None = None
    code_level: str = "heading"  # "exact" | "heading" | "pending": how far the CODE itself is established
    code_note: str = ""

    CODE_LEVELS = {
        "exact": "Exact-code coverage: a valid 8-digit CN code from the loaded nomenclature is matched.",
        "heading": "Heading-level coverage: the product family is in scope; the exact 8-digit code is not validated.",
        "pending": "Classification pending: this 8-digit code is not in the loaded CN nomenclature; more product "
                   "information is needed before it can be used.",
    }

    @property
    def in_force(self) -> bool:
        return self.status == "in_scope"


def _longest_prefix(code: str, rows: list[ScopeRow]) -> ScopeRow | None:
    hits = [r for r in rows if code.startswith(r.code)]
    return max(hits, key=lambda r: len(r.code)) if hits else None


def code_level(c: str, registry: Registry) -> tuple[str, str]:
    """Scope by prefix only says the product FAMILY is covered. The code itself is 'exact' only when it is
    an 8-digit code present in the CN nomenclature loaded in data/regulatory/cn_valid_codes.csv."""
    if len(c) < 8:
        return "heading", "Fewer than 8 digits: only the heading is known."
    if not registry.valid_cn:
        return "heading", "No CN nomenclature loaded (data/regulatory/cn_valid_codes.csv), so 8-digit codes cannot be validated."
    if c in registry.valid_cn:
        row = registry.valid_cn[c]
        return "exact", f"{c} found in the loaded CN nomenclature ({row['description']}; {row['version']})."
    return "pending", f"{c} is not in the loaded CN nomenclature ({len(registry.valid_cn)} codes); check the classification."


def check_scope(code: str, registry: Registry) -> ScopeResult:
    c = normalise_code(code)
    if len(c) == 10:  # TARIC code: the first 8 digits are the CN code
        c = c[:8]
    if len(c) < 4 or len(c) not in (4, 6, 8):
        return ScopeResult(c, "invalid", "Enter a 4- or 6-digit heading, or an exact 8-digit CN code (10-digit TARIC codes are cut to 8).")
    current = _longest_prefix(c, registry.annex1)
    excluded = _longest_prefix(c, registry.exclusions)
    if current and excluded and len(excluded.code) > len(current.code):
        return ScopeResult(c, "excluded",
                           f"Excluded: {excluded.code} ({excluded.description}) is listed as an exception under "
                           f"{current.code} in Annex I, so it is not covered by CBAM.", excluded)
    proposed = _longest_prefix(c, registry.watchlist)
    if current:
        msg = f"Covered by current CBAM Annex I ({current.code}: {current.description})."
        if len(c) < 8:
            msg += " Use the exact 8-digit CN code to pick the right default value."
        if proposed:
            msg += " The code also appears on the proposed-extension watchlist; check which list governs."
        level, note = code_level(c, registry)
        return ScopeResult(c, "in_scope", msg, current, proposed, level, note)
    if proposed:
        return ScopeResult(
            c, "proposed_watchlist",
            f"Not in current Annex I. Listed in the proposed downstream extension ({proposed.legal_status}). "
            "Not covered today.",
            proposed,
        )
    return ScopeResult(c, "not_listed", "Not found in current Annex I or the proposed-extension watchlist.")

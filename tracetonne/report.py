"""Buyer-ready HTML report. Refuses to generate while any used input still needs human review."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from html import escape

from .calculator import CaseResult
from .case import CaseConfig
from .documents import integrity
from .ledger import Ledger


class ReportBlocked(Exception):
    def __init__(self, entry_ids: list[str], reason: str = "need human review", details: list[str] | None = None):
        self.entry_ids = entry_ids
        self.reason = reason
        self.details = details or []
        super().__init__(f"Report blocked: {len(entry_ids)} input(s) {reason}: {', '.join(entry_ids)}")


def evidence_problems(ledger: Ledger, entry_ids: list[str], documents: list[dict]) -> dict[str, str]:
    """Entries whose source file is missing or altered. Derived entries are checked through their sources."""
    docs = {d["id"]: d for d in documents}
    problems: dict[str, str] = {}
    for eid in entry_ids:
        e = ledger.get(eid)
        if e.status.value == "derived":  # its sources are in entry_ids too and are checked themselves
            continue
        state, why = integrity(docs.get(e.source))
        if state in ("missing", "modified"):
            problems[eid] = f"{e.source}: {why}"
    return problems


def evidence_level(e, doc: dict | None) -> str:
    if e.status.value == "derived":
        return "derived"
    state, _ = integrity(doc)
    if state == "no_original":
        return "value only (no original file)"
    if e.meta.get("bbox"):
        return "field, exact" if e.meta.get("bbox_source") == "rendered" else "field, approximate (model-located)"
    return "page"


def fmt(v: Decimal | None, places: int = 3) -> str:
    if v is None:
        return "-"
    return f"{v.quantize(Decimal(1).scaleb(-places)):,}"


def _table(headers: list[str], rows: list[list[str]]) -> str:
    th = "".join(f"<th>{escape(h)}</th>" for h in headers)
    trs = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table>"


CSS = """
body{font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;color:#1d2433;max-width:960px;margin:32px auto;padding:0 20px;line-height:1.45}
h1{font-size:24px;margin-bottom:4px}h2{font-size:17px;margin-top:28px;border-bottom:1px solid #dde1e8;padding-bottom:4px}
table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0}th,td{border:1px solid #dde1e8;padding:6px 8px;text-align:left;vertical-align:top}
th{background:#f4f6f9}.muted{color:#5b6475;font-size:13px}.warn{background:#fff6e5;border-left:4px solid #e0a100;padding:8px 12px;margin:8px 0}
.banner{background:#fdecec;border-left:4px solid #c62828;padding:10px 14px;margin:12px 0;font-weight:600}
.kpi{display:inline-block;border:1px solid #dde1e8;border-radius:8px;padding:10px 14px;margin:4px 8px 4px 0;min-width:180px}
.kpi b{display:block;font-size:20px}code{font-size:12px}
"""


def build_html(ledger: Ledger, config: CaseConfig, result: CaseResult, documents: list[dict],
               registry=None) -> str:
    from .registry import Registry
    from .status import report_status
    if result.unreviewed_entries:
        raise ReportBlocked(result.unreviewed_entries)
    bad = evidence_problems(ledger, result.entries_used, documents)
    if bad:
        raise ReportBlocked(list(bad), "rest on a missing or altered source file", list(bad.values()))

    docs = {d["id"]: d for d in documents}
    out = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>TraceTonne report - {escape(config.product_name)}</title>",
           f"<style>{CSS}</style></head><body>"]
    out.append(f"<h1>Embedded emissions evidence report</h1><div class='muted'>{escape(config.company)} &middot; "
               f"{escape(config.product_name)} &middot; CN {escape(result.product_cn8)} &middot; origin {escape(result.origin)} "
               f"&middot; generated {dt.date.today().isoformat()}</div>")
    if result.uses_placeholders:
        out.append("<div class='banner'>DEMONSTRATION ONLY: this report uses placeholder regulatory values. "
                   "It is not a CBAM declaration, a verified emissions statement or a liability estimate.</div>")
    rs = report_status(ledger, config, result, documents, registry or Registry())
    colour = "#2e7d32" if rs.complete else "#c62828"
    out.append(f"<div style='border:2px solid {colour};border-radius:8px;padding:10px 14px;margin:12px 0'>"
               f"<b style='color:{colour};font-size:18px'>Report status: {rs.status}</b>")
    out.append("<ul style='margin:6px 0 0 0'>" + "".join(
        f"<li><b>{escape(c.name)}</b>: {'&#10003;' if c.ok else '&#10007;'} {escape(c.summary)}"
        + ("<ul>" + "".join(f"<li class='muted'>{escape(r)}</li>" for r in c.reasons) + "</ul>" if c.reasons else "")
        + "</li>" for c in rs.checks) + "</ul>")
    if not rs.complete:
        out.append("<p class='muted' style='margin:6px 0 0 0'>A DRAFT report must not be presented as fully "
                   "evidence-backed. Resolve the items above to reach EVIDENCE-COMPLETE.</p>")
    out.append("</div>")
    out.append("<p>This report gives the EU importer supplier emissions data for the goods above. The importer "
               "remains responsible for the CBAM declaration. Only direct emissions are included, as applies to "
               "iron and steel goods.</p>")

    out.append("<h2>Summary</h2>")
    for s in result.scenarios.values():
        val = f"{fmt(s.see)} tCO2e/t" if s.available else "not available"
        out.append(f"<div class='kpi'>{escape(s.code)}: {escape(s.name)}<b>{val}</b>"
                   + (f"<span class='muted'>shipment {fmt(s.shipment_emissions, 1)} tCO2e</span>" if s.shipment_emissions is not None else "")
                   + (f"<br><span class='muted'>basis: {escape(s.data_basis)}</span>" if s.data_basis else "")
                   + "</div>")
    if result.data_quality:
        out.append(f"<div class='warn'><b>{len(result.data_quality)} data-quality issue(s)</b> affect these figures; "
                   "see 'Data quality' below.</div>")
    a, c = result.scenarios.get("A"), result.scenarios.get("C")
    if a and c and a.available and c.available:
        diff = c.see - a.see
        out.append(f"<p>Estimated emissions-intensity difference, default minus actual: <b>{fmt(diff)} tCO2e/t</b> "
                   f"(scenario A basis: {escape(a.data_basis)}). This is not a money figure: certificate price, "
                   "free-allocation adjustment and other terms are out of scope.</p>")

    out.append("<h2>Basis</h2>")
    out.append(_table(["Item", "Value"], [
        ["Reporting period", escape(result.reporting_period)],
        ["Production (activity level)", f"{fmt(result.production_t, 1)} t"],
        ["Shipment", f"{fmt(result.shipment_t, 1)} t" if result.shipment_t is not None else "-"],
        ["Formula version", escape(result.formula_version)],
        ["Reporting year for defaults", str(result.year)],
        ["Precursor mark-up switch", "ON (interpretation not yet documented)" if config.apply_precursor_markup else "OFF"],
    ]))

    for s in result.scenarios.values():
        out.append(f"<h2>Scenario {escape(s.code)}: {escape(s.name)}</h2>")
        if not s.available:
            out.append(f"<div class='warn'>{escape(s.blocked_reason or 'Not available')}</div>")
            continue
        out.append(_table(["Step", "Calculation", "Result"],
                          [[escape(l['step']), f"<code>{escape(l['calculation'])}</code>", f"{fmt(l['result'])} {escape(l['unit'])}"] for l in s.lines]))
        if s.references:
            out.append("<p class='muted'>Factors: " + "; ".join(escape(r) for r in s.references) + "</p>")
        for w in s.warnings:
            out.append(f"<div class='warn'>{escape(w)}</div>")

    out.append("<h2>Evidence ledger</h2><p class='muted'>Every input used, with its source document and the text it was read from.</p>")
    rows = []
    for eid in result.entries_used:
        e = ledger.get(eid)
        d = docs.get(e.source, {})
        src = escape(d.get("title", e.source)) + (f", p.{e.page}" if e.page else "")
        reviewed = f"<br><span class='muted'>reviewed by {escape(e.reviewed_by)}</span>" if e.reviewed_by else ""
        rows.append([f"<code>{escape(e.id)}</code>", escape(e.role.value), f"{e.value} {escape(e.unit)}",
                     escape(e.status.value) + reviewed, src, escape(evidence_level(e, d or None)),
                     escape(e.excerpt or e.note)])
    out.append(_table(["ID", "Role", "Value", "Status", "Source", "Evidence", "Excerpt / derivation"], rows))
    out.append("<p class='muted'>Evidence: <i>field, exact</i> = the value's line is located on the stored page; "
               "<i>approximate</i> = located by the extraction model, check visually; <i>page</i> = the stored page "
               "holds the value but the line is not located; <i>value only</i> = typed in with no original file. "
               "Every stored original was checked against its SHA-256 hash when this report was generated.</p>")

    out.append("<h2>Data quality</h2><p class='muted'>Issues in the reference data and classifications behind these figures.</p>")
    out.append("<ul>" + "".join(f"<li>{escape(i)}</li>" for i in result.data_quality) + "</ul>"
               if result.data_quality else "<p>No reference-data issues recorded.</p>")
    out.append("<h2>Data gaps and warnings</h2>")
    items = result.data_gaps + [w for w in result.warnings if w not in result.data_gaps]
    out.append("<ul>" + "".join(f"<li>{escape(i)}</li>" for i in items) + "</ul>" if items else "<p>None recorded.</p>")

    if result.context:
        cx = result.context
        out.append("<h2>Context: electricity footprint (not part of the CBAM figure)</h2>")
        out.append(f"<p>{fmt(cx['electricity_mwh'], 1)} MWh x {cx['grid_factor']} tCO2/MWh = "
                   f"<b>{fmt(cx['electricity_tco2'], 1)} tCO2</b>. Source: {escape(cx['grid_reference'])}. {escape(cx['note'])}</p>")

    out.append("<h2>Limitations</h2><ul>"
               "<li>Prepared by the supplier for its EU buyer; not verified by an accredited CBAM verifier.</li>"
               "<li>A single attribution share is used for shared plant emissions; its documented basis is shown in the working.</li>"
               "<li>Scenario B treats the precursor mark-up as a documented interpretation switch.</li>"
               "<li>Calculation structure follows Implementing Regulation (EU) 2025/2547; default values from 2025/2621 as corrected by 2026/1740.</li>"
               "</ul></body></html>")
    return "".join(out)

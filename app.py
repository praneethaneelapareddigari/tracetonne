"""TraceTonne - CBAM Exposure Scanner (Streamlit prototype). Run: streamlit run app.py"""

from __future__ import annotations

import uuid
from decimal import Decimal
from html import escape

import pandas as pd
import streamlit as st

from tracetonne.calculator import CalculationError, calculate
from tracetonne.case import CaseError, build_inputs
from tracetonne.documents import crop_around, has_original, highlight, integrity, page_image, save_upload
from tracetonne.extraction import DOC_TYPES, extract_document, llm_available
from tracetonne.ledger import LedgerEntry, Role, Status
from tracetonne.registry import Registry
from tracetonne.report import ReportBlocked, build_html, fmt
from tracetonne.sample import load_case
from tracetonne.scope import check_scope
from tracetonne.status import report_status

st.set_page_config(page_title="TraceTonne", layout="wide")


@st.cache_resource
def registry() -> Registry:
    return Registry()


def load_demo() -> None:
    ledger, config, docs = load_case()
    st.session_state.update(ledger=ledger, config=config, documents=docs)


if "ledger" not in st.session_state:
    load_demo()

reg = registry()
ledger = st.session_state.ledger
config = st.session_state.config
documents = st.session_state.documents

# Sidebar
with st.sidebar:
    st.title("TraceTonne")
    st.caption("Evidence-backed carbon data for Indian manufacturers supplying EU buyers.")
    if reg.uses_placeholders():
        st.error("Placeholder regulatory values loaded. Replace the files in data/regulatory before any real use.")
    if st.button("Reset to demo case"):
        load_demo()
        st.rerun()
    st.subheader("Case")
    config.year = st.selectbox("Import year (selects default-value column)", [2026, 2027, 2028], index=[2026, 2027, 2028].index(config.year))
    config.shared_furnace = st.checkbox("Plant makes other products / shares a furnace", value=config.shared_furnace)
    config.apply_precursor_markup = st.checkbox(
        "Apply mark-up to precursor defaults (scenario B)", value=config.apply_precursor_markup,
        help="Interpretation switch. Off until the legal reading is documented.")
    st.caption(f"{config.company}\n\n{config.product_name}, CN {config.product_cn8}\n\n{config.reporting_period}")

tab_scope, tab_docs, tab_ledger, tab_calc, tab_report = st.tabs(
    ["1. Scope check", "2. Documents", "3. Evidence ledger", "4. Calculation", "5. Buyer report"])

# 1. Scope
with tab_scope:
    st.header("Is this product covered by CBAM?")
    code = st.text_input("CN code (8 digits preferred)", value=config.product_cn8)
    res = check_scope(code, reg)
    {"in_scope": st.success, "excluded": st.info, "proposed_watchlist": st.warning, "not_listed": st.info,
     "invalid": st.error}[res.status](res.message)
    if res.status == "in_scope":
        {"exact": st.success, "heading": st.warning, "pending": st.error}[res.code_level](
            f"{res.CODE_LEVELS[res.code_level]} {res.code_note}")
    if res.match:
        st.caption(f"Source: {res.match.source}" + (" (PLACEHOLDER list - verify against the consolidated Annex I)" if res.match.is_placeholder else ""))
    st.subheader("Product classification")
    if config.product_classification_confirmed:
        st.success(f"CN {config.product_cn8} confirmed by {config.product_classified_by} - "
                   f"{config.product_classification_evidence}")
    else:
        st.warning(f"CN {config.product_cn8} for {config.product_name} is not yet confirmed.")
        p1, p2, p3, p4 = st.columns([1, 3, 2, 1])
        pcn = p1.text_input("CN code", value=config.product_cn8, key="pcn")
        pev = p2.text_input("Evidence (required)", key="pev",
                            placeholder="e.g. Customs broker opinion ref. 2026/114, or BTI decision number")
        pwho = p3.text_input("Confirmed by", value="Export head", key="pwho")
        if p4.button("Confirm", key="pconfirm"):
            try:
                config.confirm_product_classification(pcn, pev, pwho)
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
    st.subheader("Proposed downstream-extension watchlist")
    st.caption("Not law. Shown separately so no product is described as covered before the regulation is adopted.")
    st.dataframe(pd.DataFrame([{"code": w.code, "description": w.description, "status": w.legal_status} for w in reg.watchlist]),
                 hide_index=True, width="stretch")

# 2. Documents
with tab_docs:
    st.header("Source documents")
    st.dataframe(pd.DataFrame([{"id": d["id"], "type": d["type"], "title": d["title"],
                                "original file": {"ok": "kept, unchanged", "no_original": "none (values typed in)",
                                                  "missing": "MISSING", "modified": "ALTERED"}[integrity(d)[0]]}
                               for d in documents]),
                 hide_index=True, width="stretch")
    with st.expander("View a source document", expanded=False):
        viewable = [d for d in documents if has_original(d)]
        if viewable:
            v1, v2 = st.columns([3, 1])
            vdoc = v1.selectbox("Document", viewable, format_func=lambda d: f"{d['id']} - {d['title']}")
            pages = sorted(int(p) for p in vdoc.get("page_files", {})) or [1]
            vpage = v2.selectbox("Page", pages) if len(pages) > 1 else pages[0]
            marks = [e.meta["bbox"] for e in ledger if e.source == vdoc["id"] and (e.page or 1) == vpage
                     and e.meta.get("bbox")]
            img = page_image(vdoc, vpage)
            for b in marks:
                img = highlight(img, b) if img else None
            if img:
                st.image(img, caption=f"{vdoc['title']}, page {vpage}", width="stretch")
            else:
                st.info("This page cannot be rendered here (install pypdfium2 for PDFs).")
            state, why = integrity(vdoc)
            if state in ("missing", "modified"):
                st.error(f"Evidence not trusted: {why}. Reports using this document are blocked.")
        else:
            st.caption("No original files stored yet.")
    st.subheader("Add a document")
    c1, c2 = st.columns(2)
    doc_type = c1.selectbox("Document type", list(DOC_TYPES))
    title = c2.text_input("Title", value="")
    prec_key = None
    if any(r.startswith("precursor_") for r in DOC_TYPES[doc_type]):
        prec_key = st.selectbox("Precursor", [p.key for p in config.precursors])
    upload = st.file_uploader("Scan, photo or PDF", type=["pdf", "png", "jpg", "jpeg", "webp"])
    if upload is not None:
        if llm_available():
            if st.button("Extract fields"):
                doc_id = f"DOC-{uuid.uuid4().hex[:6].upper()}"
                with st.spinner("Reading document..."):
                    entries, rejected = extract_document(upload.getvalue(), upload.type, doc_id, doc_type, prec_key)
                documents.append({"id": doc_id, "type": doc_type, "title": title or upload.name,
                                  **save_upload(doc_id, upload.getvalue(), upload.name, upload.type)})
                for e in entries:
                    ledger.add(e)
                st.success(f"{len(entries)} field(s) added to the ledger "
                           f"({sum(e.status == Status.NEEDS_REVIEW for e in entries)} need review).")
                for r in rejected:
                    st.warning(f"Rejected: {r}")
        else:
            st.info("Automatic extraction needs ANTHROPIC_API_KEY. Enter the values manually below.")
    with st.form("manual"):
        st.caption("Manual entry (always available)")
        m1, m2, m3, m4 = st.columns(4)
        role = m1.selectbox("Role", DOC_TYPES[doc_type])
        value = m2.text_input("Value")
        unit = m3.text_input("Unit", value="t")
        fuel = m4.selectbox("Fuel (fuel invoices only)", ["", *reg.fuels])
        excerpt = st.text_input("Exact text on the document")
        n1, n2, n3 = st.columns(3)
        page = n1.number_input("Page", min_value=1, value=1)
        alloc = n2.selectbox("Allocation (fuel / process)", ["shared", "dedicated"],
                             help="Shared = plant-level, split by the attribution share. Dedicated = only this product.")
        extra = n3.text_input("Verified? (supplier value) / basis (attribution share)",
                              help="Supplier value: yes or no. Attribution share: the documented method, e.g. furnace hours by product.")
        if st.form_submit_button("Add to ledger") and value:
            doc_id = f"DOC-{uuid.uuid4().hex[:6].upper()}"
            record = {"id": doc_id, "type": doc_type, "title": title or doc_type}
            if upload is not None:  # keep the original file as evidence for the manual entry too
                record.update(save_upload(doc_id, upload.getvalue(), upload.name, upload.type))
            documents.append(record)
            meta = {}
            if fuel:
                meta["fuel"] = fuel
            if prec_key and role.startswith("precursor_"):
                meta["precursor"] = prec_key
            if role in {"fuel", "process_emissions"}:
                meta["allocation"] = alloc
            if role == "precursor_supplier_see":
                meta["verified"] = extra.strip().lower() or "no"
            if role == "attribution_share" and extra.strip():
                meta["basis"] = extra.strip()
            ledger.add(LedgerEntry(id=f"M-{uuid.uuid4().hex[:6]}", role=Role(role), value=Decimal(value), unit=unit,
                                   status=Status.DOCUMENTED, source=doc_id, page=int(page), excerpt=excerpt,
                                   confidence=1.0, meta=meta, note="manual entry"))
            st.success("Added.")

# 3. Ledger
with tab_ledger:
    st.header("Evidence ledger")
    pending = ledger.needs_review()
    if pending:
        st.warning(f"{len(pending)} value(s) need human review. The buyer report stays blocked until they are confirmed.")
        for e in pending:
            with st.container(border=True):
                doc = next((d for d in documents if d["id"] == e.source), {})
                st.markdown(f"**{e.id}** ({e.role.value}) from *{escape(doc.get('title', e.source))}*, page {e.page}")
                st.text(e.excerpt)
                img = page_image(doc, e.page) if has_original(doc) else None
                if img:
                    full = st.toggle("Full page", key=f"full-{e.id}")
                    shown = highlight(img, e.meta.get("bbox"))
                    st.image(shown if full else crop_around(shown, e.meta.get("bbox")),
                             caption="Source page, value highlighted" if e.meta.get("bbox")
                             else "Source page (value not located on the page: page-level evidence)", width=640)
                st.caption(f"Extracted value {e.value} {e.unit}, confidence {e.confidence}"
                           + (", handwritten" if e.meta.get("handwritten") == "yes" else ""))
                r1, r2, r3 = st.columns([2, 2, 1])
                corrected = r1.text_input("Confirmed value", value=str(e.value), key=f"v-{e.id}")
                reviewer = r2.text_input("Reviewer", value="Quality head", key=f"r-{e.id}")
                if r3.button("Confirm", key=f"c-{e.id}"):
                    ledger.confirm(e.id, reviewer, corrected)
                    st.rerun()
    else:
        st.success("All inputs reviewed.")
    try:
        build_inputs(ledger, config, reg, documents)  # refresh derived entries
    except CaseError as exc:
        st.error(str(exc))
    st.dataframe(pd.DataFrame(ledger.rows()), hide_index=True, width="stretch")

# 4. Calculation
with tab_calc:
    st.header("Embedded emissions")
    try:
        inputs = build_inputs(ledger, config, reg, documents)
        result = calculate(ledger, inputs, reg)
    except (CaseError, CalculationError) as exc:
        st.error(str(exc))
        result = None
    if result:
        st.caption(f"{result.reporting_period} | {result.formula_version}")
        cols = st.columns(3)
        for col, s in zip(cols, result.scenarios.values()):
            col.metric(f"{s.code}: {s.name}", f"{fmt(s.see)} tCO2e/t" if s.available else "n/a",
                       help=s.blocked_reason)
            if s.shipment_emissions is not None:
                col.caption(f"Shipment of {fmt(result.shipment_t, 1)} t: {fmt(s.shipment_emissions, 1)} tCO2e")
        chart = pd.DataFrame({"scenario": [f"{s.code}: {s.name}" for s in result.scenarios.values() if s.available],
                              "tCO2e per tonne": [float(s.see) for s in result.scenarios.values() if s.available]})
        if not chart.empty:
            st.bar_chart(chart, x="scenario", y="tCO2e per tonne")
        a = result.scenarios["A"]
        if a.available and a.see:
            share = a.precursor_emissions / (a.precursor_emissions + a.attributed_direct)
            st.info(f"Purchased steel accounts for {share:.0%} of the actual figure, so supplier data is the main lever.")
        for w in result.data_gaps + [x for x in result.warnings if x not in result.data_gaps]:
            st.warning(w)
        if result.data_quality:
            with st.expander(f"Data quality: {len(result.data_quality)} issue(s) in reference data and classifications",
                             expanded=True):
                for q in result.data_quality:
                    st.markdown(f"- {q}")

        st.subheader("Precursor classification")
        for p in config.precursors:
            with st.container(border=True):
                if p.classification_confirmed:
                    st.success(f"{p.name}: CN {p.cn8} confirmed by {p.classified_by} - {p.classification_evidence}")
                    continue
                st.warning(f"{p.name}: CN {p.cn8} is PROVISIONAL. {p.classification_note}")
                k1, k2, k3, k4 = st.columns([1, 3, 2, 1])
                cn = k1.text_input("CN code", value=p.cn8, key=f"cn-{p.key}")
                ev = k2.text_input("Evidence (required)", key=f"ev-{p.key}",
                                   placeholder="e.g. Mill test certificate MTC-4471: boron 0.0012%")
                who = k3.text_input("Confirmed by", value="Export head", key=f"who-{p.key}")
                if k4.button("Confirm", key=f"cc-{p.key}"):
                    try:
                        p.confirm_classification(cn, ev, who)
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))

        st.subheader("Trace a figure to its evidence")
        traceable = [l for l in (a.lines if a.available else result.scenarios["B"].lines)
                     if l["step"].startswith(("Fuel", "Precursor", "Shared", "Process", "Already"))]
        used = a.entries_used if a.available else result.scenarios["B"].entries_used
        pick = st.selectbox("Calculated figure", [f"{l['step']}: {fmt(l['result'])} {l['unit']}" for l in traceable])
        if pick:
            step = traceable[[f"{l['step']}: {fmt(l['result'])} {l['unit']}" for l in traceable].index(pick)]
            st.code(step["calculation"], language=None)

            def show(eid: str, depth: int = 0) -> None:
                e = ledger.get(eid)
                doc = next((d for d in documents if d["id"] == e.source), None)
                where = f"{doc['title']}, page {e.page}" if doc else e.source
                pad = "&nbsp;" * 6 * depth
                # escape everything: excerpts can come from uploaded documents
                st.markdown(f"{pad}↳ <b>{escape(e.id)}</b> · {escape(str(e.value))} {escape(e.unit)} · "
                            f"<i>{escape(e.status.value)}</i> · {escape(where)}"
                            + (f"<br>{pad}&nbsp;&nbsp;“{escape(e.excerpt)}”" if e.excerpt else "")
                            + (f"<br>{pad}&nbsp;&nbsp;{escape(e.note)}" if e.note else ""), unsafe_allow_html=True)
                for child in e.derived_from:
                    show(child, depth + 1)

            text = step["step"] + " " + step["calculation"]
            roots = [i for i in used if i in text]
            if step["step"].startswith("Precursor"):
                key = next((p.key for p in config.precursors if p.name in step["step"]), None)
                roots = [f"D-consumed-{key}"] + [r for r in roots if r != f"D-consumed-{key}"]
            children = {c for r in roots for c in ledger.get(r).derived_from}
            top = [r for r in dict.fromkeys(roots) if r not in children]
            for r in top:
                show(r)

            # The source pages themselves, with the value highlighted
            def leaves(eid: str) -> list:
                e = ledger.get(eid)
                return [x for c in e.derived_from for x in leaves(c)] if e.derived_from else [e]

            sources = list({e.id: e for r in top for e in leaves(r)}.values())
            pages = [(e, next((d for d in documents if d["id"] == e.source), None)) for e in sources]
            pages = [(e, d) for e, d in pages if has_original(d)]
            if pages:
                full_pages = st.toggle("Show full pages", key="trace-full")
                st.caption("Source pages (value highlighted where located)")
                cols = st.columns(min(3, len(pages)))
                for i, (e, d) in enumerate(pages):
                    img = page_image(d, e.page)
                    if img:
                        shown = highlight(img, e.meta.get("bbox"))
                        if not full_pages:
                            shown = crop_around(shown, e.meta.get("bbox"))
                        level = ("exact" if e.meta.get("bbox_source") == "rendered" else "approximate") \
                            if e.meta.get("bbox") else "page-level"
                        cols[i % len(cols)].image(shown, caption=f"{e.id}: {d['title']}, p.{e.page} ({level})",
                                                  width="stretch")

        for s in result.scenarios.values():
            with st.expander(f"Working - scenario {s.code}: {s.name}"):
                if not s.available:
                    st.error(s.blocked_reason)
                    continue
                st.dataframe(pd.DataFrame([{**l, "result": str(l["result"])} for l in s.lines]), hide_index=True,
                             width="stretch")
                st.caption("Factors: " + "; ".join(s.references))
                st.caption("Ledger entries used: " + ", ".join(s.entries_used))
        if result.context:
            cx = result.context
            st.caption(f"Context only (not in the CBAM figure): electricity {fmt(cx['electricity_mwh'], 1)} MWh "
                       f"= {fmt(cx['electricity_tco2'], 1)} tCO2 at {cx['grid_factor']} tCO2/MWh.")

# 5. Report
with tab_report:
    st.header("Buyer-ready report")
    try:
        inputs = build_inputs(ledger, config, reg, documents)
        result = calculate(ledger, inputs, reg)
        rs = report_status(ledger, config, result, documents, reg)
        (st.success if rs.complete else st.warning)(f"Report status: {rs.status}")
        for c in rs.checks:
            with st.expander(f"{'✓' if c.ok else '✗'} {c.name}: {c.summary}", expanded=not c.ok):
                for r in c.reasons:
                    st.markdown(f"- {escape(r)}")
        html = build_html(ledger, config, result, documents, reg)
        st.download_button("Download report (HTML)", html, file_name=f"tracetonne_{config.product_cn8}.html", mime="text/html")
        # The report escapes all document text. st.iframe accepts HTML strings (checked on Streamlit 1.67);
        # versions without st.iframe fall back to components.html.
        if hasattr(st, "iframe"):
            st.iframe(html, height=900)
        else:
            import streamlit.components.v1 as components
            components.html(html, height=900, scrolling=True)
    except ReportBlocked as exc:
        if exc.details:
            st.error(f"Report blocked: {len(exc.entry_ids)} input(s) {exc.reason}.")
            for d in exc.details:
                st.markdown(f"- {escape(d)}")
            st.caption("Restore the original file, or upload it again and re-enter the affected values.")
        else:
            st.error(f"Report blocked until a person reviews: {', '.join(exc.entry_ids)}. Go to the Evidence ledger tab.")
    except (CaseError, CalculationError) as exc:
        st.error(str(exc))

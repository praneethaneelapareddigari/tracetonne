# TraceTonne: CBAM Exposure Scanner

**Evidence-backed carbon data for Indian manufacturers supplying EU buyers.**
BUILD 2036 · Track 04, Manufacturing Renaissance

An Indian steel-fastener MSME uploads its fuel invoices, wire-rod purchase invoices, stock register,
supplier emissions sheet and production register. TraceTonne:

1. **Checks scope:** is the exact CN code covered by CBAM today? Products in the *proposed* downstream
   extension are shown on a separate watchlist, never as covered.
2. **Extracts fields** from scans, photos and PDFs (Hindi or English). Low-confidence or handwritten
   values go to a human review queue.
3. **Calculates** specific embedded emissions with a deterministic `Decimal` engine that follows the
   structure of Implementing Regulation (EU) 2025/2547 for complex goods. Only direct emissions count
   for iron and steel.
4. **Links every number to evidence:** document, page and the exact text it was read from.
5. **Compares three scenarios:** A actual, B own data + precursor defaults, C full default
   (2025/2621 year column, mark-up already included).
6. **Produces a buyer-ready report** for the EU importer. It refuses to generate while any input is unreviewed.

> **Important:** fuel factors and the Annex I scope list are verified against the official texts (see
> `docs/sources.md`). The **default values are still placeholders**. The app shows a red
> banner until they are replaced from the official texts (see `docs/sources.md`). The sample company,
> documents and numbers are fictitious.

## Demo video

3-minute narrated walkthrough: [watch the demo](https://drive.google.com/file/d/1W5QNqm6omYB_NQiPwflyGi_G4v7OSmM0/view?usp=sharing) (script in `docs/demo_video_script.md`).

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q                 # 85 tests
python scripts/check_regulatory.py   # exits 1 while placeholders remain
streamlit run app.py
```

Optional automatic extraction: `export ANTHROPIC_API_KEY=...` (model via `TRACETONNE_MODEL`).
Without a key, use the manual-entry form; the demo case works offline.

## Five-minute demo script

1. **Scope** (30 s): enter `7318 15 95` → covered today. Enter `8302` → proposed watchlist only, not law.
2. **Report blocked** (30 s): open *Buyer report* first. TraceTonne refuses: the handwritten production
   total (confidence 0.62) has not been reviewed.
3. **Review** (45 s): in *Evidence ledger*, the source page appears with the handwritten total highlighted.
   Confirm it as the quality head. The report unlocks.
4. **Calculation** (90 s): A = 2.684 (labelled *includes unverified supplier data*), B = 3.564,
   C = 3.520 tCO2e/t (placeholder values). Purchased steel is ~90% of the actual figure: supplier data is the lever.
   Show the boron rod's code as PROVISIONAL; try confirming it without evidence (refused), then with a
   mill-test-certificate reference.
5. **Trace a figure** (45 s): pick *Precursor Boron wire rod*. Follow it to the invoice line, both stock-register
   lines and the supplier sheet, and see each source page with the value highlighted.
6. **Report** (30 s): download the buyer report; point to the Data quality section.

## Layout

```
app.py                      Streamlit UI (5 tabs)
tracetonne/ledger.py        Evidence ledger: entries, statuses, human review
tracetonne/registry.py      Loads versioned regulatory/reference CSVs (nothing hard-coded)
tracetonne/scope.py         CN-code scope check + proposed-extension watchlist
tracetonne/case.py          Unit conversions and stock-balance consumption (derived entries)
tracetonne/calculator.py    Scenarios A/B/C, Decimal arithmetic
tracetonne/extraction.py    LLM field extraction (reads only, never calculates)
tracetonne/report.py        Buyer-ready HTML report, blocked on unreviewed inputs
data/regulatory/            Annex I scope, default values, fuel factors, watchlist  (PLACEHOLDERS)
data/reference/             Grid factor and indicative densities (context/conversion only)
data/sample/demo_case.json  Fictitious demo case
docs/                       methodology, sources, limitations
tests/                      pytest suite
```

## Loading the official default values

1. Download "Default values definitive period (Excel format)" from the Commission's
   [CBAM legislation and guidance page](https://taxation-customs.ec.europa.eu/carbon-border-adjustment-mechanism/cbam-legislation-and-guidance_en).
2. `python scripts/find_default_rows.py <file>.xlsx --codes 73181595 72139110 72279010 --country India`
   prints the candidate rows verbatim, including rows given at HS level (4 or 6 digits), which the
   2026/1740 correction says some values use.
3. Copy the India values into `data/regulatory/default_values.csv`, set `is_placeholder` to `false`, and write
   the file name and download date in `version`. Check against the Official Journal text, which is binding.
4. `python scripts/check_regulatory.py` must print OK before the demo banner can go.

## Measuring extraction accuracy

```bash
python scripts/make_extraction_testset.py     # 49 labelled stress-test documents (fictitious)
export ANTHROPIC_API_KEY=...
python scripts/eval_extraction.py             # writes docs/extraction_eval.md
```

Variants: clean, rotated 4°, low quality (40% resolution, blur, JPEG q22), phone photo (tilt, noise, uneven
light), handwritten, and a multi-line invoice with a freight line that must not be extracted. The report gives
recall, precision, unit accuracy, highlight hit rate and, most important, **confidently wrong values**
(wrong values that would skip human review). The demo bar: zero. Add real anonymised documents to
`data/eval/labels.json` to test on unseen material.

## Report status

A report is **EVIDENCE-COMPLETE** only when all three checks pass; otherwise it is a **DRAFT** that lists why:
- *Evidence*: every input has a stored, unaltered original document (typed-in values make it a draft).
- *Classification*: product code confirmed with evidence and found in the loaded CN nomenclature
  (`data/regulatory/cn_valid_codes.csv`), precursor codes confirmed.
- *Regulatory data*: no placeholder or unverified values behind any figure.

Scope results also state the code level: exact-code coverage, heading-level coverage, or classification pending.

## Evidence rules

- Missing stock is not zero stock: each precursor batch needs one opening and one closing record (a documented 0
  is fine), otherwise scenarios A and B are blocked.
- Conflicting values (supplier emissions, stock records, attribution shares) block the calculation; the app never
  silently picks one.
- Uploaded originals are stored unchanged with a SHA-256 hash. A missing or altered original **blocks the report**.
- Duplicate records (same document number and line, same file stored twice, same line entered twice) block
  scenarios A and B, so a re-uploaded invoice cannot inflate consumption.
- Evidence levels: *field, exact* (line located on the page), *field, approximate* (located by the extraction
  model), *page* (page stored, line not located), *value only* (typed in, no file). The view crops around the
  value wherever it sits, with a full-page toggle.

## Before you show this to judges

- [ ] Load the official default values (above) and get `check_regulatory.py` to OK.
- [x] Fuel factors verified against 2025/2547 Annex II (incl. OF = 1).
- [x] Annex I scope and exclusions verified at heading level.
- [ ] Load your product's and precursors' 8-digit codes into `cn_valid_codes.csv` (from TARIC) and confirm them in the app.
- [ ] Run `scripts/eval_extraction.py` with an API key; add 5-10 real anonymised documents; confident_wrong must be 0.
- [ ] One exporter interview (`docs/customer_interview.md`).
- [ ] Check the BUILD 2036 dashboard: submission deadline, team rules, reuse of earlier ideas or code.
- [ ] Regenerate demo pages if you edit the sample case: `python scripts/make_demo_documents.py`.

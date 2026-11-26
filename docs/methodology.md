# Methodology (formula version TT-CALC-0.1)

Full specification: the "TraceTonne CBAM calculation spec (steel fasteners)" doc.

## What counts
| Component | Counts? |
| --- | --- |
| Direct emissions from fuel burned on site (heat treatment, annealing, captive generation) | Yes |
| Embedded direct emissions of purchased precursors (wire rod, bars) | Yes, usually the largest share |
| Indirect emissions (grid electricity) | No, for iron and steel; context panel only |

## Formulas
```
Em_dir     = Σ_f AD_f × NCV_f × EF_f × OF_f  (+ process emissions)
AttrEm     = dedicated fuel + dedicated process emissions          (counted in full)
           + shared fuel + shared process emissions × share       (share needs a documented basis, else A and B are blocked)
           + emissions already attributed to this product         (never multiplied again)
EE_InpMat  = Σ_i M_i × SEE_i               one term per precursor batch (own CN code, supplier, stock balance);
                                           M_i = opening + purchases − closing (includes offcuts, scrap)
SEE_good   = (AttrEm + EE_InpMat) / AL
SEE_C(y)   = published year column of 2025/2621 for India and the exact CN8 (mark-up included; never multiplied again)
```

## Scenarios
| | Fastener process | Precursors |
| --- | --- | --- |
| A Actual | Actual attributed direct | Supplier value, labelled verified or unverified; default + data-gap flag if missing |
| B Hybrid | Actual attributed direct | Precursor default (direct; mark-up only if the switch is on) |
| C Full default | — | Final-good default for the year |

## Interpretations still open
- Whether a mark-up applies to precursor defaults used inside an operator calculation (switch, default off).
- Any limit on the share of a calculation that may rest on default precursor values.
- Functional-unit and finishing-process boundary rules in 2025/2547.
- Precursor reporting period: by default the year the final good was produced.

## Data rules
- Every value is a ledger entry with status `documented`, `needs_review`, `default` or `derived`.
- `needs_review` (confidence < 0.85 or handwritten) blocks the report until a person confirms it.
- Conversions and stock balances are written as `derived` entries with their working.
- `Decimal` throughout; rounding only on display.

## Data quality (always reported)
Placeholder default values, unconfirmed fuel factors, unverified Annex I list, precursor classifications to
confirm, and indicative densities are listed in every result and report. The report never states "None"
while any of these apply.

## Evidence rules added after review round 2
- **One value per precursor batch.** If a batch has supplier values that differ, scenario A is blocked until the
  purchases are split into one batch per supplier or value. Identical values from several documents are all cited.
- **Attribution from measurements.** Record `attribution_product_measure` and `attribution_total_measure` in the
  same unit (e.g. furnace hours); the share is derived and both measurements are cited. A share entered directly
  is accepted but listed as a data-quality issue.
- **Provisional classification.** A precursor CN code stays PROVISIONAL until a person confirms it with cited
  evidence (e.g. a mill test certificate number and boron content). Defaults looked up under a provisional code
  are labelled as such.

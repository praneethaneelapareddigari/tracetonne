# Regulatory and reference data: verification status (26 Nov 2026)

| File | Official source | Status |
| --- | --- | --- |
| `fuel_factors.csv` | Implementing Regulation (EU) 2025/2547, Annex II Section G Table 1; OF = 1 per Annex II point B.3.1.1 | **Verified** against the EUR-Lex text: LPG 63,1 / 47,3; gas/diesel oil 74,1 / 43,0; residual fuel oil 77,4 / 40,4; natural gas 56,1 / 48,0 (tCO2/TJ / TJ/Gg) |
| `annex1_scope.csv` | Regulation (EU) 2023/956, Annex I (OJ L 130, 16.5.2023) | **Verified at heading level** (iron and steel, aluminium). Confirm no change in the consolidated text after 2025/2083 |
| `annex1_exclusions.csv` | Exceptions under chapter 72 in Annex I | **Verified**; 7204 (scrap) also confirmed against Council text ST 16973/25 ADD 1 |
| `default_values.csv` | Implementing Regulation (EU) 2025/2621, corrected by (EU) 2026/1740 | **PLACEHOLDER** - load with `scripts/find_default_rows.py` from the Commission's Excel, check against the OJ text |
| `downstream_watchlist.csv` | Proposal COM(2025) 989, procedure 2025/0419(COD); in trilogue, not law | Illustrative rows |
| `data/reference/grid_factors.csv` | CEA CO2 Baseline Database (context only, never in the CBAM figure) | Confirm edition |

Links:
- EU CBAM legislation and guidance: https://taxation-customs.ec.europa.eu/carbon-border-adjustment-mechanism/cbam-legislation-and-guidance_en
- Implementing Regulation (EU) 2025/2547 (EUR-Lex HTML): https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=OJ%3AL_202502547
- Regulation (EU) 2023/956 Annex I (copy of the OJ text): https://www.climateaction.gov.mt/wp-content/uploads/2024/12/CELEX_32023R0956_EN_TXT-39-45.pdf
- Council text with the current Annex I exceptions: https://data.consilium.europa.eu/doc/document/ST-16973-2025-ADD-1/en/pdf
- CEA: https://cea.nic.in

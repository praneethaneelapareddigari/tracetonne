"""Find the rows for given CN codes in the Commission's default-values Excel, and print them verbatim.

Download the file yourself from the Commission's CBAM page ("Default values definitive period (Excel format)"):
https://taxation-customs.ec.europa.eu/carbon-border-adjustment-mechanism/cbam-legislation-and-guidance_en

Usage (from the project root):
    python scripts/find_default_rows.py path/to/default_values.xlsx --codes 73181595 72139110 72279010 --country India

The script never writes values into the app. It prints every candidate row with its sheet, row number
and the sheet's header rows, including rows listed at HS level (4 or 6 digits) that cover your code,
because 2025/2621 as corrected by 2026/1740 gives some values at HS level. You copy the right numbers into
data/regulatory/default_values.csv, set is_placeholder to false, then run scripts/check_regulatory.py.
The Excel file is informative only; the binding values are in Implementing Regulation (EU) 2025/2621.
"""

from __future__ import annotations

import argparse
import re
import sys


def digits(v) -> str:
    return re.sub(r"\D", "", str(v)) if v is not None else ""


def covers(cell_digits: str, code: str) -> str | None:
    """Return the match level if a cell's code equals the CN code or is its 4/6-digit HS parent."""
    if not cell_digits or len(cell_digits) not in (4, 6, 8):
        return None
    if cell_digits == code:
        return "exact CN"
    if len(cell_digits) < len(code) and code.startswith(cell_digits):
        return f"HS level ({len(cell_digits)} digits)"
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("xlsx")
    ap.add_argument("--codes", nargs="+", required=True)
    ap.add_argument("--country", default="India")
    ap.add_argument("--header-rows", type=int, default=6, help="leading rows to print per sheet as context")
    args = ap.parse_args()

    try:
        import openpyxl
    except ImportError:
        print("pip install openpyxl", file=sys.stderr)
        return 2

    wb = openpyxl.load_workbook(args.xlsx, read_only=True, data_only=True)
    codes = [digits(c) for c in args.codes]
    country = args.country.lower()
    found = 0
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        country_sheet = country in ws.title.lower()
        header = [r for r in rows[: args.header_rows] if any(c is not None for c in r)]
        printed_header = False
        for i, row in enumerate(rows, start=1):
            cells = ["" if c is None else str(c) for c in row]
            row_country = any(country in c.lower() for c in cells)
            for code in codes:
                level = next((lv for c in cells if (lv := covers(digits(c), code))), None)
                if not level:
                    continue
                if not printed_header:
                    print(f"\n=== Sheet '{ws.title}'{'  (sheet name mentions ' + args.country + ')' if country_sheet else ''}")
                    for h in header:
                        print("  header | " + " | ".join("" if c is None else str(c) for c in h))
                    printed_header = True
                flag = "country in row" if row_country else ("country sheet" if country_sheet else "CHECK COUNTRY COLUMN")
                print(f"  row {i:>6} | code {code} | {level} | {flag}")
                print("         | " + " | ".join(cells))
                found += 1
    if not found:
        print("No rows found for these codes. Check the codes, or look for a heading-level row by hand.")
        return 1
    print(f"\n{found} candidate row(s). Copy the {args.country} values by hand and record the file name and date "
          "in the 'version' column. Values must match the Official Journal text (2025/2621 as corrected by 2026/1740).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

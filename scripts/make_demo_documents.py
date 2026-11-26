"""Render the FICTITIOUS demo documents as page images and record where each evidence line sits.

Run from the project root:  python scripts/make_demo_documents.py
Writes data/sample/documents/*.png and updates data/sample/demo_case.json
(documents[].page_files and entries[].meta.bbox). Every page is watermarked as fictitious.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
CASE = ROOT / "data" / "sample" / "demo_case.json"
OUT = ROOT / "data" / "sample" / "documents"
W, H = 1240, 1754  # A4 at 150 dpi
COMPANY = "Demo Fasteners Pvt Ltd (fictitious), Sector 3, Pithampur, MP"


def font(size: int) -> ImageFont.ImageFont:
    for name in ("DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "Arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def hand_font(size: int) -> ImageFont.ImageFont:
    for name in ("DejaVuSerif-Italic.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return font(size)


# (doc_id, page) -> (issuer, title, lines). A line is text, or (text, entry_id), or (text, entry_id, "hand").
PAGES: dict[tuple[str, int], tuple[str, str, list]] = {
    ("DOC-LPG-0712", 1): ("Example Gas Distributors (fictitious), Indore", "TAX INVOICE No. LPG/0712", [
        f"Bill to: {COMPANY}", "Date: 12-Jul-2026", "",
        "Item                       HSN      Qty          Rate",
        ("LPG Bulk Qty 18.000 MT", "E-LPG-1"), "Delivered by tanker MP-09-XX-0000", "Payment terms: 30 days"]),
    ("DOC-LPG-0903", 1): ("Example Gas Distributors (fictitious), Indore", "TAX INVOICE No. LPG/0903", [
        f"Bill to: {COMPANY}", "Date: 03-Sep-2026", "",
        "Item                       HSN      Qty          Rate",
        ("LPG Bulk Qty 12.000 MT", "E-LPG-2"), "Delivered by tanker MP-09-XX-0001"]),
    ("DOC-HSD-0815", 1): ("Example Fuel Station (fictitious), Pithampur", "INVOICE No. HSD/0815", [
        f"Bill to: {COMPANY}", "Date: 15-Aug-2026", "Purpose: captive DG set", "",
        ("HSD 5.000 MT", "E-HSD-1"), "Density at 15C as per delivery note"]),
    ("DOC-WR-1101", 1): ("Supplier A Steel (fictitious), Raipur", "TAX INVOICE No. WR/1101", [
        f"Consignee: {COMPANY}", "Date: 04-Jul-2026", "",
        ("Wire rod 5.5 mm SAE1018, 150.000 MT, HSN 7213", "E-WR-1"), "Heat nos. as per mill test certificate"]),
    ("DOC-WR-1188", 1): ("Supplier A Steel (fictitious), Raipur", "TAX INVOICE No. WR/1188", [
        f"Consignee: {COMPANY}", "Date: 06-Aug-2026", "",
        ("Wire rod 6.5 mm SAE1018, 160.000 MT, HSN 7213", "E-WR-2")]),
    ("DOC-WR-1240", 1): ("Supplier A Steel (fictitious), Raipur", "TAX INVOICE No. WR/1240", [
        f"Consignee: {COMPANY}", "Date: 09-Sep-2026", "",
        ("Wire rod 8.0 mm SAE10B21, 140.000 MT, HSN 7213", "E-WR-3"),
        "Grade note: boron-treated, see mill test certificate"]),
    ("DOC-STOCK-Q3", 1): (COMPANY, "RAW MATERIAL STOCK REGISTER - Q3 2026 - page 1", [
        "Material                         Date      Balance",
        ("Opening balance 01-Jul wire rod SAE1018 30.0 MT", "E-STK-OPEN-NA"),
        ("Opening balance 01-Jul wire rod SAE10B21 10.0 MT", "E-STK-OPEN-B")]),
    ("DOC-STOCK-Q3", 3): (COMPANY, "RAW MATERIAL STOCK REGISTER - Q3 2026 - page 3", [
        "Material                         Date      Balance",
        ("Closing balance 30-Sep wire rod SAE1018 40.0 MT", "E-STK-CLOSE-NA"),
        ("Closing balance 30-Sep wire rod SAE10B21 10.0 MT", "E-STK-CLOSE-B")]),
    ("DOC-SUP-A-EM", 1): ("Supplier A Steel (fictitious), Raipur", "EMISSIONS DATA SHEET 2026 (supplier communication)", [
        "Installation: Supplier A rolling mill (fictitious)", "Period: 2026 year to date", "Status: NOT VERIFIED", "",
        ("Wire rod SAE1018, specific direct embedded emissions 2.20 tCO2e/t (unverified, 2026 YTD)", "E-SUP-A-NA"),
        ("Wire rod SAE10B21, specific direct embedded emissions 2.20 tCO2e/t (unverified, 2026 YTD)", "E-SUP-A-B")]),
    ("DOC-PROD-Q3", 4): (COMPANY, "PRODUCTION REGISTER - Q3 2026 - page 4", [
        "Product: Threaded steel bolts M12", "Shift totals carried from pages 1-3", "",
        ("Q3 total finished bolts: 400 t (handwritten total)", "E-PROD-Q3", "hand"),
        "Signed: ____________ (shift in-charge)"]),
    ("DOC-EXP-7731", 1): (COMPANY, "COMMERCIAL INVOICE No. EXP/7731", [
        "Buyer: EU buyer (fictitious)", "Date: 28-Sep-2026", "",
        ("CN 7318 15 95, net weight 20,000 kg", "E-SHIP-7731"), "Incoterms: FOB Nhava Sheva"]),
    ("DOC-EB-Q3", 1): ("Electricity distribution company (fictitious)", "ELECTRICITY BILL SUMMARY Jul-Sep 2026", [
        f"Consumer: {COMPANY}", "Tariff: HT industrial", "",
        ("Units consumed Jul-Sep: 3,10,000 kWh", "E-EB-Q3")]),
}


def render(issuer: str, title: str, lines: list) -> tuple[Image.Image, dict[str, list[float]]]:
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 70], fill=(198, 40, 40))
    d.text((40, 18), "FICTITIOUS DEMO DOCUMENT - NOT A REAL INVOICE OR RECORD", fill="white", font=font(30))
    d.text((60, 110), issuer, fill=(40, 40, 40), font=font(30))
    d.text((60, 160), title, fill=(10, 10, 10), font=font(38))
    d.line([60, 220, W - 60, 220], fill=(160, 160, 160), width=2)
    boxes, y = {}, 260
    for item in lines:
        text, eid, style = (item, None, None) if isinstance(item, str) else (item + (None,))[:3]
        f = hand_font(34) if style == "hand" else font(28)
        colour = (20, 40, 140) if style == "hand" else (20, 20, 20)
        d.text((80, y), text, fill=colour, font=f)
        if eid:
            x0, y0, x1, y1 = d.textbbox((80, y), text, font=f)
            boxes[eid] = [round(x0 / W, 4), round(y0 / H, 4), round(x1 / W, 4), round(y1 / H, 4)]
        y += 58
    wm = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(wm).text((180, 1150), "FICTITIOUS", fill=(198, 40, 40, 40), font=font(170))
    img = Image.alpha_composite(img.convert("RGBA"), wm.rotate(25)).convert("RGB")
    return img, boxes


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    case = json.loads(CASE.read_text(encoding="utf-8"))
    docs = {d["id"]: d for d in case["documents"]}
    entries = {e["id"]: e for e in case["entries"]}
    for (doc_id, page), (issuer, title, lines) in PAGES.items():
        img, boxes = render(issuer, title, lines)
        path = OUT / f"{doc_id}-p{page}.png"
        img.save(path, optimize=True)
        docs[doc_id].setdefault("page_files", {})[str(page)] = str(path.relative_to(ROOT))
        docs[doc_id].setdefault("page_sha256", {})[str(page)] = hashlib.sha256(path.read_bytes()).hexdigest()
        for eid, bbox in boxes.items():
            e = entries[eid]
            if e["source"] != doc_id or int(e.get("page") or 1) != page:
                raise SystemExit(f"{eid} is recorded on {e['source']} p.{e.get('page')}, not {doc_id} p.{page}")
            if e["excerpt"] not in [l if isinstance(l, str) else l[0] for l in lines]:
                raise SystemExit(f"{eid}: excerpt does not match the rendered line")
            e.setdefault("meta", {})["bbox"] = bbox
            e["meta"]["bbox_source"] = "rendered"  # exact: we drew the line ourselves
    CASE.write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Rendered {len(PAGES)} pages into {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

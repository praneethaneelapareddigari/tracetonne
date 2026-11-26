"""Build a labelled stress-test set for document extraction (FICTITIOUS documents).

Run from the project root:  python scripts/make_extraction_testset.py
Writes data/eval/*.png and data/eval/labels.json. Variants per document:
  clean        the page as rendered
  rotated      scanned 4 degrees off (no bbox scoring: geometry changed)
  lowquality   40% resolution, blur, heavy JPEG compression (bbox fractions unchanged)
  photo        grey background, noise, 2 degree tilt, uneven light (no bbox scoring)
plus one multi-line wire-rod invoice with three items and a freight line that must NOT be extracted.
Expected values are what is PRINTED (e.g. 3,10,000 kWh), because extraction must not convert units.
"""

from __future__ import annotations

import importlib.util
import json
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "eval"
spec = importlib.util.spec_from_file_location("mdd", ROOT / "scripts" / "make_demo_documents.py")
mdd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mdd)

# What is printed on each demo line: role, value, unit (as printed, normalised spelling)
PRINTED = {
    "E-LPG-1": ("fuel", "18", "t"), "E-LPG-2": ("fuel", "12", "t"), "E-HSD-1": ("fuel", "5", "t"),
    "E-WR-1": ("precursor_purchase", "150", "t"), "E-WR-2": ("precursor_purchase", "160", "t"),
    "E-WR-3": ("precursor_purchase", "140", "t"),
    "E-STK-OPEN-NA": ("precursor_opening_stock", "30", "t"), "E-STK-OPEN-B": ("precursor_opening_stock", "10", "t"),
    "E-STK-CLOSE-NA": ("precursor_closing_stock", "40", "t"), "E-STK-CLOSE-B": ("precursor_closing_stock", "10", "t"),
    "E-SUP-A-NA": ("precursor_supplier_see", "2.20", "tCO2e/t"), "E-SUP-A-B": ("precursor_supplier_see", "2.20", "tCO2e/t"),
    "E-PROD-Q3": ("production", "400", "t"), "E-SHIP-7731": ("shipment", "20000", "kg"),
    "E-EB-Q3": ("electricity", "310000", "kWh"),
}
DOC_TYPE = {"DOC-LPG-0712": "Fuel invoice", "DOC-LPG-0903": "Fuel invoice", "DOC-HSD-0815": "Fuel invoice",
            "DOC-WR-1101": "Purchase invoice", "DOC-WR-1188": "Purchase invoice", "DOC-WR-1240": "Purchase invoice",
            "DOC-STOCK-Q3": "Stock register", "DOC-SUP-A-EM": "Supplier emissions communication",
            "DOC-PROD-Q3": "Production register", "DOC-EXP-7731": "Commercial invoice",
            "DOC-EB-Q3": "Electricity bill"}


def rotated(img: Image.Image, deg: float) -> Image.Image:
    return img.rotate(deg, expand=True, fillcolor="white", resample=Image.BICUBIC)


def low_quality(img: Image.Image, path: Path) -> None:
    small = img.resize((int(img.width * 0.4), int(img.height * 0.4)), Image.BILINEAR).filter(ImageFilter.GaussianBlur(0.8))
    small.save(path.with_suffix(".jpg"), quality=22)


def photo(img: Image.Image, seed: int) -> Image.Image:
    rnd = random.Random(seed)
    tilted = img.rotate(2, expand=True, fillcolor=(120, 120, 115), resample=Image.BICUBIC)
    bg = Image.new("RGB", (tilted.width + 120, tilted.height + 120), (110, 108, 100))
    bg.paste(tilted, (60, 60))
    shade = Image.new("L", bg.size, 0)
    d = ImageDraw.Draw(shade)
    for i in range(0, bg.width, 8):  # uneven light from left to right
        d.rectangle([i, 0, i + 8, bg.height], fill=int(70 * i / bg.width))
    bg = Image.composite(Image.new("RGB", bg.size, (40, 40, 40)), bg, shade.point(lambda v: v // 2))
    px = bg.load()
    for _ in range(bg.width * bg.height // 60):  # sensor noise
        x, y = rnd.randrange(bg.width), rnd.randrange(bg.height)
        v = rnd.randrange(60, 200)
        px[x, y] = (v, v, v)
    return bg.resize((int(bg.width * 0.6), int(bg.height * 0.6)))


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    labels = []
    for (doc_id, page), (issuer, title, lines) in mdd.PAGES.items():
        img, boxes = mdd.render(issuer, title, lines)
        expected = [{"role": PRINTED[eid][0], "value": PRINTED[eid][1], "unit": PRINTED[eid][2],
                     "page": 1, "bbox": boxes[eid], "entry": eid} for eid in boxes]
        stem = f"{doc_id}-p{page}"
        variants = {"clean": None, "rotated": None, "lowquality": None, "photo": None}
        for v in variants:
            path = OUT / f"{stem}-{v}.png"
            keep_bbox = v in ("clean", "lowquality")
            if v == "clean":
                img.save(path, optimize=True)
            elif v == "rotated":
                rotated(img, 4).save(path, optimize=True)
            elif v == "lowquality":
                low_quality(img, path)
                path = path.with_suffix(".jpg")
            else:
                photo(img, sum(map(ord, stem))).save(path.with_suffix(".jpg"), quality=70)
                path = path.with_suffix(".jpg")
            labels.append({"file": path.name, "variant": v, "doc_type": DOC_TYPE[doc_id],
                           "handwritten": doc_id == "DOC-PROD-Q3",
                           "expected": [{**e, "bbox": e["bbox"] if keep_bbox else None} for e in expected]})

    # Multi-line invoice: three wire-rod lines, one freight line that is not a precursor purchase
    lines = [f"Consignee: {mdd.COMPANY}", "Date: 20-Sep-2026", "",
             "Sr  Description                                      Qty",
             ("1   Wire rod 5.5 mm SAE1018, HSN 7213          42.500 MT", "L1"),
             ("2   Wire rod 6.5 mm SAE1018, HSN 7213          37.250 MT", "L2"),
             ("3   Wire rod 8.0 mm SAE10B21, HSN 7213         18.000 MT", "L3"),
             "4   Freight and handling, 1 trip               1.000 LOT",
             "Total quantity (steel): 97.750 MT"]
    img, boxes = mdd.render("Supplier A Steel (fictitious), Raipur", "TAX INVOICE No. WR/1302", lines)
    img.save(OUT / "DOC-WR-1302-multiline-clean.png", optimize=True)
    labels.append({"file": "DOC-WR-1302-multiline-clean.png", "variant": "multiline", "doc_type": "Purchase invoice",
                   "handwritten": False, "expected": [
                       {"role": "precursor_purchase", "value": v, "unit": "t", "page": 1, "bbox": boxes[k], "entry": k}
                       for k, v in (("L1", "42.500"), ("L2", "37.250"), ("L3", "18.000"))]})
    (OUT / "labels.json").write_text(json.dumps(labels, indent=2) + "\n", encoding="utf-8")
    print(f"{len(labels)} labelled documents in {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

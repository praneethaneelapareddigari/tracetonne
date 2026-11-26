"""Document extraction. The model only reads fields; it never calculates.

Every extracted value becomes a ledger entry. Anything below the confidence threshold,
or anything handwritten, is NEEDS_REVIEW and blocks the report until a person confirms it.

Backend: Anthropic Messages API (optional). Set ANTHROPIC_API_KEY; model via TRACETONNE_MODEL.
Without a key, use the manual-entry form in the app or the sample case.
"""

from __future__ import annotations

import base64
import os
import uuid
from decimal import Decimal, InvalidOperation

from .ledger import LedgerEntry, Role, Status

CONFIDENCE_THRESHOLD = 0.85
DEFAULT_MODEL = os.environ.get("TRACETONNE_MODEL", "claude-sonnet-5-5")

DOC_TYPES: dict[str, list[str]] = {
    "Fuel invoice": [Role.FUEL.value],
    "Purchase invoice": [Role.PRECURSOR_PURCHASE.value],
    "Stock register": [Role.PRECURSOR_OPENING_STOCK.value, Role.PRECURSOR_CLOSING_STOCK.value],
    "Supplier emissions communication": [Role.PRECURSOR_SUPPLIER_SEE.value],
    "Production register": [Role.PRODUCTION.value],
    "Commercial invoice": [Role.SHIPMENT.value],
    "Electricity bill": [Role.ELECTRICITY.value],
    "Attribution record": [Role.ATTRIBUTION_PRODUCT_MEASURE.value, Role.ATTRIBUTION_TOTAL_MEASURE.value,
                           Role.ATTRIBUTION_SHARE.value],
}

_TOOL = {
    "name": "record_fields",
    "description": "Record every quantity found in the document that matches an allowed role.",
    "input_schema": {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "role": {"type": "string"},
                        "value": {"type": "string", "description": "Number exactly as a decimal, no thousands separators"},
                        "unit": {"type": "string", "description": "t, kg, kL, L, MWh, kWh, tCO2e/t or share"},
                        "fuel": {"type": "string", "description": "LPG, DIESEL, FURNACE_OIL, NATURAL_GAS (fuel only)"},
                        "density_t_per_kl": {"type": "string", "description": "Only if printed on the document"},
                        "excerpt": {"type": "string", "description": "The exact text the value was read from"},
                        "page": {"type": "integer"},
                        "period": {"type": "string"},
                        "cn_or_hsn_code": {"type": "string"},
                        "document_number": {"type": "string", "description": "Invoice, bill or register number"},
                        "line_id": {"type": "string", "description": "Line or item number on the document, if any"},
                        "bbox": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4,
                                 "description": "Location of the excerpt on its page as [x0, y0, x1, y1], "
                                                "fractions of page width and height (0-1). Omit if unsure."},
                        "handwritten": {"type": "boolean"},
                        "confidence": {"type": "number", "description": "0-1, your confidence in the value"},
                    },
                    "required": ["role", "value", "unit", "excerpt", "page", "handwritten", "confidence"],
                },
            }
        },
        "required": ["items"],
    },
}


def _media_block(data: bytes, mime: str) -> dict:
    b64 = base64.standard_b64encode(data).decode()
    if mime == "application/pdf":
        return {"type": "document", "source": {"type": "base64", "media_type": mime, "data": b64}}
    return {"type": "image", "source": {"type": "base64", "media_type": mime, "data": b64}}


def llm_available() -> bool:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def valid_bbox(b) -> list[float] | None:
    """Accept only a well-formed [x0, y0, x1, y1] inside the page; anything else means page-level evidence."""
    try:
        x0, y0, x1, y1 = (float(v) for v in b)
    except (TypeError, ValueError):
        return None
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        return None
    return [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)]


def items_to_entries(items: list[dict], doc_id: str, doc_type: str, precursor_key: str | None,
                     threshold: float = CONFIDENCE_THRESHOLD) -> tuple[list[LedgerEntry], list[str]]:
    """Validate raw extracted items and turn them into ledger entries. Pure function (testable)."""
    allowed = set(DOC_TYPES.get(doc_type, []))
    entries, rejected = [], []
    for it in items:
        role = it.get("role")
        if role not in allowed:
            rejected.append(f"role {role!r} not allowed for {doc_type}")
            continue
        try:
            value = Decimal(str(it["value"]).replace(",", ""))
        except (InvalidOperation, KeyError):
            rejected.append(f"unreadable value {it.get('value')!r}")
            continue
        conf = float(it.get("confidence", 0))
        hand = bool(it.get("handwritten", False))
        status = Status.NEEDS_REVIEW if (hand or conf < threshold) else Status.DOCUMENTED
        meta = {}
        if it.get("fuel"):
            meta["fuel"] = it["fuel"].upper()
        if it.get("density_t_per_kl"):
            meta["density_t_per_kl"] = it["density_t_per_kl"]
        if it.get("period"):
            meta["period"] = it["period"]
        if it.get("cn_or_hsn_code"):
            meta["code"] = it["cn_or_hsn_code"]
        if hand:
            meta["handwritten"] = "yes"
        if it.get("document_number"):
            meta["document_number"] = str(it["document_number"]).strip()
        if it.get("line_id"):
            meta["line_id"] = str(it["line_id"]).strip()
        bbox = valid_bbox(it.get("bbox"))
        if bbox:
            meta["bbox"] = bbox
            meta["bbox_source"] = "model"      # approximate: located by the model, check visually
            meta["evidence_level"] = "field"
        else:
            meta["evidence_level"] = "page"     # value tied to a page, not a located line
        if role.startswith("precursor_") and precursor_key:
            meta["precursor"] = precursor_key
        entries.append(LedgerEntry(
            id=f"X-{doc_id}-{uuid.uuid4().hex[:6]}", role=Role(role), value=value, unit=it.get("unit", ""),
            status=status, source=doc_id, page=it.get("page"), excerpt=it.get("excerpt", ""),
            confidence=conf, meta=meta,
        ))
    return entries, rejected


def extract_document(data: bytes, mime: str, doc_id: str, doc_type: str, precursor_key: str | None = None,
                     model: str = DEFAULT_MODEL) -> tuple[list[LedgerEntry], list[str]]:
    import anthropic

    roles = DOC_TYPES[doc_type]
    prompt = (
        f"This is a {doc_type} from an Indian manufacturer (it may be in Hindi or English, scanned or photographed). "
        f"Extract only quantities for these roles: {', '.join(roles)}. "
        "Copy the exact source text into 'excerpt'. Mark handwritten values as handwritten. "
        "Give the document number and line number where printed, and the excerpt's location as bbox. "
        "Never calculate, estimate or convert; report the number and unit as printed. "
        "If a value is unclear, still report it with low confidence."
    )
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=model, max_tokens=2000, tools=[_TOOL], tool_choice={"type": "tool", "name": "record_fields"},
        messages=[{"role": "user", "content": [_media_block(data, mime), {"type": "text", "text": prompt}]}],
    )
    items = []
    for block in msg.content:
        if getattr(block, "type", None) == "tool_use":
            items = block.input.get("items", [])
    return items_to_entries(items, doc_id, doc_type, precursor_key)

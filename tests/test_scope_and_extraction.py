from tracetonne.extraction import items_to_entries
from tracetonne.ledger import Status
from tracetonne.scope import check_scope


def test_fastener_in_scope(reg):
    r = check_scope("7318 15 95", reg)
    assert r.status == "in_scope" and r.match.code == "7318"


def test_watchlist_kept_separate(reg):
    r = check_scope("83021000", reg)
    assert r.status == "proposed_watchlist" and not r.in_force


def test_not_listed_and_invalid(reg):
    assert check_scope("39269097", reg).status == "not_listed"
    assert check_scope("73", reg).status == "invalid"


def test_extraction_low_confidence_and_handwritten_need_review():
    items = [
        {"role": "fuel", "value": "18.000", "unit": "t", "fuel": "lpg", "excerpt": "LPG 18 MT", "page": 1,
         "handwritten": False, "confidence": 0.97},
        {"role": "fuel", "value": "12", "unit": "t", "fuel": "LPG", "excerpt": "12", "page": 1,
         "handwritten": False, "confidence": 0.5},
        {"role": "production", "value": "400", "unit": "t", "excerpt": "400", "page": 1,
         "handwritten": True, "confidence": 0.99},
        {"role": "fuel", "value": "1,200", "unit": "kg", "fuel": "LPG", "excerpt": "1,200 kg", "page": 2,
         "handwritten": False, "confidence": 0.9},
    ]
    entries, rejected = items_to_entries(items, "DOC-1", "Fuel invoice", None)
    assert [e.status for e in entries] == [Status.DOCUMENTED, Status.NEEDS_REVIEW, Status.DOCUMENTED]
    assert entries[0].meta["fuel"] == "LPG" and str(entries[2].value) == "1200"
    assert len(rejected) == 1  # production is not an allowed role on a fuel invoice

"""Wording evidence for a reviewed fixture and the corresponding catalog identities."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from scripts.compact_ci_dependencies import read_card_fixture
from quorune.carddb import _combined_faces


# Binds the reviewed subset only. This is not the bulk database digest.
_CARD_ROWS_SHA256 = "f34cd50cc8b5f0c3372bd5213a56a8f55933c8d8654edd5908ff8ac2333a17eb"
_LEGACY = {
    "battlefield": re.compile(r"\b(?:in play|from play|into play)\b", re.I),
    "exile": re.compile(r"\b(?:remove(?:d|s)?\b[^.\n]*?\bfrom the game|set(?:s|ting)? aside)\b", re.I),
}


def check_wording(rows, term):
    modern = re.compile(r"\b" + term + r"\b", re.I)
    found = False
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("oracle_text"), str):
            raise ValueError("Missing wording evidence")
        text = row["oracle_text"]
        if _LEGACY[term].search(text):
            raise ValueError(f"Legacy {term} wording on {row['name']}")
        found |= bool(modern.search(text))
    if not found:
        raise ValueError(f"No positive {term} evidence")


def check_catalog_wording(db, term, cards):
    digest = hashlib.sha256(json.dumps(
        cards, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode()).hexdigest()
    if digest != _CARD_ROWS_SHA256:
        raise ValueError("Unreviewed fixture content")
    fixture_rows, catalog_rows = [], []
    for card in cards:
        record = db.by_oracle_id(card["oracle_id"])
        faces = card.get("card_faces", [])
        if (record.name != card["name"] or
                [f["name"] for f in record.faces] != [f["name"] for f in faces]):
            raise ValueError(f"Fixture identity mismatch for {card['name']}")
        if _combined_faces(card)[1] != record.oracle_text:
            raise ValueError(f"Catalog wording drift for {card['name']}")
        fixture_rows.extend((card, *faces))
        catalog_rows.extend(({"name": record.name, "oracle_text": record.oracle_text}, *record.faces))
    check_wording(fixture_rows, term)
    check_wording(catalog_rows, term)


def exact_list_cards():
    path = Path(__file__).resolve().parent / "fixtures" / "scryfall-exact-lists.json"
    return read_card_fixture(path)["cards"]

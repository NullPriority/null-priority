"""Issuer for original physical registrations checked by the stock deck owner."""

import hashlib

from quorune.card_printing import CardPrinting
from quorune.deck import DeckDefinition, DeckEntry, DeckLoader, MatchPool

from .context import PackError, canonical_json


def source_names(registrations):
    if not isinstance(registrations, list):
        raise PackError("registrations must be an array")
    names = set()
    for row in registrations:
        if (not isinstance(row, dict) or set(row) != {"name", "scope", "entries"}
                or not isinstance(row["name"], str) or not row["name"].strip()
                or row["scope"] not in ("constructed_private", "commander")
                or not isinstance(row["entries"], list) or not row["entries"]):
            raise PackError("registration requires an exact name, supported scope and original ordered entries")
        for entry in row["entries"]:
            if (not isinstance(entry, dict) or set(entry) - {"card", "quantity", "role", "printing"}
                    or not {"card", "quantity", "role"} <= set(entry)
                    or not isinstance(entry["card"], str) or not entry["card"].strip()
                    or type(entry["quantity"]) is not int or not 0 < entry["quantity"] < 2**16
                    or entry["role"] not in ({"kind": "main"}, {"kind": "commander", "ordinal": 0})):
                raise PackError("registration entry requires an exact source, quantity and supported physical role")
            names.add(entry["card"])
    return names


def _printing(raw):
    if raw is None:
        return None
    printing = CardPrinting.from_dict(raw)
    if printing is None or canonical_json(printing.to_dict()) != canonical_json(raw):
        raise PackError("original physical printing does not match its stock codec")
    return printing


def _construct(loader, records, row):
    slots, entries, commanders = [], [], []
    for ordinal, entry in enumerate(row["entries"]):
        card = records[entry["card"]]
        name, quantity, role = card.name, entry["quantity"], entry["role"]
        is_commander = role["kind"] == "commander"
        if ordinal >= 2**16 or (is_commander and (quantity != 1 or type(role["ordinal"]) is not int or commanders)):
            raise PackError("registration lacks a supported original slot or Commander designation")
        printing = _printing(entry.get("printing"))
        encoded = {"slot": ordinal, "card": card.oracle_id, "quantity": quantity, "role": role}
        if printing is not None:
            encoded["printing"] = printing.to_dict()
        slots.append(encoded)
        entries.append(DeckEntry(name, quantity, "commander" if is_commander else "mainboard", printing=printing))
        if is_commander:
            commanders.append(name)
    if row["scope"] == "commander":
        if len(commanders) != 1:
            raise PackError("registration requires one admitted Commander designation")
        problems = loader.validate_commander_deck(DeckDefinition(row["name"], entries, commanders))
        if problems:
            raise PackError(" | ".join(problems))
    else:
        if commanders:
            raise PackError("private Constructed registration requires no commander")
        pool = MatchPool("constructed", tuple(entry.name for entry in entries for _ in range(entry.quantity)))
        try:
            loader.validate_match(pool, (range(len(pool.cards)),))
        except ValueError as error:
            raise PackError(str(error)) from error
    result = {"name": row["name"], "scope": row["scope"], "entries": slots}
    result["id"] = f"deck:{hashlib.sha256(canonical_json(result)).hexdigest()}"
    return result


def lower(db, records, registrations, *, version, profile):
    if not registrations:
        return []
    if version < 5 or profile != "commander_review":
        raise PackError("registered deck issuance requires V5 Commander review source approval")
    source_names(registrations)
    loader = DeckLoader(db)
    encoded, ids = [], set()
    for row in registrations:
        try:
            result = _construct(loader, records, row)
        except PackError as error:
            raise PackError(f"{row['name']}: {error}") from error
        if result["id"] in ids:
            raise PackError("duplicate exact physical registration")
        ids.add(result["id"])
        encoded.append(result)
    return encoded

"""Issuer for original physical registrations checked by the stock deck owner."""

import hashlib

from quorune.card_printing import CardPrinting
from quorune.commander_pairing import (
    COMMANDER_PAIRING_TEMPLATE_ID,
    PRINTED_COMMANDER_ELIGIBILITY_CAPABILITY,
    PRINTED_COMMANDER_ELIGIBILITY_COVERAGE,
    PRINTED_COMMANDER_ELIGIBILITY_TEMPLATE,
    CommanderPairingKind,
    _program_pairing_kind,
    _program_partner_name,
    validated_commander_counts,
)
from quorune.deck import DeckDefinition, DeckEntry, DeckLoader, MatchPool

from .context import PackError, canonical_json


def lower_commander_permission(context, ability):
    if context.schema_version < 6 or ability.event != "game.setup":
        return None
    template = ability.provenance.get("template_id")
    if template not in {COMMANDER_PAIRING_TEMPLATE_ID, PRINTED_COMMANDER_ELIGIBILITY_TEMPLATE}:
        return None
    if (context.current_face.face_id != "front" or not context.is_current_face(ability)
            or ability.destination is not None or ability.trigger_limit is not None):
        raise PackError("Commander setup permission differs from its original face or scope")
    if template == COMMANDER_PAIRING_TEMPLATE_ID:
        pairing = _program_pairing_kind(ability)
        if pairing is None:
            raise PackError("Commander pairing lacks its exact trusted declaration")
        permission = {"kind": "pairing", "pairing": pairing.value}
        if (name := _program_partner_name(ability, pairing)) is not None:
            permission["partner_name"] = name
        return permission
    if (not ability.ability_id.startswith("static:") or ability.active_zone != "all"
            or ability.capability_dependencies != [PRINTED_COMMANDER_ELIGIBILITY_CAPABILITY]
            or PRINTED_COMMANDER_ELIGIBILITY_COVERAGE not in ability.coverage
            or ability.handlers or ability.effects or ability.target_schema is not None
            or ability.cost_schema is not None or ability.event_condition is not None):
        raise PackError("Commander eligibility lacks its exact trusted declaration")
    return {"kind": "may_be_commander"}


def source_names(registrations):
    if not isinstance(registrations, list):
        raise PackError("registrations must be an array")
    names = set()
    for row in registrations:
        if (not isinstance(row, dict) or not {"name", "scope", "entries"} <= set(row)
                or set(row) - {"name", "scope", "entries", "commander_pairing"}
                or not isinstance(row["name"], str) or not row["name"].strip()
                or row["scope"] not in ("constructed_private", "commander")
                or not isinstance(row["entries"], list) or not row["entries"]):
            raise PackError("registration requires an exact name, supported scope and original ordered entries")
        for entry in row["entries"]:
            if (not isinstance(entry, dict) or set(entry) - {"card", "quantity", "role", "printing"}
                    or not {"card", "quantity", "role"} <= set(entry)
                    or not isinstance(entry["card"], str) or not entry["card"].strip()
                    or type(entry["quantity"]) is not int or not 0 < entry["quantity"] < 2**16
                    or entry["role"] not in ({"kind": "main"}, {"kind": "commander", "ordinal": 0},
                                             {"kind": "commander", "ordinal": 1})):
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


def _construct(loader, records, row, *, version, registry, profile):
    slots, entries, commanders = [], [], {}
    pairing = None
    if "commander_pairing" in row:
        if version < 6:
            raise PackError("paired commander registration requires schema-v6")
        try:
            pairing = CommanderPairingKind(row["commander_pairing"])
        except (TypeError, ValueError) as error:
            raise PackError("expected one typed commander pairing permission") from error
    for ordinal, entry in enumerate(row["entries"]):
        card = records[entry["card"]]
        name, quantity, role = card.name, entry["quantity"], entry["role"]
        is_commander = role["kind"] == "commander"
        if ordinal >= 2**16 or (is_commander and (quantity != 1 or type(role["ordinal"]) is not int
                or role["ordinal"] in commanders or version < 6 and role["ordinal"] != 0)):
            raise PackError("registration lacks a supported original slot or Commander designation")
        printing = _printing(entry.get("printing"))
        encoded = {"slot": ordinal, "card": card.oracle_id, "quantity": quantity, "role": role}
        if printing is not None:
            encoded["printing"] = printing.to_dict()
        slots.append(encoded)
        entries.append(DeckEntry(name, quantity, "commander" if is_commander else "mainboard", printing=printing))
        if is_commander:
            commanders[role["ordinal"]] = name
    if row["scope"] == "commander":
        if set(commanders) not in ({0}, {0, 1}) or (len(commanders) == 1 and pairing is not None):
            raise PackError("registration needs complete and distinct Commander designation ordinals")
        deck = DeckDefinition(row["name"], entries, [commanders[ordinal] for ordinal in range(len(commanders))],
                              commander_pairing=pairing)
        problems = loader.validate_commander_deck(deck)
        if problems:
            raise PackError(" | ".join(problems))
        if len(commanders) == 2:
            try:
                validated_commander_counts(loader.card_db, registry, deck, strict_profile=profile)
            except ValueError as error:
                raise PackError(str(error)) from error
    else:
        if commanders or pairing is not None:
            raise PackError("private Constructed registration requires no commander")
        pool = MatchPool("constructed", tuple(entry.name for entry in entries for _ in range(entry.quantity)))
        try:
            loader.validate_match(pool, (range(len(pool.cards)),))
        except ValueError as error:
            raise PackError(str(error)) from error
    result = {"name": row["name"], "scope": row["scope"], "entries": slots}
    if pairing is not None:
        result["commander_pairing"] = pairing.value
    result["id"] = f"deck:{hashlib.sha256(canonical_json(result)).hexdigest()}"
    return result


def lower(db, records, registrations, *, version, profile, registry=None):
    if not registrations:
        return []
    if version < 5 or profile != "commander_review":
        raise PackError("registered deck issuance requires V5 Commander review source approval")
    source_names(registrations)
    loader = DeckLoader(db)
    encoded, ids = [], set()
    for row in registrations:
        try:
            result = _construct(loader, records, row, version=version, registry=registry, profile=profile)
        except PackError as error:
            raise PackError(f"{row['name']}: {error}") from error
        if result["id"] in ids:
            raise PackError("duplicate exact physical registration")
        ids.add(result["id"])
        encoded.append(result)
    return encoded

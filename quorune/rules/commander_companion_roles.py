"""Pinned Commander format authority for the companion role."""

from datetime import date
from functools import cache
import json
from pathlib import Path
from uuid import UUID


COMPANION_ROLE_CAPABILITY = "setup.commander.companion_role_ban"
COMPANION_ROLE_EVENT = "setup.commander.companion_role"
COMPANION_ROLE_TEMPLATE = "commander-companion-role-ban-v1"
COMPANION_ROLE_PROFILES = frozenset(("commander_duel", "commander_review"))
SINGLETON_COMPANION_CLAUSE = "companion — each nonland card in your starting deck has a different name."


@cache
def companion_ban_oracle_ids():
    data = json.loads(Path(__file__).with_name("commander-companion-bans.json").read_bytes())
    if (set(data) != {"schema_version", "format", "banned_role", "effective", "authority", "oracle_ids"}
            or type(data["schema_version"]) is not int or data["schema_version"] != 1
            or data["format"] != "commander" or data["banned_role"] != "companion"
            or not data["authority"].startswith("https://magic.wizards.com/en/news/announcements/")):
        raise ValueError("Invalid pinned Commander companion-role authority")
    date.fromisoformat(data["effective"])
    ids = data["oracle_ids"]
    if not isinstance(ids, list) or not ids or any(type(oid) is not str or str(UUID(oid)) != oid for oid in ids):
        raise ValueError("Invalid Commander companion-ban Oracle identities")
    if len(set(ids)) != len(ids):
        raise ValueError("Commander companion-ban Oracle identities must be unique")
    return frozenset(ids)


def commander_companion_is_banned(oracle_id):
    return oracle_id in companion_ban_oracle_ids()


def companion_starting_name_issue(record, starting_records):
    """Check CR 903.11a before commanders leave the starting deck."""
    from ..carddb_characteristics import library_card_rules_names

    names = frozenset(library_card_rules_names(record))
    if any(names.intersection(library_card_rules_names(card)) for card in starting_records):
        return f"Companion {record.name} shares a name with a starting deck card"
    return None


def companion_available_by_name(host, seat, companion):
    """Check current owner and rules names without publishing hidden card names."""
    from ..carddb_characteristics import (
        library_card_rules_names, public_object_rules_names, public_stack_rules_names,
    )

    names = frozenset(library_card_rules_names(host.card_record(companion)))
    for card in host.state.cards.values():
        if (card.owner != seat or card.zone == "outside" or not card.is_card_object or card.is_token
                or card.phased_out or card.face_down):
            continue
        record = host.card_record(card)
        if card.zone in {"battlefield", "graveyard"}:
            current = public_object_rules_names(card, host._effective_card_data(card), record)
        elif card.zone == "stack":
            current = public_stack_rules_names(card, host._effective_card_data(card), record)
        elif record is not None:
            current = library_card_rules_names(record)
        else:
            return False
        if names.intersection(current):
            return False
    return True

def validate_commander_companion_roles(card_db, deck):
    for entry in deck.entries:
        if entry.board == "companion":
            card = card_db.lookup(entry.name)
            if commander_companion_is_banned(card.oracle_id):
                raise ValueError(f"Commander legality: {card.name} is banned as a companion")


def companion_role_runtime_dependencies(program):
    from .activated_companion import TEMPLATE as ACTIVATED_COMPANION_TEMPLATE, runtime_dependencies as activated_companion_dependencies
    if program.provenance.get('template_id') == ACTIVATED_COMPANION_TEMPLATE:
        return activated_companion_dependencies(program)
    if (program.event != COMPANION_ROLE_EVENT and COMPANION_ROLE_CAPABILITY not in program.capability_dependencies
            and program.provenance.get("template_id") != COMPANION_ROLE_TEMPLATE):
        return ()
    if ((program.event, program.active_zone) != (COMPANION_ROLE_EVENT, "all")
            or program.provenance.get("template_id") != COMPANION_ROLE_TEMPLATE
            or not commander_companion_is_banned(program.oracle_id)
            or program.effects or program.handlers or program.destination is not None
            or program.target_schema is not None or program.cost_schema is not None or program.event_condition is not None):
        raise ValueError("Commander companion-role closure requires the pinned nonexecutable setup declaration")
    return (COMPANION_ROLE_CAPABILITY,)

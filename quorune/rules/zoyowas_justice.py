"""Zoyowa's Justice: owner shuffles target artifact/creature (MV >= 1) into library and discovers X."""

from __future__ import annotations

from collections.abc import Mapping
import hashlib

from ..discover_model import DISCOVER_OPERATION
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value


CAPABILITY = "permanent.shuffle_into_library_owner_discovers_mv"
MECHANIC = "shuffle-target-permanent-owner-discovers-mv"
MARKER_FIELD = "zoyowas_justice_version"
DEPENDENCIES = (
    CAPABILITY,
    "target.revalidate_resolution",
    "library.shuffle.fixed_controller",
    "library.discover.controller",
    "zone.change.destination_replacement",
)


def target_schema() -> dict[str, object]:
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["artifact", "creature"],
        "mana_value_min": 1,
        "count": 1,
    }


def effect_spec() -> dict[str, object]:
    return {"op": "move_if_in_zone", MARKER_FIELD: 1}


def _card_mv(host, card) -> int:
    data = host._effective_card_data(card)
    mv = data.get("mana_value")
    if mv is None:
        mv = data.get("cmc")
    if mv is None:
        record = host.card_record(card)
        mv = getattr(record, "cmc", 0) or 0
    return max(0, int(mv))


def _deterministic_shuffle(ids: list[str], *, seed_tag: str) -> list[str]:
    return sorted(ids, key=lambda oid: hashlib.sha256(f"{seed_tag}:{oid}".encode("utf-8")).digest())


def execute_zoyowas_justice(host, item, raw_effect: Mapping[str, object], *, instruction_pointer: int):
    data = thaw_value(raw_effect)
    if data != effect_spec():
        raise GameRuleError("Malformed Zoyowa's Justice instruction")
    if item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True:
        raise GameRuleError("Zoyowa's Justice requires its resolving spell")
    if len(item.targets) != 1 or not isinstance(item.targets[0], str):
        return None
    target_ref = item.targets[0]
    card = next(
        (c for c in host.state.cards.values() if c.ref == target_ref and c.zone == "battlefield" and not c.phased_out),
        None,
    )
    if card is None:
        return None
    eff_data = host._effective_card_data(card)
    types = host._type_parts(str(eff_data.get("type_line") or ""))[0]
    mv = _card_mv(host, card)
    if not ({"artifact", "creature"} & types) or mv < 1:
        return None
    owner = card.owner

    # Step 1: move target into owner's library and shuffle deterministically.
    from ..zone_transitions import ZoneTransitionOwner

    ZoneTransitionOwner(host).move_cards_simultaneously(
        [(card.object_id, "library")],
        reason="Zoyowa's Justice",
    )
    lib = host.state.players[owner].zones["library"]
    seed = f"{item.ref}:{card.ref}:{host.state.turn_sequence}:{host.state.priority_epoch}"
    host.state.players[owner].zones["library"] = _deterministic_shuffle(list(lib), seed_tag=seed)

    # Step 2: return canonical discover effect for owner with amount = mv (CR 701.55a).
    return {
        "op": DISCOVER_OPERATION,
        "schema_version": 1,
        "player": owner,
        "amount": mv,
    }

"""Return target creature card from your graveyard to your hand, drawing if it matches a subtype."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Any

from ..creature_subtypes import canonical_creature_subtype
from ..replacement.immutable import FrozenMap, thaw_value
from ..semantic_runtime.intents import ReturnGraveyardCardToOwnerHandIntent
from .committed_quantity_followups import CommittedQuantityFollowup

FIELD = "graveyard_return_subtype_draw"
VERSION = 115
TEMPLATE = "fixed-graveyard-return-subtype-draw-v1"
MECHANIC = "return-to-owner-hand"
OWN_CREATURE_TARGET = {
    "zones": ["graveyard"],
    "categories": ["card"],
    "types_any": ["creature"],
    "owner_relation": "you",
    "count": 1,
}
DEPENDENCIES = (
    "card.return.own_graveyard_to_owner_hand",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
    "zone.draw.library_to_hand",
)
_RUNTIME_FIELDS = frozenset({"_runtime_source", "_replacement_selections", "reason"})
_PATTERN = re.compile(
    r"Return target creature card from your graveyard to your hand\. "
    r"If it['’]s an? (?P<subtype>[A-Za-z][A-Za-z'-]*) card, draw a card\.",
    re.IGNORECASE,
)


def graveyard_return_subtype_draw_effect(
    subtype: str,
    *,
    card: str = "$target.0",
) -> dict[str, Any]:
    canonical = canonical_creature_subtype(subtype)
    if canonical is None:
        raise ValueError(f"Unsupported graveyard return subtype check: {subtype!r}")
    return {
        "op": "return_graveyard_card_to_owner_hand",
        "card": card,
        FIELD: {
            "schema_version": VERSION,
            "subtype": canonical.casefold(),
        },
    }


def validate_graveyard_return_subtype_draw(
    effect: Mapping[str, Any],
    *,
    materialized: bool = False,
) -> str:
    if (
        not isinstance(effect, Mapping)
        or set(effect) - _RUNTIME_FIELDS != {"op", "card", FIELD}
        or effect.get("op") != "return_graveyard_card_to_owner_hand"
    ):
        raise ValueError("Graveyard return subtype draw descriptor is malformed")
    card = effect.get("card")
    if not materialized and card != "$target.0":
        raise ValueError("Graveyard return subtype draw requires $target.0")
    if materialized and (type(card) is not str or not card or card.startswith("$")):
        raise ValueError("Resolved graveyard return subtype draw requires a bound card")
    marker = effect.get(FIELD)
    if (
        not isinstance(marker, Mapping)
        or set(marker) != {"schema_version", "subtype"}
        or type(marker.get("schema_version")) is not int
        or marker["schema_version"] != VERSION
        or type(marker.get("subtype")) is not str
    ):
        raise ValueError("Graveyard return subtype draw marker is malformed")
    canonical = canonical_creature_subtype(marker["subtype"])
    if canonical is None or canonical.casefold() != marker["subtype"]:
        raise ValueError("Graveyard return subtype draw requires a canonical creature subtype")
    return marker["subtype"]


def graveyard_return_subtype_draw_template(text: str):
    match = _PATTERN.fullmatch(" ".join(text.strip().split()))
    if match is None:
        return None
    canonical = canonical_creature_subtype(match.group("subtype"))
    if canonical is None:
        return None
    return (
        TEMPLATE,
        (graveyard_return_subtype_draw_effect(canonical),),
        dict(OWN_CREATURE_TARGET),
        (MECHANIC, "cr-115-targets", "cr-121-drawing-a-card"),
    )


def graveyard_return_subtype_draw_node_capabilities(
    effects,
    target_schema,
    mechanics,
) -> tuple[str, ...]:
    if (
        len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or not {MECHANIC, "cr-115-targets", "cr-121-drawing-a-card"}.issubset(mechanics)
        or thaw_value(target_schema) != OWN_CREATURE_TARGET
    ):
        return ()
    try:
        validate_graveyard_return_subtype_draw(effects[0])
    except (TypeError, ValueError):
        return ()
    return DEPENDENCIES


@dataclass(frozen=True, slots=True)
class ReturnGraveyardCardSubtypeDrawIntent(ReturnGraveyardCardToOwnerHandIntent):
    draw_if_subtype: str = ""

    def __post_init__(self) -> None:
        ReturnGraveyardCardToOwnerHandIntent.__post_init__(self)
        canonical = canonical_creature_subtype(self.draw_if_subtype)
        if canonical is None or canonical.casefold() != self.draw_if_subtype:
            raise ValueError("Graveyard return subtype draw requires a canonical subtype")


def commit_graveyard_return_subtype_draw(
    sink: Any,
    intent: ReturnGraveyardCardSubtypeDrawIntent,
) -> CommittedQuantityFollowup | None:
    from .. import return_to_hand

    card = sink._resolve_object(intent.actor, intent.object_ref, zones={"graveyard"})
    # Inspect the card's subtype while it is still public in the graveyard (CR 608.2h).
    effective = sink._effective_card_data(card)
    _, subtypes, _ = sink._type_parts(str(effective.get("type_line") or ""))
    matches = intent.draw_if_subtype in subtypes
    result = return_to_hand.return_graveyard_card_to_owner_hand(
        sink,
        intent.object_ref,
        actor=intent.actor,
        reason=intent.reason,
        replacement_selections=intent.replacement_selections,
        target_snapshot=intent.target_snapshot,
        scope=intent.scope,
    )
    if result is None:
        return None
    if not matches:
        return CommittedQuantityFollowup(())
    return CommittedQuantityFollowup((FrozenMap({
        "op": "draw",
        "player": intent.actor,
        "count": 1,
        "private": True,
    }),))

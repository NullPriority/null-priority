"""Isolated Haunt keyword owner (CR 702.55a, 702.55b, 702.55c).

CR 702.55a: Haunt is a triggered ability. "Haunt" on a permanent means "When
this permanent is put into a graveyard from the battlefield, exile it haunting
target creature." "Haunt" on an instant or sorcery spell means "When this spell
is put into a graveyard during its resolution, exile it haunting target
creature."
CR 702.55b: Cards in exile as the result of a haunt ability "haunt" the
creature targeted by that ability. The phrase "creature it haunts" refers to
the object targeted by the haunt ability, regardless of whether or not that
object is still a creature.
CR 702.55c: Triggered abilities of cards with haunt that refer to the haunted
creature can trigger in the exile zone.
"""

from __future__ import annotations

from dataclasses import dataclass
import re

from ..continuous_effect_model import ContinuousObjectIdentity

HAUNT_MECHANIC = "haunt"
HAUNT_HANDLER_ID = "trigger.keyword.haunt.v1"

_HAUNT_LINE = re.compile(r"Haunt\.?", re.IGNORECASE)
_PERMANENT_TYPES = frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})
_SPELL_TYPES = frozenset({"instant", "sorcery"})


@dataclass(frozen=True, slots=True)
class HauntLink:
    """Link from an exiled haunting card to its haunted target object (CR 702.55b)."""

    haunting_card: ContinuousObjectIdentity
    haunted_target: ContinuousObjectIdentity

    def matches_haunting_card(self, card) -> bool:
        return (
            card is not None
            and card.zone == "exile"
            and card.object_id == self.haunting_card.object_id
            and card.logical_object_id == self.haunting_card.logical_object_id
        )


def parse_haunt_line(material_line: str) -> bool:
    """Return ``True`` iff ``material_line`` is the standalone ``Haunt`` keyword."""
    return _HAUNT_LINE.fullmatch(" ".join(material_line.strip().split())) is not None


def haunt_trigger_kind(type_line: str) -> str | None:
    """Classify the CR 702.55a haunt trigger form from a card's type line.

    Returns ``"permanent_dies"`` for permanents, ``"spell_resolution_to_graveyard"``
    for instants/sorceries, or ``None`` if unrecognized.
    """
    tokens = {tok.casefold() for tok in type_line.replace("—", " ").split()}
    if tokens & _PERMANENT_TYPES:
        return "permanent_dies"
    if tokens & _SPELL_TYPES:
        return "spell_resolution_to_graveyard"
    return None


def create_haunt_link(state, haunting_object_id: str, target_object_id: str) -> HauntLink | None:
    """Validate and construct a CR 702.55b haunt link after exile.

    Requires the haunting card to currently be in exile and the haunted target
    to be a live battlefield object whose current identity is sealed.
    """
    haunting = state.cards.get(haunting_object_id)
    target = state.cards.get(target_object_id)
    if haunting is None or target is None:
        return None
    if haunting.zone != "exile" or target.zone != "battlefield":
        return None
    return HauntLink(
        haunting_card=ContinuousObjectIdentity(haunting.object_id, haunting.logical_object_id),
        haunted_target=ContinuousObjectIdentity(target.object_id, target.logical_object_id),
    )


def haunted_object(state, link: HauntLink, *, host=None, require_still_creature: bool = False):
    """Resolve "the creature it haunts" for ``link`` (CR 702.55b).

    By CR 702.55b, the phrase refers to the targeted object regardless of
    whether it is still a creature (``require_still_creature`` defaults to
    ``False``). Returns ``None`` if the haunting card is no longer that exiled
    incarnation or the target object has changed zone/incarnation.
    """
    haunting = state.cards.get(link.haunting_card.object_id)
    if not link.matches_haunting_card(haunting):
        return None
    target = state.cards.get(link.haunted_target.object_id)
    if (
        target is None
        or target.zone != "battlefield"
        or target.logical_object_id != link.haunted_target.logical_object_id
    ):
        return None
    if require_still_creature:
        if host is None:
            raise ValueError("host is required when require_still_creature=True")
        type_line = str(host._effective_card_data(target).get("type_line") or "")
        tokens = {tok.casefold() for tok in type_line.replace("—", " ").split()}
        if "creature" not in tokens:
            return None
    return target


def can_haunt_trigger_from_exile(state, link: HauntLink, triggering_object_id: str) -> bool:
    """Return ``True`` when the exiled haunting card may trigger for ``triggering_object_id`` (CR 702.55c)."""
    target = haunted_object(state, link)
    return target is not None and target.object_id == triggering_object_id


__all__ = [
    "HAUNT_HANDLER_ID",
    "HAUNT_MECHANIC",
    "HauntLink",
    "can_haunt_trigger_from_exile",
    "create_haunt_link",
    "haunt_trigger_kind",
    "haunted_object",
    "parse_haunt_line",
]

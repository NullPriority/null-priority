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

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import re
from typing import Any

from ..continuous_effect_model import ContinuousObjectIdentity
from .keyword_meta import (
    GrantedKeywordVariableSpec,
    reevaluate_granted_keyword_instance,
)

HAUNT_MECHANIC = "haunt"
HAUNT_HANDLER_ID = "trigger.keyword.haunt.v1"
HAUNT_CAPABILITY = "trigger.keyword.haunt"
HAUNT_LINK_FIELD = "haunt_link"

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

    def to_dict(self) -> dict[str, object]:
        return {
            "haunting_object_id": self.haunting_card.object_id,
            "haunting_logical_object_id": self.haunting_card.logical_object_id,
            "haunted_object_id": self.haunted_target.object_id,
            "haunted_logical_object_id": self.haunted_target.logical_object_id,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> HauntLink:
        return cls(
            haunting_card=ContinuousObjectIdentity(
                str(raw["haunting_object_id"]),
                str(raw["haunting_logical_object_id"]),
            ),
            haunted_target=ContinuousObjectIdentity(
                str(raw["haunted_object_id"]),
                str(raw["haunted_logical_object_id"]),
            ),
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


def _is_creature_permanent(host, card) -> bool:
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    type_line = str(host._effective_card_data(card).get("type_line") or "")
    tokens = {tok.casefold() for tok in type_line.replace("—", " ").split()}
    return "creature" in tokens


def haunt_legal_target_ids(host) -> tuple[str, ...]:
    """Return object IDs of live, unphased creatures on the battlefield (CR 702.55a)."""
    return tuple(
        card.object_id
        for card in host.state.cards.values()
        if _is_creature_permanent(host, card)
    )


def current_haunt_link(state, haunting_card) -> HauntLink | None:
    """Return the persisted CR 702.55b ``HauntLink`` for an exiled card, if still valid."""
    if haunting_card is None or haunting_card.zone != "exile":
        return None
    raw = haunting_card.annotations.get(HAUNT_LINK_FIELD)
    if not isinstance(raw, Mapping):
        return None
    try:
        link = HauntLink.from_dict(raw)
    except (KeyError, TypeError, ValueError):
        return None
    if not link.matches_haunting_card(haunting_card):
        return None
    return link


def resolve_haunt_trigger(
    host,
    haunting_object_id: str,
    target_object_id: str,
    *,
    from_zone: str = "graveyard",
    reason: str = "haunt",
) -> HauntLink | None:
    """Exile ``haunting_object_id`` haunting ``target_object_id`` atomically (CR 702.55a, 702.55b).

    Validates that the source is in ``from_zone`` (default ``"graveyard"``) and
    that the target is currently a live, unphased creature on the battlefield.
    Commits the move to exile and persists ``HAUNT_LINK_FIELD`` on the new
    exiled incarnation inside ``host.transaction()``. Returns ``None`` with zero
    state mutation if preconditions fail.
    """
    state = host.state
    haunting = state.cards.get(haunting_object_id)
    target = state.cards.get(target_object_id)
    if haunting is None or haunting.zone != from_zone or not _is_creature_permanent(host, target):
        return None
    with host.transaction():
        host.move_card(haunting.object_id, "exile", reason=reason, semantic_events=True)
        exiled = state.cards.get(haunting_object_id)
        link = create_haunt_link(state, haunting_object_id, target_object_id)
        if exiled is None or link is None:
            return None
        exiled.annotations[HAUNT_LINK_FIELD] = link.to_dict()
        return link


def dispatch_haunt_event(
    host,
    *,
    event_kind: str,
    source_object_id: str,
    target_object_id: str | None,
    from_zone: str = "graveyard",
    reason: str = "haunt",
) -> HauntLink | None:
    """Dispatch a CR 702.55a haunt trigger only when ``event_kind`` matches card type."""
    if target_object_id is None:
        return None
    source = host.state.cards.get(source_object_id)
    if source is None:
        return None
    type_line = str(host._effective_card_data(source).get("type_line") or "")
    if haunt_trigger_kind(type_line) != event_kind:
        return None
    return resolve_haunt_trigger(
        host,
        source_object_id,
        target_object_id,
        from_zone=from_zone,
        reason=reason,
    )


def can_exiled_card_haunt_trigger(state, haunting_object_id: str, triggering_object_id: str) -> bool:
    """Check whether an exiled card's persisted haunt link can trigger for ``triggering_object_id`` (CR 702.55c)."""
    card = state.cards.get(haunting_object_id)
    link = current_haunt_link(state, card)
    if link is None:
        return False
    return can_haunt_trigger_from_exile(state, link, triggering_object_id)


def haunted_object_variable_spec(
    link: HauntLink,
    *,
    keyword: str,
    grant_id: str,
    evaluator: Callable[[Any, Any], Any],
    formatter: Callable[[Any], str] | None = None,
    require_nonnegative_int: bool = False,
    host=None,
    require_still_creature: bool = False,
) -> GrantedKeywordVariableSpec:
    """Build a CR 702.1b live-evaluated keyword variable bound to ``link``'s haunted object.

    Resolves ``haunted_object(state, link, ...)`` fresh on every evaluation so
    characteristic changes on the haunted target (or loss of the haunt link) are
    reflected immediately without caching.
    """
    if not callable(evaluator):
        raise ValueError("evaluator must be callable")

    def _live_evaluator(state: Any) -> Any:
        target = haunted_object(
            state,
            link,
            host=host,
            require_still_creature=require_still_creature,
        )
        if target is None:
            return None
        return evaluator(target, state)

    return GrantedKeywordVariableSpec(
        keyword=keyword,
        grant_id=grant_id,
        evaluator=_live_evaluator,
        formatter=formatter,
        require_nonnegative_int=require_nonnegative_int,
    )


def reevaluate_haunted_keyword_instance(state: Any, spec: GrantedKeywordVariableSpec) -> str:
    """Render a granted keyword variable bound to a haunted object against live ``state`` (CR 702.1b)."""
    return reevaluate_granted_keyword_instance(spec, state)


__all__ = [
    "HAUNT_CAPABILITY",
    "HAUNT_HANDLER_ID",
    "HAUNT_LINK_FIELD",
    "HAUNT_MECHANIC",
    "HauntLink",
    "can_exiled_card_haunt_trigger",
    "can_haunt_trigger_from_exile",
    "create_haunt_link",
    "current_haunt_link",
    "dispatch_haunt_event",
    "haunt_legal_target_ids",
    "haunt_trigger_kind",
    "haunted_object",
    "haunted_object_variable_spec",
    "parse_haunt_line",
    "reevaluate_haunted_keyword_instance",
    "resolve_haunt_trigger",
]

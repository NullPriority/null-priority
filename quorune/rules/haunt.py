"""Haunt keyword, linked departures and modal results (CR 702.55a–c).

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
HAUNT_EVENT = "permanent.graveyard.self"
HAUNT_TEMPLATE = "permanent-haunt-linked-creature-v1"
HAUNT_MOVE = "permanent_haunt_version"
HAUNT_MODES_TEMPLATE = "haunt-entry-or-linked-death-modes-v1"
HAUNT_MODES_CAPABILITY = "trigger.haunt.entry_or_linked_death_modes"
HAUNT_EFFECT_TEMPLATE = "haunt-entry-or-linked-death-effect-v1"
HAUNT_DEPARTURE = "haunted_permanent_departure"
EXILE_LINK_COVERAGE = "identity_pinned_exiled_haunt_link"
HAUNT_DEPENDENCIES = (
    HAUNT_CAPABILITY, "card.exile.public_graveyard", "target.revalidate_resolution",
    "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
    "zone.change.destination_replacement", "zone.composition.destination_result",
)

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


def haunt_target_schema():
    from ..compiler.direct_target import permanent_target_schema

    return permanent_target_schema(types_any=("creature",))


def haunt_effect():
    return {"op": "move_if_in_zone", HAUNT_MOVE: 1, "card": "$target.0"}


def haunted_departure_condition():
    return {"field": HAUNT_DEPARTURE, "op": "eq", "value": True}


def haunt_modes():
    from ..object_predicate import ObjectQuerySpec

    def branch(delta, **scope):
        query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), **scope)
        return {
            "groups": [], "mechanics": ["cr-611-continuous-effects"],
            "effects": [{"op": "modify_all_matching_permanents_until_end_of_turn",
                         "predicate": query.to_dict(), "power": delta, "toughness": delta}],
        }

    return {"mode_count": 1, "min_modes": 1, "max_modes": 1, "modes": {
        "mode_1": branch(1, controller="$controller"),
        "mode_2": branch(-1, excluded_controllers=("$controller",)),
    }}


def haunt_mode_dependencies():
    from .modal_node_capabilities import modal_schema_runtime_dependencies

    return tuple(sorted({
        HAUNT_MODES_CAPABILITY, "trigger.effect.fixed_event", "trigger.event.normalized_zone_change",
        "trigger.placement.apnap", *modal_schema_runtime_dependencies(haunt_modes()),
    }))


def haunt_node_capabilities(effects, target_schema):
    from ..replacement.immutable import immutable_fingerprint

    if (len(effects) == 1 and type(effects[0].get(HAUNT_MOVE)) is int
            and effects[0] == haunt_effect()
            and immutable_fingerprint(target_schema) == immutable_fingerprint(haunt_target_schema())):
        return HAUNT_DEPENDENCIES
    return ()


def haunt_program_dependencies(program):
    """Recover authority from each executable descriptor even if declarations are stripped."""
    template = program.provenance.get("template_id")
    condition = program.event_condition
    keyword = (HAUNT_CAPABILITY in program.capability_dependencies or template == HAUNT_TEMPLATE
               or any(HAUNT_MOVE in effect for effect in program.effects))
    linked_effect = template == HAUNT_EFFECT_TEMPLATE
    modal = (HAUNT_MODES_CAPABILITY in program.capability_dependencies or template == HAUNT_MODES_TEMPLATE
             or (not linked_effect and (
                 EXILE_LINK_COVERAGE in program.coverage
                 or isinstance(condition, Mapping) and condition.get("field") == HAUNT_DEPARTURE
             )))
    if not keyword and not modal and not linked_effect:
        return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import immutable_fingerprint

    current = CURRENT_ABILITY_FRAGMENT_COVERAGE in program.coverage
    if (sum((bool(keyword), bool(modal), bool(linked_effect))) != 1
            or not program.ability_id.startswith("trigger:") or program.handlers
            or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError("Haunt requires a single triggered ability with its original occurrence")
    if keyword:
        required = haunt_node_capabilities(program.effects, program.target_schema)
        if (not required or not current or condition is not None or template != HAUNT_TEMPLATE
                or (program.event, program.active_zone) != (HAUNT_EVENT, "battlefield")):
            raise ValueError("Haunt requires the departing permanent and one creature target")
        return required
    entry = program.active_zone == "battlefield"
    if linked_effect:
        if (not program.effects or program.active_zone not in {"battlefield", "exile"}
                or program.event != ("permanent.enter.self" if entry else "permanent.graveyard")
                or current != entry or (EXILE_LINK_COVERAGE in program.coverage) == entry
                or immutable_fingerprint(condition) != immutable_fingerprint(None if entry else haunted_departure_condition())):
            raise ValueError("Haunt effect requires self entry or the exact linked departure and a closed effect")
        from .capabilities import capability_dependencies_for_node

        leaf_deps = capability_dependencies_for_node(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
        if not leaf_deps:
            raise ValueError("Haunt effect requires closed capability dependencies")
        return tuple(sorted({
            *leaf_deps,
            "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }))
    if (program.effects or template != HAUNT_MODES_TEMPLATE or program.active_zone not in {"battlefield", "exile"}
            or program.event != ("permanent.enter.self" if entry else "permanent.graveyard")
            or current != entry or (EXILE_LINK_COVERAGE in program.coverage) == entry
            or immutable_fingerprint(condition) != immutable_fingerprint(None if entry else haunted_departure_condition())
            or immutable_fingerprint(program.target_schema) != immutable_fingerprint(haunt_modes())):
        raise ValueError("Haunt modes require self entry or the exact linked departure and both printed branches")
    return haunt_mode_dependencies()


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
    return _link_on_exiled_card(haunting_card)


def _link_on_exiled_card(haunting_card):
    if haunting_card is None or haunting_card.zone != "exile":
        return None
    raw = haunting_card.annotations.get(HAUNT_LINK_FIELD)
    if not isinstance(raw, Mapping):
        return None
    try:
        link = HauntLink.from_dict(raw)
    except (KeyError, TypeError, ValueError):
        return None
    if raw != link.to_dict() or not link.matches_haunting_card(haunting_card):
        return None
    return link


def haunted_departure_holds(source, context) -> bool:
    """Use both pre-event incarnations. The target has already left the battlefield."""
    link = _link_on_exiled_card(source)
    if link is None or source.face_down:
        return False
    return (
        (context.get("from"), context.get("to")) == ("battlefield", "graveyard")
        and context.get("card_object_identity") == link.haunted_target.logical_object_id
    )


def _persist_link(state, exiled, target):
    link = create_haunt_link(state, exiled.object_id, target.object_id)
    if link is not None:
        exiled.annotations[HAUNT_LINK_FIELD] = link.to_dict()
    return link


def _resolving_haunt(host, effect, actor):
    from ..selection.target_query import target_identity_matches_snapshot
    from .death_battlefield_return import DEATH_BATTLEFIELD_ARRIVALS, decode_death_battlefield_arrivals
    from .scope_store_common import resolving_stack_item

    if (set(effect) - {"op", HAUNT_MOVE, "card", "_runtime_source", "_replacement_selections"}
            or effect.get("op") != "move_if_in_zone" or type(effect.get(HAUNT_MOVE)) is not int
            or effect[HAUNT_MOVE] != 1 or not isinstance(effect.get("_replacement_selections", ()), (tuple, list))):
        raise ValueError("Invalid Haunt exile instruction")
    _, item = resolving_stack_item(host, effect)
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor or item.context.get("currently_resolving") is not True
            or item.context.get("event") != "permanent.graveyard"
            or (item.context.get("from"), item.context.get("to")) != ("battlefield", "graveyard")
            or item.context.get("targets_revalidated") is not True or len(item.targets) != 1
            or item.targets[0] != effect.get("card")):
        raise ValueError("Haunt requires its resolving death trigger and original target")
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or haunt_program_dependencies(program) != HAUNT_DEPENDENCIES):
        raise ValueError("Haunt requires the registered permanent death ability")
    target_ref, = item.targets
    snapshot = item.context.get("target_snapshots", {}).get(target_ref)
    if not isinstance(snapshot, Mapping) or "zone_change_counter" not in snapshot:
        raise ValueError("Haunt lost the announced creature incarnation")
    arrivals = decode_death_battlefield_arrivals(item.context[DEATH_BATTLEFIELD_ARRIVALS])
    if item.context.get("composition") is None and any(
        row.object_id != item.source_object_id or row.reference != item.context.get("card")
        or row.zone_change_counter != item.context.get("card_zone_change_counter")
        for row in arrivals
    ):
        raise ValueError("Haunt arrivals do not match the original permanent")
    if not target_identity_matches_snapshot(host, target_ref, snapshot):
        return None, ()
    target = host.state.cards.get(snapshot["object_id"])
    if not _is_creature_permanent(host, target):
        return None, ()
    return target, tuple(row for row in arrivals if row.matches(host.state.cards.get(row.object_id)))


def apply_haunt_move(host, effect, *, actor, reason):
    """Move the original physical arrivals and link only cards that reached exile."""
    from ..errors import GameRuleError
    from ..zone_transitions import ZoneTransitionOwner

    try:
        target, arrivals = _resolving_haunt(host, effect, actor)
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    if not arrivals:
        return ()
    target_identity = target.logical_object_id
    expected = {row.object_id: row.zone_change_counter + 1 for row in arrivals}
    with host.transaction():
        moved = ZoneTransitionOwner(host).move_cards_simultaneously(
            tuple((oid, "exile") for oid in expected), reason=reason,
            replacement_selections=tuple(effect.get("_replacement_selections", ())),
            exiling_controllers={oid: actor for oid in expected},
        )
        target = host.state.cards.get(target.object_id)
        if target is None or target.logical_object_id != target_identity:
            return ()
        links = []
        for card in moved:
            if card.zone != "exile" or card.zone_change_counter != expected.get(card.object_id):
                continue
            if link := _persist_link(host.state, card, target):
                links.append(link)
        return tuple(links)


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
        return _persist_link(state, exiled, target) if exiled is not None else None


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

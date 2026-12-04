"""A public grouped hand choice tied to two exact zone incarnations."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_effect_model import ContinuousObjectIdentity
from ..linked_ability_exile_model import LINKED_ABILITY_EXILE_CAPABILITY, OPPOSING_HAND_CREATURE_EXILE_PAIR
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


OPERATION = "opposing_hand_creatures_until_source_departure"
CAPABILITY = "hand.reveal.opponent_creatures_linked_exile"
TEMPLATE = "entry-opposing-hand-creatures-linked-exile-v1"
DEPENDENCIES = (
    CAPABILITY, LINKED_ABILITY_EXILE_CAPABILITY, "trigger.effect.fixed_event", "trigger.placement.apnap",
    "trigger.event.normalized_zone_change", "zone.change.destination_replacement",
    "zone.exile_until_source_departure.fixed",
)


def opposing_hand_exile_effect(player="$controller"):
    return {"op": OPERATION, "player": player}


def opposing_hand_exile_program_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(
        value.get("op") == OPERATION for value in nested_effects((program.effects, program.handlers))
    ):
        return ()
    if ((program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.target_schema is not None or program.cost_schema is not None or program.event_condition is not None
            or program.handlers or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or tuple(map(FrozenMap, program.effects)) != (FrozenMap(opposing_hand_exile_effect()),)):
        raise ValueError("Hand exile requires its exact original untargeted entry trigger")
    return DEPENDENCIES


def opposing_hand_inspection_owners(host, item, actor, effect):
    """Allow the original entry handler to inspect only its opponents' hands."""
    if effect.get("op") != OPERATION:
        return ()
    from ..errors import GameRuleError

    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    fields = set(effect) - {"source", "candidates", "stack_label"}
    if (FrozenMap({key: effect[key] for key in fields}) != FrozenMap(opposing_hand_exile_effect(actor))
            or item is None or item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True
            or actor != item.controller or program is None or not host.semantic_program_is_current_trusted(program)
            or CAPABILITY not in program.capability_dependencies
            or not set(opposing_hand_exile_program_dependencies(program)) <= set(program.capability_dependencies)):
        raise GameRuleError("Only the original trusted entry can inspect opposing hands")
    return tuple(seat for seat in host.active_seats if seat != actor)


def retained_hand_group(rows):
    return tuple((row.owner, row.ref, row.object_id, row.logical_object_id) for row in rows)


def validate_opposing_hand_exile_receipt(receipt, *, actor, refs):
    if (not isinstance(receipt, Mapping) or set(receipt) != {"stack", "source", "members"}
            or type(receipt["stack"]) is not str or not receipt["stack"]):
        raise ValueError("Hand exile lost its original resolving identity")
    source = ContinuousObjectIdentity.from_dict(receipt["source"])
    members = receipt["members"]
    if (not isinstance(members, (tuple, list)) or len(members) != len(refs)
            or any(not isinstance(row, (list, tuple)) or len(row) != 4
                   or any(type(value) is not str or not value for value in row) for row in members)
            or tuple(row[1] for row in members) != tuple(refs)
            or len({row[0] for row in members}) != len(members) or any(row[0] == actor for row in members)
            or len({row[2] for row in members}) != len(members)
            or len({row[3] for row in members}) != len(members)):
        raise ValueError("Hand exile needs one original creature card per selected opponent")
    return source


def validate_opposing_hand_exile_commit(host, intent, cards):
    from ..conditional_exile_model import conditional_source_remains
    from ..errors import GameRuleError

    receipt = intent.receipt
    source = validate_opposing_hand_exile_receipt(receipt, actor=intent.actor, refs=intent.object_refs)
    item = host.state.stack[-1] if host.state.stack else None
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (item is None or item.ref != receipt["stack"] or item.kind != "triggered_ability"
            or item.controller != intent.actor or item.source_object_id != source.object_id
            or item.context.get("source_logical_object_id") != source.logical_object_id
            or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not set(opposing_hand_exile_program_dependencies(program)) <= set(program.capability_dependencies)
            or CAPABILITY not in program.capability_dependencies):
        raise GameRuleError("Hand exile requires its original trusted resolving entry")
    if not conditional_source_remains(source, host.state.cards):
        return None
    for card, expected in zip(cards, receipt["members"], strict=True):
        if (card.owner, card.ref, card.object_id, card.logical_object_id) != tuple(expected):
            raise GameRuleError("A selected hand card changed its revealed incarnation")
        if (card.owner not in host.active_seats or not card.is_card_object or card.face_down
                or "creature" not in host._type_parts(host._effective_card_data(card)["type_line"])[0]
                or not set(host.seats) <= set(card.known_to)):
            raise GameRuleError("A selected hand card is no longer a public opposing creature")
    return source


def retain_opposing_hand_exile(host, *, source, stack_ref, moved, before):
    from ..conditional_exile_model import (
        ConditionalExileBinding, OWNER_HAND_RETURN_VERSION, conditional_source_remains,
    )
    from ..conditional_exile_return import return_after_source_departures
    from ..linked_ability_exile_state import record_linked_ability_exile
    from ..linked_exile_return_model import ExiledObjectIdentity
    from ..zone_transitions import ZoneTransitionOwner

    arrived = tuple(ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id)
                    for card in moved if card.zone == "exile" and card.is_card_object
                    and card.object_id in before and card.logical_object_id != before[card.object_id])
    if arrived:
        binding = ConditionalExileBinding(f"{stack_ref}:{OPPOSING_HAND_CREATURE_EXILE_PAIR}", source, arrived,
                                         schema_version=OWNER_HAND_RETURN_VERSION)
        if conditional_source_remains(source, host.state.cards):
            record_linked_ability_exile(host, source=source, ability_pair=OPPOSING_HAND_CREATURE_EXILE_PAIR,
                                       objects=arrived)
            ZoneTransitionOwner(host).remember_conditional_exile(binding)
        else:
            return_after_source_departures(host, (binding,), (source,))
    return tuple(card.ref for card in moved)

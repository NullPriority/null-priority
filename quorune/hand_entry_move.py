from __future__ import annotations

"""Revalidate one privately chosen incarnation through the existing zone port."""

from dataclasses import replace

from .characteristic_query_boundary_model import private_hand_entry_front_faces_enabled
from .errors import GameRuleError
from .hand_entry_queries import (
    ATTACKING_CREATURE_COUNT_HAND_KIND,
    CAST_X_PERMANENT_HAND_KIND,
    LAND_COUNT_PERMANENT_HAND_KIND,
    decode_hand_entry_queries,
    hand_entry_matches,
    uses_distinct_land_entry,
)
from .object_query import object_query_result
from .rules.hand_entry_followup import HAND_ENTRY_FOLLOWUP_FIELDS, decode_hand_entry_followup
from typing import Any, Mapping


def private_hand_entry_characteristics(host, card):
    if private_hand_entry_front_faces_enabled(getattr(host.state, "characteristic_query_boundary_version", None)):
        record = host.card_record(card)
        if record is not None and record.layout in {"modal_dfc", "transform"} and record.faces:
            card = replace(card, active_face=record.faces[0]["name"])
    return host._effective_card_data(card)


def resolve_selected_hand_entry_card(host, effect: Mapping[str, Any], *, actor: str):
    required = {'op', 'card', 'from', 'destination', 'controller', 'tapped',
        'expected_object_identity', 'hand_entry_query'}
    optional = {'_aura_target_ref', '_replacement_selections', '_runtime_source', *HAND_ENTRY_FOLLOWUP_FIELDS}
    if (
        not required <= set(effect) or set(effect) - (required | optional)
        or effect['op'] != 'move' or effect['from'] != 'hand'
        or effect['destination'] != 'battlefield' or effect['controller'] != actor
        or type(effect['tapped']) is not bool
        or not isinstance(effect['expected_object_identity'], str)
        or not effect['expected_object_identity']
        or not isinstance(effect['card'], str) or not effect['card']
    ):
        raise GameRuleError('Selected hand entry has an invalid committed move')
    card = host._resolve_object(actor, effect['card'], zones={'hand'}, owned_only=True)
    if card.logical_object_id != effect['expected_object_identity']:
        raise GameRuleError('The selected hand card changed logical identity')
    try:
        decode_hand_entry_followup(effect)
        descriptor = effect['hand_entry_query']
        if uses_distinct_land_entry(descriptor) and (
            effect["tapped"] or HAND_ENTRY_FOLLOWUP_FIELDS.intersection(effect)
        ):
            raise ValueError("Conditional entry counters cannot carry a second private hand result")
        bounded = isinstance(descriptor, Mapping) and descriptor.get("kind") in {
            LAND_COUNT_PERMANENT_HAND_KIND,
            ATTACKING_CREATURE_COUNT_HAND_KIND,
            CAST_X_PERMANENT_HAND_KIND,
        }
        queries = decode_hand_entry_queries(descriptor, resolved=bounded)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    effective = private_hand_entry_characteristics(host, card)
    row = object_query_result(card, effective,
        type_parts=host._type_parts(str(effective.get('type_line') or '')),
        known_to_actor=True, attached_to_ref=None)
    if not hand_entry_matches(row, queries, descriptor=descriptor if bounded else None):
        raise GameRuleError('The selected hand card no longer matches its predicate')
    return card


def distinct_land_hand_entry_intent(host, card, effect, *, actor, reason):
    """Attach prospective type checks to the original selected card before replacement processing."""
    from .entry_counter_model import EffectEntryCounter
    from .rules.distinct_public_names import distinct_public_name_count
    from .rules.hand_entry_followup import distinct_land_entry_runtime_dependencies
    from .semantic_runtime.zone_move_intent import ZoneMoveIntent

    resolving = [item for item in host.state.stack if item.context.get("currently_resolving") is True]
    if len(resolving) != 1:
        raise GameRuleError("Conditional hand entry requires a resolving activation")
    item = resolving[0]
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.controller != actor or item.kind not in {"activated_ability", "activated_ability_copy"}
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not distinct_land_entry_runtime_dependencies(program)
            or not uses_distinct_land_entry(effect.get("hand_entry_query"))
            or card.logical_object_id != effect.get("expected_object_identity")):
        raise GameRuleError("Conditional hand entry lost its original activation or selected card")

    lands = []
    for oid in host.state.players[actor].zones["battlefield"]:
        permanent = host.state.cards[oid]
        if permanent.controller == actor and not permanent.phased_out:
            row = host._public_object_query_result(permanent)
            if "land" in row.types:
                lands.append(row.public_rules_names)
    amount = distinct_public_name_count(lands)
    counters = tuple(
        EffectEntryCounter(counter, amount, actor, item.ref, "614.1c", required_entry_type=kind, additional=True)
        for kind, counter in (("creature", "+1/+1"), ("spacecraft", "charge"))
    ) if amount else ()
    return ZoneMoveIntent(
        actor=actor, object_ref=card.ref, expected_zones=("hand",), destination="battlefield",
        reason=reason, owned_only=True, new_controller=actor, tapped_policy="untapped",
        expected_zone_change_counter=card.zone_change_counter, effect_entry_counters=counters,
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )

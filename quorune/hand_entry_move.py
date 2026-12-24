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

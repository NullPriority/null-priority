from __future__ import annotations

"""Read current public battlefield membership for an applied instruction."""

from dataclasses import replace
from .live_battlefield_quantity_model import (
    FEWER_CREATURES_VERSION,
    MORE_LANDS_VERSION,
    CONTROLLED_NONTOKEN_ENTRANTS_VERSION, HALF_CONTROLLED_SUBTYPE_COUNT_VERSION,
    LiveBattlefieldQuantitySpec, OWNED_OPPONENT_BATTLEFIELD_COUNT_VERSION,
)
from .native_rules import native
from .object_predicate import ObjectQuerySpec
from .object_query import (
    ObjectQueryResult, _native_query_plan, object_matches_query, object_query_result,
    standard_object_matchers_active,
)

_STANDARD_MORE_LANDS = native.players_with_more_lands
_STANDARD_FEWER_CREATURES = native.opponents_with_fewer_creatures


def current_live_battlefield_count(host, controller: str, spec: LiveBattlefieldQuantitySpec,
                                 *, source_ref: str | None = None) -> int:
    if controller not in host.state.players:
        raise ValueError('Live battlefield count controller is unavailable')
    if spec.schema_version in (FEWER_CREATURES_VERSION, MORE_LANDS_VERSION):
        from .object_query import query_objects

        rows = host.affected_permanent_object_rows(controller)
        is_more = spec.schema_version == MORE_LANDS_VERSION
        compare = native.players_with_more_lands if is_more else native.opponents_with_fewer_creatures
        standard = _STANDARD_MORE_LANDS if is_more else _STANDARD_FEWER_CREATURES
        if (compare is standard and type(rows) in (tuple, list) and len(rows) >= 8
                and type(spec.query) is ObjectQuerySpec
                and standard_object_matchers_active()):
            active_seats = tuple(seat for seat, p in host.state.players.items() if p.in_game)
            try:
                count = native.public_seat_count_compare(
                    rows, ObjectQueryResult, _native_query_plan(spec.query),
                    controller, active_seats, 1 if is_more else 0,
                )
            except (TypeError, ValueError, UnicodeError, OverflowError):
                count = None
            if count is not None:
                return count
        return compare(
            controller, [(seat, p.in_game) for seat, p in host.state.players.items()],
            [row.controller for row in query_objects(rows, spec.query) if not row.phased_out],
        )
    if spec.schema_version == OWNED_OPPONENT_BATTLEFIELD_COUNT_VERSION:
        opponents = {seat for seat, player in host.state.players.items() if seat != controller and player.in_game}
        return sum(
            card.zone == "battlefield" and not card.phased_out and card.owner == controller
            and card.controller in opponents for card in host.state.cards.values()
        )
    if spec.exclude_source and (type(source_ref) is not str or not source_ref):
        raise ValueError('Source-excluding live count requires its physical source reference')
    query = replace(spec.query,
        controller=controller if spec.controller_relation == 'source_controller' else None,
        excluded_controllers=(controller,) if spec.controller_relation == 'source_opponents' else (),
        exclude_ref=source_ref if spec.exclude_source else None)
    numeric = query.numeric_characteristic
    membership = replace(query, numeric_characteristic=None) if numeric is not None else query
    count = 0
    for card in host.state.cards.values():
        if card.zone != 'battlefield' or card.phased_out:
            continue
        if spec.schema_version == 3 and card.attacking != controller:
            continue
        if spec.schema_version in (2, CONTROLLED_NONTOKEN_ENTRANTS_VERSION):
            if card.controller != controller:
                continue
            row = host._public_object_query_result(card, _maximum_layer=None)
            if numeric is not None:
                statistic = row.effective_power if numeric.characteristic.value == 'power' else row.effective_toughness
                if statistic is None and object_matches_query(row, membership):
                    raise ValueError('A counted creature has unavailable effective characteristics')
        else:
            data = host._effective_card_data(card)
            row = object_query_result(card, data, type_parts=host._type_parts(str(data.get('type_line') or '')),
                known_to_actor=True, attached_to_ref=None)
        count += object_matches_query(row, query)
    if spec.schema_version == HALF_CONTROLLED_SUBTYPE_COUNT_VERSION:
        return native.half_battlefield_count_rounded_down(count)
    return count


def current_live_attacking_shared_type_count(host, controller: str, spec: LiveBattlefieldQuantitySpec,
                                            *, source_ref: str) -> int:
    """Count each other current attacking creature once when any type overlaps."""
    from .continuous_effect_model import ContinuousObjectIdentity
    from .object_query import query_objects
    from .shared_creature_type_model import (
        SharedCreatureTypeObject, canonical_creature_types, shared_creature_type_count,
    )

    rows = host.affected_permanent_object_rows(controller)
    subject = next((row for row in rows if row.ref == source_ref and row.zone == "battlefield"
                    and not row.phased_out), None)
    if subject is None:
        return 0
    recipient = ContinuousObjectIdentity(subject.object_id, subject.logical_object_id)
    members = tuple(
        SharedCreatureTypeObject(
            ContinuousObjectIdentity(row.object_id, row.logical_object_id),
            canonical_creature_types(row.subtypes),
        )
        for row in query_objects(rows, spec.query)
    )
    return shared_creature_type_count(members, recipient=recipient, creature_types=subject.subtypes)

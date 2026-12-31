from __future__ import annotations

"""Current public characteristic aggregates for resolution and cost values."""

from collections.abc import Sequence
from dataclasses import replace
from .characteristic_query_boundary_model import public_zone_front_faces_enabled
from .continuous_effect_model import Layer, ContinuousObjectIdentity
from .object_predicate import ObjectQuerySpec
from .object_query import (
    ObjectQueryResult, _native_query_plan, _validate_native_query_spec,
    object_matches_query, object_query_result,
    query_objects, standard_object_matchers_active,
)
from .native_rules import native as _quorune_rules_native
from .public_characteristic_aggregate_model import (
    CONTROLLED_CREATURES_POWER_QUERY,
    PublicCharacteristicAggregateSpec,
)
from .public_quantity_reductions import public_mana_value
from .replacement.immutable import FrozenMap

_STANDARD_PUBLIC_MANA_VALUE = public_mana_value


def reduce_public_characteristic_values(
    values: Sequence[int | None], reduction: str, *, minimum_value: int | None = None,
) -> int:
    """Apply one aggregate to signed values after membership is sealed."""
    if any(type(value) is not int for value in values):
        raise ValueError("A matched current creature stat is unavailable")
    if reduction == "count_at_least" and type(minimum_value) is int:
        return sum(value >= minimum_value for value in values)
    if reduction == "distinct_count":
        return len(set(values))
    if reduction == "sum":
        return sum(values)
    if reduction == "maximum":
        return max(values, default=0)
    raise ValueError("Public characteristic aggregate reduction is unsupported")


def controlled_creature_power_totals(
    rows: Sequence[ObjectQueryResult], query: ObjectQuerySpec,
) -> tuple[int, int] | None:
    """Return signed total power and count distinct powers for one owned snapshot."""
    if type(rows) in (tuple, list) and type(query) is ObjectQuerySpec and standard_object_matchers_active():
        if query == CONTROLLED_CREATURES_POWER_QUERY:
            totals = _quorune_rules_native.public_power_totals(rows, ObjectQueryResult)
            if totals is not None:
                return totals
        elif len(rows) >= 8:
            validated = _validate_native_query_spec(query)
            if validated is not None:
                need_keywords, need_state, need_counters = validated
                if not need_keywords:
                    try:
                        totals = _quorune_rules_native.public_power_totals(
                            rows, ObjectQueryResult, _native_query_plan(query),
                            FrozenMap if (need_state or need_counters) else None,
                        )
                    except (TypeError, ValueError, UnicodeError, OverflowError):
                        totals = None
                    if totals is not None:
                        return totals
    values = tuple(row.effective_power for row in query_objects(rows, query))
    if any(type(value) is not int for value in values):
        return None
    return sum(values), len(set(values))


def greatest_power_creatures(rows: Sequence[ObjectQueryResult]) -> tuple[ObjectQueryResult, ...]:
    """Return all tied creatures at the highest signed current battlefield power."""
    if type(rows) in (tuple, list) and standard_object_matchers_active():
        positions = _quorune_rules_native.greatest_power_positions(rows, ObjectQueryResult)
        if positions is not None:
            return tuple(rows[index] for index in positions)

    creatures = tuple(row for row in rows if object_matches_query(row, CONTROLLED_CREATURES_POWER_QUERY))
    if not creatures:
        return ()
    maximum = reduce_public_characteristic_values(tuple(row.effective_power for row in creatures), "maximum")
    return tuple(row for row in creatures if row.effective_power == maximum)


def current_creature_power_control(
    rows: Sequence[ObjectQueryResult], controller: str, *, require_all: bool,
) -> bool | None:
    """Compare the controller with the actual ties at the highest signed creature power."""

    try:
        controllers = {row.controller for row in greatest_power_creatures(rows)}
    except ValueError:
        return None
    return controllers == {controller} if require_all else controller in controllers


_BATTLEFIELD_ARTIFACTS = ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",))


def current_greatest_artifact_mana_value_control(state, controller: str, public_object_resolver) -> bool | None:
    """Whether this controller has a member tied at the current battlefield maximum."""
    if public_object_resolver is None:
        return None
    rows: list[ObjectQueryResult] = []
    try:
        for card in state.cards.values():
            if card.zone != "battlefield" or card.phased_out:
                continue
            row = public_object_resolver(card)
            if row is None:
                return None
            rows.append(row)
    except ValueError:
        return None
    if (len(rows) >= 8 and standard_object_matchers_active()
            and public_mana_value is _STANDARD_PUBLIC_MANA_VALUE):
        try:
            positions = _quorune_rules_native.greatest_mana_value_positions(
                rows, ObjectQueryResult, _native_query_plan(_BATTLEFIELD_ARTIFACTS),
            )
        except (TypeError, ValueError, UnicodeError, OverflowError):
            positions = None
        if positions is not None:
            return any(rows[index].controller == controller for index in positions)
    entries = []
    try:
        for row in rows:
            if object_matches_query(row, _BATTLEFIELD_ARTIFACTS):
                entries.append((row.controller, public_mana_value({"mana_value": row.mana_value})))
    except ValueError:
        return None
    maximum = max((value for _, value in entries), default=None)
    return any(seat == controller and value == maximum for seat, value in entries)


def current_public_characteristic_aggregate(host,controller:str,spec:PublicCharacteristicAggregateSpec,
                                            *, excluded_source: ContinuousObjectIdentity | None = None):
    if controller not in host.state.players:
        raise ValueError('Public stat aggregate controller is unavailable')
    if spec.excludes_source != isinstance(excluded_source, ContinuousObjectIdentity):
        raise ValueError("A source-excluding aggregate requires the captured source incarnation")
    graveyard = spec.query.zones == ('graveyard',)
    if graveyard and not public_zone_front_faces_enabled(getattr(host.state, 'characteristic_query_boundary_version', None)):
        raise ValueError('Distinct graveyard mana values require the current public face view')
    query=replace(spec.query,
        controller=controller if not graveyard and spec.controller_relation=='source_controller' else None,
        owner=controller if graveyard else None,
        excluded_controllers=(controller,) if spec.controller_relation=='source_opponents' else ())
    cards = (tuple(host.state.cards.get(oid) for oid in host.state.players[controller].zones['graveyard'])
             if graveyard else host.state.cards.values())
    values=[]
    for card in cards:
        if graveyard:
            if card is None or card.zone != 'graveyard' or card.owner != controller:
                raise ValueError('A public graveyard aggregate member is unavailable')
            if card.object_kind != 'card' or card.face_down:
                continue
        elif card.zone != 'battlefield' or card.phased_out:
            continue
        if (excluded_source is not None and card.object_id == excluded_source.object_id
                and card.logical_object_id == excluded_source.logical_object_id):
            continue
        data = (host._effective_card_data(card, maximum_layer=Layer.COLOR)
                if spec.characteristic == 'mana_value' else host._effective_card_data(card))
        parts=host._type_parts(str(data.get('type_line') or ''))
        row=object_query_result(card,data,type_parts=parts,known_to_actor=True,attached_to_ref=None)
        if not object_matches_query(row,query):continue
        if spec.characteristic == 'mana_value':
            value = public_mana_value(data)
        elif 'creature' not in parts[0]:
            value = 0
        elif spec.characteristic == "power_or_toughness":
            values.extend((row.effective_power, row.effective_toughness))
            continue
        else:
            value = row.effective_power if spec.characteristic == "power" else row.effective_toughness
        values.append(value)
    if spec.minimum_value is not None:
        return reduce_public_characteristic_values(values, spec.reduction, minimum_value=spec.minimum_value)
    return reduce_public_characteristic_values(values, spec.reduction)

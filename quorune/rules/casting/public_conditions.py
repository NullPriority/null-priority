"""Read-only prospective spell-state facts for existing public cost predicates."""
from dataclasses import dataclass,replace
from collections import ChainMap
from collections.abc import Mapping
from types import MappingProxyType
from functools import partial
from ...characteristic_read_frames import CharacteristicStateView as _StateView

PUBLIC_SELF_COST_CAPABILITY='casting.cost.self_public_state_condition'
ATTACKING_CONTROLLER_SELF_COST_CAPABILITY = "casting.cost.self_attacking_controller"
GRAVEYARD_CARD_TYPE_SELF_COST_CAPABILITY = "casting.cost.self_distinct_graveyard_card_types"


@dataclass(frozen=True,slots=True)
class _HostView:
    original:object
    state:object
    def __getattr__(self,name):return getattr(self.original,name)


@dataclass(frozen=True, slots=True)
class _CastConditionStateView(_StateView):
    turn_history: object


def prospective_cost_condition_view(host,seat,source):
    """Read the candidate as a spell after601.2a, without mutating the game."""
    from ...self_cast_reductions import SelfCastReductionError
    from ...model import CardInstance
    if not isinstance(source,CardInstance) or seat not in host.state.players:
        raise SelfCastReductionError('Shared self cost condition requires a current casting source and seat')
    actual=host.state.cards.get(source.object_id)
    if actual is None or actual.ref!=source.ref:
        raise SelfCastReductionError('Shared self cost source is unavailable or replaced')
    spell=replace(source,owner=actual.owner,controller=seat,zone='stack')
    players={}
    for player_seat,player in host.state.players.items():
        if actual.zone == "stack":
            players[player_seat] = player
            continue
        changed = {zone: [oid for oid in ids if oid != source.object_id]
                   for zone, ids in player.zones.items() if source.object_id in ids}
        if player_seat == actual.owner and "stack" in player.zones:
            changed["stack"] = [*changed.get("stack", player.zones["stack"]), source.object_id]
        players[player_seat] = replace(player, zones={**player.zones, **changed}) if changed else player
    from ...turn_history import prospective_cast_history
    state = _CastConditionStateView(
        host.state,
        ChainMap(MappingProxyType({source.object_id: spell}), host.state.cards),
        MappingProxyType(players),
        prospective_cast_history(host.state, actual),
    )
    return _HostView(host,state),spell


def self_public_condition_multiplier(host,seat,source,condition):
    from ...card_programs.runtime import fixed_public_state_condition_matches
    from ...dynamic_characteristics import query_characteristic_count
    from ...self_cast_reductions import SelfCastReductionError
    view,spell=prospective_cost_condition_view(host,seat,source)
    read_host=host
    from ...cast_source_placement_model import cast_source_placement_version
    if cast_source_placement_version(getattr(host.state,'cast_source_placement_version',None))==1:
        from .source_placement import prospective_characteristic_read_host
        read_host=prospective_characteristic_read_host(host,seat,source)
    def public_object(card):
        current=spell if card.object_id==spell.object_id else card
        return read_host._public_object_query_result(current,_maximum_layer=None)
    try:
        return int(fixed_public_state_condition_matches(view.state,spell,condition,
            public_object_resolver=public_object,
            quantity_resolver=partial(query_characteristic_count,view if read_host is host else read_host,_maximum_layer=None),require_available=True))
    except (AttributeError,KeyError,TypeError,ValueError) as exc:
        raise SelfCastReductionError('Shared self cost public facts are unavailable') from exc


def _own_graveyard_card_types():
    from ...characteristic_fragments import (
        CharacteristicQuantityReduction, CharacteristicQuantityScope, CharacteristicQuantitySpec,
    )
    from ...object_predicate import ObjectQuerySpec

    return CharacteristicQuantitySpec(
        CharacteristicQuantityScope.CONTROLLER_ZONE,
        query=ObjectQuerySpec(zones=("graveyard",), token=False),
        schema_version=2, reduction=CharacteristicQuantityReduction.DISTINCT_CARD_TYPES,
    )


def self_graveyard_card_type_multiplier(host, seat, source):
    from ...dynamic_characteristics import query_characteristic_count
    from ...self_cast_reductions import SelfCastReductionError

    view, spell = prospective_cost_condition_view(host, seat, source)
    try:
        return query_characteristic_count(view, spell, _own_graveyard_card_types(), _maximum_layer=None)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise SelfCastReductionError("Current graveyard card types are unavailable") from exc


def current_creature_attacking_controller(host, seat: str, *, exclude_logical_object_id: str | None = None) -> bool:
    from ...continuous_effects import Layer

    for object_id, defender in host.state.combat.attackers.items():
        if defender != seat:
            continue
        card = host.state.cards.get(object_id)
        if card is None or card.zone != "battlefield" or card.phased_out:
            continue
        if exclude_logical_object_id is not None and card.logical_object_id == exclude_logical_object_id:
            continue
        effective = host._effective_card_data(card, maximum_layer=Layer.TYPE)
        card_types, _, _ = host._type_parts(effective["type_line"])
        if "creature" in card_types:
            return True
    return False


def legendary_spell_cast_is_legal(host, seat: str, type_line: str) -> bool:
    """Apply CR 205.4e to the announced spell's effective type line."""
    from ...characteristic_evaluation import type_parts
    from ...continuous_effects import Layer

    card_types, _, supertypes = type_parts(type_line)
    if "legendary" not in supertypes or not card_types.intersection(("instant", "sorcery")):
        return True
    for object_id in host.state.players[seat].zones["battlefield"]:
        permanent = host.state.cards[object_id]
        if permanent.zone != "battlefield" or permanent.controller != seat or permanent.phased_out:
            continue
        effective = host._effective_card_data(permanent, maximum_layer=Layer.TYPE)
        types, _, supers = type_parts(str(effective["type_line"]))
        if "legendary" in supers and types.intersection(("creature", "planeswalker")):
            return True
    return False


def self_public_condition_dependencies(value):
    from ...self_cast_reductions import CastReductionMetric,CastReductionMetricKind
    from ...object_predicate import object_query_capabilities
    from ...characteristic_fragments import characteristic_quantity_capabilities
    from ...public_history_query_model import public_history_query_dependencies
    from ...public_zone_condition_model import public_zone_condition_capabilities
    from ...replacement.immutable import thaw_value
    if isinstance(value,Mapping):
        own=set()
        if value.get('kind')==CastReductionMetricKind.PUBLIC_STATE.value or ('public_state' in value and 'queries' in value):
            metric=CastReductionMetric.from_dict(thaw_value(value))
            if metric.kind is not CastReductionMetricKind.PUBLIC_STATE:raise ValueError('Shared cost condition has no typed metric owner')
            raw=metric.public_state.to_dict()
            own.update((PUBLIC_SELF_COST_CAPABILITY,*object_query_capabilities(raw),*characteristic_quantity_capabilities(raw),*public_history_query_dependencies(raw),*public_zone_condition_capabilities(raw)))
        if value.get('kind') == CastReductionMetricKind.CREATURE_ATTACKING_CONTROLLER.value:
            CastReductionMetric.from_dict(thaw_value(value))
            own.add(ATTACKING_CONTROLLER_SELF_COST_CAPABILITY)
        if value.get('kind') == CastReductionMetricKind.OWN_GRAVEYARD_DISTINCT_CARD_TYPES.value:
            CastReductionMetric.from_dict(thaw_value(value))
            raw = _own_graveyard_card_types().to_dict()
            own.update((GRAVEYARD_CARD_TYPE_SELF_COST_CAPABILITY, *object_query_capabilities(raw),
                        *characteristic_quantity_capabilities(raw)))
        return tuple(sorted(own|{cap for child in value.values() for cap in self_public_condition_dependencies(child)}))
    if isinstance(value,(list,tuple)):return tuple(sorted({cap for child in value for cap in self_public_condition_dependencies(child)}))
    return ()

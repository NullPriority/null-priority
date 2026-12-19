from __future__ import annotations

"""Read-only search constraints and canonical commitment of a resolved prohibition."""

from dataclasses import dataclass
from ..library_search_model import ResolvedLibrarySearchProhibition
from ..card_programs.admission import program_has_complete_card_program_admission
from ..continuous_effect_state import commit_continuous_effect
from ..native_rules import native


@dataclass(frozen=True,slots=True)
class LibrarySearchConstraint:
    prohibited:bool=False
    top_count:int|None=None


def library_search_constraint(host,player,*,library_owner=None):
    from ..maximum_hand_size import collect_game_rule_effects
    from ..semantic_runtime.action_permissions import ActionPermissionKind,controller_action_permissions
    prohibited=any(
        entry.kind=='library_search_prohibition'
        for entry in collect_game_rule_effects(host.state.continuous_effects or ())
    )
    limits=[]
    for permission in controller_action_permissions(host,player):
        if permission.kind is not ActionPermissionKind.LIBRARY_SEARCH_RULE:continue
        program=host.semantics.get(permission.source_semantic_key)
        if program is None or not program_has_complete_card_program_admission(program):continue
        rule=permission.library_search_rule
        if rule.mode=='prohibit':prohibited=True
        elif rule.mode=='prohibit_controller_effect':
            prohibited = prohibited or native.prohibits_resolving_controller_search(
                host.state.stack, player, library_owner or player)
        elif rule.mode=='top':limits.append(rule.top_count)
    return LibrarySearchConstraint(prohibited,min(limits) if limits else None)


def controlled_own_library_search(host, item, searcher, zones, *, library_owner=None):
    """Freeze the controlling source and all competing found-card effects."""
    if "library" not in zones or library_owner not in (None, searcher):
        return None
    from ..library_search_control import LibrarySearchControl, SearchControlSource
    from ..semantic_runtime.action_permissions import ActionPermissionKind, controller_action_permissions
    from ..semantic_runtime.library_search_rules import SEARCH_CONTROL_CAPABILITY

    if not any(SEARCH_CONTROL_CAPABILITY in program.capability_dependencies
               for program in host.semantics.programs_for_event("action.permission")):
        return None
    controls, replacements = {}, {}
    sources = {card.ref: card for card in host._semantic_event_sources(zones={"battlefield"})}
    for permission in controller_action_permissions(host, searcher):
        if permission.kind is not ActionPermissionKind.LIBRARY_SEARCH_RULE:
            continue
        mode = permission.library_search_rule.mode
        if mode not in {"control_opponent", "exile_opponent_found"}:
            continue
        program = host.semantics.get(permission.source_semantic_key)
        card = sources.get(permission.source_ref)
        if (program is None or not program_has_complete_card_program_admission(program)
                or SEARCH_CONTROL_CAPABILITY not in program.capability_dependencies or card is None
                or card.logical_object_id != permission.source_logical_object_id):
            continue
        current = SearchControlSource(card.ref, card.logical_object_id, card.controller, card.zone_timestamp)
        (controls if mode == "control_opponent" else replacements)[card.ref] = current
    if not controls and not replacements:
        return None
    order = lambda value: (value.timestamp, value.ref)
    controller = max(controls.values(), default=None, key=order)
    return LibrarySearchControl(item.ref, searcher, controller, tuple(sorted(replacements.values(), key=order)))


def library_search_object_ids(host,player,zone,*,searching_player=None):
    ids=tuple(host.state.players[player].zones[zone])
    if zone!='library':return ids
    searcher=player if searching_player is None else searching_player
    if type(searcher) is not str or not searcher or searcher not in host.state.players:
        raise ValueError('Library search requires a known searching player')
    constraint=library_search_constraint(host,searcher,library_owner=player)
    if constraint.prohibited:return ()
    return ids[-constraint.top_count:] if constraint.top_count is not None else ids


def library_graveyard_search_choices(library_allowed):
    return ("library", "graveyard", "both") if library_allowed else ("graveyard",)


def public_graveyard_search_minimum(host, seat, zones, options):
    """A qualifying card in a public zone cannot be hidden by a failure to find."""
    refs = {row if isinstance(row, str) else row["id"] for row in options}
    return int("graveyard" in zones and any(
        host.state.cards[object_id].ref in refs for object_id in host.state.players[seat].zones["graveyard"]
    ))


def semantic_search_public_minimum(host, seat, effect, options):
    """Return the public-zone override for closed multi-zone search forms."""
    from ..library_search_model import CAST_X_ZONE_SEARCH_VERSION

    version = effect.get("schema_version")
    if version == 6:
        from .named_searches import named_zone_search_minimum

        retained = {key: value for key, value in effect.items() if key != "_search_completion"}
        return named_zone_search_minimum(host, seat, retained, options)
    if version == CAST_X_ZONE_SEARCH_VERSION:
        return public_graveyard_search_minimum(host, seat, effect["zone"], options)
    return None


def optional_search_permissions(host,actor,effect):
    from ..cast_x_search_model import CAST_X_ZONE_SEARCH_OPERATION, decode_zone_search

    if effect.get("op") == CAST_X_ZONE_SEARCH_OPERATION:
        decode_zone_search({key: effect[key] for key in ("op", "player", "search")}, actor=actor)
        return {actor: not library_search_constraint(host, actor).prohibited}
    if effect.get('op') == 'search_named_library_or_graveyard':
        from ..named_search_model import decode_named_zone_search
        decode_named_zone_search({key:effect[key] for key in ('op','player','search')}, actor=actor)
        return {actor:not library_search_constraint(host,actor).prohibited}
    if effect.get('op')!='offer_optional_effect':return {}
    effects=effect.get('effects',())
    if len(effects)!=1 or effects[0].get('op')!='search':return {}
    zone=effects[0].get('zone','library')
    if zone!='library' and zone!=['library'] and zone!=('library',):return {}
    player=effects[0].get('searching_player') or actor
    from ..library_search_model import is_repeat_plains_search, validate_repeat_plains_search_leaf

    if is_repeat_plains_search(effects[0]):
        if validate_repeat_plains_search_leaf(effects[0]) == 2 and not repeat_plains_search_behind(host, player):
            return {player: False}
    return {player:not library_search_constraint(host,player).prohibited}


REPEAT_PLAINS_SEARCH_TEMPLATE = "two-optional-plains-searches-while-behind-v1"


def repeat_plains_land_condition():
    from ..continuous_conditions import (
        FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, FixedPublicStateConditionKind,
        FixedPublicStateConditionSpec, FixedPublicStateFact,
    )

    descriptor = FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST, amount=1, schema_version=4,
        fact=FixedPublicStateFact.OPPONENT_HAS_GREATER_METRIC, fact_parameter="land_count",
    )
    return {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "truthy",
            "value": True, "condition": descriptor.to_dict()}


def repeat_plains_search_effects():
    from ..library_search_model import repeat_plains_search_leaf

    return tuple({"op": "offer_optional_effect", "player": "$controller", "effects": [repeat_plains_search_leaf(slot)]}
                 for slot in (1, 2))


def repeat_plains_search_behind(host, actor):
    from ..player_maximum import opponent_has_greater_metric
    from ..player_maximum_model import LAND_COUNT_METRIC

    return opponent_has_greater_metric(host.state, actor, LAND_COUNT_METRIC,
                                      public_object_resolver=host._public_object_query_result)


def repeat_plains_search_program_dependencies(program):
    from ..library_order_model import SHUFFLE_CAPABILITY
    from ..library_search_model import FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, REPEAT_PLAINS_SEARCH_CAPABILITY, is_repeat_plains_search
    from ..replacement.immutable import FrozenMap
    from .effect_shape_walkers import nested_effects

    if (REPEAT_PLAINS_SEARCH_CAPABILITY not in program.capability_dependencies
            and not any(is_repeat_plains_search(effect) for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    if ((program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(repeat_plains_land_condition())
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or tuple(map(FrozenMap, program.effects)) != tuple(map(FrozenMap, repeat_plains_search_effects()))):
        raise ValueError("Repeated Plains search requires the complete own-entry condition and two optional slots")
    return (REPEAT_PLAINS_SEARCH_CAPABILITY, FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, SHUFFLE_CAPABILITY,
            "effect.choice.optional_fixed", "trigger.condition.fixed_public_state", "condition.player.opponent_greater_metric",
            "trigger.event.normalized_zone_change", "trigger.placement.apnap")


def recheck_repeat_plains_search_entry(host, program, context, controller):
    if (not repeat_plains_search_program_dependencies(program) or context.get("event") != "permanent.enter"
            or type(controller) is not str or context.get("intervening_condition_controller") != controller):
        raise ValueError("Repeated Plains search lost its original entry trigger and controller")
    return repeat_plains_search_behind(host, controller)


def require_repeat_plains_search_resolution(host, item, effect):
    from ..library_search_model import validate_repeat_plains_search_leaf

    descriptor = {key: value for key, value in effect.items() if key not in {"_search_completion", "_replacement_selections"}}
    validate_repeat_plains_search_leaf(descriptor)
    program = host.semantics.get(item.semantic_key) if item.semantic_key is not None else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not repeat_plains_search_program_dependencies(program)
            or item.context.get("currently_resolving") is not True
            or item.context.get("event") != "permanent.enter"):
        raise ValueError("One of the exact original resolving Plains search slots is required")


def defer_repeat_plains_search_shuffle(context, remaining):
    """Schedule one canonical shuffle only on the committed-search path."""
    from ..library_order_model import fixed_shuffle_effect

    finishing_shuffle = fixed_shuffle_effect(context.item.controller)
    if not remaining or remaining[-1] != finishing_shuffle:
        remaining.append(finishing_shuffle)


def apply_library_search_prohibition(host,*,actor,source_id):
    host._require_seat(actor,in_game=True)
    effect=ResolvedLibrarySearchProhibition(host._next_ref('LS'),source_id,host._next_zone_timestamp(),actor)
    commit_continuous_effect(host.state,effect)
    host._log(actor,'library.search.restricted','Players cannot search libraries this turn.',{'effect_id':effect.effect_id},importance=1)
    return effect.effect_id



def untap_search_result_after_shuffle(host, context, moved):
    """Apply the reached controller-land count to the actual search result."""
    from ..library_search_model import CONDITIONAL_UNTAP_SEARCH_VERSION, FixedCountedLibrarySearchTemplate

    if context.effect.get("schema_version") != CONDITIONAL_UNTAP_SEARCH_VERSION or not moved:
        return
    from ..object_predicate import ObjectQuerySpec
    from ..object_query import object_matches_query
    from ..tap_state import set_permanent_tapped

    spec = FixedCountedLibrarySearchTemplate.from_effect(context.effect)
    result, = moved
    card = host.state.cards.get(result.object_id)
    if (card is None or card.logical_object_id != result.logical_object_id
            or card.zone != "battlefield" or card.phased_out):
        return

    lands = ObjectQuerySpec(zones=("battlefield",), types_all=("land",))
    land_count = sum(
        permanent.zone == "battlefield" and not permanent.phased_out
        and permanent.controller == context.seat
        and object_matches_query(host._public_object_query_result(permanent), lands)
        for permanent in host.state.cards.values()
    )
    if land_count >= spec.post_shuffle_untap_minimum_lands:
        set_permanent_tapped(
            host, card.ref, actor=context.seat, tapped=False,
            reason=f"{context.item.label} search", logical_object_id=card.logical_object_id,
        )

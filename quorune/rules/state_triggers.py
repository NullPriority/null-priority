from __future__ import annotations

"""Observe CR603.8 through ordinary trigger discovery and pending occurrences."""

from collections.abc import Mapping
from ..state_trigger_model import (
    PublicStateTriggerSpec,
    STATE_TRIGGER_EVENT,
    STATE_TRIGGER_FIELD,
    STATE_TRIGGER_IDENTITY,
    SOURCE_COUNTER_EXILE_CAPABILITY,
    SOURCE_COUNTER_EXILE_VERSION,
    SOURCE_CHARGE_WIN_CAPABILITY,
    SOURCE_CHARGE_WIN_VERSION,
    NO_LEGENDARY_VAMPIRE_EXILE_VERSION,
    OPPONENT_CREATURE_POWER_VERSION,
    ANY_PLAYER_EMPTY_HAND_VERSION,
    OPPONENT_LIFE_AT_MOST_VERSION,
    CONTROLLER_LIFE_AT_MOST_VERSION,
)
from ..resolution_characteristic_model import (
    INDEFINITE_SOURCE_ANIMATION_CAPABILITY,
    IndefiniteSourceAnimationSpec,
    fixed_resolution_characteristic_instruction,
)
from ..source_maintenance import SourceMaintenanceSpec
from ..state_trigger_model import PAGE_EXILE_VERSION
from .page_counter_cost import PAGE_CAPABILITY, page_exile_effect


def source_counter_state_exile_effect():
    return {"op": "exile_permanent", "card": "$source.zone_object"}


def source_charge_state_win_effect():
    return {"op": "win_game", "player": "$controller"}


_LATENT_ENCHANTMENT_VERSIONS = (
    OPPONENT_CREATURE_POWER_VERSION,
    ANY_PLAYER_EMPTY_HAND_VERSION,
    OPPONENT_LIFE_AT_MOST_VERSION,
    CONTROLLER_LIFE_AT_MOST_VERSION,
)


def state_trigger_capabilities(spec):
    if spec.schema_version in _LATENT_ENCHANTMENT_VERSIONS:
        return tuple(sorted({*spec.capabilities, INDEFINITE_SOURCE_ANIMATION_CAPABILITY}))
    if spec.schema_version == PAGE_EXILE_VERSION:
        return tuple(sorted({*spec.capabilities, PAGE_CAPABILITY, "life.gain.fixed_public_scope",
                             "permanent.exile.effect", "zone.change.destination_replacement"}))
    if spec.schema_version == SOURCE_CHARGE_WIN_VERSION:
        from .upkeep_game_win import PLAYER_WIN_CAPABILITY

        return tuple(sorted({*spec.capabilities, SOURCE_CHARGE_WIN_CAPABILITY, PLAYER_WIN_CAPABILITY}))
    if spec.schema_version == NO_LEGENDARY_VAMPIRE_EXILE_VERSION:
        return tuple(sorted({*spec.capabilities, "permanent.exile.effect"}))
    result = ({SOURCE_COUNTER_EXILE_CAPABILITY, "permanent.exile.effect"}
              if spec.schema_version == SOURCE_COUNTER_EXILE_VERSION else set(SourceMaintenanceSpec().capabilities))
    return tuple(sorted({*spec.capabilities, *result}))


def state_trigger_runtime_dependencies(program):
    condition = program.event_condition
    marked = isinstance(condition, Mapping) and (
        condition.get('field') == STATE_TRIGGER_FIELD
        or (
            isinstance(condition.get('all'), (list, tuple))
            and any(isinstance(clause, Mapping) and clause.get('field') == STATE_TRIGGER_FIELD for clause in condition['all'])
        )
    )
    if program.event!=STATE_TRIGGER_EVENT:
        if marked:raise ValueError('State subscription requires its state event')
        return ()
    spec=PublicStateTriggerSpec.from_condition(program.event_condition)
    if spec.schema_version in _LATENT_ENCHANTMENT_VERSIONS:
        if (program.active_zone != 'battlefield' or program.target_schema is not None
                or program.handlers or program.cost_schema is not None
                or program.trigger_limit is not None or len(program.effects) != 1):
            raise ValueError('Latent enchantment state trigger requires one battlefield animation effect')
        animation, card = fixed_resolution_characteristic_instruction(program.effects[0])
        if not isinstance(animation, IndefiniteSourceAnimationSpec) or card != '$source.zone_object':
            raise ValueError('Latent enchantment state trigger requires indefinite source animation')
        return state_trigger_capabilities(spec)
    if spec.schema_version == PAGE_EXILE_VERSION:
        expected = page_exile_effect()
        if (program.handlers or program.cost_schema is not None or program.trigger_limit is not None
                or len(program.effects) != 1 or type(program.effects[0].get("page_exile_version")) is not int):
            raise ValueError("Expected the original page counter state trigger")
    elif spec.schema_version == SOURCE_CHARGE_WIN_VERSION:
        expected = source_charge_state_win_effect()
        if program.handlers or program.cost_schema is not None or program.trigger_limit is not None:
            raise ValueError("Source counter win requires an ordinary unconditional resolving trigger")
    else:
        expected = (source_counter_state_exile_effect()
                    if spec.schema_version in (SOURCE_COUNTER_EXILE_VERSION, NO_LEGENDARY_VAMPIRE_EXILE_VERSION)
                    else SourceMaintenanceSpec().effect())
    if program.active_zone != 'battlefield' or program.target_schema is not None or tuple(program.effects) != (expected,):
        raise ValueError('State trigger requires its exact original battlefield result')
    return state_trigger_capabilities(spec)


def _same_occurrence(value,source,program):
    return (value.get('semantic_key')==program.key and value.get('source_object_id')==source.object_id
        and value.get('context',{}).get(STATE_TRIGGER_IDENTITY)==source.logical_object_id)


def _opponent_controls_creature_with_power_at_least(host, source, threshold: int) -> bool:
    from ..team import TeamLedger

    state = host.state
    ledger = TeamLedger.read(state)
    opponents = {
        seat for seat, player in state.players.items()
        if getattr(player, "in_game", True) and ledger.are_opponents(source.controller, seat)
    }
    if not opponents:
        return False
    for card in state.cards.values():
        if (
            card.zone != "battlefield"
            or card.phased_out
            or card.controller not in opponents
        ):
            continue
        if "creature" not in host._effective_type_parts(card)[0]:
            continue
        power = host._numeric_stat(card.object_id, "power")
        if type(power) is int and power >= threshold:
            return True
    return False


def state_trigger_available(host,source,program,trigger_batch=None):
    # This gate runs on selected face programs before creating stack items.
    # A granted trigger already on the stack does not revisit this gate.
    if program.event == "step.begin":
        from ..permanent_designations import effective_infinity_programs
        from ..errors import GameRuleError

        try:
            return bool(effective_infinity_programs(source, (program,)))
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
    if program.event!=STATE_TRIGGER_EVENT:return True
    spec=PublicStateTriggerSpec.from_condition(program.event_condition)
    if source.zone!='battlefield' or source.phased_out:return False
    if spec.schema_version in _LATENT_ENCHANTMENT_VERSIONS:
        if 'enchantment' not in host._effective_type_parts(source)[0]:
            return False
    if spec.schema_version == OPPONENT_CREATURE_POWER_VERSION:
        assert spec.opponent_power_at_least is not None
        if not _opponent_controls_creature_with_power_at_least(host, source, spec.opponent_power_at_least):
            return False
    elif not host._fixed_public_state_condition_holds(source,spec.condition):
        return False
    for item in (*host.state.stack,*(trigger_batch or ())):
        if _same_occurrence(item.to_dict(),source,program):return False
    for batch in host.state.pending_trigger_batches:
        for item in batch.items:
            if _same_occurrence(item.to_dict(),source,program):return False
    return True


def state_trigger_context(source,program):
    return {STATE_TRIGGER_FIELD:True,STATE_TRIGGER_IDENTITY:source.logical_object_id,'source_logical_object_id':source.logical_object_id} if program.event==STATE_TRIGGER_EVENT else {}


def has_public_state_trigger_subscribers(host) -> bool:
    registry = getattr(host, "semantics", None)
    programs = getattr(registry, "programs_for_event", None)
    return callable(programs) and bool(programs(STATE_TRIGGER_EVENT))


def observe_public_state_triggers(host,*,trigger_batch=None):
    if not has_public_state_trigger_subscribers(host):return []
    from ..cast_source_placement_model import cast_source_placement_version
    from ..errors import GameRuleError
    if cast_source_placement_version(getattr(host.state,'cast_source_placement_version',None))!=1:
        raise GameRuleError('Public-state triggers require current casting source placement')
    return host._dispatch_semantic_event(STATE_TRIGGER_EVENT,{STATE_TRIGGER_FIELD:True},
        sources=host._semantic_event_sources(zones={'battlefield'}),trigger_batch=trigger_batch)

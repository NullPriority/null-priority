from __future__ import annotations

"""Closed usage limits for compiled triggered abilities."""

from dataclasses import dataclass
from typing import Any, Mapping

from ..permanent_event_state_model import supported_countered_combat_optional_result

TRIGGER_ONCE_PER_TURN_CAPABILITY = "trigger.usage.once_per_turn"
DEPARTURE_TRIGGER_LIMIT_CAPABILITY = 'trigger.usage.departure_incarnation'
OPTIONAL_RESULT_LIMIT_CAPABILITY = 'trigger.usage.once_per_turn_optional_result'
ENCHANTMENT_COPY_LIMIT_VERSION = 6
SACRIFICE_RETURN_LIMIT_VERSION = 7
COMBAT_ENCHANTMENT_COPY_LIMIT_VERSION = 8
LIFE_GAIN_COUNTER_SET_LIMIT_VERSION = 9
MILL_OPTIONAL_TOKEN_LIMIT_VERSION = 10
CAST_COLOR_LIFE_LIMIT_VERSION = 11
_OPTIONAL_RESULT_LIMIT_VERSIONS = {
    3, 4, 5, ENCHANTMENT_COPY_LIMIT_VERSION, SACRIFICE_RETURN_LIMIT_VERSION, COMBAT_ENCHANTMENT_COPY_LIMIT_VERSION,
    LIFE_GAIN_COUNTER_SET_LIMIT_VERSION, MILL_OPTIONAL_TOKEN_LIMIT_VERSION, CAST_COLOR_LIFE_LIMIT_VERSION,
}
OPTIONAL_RESULT_LIMIT_KIND = 'optional_result_once_per_turn'
EVENT_SOURCE_USAGE_CONTEXT = 'event_source_trigger_usage'
OPTIONAL_RESULT_USED_HISTORY = 'trigger_optional_result_used'
OPTIONAL_RESULT_CHILDREN = frozenset({'draw', 'discover'})
_DEPARTURE_EVENTS = frozenset({'artifact.graveyard','permanent.graveyard','permanent.leave',
    'creature.dies','permanent.sacrificed'})
UNSUPPORTED_LIMITED_TRIGGER_EVENTS = frozenset({
    "unresolved", "resolve", "activate", "multi.event", "artifact.graveyard",
    "permanent.graveyard", "permanent.leave", "creature.dies", "spell.countered",
    "permanent.sacrificed",
})


def supported_trigger_limit_event(event: str) -> bool:
    return bool(type(event) is str and event
        and event.removesuffix(".self") not in UNSUPPORTED_LIMITED_TRIGGER_EVENTS)


def supported_trigger_limit_subscriptions(event: str, condition: Mapping[str, Any] | None) -> bool:
    from .event_subscriptions import FixedEventSubscriptionSet
    if not supported_trigger_limit_event(event):
        return False
    subscriptions=FixedEventSubscriptionSet.from_condition(condition)
    return subscriptions is None or all(supported_trigger_limit_event(child.event) for child in subscriptions.subscriptions)


@dataclass(frozen=True, slots=True)
class TriggerLimitSpec:
    schema_version: int = 1
    kind: str = "once_per_turn"
    source_scope: str | None = None

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in {1, 2} | _OPTIONAL_RESULT_LIMIT_VERSIONS:
            raise ValueError("Unsupported trigger-limit schema version")
        expected_kind = OPTIONAL_RESULT_LIMIT_KIND if self.schema_version in _OPTIONAL_RESULT_LIMIT_VERSIONS else 'once_per_turn'
        if self.kind != expected_kind:
            raise ValueError("Unsupported trigger usage limit")
        expected_scope = 'event_incarnation' if self.schema_version == 2 else None
        if self.source_scope != expected_scope:
            raise ValueError('Trigger usage source scope does not match its version')

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": self.schema_version, "kind": self.kind,
            **({'source_scope':self.source_scope} if self.schema_version==2 else {})}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> TriggerLimitSpec:
        if (not isinstance(value, Mapping) or set(value)!=(
                {'schema_version','kind','source_scope'} if value.get('schema_version')==2
                else {'schema_version','kind'})):
            raise ValueError('Trigger limit has a closed versioned field set')
        return cls(schema_version=value['schema_version'],kind=value['kind'],source_scope=value.get('source_scope'))


def departure_trigger_limit_event(event: str, condition: Mapping[str,Any] | None) -> bool:
    from .event_subscriptions import FixedEventSubscriptionSet
    return bool(type(event) is str and event.removesuffix('.self') in _DEPARTURE_EVENTS
        and FixedEventSubscriptionSet.from_condition(condition) is None)


def trigger_limit_capabilities(value: Mapping[str,Any]) -> tuple[str,...]:
    spec=TriggerLimitSpec.from_dict(value)
    if spec.schema_version == CAST_COLOR_LIFE_LIMIT_VERSION:
        from .cast_spell_color_counters import LIFE_DEPENDENCIES

        return (OPTIONAL_RESULT_LIMIT_CAPABILITY, *LIFE_DEPENDENCIES)
    if spec.schema_version == LIFE_GAIN_COUNTER_SET_LIMIT_VERSION:
        from .optional_life_counters import DEPENDENCIES

        return (OPTIONAL_RESULT_LIMIT_CAPABILITY, *DEPENDENCIES)
    if spec.schema_version in {3, ENCHANTMENT_COPY_LIMIT_VERSION, SACRIFICE_RETURN_LIMIT_VERSION, COMBAT_ENCHANTMENT_COPY_LIMIT_VERSION}:
        return (OPTIONAL_RESULT_LIMIT_CAPABILITY,)
    if spec.schema_version == MILL_OPTIONAL_TOKEN_LIMIT_VERSION:
        from .committed_nonland_mill import MILL_OPTIONAL_TOKEN_REQUIREMENTS

        return (OPTIONAL_RESULT_LIMIT_CAPABILITY, *MILL_OPTIONAL_TOKEN_REQUIREMENTS)
    if spec.schema_version == 5:
        from .target_player_query_amounts import MAIN_PHASE_OPPONENT_MANA_CAPABILITY

        return (OPTIONAL_RESULT_LIMIT_CAPABILITY, MAIN_PHASE_OPPONENT_MANA_CAPABILITY)
    if spec.schema_version == 4:
        from ..permanent_event_state_model import COUNTERED_COMBAT_DRAW_PROLIFERATE_CAPABILITY

        return (OPTIONAL_RESULT_LIMIT_CAPABILITY, COUNTERED_COMBAT_DRAW_PROLIFERATE_CAPABILITY)
    return (TRIGGER_ONCE_PER_TURN_CAPABILITY,*((DEPARTURE_TRIGGER_LIMIT_CAPABILITY,) if spec.schema_version==2 else ()))


def supported_optional_result_limit(program: Any) -> bool:
    if program.target_schema is not None or len(program.effects) != 1:
        return False
    effect = program.effects[0]
    if isinstance(effect, Mapping) and effect.get('op') == 'unplayed_opponent_land_entry':
        from .unplayed_opponent_land_entry import unplayed_opponent_land_entry_program_dependencies

        try:
            return bool(unplayed_opponent_land_entry_program_dependencies(program))
        except ValueError:
            return False
    children = effect.get('effects')
    if (effect.get('op') != 'offer_optional_effect' or set(effect) != {'op', 'player', 'effects'}
            or effect['player'] != '$controller' or not isinstance(children, (list, tuple))
            or len(children) != 1 or not isinstance(children[0], Mapping)):
        return False
    child = children[0]
    if child.get('op') in OPTIONAL_RESULT_CHILDREN:
        return child.get('player') == '$controller'
    if child.get('op') == 'life' and child.get('player') == '$controller':
        from ..scalar_effect_amount_model import ScalarEffectAmountSpec

        amount = child.get('delta')
        if type(amount) is int:
            return amount > 0
        try:
            return ScalarEffectAmountSpec.from_dict(amount).coefficient > 0
        except (ValueError, TypeError):
            return False
    if child.get('op') == 'copy_stack_item':
        return dict(child) == {'op': 'copy_stack_item', 'stack': '$context.stack',
                               'copy_source': '$context.event_spell_copy_source'}
    if child.get('op') != 'offer_optional_mana_payment' or child.get('player') != '$controller':
        return False
    from ..fixed_effect_payment import FixedEffectPaymentSpec

    try:
        payment = FixedEffectPaymentSpec.from_dict(child.get('payment'), allow_mandatory=True)
    except (ValueError, TypeError):
        return False
    return payment.mandatory and payment.predicate.owner == '$controller'


def supported_enchantment_entry_copy_limit(program: Any) -> bool:
    from ..replacement.immutable import FrozenMap
    from ..token_copy_recipes import TokenCopyRecipeSpec

    expected = {"op": "offer_optional_effect", "player": "$controller", "effects": [
        {"op": "create_token", "controller": "$controller", "quantity": 1,
         "copy_spec": TokenCopyRecipeSpec("event_object").to_dict()},
    ]}
    return ((program.event, program.active_zone) == ("permanent.enter", "battlefield")
            and program.target_schema is None and len(program.effects) == 1
            and FrozenMap(program.effects[0]) == FrozenMap(expected)
            and FrozenMap(program.event_condition or {}) == FrozenMap(
                {"all": [{"field": "controller", "op": "eq", "value": "$source.controller"},
                         {"field": "types", "op": "contains_any", "value": ["enchantment"]}]}))


def uses_enchantment_entry_copy_limit(program):
    limit = program.trigger_limit
    return (limit is not None and limit.get("schema_version") == ENCHANTMENT_COPY_LIMIT_VERSION
            and supported_enchantment_entry_copy_limit(program))


def validate_program_trigger_limit(program: Any) -> None:
    if program.trigger_limit is None:
        return
    spec=TriggerLimitSpec.from_dict(program.trigger_limit)
    permitted=(departure_trigger_limit_event(program.event,program.event_condition) if spec.schema_version==2
        else supported_trigger_limit_subscriptions(program.event,program.event_condition))
    if (spec.schema_version == 3 and not supported_optional_result_limit(program)
            or spec.schema_version == 4 and not supported_countered_combat_optional_result(program)):
        raise ValueError('Optional result limits require one supported controller choice')
    if spec.schema_version == ENCHANTMENT_COPY_LIMIT_VERSION and not supported_enchantment_entry_copy_limit(program):
        raise ValueError("The enchantment copy limit requires its original controlled-entry instruction")
    if spec.schema_version == COMBAT_ENCHANTMENT_COPY_LIMIT_VERSION:
        from .combat_enchantment_copy import runtime_dependencies as combat_copy_dependencies

        if not combat_copy_dependencies(program):
            raise ValueError("Combat copy limit requires its original exact ability")
    if spec.schema_version == CAST_COLOR_LIFE_LIMIT_VERSION:
        from .cast_spell_color_counters import is_cast_color_life_program

        if not is_cast_color_life_program(program):
            raise ValueError("Cast-color life usage requires its original optional cast trigger")
    if spec.schema_version == LIFE_GAIN_COUNTER_SET_LIMIT_VERSION:
        from .optional_life_counters import exact_life_counter_limit_program

        if not exact_life_counter_limit_program(program):
            raise ValueError("Life-gain counter usage requires its exact original optional set result")
    if spec.schema_version == MILL_OPTIONAL_TOKEN_LIMIT_VERSION:
        from .committed_nonland_mill import is_optional_mill_token_program

        if not is_optional_mill_token_program(program):
            raise ValueError("Mill token usage requires its exact original optional result")
    if spec.schema_version == SACRIFICE_RETURN_LIMIT_VERSION:
        from .sacrifice_lesser_return import program_dependencies

        program_dependencies(program)
        permitted = True
    if spec.schema_version == 5:
        from .target_player_query_amounts import main_phase_opponent_mana_program_requirements

        main_phase_opponent_mana_program_requirements(program)
    if program.active_zone != "battlefield" or not permitted:
        raise ValueError('Trigger limits require a supported '+(
            'event-incarnation battlefield departure' if spec.schema_version==2 else 'nondeparture battlefield event'))
    if not set(trigger_limit_capabilities(program.trigger_limit))<=set(program.capability_dependencies):
        raise ValueError("Trigger limits require their usage capability dependency")


def event_source_incarnation_context(source: Any, program: Any) -> dict[str, str]:
    """Bind the physical source for triggers that resolve against its current incarnation."""
    from .controller_top_exile_activation import CAST_LATEST_TEMPLATE
    from .source_counter_cast_value import source_threshold_cast_incarnation_context

    threshold = source_threshold_cast_incarnation_context(source, program)
    if threshold is not None:
        return threshold
    from ..attack_batch_model import DECLARED_ATTACK_POWER_COVERAGE
    from .color_retaining_copy import is_closed_retained_color_upkeep_program
    from .graveyard_aura_entry import GRAVEYARD_AURA_ENTRY_TEMPLATE
    from .persistent_self_copy_trigger import is_closed_persistent_self_copy_trigger
    from .departure_counter_copy import DEPARTURE_COUNTER_COPY_CAPABILITY
    from ..fixed_counter_movement_model import OPTIONAL_COMBAT_ALL_COUNTER_MOVEMENT_CAPABILITY
    from .resolved_land_name import TEMPLATE as RESOLVED_LAND_NAME_TEMPLATE

    from .modal_selection import has_distinct_turn_trigger_modes
    from .combat_enchantment_copy import CAPABILITY as COMBAT_ENCHANTMENT_COPY_CAPABILITY
    from .token_entry_resolution_ordinal import TEMPLATE as TOKEN_ENTRY_ORDINAL_TEMPLATE
    from .landfall_resolution_ordinal import TEMPLATE as LANDFALL_ORDINAL_TEMPLATE
    from .tap_enchanted_unattach_equipment import TEMPLATE as TAP_ENCHANTED_UNATTACH_TEMPLATE
    from .self_death_exile_reflexive import (
        TEMPLATE as SELF_DEATH_EXILE_REFLEXIVE_TEMPLATE,
        RETURN_TEMPLATE as SELF_DEATH_RETURN_TEMPLATE,
    )
    from .entry_pay_life_counters import TEMPLATE as ENTRY_PAY_LIFE_COUNTERS_TEMPLATE
    from ..concealed_linked_cast_model import TEMPLATE as CONCEALED_CAST_TEMPLATE
    from .hit_counter_combat_exile import TEMPLATE as HIT_COUNTER_COMBAT_EXILE_TEMPLATE
    from .sacrifice_reveal_creature_demon import TEMPLATE as SACRIFICE_REVEAL_DEMON_TEMPLATE

    from .cast_spell_color_counters import LIFE_CAPABILITY
    from .source_counter_distribution import LIFE_GAINED_COUNTER_CAPABILITY

    if ({COMBAT_ENCHANTMENT_COPY_CAPABILITY, LIFE_CAPABILITY, LIFE_GAINED_COUNTER_CAPABILITY}.intersection(
            program.capability_dependencies)
            or program.provenance.get("template_id") in {
                CAST_LATEST_TEMPLATE,
                TOKEN_ENTRY_ORDINAL_TEMPLATE, LANDFALL_ORDINAL_TEMPLATE,
                TAP_ENCHANTED_UNATTACH_TEMPLATE, SELF_DEATH_EXILE_REFLEXIVE_TEMPLATE,
                SELF_DEATH_RETURN_TEMPLATE,
                ENTRY_PAY_LIFE_COUNTERS_TEMPLATE,
                CONCEALED_CAST_TEMPLATE,
                HIT_COUNTER_COMBAT_EXILE_TEMPLATE,
                SACRIFICE_REVEAL_DEMON_TEMPLATE,
            }):
        return {'source_logical_object_id':source.logical_object_id}

    from .temp_self_copy_exception import is_closed_temp_self_copy_exception_program

    if (has_distinct_turn_trigger_modes(program.target_schema)
            or {DEPARTURE_COUNTER_COPY_CAPABILITY, OPTIONAL_COMBAT_ALL_COUNTER_MOVEMENT_CAPABILITY}.intersection(program.capability_dependencies)
            or "trigger.vigilance.parley_beginning_combat_counters" in program.capability_dependencies
            or "source_entry_cast_intervening" in program.coverage
            or DECLARED_ATTACK_POWER_COVERAGE in program.coverage
            or program.provenance.get("template_id") == GRAVEYARD_AURA_ENTRY_TEMPLATE
            or program.provenance.get("template_id") == RESOLVED_LAND_NAME_TEMPLATE
            or is_closed_retained_color_upkeep_program(program)
            or is_closed_persistent_self_copy_trigger(program)
            or is_closed_temp_self_copy_exception_program(program)):
        return {"source_logical_object_id": source.logical_object_id}
    return {}


def event_source_usage_context(source: Any, program: Any, turn_sequence: int) -> dict[str,Any]:
    if program.trigger_limit is None or TriggerLimitSpec.from_dict(program.trigger_limit).schema_version == 1:
        return {}
    validate_program_trigger_limit(program)
    if type(turn_sequence) is not int or turn_sequence<0:raise ValueError('Trigger usage turn is malformed')
    return {EVENT_SOURCE_USAGE_CONTEXT:{'schema_version':1,'object_id':source.object_id,
        'logical_object_id':source.logical_object_id,'program_key':program.key,
        'ability_id':program.ability_id,'turn_sequence':turn_sequence}}


def _pending_usage(item: Any) -> Mapping[str,Any] | None:
    value=item.context.get(EVENT_SOURCE_USAGE_CONTEXT)
    if value is None:return None
    fields={'schema_version','object_id','logical_object_id','program_key','ability_id','turn_sequence'}
    if (not isinstance(value,Mapping) or set(value)!=fields or type(value['schema_version']) is not int
            or value['schema_version']!=1 or type(value['turn_sequence']) is not int or value['turn_sequence']<0
            or any(type(value[key]) is not str or not value[key] for key in fields-{'schema_version','turn_sequence'})
            or value['object_id']!=item.source_object_id or value['program_key']!=item.semantic_key):
        raise ValueError('Pending event-source usage claim is malformed')
    return value


@dataclass(frozen=True,slots=True)
class TriggerUsagePlan:
    live_source: Any | None
    allows_multipliers: bool = False
    ability_id: str | None = None


def _optional_result_available(state: Any, source_identity: str, program_key: str, *, controller: str) -> bool:
    from ..turn_history import current_turn_history_events

    if type(controller) is not str or not controller.strip():
        raise ValueError('Optional trigger result requires a controller')
    if (state.turn_history is None or state.turn_history.schema_version != 1
            or state.turn_history.turn_sequence != state.turn_sequence):
        raise ValueError('Optional trigger result requires authoritative turn history')
    events = current_turn_history_events(state.turn_history, turn_sequence=state.turn_sequence,
                                        kind=OPTIONAL_RESULT_USED_HISTORY)
    return not any(event.object_incarnation == source_identity and event.target == program_key
                   and event.actor == controller for event in events)


def optional_result_usage_binding(host: Any, item: Any) -> Mapping[str, Any] | None:
    program = host.semantics.get(item.semantic_key)
    if program is None or program.trigger_limit is None:
        return None
    spec = TriggerLimitSpec.from_dict(program.trigger_limit)
    if spec.schema_version not in _OPTIONAL_RESULT_LIMIT_VERSIONS:
        return None
    validate_program_trigger_limit(program)
    binding = _pending_usage(item)
    allowed = {"triggered_ability"}
    if spec.schema_version in _OPTIONAL_RESULT_LIMIT_VERSIONS - {3, 4}:
        allowed.add("triggered_ability_copy")
    if (item.kind not in allowed or binding is None or binding['ability_id'] != program.ability_id
            or binding['logical_object_id'] != item.context.get('source_logical_object_id')
            or binding['turn_sequence'] > host.state.turn_sequence):
        raise ValueError('Optional trigger result lost its event-source usage identity')
    object_id, _, incarnation = binding['logical_object_id'].rpartition('@')
    if (object_id != binding['object_id'] or not incarnation.isascii() or not incarnation.isdecimal()
            or len(incarnation) > 1 and incarnation.startswith('0')):
        raise ValueError('Optional trigger result source incarnation is malformed')
    return {**binding, "controller": item.controller}


def optional_result_usage_available(state: Any, binding: Mapping[str, Any]) -> bool:
    return _optional_result_available(state, binding['logical_object_id'], binding['program_key'],
                                      controller=binding.get("controller"))


def commit_optional_result_usage(host: Any, item: Any, actor: str) -> None:
    binding = optional_result_usage_binding(host, item)
    if binding is None:
        return
    if actor != item.controller or not optional_result_usage_available(host.state, binding):
        raise ValueError('Optional trigger result is unavailable to this controller')
    host._record_turn_history(OPTIONAL_RESULT_USED_HISTORY, actor=actor,
        object_incarnation=binding['logical_object_id'], target=binding['program_key'], target_kind='ability_program')


def _accept_cast_color_life(host, item, actor, program, effect, children):
    """Consume the accepted choice once, even if the resulting gain is replaced."""
    from ..replacement.immutable import FrozenMap
    from ..semantic_runtime.life_prohibitions import collect_life_gain_permissions
    from .cast_spell_color_counters import bind_cast_spell_color_life

    bound = bind_cast_spell_color_life(host, item, program.effects[0])
    if bound is None or not collect_life_gain_permissions(host).allows_gain(actor):
        raise ValueError("Cast-color gain is no longer available")
    expected = host._semantic_value(bound, item)
    if (len(children) != 1 or type(children[0].get("delta")) is not int
            or FrozenMap(effect) != FrozenMap(expected)
            or FrozenMap(children[0]) != FrozenMap(expected["effects"][0])):
        raise ValueError("The accepted cast-color life result changed")
    # The choice transaction rolls this record back on failure. A pending
    # replacement resumes the gain itself, without offering the option again.
    commit_optional_result_usage(host, item, actor)


@dataclass(frozen=True, slots=True)
class OptionalActionObservation:
    """Local to one continuation. No tentative use is published to turn history."""

    operation: str
    turn: int
    before: int

    @staticmethod
    def measure(host, actor, operation):
        if operation == "draw":
            from ..drawing.restrictions import drawn_this_turn

            return drawn_this_turn(host, actor)
        if operation == "create_token":
            from ..turn_history import committed_token_count

            count = committed_token_count(host.state, actor)
            if count is None:
                raise ValueError("Missing committed token tracker")
            return count
        if operation == "life":
            return host.state.players[actor].life
        if operation == "copy_stack_item":
            return sum(entry.kind == "spell_copy" and entry.controller == actor
                       for entry in host.state.stack)
        return 0

    @classmethod
    def begin(cls, host, item, actor, effect, children):
        operation = effect.get("op")
        if operation == "offer_optional_effect" and children:
            operation = children[0].get("op")
            if operation in {"copy_stack_item", "offer_optional_mana_payment"}:
                # These children issue their own registered completion.
                return None
        elif operation not in {"copy_stack_item", "offer_optional_mana_payment"}:
            return None
        binding = optional_result_usage_binding(host, item)
        if binding is None:
            return None
        program = host.semantics.get(item.semantic_key)
        if effect.get("op") != "offer_optional_effect":
            outer = program.effects[0]
            if (outer.get("op") != "offer_optional_effect"
                    or outer["effects"][0]["op"] != operation):
                return None
        if actor != item.controller or not optional_result_usage_available(host.state, binding):
            raise ValueError("Optional trigger result is unavailable to this controller")
        if TriggerLimitSpec.from_dict(program.trigger_limit).schema_version == CAST_COLOR_LIFE_LIMIT_VERSION:
            _accept_cast_color_life(host, item, actor, program, effect, children)
            return None
        return cls(operation, host.state.turn_sequence, cls.measure(host, actor, operation))

    def finish(self, host, item, actor):
        if self.turn != host.state.turn_sequence:
            raise ValueError("Optional result crossed turn boundary")
        if self.operation in {"draw", "life", "create_token", "copy_stack_item"}:
            if self.measure(host, actor, self.operation) <= self.before:
                return
        commit_optional_result_usage(host, item, actor)

    def to_dict(self) -> dict[str, Any]:
        return {"operation": self.operation, "turn": self.turn, "before": self.before}

    @classmethod
    def from_dict(cls, value: Any) -> "OptionalActionObservation":
        if not isinstance(value, Mapping) or set(value) != {"operation", "turn", "before"}:
            raise ValueError("Optional action observation fields are closed")
        operation, turn, before = value["operation"], value["turn"], value["before"]
        if type(operation) is not str or not operation or type(turn) is not int or type(before) is not int or before < 0:
            raise ValueError("Optional action observation values are invalid")
        return cls(operation, turn, before)


def trigger_usage_plan(state: Any, source: Any, program: Any, pending: Any, *, grant=None) -> TriggerUsagePlan | None:
    """Read captured use and accepted batch claims without mutating LKI."""
    from ..ability_fragments import GRANTED_TRIGGER_PROVIDER_VERSION
    from ..activation_usage import trigger_usage_available
    spec=TriggerLimitSpec.from_dict(program.trigger_limit)
    validate_program_trigger_limit(program)
    if spec.schema_version in _OPTIONAL_RESULT_LIMIT_VERSIONS:
        # CR 603.2h counts the action taken by this controller, never an
        # earlier controller's use or an uncommitted pending occurrence.
        if not _optional_result_available(state, source.logical_object_id, program.key, controller=source.controller):
            return None
        return TriggerUsagePlan(None, allows_multipliers=True)
    live=state.cards.get(source.object_id)
    current=live is not None and live.logical_object_id==source.logical_object_id
    if spec.schema_version == 1:
        ability_id = program.ability_id
        if grant is not None and grant.schema_version == GRANTED_TRIGGER_PROVIDER_VERSION:
            if grant.granting_source is None:
                raise ValueError("A limited ability grant needs its bound provider")
            ability_id = f"grant:{program.key}:{grant.granting_source.logical_object_id}"
        return (TriggerUsagePlan(live, ability_id=ability_id) if current and trigger_usage_available(live,
            ability_id=ability_id, turn_sequence=state.turn_sequence) else None)
    if not trigger_usage_available(source,ability_id=program.ability_id,turn_sequence=state.turn_sequence):return None
    for item in pending:
        claim=_pending_usage(item)
        if claim is None:
            if item.semantic_key==program.key and item.source_object_id==source.object_id:
                raise ValueError('Pending departure trigger is missing its event-source usage claim')
            continue
        if claim['turn_sequence']>state.turn_sequence:raise ValueError('Pending trigger usage belongs to a future turn')
        if (claim['object_id']==source.object_id and claim['logical_object_id']==source.logical_object_id
                and claim['program_key']==program.key and claim['ability_id']!=program.ability_id):
            raise ValueError('Pending trigger usage has a different ability identity')
        if (claim['object_id']==source.object_id and claim['logical_object_id']==source.logical_object_id
                and claim['program_key']==program.key and claim['ability_id']==program.ability_id
                and claim['turn_sequence']==state.turn_sequence):return None
    if current and not trigger_usage_available(live,ability_id=program.ability_id,turn_sequence=state.turn_sequence):return None
    return TriggerUsagePlan(live if current else None)

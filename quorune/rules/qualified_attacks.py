"""Seal public attack qualifications and require their declared capability."""

from collections.abc import Mapping
from types import SimpleNamespace

from ..object_query import exact_numeric_characteristic
from ..qualified_attack_model import (
    ATTACK_FACT_PREFIX, ATTACK_FACT_COLLECTIONS, ATTACK_FACT_BOOLEANS, ATTACK_FACT_NUMBERS,
    ATTACK_FACT_EQUAL_POWER_TOUGHNESS,
    ATTACK_RECIPIENT_KIND_FIELD, QUALIFIED_ATTACK_CAPABILITY, QUALIFIED_ATTACK_FULL_STATS_VERSION,
    defended_player_condition, defended_player_or_planeswalker_condition,
    qualified_attack_facts_version, qualified_player_defense_condition,
    OPPOSING_PLAYER_ATTACK_PROGRAM_TEMPLATE, opposing_player_attack_condition, source_attacks_battle_condition,
)
from ..replacement.immutable import FrozenMap, thaw_value


FIRST_SOURCE_ATTACK_FIELD = "first_source_declared_attack_this_turn"
FIRST_SOURCE_ATTACK_VARIANT = "first_source_attack_extra_combat"
FIRST_SOURCE_ATTACK_BINDING_TEMPLATE = "fixed-counter-first-source-attack-extra-combat-v1"
FIRST_SOURCE_ATTACK_PROGRAM_TEMPLATE = FIRST_SOURCE_ATTACK_BINDING_TEMPLATE.replace(
    "fixed-counter-", "fixed-typed-effect-", 1,
)
FIRST_SOURCE_ATTACK_HISTORY_CAPABILITY = "condition.history.fixed_public_query"
FIRST_PHASE_ATTACK_FIELD = "first_actual_combat_phase_of_turn"
FIRST_PHASE_ATTACK_TEMPLATE = "first-phase-attack-extra-combat-v1"
FIRST_PHASE_ATTACK_BINDING_TEMPLATE = f"fixed-counter-{FIRST_PHASE_ATTACK_TEMPLATE}"


def _first_source_attack_leaf():
    return {"field": FIRST_SOURCE_ATTACK_FIELD, "op": "eq", "value": True}


def first_source_attack_condition():
    return {"all": [{"field": "card", "op": "eq", "value": "$source.ref"}, _first_source_attack_leaf()]}


def first_attack_delirium_state():
    from ..continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec, FixedPublicStateFact

    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST,
        fact=FixedPublicStateFact.CONTROLLER_GRAVEYARD_DISTINCT_CARD_TYPES, amount=4, schema_version=4,
    )


def first_attack_delirium_condition():
    from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD

    return {"all": [
        first_source_attack_condition(),
        {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "truthy", "value": True,
         "condition": first_attack_delirium_state().to_dict()},
    ]}


def first_source_declared_attack_holds(host, condition, context, source):
    from ..attack_transition_model import AttackTransitionEvent
    from ..turn_history import current_turn_history_events

    if thaw_value(condition) != _first_source_attack_leaf() or condition["value"] is not True:
        raise ValueError("A first source attack needs its exact declaration condition")
    if context.get("card") != source.ref or "attack_transition" not in context:
        return False
    transition = AttackTransitionEvent.from_dict(context.get("attack_transition"))
    if (transition.turn_sequence != host.state.turn_sequence or transition.transition_id != context.get("event_id")
            or not any(assignment.attacker_object_id == source.object_id for assignment in transition.assignments)
            or not any(participant.object_id == source.object_id and participant.logical_object_id == source.logical_object_id
                       and participant.reference == source.ref for participant in transition.participants)):
        return False
    events = current_turn_history_events(host.state.turn_history, turn_sequence=transition.turn_sequence, kind="creature_attacked")
    return sum(event.object_incarnation == source.logical_object_id for event in events) == 1


def _mentions_attack_condition(condition, field):
    if isinstance(condition, Mapping):
        return condition.get("field") == field or any(
            _mentions_attack_condition(child, field) for child in condition.values()
        )
    return isinstance(condition, (tuple, list)) and any(_mentions_attack_condition(child, field) for child in condition)


def _first_source_attack_dependencies(program):
    from ..extra_combat_model import (
        DELIRIUM_TARGET_COMBAT_CAPABILITY, MOST_LIFE_ATTACK_COMBAT_CAPABILITY, SOURCE_SAMURAI_COMBAT_CAPABILITY,
        ExtraCombatUntap, extra_combat_effect, extra_combat_effect_capabilities, main_combat_target,
    )
    from .attacked_player_life import MOST_LIFE_ATTACK_COVERAGE, first_most_life_attack_condition

    condition = thaw_value(program.event_condition)
    coverage = set(program.coverage)
    most_life = (MOST_LIFE_ATTACK_COVERAGE in coverage
                 or MOST_LIFE_ATTACK_COMBAT_CAPABILITY in getattr(program, "capability_dependencies", ()))
    declared = set(program.capability_dependencies)
    if DELIRIUM_TARGET_COMBAT_CAPABILITY in declared:
        expected, mode = first_attack_delirium_condition(), ExtraCombatUntap.DELIRIUM_TARGET_CREATURE
    elif SOURCE_SAMURAI_COMBAT_CAPABILITY in declared:
        expected, mode = first_source_attack_condition(), ExtraCombatUntap.SOURCE_AND_CONTROLLED_SAMURAI
    elif most_life:
        expected, mode = first_most_life_attack_condition(), ExtraCombatUntap.MOST_LIFE_ATTACKING_CREATURES
    else:
        expected, mode = first_source_attack_condition(), ExtraCombatUntap.CONTROLLED_CREATURES
    delirium = mode is ExtraCombatUntap.DELIRIUM_TARGET_CREATURE
    target = main_combat_target() if delirium else None
    effect = extra_combat_effect(mode)
    if (program.event != "creature.attacks" or getattr(program, "active_zone", None) != "battlefield"
            or condition != expected or condition["all"][1]["value"] is not True
            or most_life and (condition["all"][2]["value"] is not True or MOST_LIFE_ATTACK_COVERAGE not in coverage)
            or thaw_value(getattr(program, "effects", ())) != [effect]
            or thaw_value(program.target_schema) != target or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or ("intervening_condition" in coverage) != (most_life or delirium)):
        raise ValueError("First source attack extra combat requires its complete declaration and typed untap result")
    return (FIRST_SOURCE_ATTACK_HISTORY_CAPABILITY, "trigger.event.normalized_public_action",
            "trigger.placement.apnap", *extra_combat_effect_capabilities(effect))


def delirium_target_combat_program_is_closed(program):
    from ..extra_combat_model import DELIRIUM_TARGET_COMBAT_CAPABILITY

    if DELIRIUM_TARGET_COMBAT_CAPABILITY not in program.capability_dependencies:
        return False
    try:
        required = _first_source_attack_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return set(required) <= set(program.capability_dependencies)


def first_attack_delirium_recheck(host, program, *, context, controller):
    from ..errors import GameRuleError
    from ..extra_combat_model import DELIRIUM_TARGET_COMBAT_CAPABILITY

    if DELIRIUM_TARGET_COMBAT_CAPABILITY not in program.capability_dependencies:
        return None
    original_controller = context.get("intervening_condition_controller")
    copy_from = context.get("copied_from_stack")
    if (not delirium_target_combat_program_is_closed(program)
            or type(controller) is not str or controller not in host.state.players
            or type(original_controller) is not str or original_controller not in host.state.players
            or (copy_from is None and controller != original_controller)
            or (copy_from is not None and (type(copy_from) is not str or not copy_from))):
        raise GameRuleError("Delirium combat lost its registered trigger or controller")
    subject = SimpleNamespace(controller=controller, counters={})
    return host._fixed_public_state_condition_holds(subject, first_attack_delirium_state())


def first_phase_attack_leaf():
    return {"field": FIRST_PHASE_ATTACK_FIELD, "op": "eq", "value": True}


def first_phase_attack_condition(mode):
    from ..attack_batch_model import ATTACK_BATCH_CONDITION, QualifiedAttackBatchSpec
    from ..extra_combat_model import ExtraCombatUntap
    from ..object_predicate import ObjectQuerySpec

    if mode is ExtraCombatUntap.FIRST_PHASE_ATTACKERS_FIRST_STRIKE:
        query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
        batch = QualifiedAttackBatchSpec(query)
        return {"all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            first_phase_attack_leaf(),
            {"field": ATTACK_BATCH_CONDITION, "op": "gte", "value": 1, "attack_batch": batch.to_dict()},
        ]}
    return {"all": [
        {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"},
        first_phase_attack_leaf(),
    ]}


def first_phase_attack_binding_capabilities(mode):
    from ..attack_batch_model import QUALIFIED_ATTACK_BATCH_CAPABILITY
    from ..extra_combat_model import ExtraCombatUntap, FIRST_PHASE_ATTACK_COMBAT_CAPABILITY

    scope = (QUALIFIED_ATTACK_BATCH_CAPABILITY
             if mode is ExtraCombatUntap.FIRST_PHASE_ATTACKERS_FIRST_STRIKE
             else "attachment.reference.current_or_lki")
    return FIRST_PHASE_ATTACK_COMBAT_CAPABILITY, FIRST_SOURCE_ATTACK_HISTORY_CAPABILITY, scope


def first_phase_attack_holds(host, condition, context):
    from ..attack_transition_model import AttackTransitionEvent

    if thaw_value(condition) != first_phase_attack_leaf() or condition["value"] is not True:
        raise ValueError("First-phase combat needs its exact occurrence condition")
    state = host.state
    history = state.turn_history
    if (state.phase != "combat" or history is None or history.turn_sequence != state.turn_sequence
            or history.combat_phases_started != 1):
        return False
    event = AttackTransitionEvent.from_dict(context.get("attack_transition"))
    return (bool(event.assignments) and event.turn_sequence == state.turn_sequence
            and event.active_player == state.active_player and event.transition_id == context.get("event_id"))


def first_phase_attack_runtime_dependencies(program):
    from ..extra_combat_model import (
        ExtraCombatUntap, FIRST_PHASE_ATTACK_COMBAT_CAPABILITY,
        decode_extra_combat_effect, extra_combat_effect_capabilities, uses_first_phase_attack_combat,
    )
    from .effect_shape_walkers import nested_effects

    effects = getattr(program, "effects", ())
    if (FIRST_PHASE_ATTACK_COMBAT_CAPABILITY not in getattr(program, "capability_dependencies", ())
            and not _mentions_attack_condition(program.event_condition, FIRST_PHASE_ATTACK_FIELD)
            and not any(map(uses_first_phase_attack_combat, nested_effects(effects)))):
        return ()
    if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or len(effects) != 1 or not uses_first_phase_attack_combat(effects[0])
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None):
        raise ValueError("First-phase extra combat needs its original untargeted declaration trigger")
    mode = decode_extra_combat_effect(effects[0])
    grouped = mode is ExtraCombatUntap.FIRST_PHASE_ATTACKERS_FIRST_STRIKE
    coverage = set(program.coverage)
    if (FrozenMap(program.event_condition or {}) != FrozenMap(first_phase_attack_condition(mode))
            or "intervening_condition" not in coverage or grouped != ("one_or_more_event_batch" in coverage)):
        raise ValueError("First-phase extra combat lost its declaration, timing or untap scope")
    binding = first_phase_attack_binding_capabilities(mode)
    return tuple(dict.fromkeys((*binding, "trigger.event.normalized_public_action", "trigger.placement.apnap",
                               *extra_combat_effect_capabilities(effects[0]))))


def first_phase_attack_recheck(host, program, context):
    from ..extra_combat_model import FIRST_PHASE_ATTACK_COMBAT_CAPABILITY

    if FIRST_PHASE_ATTACK_COMBAT_CAPABILITY not in program.capability_dependencies:
        return None
    if not set(first_phase_attack_runtime_dependencies(program)) <= set(program.capability_dependencies):
        raise ValueError("First-phase extra combat lost its registered declaration trigger")
    return first_phase_attack_holds(host, first_phase_attack_leaf(), context)


def attack_characteristic_context(host, card):
    """Read after declaration; callers seal all occurrences before discovery."""
    version = qualified_attack_facts_version(getattr(host.state, 'qualified_attack_facts_version', None))
    if version is None:
        return {}
    row = host._public_object_query_result(card)
    power, toughness = row.effective_power, row.effective_toughness
    if version == QUALIFIED_ATTACK_FULL_STATS_VERSION:
        effective = host._effective_card_data(card)
        power = exact_numeric_characteristic(card, effective, "power")
        toughness = exact_numeric_characteristic(card, effective, "toughness")
    facts = {name: list(getattr(row, name)) for name in ATTACK_FACT_COLLECTIONS - {'counter_names'}}
    facts.update({name: getattr(row, name) for name in ATTACK_FACT_BOOLEANS - {'monstrous'}})
    facts.update(version=1, power=power, toughness=toughness,
        monstrous=row.monstrous_value is not None,
        counter_names=sorted(name for name, amount in row.counters.items() if amount > 0),
        total_counters=sum(row.counters.values()))
    return {ATTACK_FACT_PREFIX + name: value for name, value in facts.items()}


def _has_defended_recipient_scope(condition, expected):
    if condition == expected:
        return True
    return (isinstance(condition, Mapping) and set(condition) == {'all'}
            and isinstance(condition['all'], (list, tuple))
            and any(_has_defended_recipient_scope(child, expected) for child in condition['all']))


def qualified_player_defense_is_closed(condition) -> bool:
    if not isinstance(condition, Mapping) or set(condition) != {'all'}:
        return False
    clauses = condition['all']
    if not isinstance(clauses, (list, tuple)) or len(clauses) != 5 or not isinstance(clauses[-1], Mapping):
        return False
    minimum = clauses[-1].get('value')
    return type(minimum) is int and minimum >= 0 and FrozenMap(condition) == FrozenMap(qualified_player_defense_condition(minimum))


def declared_defender_scope_is_closed(condition) -> bool:
    return isinstance(condition, Mapping) and thaw_value(condition) in (
        defended_player_condition(), defended_player_or_planeswalker_condition(),
    )


def _opposing_player_attack_is_closed(condition) -> bool:
    if not isinstance(condition, Mapping):
        return False
    raw = thaw_value(condition)
    return raw == opposing_player_attack_condition() or (
        raw == opposing_player_attack_condition(with_counter=True)
        and all(type(row["value"]) is int for row in raw["all"][2:])
    )


def qualified_attack_runtime_dependencies(program):
    from .event_subscriptions import FixedEventSubscriptionSet
    from .attacked_player_life import MOST_LIFE_ATTACK_COVERAGE, MOST_LIFE_ATTACK_BINDING_TEMPLATE

    if first_phase := first_phase_attack_runtime_dependencies(program):
        return first_phase

    template = getattr(program, "provenance", {}).get("template_id")
    if (_mentions_attack_condition(program.event_condition, FIRST_SOURCE_ATTACK_FIELD)
            or MOST_LIFE_ATTACK_COVERAGE in getattr(program, "coverage", ()) or template in {
                FIRST_SOURCE_ATTACK_PROGRAM_TEMPLATE,
                MOST_LIFE_ATTACK_BINDING_TEMPLATE.replace("fixed-counter-", "fixed-typed-effect-", 1),
            }):
        return _first_source_attack_dependencies(program)
    opposing = _opposing_player_attack_is_closed(program.event_condition)
    opposing_template = (getattr(program, "provenance", {}).get("template_id")
                         == OPPOSING_PLAYER_ATTACK_PROGRAM_TEMPLATE)
    if opposing or opposing_template:
        if not opposing or not opposing_template or (
            (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or program.target_schema is not None or program.cost_schema is not None
        ):
            raise ValueError("Opposing player attacks require the exact singular declared opponent frame")
        return (QUALIFIED_ATTACK_CAPABILITY,)
    subscriptions=FixedEventSubscriptionSet.from_condition(program.event_condition)
    if subscriptions is not None:
        required=set()
        for subscription in subscriptions.subscriptions:
            branch=SimpleNamespace(event=subscription.event,event_condition=subscription.condition)
            required.update(qualified_attack_runtime_dependencies(branch))
        return tuple(sorted(required))
    found = False
    version = False
    recipient_scope = None
    def visit(value):
        nonlocal found, version, recipient_scope
        if isinstance(value, Mapping):
            field = value.get('field')
            if field == ATTACK_RECIPIENT_KIND_FIELD:
                battle_scope = source_attacks_battle_condition()
                if thaw_value(value) == battle_scope["all"][-1]:
                    if program.event != "creature.attacks" or thaw_value(program.event_condition) != battle_scope:
                        raise ValueError("A battle-attack condition requires the source's own declared attack")
                elif thaw_value(value) == defended_player_condition()['all'][1]:
                    if program.event != 'creature.attacks':
                        raise ValueError('The player recipient requires an actual declared attack')
                    if thaw_value(program.event_condition) == defended_player_condition():
                        recipient_scope = defended_player_condition()
                    elif not qualified_player_defense_is_closed(program.event_condition):
                        raise ValueError('Attacks on the source controller require an exact player-recipient filter')
                else:
                    recipient_scope = defended_player_or_planeswalker_condition()
                    if thaw_value(value) != recipient_scope['all'][1]:
                        raise ValueError('Declared defender kind requires the closed player-or-planeswalker filter')
            if isinstance(field, str) and field.startswith(ATTACK_FACT_PREFIX):
                found = True
                if set(value) != {'field', 'op', 'value'}:
                    raise ValueError('Attacker characteristic conditions have a closed field set')
                name = field.removeprefix(ATTACK_FACT_PREFIX); op = value['op']; expected = value['value']
                if name == 'version':
                    if op != 'eq' or type(expected) is not int or expected != 1:
                        raise ValueError('Attacker characteristics require version1')
                    version = True
                elif name in ATTACK_FACT_COLLECTIONS:
                    if op not in {'contains_any', 'eq'} or not isinstance(expected, (tuple, list)) or any(type(v) is not str for v in expected):
                        raise ValueError('Attacker collection conditions require fixed string sets')
                elif name in ATTACK_FACT_BOOLEANS:
                    if op != 'eq' or type(expected) is not bool:
                        raise ValueError('Attacker state conditions require exact booleans')
                elif field == ATTACK_FACT_EQUAL_POWER_TOUGHNESS:
                    if op != 'eq' or expected is not True:
                        raise ValueError('Equal attacker power and toughness requires the closed comparison')
                elif name in ATTACK_FACT_NUMBERS:
                    if op not in {'gte', 'lte', 'eq'} or type(expected) is not int:
                        raise ValueError('Attacker numeric conditions require fixed integer comparisons')
                else:
                    raise ValueError('Unknown attacker characteristic field')
            for child in value.values(): visit(child)
        elif isinstance(value, (tuple, list)):
            for child in value: visit(child)
    visit(program.event_condition)
    if found and (not version or program.event != 'creature.attacks'):
        raise ValueError('Qualified attacker conditions require a versioned declared-attack occurrence')
    if recipient_scope is not None and (program.event != 'creature.attacks'
            or not _has_defended_recipient_scope(thaw_value(program.event_condition), recipient_scope)):
        raise ValueError('Declared defender kind requires the source controller as the defending player')
    return (QUALIFIED_ATTACK_CAPABILITY,) if found or recipient_scope is not None else ()


def qualified_attack_defender_condition_is_closed(event,condition):
    """One controlled, versioned attack occurrence supplies one defending player."""
    from .event_subscriptions import FixedEventSubscriptionSet
    if event!='creature.attacks':return False
    try:
        if FixedEventSubscriptionSet.from_condition(condition) is not None:return False
        required=qualified_attack_runtime_dependencies(SimpleNamespace(event=event,event_condition=condition))
        return QUALIFIED_ATTACK_CAPABILITY in required and _has_defended_recipient_scope(thaw_value(condition),
            {'field':'controller','op':'eq','value':'$source.controller'})
    except (TypeError,ValueError,KeyError):return False

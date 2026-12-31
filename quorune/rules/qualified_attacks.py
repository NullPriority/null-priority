"""Seal public attack qualifications and require their declared capability."""

from collections.abc import Mapping
from types import SimpleNamespace

from ..native_rules import native
from ..object_query import exact_numeric_characteristic
from ..qualified_attack_model import (
    ATTACK_FACT_PREFIX, ATTACK_FACT_COLLECTIONS, ATTACK_FACT_BOOLEANS, ATTACK_FACT_NUMBERS,
    ATTACK_FACT_EQUAL_POWER_TOUGHNESS,
    ATTACK_RECIPIENT_KIND_FIELD, QUALIFIED_ATTACK_CAPABILITY, QUALIFIED_ATTACK_FULL_STATS_VERSION,
    QUALIFIED_ATTACK_EFFECTIVE_KEYWORDS_VERSION, defended_player_condition, defended_player_or_planeswalker_condition,
    qualified_attack_facts_version, qualified_player_defense_condition,
    OPPOSING_PLAYER_ATTACK_PROGRAM_TEMPLATE, opposing_player_attack_condition, source_attacks_battle_condition,
)
from ..replacement.immutable import FrozenMap, thaw_value


NO_OTHER_DINOSAUR_CAPABILITY = "trigger.attack.intervening_if_no_other_dinosaur_stun_counter"
NO_OTHER_DINOSAUR_FIELD = "declared_without_other_controlled_dinosaur"


def no_other_dinosaur_attack_condition():
    return {"all": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": NO_OTHER_DINOSAUR_FIELD, "op": "eq", "value": True},
    ]}


def controlled_dinosaur_ids(host, controller):
    """Capture effective subtypes of all controlled permanents, including nonattackers."""
    return frozenset(
        card.object_id for card in host.state.cards.values()
        if card.zone == "battlefield" and not card.phased_out and card.controller == controller
        and "dinosaur" in host._public_object_query_result(card).subtypes
    )


def _uses_dinosaur_absence(value):
    if isinstance(value, Mapping):
        return value.get("field") == NO_OTHER_DINOSAUR_FIELD or any(
            _uses_dinosaur_absence(child) for child in value.values()
        )
    return isinstance(value, (tuple, list)) and any(_uses_dinosaur_absence(child) for child in value)


FIRST_SOURCE_ATTACK_FIELD = "first_source_declared_attack_this_turn"
FIRST_SOURCE_ATTACK_VARIANT = "first_source_attack_extra_combat"
FIRST_SOURCE_ATTACK_BINDING_TEMPLATE = "fixed-counter-first-source-attack-extra-combat-v1"
FIRST_SOURCE_ATTACK_PROGRAM_TEMPLATE = FIRST_SOURCE_ATTACK_BINDING_TEMPLATE.replace(
    "fixed-counter-", "fixed-typed-effect-", 1,
)
FIRST_SOURCE_ATTACK_HISTORY_CAPABILITY = "condition.history.fixed_public_query"

SOURCE_ATTACK_POWER_STATS_CAPABILITY = "trigger.condition.source_attack_controller_creature_power"
SOURCE_ATTACK_POWER_STATS_TEMPLATE = "fixed-counter-source-attack-public-power-stat-v1"
SOURCE_ATTACK_POWER_STATS_DEPENDENCIES = (
    SOURCE_ATTACK_POWER_STATS_CAPABILITY, "condition.creature.fixed_numeric_exists",
    "trigger.condition.fixed_public_state", "trigger.event.normalized_public_action", "trigger.placement.apnap",
    "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
)


def source_attack_power_stats_condition(minimum):
    from ..continuous_conditions import (
        FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, FixedPublicStateConditionKind, FixedPublicStateConditionSpec,
    )
    from ..object_predicate import ObjectQuerySpec
    from ..target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison

    predicate = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
        numeric_characteristic=TargetNumericCharacteristicSpec(
            TargetNumericCharacteristic.POWER, TargetNumericComparison.AT_LEAST, minimum,
        ))
    condition = FixedPublicStateConditionSpec(FixedPublicStateConditionKind.CONTROLLER_CREATURE_NUMERIC_EXISTS,
                                             predicate=predicate, schema_version=5)
    return {"all": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "truthy", "value": True,
         "condition": condition.to_dict()},
    ]}


def _source_attack_power_stats_dependencies(program):
    from ..continuous_conditions import FixedPublicStateConditionSpec

    condition = thaw_value(program.event_condition)
    try:
        condition_leaf = FixedPublicStateConditionSpec.from_dict(condition["all"][1]["condition"])
        numeric = condition_leaf.predicate.numeric_characteristic
        closed = condition == source_attack_power_stats_condition(numeric.value)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        closed = False
    if (not closed or not native.source_attack_power_program_scope(program)
            or not native.source_attack_power_stat_is_closed(program.effects)):
        raise ValueError("A source attack power result requires its original occurrence-only condition and fixed self stats")
    return SOURCE_ATTACK_POWER_STATS_DEPENDENCIES


def _first_source_attack_leaf():
    return {"field": FIRST_SOURCE_ATTACK_FIELD, "op": "eq", "value": True}


def first_source_attack_condition():
    return {"all": [{"field": "card", "op": "eq", "value": "$source.ref"}, _first_source_attack_leaf()]}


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


def _mentions_first_source_attack(condition):
    if isinstance(condition, Mapping):
        return condition.get("field") == FIRST_SOURCE_ATTACK_FIELD or any(
            _mentions_first_source_attack(child) for child in condition.values()
        )
    return isinstance(condition, (tuple, list)) and any(_mentions_first_source_attack(child) for child in condition)


def _first_source_attack_dependencies(program):
    from ..extra_combat_model import (
        MOST_LIFE_ATTACK_COMBAT_CAPABILITY, ExtraCombatUntap, decode_extra_combat_effect,
        extra_combat_effect, extra_combat_effect_capabilities,
    )
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .attacked_player_life import MOST_LIFE_ATTACK_COVERAGE, first_most_life_attack_condition

    condition = thaw_value(program.event_condition)
    coverage = set(program.coverage)
    most_life = (MOST_LIFE_ATTACK_COVERAGE in coverage
                 or MOST_LIFE_ATTACK_COMBAT_CAPABILITY in getattr(program, "capability_dependencies", ()))
    expected = first_most_life_attack_condition() if most_life else first_source_attack_condition()
    mode = ExtraCombatUntap.MOST_LIFE_ATTACKING_CREATURES if most_life else ExtraCombatUntap.CONTROLLED_CREATURES
    effects = getattr(program, "effects", ())
    if not most_life and len(effects) == 1 and decode_extra_combat_effect(effects[0]) is ExtraCombatUntap.SOURCE_AND_CONTROLLED_SAMURAI:
        if CURRENT_ABILITY_FRAGMENT_COVERAGE not in coverage:
            raise ValueError("Samurai extra combat requires the current original attack ability")
        mode = ExtraCombatUntap.SOURCE_AND_CONTROLLED_SAMURAI
    effect = extra_combat_effect(mode)
    if (program.event != "creature.attacks" or getattr(program, "active_zone", None) != "battlefield"
            or condition != expected or condition["all"][1]["value"] is not True
            or most_life and (condition["all"][2]["value"] is not True or MOST_LIFE_ATTACK_COVERAGE not in coverage)
            or thaw_value(getattr(program, "effects", ())) != [effect]
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or ("intervening_condition" in coverage) != most_life):
        raise ValueError("First source attack extra combat requires its complete declaration and typed untap result")
    return (FIRST_SOURCE_ATTACK_HISTORY_CAPABILITY, "trigger.event.normalized_public_action",
            "trigger.placement.apnap", *extra_combat_effect_capabilities(effect))


def attack_characteristic_context(host, card):
    """Read after declaration; callers seal all occurrences before discovery."""
    version = qualified_attack_facts_version(getattr(host.state, 'qualified_attack_facts_version', None))
    if version is None:
        return {}
    row = host._public_object_query_result(card)
    power, toughness = row.effective_power, row.effective_toughness
    facts = {name: list(getattr(row, name)) for name in ATTACK_FACT_COLLECTIONS - {'counter_names'}}
    if version >= QUALIFIED_ATTACK_FULL_STATS_VERSION:
        effective = host._effective_card_data(card)
        if version >= QUALIFIED_ATTACK_EFFECTIVE_KEYWORDS_VERSION:
            # The cycle-safe public query stops at color. Reuse the effective
            # stats read to capture grants and losses once, before discovery.
            facts["keywords"] = [str(keyword).casefold() for keyword in effective.get("keywords", ())]
        power = exact_numeric_characteristic(card, effective, "power")
        toughness = exact_numeric_characteristic(card, effective, "toughness")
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

    template = getattr(program, "provenance", {}).get("template_id")
    if (_uses_dinosaur_absence(program.event_condition)
            or NO_OTHER_DINOSAUR_CAPABILITY in getattr(program, "capability_dependencies", ())):
        condition = thaw_value(program.event_condition)
        if (condition != no_other_dinosaur_attack_condition() or condition["all"][1]["value"] is not True
                or program.event != "creature.attacks" or program.active_zone != "battlefield"
                or program.target_schema is not None or program.cost_schema is not None or program.handlers
                or "intervening_condition" in getattr(program, "coverage", ())
                or thaw_value(program.effects) != [{"op": "place_counters", "card": "$source.zone_object",
                                                   "counter": "stun", "amount": 1, "source": "$source"}]
                or type(program.effects[0]["amount"]) is not int):
            raise ValueError("A declaration without another Dinosaur requires one source stun counter")
        return (NO_OTHER_DINOSAUR_CAPABILITY, "counter.producer.fixed_effect",
                "trigger.event.normalized_public_action", "trigger.placement.apnap")
    scoped = SOURCE_ATTACK_POWER_STATS_TEMPLATE.replace("fixed-counter-", "fixed-typed-effect-", 1)
    if (scoped in str(template or "").split("+")
            or SOURCE_ATTACK_POWER_STATS_CAPABILITY in getattr(program, "capability_dependencies", ())):
        return _source_attack_power_stats_dependencies(program)
    if (_mentions_first_source_attack(program.event_condition)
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

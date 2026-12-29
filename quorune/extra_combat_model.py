from __future__ import annotations

"""Closed untap follow-ups and replay state for an additional combat."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Mapping

from .keyword_capability_model import FIXED_KEYWORD_CAPABILITIES
from .rules.main_phase_combat_model import (
    INSERTED_MAIN_COUNT_FIELD, LATER_MAIN_PHASE_FIELD, decode_inserted_main_phase_count,
    later_main_phase_context as _main_phase_context,
)


EXTRA_COMBAT_FOLLOWUP_FIELD = "extra_combat_after_untap"
EXTRA_COMBAT_CAPABILITY = "turn.phase.extra_combat_after_current"
EXTRA_COMBAT_OTHER_CREATURES_CAPABILITY = "turn.phase.extra_combat_after_other_creature_untap"
EXTRA_COMBAT_MECHANIC = "fixed-extra-combat-after-untap"
EXTRA_COMBAT_PHASES_FIELD = "extra_combat_phases"
PAID_ATTACKING_COMBAT_CAPABILITY = "turn.phase.extra_combat_after_paid_attacker_untap"
CONTROLLED_UNTAP_COMBAT_CAPABILITY = "turn.phase.combat_and_main_after_controlled_creature_untap"
CONTROLLED_UNTAP_COMBAT_MECHANIC = "fixed-combat-and-main-after-controlled-creature-untap"
ATTACKING_CREATURES_VERSION = 4
ATTACKING_KEYWORDS_COMBAT_VERSION = 7
ATTACKING_KEYWORDS_COMBAT_MECHANIC = "fixed-attacking-keywords-extra-combat"
ATTACKING_COMBAT_KEYWORDS = ("Trample", "Lifelink", "Haste")
MOST_LIFE_ATTACKING_CREATURES_VERSION = 6
MOST_LIFE_ATTACK_COMBAT_CAPABILITY = "turn.phase.extra_combat_after_first_most_life_attack"
CONTROLLED_CREATURES_MAIN_PAIR_VERSION = 5
CONTROLLED_KEYWORDS_MAIN_PAIR_VERSION = 15
CONTROLLED_MAIN_COMBAT_KEYWORDS = ("First Strike", "Vigilance")
EQUIPPED_FIRST_COMBAT_VERSION = 8
EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_VERSION = 12
FIRST_ATTACK_EXTRA_COMBAT_VERSION = 9
POWER_DAMAGE_EXTRA_COMBAT_VERSION = 10
SOURCE_AND_SAMURAI_EXTRA_COMBAT_VERSION = 11
MODIFIED_ATTACK_EXTRA_COMBAT_VERSION = 13
MODIFIED_ATTACK_EXTRA_COMBAT_CAPABILITY = "turn.phase.extra_combat_after_limited_modified_attack"
MODIFIED_ATTACK_EXTRA_COMBAT_TEMPLATE = "qualified-modified-attack-extra-combat-v1"
SOURCE_AND_SAMURAI_EXTRA_COMBAT_TEMPLATE = "first-source-attack-samurai-extra-combat-v1"
FIRST_ATTACK_EXTRA_COMBAT_CAPABILITY = "turn.phase.first_attack_untap_first_strike_extra_combat"
POWER_DAMAGE_EXTRA_COMBAT_CAPABILITY = "turn.phase.first_own_combat_power_damage_untap"
_FIRST_COMBAT_COMMON = (EXTRA_COMBAT_CAPABILITY, "permanent.tap_state.fixed_set",
                        "trigger.effect.fixed_event", "trigger.placement.apnap")
FIRST_ATTACK_EXTRA_COMBAT_DEPENDENCIES = (
    FIRST_ATTACK_EXTRA_COMBAT_CAPABILITY, *_FIRST_COMBAT_COMMON, "trigger.event.normalized_public_action",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
)
POWER_DAMAGE_EXTRA_COMBAT_DEPENDENCIES = (
    POWER_DAMAGE_EXTRA_COMBAT_CAPABILITY, *_FIRST_COMBAT_COMMON, "trigger.event.normalized_damage",
)
EQUIPPED_FIRST_COMBAT_FIELD = "first_combat_equipped_attacker"
FIRST_COMBAT_PHASE_FIELD = "first_combat_phase_this_turn"
EQUIPPED_FIRST_COMBAT_CAPABILITY = "turn.phase.extra_combat_after_first_equipped_attack"
EQUIPPED_FIRST_COMBAT_TEMPLATE = "equipped-first-combat-phase-extra-combat-v1"
EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_TEMPLATE = "equipped-first-combat-phase-all-attackers-v1"
EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_CAPABILITY = "turn.phase.first_equipped_attack_untap_all_attackers"
EQUIPPED_FIRST_COMBAT_CAPABILITIES = frozenset({
    EQUIPPED_FIRST_COMBAT_CAPABILITY, EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_CAPABILITY,
})


EXTRA_COMBAT_MAIN_CAPABILITY = "turn.phase.extra_combat_and_main_after_main"
EXTRA_COMBAT_MAIN_MECHANIC = "fixed-extra-combat-main-after-untap"


def main_combat_target():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1}


def uses_targeted_main_combat(effect):
    followup = effect.get(EXTRA_COMBAT_FOLLOWUP_FIELD)
    return isinstance(followup, Mapping) and "target_card" in followup


class ExtraCombatUntap(StrEnum):
    SOURCE = "source"
    SOURCE_AND_CONTROLLED_SAMURAI = "source_and_controlled_samurai"
    FIRST_COMBAT_EQUIPPED_ATTACKER = "first_combat_equipped_attacker"
    FIRST_COMBAT_EQUIPPED_ALL_ATTACKERS = "first_combat_equipped_all_attackers"
    TARGET_CREATURE = "target_creature"
    CONTROLLED_CREATURES = "controlled_creatures"
    CONTROLLED_MODIFIED_CREATURES = "controlled_modified_creatures"
    GRANTED_COMBAT_CREATURES = "granted_combat_creatures"
    OTHER_CONTROLLED_CREATURES = "other_controlled_creatures"
    CONTROLLED_CREATURES_IF_OWN_COMBAT = "controlled_creatures_if_own_combat"
    ATTACKING_CREATURES = "attacking_creatures"
    GOAD_ATTACKERS = "goad_attackers"
    ATTACKING_CREATURES_WITH_KEYWORDS = "attacking_creatures_with_keywords"
    MOST_LIFE_ATTACKING_CREATURES = "attacking_creatures_after_most_life_attack"
    CONTROLLED_CREATURES_MAIN_PAIR = "controlled_creatures_main_pair"
    CONTROLLED_KEYWORDS_MAIN_PAIR = "controlled_keywords_main_pair"
    FIRST_ATTACK_WITH_FIRST_STRIKE = "first_combat_attacking_creatures_first_strike"
    POWER_DAMAGE_FIRST_OWN_COMBAT = "power_damage_controlled_untap_and_first_own_combat"


def extra_combat_effect(untap: ExtraCombatUntap) -> dict[str, Any]:
    if untap is ExtraCombatUntap.GOAD_ATTACKERS:
        return {"op": "set_public_tap_state", "tapped": False,
                EXTRA_COMBAT_FOLLOWUP_FIELD: {"schema_version": 14, untap.value: True}}
    if untap is ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ATTACKER:
        from .native_rules import native
        native_first_equipped_combat_effect = native.native_first_equipped_combat_effect

        return native_first_equipped_combat_effect()
    if untap is ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ALL_ATTACKERS:
        return {
            "op": "set_public_tap_state",
            "tapped": False,
            EXTRA_COMBAT_FOLLOWUP_FIELD: {
                "schema_version": EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_VERSION,
                untap.value: True,
            },
        }
    if untap is ExtraCombatUntap.TARGET_CREATURE:
        return {"op": "untap", EXTRA_COMBAT_FOLLOWUP_FIELD: {"schema_version": 2, "target_card": "$target.0"}}
    if untap is ExtraCombatUntap.SOURCE:
        return {
            "op": "untap",
            EXTRA_COMBAT_FOLLOWUP_FIELD: {"schema_version": 1, "source_card": "$source.zone_object"},
        }
    if untap is ExtraCombatUntap.SOURCE_AND_CONTROLLED_SAMURAI:
        return {
            "op": "set_public_tap_state",
            "tapped": False,
            EXTRA_COMBAT_FOLLOWUP_FIELD: {
                "schema_version": SOURCE_AND_SAMURAI_EXTRA_COMBAT_VERSION,
                "source_card": "$source.zone_object",
                "controlled_samurai": True,
            },
        }
    if untap is ExtraCombatUntap.CONTROLLED_MODIFIED_CREATURES:
        return {
            "op": "set_public_tap_state", "tapped": False,
            EXTRA_COMBAT_FOLLOWUP_FIELD: {
                "schema_version": MODIFIED_ATTACK_EXTRA_COMBAT_VERSION, untap.value: True,
            },
        }
    if untap is ExtraCombatUntap.CONTROLLED_CREATURES:
        return {
            "op": "set_public_tap_state",
            "tapped": False,
            EXTRA_COMBAT_FOLLOWUP_FIELD: {"schema_version": 1, "controlled_creatures": True},
        }
    if untap is ExtraCombatUntap.GRANTED_COMBAT_CREATURES:
        return {
            "op": "set_public_tap_state", "tapped": False,
            EXTRA_COMBAT_FOLLOWUP_FIELD: {"schema_version": 2, "untap_at_granted_combat": True},
        }
    if untap is ExtraCombatUntap.OTHER_CONTROLLED_CREATURES:
        return {
            "op": "set_public_tap_state", "tapped": False,
            EXTRA_COMBAT_FOLLOWUP_FIELD: {"schema_version": 2, "exclude_source_card": "$source.zone_object"},
        }
    if untap is ExtraCombatUntap.CONTROLLED_CREATURES_IF_OWN_COMBAT:
        return {
            "op": "set_public_tap_state", "tapped": False,
            EXTRA_COMBAT_FOLLOWUP_FIELD: {"schema_version": 3, "own_combat_only": True},
        }
    if untap is ExtraCombatUntap.ATTACKING_CREATURES:
        return {
            "op": "set_public_tap_state", "tapped": False,
            EXTRA_COMBAT_FOLLOWUP_FIELD: {"schema_version": ATTACKING_CREATURES_VERSION, "attacking_creatures": True},
        }
    if untap is ExtraCombatUntap.ATTACKING_CREATURES_WITH_KEYWORDS:
        return {
            "op": "set_public_tap_state", "tapped": False,
            EXTRA_COMBAT_FOLLOWUP_FIELD: {"schema_version": ATTACKING_KEYWORDS_COMBAT_VERSION, untap.value: True},
        }
    if untap is ExtraCombatUntap.MOST_LIFE_ATTACKING_CREATURES:
        return {
            "op": "set_public_tap_state",
            "tapped": False,
            EXTRA_COMBAT_FOLLOWUP_FIELD: {
                "schema_version": MOST_LIFE_ATTACKING_CREATURES_VERSION, untap.value: True,
            },
        }
    if untap is ExtraCombatUntap.CONTROLLED_CREATURES_MAIN_PAIR:
        return {
            "op": "set_public_tap_state", "tapped": False,
            EXTRA_COMBAT_FOLLOWUP_FIELD: {"schema_version": CONTROLLED_CREATURES_MAIN_PAIR_VERSION, "controlled_creatures_main_pair": True},
        }
    if untap is ExtraCombatUntap.CONTROLLED_KEYWORDS_MAIN_PAIR:
        return {
            "op": "set_public_tap_state", "tapped": False,
            EXTRA_COMBAT_FOLLOWUP_FIELD: {"schema_version": CONTROLLED_KEYWORDS_MAIN_PAIR_VERSION, untap.value: True},
        }
    if untap in {ExtraCombatUntap.FIRST_ATTACK_WITH_FIRST_STRIKE, ExtraCombatUntap.POWER_DAMAGE_FIRST_OWN_COMBAT}:
        version = (FIRST_ATTACK_EXTRA_COMBAT_VERSION if untap is ExtraCombatUntap.FIRST_ATTACK_WITH_FIRST_STRIKE
                   else POWER_DAMAGE_EXTRA_COMBAT_VERSION)
        return {"op": "set_public_tap_state", "tapped": False,
                EXTRA_COMBAT_FOLLOWUP_FIELD: {"schema_version": version, untap.value: True}}
    raise ValueError("Extra combat requires a typed untap scope")


def modified_attack_extra_combat_condition():
    from .attack_batch_model import ATTACK_BATCH_CONDITION, QualifiedAttackBatchSpec
    from .object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec

    spec = QualifiedAttackBatchSpec(ObjectQuerySpec(
        zones=("battlefield",), types_all=("creature",), state_predicate=PermanentStatePredicateSpec(modified=True),
    ))
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": ATTACK_BATCH_CONDITION, "op": "gte", "value": spec.minimum, "attack_batch": spec.to_dict()},
    ]}


def equipped_first_combat_condition():
    from .native_rules import native
    native_first_equipped_combat_condition = native.native_first_equipped_combat_condition

    return native_first_equipped_combat_condition()


def uses_equipped_first_combat(effect):
    return (
        _uses_combat_untap_result(effect, EQUIPPED_FIRST_COMBAT_VERSION, EQUIPPED_FIRST_COMBAT_FIELD)
        or _uses_combat_untap_result(
            effect, EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_VERSION,
            ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ALL_ATTACKERS.value,
        )
    )


def first_combat_phase_holds(state):
    from .native_rules import native
    native_first_combat_phase = native.native_first_combat_phase

    history = state.turn_history
    if history is None:
        return False
    return native_first_combat_phase(history.combat_phase_history_version, history.combat_phases_begun,
                                     state.turn_sequence, history.turn_sequence, state.phase)


def equipped_first_combat_program_dependencies(program):
    if (not EQUIPPED_FIRST_COMBAT_CAPABILITIES.intersection(program.capability_dependencies)
            and not any(uses_equipped_first_combat(effect) for effect in program.effects)):
        return ()
    from .native_rules import native
    native_first_equipped_combat_condition_closed = native.native_first_equipped_combat_condition_closed
    from .ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .replacement.immutable import thaw_value

    if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or len(program.effects) != 1
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"} <= set(program.coverage)
            or not native_first_equipped_combat_condition_closed(thaw_value(program.event_condition), False)
            or not uses_equipped_first_combat(program.effects[0])):
        raise ValueError("First-combat Equipment requires the complete original intervening attack and phase result")
    return (*extra_combat_effect_capabilities(program.effects[0]),
            "trigger.event.normalized_public_action", "trigger.effect.fixed_event", "trigger.placement.apnap")


def _uses_combat_untap_result(value, version, field):
    followup = value.get(EXTRA_COMBAT_FOLLOWUP_FIELD) if isinstance(value, Mapping) else None
    return isinstance(followup, Mapping) and (followup.get("schema_version") == version or field in followup)


def uses_paid_attacking_combat(value):
    return _uses_combat_untap_result(value, ATTACKING_CREATURES_VERSION, "attacking_creatures")


def uses_controlled_main_combat(value):
    return _uses_combat_untap_result(value, CONTROLLED_CREATURES_MAIN_PAIR_VERSION, "controlled_creatures_main_pair")


def _decode_immediate_combat_untap(value, followup, mode, field):
    if (type(followup.get("schema_version")) is not int or followup.get(field) is not True
            or value.get("tapped") is not False or dict(value) != extra_combat_effect(mode)):
        raise ValueError("Extra combat requires its exact immediate untap and phase scope")
    return mode


def decode_extra_combat_effect(
    value: Mapping[str, Any], *, resolved: bool = False,
) -> ExtraCombatUntap:
    followup = value.get(EXTRA_COMBAT_FOLLOWUP_FIELD) if isinstance(value, Mapping) else None
    all_attackers = ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ALL_ATTACKERS
    if _uses_combat_untap_result(value, EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_VERSION, all_attackers.value):
        return _decode_immediate_combat_untap(value, followup, all_attackers, all_attackers.value)
    if uses_equipped_first_combat(value):
        from .native_rules import native
        native_first_equipped_combat_effect_closed = native.native_first_equipped_combat_effect_closed
        from .replacement.immutable import freeze_value, thaw_value

        if not native_first_equipped_combat_effect_closed(thaw_value(freeze_value(value))):
            raise ValueError("First-combat Equipment needs its exact untap and phase follow-up")
        return ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ATTACKER
    if isinstance(value, Mapping) and uses_targeted_main_combat(value):
        ref = followup.get("target_card")
        if (set(value) != {"op", EXTRA_COMBAT_FOLLOWUP_FIELD} or value.get("op") != "untap"
                or set(followup) != {"schema_version", "target_card"}
                or type(followup.get("schema_version")) is not int or followup["schema_version"] != 2
                or type(ref) is not str or not ref
                or (resolved and ref.startswith("$")) or (not resolved and ref != "$target.0")):
            raise ValueError("The additional combat and main require one exact target creature")
        return ExtraCombatUntap.TARGET_CREATURE
    if isinstance(followup, Mapping) and followup.get("schema_version") == SOURCE_AND_SAMURAI_EXTRA_COMBAT_VERSION:
        from .replacement.immutable import FrozenMap

        scope = ExtraCombatUntap.SOURCE_AND_CONTROLLED_SAMURAI
        expected = extra_combat_effect(scope)
        ref = followup.get("source_card")
        if resolved:
            if ref is not None and (type(ref) is not str or not ref or ref.startswith("$")):
                raise ValueError("Samurai extra combat requires the resolved original attacking source")
            expected[EXTRA_COMBAT_FOLLOWUP_FIELD]["source_card"] = ref
        if (type(followup["schema_version"]) is not int or followup.get("controlled_samurai") is not True
                or value.get("tapped") is not False or FrozenMap(value) != FrozenMap(expected)):
            raise ValueError("Samurai extra combat requires its exact source and controlled Samurai untap")
        return scope
    for scope, version in (
        (ExtraCombatUntap.GOAD_ATTACKERS, 14),
        (ExtraCombatUntap.CONTROLLED_KEYWORDS_MAIN_PAIR, CONTROLLED_KEYWORDS_MAIN_PAIR_VERSION),
        (ExtraCombatUntap.CONTROLLED_MODIFIED_CREATURES, MODIFIED_ATTACK_EXTRA_COMBAT_VERSION),
        (ExtraCombatUntap.FIRST_ATTACK_WITH_FIRST_STRIKE, FIRST_ATTACK_EXTRA_COMBAT_VERSION),
        (ExtraCombatUntap.POWER_DAMAGE_FIRST_OWN_COMBAT, POWER_DAMAGE_EXTRA_COMBAT_VERSION),
    ):
        if _uses_combat_untap_result(value, version, scope.value):
            return _decode_immediate_combat_untap(value, followup, scope, scope.value)
    if uses_paid_attacking_combat(value):
        return _decode_immediate_combat_untap(value, followup, ExtraCombatUntap.ATTACKING_CREATURES, "attacking_creatures")
    keywords = ExtraCombatUntap.ATTACKING_CREATURES_WITH_KEYWORDS
    if _uses_combat_untap_result(value, ATTACKING_KEYWORDS_COMBAT_VERSION, keywords.value):
        return _decode_immediate_combat_untap(value, followup, keywords, keywords.value)
    most_life = ExtraCombatUntap.MOST_LIFE_ATTACKING_CREATURES
    if _uses_combat_untap_result(value, MOST_LIFE_ATTACKING_CREATURES_VERSION, most_life.value):
        return _decode_immediate_combat_untap(value, followup, most_life, most_life.value)
    if uses_controlled_main_combat(value):
        return _decode_immediate_combat_untap(value, followup, ExtraCombatUntap.CONTROLLED_CREATURES_MAIN_PAIR,
                                              "controlled_creatures_main_pair")
    if (isinstance(followup, Mapping) and type(followup.get("schema_version")) is int
            and followup.get("schema_version") == 3 and followup.get("own_combat_only") is True
            and value.get("tapped") is False
            and dict(value) == extra_combat_effect(ExtraCombatUntap.CONTROLLED_CREATURES_IF_OWN_COMBAT)):
        return ExtraCombatUntap.CONTROLLED_CREATURES_IF_OWN_COMBAT
    if (not isinstance(followup, Mapping) or type(followup.get("schema_version")) is not int
            or followup["schema_version"] not in (1, 2)):
        raise ValueError("Extra combat requires its exact untap follow-up")
    if followup["schema_version"] == 2 and "untap_at_granted_combat" in followup:
        from .replacement.immutable import FrozenMap

        if (FrozenMap(value) != FrozenMap(extra_combat_effect(ExtraCombatUntap.GRANTED_COMBAT_CREATURES))
                or followup["untap_at_granted_combat"] is not True or value["tapped"] is not False):
            raise ValueError("The granted combat untap needs its closed delayed result")
        return ExtraCombatUntap.GRANTED_COMBAT_CREATURES
    operation = value.get("op")
    if followup["schema_version"] == 2:
        if (operation != "set_public_tap_state" or set(value) != {"op", "tapped", EXTRA_COMBAT_FOLLOWUP_FIELD}
                or value["tapped"] is not False or set(followup) != {"schema_version", "exclude_source_card"}):
            raise ValueError("Untapping other creatures requires its exact source exclusion")
        ref = followup["exclude_source_card"]
        if resolved:
            if ref is not None and (type(ref) is not str or not ref or ref.startswith("$")):
                raise ValueError("Extra combat requires a resolved source exclusion or absence")
        elif ref != "$source.zone_object":
            raise ValueError("Extra combat excludes only the original source incarnation")
        return ExtraCombatUntap.OTHER_CONTROLLED_CREATURES
    if operation == "untap":
        if set(value) != {"op", EXTRA_COMBAT_FOLLOWUP_FIELD} or set(followup) != {"schema_version", "source_card"}:
            raise ValueError("Source untap with extra combat has a closed effect shape")
        ref = followup["source_card"]
        if resolved:
            if ref is not None and (type(ref) is not str or not ref):
                raise ValueError("Extra combat requires a resolved source reference or absence")
        elif ref != "$source.zone_object":
            raise ValueError("Extra combat untaps only the original source incarnation")
        return ExtraCombatUntap.SOURCE
    if (
        operation == "set_public_tap_state"
        and set(value) == {"op", "tapped", EXTRA_COMBAT_FOLLOWUP_FIELD}
        and set(followup) == {"schema_version", "controlled_creatures"}
        and followup["controlled_creatures"] is True
        and value["tapped"] is False
    ):
        return ExtraCombatUntap.CONTROLLED_CREATURES
    raise ValueError("Extra combat requires a fixed untap of the controller's creatures")


def extra_combat_effect_capabilities(value: Mapping[str, Any]) -> tuple[str, ...]:
    untap = decode_extra_combat_effect(value)
    if untap is ExtraCombatUntap.GOAD_ATTACKERS:
        return (EXTRA_COMBAT_CAPABILITY, "permanent.tap_state.fixed_set",
                "state_query.permanent.public_state_predicate", "combat.goad.fixed_instruction",
                "damage.prevention.persistent_amount")
    if untap is ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ATTACKER:
        return (EQUIPPED_FIRST_COMBAT_CAPABILITY, EXTRA_COMBAT_CAPABILITY, "permanent.untap.effect",
                "attachment.reference.current_or_lki", "condition.history.fixed_public_query")
    if untap is ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ALL_ATTACKERS:
        return (EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_CAPABILITY, EXTRA_COMBAT_CAPABILITY,
                "permanent.tap_state.fixed_set", "attachment.reference.current_or_lki",
                "condition.history.fixed_public_query", "state_query.permanent.public_state_predicate")
    if untap is ExtraCombatUntap.FIRST_ATTACK_WITH_FIRST_STRIKE:
        return FIRST_ATTACK_EXTRA_COMBAT_DEPENDENCIES
    if untap is ExtraCombatUntap.CONTROLLED_MODIFIED_CREATURES:
        return (MODIFIED_ATTACK_EXTRA_COMBAT_CAPABILITY, EXTRA_COMBAT_CAPABILITY,
                "permanent.tap_state.fixed_set", "state_query.permanent.public_state_predicate")
    if untap is ExtraCombatUntap.POWER_DAMAGE_FIRST_OWN_COMBAT:
        return POWER_DAMAGE_EXTRA_COMBAT_DEPENDENCIES
    if untap is ExtraCombatUntap.TARGET_CREATURE:
        return EXTRA_COMBAT_MAIN_CAPABILITY, "permanent.untap.effect", "target.revalidate_resolution"
    if untap is ExtraCombatUntap.SOURCE_AND_CONTROLLED_SAMURAI:
        return EXTRA_COMBAT_CAPABILITY, "permanent.untap.effect", "permanent.tap_state.fixed_set"
    tap_capability = (
        "permanent.untap.effect" if untap is ExtraCombatUntap.SOURCE else "permanent.tap_state.fixed_set"
    )
    if untap is ExtraCombatUntap.GRANTED_COMBAT_CREATURES:
        return EXTRA_COMBAT_CAPABILITY, MAIN_PHASE_EXTRA_COMBAT_CAPABILITY, tap_capability
    if untap is ExtraCombatUntap.ATTACKING_CREATURES_WITH_KEYWORDS:
        return (EXTRA_COMBAT_CAPABILITY, tap_capability, "state_query.permanent.public_state_predicate",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                *(cap for keyword in ATTACKING_COMBAT_KEYWORDS for cap in FIXED_KEYWORD_CAPABILITIES[keyword]))
    if untap is ExtraCombatUntap.ATTACKING_CREATURES:
        return EXTRA_COMBAT_CAPABILITY, tap_capability, PAID_ATTACKING_COMBAT_CAPABILITY, "state_query.permanent.public_state_predicate"
    if untap is ExtraCombatUntap.MOST_LIFE_ATTACKING_CREATURES:
        return EXTRA_COMBAT_CAPABILITY, tap_capability, MOST_LIFE_ATTACK_COMBAT_CAPABILITY, "state_query.permanent.public_state_predicate"
    if untap is ExtraCombatUntap.CONTROLLED_CREATURES_MAIN_PAIR:
        return EXTRA_COMBAT_CAPABILITY, tap_capability, CONTROLLED_UNTAP_COMBAT_CAPABILITY
    if untap is ExtraCombatUntap.CONTROLLED_KEYWORDS_MAIN_PAIR:
        return (
            EXTRA_COMBAT_MAIN_CAPABILITY,
            tap_capability,
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            *(cap for keyword in CONTROLLED_MAIN_COMBAT_KEYWORDS for cap in FIXED_KEYWORD_CAPABILITIES[keyword]),
        )
    additional = ((EXTRA_COMBAT_OTHER_CREATURES_CAPABILITY,)
                  if untap is ExtraCombatUntap.OTHER_CONTROLLED_CREATURES else ())
    return EXTRA_COMBAT_CAPABILITY, tap_capability, *additional


def protected_goad_runtime_dependencies(program):
    if not any(_uses_combat_untap_result(e, 14, "goad_attackers") for e in program.effects):
        return ()
    required = protected_goad_combat_dependencies(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.handlers
            or program.event_condition is not None or program.cost_schema is not None):
        raise ValueError("Attacker goad combat requires both original scoped combat shields")
    return required


def protected_goad_combat_effects():
    from .damage_modifier_state import DamagePreventionScope

    shields = tuple({
        "op": "create_damage_prevention_shield", "source": "$source", "subject": "*",
        "mode": "all", "duration": "until_end_of_turn", "damage_kind": "combat",
        "application_group_id": "$stack",
        "scope": DamagePreventionScope(
            target_controller_relation="source_controller", target_kinds=(kind,),
            target_characteristics_all=traits,
        ).to_dict(),
    } for kind, traits in (("player", ()), ("permanent", ("planeswalker",))))
    return (*shields, extra_combat_effect(ExtraCombatUntap.GOAD_ATTACKERS))


def protected_goad_combat_dependencies(effects, target_schema):
    from .replacement.immutable import thaw_value
    from .util import stable_json

    if (target_schema is None and len(effects) == 3
            and EXTRA_COMBAT_FOLLOWUP_FIELD in effects[-1]
            and stable_json(thaw_value(effects)) == stable_json(protected_goad_combat_effects())):
        return extra_combat_effect_capabilities(effects[-1])
    return ()



def extra_combat_node_capabilities(*, effects, target_schema, mechanic_ids) -> tuple[str, ...]:
    if len(effects) == 3:
        return protected_goad_combat_dependencies(effects, target_schema)
    if len(effects) == 1 and _uses_combat_untap_result(effects[0], 14, "goad_attackers"):
        return ()
    if len(effects) != 1 or EXTRA_COMBAT_FOLLOWUP_FIELD not in effects[0]:
        return ()
    try:
        if uses_targeted_main_combat(effects[0]):
            from .replacement.immutable import FrozenMap

            if target_schema is None or FrozenMap(target_schema) != FrozenMap(main_combat_target()):
                return ()
        elif target_schema is not None:
            return ()
        return extra_combat_effect_capabilities(effects[0])
    except (TypeError, ValueError):
        return ()


def is_closed_main_combat_spell(program) -> bool:
    if ((program.event, program.active_zone) != ("resolve", "stack")
            or not getattr(program, "ability_id", "").startswith("spell:") or program.handlers
            or program.event_condition is not None):
        return False
    required = extra_combat_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return (EXTRA_COMBAT_MAIN_CAPABILITY in required and set(required).issubset(program.capability_dependencies))


def uses_other_creature_extra_combat(effect):
    if uses_targeted_main_combat(effect):
        return False
    followup = effect.get(EXTRA_COMBAT_FOLLOWUP_FIELD)
    return isinstance(followup, Mapping) and (
        "exclude_source_card" in followup
        or (followup.get("schema_version") == 2 and "untap_at_granted_combat" not in followup)
    )


def decode_extra_combat_phases(data: Mapping[str, Any]) -> int:
    if EXTRA_COMBAT_PHASES_FIELD not in data:
        return 0
    value = data[EXTRA_COMBAT_PHASES_FIELD]
    if type(value) is not int or value < 1:
        raise ValueError("Recorded extra combat phases require a positive integer")
    return value


@dataclass(frozen=True, slots=True)
class ScheduleExtraCombatIntent:
    actor: str
    source_ref: str
    reason: str
    untap: ExtraCombatUntap
    permanent_ref: str | None = None
    logical_object_id: str | None = None
    grant_stack_ref: str | None = None
    grant_source_object_id: str | None = None
    grant_source_logical_id: str | None = None

    def __post_init__(self) -> None:
        if any(type(value) is not str or not value for value in (self.actor, self.source_ref, self.reason)):
            raise ValueError("Extra combat requires a resolving actor, source and reason")
        if not isinstance(self.untap, ExtraCombatUntap):
            raise ValueError("Extra combat requires a typed untap scope")
        identities = (self.permanent_ref, self.logical_object_id)
        targeted = self.untap is ExtraCombatUntap.TARGET_CREATURE
        if targeted:
            if type(self.permanent_ref) is not str or not self.permanent_ref or self.logical_object_id is not None:
                raise ValueError("The original spell target is bound at resolution")
        elif (self.permanent_ref is None) != (self.logical_object_id is None) or any(
            value is not None and (type(value) is not str or not value) for value in identities
        ):
            raise ValueError("Extra combat requires paired source-incarnation identities")
        if (self.permanent_ref is not None and not targeted
                and self.untap not in {ExtraCombatUntap.SOURCE, ExtraCombatUntap.OTHER_CONTROLLED_CREATURES,
                                       ExtraCombatUntap.SOURCE_AND_CONTROLLED_SAMURAI}):
            raise ValueError("Only an extra combat's source untap uses a specific permanent")
        grant_source = (self.grant_source_object_id, self.grant_source_logical_id)
        if targeted or self.untap in {ExtraCombatUntap.GRANTED_COMBAT_CREATURES, ExtraCombatUntap.CONTROLLED_CREATURES_MAIN_PAIR,
                                     ExtraCombatUntap.CONTROLLED_KEYWORDS_MAIN_PAIR,
                                     ExtraCombatUntap.ATTACKING_CREATURES_WITH_KEYWORDS,
                                     ExtraCombatUntap.SOURCE_AND_CONTROLLED_SAMURAI,
                                     ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ATTACKER,
                                     ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ALL_ATTACKERS,
                                     ExtraCombatUntap.CONTROLLED_MODIFIED_CREATURES,
                                     ExtraCombatUntap.FIRST_ATTACK_WITH_FIRST_STRIKE,
                                     ExtraCombatUntap.POWER_DAMAGE_FIRST_OWN_COMBAT}:
            if (type(self.grant_stack_ref) is not str or not self.grant_stack_ref
                    or (grant_source[0] is None) != (grant_source[1] is None)
                    or any(value is not None and (type(value) is not str or not value) for value in grant_source)):
                raise ValueError("Main-phase combat requires its original resolving grant and source provenance")
        elif self.grant_stack_ref is not None or any(value is not None for value in grant_source):
            raise ValueError("Historical extra combats cannot carry a main-phase grant")

MAIN_PHASE_COMBATS_FIELD = "main_phase_extra_combats"
MAIN_PHASE_COMBAT_GRANT_FIELD = "main_phase_combat_grant"
MAIN_PHASE_EXTRA_COMBAT_CAPABILITY = "turn.phase.extra_combat_after_own_main"
MAIN_PHASE_EXTRA_COMBAT_MECHANIC = "own-main-landfall-extra-combat"
MAIN_PHASE_EXTRA_COMBAT_CONDITION_FIELD = "own_main_phase_for_combat"
MAIN_PHASES = frozenset({"precombat_main", "postcombat_main"})


@dataclass(frozen=True, slots=True)
class MainPhaseInsertion:
    kind: str
    grant: str | None = None

    def __post_init__(self):
        if self.kind == "combat" and type(self.grant) is str and self.grant:
            return
        if self.kind in {"beginning", "main"} and self.grant is None:
            return
        raise ValueError("A main-phase insertion needs a beginning phase, added main or exact combat grant")

    def to_dict(self):
        return {"kind": self.kind, "grant": self.grant}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"kind", "grant"}:
            raise ValueError("Main-phase insertion fields are closed")
        return cls(value["kind"], value["grant"])


@dataclass(frozen=True, slots=True)
class MainPhaseCombatSchedule:
    after_phase: str
    turn_sequence: int
    pending: tuple[MainPhaseInsertion, ...]
    engaged: bool = False
    combat_grant: str | None = None
    reached_added_main: bool = False

    def __post_init__(self):
        if (
            self.after_phase not in MAIN_PHASES or type(self.turn_sequence) is not int or self.turn_sequence < 0
            or type(self.pending) is not tuple or any(not isinstance(value, MainPhaseInsertion) for value in self.pending)
            or type(self.engaged) is not bool or (not self.engaged and not self.pending)
            or self.combat_grant is not None and (not self.engaged or type(self.combat_grant) is not str or not self.combat_grant)
            or type(self.reached_added_main) is not bool or (self.reached_added_main and not self.engaged)
            or self.after_phase != "postcombat_main" and not self.reached_added_main
               and any(value.kind == "beginning" for value in self.pending)
        ):
            raise ValueError("A main-phase combat schedule has an exact turn and phase anchor")
        initial = "combat" if self.engaged else None
        for previous, current in zip((initial, *(entry.kind for entry in self.pending)), self.pending):
            if current.kind == "main" and previous != "combat":
                raise ValueError("An added main must follow its additional combat")
        grants = [value.grant for value in self.pending if value.kind == "combat"]
        if len(grants) != len(set(grants)) or self.combat_grant in grants:
            raise ValueError("A main-phase combat grant must occur exactly once")

    def to_dict(self):
        return {
            "schema_version": 1, "after_phase": self.after_phase, "turn_sequence": self.turn_sequence,
            "pending": [value.to_dict() for value in self.pending],
            "engaged": self.engaged, "combat_grant": self.combat_grant,
            **({"reached_added_main": True} if self.reached_added_main else {}),
        }

    @classmethod
    def from_dict(cls, value):
        fields = {"schema_version", "after_phase", "turn_sequence", "pending", "engaged", "combat_grant"}
        reached = isinstance(value, Mapping) and "reached_added_main" in value
        if reached:
            fields.add("reached_added_main")
        if (
            not isinstance(value, Mapping) or set(value) != fields
            or type(value["schema_version"]) is not int or value["schema_version"] != 1
            or type(value["pending"]) is not list
            or (reached and value["reached_added_main"] is not True)
        ):
            raise ValueError("Main-phase combat schedule fields are closed")
        return cls(
            value["after_phase"], value["turn_sequence"],
            tuple(MainPhaseInsertion.from_dict(entry) for entry in value["pending"]),
            value["engaged"], value["combat_grant"], reached,
        )


def decode_main_phase_combat_schedule(data):
    if MAIN_PHASE_COMBATS_FIELD not in data:
        return None
    schedule = MainPhaseCombatSchedule.from_dict(data[MAIN_PHASE_COMBATS_FIELD])
    if schedule.turn_sequence != data.get("turn_sequence"):
        raise ValueError("Main-phase combat schedule must belong to the recorded current turn")
    return schedule


def later_main_phase_context(state, phase, step):
    """Compatibility reader for the legacy schedule representation."""
    return _main_phase_context(phase=phase, step=step, schedule=None,
                               inserted_count=state.inserted_main_phase_count,
                               legacy=state.main_phase_extra_combats)


def main_phase_extra_combat_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": MAIN_PHASE_EXTRA_COMBAT_CONDITION_FIELD, "op": "eq", "value": True},
    ]}


def own_main_phase_for_combat(state, controller):
    from .rules.team_combat import TeamCombat
    return (
        type(controller) is str and state.active_player is not None
        and (state.active_player == controller or (
            controller in getattr(state, "players", {})
            and controller in TeamCombat.turn_members(state, state.active_player)
        ))
        and state.current_turn is not None
        and state.phase in MAIN_PHASES and state.step == "main"
    )

"""Closed team stats and an independently compiled Scion/Spawn attack grant."""

from collections.abc import Mapping

from ..ability_fragments import GrantedTriggeredAbilitySpec
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .counter_scaled_annihilator import ANNIHILATOR_ATTACK_CONDITION, annihilator_sacrifice_effect
from .experience_results import EXPERIENCE_AMOUNT, experience_amount


FIELD = "experience_spawn_attack_grant"
CAPABILITY = "continuous.resolution.experience_team_spawn_attack"
TEMPLATE = "experience-team-and-spawn-attack-grant-v1"
DEPENDENCIES = (
    CAPABILITY, "quantity_expression.controller_experience",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "continuous.ability.temporary_quoted_grant",
    "trigger.keyword.annihilator.fixed", "trigger.event.normalized_self_attack", "permanent.indestructible.ordinary",
)


def experience_team_stat_effect():
    xp = experience_amount(EXPERIENCE_AMOUNT)
    return {
        "op": "modify_all_matching_permanents_until_end_of_turn", "power": xp, "toughness": xp, "keywords": [],
        "predicate": ObjectQuerySpec(zones=("battlefield",), controller="$controller", types_all=("creature",)).to_dict(),
    }


def spawn_attack_query(controller):
    return ObjectQuerySpec(zones=("battlefield",), controller=controller, subtypes_any=("scion", "spawn"))


def experience_spawn_grant(fragment, *, controller="$controller"):
    return {
        "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 8, FIELD: 1,
        "predicate": spawn_attack_query(controller).to_dict(), "ability_fragments": [dict(fragment)],
        "keywords": ["Indestructible"],
    }


def grant_fragment(effect, *, controller="$controller"):
    fragments = effect.get("ability_fragments")
    if (not isinstance(fragments, (tuple, list)) or len(fragments) != 1
            or type(effect.get(FIELD)) is not int or type(effect.get("schema_version")) is not int):
        raise ValueError("Experience spawn grant requires exactly one versioned attack fragment")
    fragment = fragments[0]
    if (not isinstance(fragment, Mapping) or fragment.get("kind") != "granted_triggered"
            or FrozenMap(effect) != FrozenMap(experience_spawn_grant(fragment, controller=controller))):
        raise ValueError("Experience spawn grant requires the exact Scion/Spawn and Indestructible scope")
    trigger = GrantedTriggeredAbilitySpec.from_dict(fragment["value"])
    if trigger.event != "creature.attacks" or trigger.label.casefold() != "annihilator 1":
        raise ValueError("Experience spawn grant requires its Annihilator 1 attack ability")
    return trigger


def experience_attack_price_is_closed(cost):
    from ..replacement.immutable import thaw_value

    expected = {
        "text": "{W}{U}{B}{R}{G}", "mana": {**dict.fromkeys("WUBRG", 1), "C": 0, "GENERIC": 0},
        "complex_symbols": [], "tap_source": False, "untap_source": False, "discard_source": False,
        "sacrifice_source": False, "exile_source": False, "life_payment": 0, "energy_payment": 0,
        "loyalty_delta": None, "source_counter_removal_cost": None, "choices": [], "uncompiled_costs": [],
    }
    value = thaw_value(cost)
    return (value == expected and all(type(value[k]) is type(v) for k, v in expected.items())
            and all(type(amount) is int for amount in value["mana"].values()))


def experience_team_attack_program_dependencies(program):
    if not any(FIELD in effect for effect in program.effects):
        return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    if ((program.event, program.active_zone, program.target_schema) != ("activate", "battlefield", None)
            or program.event_condition is not None or program.destination is not None or len(program.handlers) != 1
            or len(program.effects) != 2 or FrozenMap(program.effects[0]) != FrozenMap(experience_team_stat_effect())
            or not experience_attack_price_is_closed(program.cost_schema)):
        raise ValueError("Experience team stats require their original activation and independent grant")
    trigger = grant_fragment(program.effects[1])
    if not program.oracle_id or not trigger.semantic_key.startswith(f"{program.oracle_id}:"):
        raise ValueError("Experience grant must use the original independently authored child")
    ability, = activated_abilities_from_descriptors(program.handlers)
    if (ability.target_schema is not None or ability.mana_ability or ability.sorcery_speed or ability.activation_conditions
            or ability.builtin_semantic_key != program.key or program.ability_id != f"ability:{ability.ability_id}"
            or not experience_attack_price_is_closed(activated_ability_cost(ability))):
        raise ValueError("Experience team stats require their exact five-color payment")
    return DEPENDENCIES


def validate_experience_attack_child(parent, child, trigger):
    if (parent is None or child is None or not experience_team_attack_program_dependencies(parent)
            or child.oracle_id != parent.oracle_id or child.key != trigger.semantic_key
            or child.ability_id != trigger.ability_id or not child.provenance.get("granted_only")
            or (child.event, child.active_zone) != ("creature.attacks", "battlefield")
            or child.target_schema is not None or FrozenMap(child.event_condition or {}) != ANNIHILATOR_ATTACK_CONDITION
            or len(child.effects) != 1 or FrozenMap(child.effects[0]) != FrozenMap(annihilator_sacrifice_effect(1))
            or type(child.effects[0]["count"]) is not int):
        raise ValueError("Experience grant must refer to its exact ordinary Annihilator child and defender")

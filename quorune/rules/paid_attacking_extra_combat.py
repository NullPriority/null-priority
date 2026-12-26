"""Paid self-attacks with distinct prices and untap sets."""

from ..compiler.optional_payment_templates import FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY
from ..extra_combat_model import (
    EXTRA_COMBAT_CAPABILITY, PAID_ATTACKING_COMBAT_CAPABILITY, uses_paid_attacking_combat,
)
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


ATTACK_TRIGGER_DEPENDENCIES = (
    PAID_ATTACKING_COMBAT_CAPABILITY, EXTRA_COMBAT_CAPABILITY, "permanent.tap_state.fixed_set",
    "state_query.permanent.public_state_predicate", FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY,
)
_ATTACK_CONDITION = FrozenMap({"field": "card", "op": "eq", "value": "$source.ref"})


ENERGY_COMBAT = "trigger.attack.energy_gain_optional_pay_eight_untap_extra_combat"
ENERGY_MECHANICS = ("cr-122-counters", "fixed-effect-clause-sequence", "fixed-optional-mana-payment",
                    "fixed-extra-combat-after-untap")
_SOURCE_ATTACK = "fixed-counter-source-attacks-trigger-v1"


def energy_attack_binding(binding):
    return ((binding.event.value, binding.variant, binding.active_zone, binding.template_id)
            == ("creature.attacks", "source_attacks", "battlefield", _SOURCE_ATTACK)
            and binding.public_state_condition is None and not binding.attacked_player_life
            and binding.minimum_declared_attack_power is None and binding.event_condition == _ATTACK_CONDITION)


def energy_combat_effects():
    from ..extra_combat_model import ExtraCombatUntap, extra_combat_effect
    from ..fixed_effect_payment import FixedEffectPaymentSpec

    return (
        {"op": "place_player_counters", "subjects": "controller", "counter": "energy",
         "amount": 2, "source": "$source"},
        {"op": "offer_optional_mana_payment", "schema_version": 2, "player": "$controller",
         "payment": FixedEffectPaymentSpec("energy", amount=8).to_dict(),
         "effects": [extra_combat_effect(ExtraCombatUntap.CONTROLLED_CREATURES)]},
    )


def energy_combat_dependencies(effects, target_schema, mechanics):
    """Check the whole sequence before checking the native payment and each producer."""
    from ..replacement.immutable import immutable_fingerprint
    from .fixed_effect_payment_shapes import fixed_effect_payment_node_capabilities
    from .node_capability_shapes import fixed_player_counter_placement_node_capabilities

    if (target_schema is not None or len(effects) != 2
            or not set(ENERGY_MECHANICS).issubset(mechanics)
            or immutable_fingerprint(effects) != immutable_fingerprint(energy_combat_effects())):
        return ()
    gain = fixed_player_counter_placement_node_capabilities(
        effects=effects[:1], target_schema=None, mechanic_ids=mechanics,
    )
    # Only this verified pair supplies the context for the nested controlled-creature untap.
    paid = fixed_effect_payment_node_capabilities(
        effects=effects[1:], target_schema=None, mechanic_ids=(*mechanics, ENERGY_COMBAT),
    )
    if ("counter.producer.fixed_player_effect" not in gain or "cost.energy.fixed_resolution_payment" not in paid
            or EXTRA_COMBAT_CAPABILITY not in paid or "permanent.tap_state.fixed_set" not in paid):
        return ()
    return tuple(sorted({ENERGY_COMBAT, "resolution.effect_sequence.fixed_clauses", *gain, *paid}))


def _energy_attack_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    claimed = ENERGY_COMBAT in getattr(program, "capability_dependencies", ())
    if not claimed and not set(ENERGY_MECHANICS).issubset(getattr(program, "coverage", ())):
        return ()
    required = energy_combat_dependencies(program.effects, program.target_schema, program.coverage)
    if (not claimed or not required or not set(required).issubset(program.capability_dependencies)
            or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or program.event_condition != _ATTACK_CONDITION or program.handlers
            or program.cost_schema is not None or program.trigger_limit is not None
            or program.provenance.get("template_id") != _SOURCE_ATTACK
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or {"intervening_condition", "one_or_more_event_batch"}.intersection(program.coverage)):
        raise ValueError("Energy combat requires the exact gain and payment on one self-attack")
    return required


def paid_attacking_extra_combat_runtime_dependencies(program):
    from .fixed_effect_clause_shapes import fixed_optional_mana_payment_node_capabilities

    if energy := _energy_attack_dependencies(program):
        return energy
    if not any(map(uses_paid_attacking_combat, nested_effects((program.effects, program.handlers)))):
        return ()
    required = fixed_optional_mana_payment_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not set(ATTACK_TRIGGER_DEPENDENCIES).issubset(required)
            or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or program.event_condition != _ATTACK_CONDITION or program.handlers or program.cost_schema is not None):
        raise ValueError("Paid attacker untap and extra combat require the original untargeted self-attack and optional payment")
    return ATTACK_TRIGGER_DEPENDENCIES

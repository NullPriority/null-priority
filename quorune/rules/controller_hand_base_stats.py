"""Set one current creature cohort's base stats from the resolving controller's hand size."""

from collections.abc import Mapping

from ..continuous_effect_model import ContinuousOperation, Layer
from ..continuous_effect_state import (
    ContinuousEffectStateError, ResolutionContinuousComponent, ResolutionEffectSource, create_resolution_continuous_effect_components,
    matching_battlefield_objects,
)
from ..errors import GameRuleError
from ..object_predicate import ObjectQuerySpec
from ..resolution_characteristic_model import CHARACTERISTIC_OPERATION
from ..util import mana_cost_to_vector


FIELD = "controller_hand_base_stats"
CAPABILITY = "continuous.resolution.controller_hand_base_stats"
DEPENDENCIES = (CAPABILITY, "continuous.resolution.fixed_characteristics_until_end_of_turn")


def instruction():
    return {"op": CHARACTERISTIC_OPERATION, FIELD: 1}


def validate_instruction(effect, *, resolved=False):
    metadata = {"_runtime_source", "reason"} if resolved else set()
    if ({key: value for key, value in effect.items() if key not in metadata} != instruction()
            or type(effect[FIELD]) is not int):
        raise ValueError("Hand-size base stats require the exact closed characteristic instruction")


def node_dependencies(effects, target_schema):
    if len(effects) != 1 or target_schema is not None:
        return ()
    try:
        validate_instruction(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def program_dependencies(program):
    from .effect_shape_walkers import nested_effects
    from ..semantic_runtime.activated_abilities import ACTIVATED_ABILITY_CATALOG_HANDLER_ID

    if CAPABILITY not in program.capability_dependencies and not any(
        FIELD in effect for effect in nested_effects((program.effects, program.handlers))
    ):
        return ()
    required = node_dependencies(program.effects, program.target_schema)
    cost = program.cost_schema
    mana, _ = mana_cost_to_vector("{4}{G}{G}")
    if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
            or not isinstance(cost, Mapping) or cost.get("mana") != mana
            or any(cost.get(key) for key in (
                "complex_symbols", "tap_source", "untap_source", "discard_source", "sacrifice_source",
                "exile_source", "life_payment", "energy_payment", "loyalty_delta", "source_counter_removal_cost",
                "choices", "uncompiled_costs",
            ))
            or program.event_condition is not None or program.trigger_limit is not None
            or len(program.handlers) != 1 or program.handlers[0].get("handler_id") != ACTIVATED_ABILITY_CATALOG_HANDLER_ID):
        raise ValueError("Hand-size base stats require their original ordinary untargeted activation")
    return required


def hand_base_component(amount):
    return ResolutionContinuousComponent(Layer.POWER_TOUGHNESS, "7b", (
        ContinuousOperation("set_power_toughness", (amount, amount)),
    ))


def apply_controller_hand_base_stats(host, effect, *, actor, reason):
    try:
        validate_instruction(effect, resolved=True)
        source = ResolutionEffectSource.from_effect(effect)
        item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
        program = host.semantics.get(item.semantic_key) if item is not None else None
        if (item is None or item.kind not in {"activated_ability", "activated_ability_copy"} or item.controller != actor
                or item.targets or item.context.get("currently_resolving") is not True or program is None
                or not host.semantic_program_is_current_trusted(program) or not program_dependencies(program)):
            raise ValueError("Hand-size base stats require their trusted resolving activation")
        amount = len(host.state.players[actor].zones["hand"])
        affected = matching_battlefield_objects(host, ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), controller=actor,
        ))
        if not affected:
            return []
        create_resolution_continuous_effect_components(
            host, source=source, targets=affected, components=(hand_base_component(amount),),
        )
    except (ContinuousEffectStateError, TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    refs = [card.ref for card in affected]
    host._log(actor, "permanent.characteristics", f"Set base power and toughness to {amount}/{amount} until end of turn.",
              {"objects": refs, "base": amount, "reason": reason}, changed_objects=[card.object_id for card in affected])
    return refs

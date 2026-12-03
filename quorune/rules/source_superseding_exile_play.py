"""Normal play of one committed public exile until this source replaces it."""
from collections.abc import Mapping

from ..continuous_effect_model import ContinuousObjectIdentity
from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..impulse_access import (
    ImpulseAccessRequest, commit_fixed_impulse_access, grant_source_superseding_normal_play,
    prepare_fixed_impulse_access,
)
from ..impulse_access_model import (
    SOURCE_SUPERSEDING_PLAY_CAPABILITY as CAPABILITY,
    SOURCE_SUPERSEDING_PLAY_OPERATION as OPERATION,
    SOURCE_SUPERSEDING_TOP_EXILE_VERSION,
)
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effect_operations


MECHANIC = "source-superseding-exile-play"
TEMPLATE = "paid-source-superseding-top-exile-play-v1"
INSTRUCTION = FrozenMap({"op": OPERATION, "schema_version": 1, "player": "$controller"})
DEPENDENCIES = (CAPABILITY, "zone.impulse_access.fixed", "activation.energy.fixed_payment",
                "zone.change.destination_replacement")
_EMPTY = {"complex_symbols", "choices", "uncompiled_costs"}
_ZERO = {"life_payment"}
_ABSENT = {"loyalty_delta", "source_counter_removal_cost"}
_FLAGS = {
    "tap_source": True, "sacrifice_source": False, "untap_source": False,
    "discard_source": False, "exile_source": False,
}


def activation_price_is_exact(cost):
    if not isinstance(cost, Mapping) or set(cost) != set(_FLAGS) | _EMPTY | _ZERO | _ABSENT | {
        "energy_payment", "text", "mana",
    }:
        return False
    mana = cost["mana"]
    return (
        type(cost["text"]) is str and bool(cost["text"])
        and isinstance(mana, Mapping) and set(mana) == set("WUBRGC") | {"GENERIC"}
        and all(type(amount) is int and amount == 0 for amount in mana.values())
        and all(cost[flag] is value for flag, value in _FLAGS.items())
        and all(isinstance(cost[field], (list, tuple)) and not cost[field] for field in _EMPTY)
        and all(type(cost[field]) is int and cost[field] == 0 for field in _ZERO)
        and all(cost[field] is None for field in _ABSENT)
        and type(cost["energy_payment"]) is int and cost["energy_payment"] == 2
    )


def validate_instruction(effect, *, actor="$controller"):
    if (
        not isinstance(effect, Mapping) or type(effect.get("schema_version")) is not int
        or FrozenMap(effect) != FrozenMap({**INSTRUCTION, "player": actor})
    ):
        raise ValueError("Source-linked play needs one exact original top-card instruction")


def node_capabilities(*, effects, target_schema, mechanics, active_zone, cost_schema):
    if (
        len(effects) != 1 or target_schema is not None or MECHANIC not in mechanics
        or active_zone != "battlefield" or not activation_price_is_exact(cost_schema)
    ):
        return ()
    try:
        validate_instruction(effects[0])
    except (TypeError, ValueError):
        return ()
    return DEPENDENCIES


def program_dependencies(program):
    if OPERATION not in nested_effect_operations((program.effects, program.handlers)):
        return ()
    required = node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        active_zone=program.active_zone, cost_schema=program.cost_schema,
    )
    if (
        not required or program.event != "activate" or program.destination is not None
        or program.event_condition is not None or program.trigger_limit is not None or len(program.handlers) != 1
    ):
        raise ValueError("Source-linked play needs its complete untargeted tap and energy activation")
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (
        program.ability_id != f"ability:{ability.ability_id}" or not ability.compiled_cost
        or ability.mana_ability or ability.sorcery_speed or ability.zones != ("battlefield",)
        or not ability.tap_source or ability.target_schema is not None or ability.energy_payment != 2
        or ability.cost_text != program.cost_schema["text"] or dict(ability.mana) != program.cost_schema["mana"]
    ):
        raise ValueError("Source-linked play lost its exact activation catalog")
    return required


def is_closed_program(program):
    try:
        required = program_dependencies(program)
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def _original_source(host, actor, effect):
    source = ResolutionEffectSource.from_effect(effect)
    item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (
        item is None or item.kind != "activated_ability" or item.targets or item.controller != actor
        or item.context.get("currently_resolving") is not True or program is None
        or not host.semantic_program_is_current_trusted(program) or not is_closed_program(program)
    ):
        raise ValueError("Source-linked play requires its original committed resolving activation")
    identity = ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))
    if source.object_id is not None and identity != ContinuousObjectIdentity(source.object_id, source.logical_object_id):
        raise ValueError("The resolving source is a different physical or logical object")
    return identity


def apply_source_superseding_exile_play(host, effect, *, actor, operation, reason):
    visible = {key: value for key, value in thaw_value(effect).items()
               if key not in {"_runtime_source", "_replacement_selections", "reason"}}
    try:
        validate_instruction(visible, actor=actor)
        source = _original_source(host, actor, effect)
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    request = ImpulseAccessRequest(actor, actor, 1, None, reason, SOURCE_SUPERSEDING_TOP_EXILE_VERSION)
    with host.transaction():
        plan = prepare_fixed_impulse_access(host, request)
        result = commit_fixed_impulse_access(
            host, plan, replacement_selections=tuple(effect.get("_replacement_selections", ())),
        )
        if not result.exiled_refs:
            return ()
        original, = plan.top_first
        card = host.state.cards[original.object_id]
        if (
            card.ref not in result.exiled_refs or not card.is_card_object or card.face_down
            or card.logical_object_id == original.logical_object_id or card.zone != "exile" or card.owner != actor
        ):
            return ()
        grant_source_superseding_normal_play(host, card=card, actor=actor, source=source, reason=reason)
    return result.exiled_refs

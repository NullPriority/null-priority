from __future__ import annotations
from .rdup_5_common import is_closed_node_capabilities_program

"""Capability closure for fixed controller monarch designation."""

from typing import Any, Iterable, Mapping, Sequence

from ..compiler.monarch_templates import MONARCH_MECHANIC
from ..native_rules import native
from ..replacement.immutable import FrozenMap


MONARCH_DESIGNATION_CAPABILITY = "variant.monarch.designate"

OPPONENT_MONARCH_UPKEEP_TOKEN_CAPABILITY = "trigger.upkeep.opponent_monarch_fixed_token"
OPPONENT_MONARCH_UPKEEP_FIELD = "opposing_active_monarch"
OPPONENT_MONARCH_UPKEEP_DEPENDENCIES = (
    OPPONENT_MONARCH_UPKEEP_TOKEN_CAPABILITY, MONARCH_DESIGNATION_CAPABILITY,
    "trigger.condition.fixed_public_state", "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def opponent_monarch_upkeep_condition():
    from .cumulative_object_upkeep import CONTROLLER_UPKEEP

    return {"all": [*CONTROLLER_UPKEEP["all"],
                    {"field": OPPONENT_MONARCH_UPKEEP_FIELD, "op": "eq", "value": True}]}


def opponent_monarch_condition_holds(host, condition, controller):
    if not native.monarch_upkeep_leaf_is_closed(condition, OPPONENT_MONARCH_UPKEEP_FIELD):
        raise ValueError("Opponent monarch upkeep requires its complete public designation predicate")
    return native.opposing_active_monarch(controller, host.state.monarch, host.active_seats)


def opponent_monarch_upkeep_dependencies(program):
    from ..fixed_token_production import fixed_token_effect_shape_is_closed
    from .token_creation_capability_shapes import token_definition_payload_dependencies

    if (OPPONENT_MONARCH_UPKEEP_TOKEN_CAPABILITY not in program.capability_dependencies
            and not native.contains_monarch_upkeep_leaf(program.event_condition, OPPONENT_MONARCH_UPKEEP_FIELD)):
        return ()
    if (not native.closed_monarch_upkeep_token_program(program)
            or FrozenMap(program.event_condition or {}) != FrozenMap(opponent_monarch_upkeep_condition())):
        raise ValueError("Opponent monarch token requires the complete intervening controller upkeep")
    effect = program.effects[0]
    if not fixed_token_effect_shape_is_closed(effect) or not native.single_ordinary_monarch_creature_token(effect):
        raise ValueError("Opponent monarch upkeep requires one ordinary controller-created creature token")
    dependencies = token_definition_payload_dependencies(effect)
    if not dependencies:
        raise ValueError("Opponent monarch upkeep requires the independent compiled token owner")
    return (*OPPONENT_MONARCH_UPKEEP_DEPENDENCIES, *dependencies)


def recheck_opponent_monarch_upkeep(host, program, context, controller):
    if (not opponent_monarch_upkeep_dependencies(program)
            or not native.opposing_monarch_upkeep_occurrence(context, controller, host.active_seats)):
        raise ValueError("Opponent monarch upkeep lost its original occurrence or controller")
    return native.opposing_active_monarch(controller, host.state.monarch, host.active_seats)



CONTROLLER_MONARCH_UPKEEP_TOKEN_CAPABILITY = "trigger.upkeep.monarch_create_gingerbrute_token"
CONTROLLER_MONARCH_UPKEEP_FIELD = "controller_is_active_monarch"
CONTROLLER_MONARCH_UPKEEP_DEPENDENCIES = (
    CONTROLLER_MONARCH_UPKEEP_TOKEN_CAPABILITY, MONARCH_DESIGNATION_CAPABILITY,
    "trigger.condition.fixed_public_state", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "trigger.event.normalized_public_action", "token.creation.fixed_definition",
)


def controller_monarch_upkeep_condition():
    """Every upkeep is eligible, independent of the controller of the active turn."""
    return {"all": [
        {"field": "step", "op": "eq", "value": "upkeep"},
        {"field": CONTROLLER_MONARCH_UPKEEP_FIELD, "op": "eq", "value": True},
    ]}


def _active_monarch(host, controller):
    return (type(controller) is str and controller in host.active_seats
            and host.state.monarch == controller)


def controller_monarch_condition_holds(host, condition, controller):
    if not native.monarch_upkeep_leaf_is_closed(condition, CONTROLLER_MONARCH_UPKEEP_FIELD):
        raise ValueError("Controller monarch upkeep requires a complete designation predicate")
    return _active_monarch(host, controller)


def controller_monarch_upkeep_dependencies(program):
    """Bind the intervening condition and named token owner in both directions."""
    from ..fixed_token_production import ORACLE_TOKEN_REFERENCE, is_oracle_reference_token
    from .token_creation_capability_shapes import token_definition_payload_dependencies

    if CONTROLLER_MONARCH_UPKEEP_TOKEN_CAPABILITY not in program.capability_dependencies:
        if (native.contains_monarch_upkeep_leaf(program.event_condition, CONTROLLER_MONARCH_UPKEEP_FIELD)
                or any(ORACLE_TOKEN_REFERENCE in (effect.get("characteristics") or {})
                       for effect in program.effects)):
            raise ValueError("Controller monarch upkeep lost its capability")
        return ()
    if (not native.closed_monarch_upkeep_token_program(program)
            or OPPONENT_MONARCH_UPKEEP_TOKEN_CAPABILITY in program.capability_dependencies
            or FrozenMap(program.event_condition or {}) != FrozenMap(controller_monarch_upkeep_condition())
            or not native.monarch_upkeep_leaf_is_closed(
                program.event_condition["all"][1], CONTROLLER_MONARCH_UPKEEP_FIELD)):
        raise ValueError("Expected an intervening controller monarch condition on each upkeep")
    effect = program.effects[0]
    if not is_oracle_reference_token(effect):
        raise ValueError("Controller monarch upkeep requires one exact named token reference")
    dependencies = token_definition_payload_dependencies(effect)
    if "token.creation.fixed_definition" not in dependencies:
        raise ValueError("Controller monarch upkeep lost its compiled token owner")
    return tuple(dict.fromkeys((*CONTROLLER_MONARCH_UPKEEP_DEPENDENCIES, *dependencies)))


def recheck_controller_monarch_upkeep(host, program, context, controller):
    """The original upkeep is locked, but a copy checks its own controller."""
    observer = context.get("intervening_condition_controller")
    player = context.get("player")
    copied_from = context.get("copied_from_stack")
    if (not controller_monarch_upkeep_dependencies(program)
            or context.get("event") != "step.begin" or context.get("step") != "upkeep"
            or type(player) is not str or player not in host.state.players
            or type(observer) is not str or observer not in host.state.players
            or type(controller) is not str or controller not in host.state.players
            or ("copied_from_stack" in context and (type(copied_from) is not str or not copied_from))
            or (copied_from is None and observer != controller)):
        raise ValueError("Controller monarch recheck lost its upkeep or resolving controller")
    return _active_monarch(host, controller)


def fixed_monarch_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Recognize only the compiler-owned controller designation shape."""

    mechanics = {str(value).casefold() for value in mechanic_ids}
    if (
        MONARCH_MECHANIC not in mechanics
        or target_schema is not None
        or len(effects) != 1
    ):
        return ()
    effect = effects[0]
    if not native.closed_monarch_designation_effect(effect):
        return ()
    return (MONARCH_DESIGNATION_CAPABILITY,)


def is_closed_fixed_monarch_program(program) -> bool:
    return is_closed_node_capabilities_program(fixed_monarch_node_capabilities, program)


__all__ = [
    "MONARCH_DESIGNATION_CAPABILITY",
    "fixed_monarch_node_capabilities",
    "is_closed_fixed_monarch_program",
]


EQUIPMENT_MONARCH_CAPABILITY = "trigger.equipment.monarch_etb_and_attack_destroy"
UNCLAIMED_ENTRY_TEMPLATE = "unclaimed-monarch-source-entry-v1"
EQUIPPED_MONARCH_TEMPLATE = "equipped-attacker-monarch-destroy-v1"
MONARCH_ATTACK_FIELD = "declared_attack_on_monarch"
UNCLAIMED_ENTRY_DEPENDENCIES = (
    EQUIPMENT_MONARCH_CAPABILITY, MONARCH_DESIGNATION_CAPABILITY,
    "trigger.event.normalized_zone_change", "trigger.condition.fixed_public_state",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def equipped_monarch_condition():
    return {"all": [
        {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"},
        {"field": MONARCH_ATTACK_FIELD, "op": "eq", "value": True},
    ]}


def monarch_target():
    from ..compiler.direct_target import DirectPermanentTargetSpec
    from ..object_predicate import PermanentStatePredicateSpec

    return DirectPermanentTargetSpec(
        types_none=("land",), controller_seat="$context.defending_player",
        state_predicate=PermanentStatePredicateSpec(tapped=True),
    ).to_target_schema()


def equipped_monarch_dependencies():
    from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

    return (
        EQUIPMENT_MONARCH_CAPABILITY, MONARCH_DESIGNATION_CAPABILITY,
        "trigger.event.normalized_public_action", "attachment.reference.current_or_lki",
        "trigger.effect.fixed_event", "trigger.placement.apnap", "permanent.destroy.effect",
        "target.revalidate_resolution", *direct_target_predicate_capabilities(monarch_target()),
    )


def monarch_equipment_dependencies(program):
    """Reject cross-wired occurrence, effect and target contracts independently of compiler admission."""
    template = getattr(program, "provenance", {}).get("template_id")
    condition = getattr(program, "event_condition", None) or {}
    if (template not in (UNCLAIMED_ENTRY_TEMPLATE, EQUIPPED_MONARCH_TEMPLATE)
            and EQUIPMENT_MONARCH_CAPABILITY not in getattr(program, "capability_dependencies", ())
            and not (getattr(program, "event", None) == "permanent.enter.self"
                     and native.contains_monarch_upkeep_leaf(condition, "no_current_monarch"))
            and not (condition and native.contains_monarch_upkeep_leaf(condition, MONARCH_ATTACK_FIELD))):
        return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import immutable_fingerprint
    from .dependency_validators import require_native_closed_turn_result

    coverage = (CURRENT_ABILITY_FRAGMENT_COVERAGE,)
    if template == UNCLAIMED_ENTRY_TEMPLATE:
        from .monarch_conditions import no_monarch_leaf

        event = "permanent.enter.self"
        expected = (({"op": "become_monarch", "player": "$controller"},), None, no_monarch_leaf())
        coverage += ("intervening_condition",)
        dependencies = UNCLAIMED_ENTRY_DEPENDENCIES
    elif template == EQUIPPED_MONARCH_TEMPLATE and "intervening_condition" not in program.coverage:
        event = "creature.attacks"
        expected = (({"op": "destroy", "card": "$target.0"},), monarch_target(), equipped_monarch_condition())
        dependencies = equipped_monarch_dependencies()
    else:
        raise ValueError("Monarch entry and equipped attack require distinct printed subscriptions")
    if (getattr(program, "destination", None) is not None or "one_or_more_event_batch" in program.coverage
            or program.provenance.get("granted_only") or "granted_triggered_ability" in program.coverage
            or immutable_fingerprint((program.effects, program.target_schema, program.event_condition))
            != immutable_fingerprint(expected)):
        raise ValueError("Monarch trigger changed its exact target, effect or condition")
    require_native_closed_turn_result(
        program, ("trigger:", event, "battlefield"), expected, coverage, template,
        "Monarch trigger requires its complete battlefield subscription",
    )
    return dependencies


def retained_monarch_target(item, schema):
    """That player is the originally attacked seat even after reassignment or loss of the title."""
    from ..replacement.immutable import immutable_fingerprint
    from .attacker_mana_payment import _original_attack
    from .attack_batches import attacks_current_monarch

    context = item.context
    _, assignment = _original_attack(context)
    seat = assignment.recipient.defending_player
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or context.get("event") != "creature.attacks"
            or context.get(MONARCH_ATTACK_FIELD) is not True
            or not attacks_current_monarch(assignment.recipient, seat)
            or immutable_fingerprint(schema) != immutable_fingerprint({**monarch_target(), "controller_seat": seat})):
        raise ValueError("The monarch target lost its original attacked player")
    return schema

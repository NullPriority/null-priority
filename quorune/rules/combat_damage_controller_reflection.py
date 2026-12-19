"""Turn-bounded delayed trigger reflecting combat damage to each attacking creature's controller."""

from collections.abc import Mapping

from ..continuous_effect_state import ResolutionEffectSource
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import contains_nested_key


FIELD = "combat_damage_controller_reflection_version"
CAPABILITY = "trigger.delayed.combat_damage_controller_reflection"
TEMPLATE = "combat-damage-controller-reflection-until-cleanup-v1"
LABEL = "Reflect combat damage to attacking creature's controller"
DEPENDENCIES = (
    CAPABILITY,
    "damage.amount.positive",
    "damage.result.player_life",
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
)


def reflection_effect() -> dict:
    return {"op": "delayed_trigger", "controller": "$controller", FIELD: 1}


def reflection_node_capabilities(effects, target_schema):
    if target_schema is not None or len(effects) != 1:
        return ()
    effect = effects[0]
    if (not isinstance(effect, Mapping)
            or type(effect.get(FIELD)) is not int
            or thaw_value(effect) != reflection_effect()):
        return ()
    return DEPENDENCIES


def reflection_runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    required = reflection_node_capabilities(program.effects, program.target_schema)
    if (not required
            or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:")
            or program.cost_schema is not None
            or program.event_condition is not None
            or program.handlers):
        raise ValueError("Combat-damage controller reflection requires its exact untargeted spell")
    return required


def reflection_template(text: str, *, source_is_permanent: bool | None):
    if source_is_permanent is not False:
        return None
    normalized = " ".join(text.casefold().replace("’", "'").split())
    if normalized != (
        "this turn, whenever an attacking creature deals combat damage to you, "
        "it deals that much damage to its controller."
    ):
        return None
    return (TEMPLATE, (reflection_effect(),), None, ("cr-120-damage",))


def schedule_reflection(host, effect, *, actor):
    from ..trigger_processing import schedule_delayed_trigger

    source = ResolutionEffectSource.from_effect(effect)
    if (effect.get("controller") != actor
            or type(effect.get(FIELD)) is not int
            or effect.get(FIELD) != 1):
        raise ValueError("Combat-damage controller reflection requires its exact resolving spell")
    item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (program is None
            or program.trust_level != "trusted"
            or not reflection_runtime_dependencies(program)
            or item.kind not in {"spell", "spell_copy"}
            or item.controller != actor
            or item.context.get("currently_resolving") is not True
            or item.targets):
        raise ValueError("Combat-damage controller reflection lost its original resolving spell")
    return schedule_delayed_trigger(
        host,
        controller=actor,
        label=LABEL,
        event_kind="damage.dealt",
        condition={FIELD: 1, "combat": True, "player": actor},
        stack_template={
            "label": LABEL,
            "context": {FIELD: 1},
        },
        source_object_id=source.object_id,
        source_logical_object_id=source.logical_object_id,
        once=False,
        expires_turn_sequence=host.state.turn_sequence,
    ).ref


def reflection_occurrence(host, context, trigger_controller):
    if not isinstance(context, Mapping):
        return None
    amount = context.get("amount")
    source_ref = context.get("source")
    source_controller = context.get("source_controller")
    source_types = context.get("source_types") or ()
    source_object_id = context.get("source_object_id")
    if (context.get("combat") is not True
            or context.get("target_kind") != "player"
            or context.get("target") != trigger_controller
            or type(amount) is not int or amount <= 0
            or type(source_ref) is not str or not source_ref
            or type(source_controller) is not str or source_controller not in host.active_seats
            or "creature" not in source_types):
        return None
    combat = getattr(host.state, "combat", None)
    attackers = getattr(combat, "attackers", {}) if combat is not None else {}
    state_flags = context.get("source_permanent_state")
    was_attacking = (
        (isinstance(state_flags, Mapping) and state_flags.get("attacking") is True)
        or (context.get("source_attacking") is True)
        or (type(source_object_id) is str and source_object_id in attackers)
    )
    if not was_attacking:
        return None
    return source_ref, source_controller, amount


def bind_reflection_occurrence(host, trigger, item, context):
    occurrence = reflection_occurrence(host, context, trigger.controller)
    if occurrence is None:
        raise ValueError("Combat-damage controller reflection requires positive attacking creature combat damage")
    source_ref, source_controller, amount = occurrence
    item.context.update(context)
    item.context["dynamic_effects"] = [
        {"op": "damage", "source": source_ref, "target": source_controller, "amount": amount},
    ]

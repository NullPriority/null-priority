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


DESTROY_TOKEN_CAPABILITY = "spell.delayed_combat_damage_destroy_and_klingon_token"
DESTROY_TOKEN_DEPENDENCIES = (
    CAPABILITY, DESTROY_TOKEN_CAPABILITY, "permanent.destroy.effect",
    "token.creation.fixed_definition", "trigger.delayed.controlled_opponent_combat_token",
    "trigger.event.normalized_damage", "trigger.placement.apnap",
)


def destroy_token_effect():
    return {
        "op": "delayed_trigger", "controller": "$controller", FIELD: 2,
        "result": "destroy_source_then_create_token",
    }


def reflection_effect() -> dict:
    return {"op": "delayed_trigger", "controller": "$controller", FIELD: 1}


def reflection_node_capabilities(effects, target_schema):
    if target_schema is not None or len(effects) != 1:
        return ()
    effect = effects[0]
    if (isinstance(effect, Mapping) and type(effect.get(FIELD)) is int
            and thaw_value(effect) == destroy_token_effect()):
        return DESTROY_TOKEN_DEPENDENCIES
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
            or (DESTROY_TOKEN_CAPABILITY in program.capability_dependencies) != (required == DESTROY_TOKEN_DEPENDENCIES)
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
            or effect.get(FIELD) not in (1, 2)):
        raise ValueError("Combat-damage controller reflection requires its exact resolving spell")
    item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (program is None
            or program.trust_level != "trusted"
            or not (required := reflection_runtime_dependencies(program))
            or not set(required).issubset(program.capability_dependencies)
            or program.effects[0][FIELD] != effect[FIELD]
            or effect.get("result") != program.effects[0].get("result")
            or item.kind not in {"spell", "spell_copy"}
            or item.controller != actor
            or item.context.get("currently_resolving") is not True
            or item.targets):
        raise ValueError("Combat-damage controller reflection lost its original resolving spell")
    version = effect[FIELD]
    label = LABEL if version == 1 else "Destroy the damaging creature and create a Klingon Warrior"
    return schedule_delayed_trigger(
        host,
        controller=actor,
        label=label,
        event_kind="damage.dealt",
        condition={FIELD: version, "combat": True, "player": actor},
        stack_template={
            "label": label,
            "context": {FIELD: version},
        },
        source_object_id=source.object_id,
        source_logical_object_id=source.logical_object_id,
        once=False,
        expires_turn_sequence=host.state.turn_sequence,
    ).ref


def reflection_occurrence(host, context, trigger_controller, *, version=1):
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
    if type(version) is not int or version not in {1, 2}:
        return None
    if version == 2:
        if not source_object_id or not context.get("source_logical_object_id"):
            return None
        return source_ref, source_controller, amount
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
    version = getattr(trigger, "condition", {}).get(FIELD, 1)
    occurrence = reflection_occurrence(host, context, trigger.controller, version=version)
    if occurrence is None:
        raise ValueError("Combat-damage controller reflection requires positive attacking creature combat damage")
    source_ref, source_controller, amount = occurrence
    # The delayed trigger retains the spell's source identity. The creature
    # that dealt the damage is a distinct occurrence, even after a zone change.
    if version == 2:
        item.context["damage_occurrence"] = {
            key: context[key] for key in ("source_object_id", "source_logical_object_id",
                                          "target", "target_kind", "combat", "amount")
        }
        item.context["dynamic_effects"] = [
            {"op": "destroy", "destroy_combat_damage_source": 1},
            {"op": "create_token", "controller": trigger.controller, "quantity": 1,
             "name": "Klingon Warrior Token",
             "characteristics": {"type_line": "Token Creature — Klingon Warrior",
                                 "literal_token_name_version": 1, "colors": ["R"],
                                 "power": "2", "toughness": "1", "keywords": ["Haste"]}},
        ]
        return
    item.context.update({key: value for key, value in context.items() if key not in item.context})
    item.context["dynamic_effects"] = [
        {"op": "damage", "source": source_ref, "target": source_controller, "amount": amount},
    ]


def bind_damage_source_destroy(host, item, effect):
    """CR 400.7, 608.2c. Skip only destruction when the source has left."""
    context = item.context.get("damage_occurrence", {})
    if (type(effect.get("destroy_combat_damage_source")) is not int
            or effect != {"op": "destroy", "destroy_combat_damage_source": 1}
            or item.context.get(FIELD) != 2 or context.get("target") != item.controller
            or context.get("combat") is not True or context.get("target_kind") != "player"
            or item.targets or item.context.get("currently_resolving") is not True):
        raise ValueError("Missing combat damage occurrence for source destruction")
    source = host.state.cards.get(context["source_object_id"])
    if (source is None or source.zone != "battlefield" or source.phased_out
            or source.logical_object_id != context["source_logical_object_id"]):
        return None
    return {"op": "destroy", "card": source.ref}

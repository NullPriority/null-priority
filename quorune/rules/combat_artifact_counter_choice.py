"""Choose the printed counter result for one revalidated other artifact."""

from ..replacement.immutable import FrozenMap
from .temporary_attack_requirements import created_token_combat_attack_condition


CAPABILITY = "trigger.effect.combat_artifact_counter_choice"
TEMPLATE = "combat-other-artifact-counter-choice-v1"
FIELD = "combat_artifact_counter_choice"
DEPENDENCIES = (
    CAPABILITY, "counter.producer.fixed_effect", "counter.placement.quantity_replacement",
    "target.revalidate_resolution", "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def artifact_counter_choice_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"],
            "types_any": ["artifact"], "up_to": 1, "source_exclusion": True}


def artifact_counter_choice_effect():
    plus = {"op": "place_counters", "card": "$target.0", "source": "$stack", "counter": "+1/+1", "amount": 1}
    charge = {**plus, "counter": "charge", "amount": 2}
    return {
        "op": "choose_option", FIELD: 1, "player": "$controller",
        "prompt": "Choose counters for the targeted artifact.",
        "options": [{"id": "plus", "label": "One +1/+1 counter"}, {"id": "charge", "label": "Two charge counters"}],
        "then_by_choice": {"plus": [plus], "charge": [charge]},
    }


def runtime_dependencies(program):
    marked = CAPABILITY in program.capability_dependencies or any(FIELD in effect for effect in program.effects)
    if not marked:
        return ()
    if ((program.event, program.active_zone) != ("step.begin", "battlefield") or program.handlers
            or program.cost_schema is not None or program.trigger_limit is not None
            or FrozenMap(program.event_condition or {}) != FrozenMap(created_token_combat_attack_condition())
            or FrozenMap(program.target_schema or {}) != FrozenMap(artifact_counter_choice_schema())
            or type(program.target_schema.get("up_to")) is not int
            or tuple(map(FrozenMap, program.effects)) != (FrozenMap(artifact_counter_choice_effect()),)
            or type(program.effects[0][FIELD]) is not int):
        raise ValueError("Artifact counter choice requires its exact combat event, optional target, and two results")
    return DEPENDENCIES


def bind_artifact_counter_choice(host, item, effect):
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program)
            or not set(DEPENDENCIES) <= set(program.capability_dependencies)
            or FrozenMap(effect) != FrozenMap(artifact_counter_choice_effect())
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or (item.context.get("event"), item.context.get("step")) != ("step.begin", "beginning_combat")
            or len(item.targets) > 1):
        raise ValueError("Artifact counter choice lost its original resolving combat trigger")
    if not item.targets:
        return None
    return {key: value for key, value in effect.items() if key != FIELD}

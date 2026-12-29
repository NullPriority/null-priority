from dataclasses import dataclass
from typing import Any

from ..native_rules import native

ARTIFACT_ABILITY_ACTIVATED = "ability.controlled_artifact.activated"
ARTIFACT_DAMAGE_REQUIREMENTS = (
    "trigger.event.normalized_public_action", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "damage.source.stack_current_or_lki", "damage.amount.positive", "damage.result.player_life",
)


def artifact_activation_condition():
    return {"field": "player", "op": "ne", "value": "$source.controller"}


def artifact_activation_damage():
    return {"op": "damage", "source": "$source", "target": "$context.player", "amount": 1}


def artifact_activation_dependencies(program, subscriptions):
    nested = subscriptions is not None and subscriptions.subscription_for(ARTIFACT_ABILITY_ACTIVATED) is not None
    if not nested and program.event != ARTIFACT_ABILITY_ACTIVATED:
        return ()
    if (program.event != ARTIFACT_ABILITY_ACTIVATED or program.active_zone != "battlefield"
            or program.event_condition != artifact_activation_condition() or program.target_schema is not None
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or tuple(program.effects) != (artifact_activation_damage(),)
            or type(program.effects[0].get("amount")) is not int):
        raise ValueError("Controlled artifact activation requires fixed damage to the opposing activator")
    return ARTIFACT_DAMAGE_REQUIREMENTS


CREATURE_ABILITY_ACTIVATED = "ability.creature.activated"
CREATURE_ABILITY_ACTIVATION_CAPABILITY = "trigger.event.creature_ability_activation"
LOYALTY_ABILITY_ACTIVATED = "ability.loyalty.activated"
LOYALTY_ABILITY_ACTIVATION_CAPABILITY = "trigger.event.loyalty_ability_activation"


def creature_ability_activator_condition() -> dict[str, str]:
    return {"field": "player", "op": "eq", "value": "$source.controller"}


BOAST_OBSERVER_CAPABILITY = "trigger.event.creature_boasts"


def boast_activator_condition():
    return {"all": [
        creature_ability_activator_condition(),
        {"field": "boast", "op": "eq", "value": True},
    ]}


def loyalty_ability_activator_condition():
    return {"field": "player", "op": "eq", "value": "$source.controller"}


def publish_loyalty_ability_activation(host, item, ability):
    """Publish an actual paid loyalty activation before normal trigger placement."""
    from .event_subscriptions import event_has_capability_subscriber
    from .next_loyalty_ability_copy import enqueue_next_loyalty_copy_triggers

    if ability.loyalty_delta is None and not ability.loyalty_x:
        return
    enqueue_next_loyalty_copy_triggers(host, item, ability)
    if not event_has_capability_subscriber(
        host, LOYALTY_ABILITY_ACTIVATED, LOYALTY_ABILITY_ACTIVATION_CAPABILITY,
    ):
        return
    host._dispatch_semantic_event(
        LOYALTY_ABILITY_ACTIVATED, {"event_id": item.stack_id, "player": item.controller, "stack": item.ref},
        sources=host._semantic_event_sources(zones={"battlefield"}),
    )


def loyalty_activation_token_runtime_dependencies(program, subscriptions):
    nested = subscriptions is not None and subscriptions.subscription_for(LOYALTY_ABILITY_ACTIVATED) is not None
    if (program.event != LOYALTY_ABILITY_ACTIVATED and not nested
            and LOYALTY_ABILITY_ACTIVATION_CAPABILITY not in program.capability_dependencies):
        return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import freeze_value, thaw_value
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

    token_mechanics = set(program.coverage) - {CURRENT_ABILITY_FRAGMENT_COVERAGE}
    if (program.event != LOYALTY_ABILITY_ACTIVATED or program.active_zone != "battlefield"
            or program.event_condition != loyalty_ability_activator_condition()
            or program.target_schema is not None or program.handlers or program.cost_schema is not None
            or program.trigger_limit is not None or len(program.effects) != 1
            or program.effects[0].get("op") != "create_token"
            or program.effects[0].get("controller") != "$controller"
            or not fixed_token_creation_node_capabilities(
                effects=thaw_value(freeze_value(program.effects)), target_schema=None, mechanic_ids=token_mechanics,
            )):
        raise ValueError("Committed loyalty activation requires the source controller's fixed token trigger")
    return (LOYALTY_ABILITY_ACTIVATION_CAPABILITY, "trigger.event.normalized_public_action",
            "trigger.effect.fixed_event", "trigger.placement.apnap")


@dataclass(frozen=True, slots=True)
class CreatureAbilityActivation:
    """Pointer to the original public source and the authenticated activator."""

    actor: str
    source_ref: str
    source_incarnation: str
    observes_creature: bool = True
    nonmana_source_types: tuple[str, ...] = ()
    observes_controlled_artifact: bool = False

    def __post_init__(self) -> None:
        if any(type(part) is not str or not part for part in (
            self.actor, self.source_ref, self.source_incarnation,
        )):
            raise ValueError("A creature activation requires an actor and its original source incarnation")

    def to_context(self) -> dict[str, str]:
        return {"player": self.actor, "card": self.source_ref, "card_object_identity": self.source_incarnation}


def capture_creature_ability_activation(
    host: Any, actor: str, source: Any, *, nonmana: bool = False,
) -> CreatureAbilityActivation | None:
    """Capture the acting source before an activation cost can change zones."""
    from .event_subscriptions import event_has_capability_subscriber
    from .nonmana_activation_copy import (
        observes_opposing_nonmana_damage, observes_opposing_nonmana_draw, observes_qualified_nonmana_activation,
    )

    if source.zone != "battlefield" or source.phased_out:
        return None
    observes_creature = event_has_capability_subscriber(
        host, CREATURE_ABILITY_ACTIVATED, CREATURE_ABILITY_ACTIVATION_CAPABILITY,
    )
    observes_artifact = source.controller == actor and event_has_capability_subscriber(
        host, ARTIFACT_ABILITY_ACTIVATED, "trigger.event.normalized_public_action",
    )
    observes_nonmana = nonmana and observes_qualified_nonmana_activation(host)
    observes_land_or_creature = nonmana and observes_opposing_nonmana_draw(host)
    observes_all_qualified_types = nonmana and observes_opposing_nonmana_damage(host)
    if not (observes_artifact or observes_creature or observes_nonmana or observes_land_or_creature or observes_all_qualified_types):
        return None
    types, _, _ = host._type_parts(str(host._effective_card_data(source).get("type_line") or ""))
    creature = observes_creature and "creature" in types
    qualified = tuple(native.native_observed_nonmana_source_types(
        list(types), observes_nonmana or observes_all_qualified_types, observes_land_or_creature or observes_all_qualified_types,
    ))
    artifact = observes_artifact and "artifact" in types
    if not (creature or qualified or artifact):
        return None
    return CreatureAbilityActivation(actor, source.ref, source.logical_object_id, creature, qualified, artifact)


def publish_creature_ability_activation(
    host: Any, activation: CreatureAbilityActivation | None, *, ability=None,
) -> bool:
    """Discover ordinary triggers at successful activation, deferring their placement."""
    if activation is None:
        return False
    if ability is not None:
        from ..boast import validate_boast_ability
        validate_boast_ability(ability)
    observed = False
    for enabled, event in ((activation.observes_creature, CREATURE_ABILITY_ACTIVATED),
                           (activation.observes_controlled_artifact, ARTIFACT_ABILITY_ACTIVATED)):
        if enabled:
            context = activation.to_context()
            if event == CREATURE_ABILITY_ACTIVATED and ability is not None and ability.boast:
                context["boast"] = True
            refs = host._dispatch_semantic_event(
                event, context, sources=host._semantic_event_sources(zones={"battlefield"}),
            )
            observed |= bool(refs)
    return observed


def creature_ability_activation_runtime_dependencies(program: Any, subscriptions: Any) -> tuple[str, ...]:
    from .trigger_limits import TriggerLimitSpec

    nested = subscriptions is not None and subscriptions.subscription_for(CREATURE_ABILITY_ACTIVATED) is not None
    declared = BOAST_OBSERVER_CAPABILITY in program.capability_dependencies
    if (program.event != CREATURE_ABILITY_ACTIVATED and not nested and not declared
            and CREATURE_ABILITY_ACTIVATION_CAPABILITY not in program.capability_dependencies):
        return ()
    if (program.event != CREATURE_ABILITY_ACTIVATED or program.active_zone != "battlefield"
            or program.event_condition != (boast_activator_condition() if declared
                                           else creature_ability_activator_condition())
            or program.target_schema is not None or program.handlers or program.cost_schema is not None
            or program.trigger_limit != TriggerLimitSpec().to_dict()
            or tuple(program.effects) != ({"op": "draw", "player": "$controller", "count": 1, "private": True},)
            or type(program.effects[0].get("count")) is not int or program.effects[0].get("private") is not True):
        raise ValueError("A creature activation observer requires its single private controller draw and turn limit")
    if declared:
        marker = program.event_condition["all"][1]["value"]
        if marker is not True:
            raise ValueError("Boast observation requires the paid boolean marker")
        return (CREATURE_ABILITY_ACTIVATION_CAPABILITY, BOAST_OBSERVER_CAPABILITY)
    return (CREATURE_ABILITY_ACTIVATION_CAPABILITY,)

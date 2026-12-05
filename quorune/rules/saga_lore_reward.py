"""A fixed reward for committed removals from chosen Sagas on source attack."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..continuous_effect_model import ContinuousObjectIdentity
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects

CAPABILITY = "counter.removal.chosen_sagas_reward_source"
FIELD = "saga_lore_reward_version"
OFFERED = "saga_lore_reward_candidates"
TEMPLATE = "source-attack-chosen-saga-lore-reward-v1"


def saga_lore_reward_choice(actor="$controller"):
    return {"op": "choose_objects", "player": actor, FIELD: 1}


def source_attack_condition():
    return {"field": "card", "op": "eq", "value": "$source.ref"}


def saga_lore_reward_capabilities():
    return (
        CAPABILITY, "trigger.event.normalized_public_action", "trigger.effect.fixed_event",
        "trigger.placement.apnap", "counter.removal.fixed_effect", "counter.producer.fixed_effect",
    )


def validate_saga_lore_reward(effect, actor="$controller"):
    if (not isinstance(effect, Mapping) or type(effect.get(FIELD)) is not int
            or FrozenMap(effect) != FrozenMap(saga_lore_reward_choice(actor))):
        raise ValueError("Lore reward requires the complete untargeted controlled Saga choice")


def saga_lore_reward_program_dependencies(program):
    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers)) if FIELD in effect)
    if not marked and CAPABILITY not in program.capability_dependencies:
        return ()
    if (len(marked) != 1 or tuple(program.effects) != marked or program.handlers or program.cost_schema is not None
            or program.target_schema is not None or program.trigger_limit is not None
            or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(source_attack_condition())):
        raise ValueError("Lore reward requires its exact original untargeted attack trigger")
    validate_saga_lore_reward(marked[0])
    return saga_lore_reward_capabilities()


def saga_lore_reward_effect(selected_source, count):
    return FrozenMap({
        "op": "place_counters", "card": selected_source, "counter": "+1/+1", "amount": count,
        "source": selected_source,
    })


@dataclass(frozen=True, slots=True)
class SagaLoreRewardIntent:
    actor: str
    stack_ref: str
    selected: tuple[ContinuousObjectIdentity, ...]

    def __post_init__(self):
        if (any(type(value) is not str or not value for value in (self.actor, self.stack_ref))
                or type(self.selected) is not tuple or not self.selected
                or any(not isinstance(item, ContinuousObjectIdentity) for item in self.selected)
                or len({item.object_id for item in self.selected}) != len(self.selected)):
            raise ValueError("Lore reward requires distinct original Saga incarnations and its resolving trigger")

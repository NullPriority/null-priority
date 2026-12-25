"""Native source-attack reward for committed lore counter removals."""

from dataclasses import dataclass

from ..native_rules import native
SagaLoreReward = native.SagaLoreReward
from ..continuous_effect_model import ContinuousObjectIdentity


CAPABILITY = "counter.removal.chosen_sagas_reward_source"
FIELD = "saga_lore_reward_version"
OFFERED = "saga_lore_reward_candidates"
TEMPLATE = "source-attack-chosen-saga-lore-reward-v1"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_public_action", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "counter.removal.fixed_effect", "counter.producer.fixed_effect",
)

saga_lore_reward_choice = SagaLoreReward.choice
source_attack_condition = SagaLoreReward.source_attack_condition
validate_saga_lore_reward = SagaLoreReward.validate
saga_lore_reward_program_dependencies = SagaLoreReward.runtime_dependencies
saga_lore_reward_effect = SagaLoreReward.reward


def saga_lore_reward_capabilities():
    return DEPENDENCIES


@dataclass(frozen=True, slots=True)
class SagaLoreRewardIntent:
    actor: str
    stack_ref: str
    selected: tuple[ContinuousObjectIdentity, ...]

    def __post_init__(self):
        SagaLoreReward.validate_intent(self.actor, self.stack_ref, self.selected)

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..ability_fragments import (
    CombatKeywordTriggerKind,
    CombatKeywordTriggerSpec,
    DamageKeywordTriggerKind,
    DamageKeywordTriggerSpec,
    SpellCastKeywordTriggerKind,
    SpellCastKeywordTriggerSpec,
    StaticAbilityFragment,
    decayed_ability_fragments,
)
from .ability_fragment_static_handlers import _fragment
from .context import SemanticNodeError

FLANKING_FRAGMENT_HANDLER_ID = "ability.trigger.flanking.v1"
BUSHIDO_FRAGMENT_HANDLER_ID = "ability.trigger.bushido.v1"
EXALTED_FRAGMENT_HANDLER_ID = "ability.trigger.exalted.v1"
BATTLE_CRY_FRAGMENT_HANDLER_ID = "ability.trigger.battle_cry.v1"
MELEE_FRAGMENT_HANDLER_ID = "ability.trigger.melee.v1"
MENTOR_FRAGMENT_HANDLER_ID = "ability.trigger.mentor.v1"
DETHRONE_FRAGMENT_HANDLER_ID = "ability.trigger.dethrone.v1"
TRAINING_FRAGMENT_HANDLER_ID = "ability.trigger.training.v1"
DECAYED_FRAGMENT_HANDLER_ID = "ability.trigger.decayed.v1"
RENOWN_FRAGMENT_HANDLER_ID = "ability.trigger.renown.v1"
CASCADE_FRAGMENT_HANDLER_ID = "ability.trigger.cascade.v1"


class FlankingAbilityFragmentHandler:
    handler_id: str = FLANKING_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.flanking"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.25", "702.25a", "702.25b")
    capability_dependencies: tuple[str, ...] = (
        "combat.trigger.flanking",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind is not CombatKeywordTriggerKind.FLANKING:
            raise SemanticNodeError(
                "The Flanking runtime handler requires a Flanking fragment"
            )
        return fragment

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class BushidoAbilityFragmentHandler:
    handler_id: str = BUSHIDO_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.bushido"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.45", "702.45a", "702.45b")
    capability_dependencies: tuple[str, ...] = (
        "combat.trigger.bushido",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind not in {
            CombatKeywordTriggerKind.BUSHIDO, CombatKeywordTriggerKind.BUSHIDO_ATTACKING_CREATURE_COUNT,
        }:
            raise SemanticNodeError(
                "The Bushido runtime handler requires a Bushido fragment"
            )
        return fragment

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class ExaltedAbilityFragmentHandler:
    handler_id: str = EXALTED_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.exalted"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.83", "702.83a", "702.83b")
    capability_dependencies: tuple[str, ...] = ("combat.trigger.exalted",)

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind is not CombatKeywordTriggerKind.EXALTED:
            raise SemanticNodeError(
                "The Exalted runtime handler requires an Exalted fragment"
            )
        return fragment

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class BattleCryAbilityFragmentHandler:
    handler_id: str = BATTLE_CRY_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.battle_cry"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.91", "702.91a", "702.91b")
    capability_dependencies: tuple[str, ...] = ("combat.trigger.battle_cry",)

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind is not CombatKeywordTriggerKind.BATTLE_CRY:
            raise SemanticNodeError(
                "The Battle Cry runtime handler requires a Battle Cry fragment"
            )
        return fragment

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class MeleeAbilityFragmentHandler:
    handler_id: str = MELEE_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.melee"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.121", "702.121a", "702.121b")
    capability_dependencies: tuple[str, ...] = ("combat.trigger.melee",)

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind is not CombatKeywordTriggerKind.MELEE:
            raise SemanticNodeError(
                "The Melee runtime handler requires a Melee fragment"
            )
        return fragment

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class MentorAbilityFragmentHandler:
    handler_id: str = MENTOR_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.mentor"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.134", "702.134a", "702.134b")
    capability_dependencies: tuple[str, ...] = ("counter.producer.mentor",)

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind is not CombatKeywordTriggerKind.MENTOR:
            raise SemanticNodeError(
                "The Mentor runtime handler requires a Mentor fragment"
            )
        return fragment

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class DethroneAbilityFragmentHandler:
    handler_id: str = DETHRONE_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.dethrone"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.105", "702.105a", "702.105b")
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.dethrone",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind is not CombatKeywordTriggerKind.DETHRONE:
            raise SemanticNodeError(
                "The Dethrone runtime handler requires a Dethrone fragment"
            )
        return fragment

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class TrainingAbilityFragmentHandler:
    handler_id: str = TRAINING_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.training"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.149", "702.149a", "702.149b")
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.training",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind is not CombatKeywordTriggerKind.TRAINING:
            raise SemanticNodeError(
                "The Training runtime handler requires a Training fragment"
            )
        return fragment

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class DecayedAbilityFragmentHandler:
    handler_id: str = DECAYED_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.decayed"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.147a", "508.3a", "511.2")
    capability_dependencies: tuple[str, ...] = ("combat.trigger.decayed",)

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CombatKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=CombatKeywordTriggerSpec,
        )
        if fragment.kind is not CombatKeywordTriggerKind.DECAYED:
            raise SemanticNodeError(
                "The Decayed runtime handler requires a Decayed fragment"
            )
        return fragment

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        self.validate(descriptor)
        return decayed_ability_fragments()


@dataclass(frozen=True, slots=True)
class RenownAbilityFragmentHandler:
    handler_id: str = RENOWN_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.renown"
    event: str = "damage.dealt.self"
    rule_references: tuple[str, ...] = (
        "702.112",
        "702.112a",
        "702.112b",
        "702.112c",
    )
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.renown",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> DamageKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=DamageKeywordTriggerSpec,
        )
        if fragment.kind is not DamageKeywordTriggerKind.RENOWN:
            raise SemanticNodeError(
                "The Renown runtime handler requires a Renown fragment"
            )
        return fragment

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class CascadeAbilityFragmentHandler:
    handler_id: str = CASCADE_FRAGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.trigger.cascade"
    event: str = "spell.cast"
    rule_references: tuple[str, ...] = (
        "601.2i",
        "603.2",
        "603.3",
        "702.85",
        "702.85a",
        "702.85c",
    )
    capability_dependencies: tuple[str, ...] = ("trigger.keyword.cascade",)

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> SpellCastKeywordTriggerSpec:
        fragment = _fragment(
            descriptor,
            handler_id=self.handler_id,
            event=self.event,
            expected_type=SpellCastKeywordTriggerSpec,
        )
        if fragment.kind is not SpellCastKeywordTriggerKind.CASCADE:
            raise SemanticNodeError(
                "The Cascade runtime handler requires a Cascade fragment"
            )
        return fragment

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[StaticAbilityFragment, ...]:
        del context
        return (self.validate(descriptor),)

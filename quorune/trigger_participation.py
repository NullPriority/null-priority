from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import hashlib
from typing import Any, Mapping, TypeAlias

from .util import stable_json


class TriggerParticipationError(ValueError):
    """A compiled static trigger-participation value is malformed."""


class TriggerMultiplierPredicate(str, Enum):
    """Closed represented CR 603.2d participation predicates."""

    ARTIFACT_OR_CREATURE_ENTERS = "artifact_or_creature_enters"
    ANOTHER_CREATURE_OF_CHOSEN_TYPE = "another_creature_of_chosen_type"
    TYPED_SOURCE_EVENT = 'typed_source_event'


_MULTIPLIER_CAPABILITIES = {
    TriggerMultiplierPredicate.ARTIFACT_OR_CREATURE_ENTERS: (
        "trigger.multiplier.artifact_or_creature_enters"
    ),
    TriggerMultiplierPredicate.ANOTHER_CREATURE_OF_CHOSEN_TYPE: (
        "trigger.multiplier.another_creature_of_chosen_type"
    ),
}


def _nonempty(value: Any, *, field: str) -> str:
    if type(value) is not str or not value.strip():
        raise TriggerParticipationError(f"{field} must be a nonempty string")
    return value.strip()


@dataclass(frozen=True, slots=True)
class TriggerMultiplierSpec:
    """One typed static effect that makes a represented ability trigger again."""

    predicate: TriggerMultiplierPredicate
    additional_count: int = 1
    exclude_self: bool = False
    schema_version: int = 1
    rule: str | None = None
    subtype: str | None = None
    required_faction: str | None = None

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in {1,2}:
            raise TriggerParticipationError(
                "Unsupported trigger-multiplier schema version"
            )
        if not isinstance(self.predicate, TriggerMultiplierPredicate):
            raise TriggerParticipationError(
                "Unsupported trigger-multiplier predicate"
            )
        if type(self.additional_count) is not int or self.additional_count <= 0:
            raise TriggerParticipationError(
                "Trigger-multiplier additional_count must be positive"
            )
        if type(self.exclude_self) is not bool:
            raise TriggerParticipationError(
                "Trigger-multiplier exclude_self must be a boolean"
            )
        if self.required_faction is not None and (
            self.required_faction != "Mardu" or self.schema_version != 2 or self.rule != "creature_attacks"
            or self.subtype is not None
        ):
            raise TriggerParticipationError("The faction-gated multiplier requires the original Mardu attack rule")
        if self.schema_version==2:
            from .trigger_participation_query_model import trigger_participation_rule
            if self.predicate is not TriggerMultiplierPredicate.TYPED_SOURCE_EVENT or self.exclude_self or self.additional_count!=1:
                raise TriggerParticipationError('Typed participation has an exact schema-two shape')
            try:trigger_participation_rule(self.rule,self.subtype)
            except (TypeError,ValueError) as exc:raise TriggerParticipationError(str(exc)) from exc
            return
        if self.rule is not None or self.subtype is not None or self.predicate is TriggerMultiplierPredicate.TYPED_SOURCE_EVENT:
            raise TriggerParticipationError('Typed participation requires schema two')
        required_exclusion = (
            self.predicate
            is TriggerMultiplierPredicate.ANOTHER_CREATURE_OF_CHOSEN_TYPE
        )
        if self.exclude_self is not required_exclusion:
            raise TriggerParticipationError(
                "Trigger-multiplier self exclusion disagrees with its predicate"
            )

    @property
    def capability_id(self) -> str:
        if self.schema_version==2:
            from .trigger_participation_query_model import (
                DUNGEON_ROOM_MULTIPLIER_CAPABILITY, OWNED_DUNGEON_ROOM, TRIGGER_PREDICATE_CAPABILITY,
                TRIGGER_PROHIBITION_CAPABILITY, trigger_participation_rule,
            )
            if self.rule == OWNED_DUNGEON_ROOM:
                return DUNGEON_ROOM_MULTIPLIER_CAPABILITY
            return (TRIGGER_PROHIBITION_CAPABILITY if trigger_participation_rule(self.rule,self.subtype).outcome=='prevent'
                else TRIGGER_PREDICATE_CAPABILITY)
        return _MULTIPLIER_CAPABILITIES[self.predicate]

    @property
    def rule_ids(self) -> tuple[str, ...]:
        if self.schema_version==2:
            from .trigger_participation_query_model import (
                DUNGEON_ROOM_MULTIPLIER_RULES, OWNED_DUNGEON_ROOM, trigger_participation_rule,
            )
            if self.rule == OWNED_DUNGEON_ROOM:
                return DUNGEON_ROOM_MULTIPLIER_RULES
            return ('101.2','603.2','603.10') if trigger_participation_rule(self.rule,self.subtype).outcome=='prevent' else ('603.2d','603.10')
        return ("603.2d",)

    @property
    def requires_chosen_creature_type(self) -> bool:
        return (
            self.predicate
            is TriggerMultiplierPredicate.ANOTHER_CREATURE_OF_CHOSEN_TYPE
        )

    def to_dict(self) -> dict[str, Any]:
        if self.schema_version==2:
            return {'schema_version':2,'predicate':self.predicate.value,'rule':self.rule,'subtype':self.subtype,
                    **({'required_faction': self.required_faction} if self.required_faction is not None else {})}
        return {
            "schema_version": self.schema_version,
            "predicate": self.predicate.value,
            "additional_count": self.additional_count,
            "exclude_self": self.exclude_self,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "TriggerMultiplierSpec":
        expected = {
            "schema_version",
            "predicate",
            "additional_count",
            "exclude_self",
        }
        if isinstance(value, Mapping) and value.get("schema_version") == 2:
            expected = {"schema_version", "predicate", "rule", "subtype"}
            if "required_faction" in value:
                if value["required_faction"] != "Mardu":
                    raise TriggerParticipationError("The faction-gated multiplier requires the exact faction")
                expected.add("required_faction")
        if not isinstance(value, Mapping) or set(value) != expected:
            raise TriggerParticipationError(
                "Trigger-multiplier fragments have a closed schema"
            )
        try:
            predicate = TriggerMultiplierPredicate(value["predicate"])
        except (TypeError, ValueError) as exc:
            raise TriggerParticipationError(
                "Unsupported trigger-multiplier predicate"
            ) from exc
        return cls(
            schema_version=value["schema_version"],
            predicate=predicate,
            additional_count=value.get('additional_count',1),
            exclude_self=value.get('exclude_self',False),
            rule=value.get('rule'),subtype=value.get('subtype'),required_faction=value.get("required_faction"),
        )


class WardSacrificeScope(str, Enum):
    CREATURE = "creature"
    FOOD_ARTIFACT = "food_artifact"
    PERMANENT = "permanent"
    TWO_PERMANENTS = "two_permanents"
    THREE_PERMANENTS = "three_permanents"
    THREE_NONLAND_PERMANENTS = "three_nonland_permanents"
    LEGENDARY_ARTIFACT_OR_CREATURE = "legendary_artifact_or_creature"
    PERMANENT_WITH_POSITIVE_MANA_VALUE = "permanent_with_positive_mana_value"


WARD_MANA_AND_LIFE_VERSION = 5
WARD_MANA_AND_LIFE_CAPABILITY = "trigger.keyword.ward.fixed_mana_and_life"
WARD_EXPERIENCE_VERSION = 6
WARD_EXPERIENCE_CAPABILITY = "trigger.keyword.ward.controller_experience_mana"
WARD_EXPERIENCE_HANDLER_ID = "ability.trigger.ward.controller-experience.v1"
WARD_QUALIFIED_DISCARD_VERSION = 8
WARD_RANDOM_DISCARD_VERSION = 9
WARD_COLLECT_EVIDENCE_VERSION = 10
WARD_SOURCE_POWER_LIFE_VERSION = 11
WARD_POISON_VERSION = 12
WARD_DISCARD_OR_MANA_VERSION = 13
WARD_DISCARD_CARD_TYPES = frozenset({
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "instant",
    "kindred",
    "land",
    "planeswalker",
    "sorcery",
})


@dataclass(frozen=True, slots=True)
class WardSpec:
    """One represented public Ward ability (CR 702.21)."""

    generic_cost: int | None = None
    life_payment: int | None = None
    discard_cards: int = 0
    schema_version: int | None = None
    sacrifice_scope: WardSacrificeScope | None = None
    blight_amount: int | None = None
    experience_cost: bool = False
    waterbend_cost: int | None = None
    discard_types_any: tuple[str, ...] = ()
    discard_random: bool = False
    collect_evidence_amount: int | None = None
    source_power_life: bool = False
    poison_counters: int | None = None

    def mana_payment_validation_error(self, *, requires_life: bool) -> str | None:
        if self.generic_cost is not None and (self.life_payment is not None) == requires_life:
            return None
        if requires_life:
            return "Combined Ward requires its fixed mana and life prices"
        return "Fixed-generic Ward handler requires only its mana cost"

    def __post_init__(self) -> None:
        kinds = sum(
            (
                self.generic_cost is not None,
                self.life_payment is not None,
                self.discard_cards != 0,
                self.sacrifice_scope is not None,
                self.blight_amount is not None,
                self.experience_cost is True,
                self.waterbend_cost is not None,
                self.collect_evidence_amount is not None,
                self.source_power_life is True,
                self.poison_counters is not None,
            )
        )
        schema_version = self.schema_version
        combined = schema_version == WARD_MANA_AND_LIFE_VERSION
        discard_or_mana = schema_version == WARD_DISCARD_OR_MANA_VERSION
        if combined:
            if kinds != 2 or type(self.generic_cost) is not int or self.generic_cost <= 0 or self.life_payment is None:
                raise TriggerParticipationError("Combined Ward requires both fixed positive amounts")
        elif discard_or_mana:
            if (
                kinds != 2
                or type(self.generic_cost) is not int
                or self.generic_cost <= 0
                or self.discard_cards != 1
                or self.discard_random
                or self.discard_types_any
            ):
                raise TriggerParticipationError("Discard-or-mana Ward requires one card discard and positive generic mana")
        elif kinds != 1:
            raise TriggerParticipationError(
                "Ward requires exactly one represented payment kind"
            )
        if schema_version is None:
            if self.collect_evidence_amount is not None:
                schema_version = WARD_COLLECT_EVIDENCE_VERSION
            elif self.source_power_life is True:
                schema_version = WARD_SOURCE_POWER_LIFE_VERSION
            elif self.poison_counters is not None:
                schema_version = WARD_POISON_VERSION
            elif self.waterbend_cost is not None:
                schema_version = 7
            elif self.experience_cost is True:
                schema_version = WARD_EXPERIENCE_VERSION
            elif self.blight_amount is not None:
                schema_version = 4
            elif self.sacrifice_scope is not None:
                schema_version = 3
            elif self.discard_random:
                schema_version = WARD_RANDOM_DISCARD_VERSION
            elif self.discard_types_any:
                schema_version = WARD_QUALIFIED_DISCARD_VERSION
            else:
                schema_version = 1 if self.generic_cost is not None else 2
            object.__setattr__(self, "schema_version", schema_version)
        if type(schema_version) is not int or schema_version not in {
            1, 2, 3, 4, 7,
            WARD_MANA_AND_LIFE_VERSION,
            WARD_EXPERIENCE_VERSION,
            WARD_QUALIFIED_DISCARD_VERSION,
            WARD_RANDOM_DISCARD_VERSION,
            WARD_COLLECT_EVIDENCE_VERSION,
            WARD_SOURCE_POWER_LIFE_VERSION,
            WARD_POISON_VERSION,
            WARD_DISCARD_OR_MANA_VERSION,
        }:
            raise TriggerParticipationError("Unsupported Ward schema version")
        if (schema_version == WARD_COLLECT_EVIDENCE_VERSION) != (self.collect_evidence_amount is not None) or (
            self.collect_evidence_amount is not None
            and (type(self.collect_evidence_amount) is not int or self.collect_evidence_amount < 1)
        ):
            raise TriggerParticipationError("Collect-evidence Ward requires a positive count and schema version 10")
        if (
            type(self.source_power_life) is not bool
            or (schema_version == WARD_SOURCE_POWER_LIFE_VERSION) != self.source_power_life
        ):
            raise TriggerParticipationError("Source-power-life Ward requires schema version 11")
        if (schema_version == WARD_POISON_VERSION) != (self.poison_counters is not None) or (
            self.poison_counters is not None
            and (type(self.poison_counters) is not int or self.poison_counters < 1)
        ):
            raise TriggerParticipationError("Poison Ward requires a positive count and schema version 12")
        if type(self.discard_random) is not bool:
            raise TriggerParticipationError("Ward discard_random must be a boolean")
        if type(self.discard_types_any) is not tuple:
            raise TriggerParticipationError("Ward discard_types_any must be a tuple of card types")
        if (schema_version == WARD_RANDOM_DISCARD_VERSION) != self.discard_random:
            raise TriggerParticipationError("Random-discard Ward requires schema version 9")
        if (schema_version == WARD_QUALIFIED_DISCARD_VERSION) != bool(self.discard_types_any):
            raise TriggerParticipationError("Qualified-discard Ward requires schema version 8")
        if self.discard_random and (self.discard_cards != 1 or self.discard_types_any):
            raise TriggerParticipationError("Random-discard Ward requires exactly one card and no type filter")
        if self.discard_types_any:
            normalized_types = tuple(sorted(str(value).casefold() for value in self.discard_types_any))
            if (
                self.discard_cards != 1
                or any(type(value) is not str for value in self.discard_types_any)
                or len(set(normalized_types)) != len(normalized_types)
                or not set(normalized_types).issubset(WARD_DISCARD_CARD_TYPES)
                or normalized_types != self.discard_types_any
            ):
                raise TriggerParticipationError("Qualified-discard Ward requires unique sorted canonical card types")
        if (type(self.experience_cost) is not bool
                or (schema_version == WARD_EXPERIENCE_VERSION) != self.experience_cost):
            raise TriggerParticipationError("Experience Ward requires its exact versioned payment kind")
        if (schema_version == 7) != (self.waterbend_cost is not None) or (self.waterbend_cost is not None
                and (type(self.waterbend_cost) is not int or self.waterbend_cost < 1)):
            raise TriggerParticipationError('Waterbend Ward requires one positive fixed amount and version 7')
        if schema_version == 3 and not isinstance(self.sacrifice_scope, WardSacrificeScope):
            raise TriggerParticipationError("Ward schema version 3 requires a typed sacrifice scope")
        if schema_version != 3 and self.sacrifice_scope is not None:
            raise TriggerParticipationError("Ward sacrifice requires schema version 3")
        if (schema_version == 4) != (self.blight_amount is not None) or (
            self.blight_amount is not None and (type(self.blight_amount) is not int or self.blight_amount < 1)
        ):
            raise TriggerParticipationError("Ward Blight requires a positive count and schema version 4")
        if self.generic_cost is not None and (
            type(self.generic_cost) is not int or self.generic_cost < 0
        ):
            raise TriggerParticipationError(
                "Ward generic_cost must be a nonnegative integer"
            )
        if self.life_payment is not None and (
            type(self.life_payment) is not int or self.life_payment <= 0
        ):
            raise TriggerParticipationError(
                "Ward life_payment must be a positive integer"
            )
        if type(self.discard_cards) is not int or self.discard_cards not in {
            0,
            1,
        }:
            raise TriggerParticipationError(
                "Ward discard_cards must be zero or one"
            )
        if schema_version == 1 and (
            self.generic_cost is None
            or self.life_payment is not None
            or self.discard_cards
        ):
            raise TriggerParticipationError(
                "Ward schema version 1 is fixed-generic only"
            )
        if schema_version == 2 and self.generic_cost is not None:
            raise TriggerParticipationError(
                "Ward schema version 2 is fixed nonmana only"
            )

    @property
    def payment_kind(self) -> str:
        if self.collect_evidence_amount is not None:
            return "collect_evidence"
        if self.source_power_life:
            return "source_power_life"
        if self.poison_counters is not None:
            return "poison"
        if self.schema_version == WARD_DISCARD_OR_MANA_VERSION:
            return "discard_or_mana"
        if self.waterbend_cost is not None:return 'waterbend'
        if self.experience_cost:
            return "experience_mana"
        if self.schema_version == WARD_MANA_AND_LIFE_VERSION:
            return "mana_life"
        if self.blight_amount is not None:
            return "blight"
        if self.sacrifice_scope is not None:
            return "sacrifice"
        if self.generic_cost is not None:
            return "mana"
        if self.life_payment is not None:
            return "life"
        if self.discard_random:
            return "discard_random"
        return "discard"

    @property
    def fixed_query_grant_label(self) -> str | None:
        if self.waterbend_cost is not None:return None
        if self.schema_version in {
            WARD_MANA_AND_LIFE_VERSION,
            WARD_COLLECT_EVIDENCE_VERSION,
            WARD_SOURCE_POWER_LIFE_VERSION,
            WARD_POISON_VERSION,
            WARD_DISCARD_OR_MANA_VERSION,
        }:
            return None
        if self.sacrifice_scope is WardSacrificeScope.PERMANENT:
            return "Ward—Sacrifice a permanent"
        if self.generic_cost is not None:
            return f"Ward {{{self.generic_cost}}}"
        if self.life_payment is not None:
            return f"Ward—Pay {self.life_payment} life"
        return None

    @property
    def capability_id(self) -> str:
        if self.schema_version in {
            WARD_COLLECT_EVIDENCE_VERSION,
            WARD_SOURCE_POWER_LIFE_VERSION,
            WARD_POISON_VERSION,
            WARD_DISCARD_OR_MANA_VERSION,
        }:
            return "trigger.keyword.ward.fixed_nonmana"
        if self.waterbend_cost is not None:return 'trigger.keyword.ward.fixed_waterbend'
        if self.experience_cost:
            return WARD_EXPERIENCE_CAPABILITY
        if self.schema_version == WARD_MANA_AND_LIFE_VERSION:
            return WARD_MANA_AND_LIFE_CAPABILITY
        if self.blight_amount is not None:
            return "trigger.keyword.ward.fixed_blight"
        if self.sacrifice_scope is WardSacrificeScope.TWO_PERMANENTS:
            return "trigger.keyword.ward.two_permanents"
        if self.sacrifice_scope is WardSacrificeScope.THREE_NONLAND_PERMANENTS:
            return "trigger.keyword.ward.three_nonland_permanents"
        if self.sacrifice_scope is not None:
            return "trigger.keyword.ward.fixed_sacrifice"
        return (
            "trigger.keyword.ward.fixed_generic"
            if self.generic_cost is not None
            else "trigger.keyword.ward.fixed_nonmana"
        )

    @property
    def rule_ids(self) -> tuple[str, ...]:
        return ("603.3", "702.21", "702.21a")

    def to_dict(self) -> dict[str, Any]:
        if self.collect_evidence_amount is not None:
            return {
                "schema_version": WARD_COLLECT_EVIDENCE_VERSION,
                "collect_evidence_amount": self.collect_evidence_amount,
            }
        if self.source_power_life:
            return {
                "schema_version": WARD_SOURCE_POWER_LIFE_VERSION,
                "source_power_life": True,
            }
        if self.poison_counters is not None:
            return {
                "schema_version": WARD_POISON_VERSION,
                "poison_counters": self.poison_counters,
            }
        if self.schema_version == WARD_DISCARD_OR_MANA_VERSION:
            return {
                "schema_version": WARD_DISCARD_OR_MANA_VERSION,
                "discard_cards": self.discard_cards,
                "generic_cost": self.generic_cost,
            }
        if self.waterbend_cost is not None:return {'schema_version':7,'waterbend_cost':self.waterbend_cost}
        if self.experience_cost:
            return {"schema_version": WARD_EXPERIENCE_VERSION, "experience_cost": True}
        if self.schema_version == WARD_MANA_AND_LIFE_VERSION:
            return {"schema_version": WARD_MANA_AND_LIFE_VERSION,
                    "generic_cost": self.generic_cost, "life_payment": self.life_payment}
        if self.blight_amount is not None:
            return {"schema_version": 4, "blight_amount": self.blight_amount}
        if self.sacrifice_scope is not None:
            return {"schema_version": 3, "sacrifice_scope": self.sacrifice_scope.value}
        if self.schema_version == 1:
            return {
                "schema_version": 1,
                "generic_cost": self.generic_cost,
            }
        if self.schema_version == WARD_QUALIFIED_DISCARD_VERSION:
            return {
                "schema_version": WARD_QUALIFIED_DISCARD_VERSION,
                "discard_cards": self.discard_cards,
                "discard_types_any": list(self.discard_types_any),
            }
        if self.schema_version == WARD_RANDOM_DISCARD_VERSION:
            return {
                "schema_version": WARD_RANDOM_DISCARD_VERSION,
                "discard_cards": self.discard_cards,
                "discard_random": True,
            }
        return {
            "schema_version": 2,
            "generic_cost": None,
            "life_payment": self.life_payment,
            "discard_cards": self.discard_cards,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "WardSpec":
        if not isinstance(value, Mapping):
            raise TriggerParticipationError(
                "Ward fragments have a closed schema"
            )
        if (type(value.get('schema_version')) is int and value['schema_version']==7
                and set(value)=={'schema_version','waterbend_cost'}):
            return cls(schema_version=7,waterbend_cost=value['waterbend_cost'])
        if (type(value.get("schema_version")) is int and value["schema_version"] == WARD_EXPERIENCE_VERSION
                and set(value) == {"schema_version", "experience_cost"}):
            return cls(schema_version=WARD_EXPERIENCE_VERSION, experience_cost=value["experience_cost"])
        if value.get("schema_version") == 1 and set(value) == {
            "schema_version",
            "generic_cost",
        }:
            return cls(
                schema_version=1,
                generic_cost=value["generic_cost"],
            )
        if value.get("schema_version") == 2 and set(value) == {
            "schema_version",
            "generic_cost",
            "life_payment",
            "discard_cards",
        }:
            return cls(
                schema_version=2,
                generic_cost=value["generic_cost"],
                life_payment=value["life_payment"],
                discard_cards=value["discard_cards"],
            )
        if value.get("schema_version") == 3 and set(value) == {"schema_version", "sacrifice_scope"}:
            try:
                scope = WardSacrificeScope(value["sacrifice_scope"])
            except (TypeError, ValueError) as exc:
                raise TriggerParticipationError("Ward sacrifice scope is unsupported") from exc
            return cls(schema_version=3, sacrifice_scope=scope)
        if (type(value.get("schema_version")) is int
                and value["schema_version"] == WARD_MANA_AND_LIFE_VERSION
                and set(value) == {"schema_version", "generic_cost", "life_payment"}):
            return cls(schema_version=WARD_MANA_AND_LIFE_VERSION,
                       generic_cost=value["generic_cost"], life_payment=value["life_payment"])
        if (type(value.get("schema_version")) is int and value["schema_version"] == 4
                and set(value) == {"schema_version", "blight_amount"}):
            return cls(schema_version=4, blight_amount=value["blight_amount"])
        if (type(value.get("schema_version")) is int
                and value["schema_version"] == WARD_QUALIFIED_DISCARD_VERSION
                and set(value) == {"schema_version", "discard_cards", "discard_types_any"}
                and isinstance(value["discard_types_any"], (list, tuple))):
            return cls(
                schema_version=WARD_QUALIFIED_DISCARD_VERSION,
                discard_cards=value["discard_cards"],
                discard_types_any=tuple(value["discard_types_any"]),
            )
        if (type(value.get("schema_version")) is int
                and value["schema_version"] == WARD_RANDOM_DISCARD_VERSION
                and set(value) == {"schema_version", "discard_cards", "discard_random"}):
            return cls(
                schema_version=WARD_RANDOM_DISCARD_VERSION,
                discard_cards=value["discard_cards"],
                discard_random=value["discard_random"],
            )
        if (type(value.get("schema_version")) is int
                and value["schema_version"] == WARD_COLLECT_EVIDENCE_VERSION
                and set(value) == {"schema_version", "collect_evidence_amount"}):
            return cls(
                schema_version=WARD_COLLECT_EVIDENCE_VERSION,
                collect_evidence_amount=value["collect_evidence_amount"],
            )
        if (type(value.get("schema_version")) is int
                and value["schema_version"] == WARD_SOURCE_POWER_LIFE_VERSION
                and set(value) == {"schema_version", "source_power_life"}):
            return cls(
                schema_version=WARD_SOURCE_POWER_LIFE_VERSION,
                source_power_life=value["source_power_life"],
            )
        if (type(value.get("schema_version")) is int
                and value["schema_version"] == WARD_POISON_VERSION
                and set(value) == {"schema_version", "poison_counters"}):
            return cls(
                schema_version=WARD_POISON_VERSION,
                poison_counters=value["poison_counters"],
            )
        if (type(value.get("schema_version")) is int
                and value["schema_version"] == WARD_DISCARD_OR_MANA_VERSION
                and set(value) == {"schema_version", "discard_cards", "generic_cost"}):
            return cls(
                schema_version=WARD_DISCARD_OR_MANA_VERSION,
                discard_cards=value["discard_cards"],
                generic_cost=value["generic_cost"],
            )
        raise TriggerParticipationError(
            "Ward fragments have a closed schema"
        )


StaticTriggerParticipationSpec: TypeAlias = TriggerMultiplierSpec | WardSpec


@dataclass(frozen=True, slots=True)
class StaticTriggerParticipation:
    """Effective battlefield participation snapshot for a static trigger rule.

    This is deliberately separate from the compiled fragment.  It freezes the
    physical object, current logical incarnation, controller, chosen value,
    and effective ability presence used by one trigger-discovery transaction.
    """

    source_object_id: str
    source_logical_object_id: str
    source_controller: str
    active_zone: str
    spec: StaticTriggerParticipationSpec
    chosen_creature_type: str | None = None
    effective_ability_present: bool = True
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise TriggerParticipationError(
                "Unsupported static trigger-participation schema version"
            )
        for field in (
            "source_object_id",
            "source_logical_object_id",
            "source_controller",
            "active_zone",
        ):
            object.__setattr__(
                self,
                field,
                _nonempty(getattr(self, field), field=field),
            )
        if self.active_zone != "battlefield":
            raise TriggerParticipationError(
                "Static trigger participation is battlefield-only"
            )
        if not isinstance(self.spec, (TriggerMultiplierSpec, WardSpec)):
            raise TriggerParticipationError(
                "Unsupported static trigger-participation spec"
            )
        if type(self.effective_ability_present) is not bool:
            raise TriggerParticipationError(
                "effective_ability_present must be a boolean"
            )
        chosen = self.chosen_creature_type
        if chosen is not None:
            chosen = _nonempty(chosen, field="chosen_creature_type").casefold()
            object.__setattr__(self, "chosen_creature_type", chosen)
        requires_choice = (
            isinstance(self.spec, TriggerMultiplierSpec)
            and self.spec.requires_chosen_creature_type
        )
        if requires_choice is not bool(chosen):
            raise TriggerParticipationError(
                "Chosen creature type presence disagrees with the static spec"
            )
        if isinstance(self.spec, WardSpec) and chosen is not None:
            raise TriggerParticipationError(
                "Ward participation cannot carry a chosen creature type"
            )

    @property
    def capability_id(self) -> str:
        return self.spec.capability_id

    @property
    def rule_ids(self) -> tuple[str, ...]:
        return self.spec.rule_ids

    def to_dict(self) -> dict[str, Any]:
        kind = "trigger_multiplier" if isinstance(
            self.spec, TriggerMultiplierSpec
        ) else "ward"
        return {
            "schema_version": self.schema_version,
            "source_object_id": self.source_object_id,
            "source_logical_object_id": self.source_logical_object_id,
            "source_controller": self.source_controller,
            "active_zone": self.active_zone,
            "spec": {"kind": kind, "value": self.spec.to_dict()},
            "chosen_creature_type": self.chosen_creature_type,
            "effective_ability_present": self.effective_ability_present,
            "capability_id": self.capability_id,
            "rule_ids": list(self.rule_ids),
        }

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(
            stable_json(self.to_dict()).encode("utf-8")
        ).hexdigest()


__all__ = [
    "StaticTriggerParticipation",
    "StaticTriggerParticipationSpec",
    "TriggerMultiplierPredicate",
    "TriggerMultiplierSpec",
    "TriggerParticipationError",
    "WardSpec",
]

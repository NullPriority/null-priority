from __future__ import annotations

from inspect import getattr_static

from quorune.native_rules import native as _native, translated_wire as _generated_wire

from . import characteristic_read_frames as _read_frames
from .riot import GrantedRiotSpec, RIOT_GRANTED_FRAGMENT

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from enum import Enum
from functools import partial
import hashlib
import re
from typing import TYPE_CHECKING, Any, Iterable, Mapping, TypeAlias, get_args

from .ability_fragment_primitives import (
    AbilityFragmentError,
    CREW_POWER_BONUS_KIND,
    CrewPowerBonusSpec, CREW_TOUGHNESS_KIND, CrewToughnessSpec,
    normalized_protection_terms as _normalized_protection_terms,
    PARTNER_WITH_FRAGMENT_HANDLER_ID,
    PartnerWithSpec,
    TOXIC_ABILITY_FRAGMENT_KIND,
    ToxicSpec,
)
from .enchant_spec import (
    EnchantSpec,
    LinkedGraveyardCreatureEnchantSpec,
    SimpleEnchantSpec,
    TypedEnchantSpec,
)
from .counter_maximums import (
    CounterMaximumError,
    CounterMaximumSpec,
    effective_counter_maximums,
)
from .counter_permission import CounterPermissionError, FixedCounterProhibitionSpec
from .legend_rule_model import LegendRuleExemptionSpec
from .granted_activation_model import (
    GRANTING_ATTACHMENT_PAYMENT_FIELD,
    GrantingAttachmentPayment,
    GrantingAttachmentPaymentKind,
    LINKED_EXILE_ACTIVATION_FRAGMENT,
    LinkedExileActivatedGrant,
)
from .fixed_keyword_entry_counters import FIXED_KEYWORD_ENTRY_FRAGMENT, FixedKeywordEntryCounterSpec
from .combat_prevention_draw_model import CombatPreventionDrawSpec, FRAGMENT_KIND as COMBAT_PREVENTION_DRAW_FRAGMENT
from .characteristic_fragments import (
    AllCreatureTypesCharacteristicDefinitionSpec,
    CharacteristicFragmentError,
    ColorlessCharacteristicDefinitionSpec,
    ConditionalKeywordSpec,
    DynamicPowerToughnessSpec,
    FixedCreatureSubtypeDefinitionSpec,
    QueryCharacteristicModifierSpec,
    QueryPowerToughnessDefinitionSpec,
)
from .declaration_fragments import (
    AttachedGoadSpec,
    DeclarationCostTemplate,
    DeclarationRequirementTemplate,
    DeclarationRestrictionTemplate,
)
from .deck_copy_limits import DeckCopyLimitSpec
from .defender_permission import DefenderAttackPermission
from .block_capacity_model import BlockCapacitySpec
from .landwalk_permission_model import LandwalkBlockPermission
from .block_as_though_model import BlockAsThoughPermission,blocking_permission_from_dict
from .enlist_model import EnlistSpec
from .exert_model import ExertAttackSpec
from .mutate_model import MutateSpec
from .as_unblocked import AsUnblockedAssignmentPermission
from .toughness_assignment_model import ToughnessAssignmentSpec
from .umbra_armor_model import UmbraArmorSpec
from .creature_subtypes import canonical_creature_subtype
from .replacement.immutable import FrozenMap, thaw_value
from .trigger_participation import TriggerMultiplierSpec, WardSpec
from .static_component_scope import (
    GRANTED_STATIC_COST_EVENT, GRANTED_STATIC_COST_CAPABILITY,
    GRANTED_STATIC_CHARACTERISTIC_EVENT, GRANTED_STATIC_CHARACTERISTIC_CAPABILITY,
    StaticComponentApplicabilitySpec,
    StaticComponentScopeSpec,
    surviving_static_scope_keys,
)
from .util import stable_json
from .all_colors import AllColorsCharacteristicDefinitionSpec
from .basic_land_types import AllNonbasicLandTypesDefinitionSpec
from .off_battlefield_creatures import OffBattlefieldSelfCreatureSpec
from .copiable_program_source import CopiableProgramSourceSpec
from .copiable_static_instance import CopiableStaticInstanceSpec


class ProtectionQualityKind(str, Enum):
    EVERYTHING = "everything"
    COLOR = "color"
    CARD_TYPE = "card_type"
    SUBTYPE = "subtype"
    PREDICATE = "predicate"
    PLAYER = "player"


class CombatKeywordTriggerKind(str, Enum):
    """Closed printed combat keywords tied to declaration transitions."""

    FLANKING = "flanking"
    BUSHIDO = "bushido"
    BUSHIDO_ATTACKING_CREATURE_COUNT = "bushido_attacking_creature_count"
    RAMPAGE = 'rampage'
    EXALTED = "exalted"
    BATTLE_CRY = "battle_cry"
    MELEE = "melee"
    MENTOR = "mentor"
    DETHRONE = "dethrone"
    TRAINING = "training"
    DECAYED = "decayed"


class SpellCastKeywordTriggerKind(str, Enum):
    """Closed printed keywords tied to a normalized spell-cast event."""

    CASCADE = "cascade"
    PROWESS = "prowess"
    STORM = "storm"
    COMMANDER_CAST_COPY = "commander_cast_copy"
    COMMANDER_CAST_COPY_NEW_TARGETS = "commander_cast_copy_new_targets"


class DamageKeywordTriggerKind(str, Enum):
    """Closed printed keywords tied to a normalized damage result."""

    RENOWN = "renown"


@dataclass(frozen=True, slots=True)
class ActivationProhibitionSpec:
    """An affected-source prohibition or independently admitted attached rule."""

    scope: str
    schema_version: int = 1
    relation: str = 'self'

    def __post_init__(self) -> None:
        if type(self.scope) is not str or self.scope not in {"all", "nonmana"}:
            raise AbilityFragmentError(
                "Activation prohibitions require all or nonmana scope"
            )
        if (type(self.schema_version) is not int or self.schema_version not in {1,2}
                or self.relation!=('self' if self.schema_version==1 else 'attached')):
            raise AbilityFragmentError(
                "Activation-prohibition schema version is unsupported"
            )

    def to_dict(self) -> dict[str, Any]:
        result={"schema_version": self.schema_version, "scope": self.scope}
        if self.schema_version==2:result['relation']=self.relation
        return result

    @property
    def capability_id(self):
        return 'activation.restriction.attached_static_rule' if self.schema_version==2 else None

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ActivationProhibitionSpec":
        if not isinstance(value, Mapping) or set(value) != ({'schema_version','scope','relation'}
                if value.get('schema_version')==2 else {'schema_version','scope'}):
            raise AbilityFragmentError(
                "Activation-prohibition fragments have a closed schema"
            )
        return cls(**dict(value))


CURRENT_ABILITY_FRAGMENT_COVERAGE = "current_ability_fragment_required"
STATIC_COMPONENT_SCOPE_FRAGMENT_HANDLER_ID = (
    "ability.static.component-scope.v1"
)


_COLOR_NAMES = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}
_CARD_TYPES = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "kindred",
        "land",
        "planeswalker",
        "sorcery",
    }
)
_CARD_TYPE_QUALITIES = {
    **{value: value for value in _CARD_TYPES},
    **{f"{value}s": value for value in _CARD_TYPES},
    "sorceries": "sorcery",
}
_SUBTYPE_QUALITIES = {"aura": "aura", "auras": "aura"}
_PROTECTION_NONCREATURE_SUBTYPES = frozenset({"arcane", "aura"})
_PROTECTION_SUPERTYPES = frozenset(
    {"basic", "legendary", "ongoing", "snow", "world"}
)
_PROTECTION_COLOR_COUNTS = frozenset(
    {"colored", "monocolored", "multicolored"}
)


@dataclass(frozen=True, slots=True)
class ProtectionSourcePredicateSpec:
    """One closed characteristic predicate for a Protection source."""

    types_all: tuple[str, ...] = ()
    subtypes_all: tuple[str, ...] = ()
    excluded_subtypes: tuple[str, ...] = ()
    supertypes_all: tuple[str, ...] = ()
    color_count: str | None = None
    minimum_mana_value: int | None = None
    maximum_mana_value: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "types_all",
            _normalized_protection_terms(
                self.types_all,
                field_name="types_all",
                allowed=_CARD_TYPES,
            ),
        )
        allowed_subtypes = frozenset(
            {
                *_PROTECTION_NONCREATURE_SUBTYPES,
                *(
                    value
                    for value in (
                        canonical_creature_subtype(candidate)
                        for candidate in (
                            *self.subtypes_all,
                            *self.excluded_subtypes,
                        )
                    )
                    if value is not None
                ),
            }
        )
        object.__setattr__(
            self,
            "subtypes_all",
            _normalized_protection_terms(
                self.subtypes_all,
                field_name="subtypes_all",
                allowed=allowed_subtypes,
            ),
        )
        object.__setattr__(
            self,
            "excluded_subtypes",
            _normalized_protection_terms(
                self.excluded_subtypes,
                field_name="excluded_subtypes",
                allowed=allowed_subtypes,
            ),
        )
        if not set(self.subtypes_all).isdisjoint(self.excluded_subtypes):
            raise AbilityFragmentError(
                "Protection source predicate subtype requirements conflict"
            )
        object.__setattr__(
            self,
            "supertypes_all",
            _normalized_protection_terms(
                self.supertypes_all,
                field_name="supertypes_all",
                allowed=_PROTECTION_SUPERTYPES,
            ),
        )
        if (
            self.color_count is not None
            and self.color_count not in _PROTECTION_COLOR_COUNTS
        ):
            raise AbilityFragmentError(
                "Protection source predicate color count is unsupported"
            )
        if self.minimum_mana_value is not None and (
            type(self.minimum_mana_value) is not int
            or self.minimum_mana_value < 0
        ):
            raise AbilityFragmentError(
                "Protection source predicate mana value must be nonnegative"
            )
        if self.maximum_mana_value is not None and (
            type(self.maximum_mana_value) is not int
            or self.maximum_mana_value < 0
            or self.minimum_mana_value is not None
        ):
            raise AbilityFragmentError("Protection source predicate requires one nonnegative mana-value bound")
        if not any(
            (
                self.types_all,
                self.subtypes_all,
                self.excluded_subtypes,
                self.supertypes_all,
                self.color_count is not None,
                self.minimum_mana_value is not None,
                self.maximum_mana_value is not None,
            )
        ):
            raise AbilityFragmentError(
                "Protection source predicate must constrain characteristics"
            )

    def to_dict(self) -> dict[str, Any]:
        if type(self) is ProtectionSourcePredicateSpec:
            native = _generated_wire("wire_protection_source_predicate_spec", self)
            if native is not None:
                return native
        return {
            "types_all": list(self.types_all),
            "subtypes_all": list(self.subtypes_all),
            "excluded_subtypes": list(self.excluded_subtypes),
            "supertypes_all": list(self.supertypes_all),
            "color_count": self.color_count,
            "minimum_mana_value": self.minimum_mana_value,
            **({"maximum_mana_value": self.maximum_mana_value} if self.maximum_mana_value is not None else {}),
        }

    @classmethod
    def from_dict(
        cls,
        value: Mapping[str, Any],
    ) -> "ProtectionSourcePredicateSpec":
        fields = {
            "types_all",
            "subtypes_all",
            "excluded_subtypes",
            "supertypes_all",
            "color_count",
            "minimum_mana_value",
        }
        if (not isinstance(value, Mapping)
                or set(value) not in (fields, fields | {"maximum_mana_value"})
                or "maximum_mana_value" in value and type(value["maximum_mana_value"]) is not int):
            raise AbilityFragmentError(
                "Protection source predicate fields are incomplete or unknown"
            )
        return cls(
            types_all=value["types_all"],
            subtypes_all=value["subtypes_all"],
            excluded_subtypes=value["excluded_subtypes"],
            supertypes_all=value["supertypes_all"],
            color_count=value["color_count"],
            minimum_mana_value=value["minimum_mana_value"],
            maximum_mana_value=value.get("maximum_mana_value"),
        )


@dataclass(frozen=True, slots=True)
class ProtectionSpec:
    """One closed CR 702.16 protection quality.

    Broader qualities remain unrepresented rather than being inferred from
    display text at runtime.
    """

    quality_kind: ProtectionQualityKind
    quality: str | None = None
    schema_version: int = 1
    source_predicate: ProtectionSourcePredicateSpec | None = None
    exempt_aura_incarnation: str | None = None
    attachment_retention: "ProtectionAttachmentRetention | None" = None

    def __post_init__(self) -> None:
        from .type_subtype_vocabulary import CARD_TYPES

        if type(self.schema_version) is not int or self.schema_version not in {1, 2, 3, 4, 5}:
            raise AbilityFragmentError(
                "Unsupported protection fragment schema version"
            )
        if not isinstance(self.quality_kind, ProtectionQualityKind):
            raise AbilityFragmentError("Unsupported protection quality kind")
        from .protection_attachment_exceptions import validate_protection_attachment_exception
        validate_protection_attachment_exception(self)
        if self.quality_kind is ProtectionQualityKind.PLAYER:
            if (
                self.schema_version != 4 or self.source_predicate is not None
                or type(self.quality) is not str or not self.quality or self.quality.startswith("$")
                or self.quality != self.quality.strip()
            ):
                raise AbilityFragmentError("Player protection requires its version and an exact bound seat")
            return
        if self.quality_kind is ProtectionQualityKind.PREDICATE:
            if (
                self.schema_version != 2
                or self.quality is not None
                or not isinstance(
                    self.source_predicate,
                    ProtectionSourcePredicateSpec,
                )
            ):
                raise AbilityFragmentError(
                    "Protection predicates require schema version 2 and a typed source predicate"
                )
            return
        if self.schema_version not in {1, 3, 5} or self.source_predicate is not None:
            raise AbilityFragmentError(
                "Legacy Protection qualities require schema version 1"
            )
        if self.quality_kind is ProtectionQualityKind.EVERYTHING:
            if self.quality is not None:
                raise AbilityFragmentError(
                    "Protection from everything cannot carry a quality value"
                )
            return
        if not isinstance(self.quality, str) or not self.quality.strip():
            raise AbilityFragmentError(
                "A protection quality requires a nonempty value"
            )
        normalized = " ".join(self.quality.split())
        if self.quality_kind is ProtectionQualityKind.COLOR:
            normalized = normalized.upper()
            if normalized not in set("WUBRG"):
                raise AbilityFragmentError(
                    "Protection color qualities use Magic color symbols"
                )
        else:
            normalized = normalized.casefold()
            allowed = (
                CARD_TYPES
                if self.quality_kind is ProtectionQualityKind.CARD_TYPE
                else frozenset(_SUBTYPE_QUALITIES.values())
            )
            if normalized not in allowed:
                raise AbilityFragmentError(
                    f"Unsupported protection quality {self.quality!r}"
                )
        object.__setattr__(self, "quality", normalized)

    def to_dict(self) -> dict[str, Any]:
        value = {
            "schema_version": self.schema_version,
            "quality_kind": self.quality_kind.value,
            "quality": self.quality,
        }
        if self.schema_version == 2:
            assert self.source_predicate is not None
            value["source_predicate"] = self.source_predicate.to_dict()
        if self.schema_version == 3:
            value["exempt_aura_incarnation"] = self.exempt_aura_incarnation
        if self.schema_version == 5:
            assert self.attachment_retention is not None
            value["attachment_retention"] = self.attachment_retention.to_dict()
        return value

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ProtectionSpec":
        base_fields = {"schema_version", "quality_kind", "quality"}
        if not isinstance(value, Mapping) or not base_fields.issubset(value):
            raise AbilityFragmentError(
                "Protection fragments require schema_version, quality_kind, "
                "and quality"
            )
        if type(value["schema_version"]) is not int:
            raise AbilityFragmentError(
                "Protection fragment schema_version must be an integer"
            )
        if not isinstance(value["quality_kind"], str):
            raise AbilityFragmentError(
                "Protection fragment quality_kind must be a string"
            )
        if value["quality"] is not None and not isinstance(
            value["quality"], str
        ):
            raise AbilityFragmentError(
                "Protection fragment quality must be a string or null"
            )
        try:
            quality_kind = ProtectionQualityKind(value["quality_kind"])
        except ValueError as exc:
            raise AbilityFragmentError(
                "Unsupported protection quality kind"
            ) from exc
        schema_version = value["schema_version"]
        expected_fields = set(base_fields)
        if schema_version == 2:
            expected_fields.add("source_predicate")
        if schema_version == 3:
            expected_fields.add("exempt_aura_incarnation")
        if schema_version == 5:
            expected_fields.add("attachment_retention")
        if set(value) != expected_fields:
            raise AbilityFragmentError(
                "Protection fragment fields are incomplete or unknown"
            )
        predicate = (
            ProtectionSourcePredicateSpec.from_dict(value["source_predicate"])
            if schema_version == 2
            else None
        )
        retention = None
        if schema_version == 5:
            from .protection_attachment_exceptions import ProtectionAttachmentRetention

            try:
                retention = ProtectionAttachmentRetention.from_dict(value["attachment_retention"])
            except ValueError as exc:
                raise AbilityFragmentError(str(exc)) from exc
        return cls(
            schema_version=schema_version,
            quality_kind=quality_kind,
            quality=value["quality"],
            source_predicate=predicate,
            exempt_aura_incarnation=value.get('exempt_aura_incarnation'), attachment_retention=retention,
        )

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(
            stable_json(self.to_dict()).encode("utf-8")
        ).hexdigest()


from .granted_activation_model import GrantedActivatedAbilitySpec
from .untap_restraint_model import AttachedUntapRestraintSpec
from .enchanted_player_model import EnchantedPlayerAttackRequirementSpec
from .bound_declaration_model import BoundStaticDeclarationRulesSpec


def _nonempty_string(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AbilityFragmentError(f"{field} must be a nonempty string")
    return value.strip()



if TYPE_CHECKING:
    from .continuous_effect_model import ContinuousObjectIdentity


GRANTED_TRIGGER_PROVIDER_VERSION = 4
GRANTED_ATTACK_ATTACHMENT_PROVIDER_VERSION = 5


@dataclass(frozen=True, slots=True)
class GrantedTriggeredAbilitySpec:
    """A closed executable triggered ability granted in layer 6."""

    ability_id: str
    semantic_key: str
    event: str
    label: str
    schema_version: int = 1
    cipher_card_ref: str | None = None
    granting_attachment_payment: GrantingAttachmentPayment | None = None
    granting_source: ContinuousObjectIdentity | None = None

    def __post_init__(self) -> None:
        provider_versions = {GRANTED_TRIGGER_PROVIDER_VERSION, GRANTED_ATTACK_ATTACHMENT_PROVIDER_VERSION}
        if type(self.schema_version) is not int or self.schema_version not in {1, 2, 3, *provider_versions}:
            raise AbilityFragmentError(
                "Unsupported granted triggered-ability schema version"
            )
        if self.schema_version != 2 and self.cipher_card_ref is not None:
            raise AbilityFragmentError('Cipher identity requires its own grant version')
        if self.schema_version == 2:
            if type(self.cipher_card_ref) is not str or not self.cipher_card_ref or self.semantic_key != 'builtin:cipher' or self.event != 'damage.dealt.self':
                raise AbilityFragmentError('Version-two granted triggers require their Cipher identity')
        payment = self.granting_attachment_payment
        if self.schema_version == 3:
            if (self.event != 'creature.attacks' or not isinstance(payment, GrantingAttachmentPayment)
                    or payment.kind is not GrantingAttachmentPaymentKind.SACRIFICE):
                raise AbilityFragmentError('A granting Equipment sacrifice requires its attack trigger')
        elif payment is not None:
            raise AbilityFragmentError('Granting Equipment payment requires its own grant version')
        if self.schema_version == GRANTED_TRIGGER_PROVIDER_VERSION and self.event not in {"permanent.tap", "permanent.untap"}:
            raise AbilityFragmentError("An individually limited grant requires a tap-state trigger")
        if self.schema_version == GRANTED_ATTACK_ATTACHMENT_PROVIDER_VERSION and self.event != "creature.attacks":
            raise AbilityFragmentError("An attachment-count grant requires its source attack trigger")
        if self.granting_source is not None:
            from .continuous_effect_model import ContinuousObjectIdentity

            if self.schema_version not in provider_versions or not isinstance(
                self.granting_source, ContinuousObjectIdentity,
            ):
                raise AbilityFragmentError("A provider-scoped grant requires its bound identity and fragment version")
        for field in ("ability_id", "semantic_key", "event", "label"):
            object.__setattr__(
                self,
                field,
                _nonempty_string(getattr(self, field), field=field),
            )

    def to_dict(self) -> dict[str, Any]:
        result = {
            "schema_version": self.schema_version,
            "ability_id": self.ability_id,
            "semantic_key": self.semantic_key,
            "event": self.event,
            "label": self.label,
        }
        if self.schema_version == 2:
            result['cipher_card_ref'] = self.cipher_card_ref
        if self.granting_attachment_payment is not None:
            result[GRANTING_ATTACHMENT_PAYMENT_FIELD] = self.granting_attachment_payment.to_dict()
        if self.granting_source is not None:
            result["granting_source"] = self.granting_source.to_dict()
        return result

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "GrantedTriggeredAbilitySpec":
        expected = {
            "schema_version",
            "ability_id",
            "semantic_key",
            "event",
            "label",
        }
        if isinstance(value, Mapping):
            version = value.get('schema_version')
            if version == 2:
                expected.add('cipher_card_ref')
            if version == 3:
                expected.add(GRANTING_ATTACHMENT_PAYMENT_FIELD)
            if version in (GRANTED_TRIGGER_PROVIDER_VERSION, GRANTED_ATTACK_ATTACHMENT_PROVIDER_VERSION) and "granting_source" in value:
                expected.add("granting_source")
        if not isinstance(value, Mapping) or set(value) != expected:
            raise AbilityFragmentError(
                "Granted triggered-ability fragments have a closed schema"
            )
        fields = dict(value)
        if GRANTING_ATTACHMENT_PAYMENT_FIELD in fields:
            fields[GRANTING_ATTACHMENT_PAYMENT_FIELD] = GrantingAttachmentPayment.from_dict(
                fields[GRANTING_ATTACHMENT_PAYMENT_FIELD],
            )
        if "granting_source" in fields:
            from .continuous_effect_model import ContinuousObjectIdentity

            fields["granting_source"] = ContinuousObjectIdentity.from_dict(fields["granting_source"])
        return cls(**fields)


@dataclass(frozen=True, slots=True)
class CombatKeywordTriggerSpec:
    """One executable printed combat keyword-trigger ability instance.

    Multiplicity is intentionally preserved by ``canonical_ability_fragments``:
    each printed or independently granted instance triggers separately.
    """

    kind: CombatKeywordTriggerKind
    amount: int
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise AbilityFragmentError(
                "Unsupported combat keyword-trigger fragment schema version"
            )
        if not isinstance(self.kind, CombatKeywordTriggerKind):
            raise AbilityFragmentError(
                "Unsupported combat keyword-trigger kind"
            )
        if type(self.amount) is not int or self.amount <= 0:
            raise AbilityFragmentError(
                "Combat keyword-trigger amounts must be positive integers"
            )
        if (
            self.kind not in {CombatKeywordTriggerKind.BUSHIDO, CombatKeywordTriggerKind.RAMPAGE}
            and self.amount != 1
        ):
            raise AbilityFragmentError(
                f"Each {self.kind.value} instance has amount 1"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "kind": self.kind.value,
            "amount": self.amount,
        }

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "CombatKeywordTriggerSpec":
        expected = {"schema_version", "kind", "amount"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise AbilityFragmentError(
                "Combat keyword-trigger fragments have a closed schema"
            )
        if not isinstance(value["kind"], str):
            raise AbilityFragmentError(
                "Combat keyword-trigger kind must be a string"
            )
        try:
            kind = CombatKeywordTriggerKind(value["kind"])
        except ValueError as exc:
            raise AbilityFragmentError(
                "Unsupported combat keyword-trigger kind"
            ) from exc
        return cls(
            schema_version=value["schema_version"],
            kind=kind,
            amount=value["amount"],
        )


def decayed_ability_fragments() -> tuple[
    CombatKeywordTriggerSpec, DeclarationRestrictionTemplate
]:
    """The two abilities represented by Decayed (CR 702.147a)."""

    return (
        CombatKeywordTriggerSpec(CombatKeywordTriggerKind.DECAYED, amount=1),
        DeclarationRestrictionTemplate(
            template_id="intrinsic-block-prohibition-v1",
            declarations=("block",),
            scope="self",
        ),
    )


@dataclass(frozen=True, slots=True)
class SpellCastKeywordTriggerSpec:
    """One executable printed spell-cast keyword-trigger instance."""

    kind: SpellCastKeywordTriggerKind
    amount: int = 1
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise AbilityFragmentError(
                "Unsupported spell-cast keyword-trigger fragment schema version"
            )
        if not isinstance(self.kind, SpellCastKeywordTriggerKind):
            raise AbilityFragmentError(
                "Unsupported spell-cast keyword-trigger kind"
            )
        if type(self.amount) is not int or self.amount != 1:
            raise AbilityFragmentError(
                f"Each {self.kind.value} instance has amount 1"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "kind": self.kind.value,
            "amount": self.amount,
        }

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "SpellCastKeywordTriggerSpec":
        expected = {"schema_version", "kind", "amount"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise AbilityFragmentError(
                "Spell-cast keyword-trigger fragments have a closed schema"
            )
        if not isinstance(value["kind"], str):
            raise AbilityFragmentError(
                "Spell-cast keyword-trigger kind must be a string"
            )
        try:
            kind = SpellCastKeywordTriggerKind(value["kind"])
        except ValueError as exc:
            raise AbilityFragmentError(
                "Unsupported spell-cast keyword-trigger kind"
            ) from exc
        return cls(
            schema_version=value["schema_version"],
            kind=kind,
            amount=value["amount"],
        )


@dataclass(frozen=True, slots=True)
class DamageKeywordTriggerSpec:
    """One executable printed damage-result keyword ability instance."""

    kind: DamageKeywordTriggerKind
    amount: int
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise AbilityFragmentError(
                "Unsupported damage keyword-trigger fragment schema version"
            )
        if not isinstance(self.kind, DamageKeywordTriggerKind):
            raise AbilityFragmentError(
                "Unsupported damage keyword-trigger kind"
            )
        if type(self.amount) is not int or self.amount <= 0:
            raise AbilityFragmentError(
                "Damage keyword-trigger amounts must be positive integers"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "kind": self.kind.value,
            "amount": self.amount,
        }

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "DamageKeywordTriggerSpec":
        expected = {"schema_version", "kind", "amount"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise AbilityFragmentError(
                "Damage keyword-trigger fragments have a closed schema"
            )
        if not isinstance(value["kind"], str):
            raise AbilityFragmentError(
                "Damage keyword-trigger kind must be a string"
            )
        try:
            kind = DamageKeywordTriggerKind(value["kind"])
        except ValueError as exc:
            raise AbilityFragmentError(
                "Unsupported damage keyword-trigger kind"
            ) from exc
        return cls(
            schema_version=value["schema_version"],
            kind=kind,
            amount=value["amount"],
        )


@dataclass(frozen=True, slots=True)
class StaticComponentSpec:
    """One trusted static CardProgram component present in layer 6."""

    semantic_key: str
    schema_version: int = 1
    event: str | None = None
    grant_timestamp: int | None = None

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in (1, 2, 3):
            raise AbilityFragmentError(
                "Unsupported static-component fragment schema version"
            )
        if (self.schema_version == 1 and self.event is not None
                or self.schema_version == 2 and self.event != GRANTED_STATIC_COST_EVENT
                or self.schema_version == 3 and self.event != GRANTED_STATIC_CHARACTERISTIC_EVENT):
            raise AbilityFragmentError('Granted static component requires its closed cost event')
        if (self.schema_version != 3 and self.grant_timestamp is not None
                or self.grant_timestamp is not None and (type(self.grant_timestamp) is not int or self.grant_timestamp < 0)):
            raise AbilityFragmentError('Only version3 characteristic grants carry a nonnegative grant timestamp')
        if (
            type(self.semantic_key) is not str
            or not self.semantic_key.strip()
            or self.semantic_key != self.semantic_key.strip()
        ):
            raise AbilityFragmentError(
                "Static-component semantic keys must be nonempty canonical strings"
            )

    def to_dict(self) -> dict[str, Any]:
        value = {
            "schema_version": self.schema_version,
            "semantic_key": self.semantic_key,
        }
        if self.schema_version in {2, 3}:
            value['event'] = self.event
        if self.schema_version == 3:
            value['grant_timestamp'] = self.grant_timestamp
        return value

    @property
    def capability_id(self):
        return (GRANTED_STATIC_COST_CAPABILITY if self.schema_version == 2 else
            GRANTED_STATIC_CHARACTERISTIC_CAPABILITY if self.schema_version == 3 else None)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "StaticComponentSpec":
        expected = {"schema_version", "semantic_key"}
        if isinstance(value, Mapping) and value.get('schema_version') in {2, 3}:
            expected.add('event')
        if isinstance(value, Mapping) and value.get('schema_version') == 3:
            expected.add('grant_timestamp')
        if not isinstance(value, Mapping) or set(value) != expected:
            raise AbilityFragmentError(
                "Static-component fragments have a closed schema"
            )
        return cls(**dict(value))


StaticAbilityFragment: TypeAlias = (
    SimpleEnchantSpec
    | CopiableProgramSourceSpec
    | CopiableStaticInstanceSpec
    | TypedEnchantSpec
    | LinkedGraveyardCreatureEnchantSpec
    | ProtectionSpec
    | GrantedActivatedAbilitySpec
    | LinkedExileActivatedGrant
    | CrewPowerBonusSpec
    | CrewToughnessSpec
    | AttachedUntapRestraintSpec
    | EnchantedPlayerAttackRequirementSpec
    | BoundStaticDeclarationRulesSpec
    | GrantedTriggeredAbilitySpec
    | GrantedRiotSpec
    | FixedKeywordEntryCounterSpec
    | CombatKeywordTriggerSpec
    | DamageKeywordTriggerSpec
    | CombatPreventionDrawSpec
    | SpellCastKeywordTriggerSpec
    | ToxicSpec
    | PartnerWithSpec
    | DeckCopyLimitSpec
    | StaticComponentSpec
    | StaticComponentScopeSpec
    | CounterMaximumSpec
    | LegendRuleExemptionSpec
    | FixedCounterProhibitionSpec
    | TriggerMultiplierSpec
    | WardSpec
    | AllCreatureTypesCharacteristicDefinitionSpec
    | FixedCreatureSubtypeDefinitionSpec
    | ColorlessCharacteristicDefinitionSpec
    | AllColorsCharacteristicDefinitionSpec
    | AllNonbasicLandTypesDefinitionSpec
    | OffBattlefieldSelfCreatureSpec
    | ConditionalKeywordSpec
    | DynamicPowerToughnessSpec
    | QueryCharacteristicModifierSpec
    | QueryPowerToughnessDefinitionSpec
    | DefenderAttackPermission
    | BlockCapacitySpec
    | LandwalkBlockPermission
    | BlockAsThoughPermission
    | EnlistSpec
    | ExertAttackSpec
    | MutateSpec
    | AsUnblockedAssignmentPermission
    | ToughnessAssignmentSpec
    | AttachedGoadSpec
    | UmbraArmorSpec
    | DeclarationCostTemplate
    | DeclarationRequirementTemplate
    | DeclarationRestrictionTemplate
    | ActivationProhibitionSpec
)

_STATIC_ABILITY_FRAGMENT_TYPES = (StaticComponentSpec,) + tuple(
    fragment for fragment in get_args(StaticAbilityFragment) if fragment is not StaticComponentSpec
)


def _read_fragment_with_error(reader, errors, value):
    try:
        return reader(value)
    except errors as exc:
        raise AbilityFragmentError(str(exc)) from exc


def _read_fragment_model(model, errors, value):
    return _read_fragment_with_error(model.from_dict, errors, value)


def _read_fragment_mapping(model, value):
    return model.from_dict(dict(value))


_read_blocking_fragment = partial(_read_fragment_with_error, blocking_permission_from_dict, (ValueError,))


_COMPILED_FRAGMENT_READER = ContextVar('quorune_compiled_fragment_reader', default=None)


@contextmanager
def compiled_fragment_read_scope(read):
    """Use the caller's scoped descriptor reader for compiled fragments."""
    token = _COMPILED_FRAGMENT_READER.set(read)
    try:
        yield
    finally:
        _COMPILED_FRAGMENT_READER.reset(token)


def _read_compiled_fragment(model, value):
    decode = model.from_dict
    read = _COMPILED_FRAGMENT_READER.get()
    return read(value, decode) if read is not None else decode(value)


_FRAGMENT_WIRE_LAYOUT = (
    (GrantedRiotSpec, RIOT_GRANTED_FRAGMENT, partial(_read_fragment_with_error, GrantedRiotSpec.from_dict, (ValueError,))),
    (LinkedExileActivatedGrant, LINKED_EXILE_ACTIVATION_FRAGMENT, partial(_read_fragment_with_error, LinkedExileActivatedGrant.from_dict, (ValueError,))),
    (CombatPreventionDrawSpec, COMBAT_PREVENTION_DRAW_FRAGMENT),
    (CopiableStaticInstanceSpec, 'copiable_static_instance'),
    (CopiableProgramSourceSpec, 'copiable_program_source'),
    (SimpleEnchantSpec, 'enchant'),
    (TypedEnchantSpec, 'enchant_typed'),
    (LinkedGraveyardCreatureEnchantSpec, 'enchant_linked_graveyard_creature'),
    (ProtectionSpec, 'protection'),
    (GrantedActivatedAbilitySpec, 'granted_activated', partial(_read_compiled_fragment, GrantedActivatedAbilitySpec)),
    (CrewPowerBonusSpec, CREW_POWER_BONUS_KIND),
    (CrewToughnessSpec, CREW_TOUGHNESS_KIND),
    (AttachedUntapRestraintSpec, 'attached_untap_restraint'),
    (EnchantedPlayerAttackRequirementSpec, 'enchanted_player_attack_requirement'),
    (BoundStaticDeclarationRulesSpec, 'bound_static_declaration_rules'),
    (GrantedTriggeredAbilitySpec, 'granted_triggered'),
    (FixedKeywordEntryCounterSpec, FIXED_KEYWORD_ENTRY_FRAGMENT),
    (CombatKeywordTriggerSpec, 'combat_keyword_trigger'),
    (DamageKeywordTriggerSpec, 'damage_keyword_trigger'),
    (SpellCastKeywordTriggerSpec, 'spell_cast_keyword_trigger'),
    (ToxicSpec, TOXIC_ABILITY_FRAGMENT_KIND),
    (PartnerWithSpec, 'partner_with'),
    (DeckCopyLimitSpec, 'deck_copy_limit'),
    (StaticComponentSpec, 'static_component', partial(_read_compiled_fragment, StaticComponentSpec)),
    (StaticComponentScopeSpec, 'static_component_scope'),
    (CounterMaximumSpec, 'counter_maximum', partial(_read_fragment_model, CounterMaximumSpec, (CounterMaximumError,))),
    (LegendRuleExemptionSpec, 'legend_rule_exemption', partial(_read_fragment_model, LegendRuleExemptionSpec, (TypeError, ValueError))),
    (FixedCounterProhibitionSpec, 'counter_prohibition', partial(_read_fragment_model, FixedCounterProhibitionSpec, (CounterPermissionError, TypeError, ValueError))),
    (TriggerMultiplierSpec, 'trigger_multiplier'),
    (WardSpec, 'ward'),
    (AllCreatureTypesCharacteristicDefinitionSpec, 'all_creature_types_characteristic_definition', partial(_read_fragment_with_error, AllCreatureTypesCharacteristicDefinitionSpec.from_dict, (ValueError,))),
    (FixedCreatureSubtypeDefinitionSpec, 'fixed_creature_subtypes_definition',
     partial(_read_fragment_with_error, FixedCreatureSubtypeDefinitionSpec.from_dict, (ValueError,))),
    (ColorlessCharacteristicDefinitionSpec, 'colorless_characteristic_definition', partial(_read_fragment_with_error, ColorlessCharacteristicDefinitionSpec.from_dict, (ValueError,))),
    (AllNonbasicLandTypesDefinitionSpec, 'all_nonbasic_land_types_definition', partial(_read_fragment_with_error, AllNonbasicLandTypesDefinitionSpec.from_dict, (ValueError,))),
    (AllColorsCharacteristicDefinitionSpec, 'all_colors_characteristic_definition', partial(_read_fragment_with_error, AllColorsCharacteristicDefinitionSpec.from_dict, (ValueError,))),
    (OffBattlefieldSelfCreatureSpec, 'off_battlefield_self_creature', partial(_read_fragment_with_error, OffBattlefieldSelfCreatureSpec.from_dict, (ValueError,))),
    (ConditionalKeywordSpec, 'conditional_keyword', partial(_read_fragment_model, ConditionalKeywordSpec, (CharacteristicFragmentError,))),
    (DynamicPowerToughnessSpec, 'dynamic_power_toughness', partial(_read_fragment_model, DynamicPowerToughnessSpec, (CharacteristicFragmentError,))),
    (QueryCharacteristicModifierSpec, 'query_characteristic_modifier', partial(_read_fragment_model, QueryCharacteristicModifierSpec, (CharacteristicFragmentError,))),
    (QueryPowerToughnessDefinitionSpec, 'query_power_toughness_definition', partial(_read_fragment_model, QueryPowerToughnessDefinitionSpec, (CharacteristicFragmentError,))),
    (DefenderAttackPermission, 'defender_attack_permission'),
    (BlockCapacitySpec, 'block_capacity'),
    (BlockAsThoughPermission, 'bounded_block_as_though', _read_blocking_fragment, True),
    (LandwalkBlockPermission, 'landwalk_block_permission', _read_blocking_fragment, True),
    (EnlistSpec, 'enlist', partial(_read_fragment_mapping, EnlistSpec)),
    (ExertAttackSpec, 'exert_as_attacks', partial(_read_fragment_mapping, ExertAttackSpec)),
    (MutateSpec, 'mutate'),
    (AsUnblockedAssignmentPermission, 'as_unblocked_assignment'),
    (ToughnessAssignmentSpec, 'toughness_assignment_rule'),
    (AttachedGoadSpec, 'attached_goad', partial(_read_fragment_model, AttachedGoadSpec, (ValueError,))),
    (UmbraArmorSpec, 'umbra_armor'),
    (DeclarationCostTemplate, 'declaration_cost', partial(_read_fragment_model, DeclarationCostTemplate, (ValueError,))),
    (DeclarationRequirementTemplate, 'declaration_requirement', partial(_read_fragment_model, DeclarationRequirementTemplate, (ValueError,))),
    (DeclarationRestrictionTemplate, 'declaration_restriction', partial(_read_fragment_model, DeclarationRestrictionTemplate, (ValueError,))),
    (ActivationProhibitionSpec, 'activation_prohibition'),
)


def _fragment_wire_config():
    by_type, by_tag, ordered = {}, {}, []
    for model, tag, *reader in _FRAGMENT_WIRE_LAYOUT:
        by_type[model] = tag
        ordered.append((model, tag))
        callback = reader[0] if reader else None
        by_tag[tag] = (model, callback, len(reader) == 2)
    return by_type, by_tag, tuple(ordered), Mapping, AbilityFragmentError, thaw_value, stable_json


# These frozen models build their wire value directly from immutable slots.
# A replaced encoder or slot descriptor falls back to a separate output pass.
_STABLE_WIRE_MODELS = {
    model: tuple((field, getattr(model, field))
                 for field in ("__getattribute__", "to_dict", *model.__slots__))
    for model in (StaticComponentSpec, CopiableProgramSourceSpec, CopiableStaticInstanceSpec)
}
_STABLE_WIRE_ENCODER_CODES = {model: model.to_dict.__code__ for model in _STABLE_WIRE_MODELS}
_FRAGMENT_WIRE_CONFIG = (*_fragment_wire_config(), _STABLE_WIRE_ENCODER_CODES)


def ability_fragment_to_dict(fragment: StaticAbilityFragment) -> dict[str, Any]:
    if _native is None:
        raise RuntimeError("Build the native rules extension to encode ability fragments")
    return _native.encode_ability_fragment(fragment, _FRAGMENT_WIRE_CONFIG)


def ability_fragment_from_dict(value: Mapping[str, Any]) -> StaticAbilityFragment:
    if _native is None:
        raise RuntimeError("Build the native rules extension to decode ability fragments")
    return _native.decode_ability_fragment(value, _FRAGMENT_WIRE_CONFIG)


def canonical_ability_fragments(
    values: Iterable[StaticAbilityFragment | Mapping[str, Any]],
) -> tuple[StaticAbilityFragment, ...]:
    """Decode and order fragments while retaining every physical grant."""
    if type(values) in (tuple, list) and not values:
        return ()
    if _native is None:
        raise RuntimeError("Build the native rules extension to order ability fragments")
    return _native.canonical_ability_fragments(
        values, StaticComponentSpec, _STATIC_ABILITY_FRAGMENT_TYPES, _FRAGMENT_WIRE_CONFIG,
    )


def canonical_ability_fragment_dicts(
    values: Iterable[StaticAbilityFragment | Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Return detached wire fragments in canonical order, including duplicates."""
    if type(values) in (tuple, list) and not values:
        return []
    if _native is None:
        raise RuntimeError("Build the native rules extension to order and encode ability fragments")
    return _native.canonical_ability_fragment_dicts(
        values, StaticComponentSpec, _STATIC_ABILITY_FRAGMENT_TYPES, _FRAGMENT_WIRE_CONFIG, _STABLE_WIRE_MODELS,
    )


_STOCK_COMPILED_CANONICAL = canonical_ability_fragments
_STOCK_COMPILED_CANONICAL_CODE = canonical_ability_fragments.__code__
_STOCK_NATIVE_CANONICAL = getattr(_native, "canonical_ability_fragments", None)
_STOCK_NATIVE_FRAGMENT_DICTS = getattr(_native, "canonical_ability_fragment_dicts", None)
_COMPILED_FRAGMENT_DICTS_WITH_HINT = getattr(_native, "compiled_fragment_dicts_without_scope", None)
_STOCK_PRINTED_READER = _FRAGMENT_WIRE_CONFIG[1]["static_component"]
_STOCK_PRINTED_FROM_DICT = StaticComponentSpec.from_dict
_STOCK_FRAGMENT_MAPPING = Mapping
_STOCK_KEYWORD_SCOPE_MODEL = StaticComponentScopeSpec
_STOCK_PRINTED_MEMBERS = tuple(
    (name, member, function, getattr(function, "__code__", None))
    for name in ("__getattribute__", "__new__", "__init__", "__post_init__", "to_dict", "from_dict", *StaticComponentSpec.__slots__)
    for member in (vars(StaticComponentSpec).get(name),)
    for function in (getattr(member, "__func__", member),)
)
_STOCK_FRAGMENT_CACHE_READER = read_compiled_descriptor
_STOCK_FRAGMENT_CACHE_CODE = read_compiled_descriptor.__code__
_STOCK_FRAGMENT_ADAPTER = _read_compiled_fragment
_STOCK_FRAGMENT_ADAPTER_CODE = _STOCK_FRAGMENT_ADAPTER.__code__
_STOCK_NATIVE_DESCRIPTOR_CACHE = _read_frames._native_read_compiled_descriptor
_STOCK_DESCRIPTOR_CACHE_SELECTOR = _read_frames._compiled_descriptor_cache
_STOCK_DESCRIPTOR_CACHE_SELECTOR_CODE = _STOCK_DESCRIPTOR_CACHE_SELECTOR.__code__


def _printed_fragment_memo_is_unobserved() -> bool:
    frame = _read_frames._FRAME.get()
    if frame is None or _STOCK_NATIVE_DESCRIPTOR_CACHE is None:
        return True
    select_cache = _read_frames._compiled_descriptor_cache
    if (select_cache is not _STOCK_DESCRIPTOR_CACHE_SELECTOR
            or select_cache.__code__ is not _STOCK_DESCRIPTOR_CACHE_SELECTOR_CODE):
        return False
    batch = _read_frames._ORACLE_BATCH.get()
    if batch is None:
        cache = frame.compiled_descriptors
    elif (type(frame.host).__getattribute__ is object.__getattribute__
          and getattr_static(frame.host, "semantics", None) is batch.registry
          and getattr_static(type(batch.registry), "__get__", None) is None):
        cache = batch.compiled_descriptors
    else:
        # The live reader may invoke a semantics descriptor to choose the memo.
        return False
    return cache is None or _STOCK_PRINTED_FROM_DICT not in cache


def _compiled_fragment_wire_hint(values) -> tuple[list[dict[str, Any]], bool]:
    canonical_is_stock = (canonical_ability_fragments is _STOCK_COMPILED_CANONICAL
                          and canonical_ability_fragments.__code__ is _STOCK_COMPILED_CANONICAL_CODE)
    if type(values) in (tuple, list) and not values:
        return [], canonical_is_stock
    if (_COMPILED_FRAGMENT_DICTS_WITH_HINT is None or not canonical_is_stock
            or _native.canonical_ability_fragments is not _STOCK_NATIVE_CANONICAL
            or _native.canonical_ability_fragment_dicts is not _STOCK_NATIVE_FRAGMENT_DICTS):
        return canonical_ability_fragment_dicts(values), False
    wire, no_scope = _COMPILED_FRAGMENT_DICTS_WITH_HINT(
        values, StaticComponentSpec, _STATIC_ABILITY_FRAGMENT_TYPES, _FRAGMENT_WIRE_CONFIG,
        _STABLE_WIRE_MODELS, _STOCK_PRINTED_READER, _STOCK_PRINTED_MEMBERS,
    )
    if (no_scope and Mapping is _STOCK_FRAGMENT_MAPPING
            and StaticComponentScopeSpec is _STOCK_KEYWORD_SCOPE_MODEL
            and read_compiled_descriptor is _STOCK_FRAGMENT_CACHE_READER
            and read_compiled_descriptor.__code__ is _STOCK_FRAGMENT_CACHE_CODE
            and _read_compiled_fragment is _STOCK_FRAGMENT_ADAPTER
            and _read_compiled_fragment.__code__ is _STOCK_FRAGMENT_ADAPTER_CODE
            and _read_frames._native_read_compiled_descriptor is _STOCK_NATIVE_DESCRIPTOR_CACHE):
        return wire, _printed_fragment_memo_is_unobserved()
    return wire, False


def static_component_parts_from_canonical(
    fragments: tuple[StaticAbilityFragment, ...],
    *,
    include_scopes: bool = True,
) -> tuple[set[str], tuple[StaticComponentScopeSpec, ...]]:
    """Read declared identities and parent scopes in one pass."""
    if _native is None:
        raise RuntimeError("Build the native rules extension to read static component parts")
    return _native.split_static_component_fragments(
        fragments, StaticComponentSpec, StaticComponentScopeSpec if include_scopes else None,
    )


def static_component_parts(
    values: Iterable[StaticAbilityFragment | Mapping[str, Any]],
    *,
    include_scopes: bool = True,
) -> tuple[set[str], tuple[StaticComponentScopeSpec, ...]]:
    """Decode declared identities and retain parent scopes in canonical order."""
    partition = getattr(_native, "canonical_static_component_parts", None)
    if partition is None:
        # A standalone ABI v3 extension can still use these two existing exports.
        return static_component_parts_from_canonical(canonical_ability_fragments(values), include_scopes=include_scopes)
    if type(values) in (tuple, list) and not values:
        return set(), ()
    return partition(
        values, StaticComponentSpec, _STATIC_ABILITY_FRAGMENT_TYPES, _FRAGMENT_WIRE_CONFIG,
        _STABLE_WIRE_MODELS, StaticComponentScopeSpec if include_scopes else None,
    )


def declared_static_component_keys(
    values: Iterable[StaticAbilityFragment | Mapping[str, Any]],
) -> tuple[str, ...]:
    """Return static CardProgram identities before parent applicability."""
    keys, _ = static_component_parts(values, include_scopes=False)
    return tuple(sorted(keys))


def static_component_keys(
    values: Iterable[StaticAbilityFragment | Mapping[str, Any]],
    *,
    source_designations: Mapping[str, Any] | None = None,
) -> tuple[str, ...]:
    """Return effective static identities after shared parent applicability."""
    if type(values) in (tuple, list) and not values and _native is not None:
        return ()
    keys, scopes = static_component_parts(values)
    return _apply_static_component_scopes(keys, scopes, source_designations)


def static_component_keys_from_canonical(
    fragments: tuple[StaticAbilityFragment, ...],
    *,
    source_designations: Mapping[str, Any] | None = None,
) -> tuple[str, ...]:
    """Apply parent scopes to an already validated characteristic snapshot."""
    if type(fragments) in (tuple, list) and not fragments and _native is not None:
        return ()
    keys, scopes = static_component_parts_from_canonical(fragments)
    return _apply_static_component_scopes(keys, scopes, source_designations)


def _apply_static_component_scopes(keys, scopes, source_designations):
    return surviving_static_scope_keys(keys, scopes, source_designations) if scopes else tuple(sorted(keys))


def static_keyword_scope_keywords(
    values: Iterable[StaticAbilityFragment | Mapping[str, Any]],
) -> tuple[str, ...]:
    """Return keywords whose printed aggregate needs a typed static owner."""

    return tuple(
        sorted(
            {
                keyword
                for fragment in canonical_ability_fragments(values)
                if isinstance(fragment, StaticComponentScopeSpec)
                for keyword in fragment.keywords
            },
            key=str.casefold,
        )
    )


def _singular_protection_subtype(value: str) -> str | None:
    normalized = " ".join(value.casefold().split())
    if normalized in _PROTECTION_NONCREATURE_SUBTYPES:
        return normalized
    candidate = canonical_creature_subtype(normalized)
    if candidate is not None:
        return candidate
    irregular = {
        "elves": "elf",
        "werewolves": "werewolf",
    }
    candidate = irregular.get(normalized)
    if candidate is None and normalized.endswith("s"):
        candidate = normalized[:-1]
    return (
        canonical_creature_subtype(candidate)
        if candidate is not None
        else None
    )


def _predicate_protection_spec(quality: str) -> ProtectionSpec | None:
    predicate: ProtectionSourcePredicateSpec | None = None
    if quality == "each color":
        predicate = ProtectionSourcePredicateSpec(color_count="colored")
    elif quality in {"monocolored", "multicolored"}:
        predicate = ProtectionSourcePredicateSpec(color_count=quality)
    elif quality == "snow":
        predicate = ProtectionSourcePredicateSpec(supertypes_all=("snow",))
    elif match := re.fullmatch(
        r"mana value (?P<minimum>\d+) or greater",
        quality,
    ):
        predicate = ProtectionSourcePredicateSpec(
            minimum_mana_value=int(match.group("minimum"))
        )
    elif match := re.fullmatch(r"mana value (?P<maximum>[0-9]+) or less", quality):
        predicate = ProtectionSourcePredicateSpec(maximum_mana_value=int(match["maximum"]))
    elif match := re.fullmatch(
        r"non-(?P<subtype>[A-Za-z][A-Za-z '-]*) creatures",
        quality,
        re.IGNORECASE,
    ):
        subtype = _singular_protection_subtype(match.group("subtype"))
        if subtype is None:
            return None
        predicate = ProtectionSourcePredicateSpec(
            types_all=("creature",),
            excluded_subtypes=(subtype,),
        )
    elif match := re.fullmatch(
        r"(?P<supertype>legendary) creatures",
        quality,
        re.IGNORECASE,
    ):
        predicate = ProtectionSourcePredicateSpec(
            types_all=("creature",),
            supertypes_all=(match.group("supertype"),),
        )
    else:
        creature_match = re.fullmatch(
            r"(?P<subtype>[A-Za-z][A-Za-z '-]*) creatures",
            quality,
            re.IGNORECASE,
        )
        subtype_text = (
            creature_match.group("subtype")
            if creature_match is not None
            else quality
        )
        subtype = _singular_protection_subtype(subtype_text)
        if subtype is not None:
            predicate = ProtectionSourcePredicateSpec(
                types_all=(("creature",) if creature_match else ()),
                subtypes_all=(subtype,),
            )
    if predicate is None:
        return None
    return ProtectionSpec(
        ProtectionQualityKind.PREDICATE,
        schema_version=2,
        source_predicate=predicate,
    )


def _protection_quality_spec(quality: str) -> ProtectionSpec | None:
    if quality == "everything":
        return ProtectionSpec(ProtectionQualityKind.EVERYTHING)
    if quality in _COLOR_NAMES:
        return ProtectionSpec(
            ProtectionQualityKind.COLOR,
            _COLOR_NAMES[quality],
        )
    if quality in _CARD_TYPE_QUALITIES:
        return ProtectionSpec(
            ProtectionQualityKind.CARD_TYPE,
            _CARD_TYPE_QUALITIES[quality],
        )
    if quality in _SUBTYPE_QUALITIES:
        return ProtectionSpec(
            ProtectionQualityKind.SUBTYPE,
            _SUBTYPE_QUALITIES[quality],
        )
    return _predicate_protection_spec(quality)


def parse_protection_line(line: str) -> tuple[ProtectionSpec, ...] | None:
    """Compile one closed printed protection keyword line.

    Explicit repeated "from" clauses become independent typed qualities;
    runtime code never reparses the printed line.
    """

    match = re.fullmatch(
        r"protection from (?P<quality>[^.;]+)\.?",
        " ".join(str(line).strip().split()),
        re.IGNORECASE,
    )
    if match is None:
        return None
    quality = match.group("quality").casefold().strip()
    qualities = tuple(
        value.strip()
        for value in re.split(r",\s*(?:and\s+)?from\s+|\s+and from\s+", quality)
    )
    if not qualities or any(not value or ',' in value or " and " in value for value in qualities):
        return None
    specs = tuple(_protection_quality_spec(value) for value in qualities)
    if any(spec is None for spec in specs):
        return None
    return tuple(spec for spec in specs if spec is not None)


def enchant_specs(
    fragments: Iterable[StaticAbilityFragment],
) -> tuple[EnchantSpec, ...]:
    return tuple(
        fragment
        for fragment in fragments
        if isinstance(
            fragment,
            (
                SimpleEnchantSpec,
                TypedEnchantSpec,
                LinkedGraveyardCreatureEnchantSpec,
            ),
        )
    )


def protection_specs(
    fragments: Iterable[StaticAbilityFragment],
) -> tuple[ProtectionSpec, ...]:
    return tuple(
        fragment
        for fragment in fragments
        if isinstance(fragment, ProtectionSpec)
    )


def declaration_cost_specs(
    fragments: Iterable[StaticAbilityFragment],
) -> tuple[DeclarationCostTemplate, ...]:
    return tuple(
        fragment
        for fragment in fragments
        if isinstance(fragment, DeclarationCostTemplate)
    )


def declaration_requirement_specs(
    fragments: Iterable[StaticAbilityFragment],
) -> tuple[DeclarationRequirementTemplate, ...]:
    return tuple(
        fragment
        for fragment in fragments
        if isinstance(fragment, DeclarationRequirementTemplate)
    )


def declaration_restriction_specs(
    fragments: Iterable[StaticAbilityFragment],
) -> tuple[DeclarationRestrictionTemplate, ...]:
    return tuple(
        fragment
        for fragment in fragments
        if isinstance(fragment, DeclarationRestrictionTemplate)
    )


def activation_prohibition_specs(
    fragments: Iterable[StaticAbilityFragment],
) -> tuple[ActivationProhibitionSpec, ...]:
    return tuple(
        fragment
        for fragment in fragments
        if isinstance(fragment, ActivationProhibitionSpec)
    )


def granted_activated_specs(
    fragments: Iterable[StaticAbilityFragment],
) -> tuple[GrantedActivatedAbilitySpec, ...]:
    return tuple(
        fragment
        for fragment in fragments
        if isinstance(fragment, GrantedActivatedAbilitySpec)
    )


def granted_triggered_specs(
    fragments: Iterable[StaticAbilityFragment],
) -> tuple[GrantedTriggeredAbilitySpec, ...]:
    return tuple(
        fragment
        for fragment in fragments
        if isinstance(fragment, GrantedTriggeredAbilitySpec)
    )


def combat_keyword_trigger_specs(
    fragments: Iterable[StaticAbilityFragment],
) -> tuple[CombatKeywordTriggerSpec, ...]:
    return tuple(
        fragment
        for fragment in fragments
        if isinstance(fragment, CombatKeywordTriggerSpec)
    )


def spell_cast_keyword_trigger_specs(
    fragments: Iterable[StaticAbilityFragment],
) -> tuple[SpellCastKeywordTriggerSpec, ...]:
    return tuple(
        fragment
        for fragment in fragments
        if isinstance(fragment, SpellCastKeywordTriggerSpec)
    )


def damage_keyword_trigger_specs(
    fragments: Iterable[StaticAbilityFragment],
) -> tuple[DamageKeywordTriggerSpec, ...]:
    return tuple(
        fragment
        for fragment in fragments
        if isinstance(fragment, DamageKeywordTriggerSpec)
    )


def toxic_specs(
    fragments: Iterable[StaticAbilityFragment],
) -> tuple[ToxicSpec, ...]:
    return tuple(
        fragment
        for fragment in fragments
        if isinstance(fragment, ToxicSpec)
    )


def counter_maximum_specs(
    fragments: Iterable[StaticAbilityFragment],
) -> tuple[CounterMaximumSpec, ...]:
    return tuple(
        fragment
        for fragment in fragments
        if isinstance(fragment, CounterMaximumSpec)
    )


def counter_maximum_values(
    values: Iterable[StaticAbilityFragment | Mapping[str, Any]],
) -> dict[str, int]:
    """Return strict current maxima from one effective fragment collection."""

    return effective_counter_maximums(
        counter_maximum_specs(canonical_ability_fragments(values))
    )


__all__ = [
    "AllColorsCharacteristicDefinitionSpec",
    "AllCreatureTypesCharacteristicDefinitionSpec",
    "AbilityFragmentError",
    "CombatKeywordTriggerKind",
    "CombatKeywordTriggerSpec",
    "CounterMaximumSpec",
    "FixedCounterProhibitionSpec",
    "ConditionalKeywordSpec",
    "ColorlessCharacteristicDefinitionSpec",
    "CURRENT_ABILITY_FRAGMENT_COVERAGE",
    "STATIC_COMPONENT_SCOPE_FRAGMENT_HANDLER_ID",
    "DamageKeywordTriggerKind",
    "DamageKeywordTriggerSpec",
    "DynamicPowerToughnessSpec",
    "QueryCharacteristicModifierSpec",
    "QueryPowerToughnessDefinitionSpec",
    "DeclarationCostTemplate",
    "DeclarationRequirementTemplate",
    "DeclarationRestrictionTemplate",
    "GrantedActivatedAbilitySpec",
    "AttachedUntapRestraintSpec",
    "EnchantedPlayerAttackRequirementSpec",
    "BoundStaticDeclarationRulesSpec",
    "GrantedTriggeredAbilitySpec",
    "PartnerWithSpec",
    "ActivationProhibitionSpec",
    "PARTNER_WITH_FRAGMENT_HANDLER_ID",
    "ProtectionQualityKind",
    "ProtectionSourcePredicateSpec",
    "ProtectionSpec",
    "SpellCastKeywordTriggerKind",
    "SpellCastKeywordTriggerSpec",
    "StaticAbilityFragment",
    "StaticComponentSpec",
    "StaticComponentScopeSpec",
    "StaticComponentApplicabilitySpec",
    "TOXIC_ABILITY_FRAGMENT_KIND",
    "ToxicSpec",
    "TriggerMultiplierSpec",
    "WardSpec",
    "ability_fragment_from_dict",
    "ability_fragment_to_dict",
    "activation_prohibition_specs",
    "canonical_ability_fragment_dicts",
    "canonical_ability_fragments",
    "combat_keyword_trigger_specs",
    "decayed_ability_fragments",
    "counter_maximum_specs",
    "counter_maximum_values",
    "damage_keyword_trigger_specs",
    "declared_static_component_keys",
    "declaration_cost_specs",
    "declaration_requirement_specs",
    "declaration_restriction_specs",
    "enchant_specs",
    "granted_activated_specs",
    "granted_triggered_specs",
    "parse_protection_line",
    "protection_specs",
    "spell_cast_keyword_trigger_specs",
    "static_component_keys",
    "static_component_parts",
    "static_keyword_scope_keywords",
    "toxic_specs",
]

from __future__ import annotations

"""Closed values for one fixed multi-layer resolution characteristic result."""

from dataclasses import dataclass, replace
from enum import Enum
import re
from typing import Any, Mapping

from .all_colors import ALL_COLORS
from .continuous_effects import ContinuousEffectDuration, ContinuousOperation, Layer
from .creature_subtypes import CREATURE_SUBTYPES, canonical_creature_subtype
from .keyword_abilities import FIXED_CHARACTERISTIC_KEYWORDS, FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
from .live_battlefield_quantity_model import LiveBattlefieldQuantitySpec
from .object_predicate import ObjectQuerySpec
from .query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY
from .replacement.immutable import thaw_value, FrozenMap
from .resolution_characteristic_wire import CHARACTERISTIC_OPERATION, DERIVED_CHARACTERISTIC_INSTRUCTION_VERSION, RECIPIENT_MANA_VALUE
from .source_tap_effect import SOURCE_TAP_MODIFIER_VERSION, split_source_tap_effect
from .source_block_defender_model import SOURCE_BLOCK_DEFENDER_VERSION, SourceBlockDefenderSpec
from .type_subtype_vocabulary import CARD_TYPE_SUBTYPES
from .target_land_type_model import FIXED_TARGET_LAND_TYPE_VERSION, FixedTargetLandTypeSpec
from quorune.native_rules import translated_wire as _generated_decode



PERMANENT_CHARACTERISTIC_MECHANIC = "fixed-source-characteristics-until-end-of-turn"
PERMANENT_CHARACTERISTIC_CAPABILITY = (
    "continuous.resolution.fixed_source_characteristics_until_end_of_turn"
)
FIXED_TARGET_COLOR_VERSION = 14
FIXED_TARGET_COLOR_MECHANIC = "fixed-target-color-setting"
FIXED_TARGET_COLOR_CAPABILITY = "zone.object.fixed_resolution_color"
FIXED_TARGET_COLOR_ZONES = ("battlefield", "stack")
SUBTYPE_GRANT_INSTRUCTION_VERSION = 12
AVATAR_KEYWORD_GRANT_VERSION = 4
AVATAR_GRANTED_KEYWORDS = ("Flying", "First Strike", "Lifelink", "Hexproof")
FIXED_SUBTYPE_BASE_CAPABILITY = "continuous.resolution.fixed_base_with_added_creature_type"
CHOSEN_SUBTYPE_SETTING_VERSION = 15
CHOSEN_SUBTYPE_CHOICE_VERSION = 2
INDEFINITE_SOURCE_ANIMATION_VERSION = 17
INDEFINITE_SOURCE_ANIMATION_MECHANIC = "indefinite-source-animation"
INDEFINITE_SOURCE_ANIMATION_CAPABILITY = "continuous.resolution.indefinite_source_animation"
INDEFINITE_ENCHANTMENT_FORM_VERSION = 18
INDEFINITE_ENCHANTMENT_FORM_MECHANIC = "indefinite-enchantment-form"
INDEFINITE_ENCHANTMENT_FORM_CAPABILITY = "continuous.resolution.indefinite_enchantment_form"
TARGET_CARD_TYPE_ADDITION_VERSION = 20
TARGET_CARD_TYPE_COLOR_ADDITION_VERSION = 42
TARGET_CARD_TYPE_ADDITION_VERSIONS = frozenset({
    TARGET_CARD_TYPE_ADDITION_VERSION, TARGET_CARD_TYPE_COLOR_ADDITION_VERSION,
})
TARGET_CARD_TYPE_ADDITION_MECHANIC = "fixed-target-card-type-addition"
TARGET_CARD_TYPE_ADDITION_CAPABILITY = "continuous.resolution.fixed_target_card_type_addition"
INDEFINITE_TARGET_LAND_ANIMATION_VERSION = 21
LOYALTY_TARGET_LAND_ANIMATION_VERSION = 38
INDEFINITE_TARGET_CREATURE_OVERWRITE_VERSION = 39
INDEFINITE_TARGET_SUBTYPE_KEYWORD_VERSION = 43
TARGET_PLAYER_CREATURE_OVERWRITE_VERSION = 31
TARGET_CREATURE_ABILITY_LOSS_VERSION = 32
ALL_CREATURE_ABILITY_LOSS_VERSION = 40
NEXT_TURN_TARGET_LAND_ANIMATION_VERSION = 33
NEXT_TURN_TARGET_LAND_ANIMATION_MECHANIC = "untap-retaining-land-animation-next-turn"
NEXT_TURN_TARGET_LAND_ANIMATION_CAPABILITY = "continuous.resolution.untap_land_animation_next_turn"
NEXT_TURN_TARGET_LAND_ANIMATION_MECHANICS = (
    "tap-and-untap", "cr-611-continuous-effects", "cr-115-targets",
    NEXT_TURN_TARGET_LAND_ANIMATION_MECHANIC, "haste",
)
COUNTED_TARGET_LAND_ANIMATION_VERSION = 35
INDEFINITE_TARGET_ARTIFACT_ANIMATION_VERSION = 36
GRANTED_LAND_ANIMATION_VERSION = 37
GRANTED_MATCH_PROTECTION_VERSION = 41
COUNTED_TARGET_LAND_ANIMATION_CAPABILITY = "continuous.resolution.enchantment_count_land_animation"
GATE_COUNT_LAND_ANIMATION_CAPABILITY = "continuous.resolution.gate_count_land_animation"
INDEFINITE_TARGET_LAND_ANIMATION_MECHANIC = "indefinite-target-land-animation"
INDEFINITE_TARGET_LAND_ANIMATION_CAPABILITY = "continuous.resolution.indefinite_target_land_animation"
INDEFINITE_SOURCE_CHARACTERISTIC_VERSIONS = frozenset({
    INDEFINITE_SOURCE_ANIMATION_VERSION, INDEFINITE_ENCHANTMENT_FORM_VERSION, SOURCE_BLOCK_DEFENDER_VERSION,
})
DERIVED_CHARACTERISTIC_CAPABILITY = "continuous.resolution.derived_base_power_toughness"
FIXED_CHARACTERISTIC_INSTRUCTION_VERSIONS = frozenset({
    2, SUBTYPE_GRANT_INSTRUCTION_VERSION, SOURCE_TAP_MODIFIER_VERSION, CHOSEN_SUBTYPE_SETTING_VERSION,
    DERIVED_CHARACTERISTIC_INSTRUCTION_VERSION, *TARGET_CARD_TYPE_ADDITION_VERSIONS,
    INDEFINITE_TARGET_LAND_ANIMATION_VERSION, FIXED_TARGET_LAND_TYPE_VERSION,
    TARGET_PLAYER_CREATURE_OVERWRITE_VERSION, TARGET_CREATURE_ABILITY_LOSS_VERSION,
    ALL_CREATURE_ABILITY_LOSS_VERSION,
    NEXT_TURN_TARGET_LAND_ANIMATION_VERSION, LOYALTY_TARGET_LAND_ANIMATION_VERSION,
    COUNTED_TARGET_LAND_ANIMATION_VERSION, INDEFINITE_TARGET_ARTIFACT_ANIMATION_VERSION,
    GRANTED_LAND_ANIMATION_VERSION, INDEFINITE_TARGET_CREATURE_OVERWRITE_VERSION, GRANTED_MATCH_PROTECTION_VERSION,
    INDEFINITE_TARGET_SUBTYPE_KEYWORD_VERSION,
    *INDEFINITE_SOURCE_CHARACTERISTIC_VERSIONS,
})
# CR 205.3g-k/q, pinned with the repository's 2026-08-07 rules index.
# Every non-retaining animation in this closed model sets Creature alone.
# Remove subtypes correlated with the lost types, not retained creature types.
_LOST_NONCREATURE_SUBTYPES = tuple(sorted("""
Attraction Blood Bobblehead Book Clue Contraption Equipment Food Fortification
Gold Incubator Infinity Junk Lander Map Mutagen Powerstone Spacecraft Stone
Treasure Vehicle Vibranium Aura Background Cartouche Case Class Curse Plan
Role Room Rune Saga Shard Shrine Cave Desert Forest Gate Island Lair Locus Mine
Mountain Plains Planet Power-Plant Sphere Swamp Tower Town Urza's
Ajani Aminatou Angrath Arlinn Ashiok Bahamut Basri Bolas Calix Chandra Comet Dack
Dakkon Daretti Davriel Dellian Dihada Domri Dovin Ellywick Elminster Elspeth
Estrid Freyalise Garruk Gideon Grist Guff Huatli Jace Jared Jaya Jeska Kaito Karn
Kasmina Kaya Kiora Koth Liliana Lolth Lukka Minsc Mordenkainen Nahiri Narset Niko
Nissa Nixilis Oko Quintorius Ral Rowan Saheeli Samut Sarkhan Serra Sivitri Sorin
Szat Tamiyo Tasha Teferi Teyo Tezzeret Tibalt Tyvar Ugin Urza Venser Vivien
Vraska Vronos Will Windgrace Wrenn Xenagos Yanggu Yanling Zariel
Adventure Arcane Lesson Omen Trap Siege
""".split()))


def fixed_target_color_schema() -> dict[str, Any]:
    return {"zones": ["stack", "battlefield"], "categories": ["spell", "permanent"], "count": 1}


def decode_fixed_target_color(effect: Mapping[str, Any], *, materialized: bool = False):
    fields = {"op", "schema_version", "card", "colors", "duration"}
    allowed = fields | ({"_runtime_source", "reason"} if materialized else set())
    if (not isinstance(effect, Mapping) or not fields <= set(effect) <= allowed
            or effect["op"] != CHARACTERISTIC_OPERATION
            or type(effect["schema_version"]) is not int or effect["schema_version"] != FIXED_TARGET_COLOR_VERSION):
        raise ValueError("Fixed target color requires its closed versioned instruction")
    reference = effect["card"]
    if (type(reference) is not str or not reference
            or (reference.startswith("$") if materialized else reference != "$target.0")):
        raise ValueError("Fixed target color requires its declared spell or permanent")
    raw_colors = effect["colors"]
    if (not isinstance(raw_colors, (list, tuple)) or len(raw_colors) > 1
            or any(type(color) is not str or color not in ALL_COLORS for color in raw_colors)):
        raise ValueError("Fixed target color requires one printed color or colorless")
    duration = effect["duration"]
    if type(duration) is not str or duration not in ("zone_object", "until_end_of_turn"):
        raise ValueError("Fixed target color has an unsupported duration")
    return reference, tuple(raw_colors), ContinuousEffectDuration(duration)


@dataclass(frozen=True, slots=True)
class ZeroBasePowerSpec:
    """One targeted creature has base power zero. Its toughness remains independent."""

    def to_dict(self):
        return {"schema_version": 3, "base_power": 0}

    def layer_operations(self):
        return ((Layer.POWER_TOUGHNESS, "7b", (ContinuousOperation("set_power", 0),)),)


@dataclass(frozen=True, slots=True)
class FixedResolutionCharacteristicsSpec:
    card_types: tuple[str, ...] | None = None
    creature_subtypes: tuple[str, ...] | None = None
    colors: tuple[str, ...] | None = None
    retain_types: bool = False
    retain_creature_subtypes: bool = False
    remove_all_abilities: bool = False
    keywords: tuple[str, ...] = ()
    base_power: int = 0
    base_toughness: int = 0
    schema_version: int = 2

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 2:
            raise ValueError("Fixed resolution characteristics require version 2")
        for flag in (self.retain_types, self.retain_creature_subtypes, self.remove_all_abilities):
            if type(flag) is not bool:
                raise ValueError("Characteristic flags must be strict booleans")
        if any(type(value) is not int or value < 0 for value in (self.base_power, self.base_toughness)):
            raise ValueError("Base characteristics must be nonnegative integers")
        if self.card_types is not None and self.card_types not in (("Creature",), ("Artifact", "Creature")):
            raise ValueError("Animation requires a closed creature card-type set")
        if self.card_types is not None and not self.retain_types and self.card_types != ("Creature",):
            raise ValueError("Non-retaining animation replaces card types with Creature")
        if self.creature_subtypes is not None and (
            self.card_types is None or len(set(self.creature_subtypes)) != len(self.creature_subtypes)
            or any(type(value) is not str or canonical_creature_subtype(value) is None or value != canonical_creature_subtype(value).title() for value in self.creature_subtypes)
        ):
            raise ValueError("Animation creature subtypes are not canonical")
        if self.colors is not None and (
            any(type(value) is not str or value not in ALL_COLORS for value in self.colors)
            or tuple(color for color in ALL_COLORS if color in self.colors) != self.colors
        ):
            raise ValueError("Animation colors are not canonical")
        if self.card_types is None and (self.retain_types or self.retain_creature_subtypes):
            raise ValueError("Base-only effects cannot carry type-retention flags")
        if self.retain_creature_subtypes and not self.retain_types:
            raise ValueError("Retained creature subtypes require retained prior types")
        if len(self.keywords) > 3 or len(set(self.keywords)) != len(self.keywords) or any(
            type(value) is not str or value not in FIXED_CHARACTERISTIC_KEYWORDS for value in self.keywords
        ):
            raise ValueError("Animation keywords are outside the fixed vocabulary")

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version":self.schema_version,
                "card_types":list(self.card_types) if self.card_types is not None else None,
                "creature_subtypes":list(self.creature_subtypes) if self.creature_subtypes is not None else None,
                "colors":list(self.colors) if self.colors is not None else None,
                "retain_types":self.retain_types,"retain_creature_subtypes":self.retain_creature_subtypes,
                "remove_all_abilities":self.remove_all_abilities,"keywords":list(self.keywords),
                "base_power":self.base_power,"base_toughness":self.base_toughness}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "FixedResolutionCharacteristicsSpec":
        if not isinstance(value, Mapping) or set(value) != set(cls().to_dict()):
            raise ValueError("Fixed characteristics use a closed versioned schema")
        values = dict(value)
        for field in ("card_types", "creature_subtypes", "colors", "keywords"):
            raw = values[field]
            if raw is not None:
                if not isinstance(raw, (list, tuple)):
                    raise ValueError("Characteristic vocabularies require arrays")
                values[field] = tuple(raw)
        if values["keywords"] is None:
            raise ValueError("Characteristic keywords cannot be null")
        return cls(**values)

    def layer_operations(
        self, *, granted_abilities: tuple[ContinuousOperation, ...] = (),
    ) -> tuple[tuple[Layer, str, tuple[ContinuousOperation, ...]], ...]:
        result: list[tuple[Layer, str, tuple[ContinuousOperation, ...]]] = []
        types: list[ContinuousOperation] = []
        if self.card_types is not None:
            types.append(ContinuousOperation("add_types" if self.retain_types else "set_types", self.card_types, field="card_types"))
            if not self.retain_types:
                types.append(ContinuousOperation(
                    "remove_types", _LOST_NONCREATURE_SUBTYPES, field="subtypes"
                ))
            if self.creature_subtypes is not None:
                if not self.retain_creature_subtypes:
                    # A specified creature subtype replaces that subtype set;
                    # retained land/artifact subtype sets are not replaced.
                    types.append(ContinuousOperation("remove_types", tuple(sorted(value.title() for value in CREATURE_SUBTYPES)), field="subtypes"))
                if self.creature_subtypes:
                    types.append(ContinuousOperation("add_types", self.creature_subtypes, field="subtypes"))
        if types:
            result.append((Layer.TYPE,"4",tuple(types)))
        if self.colors is not None:
            operation = ContinuousOperation("set_colors",self.colors) if self.colors else ContinuousOperation("remove_all_colors")
            result.append((Layer.COLOR,"5",(operation,)))
        abilities = ((ContinuousOperation("remove_all_abilities"),) if self.remove_all_abilities else ()) + tuple(
            ContinuousOperation("add_ability",keyword) for keyword in self.keywords) + granted_abilities
        if abilities:
            result.append((Layer.ABILITY,"6",abilities))
        result.append((Layer.POWER_TOUGHNESS,"7b",(
            ContinuousOperation("set_power_toughness",(self.base_power,self.base_toughness)),)))
        return tuple(result)


@dataclass(frozen=True, slots=True)
class IndefiniteSourceAnimationSpec:
    settings: FixedResolutionCharacteristicsSpec
    protection_color: str | None = None

    def __post_init__(self) -> None:
        settings = self.settings
        if (not isinstance(settings, FixedResolutionCharacteristicsSpec)
                or settings.card_types != ("Creature",) or not settings.creature_subtypes
                or settings.retain_types != settings.retain_creature_subtypes
                or settings.remove_all_abilities or settings.colors is not None):
            raise ValueError("Indefinite source animation requires a closed creature form")
        if self.protection_color is not None and (
            type(self.protection_color) is not str or self.protection_color not in ALL_COLORS
        ):
            raise ValueError("Indefinite source protection requires one fixed color")

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> IndefiniteSourceAnimationSpec:
        if not isinstance(value, Mapping) or set(value) != {"settings", "protection_color"}:
            raise ValueError("Indefinite source animation fields are malformed")
        return cls(FixedResolutionCharacteristicsSpec.from_dict(value["settings"]), value["protection_color"])

    def to_dict(self) -> dict[str, Any]:
        return {"settings": self.settings.to_dict(), "protection_color": self.protection_color}

    @property
    def capability_dependencies(self) -> tuple[str, ...]:
        return (INDEFINITE_SOURCE_ANIMATION_CAPABILITY,
                *(capability for keyword in self.settings.keywords
                  for capability in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[keyword]),
                *(("protection.typed.debt",) if self.protection_color is not None else ()))

    def layer_operations(self) -> tuple[tuple[Layer, str, tuple[ContinuousOperation, ...]], ...]:
        from .ability_fragments import ProtectionQualityKind, ProtectionSpec, ability_fragment_to_dict

        if self.protection_color is None:
            return self.settings.layer_operations()
        protection = ProtectionSpec(ProtectionQualityKind.COLOR, self.protection_color)
        return self.settings.layer_operations(granted_abilities=(
            ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(protection)),
        ))


@dataclass(frozen=True, slots=True)
class IndefiniteTargetArtifactAnimationSpec:
    """Add a retaining 0/0 Robot creature form to one current artifact."""

    duration = ContinuousEffectDuration.ZONE_OBJECT

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or value:
            raise ValueError("Fixed artifact animation uses its complete retaining form")
        return cls()

    def layer_operations(self):
        return FixedResolutionCharacteristicsSpec(
            card_types=("Artifact", "Creature"), creature_subtypes=("Robot",),
            retain_types=True, retain_creature_subtypes=True, base_power=0, base_toughness=0,
        ).layer_operations()


@dataclass(frozen=True, slots=True)
class IndefiniteTargetLandAnimationSpec:
    """One resolution-bound land creature form that retains every prior type."""

    settings: FixedResolutionCharacteristicsSpec
    duration = ContinuousEffectDuration.ZONE_OBJECT

    def __post_init__(self):
        value=self.settings
        if (not isinstance(value,FixedResolutionCharacteristicsSpec) or value.card_types!=("Creature",)
                or not value.creature_subtypes or not value.retain_types or not value.retain_creature_subtypes
                or value.remove_all_abilities or value.colors is not None):
            raise ValueError('Indefinite target land animation requires a retaining creature form')

    def to_dict(self):return {'settings':self.settings.to_dict()}

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,Mapping) or set(value)!={'settings'}:
            raise ValueError('Indefinite target land animation fields are closed')
        return cls(FixedResolutionCharacteristicsSpec.from_dict(value['settings']))

    @property
    def capability_dependencies(self):
        return tuple(sorted({INDEFINITE_TARGET_LAND_ANIMATION_CAPABILITY,'target.revalidate_resolution',
            *(cap for keyword in self.settings.keywords for cap in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[keyword])}))

    def layer_operations(self):return self.settings.layer_operations()


@dataclass(frozen=True, slots=True)
class ColoredLandAnimationSpec:
    """One exact targeting domain and retaining form, independent of controller."""

    form: str
    duration = ContinuousEffectDuration.ZONE_OBJECT

    def __post_init__(self):
        if type(self.form) is not str or self.form not in {"green_land", "blue_snow_land", "black_green_forest"}:
            raise ValueError("Unsupported colored land animation")

    @property
    def settings(self):
        colors, subtypes, keywords, size = {
            "green_land": (("G",), None, (), 2),
            "blue_snow_land": (("U",), ("Elemental",), ("Flying",), 2),
            "black_green_forest": (("B", "G"), ("Elemental", "Horror"), (), 4),
        }[self.form]
        return FixedResolutionCharacteristicsSpec(
            card_types=("Creature",), creature_subtypes=subtypes, retain_types=True,
            retain_creature_subtypes=True, colors=colors, keywords=keywords,
            base_power=size, base_toughness=size,
        )

    def target_schema(self):
        base = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1}
        if self.form == "black_green_forest":
            return {**base, "subtypes_any": ["forest"]}
        if self.form == "blue_snow_land":
            return {**base, "types_any": ["land"], "supertypes_any": ["snow"]}
        return {**base, "types_any": ["land"]}

    def to_dict(self):
        return {"land_form": self.form, "settings": self.settings.to_dict()}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"land_form", "settings"}:
            raise ValueError("Colored land animation fields are closed")
        spec = cls(value["land_form"])
        if FixedResolutionCharacteristicsSpec.from_dict(value["settings"]) != spec.settings:
            raise ValueError("Land animation does not match its exact printed characteristics")
        return spec

    @property
    def capability_dependencies(self):
        from .rules.permanent_predicate_capability_shapes import direct_target_predicate_capabilities

        return tuple(sorted({
            INDEFINITE_TARGET_LAND_ANIMATION_CAPABILITY, "target.revalidate_resolution",
            *direct_target_predicate_capabilities(self.target_schema()),
            *(cap for keyword in self.settings.keywords for cap in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[keyword]),
        }))

    def layer_operations(self):
        return self.settings.layer_operations()


def loyalty_target_land_animation_spec():
    return IndefiniteTargetLandAnimationSpec(FixedResolutionCharacteristicsSpec(
        card_types=("Creature",), creature_subtypes=("Elemental",), retain_types=True,
        retain_creature_subtypes=True, keywords=("Haste", "Vigilance"), base_power=0, base_toughness=0,
    ))


def next_turn_target_land_animation_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
            "types_any": ["land"], "controller_relation": "you"}


def next_turn_target_land_animation_settings():
    return FixedResolutionCharacteristicsSpec(
        card_types=("Creature",), creature_subtypes=("Elemental",), retain_types=True,
        retain_creature_subtypes=True, keywords=("Haste",), base_power=5, base_toughness=5,
    )


def next_turn_target_land_animation_effects():
    return (
        {"op": "untap", "card": "$target.0"},
        {"op": CHARACTERISTIC_OPERATION, "schema_version": NEXT_TURN_TARGET_LAND_ANIMATION_VERSION,
         "card": "$target.0", "characteristics": next_turn_target_land_animation_settings().to_dict()},
    )


class IndefiniteEnchantmentFormSpec:
    """One closed layer-four type setting on the original source."""

    __slots__ = ()

    capability_dependencies = (INDEFINITE_ENCHANTMENT_FORM_CAPABILITY,)

    def layer_operations(self) -> tuple[tuple[Layer, str, tuple[ContinuousOperation, ...]], ...]:
        return ((Layer.TYPE, "4", (
            ContinuousOperation("set_types", ("Enchantment",), field="card_types"),
        )),)


def controlled_creature_base_query(controller: str = "$controller") -> ObjectQuerySpec:
    return ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), controller=controller)


@dataclass(frozen=True, slots=True)
class DerivedResolutionCharacteristicsSpec:
    """One resolved quantity supplies both base stats of the selected objects."""

    settings: FixedResolutionCharacteristicsSpec
    quantity: Any
    offset: int = 0

    def __post_init__(self) -> None:
        from .query_effect_amount_model import CastXAmountSpec

        if self.quantity == "greatest_owned_commander_mana_value":
            if type(self.offset) is not int or self.offset or self.settings != commander_plant_settings():
                raise ValueError("Commander mana value requires the retaining Plant form")
            return
        if (not isinstance(self.settings, FixedResolutionCharacteristicsSpec)
                or self.settings.base_power or self.settings.base_toughness
                or self.settings.keywords or self.settings.remove_all_abilities
                or type(self.offset) is not int or self.offset not in (0, 1)):
            raise ValueError("Derived base stats require closed characteristic settings")
        if self.settings.card_types is None and (
            self.settings != FixedResolutionCharacteristicsSpec()
            or self.offset or self.quantity == RECIPIENT_MANA_VALUE
        ):
            raise ValueError("Base-only settings require an unmodified announced X")
        if self.quantity == RECIPIENT_MANA_VALUE:
            if self.offset or self.settings != FixedResolutionCharacteristicsSpec(
                    card_types=("Artifact", "Creature"), retain_types=True, retain_creature_subtypes=True):
                raise ValueError("Recipient mana value requires a type-retaining artifact animation")
        elif not (self.quantity == CastXAmountSpec() or type(self.quantity) is int and self.quantity >= 0):
            raise ValueError("Derived base stats require mana value or nonnegative announced X")

    def to_dict(self) -> dict[str, Any]:
        from .query_effect_amount_model import CastXAmountSpec

        settings = self.settings.to_dict()
        del settings["base_power"], settings["base_toughness"]
        quantity = self.quantity.to_dict() if isinstance(self.quantity, CastXAmountSpec) else self.quantity
        return {"settings": settings, "quantity": quantity, "offset": self.offset}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any], *, resolved: bool = False) -> DerivedResolutionCharacteristicsSpec:
        from .query_effect_amount_model import CastXAmountSpec

        if (not isinstance(value, Mapping) or set(value) != {"settings", "quantity", "offset"}
                or not isinstance(value["settings"], Mapping)
                or {"base_power", "base_toughness"} & set(value["settings"])):
            raise ValueError("Derived characteristic fields are malformed")
        quantity = value["quantity"]
        if quantity != RECIPIENT_MANA_VALUE and quantity != "greatest_owned_commander_mana_value":
            if resolved:
                if type(quantity) is not int:
                    raise ValueError("The declared base amount was not resolved")
            else:
                quantity = CastXAmountSpec.from_dict(quantity)
        settings = FixedResolutionCharacteristicsSpec.from_dict({**value["settings"], "base_power": 0, "base_toughness": 0})
        return cls(settings, quantity, value["offset"])

    @property
    def is_base_only(self) -> bool:
        return self.settings.card_types is None

    def materialize(self, amount: int) -> FixedResolutionCharacteristicsSpec:
        base = amount + self.offset
        return replace(self.settings, base_power=base, base_toughness=base)


@dataclass(frozen=True, slots=True)
class CountedTargetLandAnimationSpec:
    """Freeze a current controlled permanent count when the land animation resolves."""

    gates: bool = False

    def __post_init__(self):
        if type(self.gates) is not bool:
            raise ValueError("Unknown counted land animation mode")

    @property
    def keywords(self):
        return ("Haste",) if self.gates else ("Trample", "Haste")

    @property
    def quantity(self) -> LiveBattlefieldQuantitySpec:
        return LiveBattlefieldQuantitySpec(
            query=(ObjectQuerySpec(zones=("battlefield",), subtypes_all=("gate",)) if self.gates
                   else ObjectQuerySpec(zones=("battlefield",), types_all=("enchantment",))),
            controller_relation="source_controller",
        )

    def effect(self) -> dict[str, Any]:
        return {
            "op": CHARACTERISTIC_OPERATION, "schema_version": COUNTED_TARGET_LAND_ANIMATION_VERSION,
            "card": "$target.0", "characteristics": {
                "quantity": self.quantity.to_dict(), **({"double_gate_count": True} if self.gates else {}),
            },
        }

    def materialize(self, amount: int) -> FixedResolutionCharacteristicsSpec:
        return FixedResolutionCharacteristicsSpec(
            card_types=("Creature",), creature_subtypes=("Citizen" if self.gates else "Elemental",), retain_types=True,
            retain_creature_subtypes=True, keywords=self.keywords,
            base_power=2 * amount if self.gates else amount, base_toughness=2 * amount if self.gates else amount,
        )


@dataclass(frozen=True, slots=True)
class FixedResolutionSubtypeGrantSpec:
    """Add a creature subtype, with either keywords or a fixed base-setting cohort."""

    subtype: str
    keywords: tuple[str, ...] = ()
    schema_version: int = 3
    base_power_toughness: tuple[int, int] | None = None

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in (3, AVATAR_KEYWORD_GRANT_VERSION):
            raise ValueError("Fixed subtype grants require an existing result version")
        if self.schema_version == AVATAR_KEYWORD_GRANT_VERSION:
            if (self.subtype != "Avatar" or self.keywords != AVATAR_GRANTED_KEYWORDS
                    or self.base_power_toughness is not None):
                raise ValueError("The Avatar result requires its original four keyword grants")
            return
        if type(self.subtype) is not str:
            raise ValueError("Fixed subtype grants require a canonical creature subtype")
        subtype = canonical_creature_subtype(self.subtype)
        if subtype is None or self.subtype != subtype.title():
            raise ValueError("Fixed subtype grants require a canonical creature subtype")
        if (
            not isinstance(self.keywords, tuple) or len(self.keywords) > 3
            or any(type(value) is not str or value not in FIXED_CHARACTERISTIC_KEYWORDS for value in self.keywords)
            or len(self.keywords) != len(set(self.keywords))
        ):
            raise ValueError("Fixed subtype grant keywords are outside the represented vocabulary")
        base = self.base_power_toughness
        if base is not None and (self.keywords or not isinstance(base, tuple) or len(base) != 2
                                 or any(type(value) is not int or value < 0 for value in base)):
            raise ValueError("Additive subtype with base stats requires two fixed values and no keyword changes")

    def to_dict(self) -> dict[str, Any]:
        result = {"schema_version": self.schema_version, "subtype": self.subtype, "keywords": list(self.keywords)}
        if self.base_power_toughness is not None:
            result["base_power_toughness"] = list(self.base_power_toughness)
        return result

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> FixedResolutionSubtypeGrantSpec:
        expected = {"schema_version", "subtype", "keywords"}
        if not isinstance(value, Mapping) or set(value) not in (expected, expected | {"base_power_toughness"}):
            raise ValueError("Fixed subtype grant has an invalid shape")
        if not isinstance(value["keywords"], (list, tuple)):
            raise ValueError("Fixed subtype grant keywords must be ordered")
        base = value.get("base_power_toughness")
        if "base_power_toughness" in value and not isinstance(base, (list, tuple)):
            raise ValueError("Fixed subtype grant base stats must be ordered")
        return cls(value["subtype"], tuple(value["keywords"]), value["schema_version"],
                   tuple(base) if base is not None else None)

    @classmethod
    def _from_indefinite_keyword_instruction(
        cls, value: Mapping[str, Any], *, resolved: bool,
    ) -> tuple[FixedResolutionSubtypeGrantSpec, str]:
        expected = {"op", "schema_version", "characteristics", "card"}
        if value.get("op") != CHARACTERISTIC_OPERATION or set(value) != expected:
            raise ValueError("An indefinite subtype and keyword need one exact target")
        card = value["card"]
        spec = cls.from_dict(value["characteristics"])
        if (type(card) is not str or not card or (card.startswith("$") if resolved else card != "$target.0")
                or spec.schema_version != 3 or len(spec.keywords) != 1 or spec.base_power_toughness is not None):
            raise ValueError("An indefinite subtype and keyword require their original target and layers")
        return spec, card

    def layer_operations(self) -> tuple[tuple[Layer, str, tuple[ContinuousOperation, ...]], ...]:
        additions = (ContinuousOperation("add_types", (self.subtype,), field="subtypes"),)
        abilities = tuple(ContinuousOperation("add_ability", keyword) for keyword in self.keywords)
        result = ((Layer.TYPE, "4", additions),)
        if self.base_power_toughness is not None:
            return (*result, (Layer.POWER_TOUGHNESS, "7b",
                             (ContinuousOperation("set_power_toughness", self.base_power_toughness),)))
        return (*result, (Layer.ABILITY, "6", abilities)) if abilities else result


def controlled_subtype_creature_query(subtype: str, *, controller: str = "$controller") -> ObjectQuerySpec:
    return ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
                           controller=controller, subtypes_all=(subtype,))


def is_fixed_subtype_base_instruction(value: Mapping[str, Any]) -> bool:
    return (value.get("op") == CHARACTERISTIC_OPERATION and value.get("schema_version") == SUBTYPE_GRANT_INSTRUCTION_VERSION
            and isinstance(value.get("characteristics"), Mapping) and "base_power_toughness" in value["characteristics"])


@dataclass(frozen=True, slots=True)
class FixedResolutionCardTypeAdditionSpec:
    card_type: str
    duration: ContinuousEffectDuration
    power: int = 0
    toughness: int = 0
    added_color: str | None = None

    def __post_init__(self) -> None:
        if (type(self.card_type) is not str or self.card_type != self.card_type.title()
                or self.card_type.casefold() not in CARD_TYPE_SUBTYPES.keys() - {"instant", "sorcery", "kindred"}):
            raise ValueError("Card type additions require a canonical permanent type")
        if (not isinstance(self.duration, ContinuousEffectDuration)
                or self.duration not in {ContinuousEffectDuration.UNTIL_END_OF_TURN, ContinuousEffectDuration.ZONE_OBJECT}
                or type(self.power) is not int or type(self.toughness) is not int):
            raise ValueError("Card type additions require a closed duration and fixed stat deltas")
        if self.added_color is not None and (
            self.added_color != "U" or self.card_type != "Artifact" or self.power or self.toughness
            or self.duration is not ContinuousEffectDuration.UNTIL_END_OF_TURN
        ):
            raise ValueError("The combined addition requires the exact temporary blue artifact result")

    @property
    def capability_dependencies(self) -> tuple[str, ...]:
        return (TARGET_CARD_TYPE_ADDITION_CAPABILITY, "target.revalidate_resolution")

    def to_dict(self) -> dict[str, Any]:
        result = {"card_type": self.card_type, "duration": self.duration.value, "power": self.power,
                  "toughness": self.toughness}
        if self.added_color is not None:
            result["added_color"] = self.added_color
        return result

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any], *, with_color: bool = False,
    ) -> FixedResolutionCardTypeAdditionSpec:
        fields = {"card_type", "duration", "power", "toughness"}
        if with_color:
            fields.add("added_color")
        if (not isinstance(value, Mapping) or set(value) != fields
                or with_color and value["added_color"] != "U"):
            raise ValueError("Card type addition has a closed schema")
        return cls(value["card_type"], ContinuousEffectDuration(value["duration"]),
                   value["power"], value["toughness"], value.get("added_color"))

    def layer_operations(self) -> tuple[tuple[Layer, str, tuple[ContinuousOperation, ...]], ...]:
        types = ContinuousOperation("add_types", (self.card_type,), field="card_types")
        result = ((Layer.TYPE, "4", (types,)),)
        if self.added_color is not None:
            color = ContinuousOperation("add_colors", (self.added_color,))
            return (*result, (Layer.COLOR, "5", (color,)))
        if self.power or self.toughness:
            modifier = FixedResolutionModifierSpec(self.power, self.toughness)
            return (*result, *modifier.layer_operations())
        return result


@dataclass(frozen=True, slots=True)
class FixedResolutionModifierSpec:
    power: int
    toughness: int

    def __post_init__(self) -> None:
        if type(self.power) is not int or type(self.toughness) is not int or not (self.power or self.toughness):
            raise ValueError("Fixed modifier requires a nonzero pair of integer deltas")

    def layer_operations(self) -> tuple[tuple[Layer, str, tuple[ContinuousOperation, ...]], ...]:
        operation = ContinuousOperation("modify_power_toughness", (self.power, self.toughness))
        return ((Layer.POWER_TOUGHNESS, "7c", (operation,)),)


@dataclass(frozen=True, slots=True)
class FixedResolutionSubtypeSettingSpec:
    subtype: str

    def __post_init__(self):
        if type(self.subtype) is not str or canonical_creature_subtype(self.subtype) != self.subtype:
            raise ValueError("A subtype setting requires one canonical creature type")

    @classmethod
    def from_dict(cls, value):
        if cls is FixedResolutionSubtypeSettingSpec:
            native = _generated_decode("decode_fixed_resolution_subtype_setting_spec", value)
            if native is not None:
                return cls(**native)
        if not isinstance(value, Mapping) or set(value) != {"subtype"}:
            raise ValueError("The creature subtype setting is malformed")
        return cls(value["subtype"])

    def layer_operations(self):
        return ((Layer.TYPE, "4", (ContinuousOperation("set_creature_subtype", self.subtype),)),)


@dataclass(frozen=True, slots=True)
class TargetPlayerCreatureOverwriteSpec:
    form: str

    def __post_init__(self):
        if type(self.form) is not str or self.form not in ("blue_frog", "zero_two"):
            raise ValueError("Player creature overwrite requires a closed characteristic result")

    def to_dict(self):
        return {"form": self.form}

    @classmethod
    def from_dict(cls, value):
        if cls is TargetPlayerCreatureOverwriteSpec:
            native = _generated_decode("decode_target_player_creature_overwrite_spec", value)
            if native is not None:
                return cls(**native)
        if not isinstance(value, Mapping) or set(value) != {"form"}:
            raise ValueError("Player creature overwrite fields are closed")
        return cls(value["form"])

    def layer_operations(self):
        if self.form == "blue_frog":
            subtype = FixedResolutionSubtypeSettingSpec("frog")
            settings = FixedResolutionCharacteristicsSpec(colors=("U",), remove_all_abilities=True,
                                                          base_power=1, base_toughness=1)
            return (*subtype.layer_operations(), *settings.layer_operations())
        return FixedResolutionCharacteristicsSpec(
            remove_all_abilities=True, base_power=0, base_toughness=2,
        ).layer_operations()


@dataclass(frozen=True, slots=True)
class TargetCreatureAbilityLossSpec:
    def to_dict(self):
        return {"remove_all_abilities": True}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"remove_all_abilities"} or value["remove_all_abilities"] is not True:
            raise ValueError("Ability loss requires the exact remove-all-abilities instruction")
        return cls()

    def layer_operations(self):
        return ((Layer.ABILITY, "6", (ContinuousOperation("remove_all_abilities"),)),)


def all_creature_ability_loss_effect():
    query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
    return {
        "op": CHARACTERISTIC_OPERATION,
        "schema_version": ALL_CREATURE_ABILITY_LOSS_VERSION,
        "characteristics": TargetCreatureAbilityLossSpec().to_dict(),
        "predicate": query.to_dict(),
    }


def target_creature_ability_loss_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
            "controller_relation": "opponent", "count": 1}


def target_player_creature_overwrite_schema():
    return {"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1}


def target_player_creature_overwrite_query(controller="$target.0"):
    return ObjectQuerySpec(zones=("battlefield",), controller=controller, types_all=("creature",))


CHOSEN_CREATURE_TYPE_RESULT_FIELD = "chosen_creature_type_result"
CHOSEN_CREATURE_TYPE_RESULT_CAPABILITY = "choice.creature_type.fixed_battlefield_result"
CHOSEN_CREATURE_TYPE_GRAVEYARD_RETURN_CAPABILITY = "choice.creature_type.own_graveyard_creature_return"
CHOSEN_CREATURE_TYPE_TREASURE_CAPABILITY = "choice.creature_type.controlled_creature_treasure"
CHOSEN_CREATURE_TYPE_MODIFIER_FIELD = "chosen_creature_type_modifier"


class ChosenCreatureTypeResult(str, Enum):
    CONTROLLED_PERMANENT_DRAW = "controlled_permanent_draw"
    CONTROLLED_CREATURE_TREASURE = "controlled_creature_treasure"
    TARGET_PLAYER_CREATURE_DRAW_AND_LOSS = "target_player_creature_draw_and_loss"
    NONMATCHING_CREATURE_STATS = "nonmatching_creature_stats"
    NONMATCHING_CREATURE_RETURN = "nonmatching_creature_return"
    OWN_GRAVEYARD_CREATURE_RETURN = "own_graveyard_creature_return"
    REVEAL_UNTIL_ENTRY = "reveal_until_entry"
    CONTROLLED_COUNT_REVEAL_ENTRY = "controlled_count_reveal_entry"
    OTHER_CONTROLLED_PERMANENT_PROTECTION = "other_controlled_permanent_protection"
    CONTROLLED_CREATURE_POWER_INDESTRUCTIBLE = "controlled_creature_power_indestructible"

    @property
    def schema_version(self):
        if self is self.CONTROLLED_COUNT_REVEAL_ENTRY:
            return 6
        if self is self.CONTROLLED_CREATURE_TREASURE:
            return 4
        if self is self.TARGET_PLAYER_CREATURE_DRAW_AND_LOSS:
            return 3
        if self is self.CONTROLLED_CREATURE_POWER_INDESTRUCTIBLE:
            return 5
        return 2 if self is self.OTHER_CONTROLLED_PERMANENT_PROTECTION else 1

    @property
    def target_schema(self):
        return target_player_creature_overwrite_schema() if self is self.TARGET_PLAYER_CREATURE_DRAW_AND_LOSS else None

    def choice_effect(self) -> dict[str, Any]:
        return {
            "op": "choose_creature_type",
            CHOSEN_CREATURE_TYPE_RESULT_FIELD: {"schema_version": self.schema_version, "result": self.value},
            **({"target_player": "$target.0"} if self.target_schema is not None else {}),
        }

    @classmethod
    def from_effect(cls, effect: Mapping[str, Any], *, resolved=False) -> ChosenCreatureTypeResult:
        if (
            not isinstance(effect, Mapping)
            or effect.get("op") != "choose_creature_type"
        ):
            raise ValueError("Chosen creature type result requires its exact choice envelope")
        result = effect.get(CHOSEN_CREATURE_TYPE_RESULT_FIELD)
        if (
            not isinstance(result, Mapping)
            or set(result) != {"schema_version", "result"}
            or type(result["schema_version"]) is not int
            or type(result["result"]) is not str
        ):
            raise ValueError("Chosen creature type result has a closed versioned outcome")
        scope = cls(result["result"])
        if result["schema_version"] != scope.schema_version:
            raise ValueError("Chosen creature type result has a closed versioned outcome")
        expected_fields = {"op", CHOSEN_CREATURE_TYPE_RESULT_FIELD}
        if scope.target_schema is not None:
            expected_fields.add("target_player")
            player = effect.get("target_player")
            if (not resolved and player != "$target.0"
                    or resolved and (type(player) is not str or not player or player.startswith("$"))):
                raise ValueError("The chosen-type draw and life loss must share its one target player")
        if set(effect) != expected_fields:
            raise ValueError("Chosen creature type result requires its exact choice envelope")
        return scope

    @property
    def capability_dependencies(self) -> tuple[str, ...]:
        if self is self.CONTROLLED_CREATURE_TREASURE:
            return (CHOSEN_CREATURE_TYPE_TREASURE_CAPABILITY, CHOSEN_CREATURE_TYPE_RESULT_CAPABILITY,
                    "token.creation.fixed_definition", "mana.activated.fixed_output")
        if self is self.TARGET_PLAYER_CREATURE_DRAW_AND_LOSS:
            return (CHOSEN_CREATURE_TYPE_RESULT_CAPABILITY, "target.revalidate_resolution",
                    "zone.draw.library_to_hand", "life.change.effect")
        if self is self.OWN_GRAVEYARD_CREATURE_RETURN:
            return (
                CHOSEN_CREATURE_TYPE_GRAVEYARD_RETURN_CAPABILITY,
                "zone.change.destination_replacement",
                "trigger.event.normalized_zone_change",
                "trigger.placement.apnap",
            )
        if self in {self.REVEAL_UNTIL_ENTRY, self.CONTROLLED_COUNT_REVEAL_ENTRY}:
            from .rules.chosen_type_library_entry import CHOSEN_TYPE_LIBRARY_ENTRY_CAPABILITY
            return (CHOSEN_TYPE_LIBRARY_ENTRY_CAPABILITY, "library.select.reveal_until_controller",
                    "library.select.battlefield_controller", "library.shuffle.fixed_controller")
        if self is self.CONTROLLED_CREATURE_POWER_INDESTRUCTIBLE:
            return (
                CHOSEN_CREATURE_TYPE_RESULT_CAPABILITY,
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                *FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES["Indestructible"],
            )
        if self is self.OTHER_CONTROLLED_PERMANENT_PROTECTION:
            return (
                CHOSEN_CREATURE_TYPE_RESULT_CAPABILITY,
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                *FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES["Hexproof"],
                *FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES["Indestructible"],
            )
        result = {
            self.CONTROLLED_PERMANENT_DRAW: "zone.draw.library_to_hand",
            self.NONMATCHING_CREATURE_STATS: "continuous.resolution.fixed_characteristics_until_end_of_turn",
            self.NONMATCHING_CREATURE_RETURN: "zone.move.fixed_public_set",
        }[self]
        return CHOSEN_CREATURE_TYPE_RESULT_CAPABILITY, result

    def battlefield_query(self, subtype: str, *, actor: str, exclude_source: str | None = None) -> ObjectQuerySpec:
        if self in {self.REVEAL_UNTIL_ENTRY, self.OWN_GRAVEYARD_CREATURE_RETURN}:
            raise ValueError("This chosen creature type applies outside the battlefield")
        if type(subtype) is not str or subtype not in CREATURE_SUBTYPES:
            raise ValueError("Chosen creature type result requires one canonical creature type")
        if self is self.OTHER_CONTROLLED_PERMANENT_PROTECTION:
            return ObjectQuerySpec(zones=("battlefield",), controller=actor, subtypes_all=(subtype,),
                                   exclude_ref=exclude_source)
        if self in {self.CONTROLLED_CREATURE_POWER_INDESTRUCTIBLE, self.CONTROLLED_COUNT_REVEAL_ENTRY}:
            return ObjectQuerySpec(zones=("battlefield",), controller=actor, types_all=("creature",), subtypes_all=(subtype,))
        if self is self.CONTROLLED_PERMANENT_DRAW:
            return ObjectQuerySpec(zones=("battlefield",), controller=actor, subtypes_all=(subtype,))
        if self is self.CONTROLLED_CREATURE_TREASURE:
            return ObjectQuerySpec(zones=("battlefield",), controller=actor, types_all=("creature",), subtypes_all=(subtype,))
        if self is self.TARGET_PLAYER_CREATURE_DRAW_AND_LOSS:
            return ObjectQuerySpec(zones=("battlefield",), controller=actor, types_all=("creature",), subtypes_all=(subtype,))
        return ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), excluded_subtypes=(subtype,))


@dataclass(frozen=True, slots=True)
class ChosenCreatureTypeModifier:
    """Power and toughness modifiers (equal v1 or signed asymmetric v2) with optional Trample."""

    amount: int | CastXAmountSpec
    trample: bool = False
    toughness: int | None = None

    def __post_init__(self) -> None:
        if type(self.trample) is not bool:
            raise ValueError("A chosen-type modifier needs a boolean Trample flag")
        if self.toughness is None:
            if (not (type(self.amount) is int and self.amount >= 0 or self.amount == CastXAmountSpec())
                    or self.trample and type(self.amount) is not int):
                raise ValueError("A chosen-type modifier needs matching nonnegative stats or its closed Trample boost")
        else:
            if (type(self.amount) is not int or type(self.toughness) is not int
                    or not -99 <= self.amount <= 99 or not -99 <= self.toughness <= 99
                    or (self.amount == 0 and self.toughness == 0)):
                raise ValueError("A signed chosen-type modifier needs bounded nonzero integer stats")

    def choice_effect(self) -> dict[str, Any]:
        if self.toughness is not None:
            return {
                "op": "choose_creature_type",
                CHOSEN_CREATURE_TYPE_MODIFIER_FIELD: {
                    "schema_version": 2,
                    "amount": self.amount,
                    "toughness": self.toughness,
                    "trample": self.trample,
                },
            }
        return {
            "op": "choose_creature_type",
            CHOSEN_CREATURE_TYPE_MODIFIER_FIELD: {
                "schema_version": 1,
                "amount": self.amount.to_dict() if isinstance(self.amount, CastXAmountSpec) else self.amount,
                "trample": self.trample,
            },
        }

    @classmethod
    def from_effect(cls, effect: Mapping[str, Any], *, resolved=False) -> ChosenCreatureTypeModifier:
        if (not isinstance(effect, Mapping) or set(effect) != {"op", CHOSEN_CREATURE_TYPE_MODIFIER_FIELD}
                or effect["op"] != "choose_creature_type"):
            raise ValueError("Chosen-type modifiers require their exact choice envelope")
        raw = effect[CHOSEN_CREATURE_TYPE_MODIFIER_FIELD]
        if not isinstance(raw, Mapping) or type(raw.get("schema_version")) is not int:
            raise ValueError("Chosen-type modifiers require their closed versioned payload")
        if raw["schema_version"] == 2:
            if set(raw) != {"schema_version", "amount", "toughness", "trample"}:
                raise ValueError("Chosen-type modifiers v2 require schema_version, amount, toughness, and trample")
            return cls(raw["amount"], raw["trample"], toughness=raw["toughness"])
        if set(raw) != {"schema_version", "amount", "trample"} or raw["schema_version"] != 1:
            raise ValueError("Chosen-type modifiers require their closed versioned payload")
        amount = raw["amount"]
        if not resolved and isinstance(amount, Mapping):
            amount = CastXAmountSpec.from_dict(amount)
        elif not resolved and (type(amount) is not int or not 1 <= amount <= 99):
            raise ValueError("A fixed subtype boost requires a supported positive amount")
        if resolved and type(amount) is not int:
            raise ValueError("The resolved type choice needs the materialized amount")
        return cls(amount, raw["trample"])

    @property
    def capability_dependencies(self) -> tuple[str, ...]:
        return (
            CHOSEN_CREATURE_TYPE_RESULT_CAPABILITY, "continuous.resolution.fixed_characteristics_until_end_of_turn",
            *(("combat.damage.assignment.trample",) if self.trample else ()),
            *((DECLARED_AMOUNT_CAPABILITY,) if isinstance(self.amount, CastXAmountSpec) else ()),
        )

    def modifier_effect(self, subtype: str) -> dict[str, Any]:
        if type(self.amount) is not int or type(subtype) is not str or subtype not in CREATURE_SUBTYPES:
            raise ValueError("The chosen-type result requires its concrete amount and canonical subtype")
        toughness = self.amount if self.toughness is None else self.toughness
        predicate = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), subtypes_all=(subtype,))
        return {
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "predicate": predicate.to_dict(), "power": self.amount, "toughness": toughness,
            **({"keywords": ["Trample"]} if self.trample else {}),
        }


def chosen_creature_type_result_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    if CHOSEN_CREATURE_TYPE_RESULT_FIELD in value:
        return ChosenCreatureTypeResult.from_effect(value).capability_dependencies
    if CHOSEN_CREATURE_TYPE_MODIFIER_FIELD in value:
        return ChosenCreatureTypeModifier.from_effect(value).capability_dependencies
    return ()


def decode_temporary_creature_type_choice(effect, *, resolved=False):
    """Validate the choice and its one typed resolution subject."""
    fields = {"op", "schema_version", "excluded"}
    if (not isinstance(effect, Mapping) or set(effect) not in (fields | {"card"}, fields | {"predicate"})
            or effect["op"] != "choose_creature_type"
            or type(effect["schema_version"]) is not int or effect["schema_version"] != CHOSEN_SUBTYPE_CHOICE_VERSION):
        raise ValueError("Temporary creature type choices use a closed versioned instruction")
    excluded = effect["excluded"]
    if excluded is not None and canonical_creature_subtype(excluded) != excluded:
        raise ValueError("Creature type exclusion is outside the pinned vocabulary")
    if "predicate" in effect:
        query = ObjectQuerySpec.from_dict(effect["predicate"])
        if (query != ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), controller=query.controller)
                or query.to_dict() != thaw_value(effect["predicate"])
                or not resolved and query.controller not in (None, "$controller")):
            raise ValueError("Creature type choice requires all creatures or the controller's creatures")
        return query, excluded
    card = effect["card"]
    if type(card) is str:
        if resolved and card and not card.startswith("$"):
            return card, excluded
        if not resolved and card in {"$source.zone_object", "$target.0"}:
            return card, excluded
    if not resolved and isinstance(card, Mapping):
        from .attachment_references import AttachmentReferenceKind, AttachmentReferenceSpec

        reference = AttachmentReferenceSpec.from_dict(card)
        if reference == AttachmentReferenceSpec(AttachmentReferenceKind.ENCHANTED, "permanent", schema_version=2):
            return reference, excluded
    raise ValueError("Creature type choice requires its original source, target, or enchanted object")


def _decode_loyalty_land_animation_instruction(value, *, resolved):
    expected = {"op", "schema_version", "characteristics", "card"}
    spec = loyalty_target_land_animation_spec()
    if (set(value) != expected or value.get("op") != CHARACTERISTIC_OPERATION
            or not isinstance(value.get("characteristics"), Mapping)
            or FrozenMap(value["characteristics"]) != FrozenMap(spec.to_dict())):
        raise ValueError("Loyalty animation requires its exact retaining land form")
    card = value["card"]
    if type(card) is not str or not card or (card.startswith("$") if resolved else card != "$target.0"):
        raise ValueError("Loyalty land animation requires its original target")
    return spec, card


def _decode_counted_land_animation(value, *, resolved):
    expected = {"op", "schema_version", "characteristics"}
    raw = value.get("characteristics")
    spec = CountedTargetLandAnimationSpec(gates=isinstance(raw, Mapping) and raw.get("double_gate_count") is True)
    template = spec.effect()
    if set(value) != expected | {"card"} or any(thaw_value(value[key]) != template[key] for key in expected):
        raise ValueError("Counted animation needs its exact public count and land settings")
    card = value["card"]
    if type(card) is not str or not card or (card.startswith("$") if resolved else card != "$target.0"):
        raise ValueError("Counted animation must use the original targeted land")
    return spec, card


def _decode_next_turn_land_animation(value, *, resolved):
    expected = {"op", "schema_version", "characteristics"}
    if value.get("op") != CHARACTERISTIC_OPERATION or set(value) != expected | {"card"}:
        raise ValueError("Next-turn land animation needs one exact result")
    card = value["card"]
    settings = FixedResolutionCharacteristicsSpec.from_dict(value["characteristics"])
    if (type(card) is not str or not card or (card.startswith("$") if resolved else card != "$target.0")
            or settings != next_turn_target_land_animation_settings()):
        raise ValueError("Next-turn land animation requires the original target and retaining form")
    return settings, card


def _decode_granted_match_protection(value, *, resolved):
    expected = {"op", "schema_version", "characteristics"}
    from .rules.granted_match_protection import GrantedMatchProtection

    if value.get("op") != CHARACTERISTIC_OPERATION or set(value) != expected | {"card"}:
        raise ValueError("Granted outcome protection needs one exact result")
    card = value["card"]
    if type(card) is not str or not card or (card.startswith("$") if resolved else card != "$target.0"):
        raise ValueError("Granted outcome protection requires the original legal target")
    return GrantedMatchProtection.from_dict(value["characteristics"]), card


def fixed_resolution_characteristic_instruction(
    value: Mapping[str, Any], *, resolved: bool = False,
) -> tuple[FixedResolutionCharacteristicsSpec | ZeroBasePowerSpec | IndefiniteSourceAnimationSpec | IndefiniteTargetArtifactAnimationSpec | IndefiniteTargetLandAnimationSpec | ColoredLandAnimationSpec | IndefiniteEnchantmentFormSpec | DerivedResolutionCharacteristicsSpec | CountedTargetLandAnimationSpec | FixedResolutionSubtypeGrantSpec | FixedResolutionCardTypeAdditionSpec | FixedResolutionModifierSpec | FixedResolutionSubtypeSettingSpec | FixedTargetLandTypeSpec | SourceBlockDefenderSpec | TargetPlayerCreatureOverwriteSpec | TargetCreatureAbilityLossSpec, str | ObjectQuerySpec]:
    expected = {"op","schema_version","characteristics"}
    if not isinstance(value, Mapping):
        raise ValueError("Fixed characteristic instruction fields are malformed")
    version = value.get("schema_version")
    if type(version) is int and version == INDEFINITE_TARGET_CREATURE_OVERWRITE_VERSION:
        from .rules.loyalty_creature_overwrite import decode_fixed_creature_overwrite

        return decode_fixed_creature_overwrite(value, resolved=resolved)
    if type(version) is int and version == INDEFINITE_TARGET_SUBTYPE_KEYWORD_VERSION:
        return FixedResolutionSubtypeGrantSpec._from_indefinite_keyword_instruction(value, resolved=resolved)
    if type(version) is int and version == LOYALTY_TARGET_LAND_ANIMATION_VERSION:
        return _decode_loyalty_land_animation_instruction(value, resolved=resolved)
    if type(version) is int and version == NEXT_TURN_TARGET_LAND_ANIMATION_VERSION:
        return _decode_next_turn_land_animation(value, resolved=resolved)
    if type(version) is int and version == GRANTED_MATCH_PROTECTION_VERSION:
        return _decode_granted_match_protection(value, resolved=resolved)
    if type(version) is int and version == GRANTED_LAND_ANIMATION_VERSION:
        from .rules.granted_land_animation import GrantedLandAnimation

        if value.get("op") != CHARACTERISTIC_OPERATION or set(value) != expected | {"card"}:
            raise ValueError("Granted land animation needs one exact result")
        card = value["card"]
        if type(card) is not str or not card or (card.startswith("$") if resolved else card != "$target.0"):
            raise ValueError("Granted land animation must use the original targeted land")
        return GrantedLandAnimation.from_dict(value["characteristics"]), card
    if type(version) is int and version == COUNTED_TARGET_LAND_ANIMATION_VERSION:
        return _decode_counted_land_animation(value, resolved=resolved)
    if type(version) is int and version == ALL_CREATURE_ABILITY_LOSS_VERSION:
        if thaw_value(value) != all_creature_ability_loss_effect():
            raise ValueError("Ability loss requires the exact public creature set")
        return TargetCreatureAbilityLossSpec(), ObjectQuerySpec.from_dict(value["predicate"])
    if type(version) is int and version == TARGET_CREATURE_ABILITY_LOSS_VERSION:
        if value.get("op") != CHARACTERISTIC_OPERATION or set(value) != expected | {"card"}:
            raise ValueError("Ability loss needs one exact target instruction")
        card = value["card"]
        if type(card) is not str or not card or (card.startswith("$") if resolved else card != "$target.0"):
            raise ValueError("Ability loss must use the original targeted creature")
        return TargetCreatureAbilityLossSpec.from_dict(value["characteristics"]), card
    if type(version) is int and version == TARGET_PLAYER_CREATURE_OVERWRITE_VERSION:
        if value.get("op") != CHARACTERISTIC_OPERATION or set(value) != expected | {"predicate"}:
            raise ValueError("Player creature overwrite needs its exact public query and no other fields")
        predicate = ObjectQuerySpec.from_dict(value["predicate"])
        controller = predicate.controller
        if (
            type(controller) is not str or not controller
            or (controller.startswith("$") if resolved else controller != "$target.0")
            or predicate != target_player_creature_overwrite_query(controller)
            or predicate.to_dict() != dict(value["predicate"])
        ):
            raise ValueError("Player creature overwrite requires the originally declared player's current creatures")
        return TargetPlayerCreatureOverwriteSpec.from_dict(value["characteristics"]), predicate
    if type(version) is int and version == FIXED_TARGET_LAND_TYPE_VERSION:
        if value.get("op") != CHARACTERISTIC_OPERATION or set(value) != expected | {"card"}:
            raise ValueError("Fixed basic land type needs one closed result")
        card = value["card"]
        if type(card) is not str or not card or (card.startswith("$") if resolved else card != "$target.0"):
            raise ValueError("Fixed basic land type needs its one announced land")
        return FixedTargetLandTypeSpec.from_dict(value["characteristics"]), card
    if type(version) is int and version == INDEFINITE_TARGET_ARTIFACT_ANIMATION_VERSION:
        if value.get("op") != CHARACTERISTIC_OPERATION or set(value) != expected | {"card"}:
            raise ValueError("Artifact animation requires one complete typed instruction")
        card = value["card"]
        if type(card) is not str or not card or (card.startswith("$") if resolved else card != "$target.0"):
            raise ValueError("Artifact animation requires the original target")
        return IndefiniteTargetArtifactAnimationSpec.from_dict(value["characteristics"]), card
    if type(version) is int and version == INDEFINITE_TARGET_LAND_ANIMATION_VERSION:
        if value.get('op')!=CHARACTERISTIC_OPERATION or set(value)!=expected|{'card'}:
            raise ValueError('Indefinite target land animation requires one closed instruction')
        card=value['card']
        if (type(card)is not str or not card or (card.startswith('$') if resolved else
                re.fullmatch(r'\$target(?:\.[0-9]+|_group\.[A-Za-z0-9_:-]+\.[0-9]+)',card) is None)):
            raise ValueError('Indefinite target land animation requires its bound target')
        if isinstance(value["characteristics"], Mapping) and "land_form" in value["characteristics"]:
            if not resolved and card != "$target.0":
                raise ValueError("Colored land animation requires its single target")
            return ColoredLandAnimationSpec.from_dict(value["characteristics"]), card
        return IndefiniteTargetLandAnimationSpec.from_dict(value['characteristics']),card
    if type(version) is int and version in TARGET_CARD_TYPE_ADDITION_VERSIONS:
        if value.get("op") != CHARACTERISTIC_OPERATION or set(value) != expected | {"card"}:
            raise ValueError("Target card type addition requires one closed instruction")
        card = value["card"]
        if type(card) is not str or not card or (card.startswith("$") if resolved else card != "$target.0"):
            raise ValueError("Target card type addition requires the declared battlefield object")
        return FixedResolutionCardTypeAdditionSpec.from_dict(
            value["characteristics"], with_color=version == TARGET_CARD_TYPE_COLOR_ADDITION_VERSION,
        ), card
    if type(version) is int and version in INDEFINITE_SOURCE_CHARACTERISTIC_VERSIONS:
        if value.get("op") != CHARACTERISTIC_OPERATION or set(value) != expected | {"card"}:
            raise ValueError("Indefinite characteristics require a closed versioned instruction")
        card = value["card"]
        if (type(card) is not str or not card
                or (card.startswith("$") if resolved else card != "$source.zone_object")):
            raise ValueError("Indefinite characteristics require their exact source incarnation")
        if version == INDEFINITE_ENCHANTMENT_FORM_VERSION:
            if value["characteristics"] != {"card_type": "Enchantment"}:
                raise ValueError("Indefinite enchantment form has one closed type setting")
            return IndefiniteEnchantmentFormSpec(), card
        if version == SOURCE_BLOCK_DEFENDER_VERSION:
            return SourceBlockDefenderSpec.from_dict(value["characteristics"]), card
        return IndefiniteSourceAnimationSpec.from_dict(value["characteristics"]), card
    from .next_turn_effect import split_next_turn_effect

    value, source_tapped = split_source_tap_effect(value)
    value, has_next_turn = split_next_turn_effect(value)
    if set(value) not in (expected | {"card"}, expected | {"predicate"}):
        raise ValueError("Fixed characteristic instruction fields are malformed")
    version = value["schema_version"]
    if value["op"] != CHARACTERISTIC_OPERATION or type(version) is not int or version not in FIXED_CHARACTERISTIC_INSTRUCTION_VERSIONS:
        raise ValueError("Fixed characteristic instruction identity is malformed")
    if version == SOURCE_TAP_MODIFIER_VERSION:
        raw = value["characteristics"]
        if not source_tapped or "predicate" not in value or not isinstance(raw, Mapping) or set(raw) != {"power", "toughness"}:
            raise ValueError("Tapped-source modifiers require a fixed query and exact integer deltas")
        spec = FixedResolutionModifierSpec(raw["power"], raw["toughness"])
    elif version == SUBTYPE_GRANT_INSTRUCTION_VERSION:
        spec = FixedResolutionSubtypeGrantSpec.from_dict(value["characteristics"])
        if (spec.base_power_toughness is None) != ("card" in value):
            raise ValueError("A subtype grant requires its declared single object or closed base-setting query")
    elif version == CHOSEN_SUBTYPE_SETTING_VERSION:
        spec = FixedResolutionSubtypeSettingSpec.from_dict(value["characteristics"])
    elif version == DERIVED_CHARACTERISTIC_INSTRUCTION_VERSION:
        return _decode_derived_characteristic_instruction(
            value, resolved=resolved, source_tapped=source_tapped, has_next_turn=has_next_turn,
        )
    elif version == 2 and isinstance(value["characteristics"], Mapping) and value["characteristics"].get("schema_version") == 3:
        spec = ZeroBasePowerSpec()
        raw = value["characteristics"]
        if (type(raw["schema_version"]) is not int or type(raw.get("base_power")) is not int
                or dict(raw) != spec.to_dict() or source_tapped or has_next_turn
                or "card" not in value or (not resolved and value["card"] != "$target.0")):
            raise ValueError("Base power zero requires one exact targeted result until end of turn")
    else:
        spec = FixedResolutionCharacteristicsSpec.from_dict(value["characteristics"])
    if "card" in value:
        if type(value["card"]) is not str or not value["card"]:
            raise ValueError("Fixed characteristic target reference is malformed")
        return spec, value["card"]
    return _validate_selected_characteristic_predicate(has_next_turn, resolved, source_tapped, spec, value)


def commander_plant_settings():
    return FixedResolutionCharacteristicsSpec(
        card_types=("Creature",), colors=("G",), creature_subtypes=("Plant",),
        keywords=("Reach",), retain_types=True, retain_creature_subtypes=True,
    )



def _decode_derived_characteristic_instruction(
    value: Mapping[str, Any], *, resolved: bool, source_tapped: bool, has_next_turn: bool,
) -> tuple[DerivedResolutionCharacteristicsSpec, str | ObjectQuerySpec]:
    spec = DerivedResolutionCharacteristicsSpec.from_dict(value["characteristics"], resolved=resolved)
    if spec.quantity == "greatest_owned_commander_mana_value":
        card = value.get("card")
        if (type(card) is not str or not card or source_tapped or has_next_turn
                or (card.startswith("$") if resolved else card != "$source.zone_object")):
            raise ValueError("Commander-based animation requires the resolving source")
        return spec, card
    if spec.is_base_only:
        predicate = value.get("predicate")
        controller = predicate.get("controller") if isinstance(predicate, Mapping) else None
        if (type(controller) is not str or not controller
                or (controller.startswith("$") if resolved else controller != "$controller")
                or dict(predicate) != controlled_creature_base_query(controller).to_dict()
                or source_tapped or has_next_turn):
            raise ValueError("Base-only X requires exactly the resolving controller's creatures until end of turn")
        return _validate_selected_characteristic_predicate(has_next_turn, resolved, source_tapped, spec, value)
    if not resolved and value.get("card") == "$source.zone_object":
        from .activation_x import positive_animation_effect
        if source_tapped or has_next_turn or spec.to_dict() != positive_animation_effect()["characteristics"]:
            raise ValueError("Invalid announced source animation")
        return spec, value["card"]
    if "card" not in value or not resolved and value["card"] != "$target.0":
        raise ValueError("Derived animation requires one declared target")
    card = value["card"]
    if type(card) is not str or not card:
        raise ValueError("Fixed characteristic target reference is malformed")
    return spec, card


def _validate_selected_characteristic_predicate(has_next_turn, resolved, source_tapped, spec, value):
    predicate = ObjectQuerySpec.from_dict(value["predicate"])
    if predicate.to_dict() != dict(value["predicate"]):
        raise ValueError("Fixed characteristic predicate is not canonical")
    if isinstance(spec, FixedResolutionSubtypeGrantSpec) and spec.base_power_toughness is not None:
        subtype, controller = predicate.subtypes_all, predicate.controller
        if (
            len(subtype) != 1 or canonical_creature_subtype(subtype[0]) != subtype[0]
            or not controller or (controller.startswith("$") if resolved else controller != "$controller")
            or predicate != controlled_subtype_creature_query(subtype[0], controller=controller)
            or source_tapped or has_next_turn
        ):
            raise ValueError("Fixed base and added subtype require the controller's matching creatures until end of turn")
    return spec, predicate

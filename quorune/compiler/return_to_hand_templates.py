from __future__ import annotations

from . import regex_working_set as re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping

from ..rules.graveyard_card_targets import (
    GraveyardCardTargetKind,
    OPPOSING_GRAVEYARD_RETURN_MECHANIC,
    OwnGraveyardCardTargetSpec,
    PUBLIC_GRAVEYARD_RETURN_KINDS,
    PublicGraveyardCardTargetKind,
    PublicGraveyardCardTargetSpec,
    opposing_graveyard_return_sequence,
    opposing_graveyard_return_sequence_capabilities,
    public_graveyard_return_effect,
    per_color_graveyard_return_effect,
    per_color_graveyard_return_target_schema,
)
from ..rules.source_excluding_graveyard_returns import source_excluding_graveyard_return_schema
from .direct_target import (
    DirectPermanentTargetSpec,
    DirectTargetEffectTemplate, compiled_direct_target,
    direct_permanent_target_spec,
    direct_target_effect,
    permanent_target_schema,
)


class ReturnToHandTarget(str, Enum):
    ARTIFACT = "artifact"
    CREATURE = "creature"
    OWNED_CREATURE = "creature you own"
    ENCHANTMENT = "enchantment"
    LAND = "land"
    NONLAND_PERMANENT = "nonland permanent"
    PERMANENT = "permanent"
    ARTIFACT_OR_ENCHANTMENT = "artifact or enchantment"
    CREATURE_OR_PLANESWALKER = "creature or planeswalker"

    @property
    def card_types(self) -> tuple[str, ...]:
        if self is ReturnToHandTarget.OWNED_CREATURE:
            return ("creature",)
        if self is ReturnToHandTarget.NONLAND_PERMANENT:
            return ()
        return tuple(self.value.split(" or "))


@dataclass(frozen=True, slots=True)
class TargetedReturnToHandEffectTemplate(DirectTargetEffectTemplate):
    """Closed lowering for one mandatory direct battlefield return."""

    target: ReturnToHandTarget
    target_spec: DirectPermanentTargetSpec | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.target, ReturnToHandTarget):
            raise ValueError("Return-to-hand target domain is unsupported")
        if self.target_spec is not None and (
            not isinstance(self.target_spec, DirectPermanentTargetSpec)
            or self.target is not ReturnToHandTarget.PERMANENT
        ):
            raise ValueError(
                "Return-to-hand direct target requires one closed permanent predicate"
            )

    @property
    def template_id(self) -> str:
        if self.target_spec is not None:
            return f"return-target-{self.target_spec.slug}-v2"
        return "return-target-" + self.target.value.replace(" ", "-") + "-v2"

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return direct_target_effect("bounce", reference_field="card")

    @property
    def target_schema(self) -> Mapping[str, Any]:
        if self.target_spec is not None:
            return self.target_spec.to_target_schema()
        if self.target is ReturnToHandTarget.OWNED_CREATURE:
            return {**permanent_target_schema(types_any=self.target.card_types), "owner_relation": "you"}
        return permanent_target_schema(
            types_none=(
                ("land",)
                if self.target is ReturnToHandTarget.NONLAND_PERMANENT
                else ()
            ),
            types_any=(
                self.target.card_types
                if self.target
                not in {
                    ReturnToHandTarget.NONLAND_PERMANENT,
                    ReturnToHandTarget.PERMANENT,
                }
                else ()
            ),
        )

    @property
    def mechanics(self) -> tuple[str, ...]:
        return ("return-to-owner-hand", "cr-115-targets")


@dataclass(frozen=True, slots=True)
class TargetedOwnGraveyardReturnToHandEffectTemplate(DirectTargetEffectTemplate):
    """Closed lowering for one mandatory own-graveyard card return."""

    target: GraveyardCardTargetKind | OwnGraveyardCardTargetSpec
    exclude_source: bool = False

    def __post_init__(self) -> None:
        if not isinstance(
            self.target,
            (GraveyardCardTargetKind, OwnGraveyardCardTargetSpec),
        ):
            raise ValueError("Graveyard return target domain is unsupported")
        if type(self.exclude_source) is not bool:
            raise ValueError("Graveyard return source exclusion must be boolean")
        if self.exclude_source:
            source_excluding_graveyard_return_schema(self.target_spec)

    @property
    def target_spec(self) -> OwnGraveyardCardTargetSpec:
        return (
            self.target
            if isinstance(self.target, OwnGraveyardCardTargetSpec)
            else OwnGraveyardCardTargetSpec(self.target)
        )

    @property
    def template_id(self) -> str:
        if self.exclude_source:
            return f"return-another-target-{self.target_spec.slug}-from-own-graveyard-v1"
        version = 1 if isinstance(self.target, GraveyardCardTargetKind) else 2
        return (
            f"return-target-{self.target_spec.slug}-from-own-graveyard-v{version}"
        )

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return direct_target_effect(
            "return_graveyard_card_to_owner_hand",
            reference_field="card",
        )

    @property
    def target_schema(self) -> Mapping[str, Any]:
        if self.exclude_source:
            return source_excluding_graveyard_return_schema(self.target_spec)
        return self.target_spec.to_target_schema()

    @property
    def mechanics(self) -> tuple[str, ...]:
        return ("return-to-owner-hand", "cr-115-targets")


@dataclass(frozen=True, slots=True)
class TargetedGraveyardReturnManaValueLifeTemplate:
    returned: TargetedOwnGraveyardReturnToHandEffectTemplate

    def compiled(self):
        from ..scalar_effect_amount_model import ScalarEffectAmountSpec, ScalarAmountOrigin, SCALAR_AMOUNT_MECHANIC
        from .fixed_effect_clause_sequences import FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC
        from .life_templates import LIFE_MECHANIC
        template, effects, schema, mechanics = self.returned.compiled()
        amount = ScalarEffectAmountSpec(ScalarAmountOrigin.TARGET_GRAVEYARD_MANA_VALUE,
            characteristic='mana_value', schema_version=15)
        life = {'op': 'life', 'player': '$controller', 'delta': amount.to_dict()}
        return template + '-mana-value-life-v1', (*effects, life), schema, (*mechanics, LIFE_MECHANIC, SCALAR_AMOUNT_MECHANIC, FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC)


@dataclass(frozen=True, slots=True)
class TargetedPublicGraveyardReturnToHandEffectTemplate:
    target: PublicGraveyardCardTargetSpec

    def compiled(self):
        return compiled_direct_target(
            template_id=f"return-target-{self.target.slug}-from-public-graveyard-v1",
            effects=(public_graveyard_return_effect(),),
            target_schema=self.target.to_target_schema(),
            mechanics=("return-to-owner-hand", "cr-115-targets"),
        )


_PUBLIC_GRAVEYARD_RETURN = re.compile(
    r"return target (?P<target>" + "|".join(re.escape(kind.value) for kind in PUBLIC_GRAVEYARD_RETURN_KINDS)
    + r") from a graveyard to its owner['’]s hand\.?",
    re.IGNORECASE,
)


_OPPOSING_GRAVEYARD_RETURN = re.compile(
    r"Return (?:(?P<count>two|three|four|five|six) target cards|target card) "
    r"from an opponent['’]s graveyard to their hand\. (?P<follower>.+)",
    re.IGNORECASE,
)


def opposing_graveyard_return_sequence_template(text, *, compile_result):
    match = _OPPOSING_GRAVEYARD_RETURN.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    from .fixed_numbers import fixed_number

    template, effects, schema, mechanics = compile_result(match["follower"])
    if template is None or len(effects) != 1 or schema is None:
        return None
    try:
        count = fixed_number(match["count"]) if match["count"] is not None else 1
        effects, schema = opposing_graveyard_return_sequence(count, effects[0], schema)
    except (TypeError, ValueError):
        return None
    if not opposing_graveyard_return_sequence_capabilities(effects=effects, target_schema=schema):
        return None
    return "opposing-graveyard-return-then-targeted-result-v1", effects, schema, tuple(
        dict.fromkeys((OPPOSING_GRAVEYARD_RETURN_MECHANIC, "cr-115-targets", *mechanics)),
    )


def targeted_public_graveyard_return_to_hand_effect_template(
    text: str,
) -> TargetedPublicGraveyardReturnToHandEffectTemplate | None:
    match = _PUBLIC_GRAVEYARD_RETURN.fullmatch(text.strip())
    if match is None:
        return None
    kind = PublicGraveyardCardTargetKind(match["target"].casefold())
    return TargetedPublicGraveyardReturnToHandEffectTemplate(PublicGraveyardCardTargetSpec(kind))


def targeted_return_to_hand_effect_template(
    text: str,
) -> TargetedReturnToHandEffectTemplate | None:
    if re.fullmatch(r"return target permanent you own to (?:your|its owner['’]s) hand\.", text.strip(), re.I):
        return TargetedReturnToHandEffectTemplate(
            ReturnToHandTarget.PERMANENT,
            target_spec=DirectPermanentTargetSpec(owner_relation="you"),
        )
    if re.fullmatch(r"return target creature you own to (?:your|its owner['’]s) hand\.", text.strip(), re.I):
        return TargetedReturnToHandEffectTemplate(ReturnToHandTarget.OWNED_CREATURE)
    match = re.fullmatch(
        r"return target (?P<target>artifact|creature|enchantment|land|"
        r"nonland permanent|permanent|artifact or enchantment|"
        r"creature or planeswalker) to its owner['’]s hand\.?",
        text.strip(),
        re.IGNORECASE,
    )
    if match is None:
        direct = re.fullmatch(
            r"return (?P<subject>(?:another )?target .+) to "
            r"(?:its|their) owner['’]s hand\.?",
            text.strip(),
            re.IGNORECASE,
        )
        if direct is None:
            return None
        target_spec = direct_permanent_target_spec(direct.group("subject"))
        if target_spec is None:
            return None
        return TargetedReturnToHandEffectTemplate(
            ReturnToHandTarget.PERMANENT,
            target_spec=target_spec,
        )
    return TargetedReturnToHandEffectTemplate(
        ReturnToHandTarget(match.group("target").casefold())
    )


class PerColorGraveyardReturnTemplate:
    def compiled(self):
        from .fixed_homogeneous_target_sets import FIXED_HOMOGENEOUS_TARGET_SET_MECHANIC

        return (
            "return-one-own-graveyard-card-of-each-color-v1", (per_color_graveyard_return_effect(),),
            per_color_graveyard_return_target_schema(),
            (FIXED_HOMOGENEOUS_TARGET_SET_MECHANIC, "return-to-owner-hand", "cr-115-targets"),
        )


class TargetedSameTurnPermanentReturnTemplate(TargetedOwnGraveyardReturnToHandEffectTemplate):
    @property
    def template_id(self) -> str:
        return "return-own-permanent-from-current-battlefield-arrival-v1"

    @property
    def target_schema(self) -> Mapping[str, Any]:
        from ..rules.graveyard_card_targets import same_turn_own_permanent_return_schema

        return same_turn_own_permanent_return_schema()


class TargetedSameTurnPermanentUpToOneRingTemplate(TargetedOwnGraveyardReturnToHandEffectTemplate):
    @property
    def template_id(self) -> str:
        return "return-own-permanent-from-current-battlefield-arrival-up-to-one-ring-v1"

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        from ..ring_model import RING_TEMPTATION_OPERATION

        return (
            *super().effects,
            {"op": RING_TEMPTATION_OPERATION, "player": "$controller"},
        )

    @property
    def target_schema(self) -> Mapping[str, Any]:
        from ..rules.graveyard_card_targets import same_turn_own_permanent_up_to_one_return_schema

        return same_turn_own_permanent_up_to_one_return_schema()

    @property
    def mechanics(self) -> tuple[str, ...]:
        from ..ring_model import RING_MECHANIC

        return (*super().mechanics, RING_MECHANIC)

    def compiled(self):
        return (self.template_id, self.effects, self.target_schema, self.mechanics)


def targeted_own_graveyard_return_to_hand_effect_template(
    text: str,
) -> (TargetedOwnGraveyardReturnToHandEffectTemplate | TargetedGraveyardReturnManaValueLifeTemplate
      | PerColorGraveyardReturnTemplate | None):
    normalized = ' '.join(text.strip().split())
    if normalized.casefold() == (
        "choose up to one target permanent card in your graveyard that was put there from the battlefield this turn. "
        "return it to your hand. then the ring tempts you."
    ):
        return TargetedSameTurnPermanentUpToOneRingTemplate(GraveyardCardTargetKind.PERMANENT_CARD)
    if normalized.casefold() == (
        "choose target permanent card in your graveyard that was put there from the battlefield this turn. "
        "return it to your hand."
    ):
        return TargetedSameTurnPermanentReturnTemplate(GraveyardCardTargetKind.PERMANENT_CARD)
    if normalized.casefold() == "for each color, return up to one target card of that color from your graveyard to your hand.":
        return PerColorGraveyardReturnTemplate()
    prefix = "return another target "
    if normalized.casefold().startswith(prefix):
        ordinary = targeted_own_graveyard_return_to_hand_effect_template("return target " + normalized[len(prefix):])
        if isinstance(ordinary, TargetedOwnGraveyardReturnToHandEffectTemplate):
            try:
                return TargetedOwnGraveyardReturnToHandEffectTemplate(ordinary.target, exclude_source=True)
            except ValueError:
                return None
        return None
    linked = re.fullmatch(r"(?P<returned>Return target .+? from your graveyard to your hand)\. "
        r"You gain life equal to that card['’]s mana value\.", normalized, re.I)
    if linked is not None:
        returned = targeted_own_graveyard_return_to_hand_effect_template(linked['returned'])
        return TargetedGraveyardReturnManaValueLifeTemplate(returned) if isinstance(returned, TargetedOwnGraveyardReturnToHandEffectTemplate) else None
    targets = "|".join(
        re.escape(kind.value) for kind in GraveyardCardTargetKind
    )
    match = re.fullmatch(
        rf"return target (?P<target>{targets}) "
        r"from your graveyard to your hand\.?",
        text.strip(),
        re.IGNORECASE,
    )
    if match is not None:
        return TargetedOwnGraveyardReturnToHandEffectTemplate(
            GraveyardCardTargetKind(match.group("target").casefold())
        )
    expanded = re.fullmatch(
        r"return target (?P<target>.+?) card"
        r"(?: with mana value (?P<maximum>[0-9]+) or less)? from your graveyard to your "
        r"hand\.?",
        text.strip(),
        re.IGNORECASE,
    )
    if expanded is None:
        return None
    description = expanded.group("target")
    simple = next((kind for kind in GraveyardCardTargetKind
        if kind.value.casefold() == description.casefold() + ' card'), None)
    target_spec = (OwnGraveyardCardTargetSpec(simple) if simple is not None
        else _own_graveyard_characteristic_target(description))
    if target_spec is not None and expanded.group("maximum") is not None:
        if simple is GraveyardCardTargetKind.NONLAND_PERMANENT_CARD:
            target_spec = OwnGraveyardCardTargetSpec(
                GraveyardCardTargetKind.PERMANENT_CARD, types_none=('land',))
        schema = target_spec.to_target_schema()
        schema['mana_value_max'] = int(expanded.group("maximum"))
        try:
            target_spec = OwnGraveyardCardTargetSpec.from_target_schema(schema)
        except (TypeError, ValueError):
            return None
    return (
        TargetedOwnGraveyardReturnToHandEffectTemplate(target_spec)
        if target_spec is not None
        else None
    )


def _own_graveyard_characteristic_target(
    description: str,
) -> OwnGraveyardCardTargetSpec | None:
    """Reuse the closed direct characteristic grammar for an owned card."""

    from ..graveyard_target_unions import mixed_graveyard_target
    union=mixed_graveyard_target(description)
    if union is not None:return union

    normalized = " ".join(description.casefold().split())
    colored_spell = re.fullmatch(
        r"(?P<first>white|blue|black|red|green)(?: or (?P<second>white|blue|black|red|green))? "
        r"(?P<types>instant or sorcery|instant|sorcery)", normalized,
    )
    if colored_spell is not None:
        symbols = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}
        colors = tuple(symbols[value] for value in (colored_spell["first"], colored_spell["second"]) if value)
        try:
            return OwnGraveyardCardTargetSpec(None,
                types_any=tuple(colored_spell["types"].split(" or ")), colors_any=colors)
        except (TypeError, ValueError):
            return None
    special: dict[str, dict[str, Any]] = {
        "green": {"colors_any": ("G",)},
        "nonlegendary": {"supertypes_none": ("legendary",)},
        "multicolored": {"color_count_min": 2},
        "monocolored instant or sorcery": {"types_any": ("instant", "sorcery"), "color_count_equal": 1},
        "instant, sorcery, or creature": {"types_any": ("creature", "instant", "sorcery")},
        "noncreature, nonland": {
            "types_none": ("creature", "land"),
        },
        "arcane": {
            "subtypes_any": ("arcane",),
        },
        "aura or equipment": {
            "subtypes_any": ("aura", "equipment"),
        },
        "equipment or vehicle": {
            "subtypes_any": ("equipment", "vehicle"),
        },
    }
    fields = special.get(normalized)
    if fields is not None:
        try:
            return OwnGraveyardCardTargetSpec(None, **fields)
        except (TypeError, ValueError):
            return None

    direct = direct_permanent_target_spec(f"target {description}")
    if direct is None or any(
        (
            direct.controller_relation != "any",
            direct.source_exclusion,
            direct.state_predicate is not None,
            direct.subtypes_none,
            direct.keywords_all,
            direct.keywords_none,
            direct.colorless is not None,
            direct.token is not None,
            direct.commander is not None,
            direct.combat_state is not None,
            direct.damage_history is not None,
            direct.numeric_characteristic is not None,
            direct.mana_value_min is not None,
            direct.mana_value_max is not None,
            direct.mana_value_equal is not None,
        )
    ):
        return None
    try:
        permanent_domain = (
            normalized.endswith(" permanent")
            and not direct.types_any
            and not direct.types_all
        )
        return OwnGraveyardCardTargetSpec(
            (
                GraveyardCardTargetKind.PERMANENT_CARD
                if permanent_domain
                else None
            ),
            types_any=direct.types_any,
            types_all=direct.types_all,
            types_none=direct.types_none,
            subtypes_any=direct.subtypes_any,
            supertypes_any=direct.supertypes_any,
            supertypes_none=direct.supertypes_none,
            colors_any=direct.colors_any,
            colors_none=direct.colors_none,
            color_count_min=direct.color_count_min,
            color_count_equal=direct.color_count_equal,
        )
    except (TypeError, ValueError):
        return None


__all__ = [
    "GraveyardCardTargetKind",
    "ReturnToHandTarget",
    "TargetedOwnGraveyardReturnToHandEffectTemplate",
    "TargetedPublicGraveyardReturnToHandEffectTemplate",
    "TargetedReturnToHandEffectTemplate",
    "targeted_own_graveyard_return_to_hand_effect_template",
    "targeted_public_graveyard_return_to_hand_effect_template",
    "targeted_return_to_hand_effect_template",
]

from __future__ import annotations

"""Closed typed targets and return authority for public graveyard cards."""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Iterable, Mapping, Sequence

from ..creature_subtypes import canonical_creature_subtype


class GraveyardCardTargetError(ValueError):
    """A graveyard-card target descriptor is outside the represented grammar."""


class GraveyardReturnScope(str, Enum):
    OWN = "own"
    PUBLIC = "public"


_PERMANENT_CARD_TYPES = (
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
)
_NONLAND_PERMANENT_CARD_TYPES = (
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "planeswalker",
)
_ALLOWED_CARD_TYPES = frozenset({*_PERMANENT_CARD_TYPES, "instant", "kindred", "sorcery"})
_ALLOWED_SUPERTYPES = frozenset({"basic", "legendary", "snow"})
_ALLOWED_COLORS = frozenset({"W", "U", "B", "R", "G"})
_ALLOWED_EXTRA_SUBTYPES = frozenset({"arcane", "aura", "equipment", "vehicle"})
_VALID_PUBLIC_OWNER_RELATIONS = frozenset({"any", "you", "opponent"})
_TARGET_SCHEMA_HEADER_FIELDS = frozenset({"zones", "categories", "owner_relation", "count"})
_SIMPLE_TARGET_SCHEMA_FIELDS = _TARGET_SCHEMA_HEADER_FIELDS | {"types_any", "types_none"}
_OWN_SPEC_TERM_FIELDS = (
    "types_any",
    "types_all",
    "types_none",
    "subtypes_any",
    "supertypes_any",
    "supertypes_none",
)
_OWN_SPEC_COLOR_FIELDS = ("colors_any", "colors_none")
_OWN_SPEC_LIST_FIELDS = (
    "types_any",
    "types_all",
    "subtypes_any",
    "supertypes_any",
    "supertypes_none",
    "colors_any",
    "colors_none",
)
_OWN_SPEC_INT_FIELDS = ("color_count_min", "color_count_equal")
_OWN_SPEC_SCHEMA_FIELDS = _SIMPLE_TARGET_SCHEMA_FIELDS | {
    "types_all",
    "subtypes_any",
    "supertypes_any",
    "supertypes_none",
    "colors_any",
    "colors_none",
    "color_count_min",
    "color_count_equal",
    "mana_value_max",
}


def _base_target_schema(owner_relation: str) -> dict[str, Any]:
    return {
        "zones": ["graveyard"],
        "categories": ["card"],
        "owner_relation": owner_relation,
        "count": 1,
    }


def _parse_target_schema_header(
    value: Mapping[str, Any],
    *,
    allowed: frozenset[str],
    prefix: str,
    owner_relations: frozenset[str],
) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise GraveyardCardTargetError(f"{prefix} must be an object")
    schema = dict(value)
    if set(schema) - allowed:
        raise GraveyardCardTargetError(f"{prefix} has unknown fields")
    if (
        schema.get("zones") != ["graveyard"]
        or schema.get("categories") != ["card"]
        or type(schema.get("owner_relation")) is not str
        or schema.get("owner_relation") not in owner_relations
        or type(schema.get("count")) is not int
        or schema.get("count") != 1
    ):
        raise GraveyardCardTargetError(f"{prefix} header is unsupported")
    return schema


def _kind_slug(kind: Enum) -> str:
    return kind.value.replace(" or ", "-or-").replace(" ", "-")


class GraveyardCardTargetKind(str, Enum):
    CARD = "card"
    ARTIFACT_CARD = "artifact card"
    CREATURE_CARD = "creature card"
    ENCHANTMENT_CARD = "enchantment card"
    INSTANT_CARD = "instant card"
    LAND_CARD = "land card"
    PERMANENT_CARD = "permanent card"
    SORCERY_CARD = "sorcery card"
    ARTIFACT_OR_ENCHANTMENT_CARD = "artifact or enchantment card"
    INSTANT_OR_SORCERY_CARD = "instant or sorcery card"
    NONLAND_PERMANENT_CARD = "nonland permanent card"

    @property
    def types_any(self) -> tuple[str, ...]:
        return _GRAVEYARD_CARD_KIND_TYPES_ANY[self]

    @property
    def types_none(self) -> tuple[str, ...]:
        return ("land",) if self is GraveyardCardTargetKind.NONLAND_PERMANENT_CARD else ()


_GRAVEYARD_CARD_KIND_TYPES_ANY: dict[GraveyardCardTargetKind, tuple[str, ...]] = {
    GraveyardCardTargetKind.CARD: (),
    GraveyardCardTargetKind.ARTIFACT_CARD: ("artifact",),
    GraveyardCardTargetKind.CREATURE_CARD: ("creature",),
    GraveyardCardTargetKind.ENCHANTMENT_CARD: ("enchantment",),
    GraveyardCardTargetKind.INSTANT_CARD: ("instant",),
    GraveyardCardTargetKind.LAND_CARD: ("land",),
    GraveyardCardTargetKind.PERMANENT_CARD: _PERMANENT_CARD_TYPES,
    GraveyardCardTargetKind.SORCERY_CARD: ("sorcery",),
    GraveyardCardTargetKind.ARTIFACT_OR_ENCHANTMENT_CARD: ("artifact", "enchantment"),
    GraveyardCardTargetKind.INSTANT_OR_SORCERY_CARD: ("instant", "sorcery"),
    GraveyardCardTargetKind.NONLAND_PERMANENT_CARD: _NONLAND_PERMANENT_CARD_TYPES,
}


class PublicGraveyardCardTargetKind(str, Enum):
    """Closed type predicates for a card in any public graveyard."""

    CARD = "card"
    ARTIFACT_CARD = "artifact card"
    CREATURE_CARD = "creature card"
    INSTANT_CARD = "instant card"
    LAND_CARD = "land card"
    PERMANENT_CARD = "permanent card"
    SORCERY_CARD = "sorcery card"
    ARTIFACT_OR_ENCHANTMENT_CARD = "artifact or enchantment card"
    CREATURE_OR_LAND_CARD = "creature or land card"
    INSTANT_OR_SORCERY_CARD = "instant or sorcery card"
    NONCREATURE_CARD = "noncreature card"
    NONLAND_CARD = "nonland card"

    @property
    def types_any(self) -> tuple[str, ...]:
        return _PUBLIC_GRAVEYARD_CARD_KIND_TYPES_ANY[self]

    @property
    def types_none(self) -> tuple[str, ...]:
        return _PUBLIC_GRAVEYARD_CARD_KIND_TYPES_NONE.get(self, ())


_PUBLIC_GRAVEYARD_CARD_KIND_TYPES_ANY: dict[PublicGraveyardCardTargetKind, tuple[str, ...]] = {
    PublicGraveyardCardTargetKind.CARD: (),
    PublicGraveyardCardTargetKind.ARTIFACT_CARD: ("artifact",),
    PublicGraveyardCardTargetKind.CREATURE_CARD: ("creature",),
    PublicGraveyardCardTargetKind.INSTANT_CARD: ("instant",),
    PublicGraveyardCardTargetKind.LAND_CARD: ("land",),
    PublicGraveyardCardTargetKind.PERMANENT_CARD: _PERMANENT_CARD_TYPES,
    PublicGraveyardCardTargetKind.SORCERY_CARD: ("sorcery",),
    PublicGraveyardCardTargetKind.ARTIFACT_OR_ENCHANTMENT_CARD: ("artifact", "enchantment"),
    PublicGraveyardCardTargetKind.CREATURE_OR_LAND_CARD: ("creature", "land"),
    PublicGraveyardCardTargetKind.INSTANT_OR_SORCERY_CARD: ("instant", "sorcery"),
    PublicGraveyardCardTargetKind.NONCREATURE_CARD: (),
    PublicGraveyardCardTargetKind.NONLAND_CARD: (),
}
_PUBLIC_GRAVEYARD_CARD_KIND_TYPES_NONE: dict[PublicGraveyardCardTargetKind, tuple[str, ...]] = {
    PublicGraveyardCardTargetKind.NONCREATURE_CARD: ("creature",),
    PublicGraveyardCardTargetKind.NONLAND_CARD: ("land",),
}


@dataclass(frozen=True, slots=True)
class PublicGraveyardCardTargetSpec:
    """One immutable target predicate for a card in a public graveyard."""

    kind: PublicGraveyardCardTargetKind
    owner_relation: str = "any"

    def __post_init__(self) -> None:
        if not isinstance(self.kind, PublicGraveyardCardTargetKind):
            raise GraveyardCardTargetError(
                "Public graveyard target kind must be a supported typed value"
            )
        if type(self.owner_relation) is not str or self.owner_relation not in _VALID_PUBLIC_OWNER_RELATIONS:
            raise GraveyardCardTargetError("Public graveyard target owner relation is unsupported")

    @property
    def slug(self) -> str:
        return _kind_slug(self.kind)

    def to_target_schema(self) -> dict[str, Any]:
        schema = _base_target_schema(self.owner_relation)
        if self.kind.types_any:
            schema["types_any"] = list(self.kind.types_any)
        if self.kind.types_none:
            schema["types_none"] = list(self.kind.types_none)
        return schema

    @classmethod
    def from_target_schema(
        cls,
        value: Mapping[str, Any],
    ) -> "PublicGraveyardCardTargetSpec":
        schema = _parse_target_schema_header(
            value,
            allowed=_SIMPLE_TARGET_SCHEMA_FIELDS,
            prefix="Public graveyard target schema",
            owner_relations=_VALID_PUBLIC_OWNER_RELATIONS,
        )
        types_any = _canonical_types(schema.get("types_any", ()), field="types_any")
        types_none = _canonical_types(schema.get("types_none", ()), field="types_none")
        matches = tuple(
            kind
            for kind in PublicGraveyardCardTargetKind
            if kind.types_any == types_any and kind.types_none == types_none
        )
        if len(matches) != 1:
            raise GraveyardCardTargetError(
                "Public graveyard target type predicate is unsupported"
            )
        spec = cls(matches[0], owner_relation=schema["owner_relation"])
        if spec.to_target_schema() != schema:
            raise GraveyardCardTargetError(
                "Public graveyard target schema is not canonical"
            )
        return spec


def _canonical_types(values: Sequence[str], *, field: str) -> tuple[str, ...]:
    if not isinstance(values, (list, tuple)):
        raise GraveyardCardTargetError(f"Graveyard target {field} must be an array")
    if any(type(value) is not str or not value for value in values):
        raise GraveyardCardTargetError(
            f"Graveyard target {field} values must be nonempty strings"
        )
    normalized = tuple(sorted(value.casefold() for value in values))
    if len(normalized) != len(set(normalized)):
        raise GraveyardCardTargetError(
            f"Graveyard target {field} values must be unique"
        )
    return normalized


@dataclass(frozen=True, slots=True)
class OwnGraveyardCardTargetSpec:
    """One immutable target predicate for a card in the actor's graveyard."""

    kind: GraveyardCardTargetKind | None
    types_any: tuple[str, ...] = ()
    types_all: tuple[str, ...] = ()
    types_none: tuple[str, ...] = ()
    subtypes_any: tuple[str, ...] = ()
    supertypes_any: tuple[str, ...] = ()
    supertypes_none: tuple[str, ...] = ()
    colors_any: tuple[str, ...] = ()
    colors_none: tuple[str, ...] = ()
    color_count_min: int | None = None
    color_count_equal: int | None = None
    mana_value_max: int | None = None

    def __post_init__(self) -> None:
        for field in _OWN_SPEC_TERM_FIELDS:
            object.__setattr__(
                self,
                field,
                _canonical_types(getattr(self, field), field=field),
            )
        for field in _OWN_SPEC_COLOR_FIELDS:
            values = getattr(self, field)
            if not isinstance(values, (list, tuple)):
                raise GraveyardCardTargetError(
                    f"Graveyard target {field} must be an array"
                )
            normalized = tuple(sorted(str(value).upper() for value in values))
            if (
                any(type(value) is not str or not value for value in values)
                or len(normalized) != len(set(normalized))
                or not set(normalized).issubset(_ALLOWED_COLORS)
            ):
                raise GraveyardCardTargetError(
                    f"Graveyard target {field} values are unsupported"
                )
            object.__setattr__(self, field, normalized)

        predicate_values = (
            *(getattr(self, field) for field in _OWN_SPEC_TERM_FIELDS),
            self.colors_any,
            self.colors_none,
            self.color_count_min,
            self.color_count_equal,
            self.mana_value_max,
        )
        if self.kind is not None:
            if not isinstance(self.kind, GraveyardCardTargetKind):
                raise GraveyardCardTargetError(
                    "Graveyard target kind must be a supported typed value"
                )
            if (
                self.kind is not GraveyardCardTargetKind.PERMANENT_CARD
                and any(predicate_values)
            ):
                raise GraveyardCardTargetError(
                    "Graveyard target kind cannot mix a characteristic predicate"
                )
            if self.kind is GraveyardCardTargetKind.PERMANENT_CARD and (
                self.types_any or self.types_all
            ):
                raise GraveyardCardTargetError(
                    "Permanent-card domain cannot mix a positive type predicate"
                )
            if not any(predicate_values):
                return
        elif not any(predicate_values):
            raise GraveyardCardTargetError(
                "Graveyard target requires a supported typed value or predicate"
            )
        if (
            (self.types_any and self.types_all)
            or len(self.types_any) > 4
            or len(self.types_all) > 2
            or len(self.types_none) > 2
            or not set((*self.types_any, *self.types_all, *self.types_none))
            <= _ALLOWED_CARD_TYPES
            or set((*self.types_any, *self.types_all)).intersection(
                self.types_none
            )
        ):
            raise GraveyardCardTargetError(
                "Graveyard target card-type predicate is unsupported"
            )
        if len(self.subtypes_any) > 8 or any(
            canonical_creature_subtype(value) is None
            and value not in _ALLOWED_EXTRA_SUBTYPES
            for value in self.subtypes_any
        ):
            raise GraveyardCardTargetError(
                "Graveyard target subtype predicate is unsupported"
            )
        if (
            len(self.supertypes_any) > 1
            or len(self.supertypes_none) > 1
            or not set((*self.supertypes_any, *self.supertypes_none))
            <= _ALLOWED_SUPERTYPES
            or set(self.supertypes_any).intersection(self.supertypes_none)
        ):
            raise GraveyardCardTargetError(
                "Graveyard target supertype predicate is unsupported"
            )
        color_predicates = sum(
            bool(value)
            for value in (
                self.colors_any,
                self.colors_none,
                self.color_count_min is not None,
                self.color_count_equal is not None,
            )
        )
        if (
            len(self.colors_any) > 2
            or len(self.colors_none) > 1
            or color_predicates > 1
            or any(
                value is not None
                and (type(value) is not int or not 1 <= value <= 5)
                for value in (self.color_count_min, self.color_count_equal)
            )
        ):
            raise GraveyardCardTargetError(
                "Graveyard target color predicate is unsupported"
            )
        if self.mana_value_max is not None and (
            type(self.mana_value_max) is not int
            or not 0 <= self.mana_value_max <= 20
        ):
            raise GraveyardCardTargetError(
                "Graveyard target mana-value maximum is unsupported"
            )

    @property
    def slug(self) -> str:
        parts: list[str] = [_kind_slug(self.kind)] if self.kind is not None else []
        for prefix, values, separator in (
            ("any-", self.types_any, "-or-"),
            ("all-", self.types_all, "-and-"),
            ("non-", self.types_none, "-and-"),
            ("subtype-", self.subtypes_any, "-or-"),
            ("super-", self.supertypes_any, "-and-"),
            ("non-super-", self.supertypes_none, "-and-"),
            ("color-", self.colors_any, "-or-"),
            ("non-color-", self.colors_none, "-and-"),
        ):
            if values:
                parts.append(
                    prefix
                    + separator.join(
                        value.casefold() if "color" in prefix else value
                        for value in values
                    )
                )
        if self.color_count_min is not None:
            parts.append(f"at-least-{self.color_count_min}-colors")
        if self.color_count_equal is not None:
            parts.append(f"exactly-{self.color_count_equal}-colors")
        if self.mana_value_max is not None:
            parts.append(f"mana-value-{self.mana_value_max}-or-less")
        return "-".join(parts) + ("" if self.kind is not None else "-card")

    def to_target_schema(self) -> dict[str, Any]:
        schema = _base_target_schema("you")
        kind_types_any = self.kind.types_any if self.kind is not None else ()
        kind_types_none = self.kind.types_none if self.kind is not None else ()
        if kind_types_any:
            schema["types_any"] = list(kind_types_any)
        combined_types_none = tuple(
            sorted(set((*kind_types_none, *self.types_none)))
        )
        if combined_types_none:
            schema["types_none"] = list(combined_types_none)
        for field in _OWN_SPEC_LIST_FIELDS:
            value = getattr(self, field)
            if value:
                schema[field] = list(value)
        for field in _OWN_SPEC_INT_FIELDS:
            value = getattr(self, field)
            if value is not None:
                schema[field] = value
        if self.mana_value_max is not None:
            schema["mana_value_max"] = self.mana_value_max
        return schema

    @classmethod
    def from_target_schema(
        cls,
        value: Mapping[str, Any],
    ) -> "OwnGraveyardCardTargetSpec":
        if isinstance(value,Mapping) and 'characteristic_forms_any' in value:
            from ..graveyard_target_unions import mixed_graveyard_target_from_schema
            return mixed_graveyard_target_from_schema(value)
        schema = _parse_target_schema_header(
            value,
            allowed=_OWN_SPEC_SCHEMA_FIELDS,
            prefix="Graveyard target schema",
            owner_relations=frozenset({"you"}),
        )
        types_any = _canonical_types(schema.get("types_any", ()), field="types_any")
        types_none = _canonical_types(schema.get("types_none", ()), field="types_none")
        matches = tuple(
            kind
            for kind in GraveyardCardTargetKind
            if kind.types_any == types_any and kind.types_none == types_none
        )
        if len(matches) == 1 and set(schema) <= _SIMPLE_TARGET_SCHEMA_FIELDS:
            spec = cls(matches[0])
        else:
            common_kwargs: dict[str, Any] = {
                "types_none": types_none,
                "subtypes_any": tuple(schema.get("subtypes_any", ())),
                "supertypes_any": tuple(schema.get("supertypes_any", ())),
                "supertypes_none": tuple(schema.get("supertypes_none", ())),
                "colors_any": tuple(schema.get("colors_any", ())),
                "colors_none": tuple(schema.get("colors_none", ())),
                "color_count_min": schema.get("color_count_min"),
                "color_count_equal": schema.get("color_count_equal"),
                "mana_value_max": schema.get("mana_value_max"),
            }
            permanent_domain = (
                types_any == GraveyardCardTargetKind.PERMANENT_CARD.types_any
                and not schema.get("types_all")
            )
            if permanent_domain:
                spec = cls(GraveyardCardTargetKind.PERMANENT_CARD, **common_kwargs)
            else:
                spec = cls(
                    None,
                    types_any=types_any,
                    types_all=tuple(schema.get("types_all", ())),
                    **common_kwargs,
                )
        if spec.to_target_schema() != schema:
            raise GraveyardCardTargetError(
                "Graveyard target schema is not canonical"
            )
        return spec


GRAVEYARD_RETURN_OPERATION = "return_graveyard_card_to_owner_hand"
OPPOSING_GRAVEYARD_RETURN_OPERATION = "return_opposing_graveyard_targets_to_owner_hand"
OPPOSING_GRAVEYARD_RETURN_MECHANIC = "opposing-graveyard-return-then-targeted-result"
OPPOSING_GRAVEYARD_RETURN_CAPABILITY = "card.return.opponent_graveyard_to_owner_hand"
PUBLIC_GRAVEYARD_RETURN_VERSION = 3
PUBLIC_GRAVEYARD_RETURN_CAPABILITY = "card.return.public_graveyard_to_owner_hand"
PUBLIC_GRAVEYARD_RETURN_KINDS = (
    PublicGraveyardCardTargetKind.CARD,
    PublicGraveyardCardTargetKind.CREATURE_CARD,
    PublicGraveyardCardTargetKind.ARTIFACT_OR_ENCHANTMENT_CARD,
    PublicGraveyardCardTargetKind.CREATURE_OR_LAND_CARD,
)


def public_graveyard_return_effect() -> dict[str, Any]:
    return {"op": GRAVEYARD_RETURN_OPERATION, "card": "$target.0", "schema_version": PUBLIC_GRAVEYARD_RETURN_VERSION}


def opposing_graveyard_return_sequence(count, follower, follower_schema):
    """Bind a fixed opposing-graveyard group and one independent target."""
    from ..compiler.program_composition import _scope_component_target

    if type(count) is not int or not 1 <= count <= 6 or not isinstance(follower_schema, Mapping):
        raise GraveyardCardTargetError("Opposing graveyard return needs a fixed group and a second target")
    if "id" in follower_schema or type(follower_schema.get("count")) is not int or follower_schema["count"] != 1:
        raise GraveyardCardTargetError("The independent result needs one fixed target")
    graveyard = PublicGraveyardCardTargetSpec(PublicGraveyardCardTargetKind.CARD, "opponent").to_target_schema()
    graveyard.update(count=count, same_owner=True)
    effects = (
        {"op": OPPOSING_GRAVEYARD_RETURN_OPERATION, "cards": "$target_group.clause_0", "maximum_targets": count},
        _scope_component_target(follower, 1),
    )
    schema = {"groups": [{"id": "clause_0", **graveyard}, {"id": "clause_1", **follower_schema}]}
    return effects, schema


def _opposing_graveyard_followup_capabilities(effect, schema):
    from .counter_placement_capability_shapes import fixed_counter_placement_node_capabilities
    from .destruction_regeneration_capability_shapes import targeted_destruction_node_capabilities
    from .prevention_component_shapes import fixed_chosen_source_damageable_capabilities
    from .reanimation_capability_shapes import fixed_target_reanimation_node_capabilities

    owners = {
        "destroy": (targeted_destruction_node_capabilities, "destroy"),
        "reanimate": (fixed_target_reanimation_node_capabilities, "fixed-target-reanimation"),
        "place_counters": (fixed_counter_placement_node_capabilities, "cr-122-counters"),
        "choose_damage_source": (fixed_chosen_source_damageable_capabilities, "cr-615-prevention-effects"),
    }
    owner = owners.get(effect.get("op"))
    if owner is None:
        return ()
    resolver, mechanic = owner
    return resolver(effects=(effect,), target_schema=schema, mechanic_ids=(mechanic, "cr-115-targets"))


def opposing_graveyard_return_sequence_capabilities(*, effects, target_schema):
    """Check both independently owned groups against the executable roles."""
    from ..compiler.program_composition import _component_target_roles_are_exact, _scope_component_target
    from ..replacement.immutable import freeze_value, thaw_value

    if (len(effects) != 2 or not all(isinstance(effect, Mapping) for effect in effects)
            or effects[0].get("op") != OPPOSING_GRAVEYARD_RETURN_OPERATION
            or not isinstance(target_schema, Mapping)):
        return ()
    try:
        prefix, scoped_follower = thaw_value(freeze_value(effects))
        schema = thaw_value(freeze_value(target_schema))
        groups = schema.get("groups")
        if not isinstance(groups, list) or len(groups) != 2 or not all(isinstance(group, Mapping) for group in groups):
            return ()
        if not _component_target_roles_are_exact(scoped_follower, 1):
            return ()
        follower = _scope_component_target(scoped_follower, 1, restore=True)
        follower_schema = {key: value for key, value in groups[1].items() if key != "id"}
        expected, expected_schema = opposing_graveyard_return_sequence(prefix.get("maximum_targets"), follower, follower_schema)
        if (prefix, scoped_follower) != expected or schema != expected_schema:
            return ()
        second = _opposing_graveyard_followup_capabilities(follower, follower_schema)
    except (TypeError, ValueError):
        return ()
    return (OPPOSING_GRAVEYARD_RETURN_CAPABILITY, "target.revalidate_resolution", *second) if second else ()


def opposing_graveyard_return_runtime_dependencies(program):
    if not any(effect.get("op") == OPPOSING_GRAVEYARD_RETURN_OPERATION for effect in program.effects):
        return ()
    required = opposing_graveyard_return_sequence_capabilities(effects=program.effects, target_schema=program.target_schema)
    if getattr(program, "event", None) != "activate" or not required:
        raise GraveyardCardTargetError("Opposing graveyard return requires its two closed activation target groups")
    return required


def is_closed_opposing_graveyard_return_program(program):
    if OPPOSING_GRAVEYARD_RETURN_MECHANIC not in program.coverage or getattr(program, "event", None) != "activate":
        return False
    required = opposing_graveyard_return_sequence_capabilities(effects=program.effects, target_schema=program.target_schema)
    return bool(required) and set(required).issubset(program.capability_dependencies)


def targeted_graveyard_cast_schema(owner_relation):
    return PublicGraveyardCardTargetSpec(
        PublicGraveyardCardTargetKind.INSTANT_OR_SORCERY_CARD, owner_relation,
    ).to_target_schema()


def targeted_graveyard_cast_instruction_schema(owner_relation, *, first_paid=False, owned_instant=False):
    if owned_instant:
        return PublicGraveyardCardTargetSpec(PublicGraveyardCardTargetKind.INSTANT_CARD, "you").to_target_schema()
    if first_paid:
        return OwnGraveyardCardTargetSpec(GraveyardCardTargetKind.NONLAND_PERMANENT_CARD).to_target_schema()
    from ..relative_power_target import MANA_VALUE_LE_POWER

    schema = targeted_graveyard_cast_schema(owner_relation)
    if owner_relation == "you":
        schema["predicate"] = MANA_VALUE_LE_POWER
    return schema


def paid_relative_cast_capabilities():
    """Return the full minimum for the validated attack, payment, rider and reward."""
    from ..relative_power_target import MANA_VALUE_POWER_CAPABILITY
    from ..targeted_graveyard_cast_model import PAID_RELATIVE_CAST_CAPABILITY, PAID_RELATIVE_CAST_REWARD
    from .committed_quantity_followups import fixed_followup_capabilities

    return (PAID_RELATIVE_CAST_CAPABILITY, MANA_VALUE_POWER_CAPABILITY,
            "trigger.event.normalized_self_attack", "trigger.effect.fixed_event", "trigger.placement.apnap",
            "target.revalidate_resolution", "zone.change.destination_replacement",
            *fixed_followup_capabilities(PAID_RELATIVE_CAST_REWARD))


def targeted_graveyard_cast_node_capabilities(*, effects, target_schema, mechanic_ids):
    from ..replacement.immutable import FrozenMap, thaw_value
    from ..targeted_graveyard_cast_model import (
        FIRST_PAID_GRAVEYARD_CAST_CAPABILITY, GRAVEYARD_CAST_CAPABILITY, GRAVEYARD_CAST_MECHANIC,
        ANY_TYPE_PAID_GRAVEYARD_CAST_CAPABILITY, any_type_paid_graveyard_cast,
        first_paid_graveyard_cast, is_bounded_graveyard_cast, OWNED_ENTRY_INSTANT_CAST_FIELD,
        surveil_graveyard_cast_effects, validate_graveyard_cast_effect,
    )

    if GRAVEYARD_CAST_MECHANIC not in mechanic_ids:
        return ()
    from .subtype_graveyard_play import FIELD as SUBTYPE_PLAY, subtype_play_node_dependencies

    if effects and SUBTYPE_PLAY in effects[0]:
        try:
            return subtype_play_node_dependencies(effects, target_schema)
        except (TypeError, ValueError, KeyError):
            return ()
    from ..targeted_graveyard_cast_model import PAID_ATTACK_CAST

    if len(effects) == 1 and PAID_ATTACK_CAST in effects[0] and target_schema is None:
        from .bilbo_thief_in_the_night import DEPENDENCIES

        try:
            validate_graveyard_cast_effect(effects[0])
        except (TypeError, ValueError):
            return ()
        return DEPENDENCIES
    if effects and is_bounded_graveyard_cast(effects[-1]):
        try:
            validate_graveyard_cast_effect(effects[-1])
            if (target_schema is None and "surveil" in mechanic_ids and type(effects[0].get("count")) is int
                    and thaw_value(FrozenMap({"effects": effects}))["effects"] == list(surveil_graveyard_cast_effects())):
                return (GRAVEYARD_CAST_CAPABILITY, "library.surveil.fixed_controller")
        except (TypeError, ValueError):
            pass
        return ()
    if len(effects) != 1 or not isinstance(target_schema, Mapping):
        return ()
    try:
        effect = effects[0]
        validate_graveyard_cast_effect(effect)
        from ..targeted_graveyard_cast_model import OWNED_TRIGGER_CAST_FIELD, owned_trigger_cast_schema

        if "per_opponent_cast" in effect:
            from .opponent_graveyard_trigger_return import is_opponent_spell_schema
            from ..targeted_graveyard_cast_model import OPPONENT_CAST_CAPABILITY

            if not is_opponent_spell_schema(target_schema):
                return ()
            return (GRAVEYARD_CAST_CAPABILITY, OPPONENT_CAST_CAPABILITY,
                    "target.set.one_per_player", "target.revalidate_resolution")
        if OWNED_TRIGGER_CAST_FIELD in effect:
            expected = owned_trigger_cast_schema(effect[OWNED_TRIGGER_CAST_FIELD])
            if (thaw_value(FrozenMap(target_schema)) != expected or type(target_schema.get("count")) is not int
                    or type(target_schema.get("mana_value_max", 0)) is not int):
                return ()
            return (GRAVEYARD_CAST_CAPABILITY, "target.revalidate_resolution")
        paid = first_paid_graveyard_cast(effect)
        owned_instant = OWNED_ENTRY_INSTANT_CAST_FIELD in effect
        expected = targeted_graveyard_cast_instruction_schema(effect["owner_relation"], first_paid=paid, owned_instant=owned_instant)
        if thaw_value(FrozenMap(target_schema)) != expected:
            return ()
    except (ValueError, TypeError):
        return ()
    if paid:
        from ..public_history_query_model import PUBLIC_HISTORY_QUERY_CAPABILITY
        from ..temporary_cast_rule_model import CAPABILITY as TURN_CAST_PROHIBITION_CAPABILITY

        return (GRAVEYARD_CAST_CAPABILITY, FIRST_PAID_GRAVEYARD_CAST_CAPABILITY, PUBLIC_HISTORY_QUERY_CAPABILITY,
                TURN_CAST_PROHIBITION_CAPABILITY, "target.revalidate_resolution")
    if any_type_paid_graveyard_cast(effect):
        return (GRAVEYARD_CAST_CAPABILITY, ANY_TYPE_PAID_GRAVEYARD_CAST_CAPABILITY,
                "mana.spending.as_though", "target.revalidate_resolution",
                "casting.payment.assist.resolving_targeted_graveyard")
    from ..relative_power_target import MANA_VALUE_POWER_CAPABILITY
    from ..targeted_graveyard_cast_model import PAID_RELATIVE_CAST

    if PAID_RELATIVE_CAST in effect:
        return paid_relative_cast_capabilities() if type(target_schema.get("count")) is int else ()
    return (
        GRAVEYARD_CAST_CAPABILITY, "target.revalidate_resolution",
        *((MANA_VALUE_POWER_CAPABILITY,) if effect["owner_relation"] == "you" and not owned_instant else ()),
    )


def _is_unmodified_entry_trigger(program, *, require_no_limit: bool = False) -> bool:
    return (
        (program.event, program.active_zone) == ("permanent.enter.self", "battlefield")
        and program.event_condition is None
        and program.cost_schema is None
        and not program.handlers
        and (not require_no_limit or program.trigger_limit is None)
    )


def targeted_graveyard_cast_runtime_dependencies(program):
    from ..targeted_graveyard_cast_model import (
        FIRST_PAID_GRAVEYARD_CAST_CAPABILITY, FIRST_PAID_GRAVEYARD_CAST_FIELD,
        ANY_TYPE_PAID_GRAVEYARD_CAST_CAPABILITY, ANY_TYPE_PAID_GRAVEYARD_CAST_FIELD, any_type_paid_graveyard_cast,
        GRAVEYARD_CAST_MECHANIC, GRAVEYARD_CAST_OPERATION, first_paid_graveyard_cast,
        is_bounded_graveyard_cast, OWNED_ENTRY_INSTANT_CAST_FIELD,
    )
    from .effect_shape_walkers import contains_nested_key
    from .subtype_graveyard_play import subtype_play_program_dependencies

    from ..targeted_graveyard_cast_model import PAID_ATTACK_CAST

    if contains_nested_key((program.effects, getattr(program, "handlers", ())), PAID_ATTACK_CAST):
        from .bilbo_thief_in_the_night import bilbo_runtime_dependencies

        return bilbo_runtime_dependencies(program)
    if subtype_play := subtype_play_program_dependencies(program):
        return subtype_play

    from ..targeted_graveyard_cast_model import PAID_RELATIVE_CAST_OPERATION

    effects = tuple(effect for effect in program.effects
                    if effect.get("op") in (GRAVEYARD_CAST_OPERATION, PAID_RELATIVE_CAST_OPERATION))
    single_cast = len(program.effects) == 1 and len(effects) == 1
    nested = (program.effects, getattr(program, "handlers", ()))
    deps = getattr(program, "capability_dependencies", ())
    from ..targeted_graveyard_cast_model import OPPONENT_CAST_CAPABILITY

    if OPPONENT_CAST_CAPABILITY in deps or contains_nested_key(nested, "per_opponent_cast"):
        if not (single_cast and "per_opponent_cast" in effects[0] and _is_unmodified_entry_trigger(program, require_no_limit=True)):
            raise GraveyardCardTargetError("Opponent graveyard casts require an unmodified entry trigger")
    from ..targeted_graveyard_cast_model import PAID_RELATIVE_CAST, PAID_RELATIVE_CAST_CAPABILITY

    if (PAID_RELATIVE_CAST_CAPABILITY in deps or contains_nested_key(nested, PAID_RELATIVE_CAST)
            or any(effect.get("op") == PAID_RELATIVE_CAST_OPERATION for effect in effects)):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        if (not single_cast or effects[0].get("op") != PAID_RELATIVE_CAST_OPERATION
                or PAID_RELATIVE_CAST not in effects[0] or program.cost_schema is not None
                or not program.ability_id.startswith("trigger:") or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                or {"one_or_more_event_batch", "intervening_condition"}.intersection(program.coverage)
                or program.handlers or program.trigger_limit is not None):
            raise GraveyardCardTargetError("A paid relative graveyard cast requires the unmodified attack trigger")
        _require_relative_graveyard_attack(program)
    marked_paid = FIRST_PAID_GRAVEYARD_CAST_CAPABILITY in deps or contains_nested_key(nested, FIRST_PAID_GRAVEYARD_CAST_FIELD)
    if marked_paid and (len(effects) != 1 or not first_paid_graveyard_cast(effects[0])):
        raise GraveyardCardTargetError("First paid graveyard casting requires its complete resolving instruction")
    marked_any_type = ANY_TYPE_PAID_GRAVEYARD_CAST_CAPABILITY in deps or contains_nested_key(nested, ANY_TYPE_PAID_GRAVEYARD_CAST_FIELD)
    if marked_any_type and not (single_cast and any_type_paid_graveyard_cast(effects[0]) and _is_unmodified_entry_trigger(program)):
        raise GraveyardCardTargetError("Any-type paid graveyard casting requires its complete original entry trigger")
    from ..targeted_graveyard_cast_model import OWNED_TRIGGER_CAST_FIELD, owned_cast_occurrence
    if contains_nested_key(nested, OWNED_TRIGGER_CAST_FIELD) and not (
            single_cast and OWNED_TRIGGER_CAST_FIELD in effects[0]
            and program.active_zone == "battlefield" and owned_cast_occurrence(program.event, program.event_condition)
            and program.cost_schema is None and not program.handlers and program.trigger_limit is None):
        raise GraveyardCardTargetError("Owned graveyard casting requires its complete battlefield trigger")
    marked_instant = contains_nested_key(nested, OWNED_ENTRY_INSTANT_CAST_FIELD)
    if marked_instant and not (single_cast and OWNED_ENTRY_INSTANT_CAST_FIELD in effects[0] and _is_unmodified_entry_trigger(program)):
        raise GraveyardCardTargetError("Owned instant casting requires its complete original battlefield entry trigger")
    if not effects:
        return ()
    if any(is_bounded_graveyard_cast(effect) for effect in effects):
        return _bounded_graveyard_cast_dependencies(program)
    required = targeted_graveyard_cast_node_capabilities(
        effects=effects, target_schema=program.target_schema, mechanic_ids=(GRAVEYARD_CAST_MECHANIC,),
    )
    if not required:
        raise GraveyardCardTargetError("A graveyard cast requires its closed target and resolving permission")
    if first_paid_graveyard_cast(effects[0]):
        from .artifact_graveyard_cast_activation import require_first_paid_graveyard_activation

        require_first_paid_graveyard_activation(program)
    elif (effects[0]["owner_relation"] == "you" and not marked_instant
          and OWNED_TRIGGER_CAST_FIELD not in effects[0]):
        _require_relative_graveyard_attack(program)
    return required


def _bounded_graveyard_cast_dependencies(program):
    from ..replacement.immutable import FrozenMap
    from ..targeted_graveyard_cast_model import EQUIPPED_PLAYER_COMBAT_DAMAGE

    required = targeted_graveyard_cast_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not required or (program.event, program.active_zone) != ("damage.dealt", "battlefield")
            or program.cost_schema is not None or program.handlers
            or FrozenMap(program.event_condition or {}) != EQUIPPED_PLAYER_COMBAT_DAMAGE):
        raise GraveyardCardTargetError("Surveil and the bounded cast require the original equipped combat-damage trigger")
    return required


def graveyard_copy_scope_schema(scope):
    from ..relative_power_target import MANA_VALUE_LE_POWER, MANA_VALUE_LT_POWER
    from .graveyard_copy_cast_model import UNTARGETED_COPY_SCOPES

    if scope == "own_source_power":
        return {**targeted_graveyard_cast_schema("you"), "predicate": MANA_VALUE_LE_POWER}
    if scope == "public_source_power":
        return {"zones": ["graveyard"], "categories": ["card"], "owner_relation": "any",
                "types_none": ["creature", "land"], "count": 1, "predicate": MANA_VALUE_LT_POWER}
    if scope in UNTARGETED_COPY_SCOPES:
        return None
    if scope == "paired":
        return {"groups": [{"id": "clause_0", **targeted_graveyard_cast_schema("you")},
                           {"id": "clause_1", **targeted_graveyard_cast_schema("opponent")}]}
    return targeted_graveyard_cast_schema("you" if scope == "own" else scope)


def graveyard_copy_cast_node_capabilities(*, effects, target_schema, mechanic_ids):
    from ..replacement.immutable import freeze_value, thaw_value
    from .graveyard_copy_cast_model import (
        GRAVEYARD_COPY_CAPABILITY, GRAVEYARD_COPY_MECHANIC, RANDOM_NONLAND_SCOPE,
        mill_random_graveyard_copy_effects, validate_graveyard_copy_effect,
    )

    if GRAVEYARD_COPY_MECHANIC not in mechanic_ids:
        return ()
    if effects and effects[-1].get("scope") == RANDOM_NONLAND_SCOPE:
        try:
            validate_graveyard_copy_effect(effects[-1])
            if (target_schema is None and "mill" in mechanic_ids and type(effects[0].get("count")) is int
                    and thaw_value(freeze_value(effects)) == list(mill_random_graveyard_copy_effects())):
                return (GRAVEYARD_COPY_CAPABILITY, "zone.mill.fixed")
        except (ValueError, TypeError):
            pass
        return ()
    if len(effects) != 1:
        return ()
    try:
        validate_graveyard_copy_effect(effects[0])
        expected = graveyard_copy_scope_schema(effects[0]["scope"])
        if thaw_value(freeze_value(target_schema)) != expected:
            return ()
    except (ValueError, TypeError):
        return ()
    from ..relative_power_target import MANA_VALUE_POWER_CAPABILITY, MANA_VALUE_POWER_PREDICATES
    from ..source_entry_cast_information import SOURCE_ENTRY_CAST_CAPABILITY, SOURCE_ENTRY_CAST_HAND_CAPABILITY, SOURCE_ENTRY_CAST_HAND_MECHANIC

    return (
        GRAVEYARD_COPY_CAPABILITY,
        *(("target.revalidate_resolution",) if expected is not None else ()),
        *((MANA_VALUE_POWER_CAPABILITY,) if expected and expected.get("predicate") in MANA_VALUE_POWER_PREDICATES else ()),
        *((SOURCE_ENTRY_CAST_CAPABILITY,) if effects[0]["scope"] == "own_source_power" else ()),
        *((SOURCE_ENTRY_CAST_HAND_CAPABILITY,) if SOURCE_ENTRY_CAST_HAND_MECHANIC in mechanic_ids else ()),
    )


def graveyard_copy_cast_runtime_dependencies(program):
    from .graveyard_copy_cast_model import GRAVEYARD_COPY_MECHANIC, GRAVEYARD_COPY_OPERATION, RANDOM_NONLAND_SCOPE

    effects = tuple(effect for effect in program.effects if effect.get("op") == GRAVEYARD_COPY_OPERATION)
    if not effects:
        return ()
    random_scope = any(effect.get("scope") == RANDOM_NONLAND_SCOPE for effect in effects)
    required = graveyard_copy_cast_node_capabilities(
        effects=program.effects if random_scope else effects, target_schema=program.target_schema,
        mechanic_ids=program.coverage if random_scope else (GRAVEYARD_COPY_MECHANIC,),
    )
    if not required:
        raise GraveyardCardTargetError("Graveyard copy casting requires its exact exile and target scope")
    _validate_relative_graveyard_copy_event(program, effects[0]["scope"])
    return required


def _validate_relative_graveyard_copy_event(program, scope):
    from .graveyard_copy_cast_model import RANDOM_NONLAND_SCOPE

    if scope == RANDOM_NONLAND_SCOPE:
        from ..controller_creature_keyword_absence import is_controller_end_step_schedule
        if ((program.event, program.active_zone) != ("step.begin", "battlefield")
                or not is_controller_end_step_schedule(program.event_condition)):
            raise GraveyardCardTargetError("Mill and random graveyard copy require the controller's end step")
    if scope == "own_source_power":
        from ..source_entry_cast_information import validate_source_entry_cast_condition
        if program.active_zone != "battlefield" or program.event != "permanent.enter.self":
            raise GraveyardCardTargetError("A source-power graveyard copy requires its own entry")
        validate_source_entry_cast_condition(program.event_condition)
    if scope == "public_source_power":
        _require_relative_graveyard_attack(program)


def _require_relative_graveyard_attack(program):
    if (
        program.active_zone != "battlefield" or program.event != "creature.attacks"
        or program.event_condition != {"field": "card", "op": "eq", "value": "$source.ref"}
    ):
        raise GraveyardCardTargetError("A source-power graveyard target requires its own attack")


def public_graveyard_return_payload_dependencies(effect: Mapping[str, Any]) -> tuple[str, ...]:
    version = effect.get("schema_version")
    if effect.get("op") != GRAVEYARD_RETURN_OPERATION or version != PUBLIC_GRAVEYARD_RETURN_VERSION:
        return ()
    if type(version) is not int or dict(effect) != public_graveyard_return_effect():
        raise GraveyardCardTargetError("Public graveyard return requires one versioned target operand")
    return (PUBLIC_GRAVEYARD_RETURN_CAPABILITY, "card.return.own_graveyard_to_owner_hand", "target.revalidate_resolution")


def public_graveyard_return_target_spec(schema: Mapping[str, Any]) -> PublicGraveyardCardTargetSpec:
    spec = PublicGraveyardCardTargetSpec.from_target_schema(schema)
    if spec.owner_relation != "any" or spec.kind not in PUBLIC_GRAVEYARD_RETURN_KINDS:
        raise GraveyardCardTargetError("Public graveyard return target predicate is outside the closed family")
    return spec


def targeted_graveyard_return_node_capabilities(*, effects, target_schema, mechanic_ids):
    from .death_toughness_return import PREDICATE, death_toughness_node_capabilities
    from .keyword_filtered_gy_return import (
        is_keyword_filtered_gy_return_schema,
        keyword_filtered_gy_return_node_capabilities,
    )

    if is_keyword_filtered_gy_return_schema(target_schema):
        return keyword_filtered_gy_return_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
    if isinstance(target_schema, Mapping) and target_schema.get("predicate") == PREDICATE:
        return death_toughness_node_capabilities(effects, target_schema, mechanic_ids)
    if isinstance(target_schema, Mapping) and "source_exclusion" in target_schema:
        from .source_excluding_graveyard_returns import source_excluding_graveyard_return_node_capabilities

        return source_excluding_graveyard_return_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
    if len(effects) == 1 and effects[0].get("schema_version") == PUBLIC_GRAVEYARD_RETURN_VERSION:
        if not {"return-to-owner-hand", "cr-115-targets"}.issubset(mechanic_ids):
            return ()
        try:
            public_graveyard_return_target_spec(target_schema)
            return public_graveyard_return_payload_dependencies(effects[0])
        except (GraveyardCardTargetError, TypeError):
            return ()
    return targeted_own_graveyard_return_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
    )


def public_graveyard_return_runtime_dependencies(program):
    grouped = per_color_graveyard_return_runtime_dependencies(program)
    if grouped:
        return grouped
    from ..replacement.immutable import thaw_value

    from .source_excluding_graveyard_returns import (
        SOURCE_EXCLUDING_GRAVEYARD_RETURN_CAPABILITY, source_excluding_graveyard_return_runtime_dependencies,
    )

    if SOURCE_EXCLUDING_GRAVEYARD_RETURN_CAPABILITY in program.capability_dependencies:
        return source_excluding_graveyard_return_runtime_dependencies(program)
    schema = thaw_value(program.target_schema)
    if isinstance(schema, Mapping) and "source_exclusion" in schema:
        from .effect_shape_walkers import nested_effects

        if any(effect.get("op") == GRAVEYARD_RETURN_OPERATION for effect in nested_effects(program.effects)):
            return source_excluding_graveyard_return_runtime_dependencies(program)
    returns = tuple(effect for effect in program.effects if effect.get("op") == GRAVEYARD_RETURN_OPERATION)
    if not returns:
        return ()
    public_scope = isinstance(schema, Mapping) and schema.get("zones") == ["graveyard"] and schema.get("owner_relation") == "any"
    if not public_scope and not any(effect.get("schema_version") == PUBLIC_GRAVEYARD_RETURN_VERSION for effect in returns):
        from ..graveyard_target_unions import mixed_graveyard_target_dependencies
        return mixed_graveyard_target_dependencies(schema)
    public_graveyard_return_target_spec(schema)
    required = public_graveyard_return_payload_dependencies(returns[0])
    if len(returns) != 1 or not required:
        raise GraveyardCardTargetError("Public graveyard return requires its closed versioned result")
    return required


def same_turn_own_permanent_return_schema():
    from ..target_history import GRAVEYARD_BATTLEFIELD_ARRIVAL_FIELD

    return {**OwnGraveyardCardTargetSpec(GraveyardCardTargetKind.PERMANENT_CARD).to_target_schema(),
            "token": False, GRAVEYARD_BATTLEFIELD_ARRIVAL_FIELD: True}


def same_turn_own_permanent_up_to_one_return_schema():
    return {
        **{k: v for k, v in same_turn_own_permanent_return_schema().items() if k != "count"},
        "up_to": 1,
    }


def _same_turn_return_capabilities(
    target_schema: Mapping[str, Any],
    effect: Mapping[str, Any],
    expected_schema: Mapping[str, Any],
    count_key: str,
) -> tuple[str, ...]:
    if not (
        target_schema == expected_schema
        and target_schema["graveyard_from_battlefield_this_turn"] is True
        and target_schema["token"] is False
        and type(target_schema[count_key]) is int
        and effect == {"op": GRAVEYARD_RETURN_OPERATION, "card": "$target.0"}
    ):
        return ()
    from ..public_zone_moves import PublicZoneSeatRelation, same_turn_graveyard_return_history_query

    return (
        "card.return.own_graveyard_to_owner_hand",
        "target.revalidate_resolution",
        *same_turn_graveyard_return_history_query(PublicZoneSeatRelation.ACTOR).capability_dependencies,
    )


def targeted_own_graveyard_return_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return capabilities for closed targeted or event-bound graveyard cards."""
    if len(effects) == 1 and effects[0].get('schema_version') == 2:
        from ..event_card_return import EVENT_CARD_RETURN_CAPABILITY, EVENT_CARD_RETURN_MECHANIC, event_card_return_effect
        if target_schema is None and EVENT_CARD_RETURN_MECHANIC in mechanic_ids and dict(effects[0]) == event_card_return_effect():
            return (EVENT_CARD_RETURN_CAPABILITY, 'card.return.own_graveyard_to_owner_hand', 'zone.change.destination_replacement')
        return ()
    from .graveyard_return_subtype_draw import FIELD as SUBTYPE_DRAW_FIELD, graveyard_return_subtype_draw_node_capabilities
    if any(isinstance(e, Mapping) and SUBTYPE_DRAW_FIELD in e for e in effects):
        return graveyard_return_subtype_draw_node_capabilities(effects, target_schema, mechanic_ids)
    from .subtype_gy_return_power_life import FIELD as SUBTYPE_POWER_LIFE_FIELD, subtype_gy_return_power_life_node_capabilities
    if any(isinstance(e, Mapping) and SUBTYPE_POWER_LIFE_FIELD in e for e in effects):
        return subtype_gy_return_power_life_node_capabilities(effects, target_schema, mechanic_ids)
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if (
        not {"return-to-owner-hand", "cr-115-targets"}.issubset(mechanics)
        or not isinstance(target_schema, Mapping)
    ):
        return ()
    if len(effects) == 2:
        from ..ring_model import RING_MECHANIC, RING_TEMPTATION_CAPABILITY, RING_TEMPTATION_OPERATION

        if (
            RING_MECHANIC in mechanics
            and effects[1] == {"op": RING_TEMPTATION_OPERATION, "player": "$controller"}
        ):
            base = _same_turn_return_capabilities(
                target_schema, effects[0], same_turn_own_permanent_up_to_one_return_schema(), "up_to"
            )
            if base:
                return (*base, RING_TEMPTATION_CAPABILITY)
        return ()
    if len(effects) != 1:
        return ()
    effect = effects[0]
    if base := _same_turn_return_capabilities(
        target_schema, effect, same_turn_own_permanent_return_schema(), "count"
    ):
        return base
    try:
        OwnGraveyardCardTargetSpec.from_target_schema(target_schema)
    except (GraveyardCardTargetError, TypeError):
        return ()
    if (
        set(effect) != {"op", "card"}
        or effect.get("op") != "return_graveyard_card_to_owner_hand"
        or effect.get("card") != "$target.0"
    ):
        return ()
    from ..graveyard_target_unions import mixed_graveyard_target_dependencies
    return (
        "card.return.own_graveyard_to_owner_hand",
        "target.revalidate_resolution",
        *mixed_graveyard_target_dependencies(target_schema),
    )


__all__ = [
    "GraveyardCardTargetError",
    "GraveyardCardTargetKind",
    "OwnGraveyardCardTargetSpec",
    "PublicGraveyardCardTargetKind",
    "PublicGraveyardCardTargetSpec",
    "targeted_own_graveyard_return_node_capabilities",
]



PER_COLOR_GRAVEYARD_RETURN_CAPABILITY = "card.return.own_graveyard_per_color"
_PER_COLOR_GRAVEYARD_TARGETS = (
    ("white", "W"), ("blue", "U"), ("black", "B"), ("red", "R"), ("green", "G"),
)


def per_color_graveyard_return_target_schema():
    single = OwnGraveyardCardTargetSpec(GraveyardCardTargetKind.CARD).to_target_schema()
    single.pop("count")
    return {"globally_distinct": True, "groups": [
        {**single, "id": name, "colors_any": [color], "up_to": 1}
        for name, color in _PER_COLOR_GRAVEYARD_TARGETS
    ]}


def per_color_graveyard_return_effect():
    return {"op": "return_graveyard_targets_to_owner_hand", "cards": "$targets",
            "maximum_targets": len(_PER_COLOR_GRAVEYARD_TARGETS)}


def per_color_graveyard_return_node_capabilities(effects, target_schema):
    from ..replacement.immutable import thaw_value

    if (not isinstance(target_schema, Mapping) or target_schema.get("globally_distinct") is not True
            or thaw_value(target_schema) != per_color_graveyard_return_target_schema()
            or any(type(group["up_to"]) is not int for group in target_schema["groups"])
            or len(effects) != 1 or thaw_value(effects[0]) != per_color_graveyard_return_effect()
            or type(effects[0]["maximum_targets"]) is not int):
        return ()
    return (
        PER_COLOR_GRAVEYARD_RETURN_CAPABILITY, "card.return.own_graveyard_to_owner_hand",
        "resolution.effect.fixed_homogeneous_target_set", "target.revalidate_resolution",
    )


def per_color_graveyard_return_runtime_dependencies(program):
    marked = PER_COLOR_GRAVEYARD_RETURN_CAPABILITY in program.capability_dependencies
    groups = program.target_schema.get("groups") if isinstance(program.target_schema, Mapping) else None
    grouped_return = (
        isinstance(groups, (list, tuple)) and len(groups) == len(_PER_COLOR_GRAVEYARD_TARGETS)
        and all(isinstance(group, Mapping) and group.get("id") == name
                for group, (name, _color) in zip(groups, _PER_COLOR_GRAVEYARD_TARGETS, strict=True))
        and any(effect.get("op") == "return_graveyard_targets_to_owner_hand" for effect in program.effects)
    )
    if not (marked or grouped_return):
        return ()
    required = per_color_graveyard_return_node_capabilities(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or program.cost_schema is not None or program.handlers or program.event_condition is not None):
        raise ValueError("A per-color graveyard return requires its original spell and five color groups")
    return required

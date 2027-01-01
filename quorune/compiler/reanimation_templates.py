from __future__ import annotations

"""Closed single-target graveyard-to-battlefield lowering."""

from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Mapping

from ..creature_subtypes import canonical_creature_subtype
from ..effect_contracts import REANIMATE_OPERATION
from ..native_rules import native
from ..relative_power_target import MANA_VALUE_LE_POWER
from ..rules.source_references import matches_source_power_reference
from ..targets import TargetGroup


FIXED_TARGET_REANIMATION_CAPABILITY = "zone.reanimate.fixed_target"
FIXED_NON_DRAGON_REANIMATION_CAPABILITY = "zone.reanimate.fixed_non_dragon_target"
FIXED_TARGET_REANIMATION_MECHANIC = "fixed-target-reanimation"
RELATIVE_TARGET_REANIMATION_MECHANIC = "source-power-target-reanimation"
FIXED_TARGET_REANIMATION_SET_CAPABILITY = "zone.reanimate.fixed_target_set"
FIXED_TARGET_REANIMATION_SET_MECHANIC = "fixed-target-reanimation-set"

_PERMANENT_TYPES = (
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
)
_REANIMATION = re.compile(
    r"^(?:[•]\s*)?(?P<verb>Return|Put) (?P<optional>up to one )?target "
    r"(?P<quality>.+?) card"
    r"(?: with (?P<numeric>mana value|power) "
    r"(?P<numeric_value>[1-9][0-9]*) or less)? from "
    r"(?P<origin>your|a|any|an opponent['’]s) graveyard "
    r"(?P<direction>to|onto) the battlefield"
    r"(?P<tapped> tapped)?"
    r"(?: under (?P<controller>your|its owner['’]s) control)?\.?$",
    re.IGNORECASE,
)


def _quality_fields(value: str) -> dict[str, Any] | None:
    text = " ".join(value.casefold().split())
    fields = {
        "creature": {"types_any": ["creature"]},
        "non-dragon creature": {"types_any": ["creature"], "subtypes_none": ["dragon"]},
        "artifact": {"types_any": ["artifact"]},
        "equipment": {"types_any": ["artifact"], "subtypes_any": ["equipment"]},
        "artifact creature": {
            "types_all": ["artifact", "creature"],
        },
        "noncreature artifact": {
            "types_any": ["artifact"],
            "types_none": ["creature"],
        },
        "enchantment": {"types_any": ["enchantment"]},
        "land": {"types_any": ["land"]},
        "planeswalker": {"types_any": ["planeswalker"]},
        "permanent": {"types_any": list(_PERMANENT_TYPES)},
        "nonland permanent": {
            "types_any": [
                value for value in _PERMANENT_TYPES if value != "land"
            ],
            "types_none": ["land"],
        },
        "nonbattle permanent": {
            "types_any": [value for value in _PERMANENT_TYPES if value != "battle"],
            "types_none": ["battle"],
        },
        "artifact or creature": {"types_any": ["artifact", "creature"]},
        "artifact or enchantment": {"types_any": ["artifact", "enchantment"]},
        "creature or enchantment": {
            "types_any": ["creature", "enchantment"]
        },
        "creature or planeswalker": {
            "types_any": ["creature", "planeswalker"]
        },
        "vehicle": {
            "types_any": ["artifact"],
            "subtypes_any": ["vehicle"],
        },
        "cave": {
            "types_any": ["land"],
            "subtypes_any": ["cave"],
        },
        "creature or vehicle": {
            "types_any": ["artifact", "creature"],
            "characteristic_forms_any": [
                {
                    "types_all": ["creature"],
                    "subtypes_any": [],
                    "supertypes_any": [],
                },
                {
                    "types_all": [],
                    "subtypes_any": ["vehicle"],
                    "supertypes_any": [],
                },
            ],
        },
        "creature or spacecraft": {
            "types_any": ["artifact", "creature"],
            "characteristic_forms_any": [
                {
                    "types_all": ["creature"],
                    "subtypes_any": [],
                    "supertypes_any": [],
                },
                {
                    "types_all": [],
                    "subtypes_any": ["spacecraft"],
                    "supertypes_any": [],
                },
            ],
        },
        "artifact, enchantment, or planeswalker": {
            "types_any": ["artifact", "enchantment", "planeswalker"]
        },
        "legendary creature": {
            "types_any": ["creature"],
            "supertypes_any": ["legendary"],
        },
        "nonlegendary creature": {
            "types_any": ["creature"],
            "supertypes_none": ["legendary"],
        },
    }.get(text)
    if fields is not None:
        return fields
    if " or " in text:
        subtypes = native.GraveyardReturnChoiceCompiler.qualified_creature_subtype_pair(text)
        if subtypes is not None:
            return {"types_any": ["creature"], "subtypes_any": subtypes}
    subtype = re.fullmatch(
        r"(?P<subtype>[A-Za-z][A-Za-z'’-]*) (?P<domain>creature|permanent)",
        value.strip(),
    )
    if subtype is None:
        return None
    canonical = canonical_creature_subtype(subtype.group("subtype"))
    if canonical is None:
        return None
    return {
        "types_any": (
            ["creature"]
            if subtype.group("domain").casefold() == "creature"
            else list(_PERMANENT_TYPES)
        ),
        "subtypes_any": [canonical],
    }


def reanimation_type_exclusions_supported(group: TargetGroup) -> bool:
    if set(group.types_none) <= {"creature", "land"}:
        return True
    return (group.types_none == ("battle",) and not group.types_all
            and group.types_any == tuple(kind for kind in _PERMANENT_TYPES if kind != "battle"))


@dataclass(frozen=True, slots=True)
class FixedTargetReanimationTemplate:
    target_schema: Mapping[str, Any]
    tapped: bool
    owner_controls: bool

    def __post_init__(self) -> None:
        schema = dict(self.target_schema)
        group = TargetGroup.from_mapping(schema)
        if (
            group.zones != ("graveyard",)
            or group.categories != ("card",)
            or group.controller_relation != "any"
            or group.owner_relation not in {"any", "you", "opponent"}
            or group.min_targets not in {0, 1}
            or group.max_targets != 1
            or not set((*group.types_any, *group.types_all)).intersection(
                _PERMANENT_TYPES
            )
            or not reanimation_type_exclusions_supported(group)
        ):
            raise ValueError("Reanimation target schema is outside the closed family")
        if type(self.tapped) is not bool or type(self.owner_controls) is not bool:
            raise ValueError("Reanimation result flags must be booleans")
        object.__setattr__(self, "target_schema", schema)

    @property
    def template_id(self) -> str:
        relation = str(self.target_schema.get("owner_relation") or "any")
        optional = "optional-" if "min" in self.target_schema else ""
        tapped = "-tapped" if self.tapped else ""
        controller = "-owner-control" if self.owner_controls else ""
        return (
            f"reanimate-{optional}target-{relation}-graveyard-permanent"
            f"{tapped}{controller}-v1"
        )

    def compiled(self) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        Mapping[str, Any],
        tuple[str, ...],
    ]:
        return (
            self.template_id,
            (
                {
                    "op": REANIMATE_OPERATION,
                    "card": "$target.0",
                    "controller": (
                        "$target.owner.0" if self.owner_controls else "$controller"
                    ),
                    "tapped": self.tapped,
                },
            ),
            dict(self.target_schema),
            (FIXED_TARGET_REANIMATION_MECHANIC, "cr-115-targets"),
        )


@dataclass(frozen=True, slots=True)
class FixedTargetReanimationManaValueLossTemplate:
    movement: FixedTargetReanimationTemplate

    def compiled(self):
        from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC, ScalarAmountOrigin, ScalarEffectAmountSpec
        from .fixed_effect_clause_sequences import FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC
        from .life_templates import LIFE_MECHANIC

        _name, movement, schema, mechanics = self.movement.compiled()
        amount = ScalarEffectAmountSpec(
            ScalarAmountOrigin.TARGET_GRAVEYARD_MANA_VALUE, characteristic="mana_value", schema_version=15,
        )
        loss = {"op": "lose_life", "player": "$controller", "amount": amount.to_dict()}
        return ("reanimate-then-lose-graveyard-mana-value-v1", (*movement, loss), schema,
                (*mechanics, LIFE_MECHANIC, SCALAR_AMOUNT_MECHANIC, FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC))


def fixed_target_reanimation_mana_value_loss_template(text: str) -> FixedTargetReanimationManaValueLossTemplate | None:
    match = re.fullmatch(
        r"(?P<move>(?:(?:Put|Return) target creature card from (?:a|any) graveyard (?:onto|to) "
        r"the battlefield under your control|Return target creature card from your graveyard to the battlefield)\.) "
        r"You lose life equal to (?:that card['’]s|its) mana value\.",
        " ".join(text.split()), re.I,
    )
    if match is None:
        return None
    movement = fixed_target_reanimation_effect_template(match["move"])
    return FixedTargetReanimationManaValueLossTemplate(movement) if movement is not None else None


def reanimate_then_exile_owner_graveyard_template(text: str):
    match = re.fullmatch(
        r"(?P<move>Put target creature card from an opponent['’]s graveyard onto the battlefield "
        r"(?:tapped )?under your control), then exile that player['’]s graveyard\.?",
        " ".join(text.split()), re.I,
    )
    if match is None:
        return None
    movement = fixed_target_reanimation_effect_template(match["move"] + ".")
    if movement is None:
        return None
    from ..object_predicate import ObjectQuerySpec
    from ..public_zone_moves import (
        PublicZoneDestination, PublicZoneMoveSetSpec, PublicZoneOrigin,
        PublicZoneRelationAxis, PublicZoneSeatRelation,
    )
    from ..target_controller_information import TARGET_OWNER_INFORMATION_MECHANIC, target_owner_reference
    from .fixed_effect_clause_sequences import FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC

    _name, effects, schema, mechanics = movement.compiled()
    exile_spec = PublicZoneMoveSetSpec(
        query=ObjectQuerySpec(zones=("graveyard",)),
        origin=PublicZoneOrigin.GRAVEYARD,
        destination=PublicZoneDestination.EXILE,
        relation_axis=PublicZoneRelationAxis.OWNER,
        seat_relation=PublicZoneSeatRelation.TARGET_PLAYER,
        target_seat=target_owner_reference(0),
        exclude_source=False,
    )
    exile = {"op": "move_public_zone_set", "source": "$source", "set": exile_spec.to_dict()}
    return (
        "reanimate-opponent-then-exile-owner-graveyard-v1",
        (*effects, exile),
        schema,
        (*mechanics, "fixed-public-zone-move", "exile", TARGET_OWNER_INFORMATION_MECHANIC,
         FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC),
    )


def class_level_reanimation_toughness_template(binding, body):
    from ..rules.reanimation_toughness_life import (
        CLASS_LEVEL_EVENT, LEVEL_THREE_CONDITION, RETURNED_TOUGHNESS_LIFE_MECHANIC,
        TARGET_SCHEMA, returned_toughness_life_effect,
    )

    if ((binding.event.value, binding.active_zone, binding.variant) !=
            (CLASS_LEVEL_EVENT + ".self", "battlefield", "class_level_changed")
            or binding.event_condition != LEVEL_THREE_CONDITION or body != binding.body):
        return None
    match = re.fullmatch(
        r"(?P<move>return target creature card from your graveyard to the battlefield[.]) "
        r"you gain life equal to that creature['’]s toughness[.]", " ".join(body.split()), re.I,
    )
    if match is None:
        return None
    movement = fixed_target_reanimation_effect_template(match["move"])
    if movement is None:
        return None
    _, _effects, schema, mechanics = movement.compiled()
    if schema != TARGET_SCHEMA:
        return None
    return ("class-level-reanimation-returned-toughness-life-v1", (returned_toughness_life_effect(),), schema,
            (*mechanics, RETURNED_TOUGHNESS_LIFE_MECHANIC))


def fixed_target_reanimation_effect_template(
    text: str,
) -> FixedTargetReanimationTemplate | None:
    """Parse one target permanent-card move from a public graveyard."""

    from ..native_rules import native

    normalized = " ".join(text.strip().split())
    if native.ScopedCommittedMill.is_milled_land_tapped_return_text(normalized):
        from ..rules.milled_land_return import target_schema

        return FixedTargetReanimationTemplate(target_schema=target_schema(), tapped=True, owner_controls=False)
    match = _REANIMATION.fullmatch(normalized)
    if match is None:
        return None
    if (
        match.group("verb").casefold() == "return"
        and match.group("direction").casefold() != "to"
    ) or (
        match.group("verb").casefold() == "put"
        and match.group("direction").casefold() != "onto"
    ):
        return None
    if match.group("verb").casefold() == "put" and match.group("controller") is None:
        return None
    quality = _quality_fields(match.group("quality"))
    if quality is None:
        return None
    origin = match.group("origin").casefold().replace("’", "'")
    target_schema: dict[str, Any] = {
        "zones": ["graveyard"],
        "categories": ["card"],
        "owner_relation": (
            "you"
            if origin == "your"
            else "opponent"
            if origin == "an opponent's"
            else "any"
        ),
        **quality,
        **(
            {"min": 0, "max": 1}
            if match.group("optional")
            else {"count": 1}
        ),
    }
    numeric = (match.group("numeric") or "").casefold()
    if numeric == "mana value":
        target_schema["mana_value_max"] = int(match.group("numeric_value"))
    elif numeric == "power":
        if quality.get("types_any") != ["creature"]:
            return None
        target_schema["numeric_characteristic"] = {
            "characteristic": "power",
            "comparison": "at_most",
            "value": int(match.group("numeric_value")),
        }
    controller = (match.group("controller") or "").casefold().replace("’", "'")
    return FixedTargetReanimationTemplate(
        target_schema=target_schema,
        tapped=bool(match.group("tapped")),
        owner_controls=controller == "its owner's",
    )


def bounded_other_creature_death_return_template(text):
    from ..native_rules import native

    if not native.GraveyardReturnChoiceCompiler.is_bounded_other_creature_death_return_text(" ".join(text.split())):
        return None
    return FixedTargetReanimationTemplate(
        target_schema={"zones": ["graveyard"], "categories": ["card"], "owner_relation": "you",
                       "types_any": ["creature"], "mana_value_max": 3, "source_exclusion": True, "count": 1},
        tapped=False, owner_controls=False,
    ).compiled()


def returned_creature_counters_template(text):
    normalized = " ".join(text.split())
    match = re.fullmatch(
        r"(?P<move>Return up to two target creature cards with power [0-9]+ or less from your graveyard "
        r"to the battlefield\.) Put a \+1/\+1 counter on each of those creatures\.?",
        normalized, re.IGNORECASE,
    )
    if match is None:
        return None
    from ..rules.reanimation_followup import RETURNED_CREATURE_COUNTER_MECHANIC, RETURNED_CREATURE_COUNTER_VERSION
    from .fixed_homogeneous_target_sets import fixed_homogeneous_target_set_effect_template

    base = fixed_homogeneous_target_set_effect_template(match["move"])
    if base is None:
        return None
    _, (move,), target, mechanics = base.compiled()
    return ("return-target-creatures-and-counter-v1",
            ({**move, "schema_version": RETURNED_CREATURE_COUNTER_VERSION},), target,
            (*mechanics, RETURNED_CREATURE_COUNTER_MECHANIC, "cr-122-counters"))


_RELATIVE_REANIMATION = re.compile(
    r"Return (?P<choice>up to one |another )?target (?P<quality>creature|permanent|non-(?P<excluded>[A-Za-z][A-Za-z'’-]*) creature) "
    r"card with mana value less than or equal to (?P<source>.+?)['’]s power from your graveyard to the battlefield\.",
    re.IGNORECASE,
)


def relative_reanimation_target_schema(scope, excluded_subtype=None):
    """Declare one supported graveyard target before its source is bound."""

    optional = scope == "optional_permanent"
    schema = {
        "zones": ["graveyard"], "categories": ["card"], "owner_relation": "you",
        "types_any": list(_PERMANENT_TYPES) if optional else ["creature"],
        "predicate": MANA_VALUE_LE_POWER,
        **({"min": 0, "max": 1} if optional else {"count": 1}),
    }
    if scope == "another_creature":
        schema["another"] = True
        if excluded_subtype is not None:
            schema["subtypes_none"] = [excluded_subtype]
    return schema


def relative_reanimation_scope(schema):
    from ..replacement.immutable import freeze_value, thaw_value

    raw = thaw_value(freeze_value(schema))
    if not isinstance(raw, dict):
        return None
    if raw.get("another") is True:
        excluded = raw.get("subtypes_none", [])
        if not isinstance(excluded, list) or len(excluded) > 1:
            return None
        subtype = excluded[0] if excluded else None
        if excluded and (type(subtype) is not str or canonical_creature_subtype(subtype) != subtype):
            return None
        scope = "another_creature"
    else:
        subtype = None
        scope = "optional_permanent" if "min" in raw else "mandatory_creature"
    bounds = ("min", "max") if scope == "optional_permanent" else ("count",)
    if any(type(raw.get(field)) is not int for field in bounds):
        return None
    return scope if raw == relative_reanimation_target_schema(scope, subtype) else None


def relative_target_reanimation_template(text, *, card_name, event):
    if not text.casefold().startswith(("return target ", "return another ", "return up to one ")):
        return None
    match = _RELATIVE_REANIMATION.fullmatch(" ".join(text.split()))
    if match is None or not matches_source_power_reference(match["source"], card_name):
        return None
    quality = match["quality"].casefold()
    choice = (match["choice"] or "").casefold()
    excluded = None
    if event == "attack" and choice == "up to one " and quality == "permanent":
        scope = "optional_permanent"
    elif event in {"end_step", "attack_with_entry_counters"} and not choice and quality == "creature":
        scope = "mandatory_creature"
    elif event == "dies" and choice == "another " and (quality == "creature" or match["excluded"] is not None):
        scope = "another_creature"
        if match["excluded"] is not None:
            excluded = canonical_creature_subtype(match["excluded"])
            if excluded is None:
                return None
    else:
        return None
    schema = relative_reanimation_target_schema(scope, excluded)
    base = {key: value for key, value in schema.items() if key != "predicate"}
    template, effects, _, mechanics = FixedTargetReanimationTemplate(base, tapped=False, owner_controls=False).compiled()
    return template, effects, schema, (*mechanics, RELATIVE_TARGET_REANIMATION_MECHANIC)


__all__ = [
    "FIXED_TARGET_REANIMATION_CAPABILITY",
    "FIXED_TARGET_REANIMATION_MECHANIC",
    "FixedTargetReanimationTemplate",
    "fixed_target_reanimation_effect_template",
]

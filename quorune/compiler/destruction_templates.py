from __future__ import annotations

from . import regex_working_set as re
from dataclasses import dataclass
from typing import Any, Mapping
from .attached_destruction_sets import AttachedDestructionEffectTemplate, attached_destruction_set_template

from ..affected_permanents import (
    AffectedPermanentSetSpec,
    PermanentControllerRelation,
)
from ..mana import BASIC_LAND_MANA
from ..targets import owned_permanent_target_schema
from ..creature_subtypes import canonical_creature_subtype_surface
from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from ..rules.aura_attachment_targets import AuraAttachmentTargetSpec
from ..rules.destruction_result_model import ChosenCreatureTypeDestruction
from ..rules.qualified_destruction import RelativePowerDestructionScope, RelativePowerDestructionSetSpec
from .direct_target import (
    DirectPermanentTargetSpec,
    DirectTargetEffectTemplate,
    direct_permanent_target_spec,
    direct_target_effect,
)
from .effect_template_result import EffectTemplate


@dataclass(frozen=True, slots=True)
class TargetedDestructionEffectTemplate(DirectTargetEffectTemplate):
    """Closed lowering for one mandatory direct-target destruction."""

    target_spec: DirectPermanentTargetSpec | AuraAttachmentTargetSpec
    regeneration_prohibited: bool = False
    controller_owns_target: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.target_spec, (DirectPermanentTargetSpec, AuraAttachmentTargetSpec)):
            raise ValueError("Destruction target predicate is unsupported")
        if type(self.regeneration_prohibited) is not bool:
            raise ValueError(
                "Destruction regeneration prohibition must be boolean"
            )

        if type(self.controller_owns_target) is not bool or (
            self.controller_owns_target and self.target_spec != DirectPermanentTargetSpec()
        ):
            raise ValueError("Owned destruction targets one unqualified battlefield permanent")

    @property
    def template_id(self) -> str:
        subject = "permanent-you-own" if self.controller_owns_target else self.target_spec.slug
        return (
            f"destroy-target-{subject}-regeneration-prohibited-v1"
            if self.regeneration_prohibited
            else f"destroy-target-{subject}-v2"
        )

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        effect = dict(
            direct_target_effect("destroy", reference_field="card")[0]
        )
        if self.regeneration_prohibited:
            effect["regeneration_prohibited"] = True
        return (effect,)

    @property
    def target_schema(self) -> Mapping[str, Any]:
        if self.controller_owns_target:
            return owned_permanent_target_schema()
        return self.target_spec.to_target_schema()

    @property
    def mechanics(self) -> tuple[str, ...]:
        return (
            "destroy",
            "cr-115-targets",
            *(("regeneration-prohibition",) if self.regeneration_prohibited else ()),
        )


@dataclass(frozen=True, slots=True)
class MassDestructionEffectTemplate(EffectTemplate[Mapping[str, Any] | None]):
    """Closed lowering for one simultaneous fixed battlefield set."""

    spec: AffectedPermanentSetSpec
    target_schema: Mapping[str, Any] | None = None
    regeneration_prohibited: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.spec, AffectedPermanentSetSpec):
            raise ValueError("Mass destruction requires a typed affected set")
        if type(self.regeneration_prohibited) is not bool:
            raise ValueError(
                "Mass-destruction regeneration prohibition must be boolean"
            )
        schema = self.target_schema
        if schema is not None:
            schema = dict(schema)
            expected = _player_target_schema(
                opponent=schema.get("player_relation") == "opponent"
            )
            if schema != expected:
                raise ValueError("Mass destruction player target is unsupported")
        needs_target = (
            self.spec.controller_relation
            is PermanentControllerRelation.TARGET_PLAYER
        )
        if needs_target is not (schema is not None):
            raise ValueError(
                "Mass destruction target schema contradicts its affected set"
            )
        object.__setattr__(self, "target_schema", schema)

    @property
    def template_id(self) -> str:
        return (
            "destroy-fixed-set-"
            f"{self.spec.fingerprint[:16]}-regeneration-prohibited-v1"
            if self.regeneration_prohibited
            else f"destroy-fixed-set-{self.spec.fingerprint[:16]}-v1"
        )

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        effect = {
            "op": "destroy_all",
            "source": "$source",
            "set": self.spec.to_dict(),
        }
        if self.regeneration_prohibited:
            effect["regeneration_prohibited"] = True
        return (effect,)

    @property
    def mechanics(self) -> tuple[str, ...]:
        return (
            "destroy",
            "destroy-fixed-set",
            *(self.spec.mana_value_filter.mechanic_ids if self.spec.mana_value_filter is not None else ()),
            *(
                ("cr-115-targets",)
                if self.target_schema is not None
                else ()
            ),
            *(("regeneration-prohibition",) if self.regeneration_prohibited else ()),
        )


_MASS_DESTRUCTION_CARD_TYPES = (
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
)
_TYPE_WORDS = {
    f"{card_type}s": card_type
    for card_type in _MASS_DESTRUCTION_CARD_TYPES
}
_COLOR_WORDS = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}
_BASIC_LAND_SUBTYPES = {
    (
        land_type if land_type.endswith("s") else f"{land_type}s"
    ): land_type
    for land_type in BASIC_LAND_MANA
}
_REGENERATION_PROHIBITION = re.compile(
    r"(?P<destruction>destroy .+?\.)\s+"
    r"(?P<subject>it|they|that creature|those creatures|a creature destroyed this way|"
    r"creatures destroyed this way) can(?:not|'t) be regenerated"
    r"(?: this turn)?\.?",
    re.IGNORECASE,
)


def _split_regeneration_prohibition(
    text: str,
) -> tuple[str, str | None] | None:
    normalized = " ".join(text.strip().split())
    match = _REGENERATION_PROHIBITION.fullmatch(normalized)
    if match is None:
        return normalized, None
    return (
        match.group("destruction"),
        match.group("subject").casefold(),
    )


def _player_target_schema(*, opponent: bool) -> dict[str, Any]:
    result: dict[str, Any] = {
        "zones": ["player"],
        "categories": ["player"],
        "count": 1,
    }
    if opponent:
        result["player_relation"] = "opponent"
    else:
        result["player_relation"] = "any"
    return result


def _split_type_list(text: str) -> tuple[str, ...] | None:
    normalized = text.casefold().replace(", and ", ", ").replace(" and ", ", ")
    words = tuple(part.strip() for part in normalized.split(","))
    if not words or any(word not in _TYPE_WORDS for word in words):
        return None
    values = tuple(sorted({_TYPE_WORDS[word] for word in words}))
    return values if len(values) == len(words) else None


def _singular_set_subject(subject: str) -> str | None:
    prefix='other ' if subject.startswith('other ') else ''
    body=subject.removeprefix(prefix) if prefix else subject
    terms=body.replace(', and ', ', ').replace(' and ', ', ').split(', ')
    if (2<=len(terms)<=4 and len(set(terms))==len(terms)
            and all(term in _MASS_DESTRUCTION_CARD_TYPES for term in terms)):
        return prefix+', '.join(term+'s' for term in terms)
    match = re.fullmatch(
        r"(?P<prefix>(?:other )?(?:[a-z]+ )?)"
        r"(?P<kind>artifact|battle|creature|enchantment|land|permanent|planeswalker)"
        r"(?P<tail> with flying| without flying)?", subject,
    )
    if match is None:
        return None
    return match['prefix'] + match['kind'] + 's' + (match['tail'] or '')


def fixed_affected_permanent_query(
    subject: str,
    *, singular: bool = False,
) -> tuple[ObjectQuerySpec, bool] | None:
    phrase = " ".join(subject.casefold().split())
    if singular:
        existing = fixed_affected_permanent_query(phrase)
        if existing is not None:
            return existing
        phrase = _singular_set_subject(phrase)
        return fixed_affected_permanent_query(phrase) if phrase is not None else None
    exclude_source = False
    if phrase.startswith("other "):
        exclude_source = True
        phrase = phrase[6:]

    kwargs: dict[str, Any] = {"zones": ("battlefield",)}
    from .qualified_destruction_queries import qualified_destruction_query
    qualified=qualified_destruction_query(phrase,parse_base=fixed_affected_permanent_query)
    if qualified is not None:return qualified,exclude_source
    if phrase in {"permanents", "nonland permanents"}:
        if phrase.startswith("nonland"):
            kwargs["excluded_types"] = ("land",)
        return ObjectQuerySpec(**kwargs), exclude_source

    if phrase == "artifact creatures":
        kwargs["types_all"] = ("artifact", "creature")
        return ObjectQuerySpec(**kwargs), exclude_source

    if phrase == "multicolored permanents":
        kwargs["minimum_color_count"] = 2
        return ObjectQuerySpec(**kwargs), exclude_source
    if phrase == "noncreature, nonland permanents":
        kwargs["excluded_types"] = ("creature", "land")
        return ObjectQuerySpec(**kwargs), exclude_source
    if phrase == "creatures without flying":
        kwargs["types_all"] = ("creature",)
        kwargs["keywords_none"] = ("flying",)
        return ObjectQuerySpec(**kwargs), exclude_source

    state_match = re.fullmatch(
        r"(?P<state>attacking|blocking) creatures",
        phrase,
    )
    if state_match is not None:
        kwargs["types_all"] = ("creature",)
        kwargs["state_predicate"] = PermanentStatePredicateSpec(
            **{state_match.group("state"): True}
        )
        return ObjectQuerySpec(**kwargs), exclude_source

    exception_match = re.fullmatch(
        r"creatures except (?:for )?(?P<subtypes>.+)",
        phrase,
    )
    if exception_match is not None:
        words = tuple(
            part.strip()
            for part in exception_match.group("subtypes")
            .replace(", and ", ", ")
            .replace(" and ", ", ")
            .split(",")
        )
        subtypes = tuple(
            canonical_creature_subtype_surface(word) for word in words
        )
        if not words or any(value is None for value in subtypes):
            return None
        kwargs["types_all"] = ("creature",)
        kwargs["excluded_subtypes"] = tuple(
            value for value in subtypes if value is not None
        )
        return ObjectQuerySpec(**kwargs), exclude_source

    subtype = canonical_creature_subtype_surface(phrase)
    if subtype is not None:
        kwargs["subtypes_all"] = (subtype,)
        return ObjectQuerySpec(**kwargs), exclude_source

    match = re.fullmatch(
        r"(?:(?P<quality>legendary|basic|tapped|untapped|token|nontoken|"
        r"white|blue|black|red|green|nonartifact|noncreature|nonenchantment|"
        r"nonland) )?(?P<body>[a-z]+(?:, [a-z]+)*(?:,? and [a-z]+)?)"
        r"(?P<flying> with flying)?",
        phrase,
    )
    if match is None:
        return None
    body = match.group("body")
    quality = match.group("quality")
    if body == "permanents":
        types = ()
        if quality is None:
            return ObjectQuerySpec(**kwargs), exclude_source
    else:
        types = None
    land_subtype = _BASIC_LAND_SUBTYPES.get(body.casefold())
    if land_subtype is not None:
        kwargs["types_all"] = ("land",)
        kwargs["subtypes_all"] = (land_subtype,)
    elif types is None:
        types = _split_type_list(body)
        if types is None:
            return None
        if len(types) == 1:
            kwargs["types_all"] = types
        else:
            kwargs["types_any"] = types
    if quality == "legendary":
        kwargs["supertypes_all"] = ("legendary",)
    elif quality == "basic":
        if kwargs.get("types_all") != ("land",):
            return None
        kwargs["supertypes_all"] = ("basic",)
    elif quality in {"tapped", "untapped"}:
        kwargs["tapped"] = quality == "tapped"
    elif quality in {"token", "nontoken"}:
        kwargs["token"] = quality == "token"
    elif quality in _COLOR_WORDS:
        kwargs["colors_any"] = (_COLOR_WORDS[quality],)
    elif quality and quality.startswith("non"):
        kwargs["excluded_types"] = (quality[3:],)
    if match.group("flying"):
        if kwargs.get("types_all") != ("creature",):
            return None
        kwargs["keywords_all"] = ("flying",)
    return ObjectQuerySpec(**kwargs), exclude_source


def mass_destruction_effect_template(
    text: str,
) -> MassDestructionEffectTemplate | AttachedDestructionEffectTemplate | None:
    if attached := attached_destruction_set_template(text):
        return attached
    normalized = " ".join(text.casefold().split()).removesuffix(".")
    if normalized == "destroy all creatures that entered this turn":
        query = ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",),
            state_predicate=PermanentStatePredicateSpec(entered_this_turn=True),
        )
        return MassDestructionEffectTemplate(AffectedPermanentSetSpec(query=query))
    if normalized == "destroy all creatures with no counters on them":
        from .qualified_destruction_queries import creature_counter_absence_query

        return MassDestructionEffectTemplate(AffectedPermanentSetSpec(query=creature_counter_absence_query(None)))
    split = _split_regeneration_prohibition(text)
    if split is None:
        return None
    destruction, prohibition_subject = split
    if (prohibition_subject is None and destruction.casefold().replace("’", "'").removesuffix(".")
            == "destroy all creatures you don't control and all planeswalkers you don't control"):
        destruction = "Destroy all creatures and planeswalkers you don't control."
    if prohibition_subject not in {
        None,
        "they",
        "those creatures",
        "a creature destroyed this way",
        "creatures destroyed this way",
    }:
        return None
    match = re.fullmatch(
        r"destroy (?P<quantifier>all|each) (?P<subject>.+?)"
        r"(?P<controller> target opponent controls| target player controls|"
        r" you control| you don't control| your opponents control)?\.?",
        destruction,
        re.IGNORECASE,
    )
    if match is None:
        return None
    from .qualified_destruction_queries import (
        fixed_creature_subtype_destruction_query, unenchanted_creature_destruction_query,
    )

    subject = match.group("subject")
    singular = match["quantifier"].casefold() == "each"
    query = unenchanted_creature_destruction_query(subject)
    if query is None and not singular:
        query = fixed_creature_subtype_destruction_query(subject)
    parsed = (query, False) if query is not None else fixed_affected_permanent_query(subject, singular=singular)
    if parsed is None:
        return None
    query, exclude_source = parsed
    relation = PermanentControllerRelation.ANY
    target_controller: str | None = None
    target_schema: Mapping[str, Any] | None = None
    controller = (match.group("controller") or "").casefold()
    if controller == " you control":
        relation = PermanentControllerRelation.ACTOR
    elif controller in {" your opponents control", " you don't control"}:
        relation = PermanentControllerRelation.OPPONENTS
    elif controller in {" target player controls", " target opponent controls"}:
        relation = PermanentControllerRelation.TARGET_PLAYER
        target_controller = "$target.0"
        target_schema = _player_target_schema(
            opponent=controller == " target opponent controls"
        )
    return MassDestructionEffectTemplate(
        spec=AffectedPermanentSetSpec(
            query=query,
            controller_relation=relation,
            target_controller=target_controller,
            exclude_source=exclude_source,
        ),
        target_schema=target_schema,
        regeneration_prohibited=prohibition_subject is not None,
    )


@dataclass(frozen=True, slots=True)
class ChosenCreatureTypeDestructionTemplate:
    scope: ChosenCreatureTypeDestruction

    def compiled(self):
        return (
            f"destroy-chosen-creature-type-{self.scope.value}-v1",
            (self.scope.choice_effect(),),
            None,
            ("destroy", "destroy-fixed-set"),
        )


def _chosen_creature_type_destruction_template(text: str) -> ChosenCreatureTypeDestructionTemplate | None:
    normalized = text.strip().casefold().replace("’", "'")
    if normalized == "destroy all creatures of the creature type of your choice.":
        return ChosenCreatureTypeDestructionTemplate(ChosenCreatureTypeDestruction.MATCHING)
    if normalized == "choose a creature type. destroy all creatures that aren't of the chosen type.":
        return ChosenCreatureTypeDestructionTemplate(ChosenCreatureTypeDestruction.NONMATCHING)
    return None


@dataclass(frozen=True, slots=True)
class RelativePowerDestructionEffectTemplate:
    spec: RelativePowerDestructionSetSpec

    def compiled(self):
        return (
            f"destroy-relative-power-{self.spec.scope.value}-v1",
            ({"op": "destroy_all", "source": "$source", "set": self.spec.to_dict()},),
            self.spec.target_schema(),
            ("destroy", "destroy-fixed-set", "cr-115-targets"),
        )


def _relative_power_destruction_template(text: str) -> RelativePowerDestructionEffectTemplate | None:
    normalized = " ".join(text.casefold().replace("’", "'").split())
    if normalized == "destroy all creatures with power greater than target creature's power.":
        scope = RelativePowerDestructionScope.GREATER
    elif normalized == "choose target creature you control. destroy all creatures with power less than that creature's power.":
        scope = RelativePowerDestructionScope.LESS_THAN_CONTROLLED
    else:
        return None
    return RelativePowerDestructionEffectTemplate(RelativePowerDestructionSetSpec(scope, "$target.0"))


class SameNameAnchoredDestructionEffectTemplate:
    def compiled(self):
        from ..rules.qualified_destruction import (
            SAME_NAME_ANCHORED_DESTRUCTION_TEMPLATE, same_name_anchored_destruction_effect,
            same_name_anchored_destruction_target_schema,
        )

        return (SAME_NAME_ANCHORED_DESTRUCTION_TEMPLATE, (same_name_anchored_destruction_effect(),),
                same_name_anchored_destruction_target_schema(), ("destroy", "destroy-fixed-set", "cr-115-targets"))


def same_name_anchored_destruction_effect_template(text):
    if re.fullmatch(
        r"Destroy target nonland permanent (?:and all other permanents with the same name as that permanent|"
        r"along with every other permanent that shares a name with it)\.",
        " ".join(text.split()), re.I,
    ):
        return SameNameAnchoredDestructionEffectTemplate()
    return None


def revolt_target_destruction_template(text):
    from ..rules.revolt_target_destruction import TEMPLATE, revolt_destruction_effect, target_schema

    match = re.fullmatch(
        r"Destroy target creature if it has mana value (?P<base>0|[1-9][0-9]?) or less\. "
        r"Revolt [—–] Destroy that creature if it has mana value (?P<revolt>[1-9][0-9]?) or less "
        r"instead if a permanent left the battlefield under your control this turn\.",
        " ".join(text.split()), re.I,
    )
    if match is None:
        return None
    try:
        effect = revolt_destruction_effect(int(match["base"]), int(match["revolt"]))
    except ValueError:
        return None
    return TEMPLATE, (effect,), target_schema(), ("destroy", "cr-115-targets")


def destruction_effect_template(
    text: str,
) -> (
    MassDestructionEffectTemplate | AttachedDestructionEffectTemplate | TargetedDestructionEffectTemplate
    | ChosenCreatureTypeDestructionTemplate | RelativePowerDestructionEffectTemplate
    | SameNameAnchoredDestructionEffectTemplate | None
):
    """Lower the closed targeted, fixed-set, or chosen creature-type destruction grammar."""

    return (
        same_name_anchored_destruction_effect_template(text)
        or _relative_power_destruction_template(text)
        or _chosen_creature_type_destruction_template(text)
        or mass_destruction_effect_template(text)
        or _attached_aura_destruction_template(text)
        or targeted_destruction_effect_template(text)
    )


def _attached_aura_destruction_template(text):
    match = re.fullmatch(
        r"Destroy target Aura attached to a (?P<type>creature|land)(?P<controlled> you control)?\.",
        text.strip(), re.IGNORECASE,
    )
    if match is None:
        return None
    attached_type = match["type"].casefold()
    if attached_type == "land" and match["controlled"]:
        return None
    return TargetedDestructionEffectTemplate(AuraAttachmentTargetSpec(
        attached_type, "you" if match["controlled"] else "any",
    ))


def targeted_destruction_effect_template(
    text: str,
) -> TargetedDestructionEffectTemplate | None:
    split = _split_regeneration_prohibition(text)
    if split is None:
        return None
    destruction, prohibition_subject = split
    if prohibition_subject not in {
        None,
        "it",
        "that creature",
        "a creature destroyed this way",
    }:
        return None
    match = re.fullmatch(
        r"destroy (?P<subject>(?:another )?target .+?)\.?",
        destruction,
        re.IGNORECASE,
    )
    if match is None:
        return None
    subject = match.group("subject")
    controller_owns_target = " ".join(subject.casefold().split()) == "target permanent you own"
    target_spec = DirectPermanentTargetSpec() if controller_owns_target else direct_permanent_target_spec(subject)
    if target_spec is None:
        return None
    if prohibition_subject in {"that creature", "a creature destroyed this way"} and not (
        target_spec.subtypes_any
        or target_spec.types_any == ("creature",)
        or "creature" in target_spec.types_all
    ):
        return None
    return TargetedDestructionEffectTemplate(
        target_spec,
        regeneration_prohibited=prohibition_subject is not None,
        controller_owns_target=controller_owns_target,
    )


__all__ = [
    "fixed_affected_permanent_query",
    "MassDestructionEffectTemplate",
    "TargetedDestructionEffectTemplate",
    "mass_destruction_effect_template",
    "targeted_destruction_effect_template",
]

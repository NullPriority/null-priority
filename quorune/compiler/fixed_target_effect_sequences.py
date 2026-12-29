from __future__ import annotations

"""Closed target-threaded sequences of fixed resolution effects."""

from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Mapping

from ..keyword_counters import keyword_counter_mechanic
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORDS
from ..landwalk import BASIC_LANDWALK_TYPES
from ..zone_object_keyword_model import ZONE_OBJECT_KEYWORDS
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type, source_self_permanent_pattern
from ..creature_subtypes import canonical_creature_subtype
from .counter_placement_templates import (
    existing_target_counter_placement_effect_template,
    fixed_counter_placement_effect_template,
)
from .direct_target import (
    DirectPermanentTargetSpec,
    direct_permanent_target_spec,
)
from .effect_template_result import SingleEffectTemplate


_TARGET_CHARACTERISTICS = re.compile(
    r"(?P<subject>(?:another )?target .+?|it) "
    r"(?P<body>(?:gets|gains) .+?) until end of turn\.?",
    re.IGNORECASE,
)
_GETS = re.compile(
    r"gets (?P<power>[+-](?:\d+|X))/(?P<toughness>[+-](?:\d+|X))"
    r"(?: and gains (?P<keywords>.+))?",
    re.IGNORECASE,
)
_GAINS = re.compile(r"gains (?P<keywords>.+)", re.IGNORECASE)
FIXED_TARGET_CHARACTERISTIC_KEYWORDS = frozenset(
    keyword.casefold() for keyword in FIXED_CHARACTERISTIC_KEYWORDS
)
TEMPORARY_TARGET_CHARACTERISTIC_KEYWORDS = FIXED_TARGET_CHARACTERISTIC_KEYWORDS | frozenset(
    {"horsemanship", *(keyword for keyword, _land in BASIC_LANDWALK_TYPES)}
)
_SEQUENCE_MECHANIC = "fixed-target-effect-sequence"
FIXED_SOURCE_CHARACTERISTIC_MECHANIC = (
    "fixed-source-characteristics-until-end-of-turn"
)
FIXED_SOURCE_CHARACTERISTIC_CAPABILITY = (
    "continuous.resolution.fixed_source_characteristics_until_end_of_turn"
)
SOURCE_ZONE_OBJECT = "$source.zone_object"
_TRAILING_REMINDER = re.compile(
    r"\s*\([^()]*(?:\([^()]*\)[^()]*)*\)\s*$"
)
_SOURCE_GETS_AND_GAINS = re.compile(
    r"this (?P<kind>artifact|creature|enchantment|permanent|spacecraft|vehicle) "
    r"gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) and gains "
    r"(?P<keywords>.+?) until end of turn\.?",
    re.IGNORECASE,
)
_SOURCE_GAINS_MULTIPLE = re.compile(
    r"this (?P<kind>artifact|creature|enchantment|permanent|spacecraft|vehicle) "
    r"gains (?P<keywords>.+?) until end of turn\.?",
    re.IGNORECASE,
)
_SOURCE_COLOR = re.compile(
    r"this creature becomes (?P<color>colorless|all colors) "
    r"until end of turn\.?",
    re.IGNORECASE,
)
_ARTIFACT_ANIMATION = re.compile(
    r"this artifact becomes a (?P<power>\d+)/(?P<toughness>\d+) "
    r"(?P<description>.*?)artifact creature"
    r"(?: with (?P<keywords>.+?))? until end of turn\.?",
    re.IGNORECASE,
)
_ARTIFACT_BASE_ANIMATION = re.compile(
    r"this artifact becomes a (?P<description>.+?) artifact creature "
    r"with base power and toughness (?P<power>\d+)/(?P<toughness>\d+) "
    r"until end of turn\.?",
    re.IGNORECASE,
)
_COLOR_NAMES = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}
_ZONE_OBJECT_SEQUENCE = re.compile(
    r"(?P<counter>put .+?\.) it gains (?P<keyword>[a-z ]+)\."
    r"(?: \(this effect lasts indefinitely\.\))?",
    re.IGNORECASE,
)


def _keyword_list(
    text: str, *, extended: bool = False, maximum: int | None = None
) -> tuple[str, ...] | None:
    vocabulary = (
        TEMPORARY_TARGET_CHARACTERISTIC_KEYWORDS
        if extended else FIXED_TARGET_CHARACTERISTIC_KEYWORDS
    )
    normalized = " ".join(text.casefold().split())
    if normalized in vocabulary:
        return (normalized.title(),)
    values = tuple(
        value.strip().casefold()
        for value in re.split(
            r",\s*(?:and\s+)?|\s+and\s+" if extended else r"\s+and\s+", text
        )
    )
    if (
        not values or any(not value for value in values)
        or len(values) > (maximum or (3 if extended else 2))
        or len(set(values)) != len(values)
        or any(value not in vocabulary for value in values)
    ):
        return None
    return tuple(value.title() for value in values)


def _signed_characteristic_amount(value: str) -> int | str:
    normalized = value.upper()
    if normalized == "+X":
        return "$x"
    if normalized == "-X":
        return "$neg_x"
    return int(value)


def _source_kind_is_compatible(
    kind: str,
    source_card_types: tuple[str, ...],
) -> bool:
    normalized = kind.casefold()
    required = (
        "artifact"
        if normalized in {"artifact", "spacecraft", "vehicle"}
        else normalized
    )
    return required == "permanent" or required in source_card_types


def _subtype_sequence(text: str) -> tuple[str, ...] | None:
    words = tuple(value for value in text.strip().split() if value)
    if not words:
        return ()
    memo: dict[int, tuple[str, ...] | None] = {}

    def parse(index: int) -> tuple[str, ...] | None:
        if index == len(words):
            return ()
        if index in memo:
            return memo[index]
        for end in range(len(words), index, -1):
            candidate = canonical_creature_subtype(
                " ".join(words[index:end])
            )
            if candidate is None:
                continue
            remaining = parse(end)
            if remaining is not None:
                memo[index] = (candidate.title(), *remaining)
                return memo[index]
        memo[index] = None
        return None

    return parse(0)


def _animation_description(
    text: str,
) -> tuple[tuple[str, ...] | None, tuple[str, ...]] | None:
    normalized = " ".join(text.casefold().split())
    colors: list[str] = []
    remaining = normalized
    for expression in sorted(
        (
            *tuple(_COLOR_NAMES),
            *tuple(
                f"{first} and {second}"
                for first in _COLOR_NAMES
                for second in _COLOR_NAMES
                if first != second
            ),
        ),
        key=len,
        reverse=True,
    ):
        if remaining == expression or remaining.startswith(expression + " "):
            colors = [
                _COLOR_NAMES[value]
                for value in expression.split(" and ")
            ]
            remaining = remaining[len(expression) :].strip()
            break
    subtypes = _subtype_sequence(remaining)
    if subtypes is None:
        return None
    canonical_colors = tuple(
        color for color in "WUBRG" if color in colors
    )
    return (canonical_colors if colors else None), subtypes


@dataclass(frozen=True, slots=True)
class FixedSourceCharacteristicsTemplate:
    source_kind: str
    set_card_types: tuple[str, ...] | None = None
    set_subtypes: tuple[str, ...] | None = None
    set_colors: tuple[str, ...] | None = None
    base_power: int | None = None
    base_toughness: int | None = None
    power: int | None = None
    toughness: int | None = None
    keywords: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.source_kind:
            raise ValueError("Source characteristic kind is required")
        if (self.base_power is None) is not (self.base_toughness is None):
            raise ValueError("Source characteristic base stats must be paired")
        if any(
            keyword.casefold() not in FIXED_TARGET_CHARACTERISTIC_KEYWORDS
            for keyword in self.keywords
        ) or len(set(self.keywords)) != len(self.keywords):
            raise ValueError("Source characteristic keywords are unsupported")
        if not any(
            (
                self.set_card_types is not None,
                self.set_subtypes is not None,
                self.set_colors is not None,
                self.base_power is not None,
                self.power is not None,
                self.toughness is not None,
                bool(self.keywords),
            )
        ):
            raise ValueError("Source characteristic effect cannot be empty")

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return (
            {
                "op": "apply_source_characteristics_until_end_of_turn",
                "card": SOURCE_ZONE_OBJECT,
                "set_card_types": (
                    list(self.set_card_types)
                    if self.set_card_types is not None
                    else None
                ),
                "set_subtypes": (
                    list(self.set_subtypes)
                    if self.set_subtypes is not None
                    else None
                ),
                "set_colors": (
                    list(self.set_colors)
                    if self.set_colors is not None
                    else None
                ),
                "base_power": self.base_power,
                "base_toughness": self.base_toughness,
                "power": self.power if self.power is not None else 0,
                "toughness": self.toughness if self.toughness is not None else 0,
                "keywords": list(self.keywords),
            },
        )

    @property
    def mechanics(self) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                (
                    "cr-611-continuous-effects",
                    FIXED_SOURCE_CHARACTERISTIC_MECHANIC,
                    *(keyword.casefold() for keyword in self.keywords),
                )
            )
        )

    def compiled(self):
        return (
            "fixed-source-characteristics-until-end-of-turn-v1",
            self.effects,
            None,
            self.mechanics,
        )


def _temporary_creature_form(body: str) -> SingleEffectTemplate | None:
    """Set the creature subtype and base stats without replacing other card types or abilities."""
    from ..resolution_characteristic_model import CHARACTERISTIC_OPERATION, FixedResolutionCharacteristicsSpec

    base = r"base power and toughness (?P<power>[0-9]{1,2})/(?P<toughness>[0-9]{1,2})"
    subtype = r"an? (?P<subtype>[A-Za-z]+)"
    form = re.fullmatch(
        rf"becomes {subtype} with {base}, (?P<keywords>[a-z ]+, and [a-z ]+)\.", body, re.I,
    ) or re.fullmatch(
        rf"has {base}, gains (?P<keywords>[a-z ]+), and is {subtype}\.", body, re.I,
    )
    if form is None:
        return None
    kind = canonical_creature_subtype(form["subtype"])
    keywords = _keyword_list(form["keywords"].casefold().replace(", and ", " and "))
    if kind is None or keywords is None:
        return None
    spec = FixedResolutionCharacteristicsSpec(
        card_types=("Creature",), retain_types=True, creature_subtypes=(kind.title(),),
        base_power=int(form["power"]), base_toughness=int(form["toughness"]), keywords=keywords,
    )
    return SingleEffectTemplate(
        template_id="fixed-resolution-characteristics-v2",
        effect={"op": CHARACTERISTIC_OPERATION, "schema_version": 2, "card": SOURCE_ZONE_OBJECT,
                "characteristics": spec.to_dict()},
        mechanic_ids=("cr-611-continuous-effects", FIXED_SOURCE_CHARACTERISTIC_MECHANIC,
                      *(keyword.casefold() for keyword in keywords)),
    )


def fixed_source_characteristics_effect_template(
    text: str,
    *,
    source_is_permanent: bool | None,
    source_card_types: tuple[str, ...],
    source_name: str | None = None,
) -> FixedSourceCharacteristicsTemplate | SingleEffectTemplate | None:
    """Lower one closed, identity-pinned source characteristic effect."""

    if source_is_permanent is not True:
        return None
    normalized_types = tuple(
        sorted(value.casefold() for value in source_card_types)
    )
    normalized = _TRAILING_REMINDER.sub("", text.strip()).strip()
    prefix = "until end of turn, this creature "
    if "creature" in normalized_types and normalized.casefold().startswith(prefix):
        if form := _temporary_creature_form(normalized[len(prefix):]):
            return form
    leading_duration = re.fullmatch(
        r"Until end of turn, (?P<result>.+ gets [+-]\d+/[+-]\d+ and gains .+?)\.?",
        normalized, re.IGNORECASE,
    )
    if leading_duration is not None:
        normalized = f"{leading_duration['result']} until end of turn."
    self_stats = re.fullmatch(rf'(?P<subject>{source_self_permanent_pattern()}) gets '
        r'(?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) until end of turn\.?', normalized, re.I)
    if self_stats is not None:
        power, toughness = int(self_stats['power']), int(self_stats['toughness'])
        if not (power or toughness):
            return None
        return FixedSourceCharacteristicsTemplate(source_kind=source_self_permanent_type(self_stats['subject']),
            power=power, toughness=toughness)
    named = re.fullmatch(
        rf"{SourceReferenceSpec(source_name).regex_pattern} (?P<body>.+)",
        normalized, re.IGNORECASE,
    ) if source_name else None
    if named is not None:
        body = named["body"]
        stats = re.fullmatch(
            r"gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) until end of turn\.?",
            body, re.IGNORECASE,
        )
        if stats is not None and (int(stats["power"]) or int(stats["toughness"])):
            return FixedSourceCharacteristicsTemplate(
                source_kind="named", power=int(stats["power"]), toughness=int(stats["toughness"]),
            )
        single = re.fullmatch(
            r"gains (?P<keyword>.+?) until end of turn\.?", body, re.IGNORECASE,
        )
        keywords = _keyword_list(single["keyword"]) if single is not None else None
        if keywords is not None and len(keywords) == 1:
            return FixedSourceCharacteristicsTemplate(source_kind="named", keywords=keywords)
        if not re.match(r"(?:gets|gains) ", body, re.IGNORECASE):
            return None
        normalized = "this permanent " + body
    match = _SOURCE_GETS_AND_GAINS.fullmatch(normalized)
    if match is not None:
        if not _source_kind_is_compatible(
            match.group("kind"), normalized_types
        ):
            return None
        keywords = _keyword_list(match.group("keywords"))
        if keywords is None:
            return None
        return FixedSourceCharacteristicsTemplate(
            source_kind=match.group("kind").casefold(),
            power=int(match.group("power")),
            toughness=int(match.group("toughness")),
            keywords=keywords,
        )
    match = _SOURCE_GAINS_MULTIPLE.fullmatch(normalized)
    if match is not None:
        if not _source_kind_is_compatible(
            match.group("kind"), normalized_types
        ):
            return None
        keywords = _keyword_list(match.group("keywords"))
        if keywords is None:
            return None
        return FixedSourceCharacteristicsTemplate(
            source_kind=match.group("kind").casefold(),
            keywords=keywords,
        )
    match = _SOURCE_COLOR.fullmatch(normalized)
    if match is not None:
        if "creature" not in normalized_types:
            return None
        colors = () if match.group("color").casefold() == "colorless" else tuple("WUBRG")
        return FixedSourceCharacteristicsTemplate(
            source_kind="creature",
            set_colors=colors,
        )
    match = _ARTIFACT_ANIMATION.fullmatch(normalized)
    if match is not None and "artifact" in normalized_types:
        description = _animation_description(match.group("description"))
        keywords = (
            _keyword_list(match.group("keywords"))
            if match.group("keywords")
            else ()
        )
        if description is None or keywords is None:
            return None
        colors, subtypes = description
        return FixedSourceCharacteristicsTemplate(
            source_kind="artifact",
            set_card_types=("Artifact", "Creature"),
            set_subtypes=subtypes,
            set_colors=colors,
            base_power=int(match.group("power")),
            base_toughness=int(match.group("toughness")),
            keywords=keywords,
        )
    match = _ARTIFACT_BASE_ANIMATION.fullmatch(normalized)
    if match is not None and "artifact" in normalized_types:
        description = _animation_description(match.group("description"))
        if description is None or description[0] is not None:
            return None
        return FixedSourceCharacteristicsTemplate(
            source_kind="artifact",
            set_card_types=("Artifact", "Creature"),
            set_subtypes=description[1],
            base_power=int(match.group("power")),
            base_toughness=int(match.group("toughness")),
        )
    return None


@dataclass(frozen=True, slots=True)
class FixedTargetCharacteristicsTemplate:
    power: int | str | None
    toughness: int | str | None
    keywords: tuple[str, ...]
    controller_relation: str | None
    target_spec: DirectPermanentTargetSpec | None = None

    def __post_init__(self) -> None:
        if (self.power is None) is not (self.toughness is None):
            raise ValueError("Power and toughness changes must be paired")
        if self.power == 0 and self.toughness == 0:
            raise ValueError("Characteristic change cannot be empty")
        if any(
            value is not None
            and not (
                type(value) is int
                or (type(value) is str and value in {"$x", "$neg_x"})
            )
            for value in (self.power, self.toughness)
        ):
            raise ValueError("Characteristic amount is unsupported")
        if self.power is None and not self.keywords:
            raise ValueError("Characteristic change cannot be empty")
        if self.controller_relation not in {None, "any", "you", "opponent"}:
            raise ValueError("Target controller relation is unsupported")
        if self.target_spec is not None and (
            not isinstance(self.target_spec, DirectPermanentTargetSpec)
            or self.controller_relation is None
            or self.target_spec.controller_relation != self.controller_relation
        ):
            raise ValueError(
                "Fixed characteristics require one canonical direct target"
            )
        if len(set(self.keywords)) != len(self.keywords) or any(
            value.casefold() not in TEMPORARY_TARGET_CHARACTERISTIC_KEYWORDS
            for value in self.keywords
        ):
            raise ValueError("Granted keyword set is unsupported")

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        effects: list[Mapping[str, Any]] = []
        if self.power is not None and self.toughness is not None:
            effects.append(
                {
                    "op": "modify_stats_until_end_of_turn",
                    "card": "$target.0",
                    "power": self.power,
                    "toughness": self.toughness,
                }
            )
        effects.extend(
            {
                "op": "grant_keyword_until_end_of_turn",
                "card": "$target.0",
                "keyword": keyword,
            }
            for keyword in self.keywords
        )
        return tuple(effects)

    @property
    def target_schema(self) -> Mapping[str, Any] | None:
        if self.controller_relation is None:
            return None
        if self.target_spec is not None:
            return self.target_spec.to_target_schema()
        schema: dict[str, Any] = {
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": ["creature"],
            "count": 1,
        }
        if self.controller_relation != "any":
            schema["controller_relation"] = self.controller_relation
        return schema

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        Mapping[str, Any] | None,
        tuple[str, ...],
    ]:
        # A granted keyword always carries its gameplay mechanic dependency.
        # Keyword-counter vocabulary is narrower (CR 122.1b) and must not be
        # used to decide whether an independently granted ability is live,
        # but its canonical IDs remain authoritative for shared keywords.
        keyword_mechanics = tuple(
            keyword_counter_mechanic(keyword) or keyword.casefold()
            for keyword in self.keywords
        )
        return (
            "fixed-target-characteristics-until-end-of-turn-v1",
            self.effects,
            self.target_schema,
            (
                ("cr-611-continuous-effects", *keyword_mechanics)
                if self.controller_relation is None
                else (
                    "cr-611-continuous-effects",
                    "cr-115-targets",
                    *keyword_mechanics,
                )
            ),
        )


def fixed_target_characteristics_effect_template(
    text: str,
    *,
    existing_target: bool = False,
    extended: bool = False,
    maximum_keywords: int | None = None,
) -> FixedTargetCharacteristicsTemplate | None:
    """Parse one fixed target or target-pronoun characteristic instruction."""

    from ..native_rules import native

    normalized = text.strip()
    if leading := re.fullmatch(r"Until end of turn, (?P<body>.+?)\.?", normalized, re.IGNORECASE):
        normalized = leading["body"] + " until end of turn."
    match = _TARGET_CHARACTERISTICS.fullmatch(normalized)
    if match is None:
        return None
    subject = match.group("subject").casefold()
    if (subject == "it") is not existing_target:
        return None
    # The entering creature can still be a target of a source-excluding trigger.
    if not extended and native.source_excluded_base_subject(subject):
        subject = "another target creature"
    target_spec = (
        None if existing_target else direct_permanent_target_spec(subject)
    )
    if not existing_target and target_spec is None:
        return None
    controller_relation = (
        None if target_spec is None else target_spec.controller_relation
    )
    body = match.group("body")
    gets = _GETS.fullmatch(body)
    gains = _GAINS.fullmatch(body)
    if gets is not None:
        keywords = (
            _keyword_list(gets.group("keywords"), extended=extended)
            if gets.group("keywords")
            else ()
        )
        if keywords is None:
            return None
        if not extended and any(
            "x" in gets.group(field).casefold()
            for field in ("power", "toughness")
        ):
            return None
        return FixedTargetCharacteristicsTemplate(
            power=_signed_characteristic_amount(gets.group("power")),
            toughness=_signed_characteristic_amount(gets.group("toughness")),
            keywords=keywords,
            controller_relation=controller_relation,
            target_spec=target_spec,
        )
    if gains is None:
        return None
    keywords = _keyword_list(gains.group("keywords"), extended=extended, maximum=maximum_keywords)
    if keywords is None:
        return None
    return FixedTargetCharacteristicsTemplate(
        power=None,
        toughness=None,
        keywords=keywords,
        controller_relation=controller_relation,
        target_spec=target_spec,
    )


def _sentences(text: str) -> tuple[str, ...]:
    normalized = " ".join(text.strip().split())
    if any(value in normalized for value in ('"', "(", ")")):
        return ()
    clauses = tuple(
        value.strip() + "."
        for value in re.split(r"\.\s+", normalized.rstrip("."))
        if value.strip()
    )
    return clauses if 2 <= len(clauses) <= 3 else ()


def _fixed_direct_target_schema(value: Mapping[str, Any] | None) -> bool:
    try:
        DirectPermanentTargetSpec.from_target_schema(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False
    return True


@dataclass(frozen=True, slots=True)
class FixedTargetEffectSequenceTemplate:
    effects: tuple[Mapping[str, Any], ...]
    target_schema: Mapping[str, Any]
    mechanic_ids: tuple[str, ...]

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        Mapping[str, Any],
        tuple[str, ...],
    ]:
        return (
            "fixed-target-counter-characteristics-sequence-v1",
            self.effects,
            self.target_schema,
            self.mechanic_ids,
        )


@dataclass(frozen=True, slots=True)
class FixedTargetZoneObjectKeywordSequenceTemplate:
    counter_effect: Mapping[str, Any]
    target_schema: Mapping[str, Any]
    keyword: str

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return (
            self.counter_effect,
            {
                "op": "grant_zone_object_keyword",
                "card": "$target.0",
                "keyword": self.keyword,
            },
        )

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        Mapping[str, Any],
        tuple[str, ...],
    ]:
        keyword_mechanic = keyword_counter_mechanic(self.keyword)
        return (
            "fixed-target-counter-zone-object-keyword-sequence-v1",
            self.effects,
            self.target_schema,
            (
                _SEQUENCE_MECHANIC,
                "cr-115-targets",
                "cr-122-counters",
                "cr-611-continuous-effects",
                *((keyword_mechanic,) if keyword_mechanic else ()),
            ),
        )


def fixed_target_zone_object_keyword_sequence_template(
    text: str,
    *,
    card_name: str,
) -> FixedTargetZoneObjectKeywordSequenceTemplate | None:
    """Lower one counter placement followed by an indefinite keyword grant."""

    normalized = " ".join(text.strip().split())
    match = _ZONE_OBJECT_SEQUENCE.fullmatch(normalized)
    if match is None:
        return None
    keyword = " ".join(match.group("keyword").casefold().split())
    if keyword not in ZONE_OBJECT_KEYWORDS:
        return None
    counter = fixed_counter_placement_effect_template(
        match.group("counter"),
        card_name=card_name,
    )
    if (
        counter is None
        or counter.target_schema is None
        or counter.effects[0].get("card") != "$target.0"
    ):
        return None
    return FixedTargetZoneObjectKeywordSequenceTemplate(
        counter_effect=counter.effects[0],
        target_schema=counter.target_schema,
        keyword=keyword.title(),
    )


def _counter_then_keyword_clause(clause, *, effects, schema):
    from ..native_rules import native
    fixed_counter_keyword_sequence_width = native.fixed_counter_keyword_sequence_width

    if len(effects) != 1:
        return None
    width = fixed_counter_keyword_sequence_width(schema, effects[0])
    if width is None:
        return None
    grant = fixed_target_characteristics_effect_template(
        clause, existing_target=True, extended=True, maximum_keywords=width,
    )
    if (grant is None or grant.power is not None or len(grant.keywords) != width
            or any(keyword not in FIXED_CHARACTERISTIC_KEYWORDS for keyword in grant.keywords)):
        return None
    return grant


def _targeted_subtype_then_counter_sequence(
    clauses: tuple[str, ...],
) -> FixedTargetEffectSequenceTemplate | None:
    if len(clauses) != 2:
        return None
    subtype_match = re.fullmatch(
        r"(?P<subject>target .+?) becomes an? (?P<subtype>[A-Za-z][A-Za-z'-]*) in addition to its other types\.?",
        clauses[0].strip(),
        re.IGNORECASE,
    )
    if subtype_match is None:
        return None
    target = direct_permanent_target_spec(subtype_match.group("subject"))
    subtype = canonical_creature_subtype(subtype_match.group("subtype"))
    if target is None or subtype is None:
        return None
    schema = target.to_target_schema()
    if schema.get("types_any") != ["creature"] and "creature" not in schema.get("types_all", ()):
        return None
    counter = existing_target_counter_placement_effect_template(clauses[1])
    if counter is None:
        return None
    from ..zone_object_subtype_grants import targeted_creature_subtype_effect

    _tid, counter_effects, _cs, counter_mechanics = counter.compiled()
    if len(counter_effects) != 1 or counter_effects[0].get("op") != "place_counters":
        return None
    return FixedTargetEffectSequenceTemplate(
        effects=(targeted_creature_subtype_effect(subtype), counter_effects[0]),
        target_schema=schema,
        mechanic_ids=tuple(
            dict.fromkeys((
                _SEQUENCE_MECHANIC,
                "cr-115-targets",
                "cr-122-counters",
                "cr-611-continuous-effects",
                *counter_mechanics,
            ))
        ),
    )


def fixed_target_effect_sequence_template(
    text: str,
    *,
    card_name: str,
) -> FixedTargetEffectSequenceTemplate | None:
    """Lower two or three mandatory instructions sharing target index zero."""

    clauses = _sentences(text)
    if not clauses:
        return None
    subtype_counter = _targeted_subtype_then_counter_sequence(clauses)
    if subtype_counter is not None:
        return subtype_counter
    effects: list[Mapping[str, Any]] = []
    mechanic_ids: list[str] = [
        _SEQUENCE_MECHANIC,
        "cr-115-targets",
        "cr-122-counters",
        "cr-611-continuous-effects",
    ]
    target_schema: Mapping[str, Any] | None = None
    for clause in clauses:
        compiled = fixed_target_characteristics_effect_template(
            clause,
            existing_target=target_schema is not None,
        )
        if compiled is None and target_schema is None:
            compiled = fixed_counter_placement_effect_template(
                clause,
                card_name=card_name,
            )
        if compiled is None and target_schema is not None:
            compiled = existing_target_counter_placement_effect_template(clause)
        if compiled is None and len(clauses) == 2:
            compiled = _counter_then_keyword_clause(clause, effects=effects, schema=target_schema)
        if compiled is None:
            return None
        _template_id, clause_effects, clause_schema, mechanics = compiled.compiled()
        if clause_schema is not None:
            if target_schema is not None or not _fixed_direct_target_schema(
                clause_schema
            ):
                return None
            target_schema = clause_schema
        effects.extend(clause_effects)
        mechanic_ids.extend(mechanics)
    operations = {str(effect.get("op") or "") for effect in effects}
    if target_schema is None or not {
        "place_counters",
    }.issubset(operations) or not operations.intersection(
        {"modify_stats_until_end_of_turn", "grant_keyword_until_end_of_turn"}
    ):
        return None
    return FixedTargetEffectSequenceTemplate(
        effects=tuple(effects),
        target_schema=target_schema,
        mechanic_ids=tuple(dict.fromkeys(mechanic_ids)),
    )


__all__ = [
    "FIXED_SOURCE_CHARACTERISTIC_MECHANIC",
    "FIXED_SOURCE_CHARACTERISTIC_CAPABILITY",
    "FIXED_TARGET_CHARACTERISTIC_KEYWORDS",
    "FixedSourceCharacteristicsTemplate",
    "FixedTargetCharacteristicsTemplate",
    "FixedTargetEffectSequenceTemplate",
    "FixedTargetZoneObjectKeywordSequenceTemplate",
    "fixed_source_characteristics_effect_template",
    "fixed_target_characteristics_effect_template",
    "fixed_target_effect_sequence_template",
    "fixed_target_zone_object_keyword_sequence_template",
]

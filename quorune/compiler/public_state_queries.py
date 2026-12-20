from __future__ import annotations

from . import regex_working_set as re
from dataclasses import replace
from typing import Any

from ..characteristic_fragments import (
    CharacteristicQuantityScope,
    CharacteristicQuantitySpec,
)
from ..continuous_conditions import (
    FixedPublicStateConditionKind,
    FixedPublicStateConditionSpec,
)
from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from ..external_entry_state_model import PERMANENT_CARD_TYPES
from ..target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison
from ..rules.general_object_qualities import outlaw_permanent_query
from ..rules.source_references import SourceReferenceSpec
from .boolean_public_conditions import compose_public_conditions,public_condition_parts_result
from .creature_subtypes import (
    canonical_creature_subtype,
    canonical_creature_subtype_surface,
)
from .public_state_fact_queries import (
    fixed_graveyard_condition_query,
    fixed_planeswalker_condition_query,
    fixed_public_condition_query_extension,
    fixed_public_fact_condition,
)


_CONTROLLED_CREATURE_MODIFIER = re.compile(
    r"^(?P<other>Other )?"
    r"(?:(?P<qualifier>[Aa]rtifact|[Ww]hite|[Bb]lue|[Bb]lack|"
    r"[Rr]ed|[Gg]reen|[Ll]egendary|"
    r"[A-Z][A-Za-z'-]*(?: [A-Z][A-Za-z'-]*)?) )?"
    r"[Cc]reatures you control get (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+)"
    r"(?P<until> until end of turn)?\.?$"
)
_CONTROLLED_SUBTYPE_PLURAL_MODIFIER = re.compile(
    r"^(?P<other>Other )?(?P<plural>[A-Z][A-Za-z'-]*) you control get "
    r"(?P<power>[+-]\d+)/(?P<toughness>[+-]\d+)"
    r"(?P<until> until end of turn)?\.?$"
)
_STATEFUL_CREATURE_QUALIFIER = re.compile(
    r"^(?:attacking|blocking|enchanted|equipped|modified|tapped|untapped)$"
)
_STATE_QUALIFIED_BATTLEFIELD_SUBJECT = re.compile(
    r"^(?P<other>Other )?"
    r"(?P<state>Attacking|Blocking|Enchanted|Equipped|Modified|Tapped|Untapped) "
    r"(?P<subject>.+)$",
    re.IGNORECASE,
)
_CONTROLLED_CREATURE_TOKENS = re.compile(
    r"^(?P<other>Other )?Creature tokens you control$",
    re.IGNORECASE,
)
_COUNTER_QUALIFIED_CONTROLLED_CREATURES = re.compile(
    r"^Each (?P<other>other )?creature you control with a \+1/\+1 "
    r"counter on it$",
    re.IGNORECASE,
)
_CONTROLLED_MULTICOLORED_CREATURES = re.compile(
    r"^(?P<other>Other )?Multicolored creatures you control$",
    re.IGNORECASE,
)
_OPPONENT_CONTROLLED_CREATURES = re.compile(
    r"^Creatures your opponents control$",
    re.IGNORECASE,
)
_CONTROLLED_SUBTYPE_TOKENS = re.compile(
    r"^(?P<other>Other )?(?P<subtype>[A-Z][A-Za-z'-]*(?: [A-Z][A-Za-z'-]*)?) "
    r"tokens you control$"
)
_CONTROLLED_SUBJECT = re.compile(
    r"^(?P<other>Other )?"
    r"(?:(?P<quality>Artifact|Black|Blue|Colorless|Enchantment|Green|Land|Legendary|"
    r"Nontoken|Red|Token|White) )?"
    r"(?P<subject>creatures|permanents|artifacts|enchantments|lands|"
    r"planeswalkers) you control$",
    re.IGNORECASE,
)
_CONTROLLED_SUBTYPE_CREATURES = re.compile(
    r"^(?P<other>Other )?(?P<subtype>[A-Z][A-Za-z'-]*(?: [A-Z][A-Za-z'-]*)?) "
    r"creatures you control$",
    flags=re.IGNORECASE)
_CONTROLLED_PLURAL_SUBJECT = re.compile(
    r"^(?P<other>Other )?(?P<plural>[A-Z][A-Za-z'-]*) you control$",
    flags=re.IGNORECASE)
_GLOBAL_SUBJECT = re.compile(
    r"^(?P<other>Other )?(?:All )?"
    r"(?:(?P<quality>Black|Blue|Green|Red|White) )?"
    r"(?P<subject>creatures|artifacts|enchantments|lands|permanents|"
    r"planeswalkers)$",
    re.IGNORECASE,
)
_GLOBAL_SUBTYPE_CREATURES = re.compile(
    r"^(?P<other>Other )?(?:All )?"
    r"(?P<subtype>[A-Z][A-Za-z'-]*(?: [A-Z][A-Za-z'-]*)?) creatures$",
    flags=re.IGNORECASE)
_GLOBAL_PLURAL_SUBJECT = re.compile(
    r"^(?P<other>Other )?(?:All )?(?P<plural>[A-Z][A-Za-z'-]*)$",
    flags=re.IGNORECASE)
_TRAILING_REMINDER = re.compile(r"\s+\([^()]*\)\.?$")
_COLOR_SYMBOLS = {
    "black": "B",
    "blue": "U",
    "green": "G",
    "red": "R",
    "white": "W",
}
_CARD_TYPE_WORDS = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "land",
    }
)
_CONDITION_NUMBER_WORDS = {
    "no": 0,
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
_FIXED_NONCREATURE_CONDITION_SUBTYPES = frozenset(
    {"aura", "equipment", "gate", "vehicle"}
)


def _canonical_subtype_terms(
    text: str,
) -> tuple[tuple[str, ...], bool] | None:
    """Return canonical public subtype terms and whether they form a union."""

    normalized = " ".join(text.strip().split())
    union = bool(re.search(r",|\b(?:and|or)\b", normalized, re.IGNORECASE))
    raw_terms = (
        tuple(
            value.strip()
            for value in re.split(
                r"\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or)\s+",
                normalized,
                flags=re.IGNORECASE,
            )
            if value.strip()
        )
        if union
        else (normalized,)
    )
    result: list[str] = []
    for raw in raw_terms:
        term = re.sub(r"^(?:a|an)\s+", "", raw, flags=re.IGNORECASE)
        subtype = (
            canonical_creature_subtype_surface(term)
            or canonical_creature_subtype(term)
        )
        if subtype is not None:
            result.append(subtype)
            continue
        # Oracle sometimes writes two simultaneously required subtypes without
        # a conjunction, for example "Eldrazi Spawn creatures".
        simultaneous = tuple(
            canonical_creature_subtype(value)
            for value in term.split()
        )
        if union or not simultaneous or any(
            value is None for value in simultaneous
        ):
            return None
        result.extend(str(value) for value in simultaneous)
    canonical = tuple(sorted(set(result)))
    if not canonical or len(canonical) != len(result):
        return None
    return canonical, union


def _controller_relation_suffix(
    text: str,
    relation: str,
) -> tuple[str, str] | None:
    suffix = re.search(
        r" (?P<relation>you control|your opponents control)$",
        text,
        re.IGNORECASE,
    )
    if suffix is None:
        return text, relation
    parsed = (
        "source_controller"
        if suffix.group("relation").casefold() == "you control"
        else "source_opponents"
    )
    if relation not in {"any", parsed}:
        return None
    return text[: suffix.start()], parsed


def _public_query_qualifiers(
    subject: str,
) -> tuple[str, str, bool, dict[str, tuple[str, ...]], dict[str, Any]] | None:
    text = " ".join(subject.strip().split())
    prefix = re.match(
        r"^(?:(?P<each>Each) )?(?P<other>Other )?",
        text,
        re.IGNORECASE,
    )
    assert prefix is not None
    exclude_source = bool(prefix.group("other"))
    text = text[prefix.end() :]
    relation = "any"

    stripped = _controller_relation_suffix(text, relation)
    if stripped is None:
        return None
    text, relation = stripped
    total_counter = re.fullmatch(r'(?P<body>.+?) with (?:(?:a|one or more) )?counters? on (?:it|them)', text, re.I)
    if total_counter is not None:
        text = total_counter['body']
    from .keyword_templates import keyword_query_qualifier
    try:
        ability_qualifier = keyword_query_qualifier(text)
    except ValueError:
        return None
    keyword_fields: dict[str, tuple[str, ...]] = {}
    if ability_qualifier is not None:
        text, field, candidate = ability_qualifier
        keyword_fields[field] = (candidate,)

    state_fields: dict[str, Any] = {'minimum_total_counter_count': 1} if total_counter is not None else {}
    state_match = re.fullmatch(
        r"(?P<body>.+?) that are (?P<state>enchanted|equipped|modified)",
        text,
        re.IGNORECASE,
    )
    if state_match is not None:
        text = state_match.group("body")
        state_fields[state_match.group("state").casefold()] = True
    counter_match = re.fullmatch(
        r"(?P<body>.+?) with (?:a )?\+1/\+1 counters? on (?:it|them)",
        text,
        re.IGNORECASE,
    )
    if counter_match is not None:
        if state_fields:
            return None
        text = counter_match.group("body")
        state_fields.update(
            counter_name="+1/+1",
            minimum_counter_count=1,
        )
    state_prefix = re.fullmatch(
        r"(?P<state>Attacking|Blocking) (?P<body>.+)",
        text,
        re.IGNORECASE,
    )
    if state_prefix is not None:
        if state_fields:
            return None
        text = state_prefix.group("body")
        state_fields[state_prefix.group("state").casefold()] = True
    stripped = _controller_relation_suffix(text, relation)
    if stripped is None:
        return None
    text, relation = stripped
    return text, relation, exclude_source, keyword_fields, state_fields


def _negative_supertype_fields(text: str) -> dict[str, Any] | None:
    quality = {
        'nonlegendary creature':('creature', 'legendary'),
        'nonlegendary creatures':('creature', 'legendary'),
        'nonbasic land':('land', 'basic'),
        'nonbasic lands':('land', 'basic'),
    }.get(' '.join(text.casefold().split()))
    if quality is None:
        return None
    return {'types_all':(quality[0],), 'excluded_supertypes':(quality[1],)}


def _public_query_primary_fields(text: str) -> dict[str, Any] | None:
    fields: dict[str, Any] = {"zones": ("battlefield",)}
    normalized = text.casefold()
    negative_color = re.fullmatch(r'non(?P<color>white|blue|black|red|green) creatures?', normalized)
    if negative_color is not None:
        return {**fields, 'types_all': ('creature',),
            'colors_none': (_COLOR_SYMBOLS[negative_color['color']],)}

    negative = _negative_supertype_fields(normalized)
    if negative is not None:
        return {**fields, **negative}
    basic_land_types = {
        "plains": "plains",
        "islands": "island",
        "swamps": "swamp",
        "mountains": "mountain",
        "forests": "forest",
    }
    if normalized in {"creature", "creatures"}:
        fields["types_all"] = ("creature",)
    elif normalized in {"artifact", "artifacts"}:
        fields["types_all"] = ("artifact",)
    elif normalized in {"land", "lands"}:
        fields["types_all"] = ("land",)
    elif normalized in {"permanent", "permanents"}:
        pass
    elif normalized in {
        "battle",
        "battles",
        "enchantment",
        "enchantments",
        "planeswalker",
        "planeswalkers",
    }:
        fields["types_all"] = (normalized.removesuffix("s"),)
    elif normalized in basic_land_types:
        fields.update(
            types_all=("land",),
            subtypes_all=(basic_land_types[normalized],),
        )
    elif normalized == "snow permanents":
        fields["supertypes_all"] = ("snow",)
    elif normalized == "nonland permanents":
        fields["excluded_types"] = ("land",)
    elif normalized == "creature tokens":
        fields.update(types_all=("creature",), token=True)
    elif normalized == "nontoken creatures":
        fields.update(types_all=("creature",), token=False)
    elif normalized == "colorless creatures":
        fields.update(types_all=("creature",), colorless=True)
    elif normalized in {"multicolored permanent", "multicolored permanents"}:
        fields["minimum_color_count"] = 2
    elif (
        color_union := re.fullmatch(
            r"(?P<first>black|blue|green|red|white) or "
            r"(?P<second>black|blue|green|red|white) "
            r"(?P<kind>creatures?|permanents?)",
            normalized,
        )
    ) is not None:
        colors = tuple(
            sorted(
                {
                    _COLOR_SYMBOLS[color_union.group("first")],
                    _COLOR_SYMBOLS[color_union.group("second")],
                }
            )
        )
        if len(colors) != 2:
            return None
        fields["colors_any"] = colors
        if color_union.group("kind").startswith("creature"):
            fields["types_all"] = ("creature",)
    elif normalized == "nonartifact creatures":
        fields.update(
            types_all=("creature",),
            excluded_types=("artifact",),
        )
    elif (
        excluded_subtype_match := re.fullmatch(
            r"non-(?P<subtype>[A-Za-z][A-Za-z'-]*) creatures",
            text,
            re.IGNORECASE,
        )
    ) is not None:
        subtype = canonical_creature_subtype(
            excluded_subtype_match.group("subtype")
        )
        if subtype is None:
            return None
        fields.update(
            types_all=("creature",),
            excluded_subtypes=(subtype,),
        )
    elif normalized == "artifact creatures":
        fields.update(types_all=("artifact", "creature"))
    elif normalized == "enchantment creatures":
        fields.update(types_all=("creature", "enchantment"))
    elif normalized in {"outlaw", "outlaws", "outlaw creature", "outlaw creatures"}:
        outlaw = outlaw_permanent_query(
            creature_only=normalized in {"outlaw creature", "outlaw creatures"},
        )
        fields.update(
            zones=outlaw.zones, types_all=outlaw.types_all, subtypes_any=outlaw.subtypes_any,
        )
    elif normalized in {"attraction", "attractions"}:
        fields.update(
            types_all=("artifact",),
            subtypes_all=("attraction",),
        )
    elif normalized == "equipment":
        fields.update(
            types_all=("artifact",),
            subtypes_all=("equipment",),
        )
    else:
        return None
    return fields


def _public_query_characteristic_fields(
    text: str,
) -> tuple[dict[str, Any], str | None] | None:
    primary = _public_query_primary_fields(text)
    if primary is not None:
        return primary, None
    fields: dict[str, Any] = {"zones": ("battlefield",)}
    relation_override: str | None = None
    relative_subtypes = re.fullmatch(
        r"creature(?P<controlled> you control)? that['’]s "
        r"(?:a |an )?(?P<terms>.+)",
        text,
        re.IGNORECASE,
    )
    if relative_subtypes is not None:
        fields["types_all"] = ("creature",)
        subtype_material: str | None = relative_subtypes.group("terms")
        relation_override = (
            "source_controller"
            if relative_subtypes.group("controlled")
            else None
        )
    else:
        type_union = re.fullmatch(
            r"(?P<left>artifacts?|battles?|creatures?|enchantments?|"
            r"lands?|planeswalkers?) (?:and|or) "
            r"(?P<right>artifacts?|battles?|creatures?|enchantments?|"
            r"lands?|planeswalkers?)",
            text,
            re.IGNORECASE,
        )
        if type_union is not None:
            canonical_types = {
                value.casefold().removesuffix("s")
                for value in (
                    type_union.group("left"),
                    type_union.group("right"),
                )
            }
            if len(canonical_types) != 2:
                return None
            fields["types_any"] = tuple(sorted(canonical_types))
            subtype_material = None
        else:
            legendary_subtypes = re.fullmatch(
                r"Legendary (?P<terms>[A-Za-z][A-Za-z' -]+)",
                text,
                re.IGNORECASE,
            )
            if legendary_subtypes is not None:
                subtype_material = legendary_subtypes.group("terms")
                fields["supertypes_all"] = ("legendary",)
            else:
                subtype_match = re.fullmatch(
                    r"(?P<terms>.+?) creatures?",
                    text,
                    re.IGNORECASE,
                )
                if subtype_match is None:
                    subtype_match = (
                        re.fullmatch(
                            r"(?P<terms>[A-Za-z][A-Za-z' ,\-]+)",
                            text,
                            re.IGNORECASE,
                        )
                        if re.search(
                            r",|\b(?:and|or)\b",
                            text,
                            re.IGNORECASE,
                        )
                        else None
                    )
                if subtype_match is None:
                    return None
                if re.search(r"\bcreatures?$", text, re.IGNORECASE):
                    fields["types_all"] = ("creature",)
                subtype_material = subtype_match.group("terms")
    if subtype_material is not None:
        subtypes = _canonical_subtype_terms(subtype_material)
        if subtypes is None:
            return None
        values, union = subtypes
        fields["subtypes_any" if union else "subtypes_all"] = values
    return fields, relation_override


def _extended_public_battlefield_query(
    subject: str,
) -> tuple[str, ObjectQuerySpec, bool] | None:
    """Parse one conjunctive public set omitted by the legacy surface grammar."""

    qualified = _public_query_qualifiers(subject)
    if qualified is None:
        return None
    text, relation, exclude_source, keyword_fields, state_fields = qualified
    from ..basic_land_types import LAND_SUBTYPES
    land_subtype = text.casefold()
    if land_subtype not in LAND_SUBTYPES and land_subtype.endswith('s'):
        land_subtype = land_subtype[:-1]
    if land_subtype in LAND_SUBTYPES:
        return relation, ObjectQuerySpec(zones=('battlefield',),types_all=('land',),
            subtypes_all=(land_subtype,),**keyword_fields,**state_fields),exclude_source
    parsed = _public_query_characteristic_fields(text)
    if parsed is None:
        return None
    fields, relation_override = parsed
    if relation_override is not None:
        if relation not in {"any", relation_override}:
            return None
        relation = relation_override
    if state_fields:
        fields["state_predicate"] = PermanentStatePredicateSpec(**state_fields)
    if keyword_fields:
        if "creature" not in fields.get("types_all", ()):
            return None
        fields.update(keyword_fields)
    return relation, ObjectQuerySpec(**fields), exclude_source


def _state_qualified_battlefield_query(
    text: str,
) -> tuple[str, ObjectQuerySpec, bool] | None:
    match = _STATE_QUALIFIED_BATTLEFIELD_SUBJECT.fullmatch(text)
    if match is None:
        return None
    nested_text = (
        ("Other " if match.group("other") else "") + match.group("subject")
    )
    if nested_text.casefold() in {
        "tokens you control",
        "other tokens you control",
    }:
        nested = (
            "source_controller",
            ObjectQuerySpec(zones=("battlefield",), token=True),
            bool(match.group("other")),
        )
    else:
        nested = fixed_battlefield_query_subject(nested_text)
    if nested is None:
        return None
    relation, predicate, exclude_source = nested
    if predicate.state_predicate is not None:
        # The bounded grammar owns one state qualifier. Combining state or
        # counter predicates requires an explicit conjunction schema.
        return None
    state = match.group("state").casefold()
    state_fields = (
        {"tapped": state == "tapped"}
        if state in {"tapped", "untapped"}
        else {state: True}
    )
    return (
        relation,
        replace(
            predicate,
            state_predicate=PermanentStatePredicateSpec(**state_fields),
        ),
        exclude_source,
    )


def _controlled_battlefield_query(
    text: str,
) -> tuple[str, ObjectQuerySpec, bool] | None:
    fields: dict[str, Any] = {"zones": ("battlefield",)}
    exclude_source = False
    normalized = " ".join(text.casefold().split())
    subject = normalized.removeprefix("other ")
    if subject == "tokens you control":
        return "source_controller", ObjectQuerySpec(zones=("battlefield",), token=True), normalized.startswith("other ")
    if subject in {"foods you control", "treasures you control", "clues you control"}:
        subtype = subject.split()[0].removesuffix("s")
        return "source_controller", ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",), subtypes_all=(subtype,)), normalized.startswith("other ")
    if subject == "basic lands you control":
        return "source_controller", ObjectQuerySpec(zones=("battlefield",), types_all=("land",), supertypes_all=("basic",)), normalized.startswith("other ")
    if (match := _COUNTER_QUALIFIED_CONTROLLED_CREATURES.fullmatch(text)):
        exclude_source = bool(match.group("other"))
        fields.update(
            types_all=("creature",),
            state_predicate=PermanentStatePredicateSpec(
                counter_name="+1/+1",
                minimum_counter_count=1,
            ),
        )
    elif (match := _CONTROLLED_MULTICOLORED_CREATURES.fullmatch(text)):
        exclude_source = bool(match.group("other"))
        fields.update(types_all=("creature",), minimum_color_count=2)
    elif (match := _CONTROLLED_CREATURE_TOKENS.fullmatch(text)):
        exclude_source = bool(match.group("other"))
        fields.update(types_all=("creature",), token=True)
    elif (match := _CONTROLLED_SUBTYPE_TOKENS.fullmatch(text)):
        subtype = canonical_creature_subtype(match.group("subtype"))
        if subtype is None:
            return None
        exclude_source = bool(match.group("other"))
        fields.update(
            subtypes_all=(subtype,),
            token=True,
        )
    elif (match := _CONTROLLED_SUBJECT.fullmatch(text)):
        exclude_source = bool(match.group("other"))
        subject_kind = match.group("subject").casefold()
        quality = (match.group("quality") or "").casefold()
        if quality and subject_kind != "creatures" and quality not in {"nontoken", "token"}:
            return None
        if subject_kind != "permanents":
            fields["types_all"] = (subject_kind.removesuffix("s"),)
        if quality in {"artifact", "enchantment", "land"}:
            fields["types_all"] = (quality, "creature")
        elif quality in _COLOR_SYMBOLS:
            fields.update(
                types_all=("creature",),
                colors_all=(_COLOR_SYMBOLS[quality],),
            )
        elif quality == "colorless":
            fields.update(types_all=("creature",), colorless=True)
        elif quality == "legendary":
            fields.update(
                types_all=("creature",),
                supertypes_all=("legendary",),
            )
        elif quality in {"nontoken", "token"}:
            fields["token"] = quality == "token"
    else:
        return _controlled_subtype_battlefield_query(text)
    return "source_controller", ObjectQuerySpec(**fields), exclude_source


def _controlled_subtype_battlefield_query(
    text: str,
) -> tuple[str, ObjectQuerySpec, bool] | None:
    subtype: str | None
    if (match := _CONTROLLED_SUBTYPE_CREATURES.fullmatch(text)):
        subtype = canonical_creature_subtype(match.group("subtype"))
        fields: dict[str, Any] = {
            "zones": ("battlefield",),
            "types_all": ("creature",),
        }
    elif (match := _CONTROLLED_PLURAL_SUBJECT.fullmatch(text)):
        plural = match.group("plural")
        if plural.casefold() == "vehicles":
            subtype = "vehicle"
            fields = {
                "zones": ("battlefield",),
                "types_all": ("artifact",),
            }
        else:
            subtype = canonical_creature_subtype_surface(plural)
            fields = {
                "zones": ("battlefield",),
            }
    else:
        return None
    if subtype is None:
        return None
    fields["subtypes_all"] = (subtype,)
    return (
        "source_controller",
        ObjectQuerySpec(**fields),
        bool(match.group("other")),
    )


def _global_battlefield_query(
    text: str,
) -> tuple[str, ObjectQuerySpec, bool] | None:
    fields: dict[str, Any] = {"zones": ("battlefield",)}
    commander=re.fullmatch(r'(?P<other>Other )?Commander creatures you (?P<relation>own|control)',text,re.I)
    if commander is not None:
        return ('source_owner' if commander['relation'].casefold()=='own' else 'source_controller',
            ObjectQuerySpec(zones=('battlefield',),types_all=('creature',),commander=True),bool(commander['other']))
    if _OPPONENT_CONTROLLED_CREATURES.fullmatch(text):
        return (
            "source_opponents",
            ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
            False,
        )
    if (match := _GLOBAL_SUBJECT.fullmatch(text)):
        subject_kind = match.group("subject").casefold()
        quality = (match.group("quality") or "").casefold()
        if quality and subject_kind != "creatures":
            return None
        fields["types_all"] = (
            ()
            if subject_kind == "permanents"
            else (subject_kind.removesuffix("s"),)
        )
        if quality:
            fields["colors_all"] = (_COLOR_SYMBOLS[quality],)
    elif (match := _GLOBAL_SUBTYPE_CREATURES.fullmatch(text)):
        subtype = canonical_creature_subtype(match.group("subtype"))
        if subtype is None:
            return None
        fields.update(types_all=("creature",), subtypes_all=(subtype,))
    elif (match := _GLOBAL_PLURAL_SUBJECT.fullmatch(text)):
        subtype = canonical_creature_subtype_surface(match.group("plural"))
        if subtype is None:
            return None
        fields.update(subtypes_all=(subtype,))
    else:
        return None
    return "any", ObjectQuerySpec(**fields), bool(match.group("other"))


def fixed_battlefield_query_subject(
    subject: str,
) -> tuple[str, ObjectQuerySpec, bool] | None:
    """Parse one fixed public battlefield set shared by layers 6 and 7c."""

    text = subject.strip()
    from .static_recipient_qualifiers import qualified_public_query
    qualified = qualified_public_query(text, compile_base=fixed_battlefield_query_subject)
    if qualified is not None:
        return qualified
    if _STATE_QUALIFIED_BATTLEFIELD_SUBJECT.fullmatch(text):
        return _state_qualified_battlefield_query(text)
    controlled = _controlled_battlefield_query(text)
    if controlled is not None:
        return controlled
    global_query = _global_battlefield_query(text)
    if global_query is not None:
        return global_query
    return _extended_public_battlefield_query(text)


def fixed_characteristic_battlefield_query_subject(
    subject: str,
    *, allow_negative_keyword: bool = False,
) -> tuple[str, ObjectQuerySpec, bool] | None:
    """Return the one shared live query admitted by layer-6 and layer-7c owners."""

    if re.fullmatch(
        r"(?:enchanted|equipped) "
        r"(?:artifact|battle|creature|enchantment|land|permanent|planeswalker)"
        r"|fortified land",
        " ".join(subject.casefold().split()),
    ):
        # Singular attachment-relative subjects are owned by the attachment
        # reference grammar, not by a public battlefield-set query.
        return None
    from .receiver_union_queries import fixed_receiver_union_subject
    parsed = fixed_receiver_union_subject(subject) or fixed_battlefield_query_subject(subject)
    if parsed is None:
        return None
    _relation, predicate, _exclude_source = parsed
    if (
        predicate.zones != ("battlefield",)
        or predicate.tapped is not None
        or predicate.include_phased_out
        or predicate.known_to_actor is not None
        or (predicate.keywords_none and not allow_negative_keyword)
    ):
        return None
    return parsed


def controlled_creature_fixed_modifier(
    oracle_line: str,
    *,
    until_end_of_turn: bool,
) -> tuple[ObjectQuerySpec, int, int, bool] | None:
    """Parse one closed fixed modifier over controlled creatures."""

    match = _CONTROLLED_CREATURE_MODIFIER.fullmatch(oracle_line.strip())
    subtype_plural = False
    if match is None:
        match = _CONTROLLED_SUBTYPE_PLURAL_MODIFIER.fullmatch(
            oracle_line.strip()
        )
        subtype_plural = match is not None
    if match is None or bool(match.group("until")) is not until_end_of_turn:
        return None
    qualifier = (
        canonical_creature_subtype_surface(match.group("plural"))
        if subtype_plural
        else (match.group("qualifier") or "").casefold()
    )
    if subtype_plural and qualifier is None:
        return None
    fields: dict[str, Any] = {
        "zones": ("battlefield",),
        "types_all": ("creature",),
    }
    if qualifier == "artifact":
        fields["types_all"] = ("artifact", "creature")
    elif qualifier == "legendary":
        fields["supertypes_all"] = ("legendary",)
    elif qualifier in _COLOR_SYMBOLS:
        fields["colors_all"] = (_COLOR_SYMBOLS[qualifier],)
    elif qualifier:
        subtype = canonical_creature_subtype(qualifier)
        if subtype is None or _STATEFUL_CREATURE_QUALIFIER.fullmatch(qualifier):
            return None
        fields["subtypes_all"] = (subtype,)
    return (
        ObjectQuerySpec(**fields),
        int(match.group("power")),
        int(match.group("toughness")),
        bool(match.group("other")),
    )


def fixed_power_toughness_battlefield_query(
    subject: str,
    oracle_line: str,
) -> tuple[str, ObjectQuerySpec, bool] | None:
    """Apply the closed layer-7c subject policy before parsing its query."""

    del oracle_line
    if " ".join(subject.casefold().split()) == "face-down creatures you control":
        return "source_controller", ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",),
            state_predicate=PermanentStatePredicateSpec(face_down=True),
        ), False
    parsed = fixed_characteristic_battlefield_query_subject(subject, allow_negative_keyword=True)
    if parsed is None or not (
        "creature" in parsed[1].types_all
        or (not parsed[1].types_all and (parsed[1].subtypes_all or parsed[1].subtypes_any))
        or (parsed[1].any_of and all(
            'creature' in part.types_all or (not part.types_all and part.subtypes_all
                and all(canonical_creature_subtype(value) == value for value in part.subtypes_all))
            for part in parsed[1].any_of))
    ):
        return None
    return parsed


def _self_subject_pattern(source_name: str) -> str:
    source = SourceReferenceSpec(source_name).regex_pattern
    return rf"(?:This creature|This permanent|This token|{source})"


def _condition_source_subject_pattern(source_name: str) -> str:
    source = SourceReferenceSpec(source_name).regex_pattern
    return (
        rf"(?:it|This artifact|This battle|This creature|This enchantment|"
        rf"This Equipment|This land|This permanent|This planeswalker|"
        rf"This token|This Vehicle|{source})"
    )


def _fixed_condition_amount(value: str) -> int | None:
    normalized = value.strip().casefold()
    if normalized.isdigit():
        return int(normalized)
    return _CONDITION_NUMBER_WORDS.get(normalized)


def _fixed_condition_object_query(subject: str, quality: str) -> ObjectQuerySpec | None:
    from .public_condition_surfaces import fixed_condition_object_query
    return fixed_condition_object_query(subject, quality, card_type_words=_CARD_TYPE_WORDS,
        color_symbols=_COLOR_SYMBOLS, noncreature_subtypes=_FIXED_NONCREATURE_CONDITION_SUBTYPES)


def _query_count_condition(
    *,
    kind: FixedPublicStateConditionKind,
    amount: int,
    scope: CharacteristicQuantityScope,
    query: ObjectQuerySpec,
    exclude_source: bool = False,
) -> FixedPublicStateConditionSpec:
    return FixedPublicStateConditionSpec(
        kind,
        amount=amount,
        quantity=CharacteristicQuantitySpec(
            scope=scope,
            query=query,
            exclude_source=exclude_source,
            schema_version=2 if query.zones==('graveyard',) and query.token is False else 1,
        ),
        schema_version=2,
    )


def _controller_condition_query(subject: str) -> tuple[ObjectQuerySpec, bool] | None:
    material = " ".join(subject.strip().split())
    from .public_condition_surfaces import fixed_condition_subject_extension
    extension = fixed_condition_subject_extension(material, noncreature_subtypes=_FIXED_NONCREATURE_CONDITION_SUBTYPES)
    if extension is not None:
        return extension
    parsed = fixed_characteristic_battlefield_query_subject(
        f"{material} you control"
    )
    if parsed is not None and parsed[0] == "source_controller":
        query = parsed[1]
        if query.keywords_all or query.keywords_none:
            return None
        # CR 109.2: a bare creature subtype includes noncreature Kindred
        # permanents. Only an explicit creature noun supplies that type gate.
        if (
            query.types_all == ("creature",)
            and (query.subtypes_all or query.subtypes_any)
            and not re.search(r"\bcreatures?\b", material, re.IGNORECASE)
        ):
            query = replace(query, types_all=())
        return query, parsed[2]
    query = fixed_planeswalker_condition_query(material)
    if query is not None:
        return (query, False) if query is not None else None
    legacy = re.fullmatch(
        r"(?P<quality>black|blue|green|red|white) "
        r"(?P<subject>artifacts?|creatures?|enchantments?|lands?|permanents?)"
        r"|(?P<equipment>Equipment)",
        material,
        re.IGNORECASE,
    )
    if legacy is None:
        query = _fixed_condition_object_query("permanent", material)
        return (query, False) if query is not None else None
    query = (
        _fixed_condition_object_query("artifact", "equipment")
        if legacy.group("equipment")
        else _fixed_condition_object_query(
            legacy.group("subject").casefold().removesuffix("s"),
            legacy.group("quality"),
        )
    )
    return (query, False) if query is not None else None


def _controller_query_count_condition(
    normalized: str,
) -> FixedPublicStateConditionSpec | None:
    match = re.fullmatch(
        r"you control (?:(?P<at_least>at least) )?"
        r"(?P<count>another|a|an|one|two|three|four|five|six|seven|eight|"
        r"nine|ten|[0-9]+)(?P<minimum> or more)? "
        r"(?P<other>other )?(?P<subject>.+)",
        normalized,
        re.IGNORECASE,
    )
    if match is None:
        return None
    count_text = match.group("count").casefold()
    amount = 1 if count_text == "another" else _fixed_condition_amount(count_text)
    if amount is None or amount <= 0:
        return None
    if (
        count_text not in {"a", "an", "another"}
        and not match.group("minimum")
        and not match.group("at_least")
    ):
        return None
    subject = (
        ("Other " if count_text == "another" or match.group("other") else "")
        + match.group("subject")
    )
    parsed = _controller_condition_query(subject)
    if parsed is None:
        return None
    query, exclude_source = parsed
    if query.keywords_all or query.keywords_none:
        # Dynamic set counts stop at the cycle-safe layer-5 boundary.
        return None
    return _query_count_condition(
        kind=FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST,
        amount=amount,
        scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
        query=query,
        exclude_source=exclude_source,
    )


def _opponent_query_existence_condition(
    normalized: str,
) -> FixedPublicStateConditionSpec | None:
    match = re.fullmatch(
        r"an opponent controls (?:a|an) (?P<subject>.+)",
        normalized,
        re.IGNORECASE,
    )
    if match is None:
        return None
    parsed = _controller_condition_query(match.group("subject"))
    if parsed is None or parsed[1]:
        return None
    return _query_count_condition(
        kind=FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST,
        amount=1,
        scope=CharacteristicQuantityScope.OPPONENT_ZONES,
        query=parsed[0],
    )


_SINGULAR_ABSENCE_SUBJECTS = frozenset({
    "artifact", "blood", "clue", "creature", "enchantment", "food", "land", "planeswalker", "treasure",
})


def _absence_query_count_condition(
    normalized: str,
) -> FixedPublicStateConditionSpec | None:
    controlled = re.fullmatch(r"you control no (?P<subject>.+)", normalized)
    negated = re.fullmatch(
        r"you don['’]t control (?:a|an) (?P<subject>.+)",
        normalized,
        re.IGNORECASE,
    )
    opponents = re.fullmatch(
        r"(?:your opponents control no|no opponent controls (?:a|an)?) "
        r"(?P<subject>.+)",
        normalized,
    )
    match = controlled or negated or opponents
    if match is None:
        return None
    subject = match.group("subject")
    if negated is not None:
        parsed_negated = _controller_condition_query(subject)
        if parsed_negated is not None:
            if parsed_negated[1]:
                return None
            query = parsed_negated[0]
        else:
            subject_lower = subject.casefold()
            if subject_lower not in {"blood", "clue", "food", "treasure"}:
                return None
            query = ObjectQuerySpec(
                zones=("battlefield",),
                types_all=("artifact",),
                subtypes_all=(subject_lower,),
            )
    else:
        parsed = fixed_characteristic_battlefield_query_subject(
            f"{subject} you control"
        )
        if parsed is None or parsed[0] != "source_controller" or parsed[2]:
            return None
        query = parsed[1]
    if query.keywords_all or query.keywords_none:
        return None
    return _query_count_condition(
        kind=FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST,
        amount=0,
        scope=(
            CharacteristicQuantityScope.CONTROLLER_ZONE
            if (controlled is not None or negated is not None)
            else CharacteristicQuantityScope.OPPONENT_ZONES
        ),
        query=query,
    )


def _graveyard_query_count_condition(
    normalized: str,
) -> FixedPublicStateConditionSpec | None:
    presence = re.fullmatch(
        r"there (?:is|are|'s) (?:a|an) (?P<quality>[A-Za-z][A-Za-z'/-]*) "
        r"card in your graveyard",
        normalized,
        re.IGNORECASE,
    )
    typed_count = re.fullmatch(
        r"(?:there are|you have) (?P<count>two|three|four|five|six|seven|eight|nine|ten|"
        r"[0-9]+) or more (?P<quality>[A-Za-z][A-Za-z'/-]* |"
        r"instant and/or sorcery )?cards in "
        r"your graveyard",
        normalized,
        re.IGNORECASE,
    )
    if presence is None and typed_count is None:
        return None
    amount = (
        1
        if presence is not None
        else _fixed_condition_amount(typed_count.group("count"))
    )
    if amount is None or amount <= 0:
        return None
    quality = ((presence or typed_count).group("quality") or "").strip().casefold()
    fields: dict[str, Any] = {"zones": ("graveyard",), "token": False}
    if quality == "instant and/or sorcery":
        fields["types_any"] = ("instant", "sorcery")
    elif quality == 'permanent':
        fields['types_any'] = tuple(sorted(PERMANENT_CARD_TYPES))
    elif quality in _CARD_TYPE_WORDS:
        fields["types_all"] = (quality,)
    elif quality:
        fields["subtypes_all"] = (quality,)
    return _query_count_condition(
        kind=FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST,
        amount=amount,
        scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
        query=ObjectQuerySpec(**fields),
    )


def _fixed_public_query_count_condition(
    text: str,
) -> FixedPublicStateConditionSpec | None:
    normalized = " ".join(text.strip().rstrip(".").split())
    distinct_land_names = re.fullmatch(
        r"you control (?P<count>[a-z]+|[1-9][0-9]*) or more lands with different names",
        normalized, re.IGNORECASE,
    )
    if distinct_land_names is not None:
        amount = _fixed_condition_amount(distinct_land_names["count"])
        if amount is None or amount < 2:
            return None
        from ..rules.distinct_land_entry import controlled_distinct_lands_at_least

        return controlled_distinct_lands_at_least(amount)
    from ..native_rules import native

    if native.native_controls_attacking_modified_creature(normalized):
        return _query_count_condition(
            kind=FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST,
            amount=1,
            scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
            query=ObjectQuerySpec(
                zones=("battlefield",), types_all=("creature",),
                state_predicate=PermanentStatePredicateSpec(attacking=True, modified=True),
            ),
        )
    extension = (
        fixed_graveyard_condition_query(normalized)
        or fixed_public_condition_query_extension(normalized)
    )
    if extension is not None:
        return extension
    global_count = re.fullmatch(
        r"there(?: is| are|'s) (?:(?P<another>another)|"
        r"(?P<count>a|an|one|two|three|four|five|six|seven|eight|nine|ten|"
        r"[0-9]+)(?: or more)?) (?P<subject>[A-Za-z][A-Za-z' -]+) "
        r"on the battlefield",
        normalized,
        re.IGNORECASE,
    )
    global_presence = re.fullmatch(
        r"(?P<article>a|an) (?P<subject>[A-Za-z][A-Za-z' -]+) is on "
        r"the battlefield",
        normalized,
        re.IGNORECASE,
    )
    if global_presence is not None:
        query = _fixed_condition_object_query(
            "permanent",
            f"{global_presence.group('article')} "
            f"{global_presence.group('subject')}",
        )
        if query is not None:
            return _query_count_condition(
                kind=FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST,
                amount=1,
                scope=CharacteristicQuantityScope.ALL_ZONES,
                query=query,
            )
    if global_count is not None:
        raw_count = global_count.group("count") or "one"
        amount = _fixed_condition_amount(raw_count)
        subject = " ".join(global_count.group("subject").casefold().split())
        basic_subtypes = {
            "plains": "plains",
            "island": "island",
            "islands": "island",
            "swamp": "swamp",
            "swamps": "swamp",
            "mountain": "mountain",
            "mountains": "mountain",
            "forest": "forest",
            "forests": "forest",
        }
        if subject in basic_subtypes:
            query = ObjectQuerySpec(
                zones=("battlefield",),
                types_all=("land",),
                subtypes_all=(basic_subtypes[subject],),
            )
        else:
            singular = subject.removesuffix("s")
            query = _fixed_condition_object_query("permanent", singular)
        if amount is not None and amount > 0 and query is not None:
            return _query_count_condition(
                kind=FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST,
                amount=amount,
                scope=CharacteristicQuantityScope.ALL_ZONES,
                query=query,
                exclude_source=global_count.group("another") is not None,
            )
    opponent_graveyard = re.fullmatch(
        r"an opponent has (?P<count>one|two|three|four|five|six|seven|"
        r"eight|nine|ten|[0-9]+) or more cards in their graveyard",
        normalized,
        re.IGNORECASE,
    )
    if opponent_graveyard is not None:
        amount = _fixed_condition_amount(opponent_graveyard.group("count"))
        assert amount is not None and amount > 0
        return _query_count_condition(
            kind=FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST,
            amount=amount,
            scope=CharacteristicQuantityScope.OPPONENT_ZONES,
            query=ObjectQuerySpec(zones=("graveyard",),token=False),
        )
    for compiler in (
        _controller_query_count_condition,
        _opponent_query_existence_condition,
        _absence_query_count_condition,
        _graveyard_query_count_condition,
    ):
        condition = compiler(normalized)
        if condition is not None:
            return condition
    return None


def _fixed_hand_or_turn_event_condition(
    normalized: str,
) -> FixedPublicStateConditionSpec | None:
    hand = re.fullmatch(
        r"you have (?P<count>two|three|four|five|six|seven|eight|nine|ten|"
        r"[0-9]+) or more cards in hand",
        normalized,
        re.IGNORECASE,
    )
    draw_more_than_one = re.fullmatch(
        r"you['’]ve drawn more than (?:one|1) card this turn", normalized, re.IGNORECASE,
    )
    if draw_more_than_one is not None:
        return FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.CONTROLLER_DRAW_COUNT_AT_LEAST, amount=2,
        )
    draw = re.fullmatch(
        r"you['’]ve drawn (?P<count>two|three|four|five|six|seven|eight|"
        r"nine|ten|[0-9]+) or more cards this turn",
        normalized,
        re.IGNORECASE,
    )
    cast = re.fullmatch(
        r"you['’]ve cast (?P<count>a|an|one|two|three|four|five|six|seven|"
        r"eight|nine|ten|[0-9]+)(?: or more)? "
        r"(?P<quality>noncreature |instant or sorcery )?spells? this turn",
        normalized,
        re.IGNORECASE,
    )
    match = hand or draw or cast
    if match is None:
        return None
    amount = _fixed_condition_amount(match.group("count"))
    if amount is None or amount <= 0:
        return None
    if hand is not None:
        kind = FixedPublicStateConditionKind.CONTROLLER_HAND_COUNT_AT_LEAST
    elif draw is not None:
        kind = FixedPublicStateConditionKind.CONTROLLER_DRAW_COUNT_AT_LEAST
    else:
        quality = (cast.group("quality") or "").casefold()
        kind = {
            "": FixedPublicStateConditionKind.CONTROLLER_SPELL_CAST_COUNT_AT_LEAST,
            "noncreature ": (
                FixedPublicStateConditionKind
                .CONTROLLER_NONCREATURE_SPELL_CAST_COUNT_AT_LEAST
            ),
            "instant or sorcery ": (
                FixedPublicStateConditionKind
                .CONTROLLER_INSTANT_SORCERY_CAST_COUNT_AT_LEAST
            ),
        }[quality]
    return FixedPublicStateConditionSpec(kind, amount=amount)


def _fixed_player_status_condition(
    normalized: str,
) -> FixedPublicStateConditionSpec | None:
    from .player_status_conditions import fixed_player_status_condition
    return fixed_player_status_condition(normalized)


def _legacy_public_state_condition(
    normalized: str,
) -> FixedPublicStateConditionSpec | None:
    lower = normalized.casefold()
    if lower in {"your turn", "it's your turn"}:
        return FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.CONTROLLER_TURN
        )
    if lower == "turns other than yours":
        return FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.OTHER_TURN
        )
    extended = _fixed_hand_or_turn_event_condition(normalized)
    if extended is not None:
        return extended
    player_status = _fixed_player_status_condition(normalized)
    if player_status is not None:
        return player_status
    if lower == "there are seven or more cards in your graveyard":
        return _graveyard_query_count_condition(normalized)
    any_empty_hand = re.fullmatch(
        r"a player has (?:(?P<count>no|[0-9]+) cards? in hand|(?P<bound>one) or fewer cards in hand)",
        lower,
    )
    if any_empty_hand is not None:
        amount = _fixed_condition_amount(any_empty_hand["count"] or any_empty_hand["bound"])
        assert amount is not None
        return FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.ANY_PLAYER_HAND_COUNT_AT_MOST,
            amount=amount,
        )
    hand = re.fullmatch(
        r"you have (?P<count>no|one|[0-9]+) "
        r"(?:cards? in hand|or fewer cards in hand)",
        lower,
    )
    if hand is not None:
        amount = _fixed_condition_amount(hand.group("count"))
        assert amount is not None
        return FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.CONTROLLER_HAND_COUNT_AT_MOST,
            amount=amount,
        )
    life = re.fullmatch(
        r"you have (?P<amount>[0-9]+) or (?P<bound>more|less) life",
        lower,
    )
    if life is not None:
        return FixedPublicStateConditionSpec(
            (
                FixedPublicStateConditionKind.CONTROLLER_LIFE_AT_LEAST
                if life.group("bound") == "more"
                else FixedPublicStateConditionKind.CONTROLLER_LIFE_AT_MOST
            ),
            amount=int(life.group("amount")),
        )
    if lower == "you have more life than an opponent":
        return FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.CONTROLLER_MORE_LIFE_THAN_OPPONENT,
        )
    opponent_life = re.fullmatch(
        r"an opponent has (?P<amount>[0-9]+) or less life",
        lower,
    )
    if opponent_life is None:
        return None
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.OPPONENT_LIFE_AT_MOST,
        amount=int(opponent_life.group("amount")),
    )


def _object_public_state_condition(normalized: str, *, source_name: str):
    from .public_object_conditions import object_public_state_condition
    return object_public_state_condition(normalized,
        source_pattern=_condition_source_subject_pattern(source_name),
        compile_object_query=_fixed_condition_object_query,
        compile_count_condition=_fixed_public_query_count_condition)


def _source_history_public_state_condition(
    normalized: str,
    *,
    source_name: str,
) -> FixedPublicStateConditionSpec | None:
    subject = _condition_source_subject_pattern(source_name)
    if re.fullmatch(
        rf"{subject} entered this turn",
        normalized,
        re.IGNORECASE,
    ) is not None:
        return FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.SOURCE_ENTERED_THIS_TURN
        )
    no_counter = re.fullmatch(
        rf"{subject} has no (?P<counter>[A-Za-z0-9+/-]+) counters? on it",
        normalized,
        re.IGNORECASE,
    ) or re.fullmatch(
        r"there (?:is|are) no (?P<counter>[A-Za-z0-9+/-]+) counters? on "
        r"this (?:artifact|battle|creature|enchantment|equipment|land|"
        r"permanent|planeswalker|token|vehicle)",
        normalized,
        re.IGNORECASE,
    )
    if no_counter is not None:
        return FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.SOURCE_COUNTER_AT_MOST,
            amount=0,
            counter_name=no_counter.group("counter"),
        )
    direct_counter = re.fullmatch(
        rf"{subject} has (?P<count>a|an|one|two|three|four|five|six|"
        r"seven|eight|nine|ten|[0-9]+)(?: or more)? "
        r"(?P<counter>(?!more\b)[A-Za-z0-9+/-]+) counters? on it",
        normalized,
        re.IGNORECASE,
    )
    inverse_counter = re.fullmatch(
        r"there (?:is|are) (?P<count>a|an|one|two|three|four|five|six|"
        r"seven|eight|nine|ten|[0-9]+)(?: or more)? "
        r"(?P<counter>(?!more\b)[A-Za-z0-9+/-]+) counters? on "
        r"this (?:artifact|battle|creature|enchantment|equipment|land|"
        r"permanent|planeswalker|token|vehicle)",
        normalized,
        re.IGNORECASE,
    )
    counter = direct_counter or inverse_counter
    if counter is None:
        total_counter = re.fullmatch(
            rf"{subject} has (?P<count>a|an|one|two|three|four|five|six|"
            r"seven|eight|nine|ten|[0-9]+)(?: or more)? counters? on it",
            normalized,
            re.IGNORECASE,
        )
        if total_counter is None:
            return None
        amount = _fixed_condition_amount(total_counter.group("count"))
        if amount is None or amount <= 0:
            return None
        return FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.SOURCE_TOTAL_COUNTERS_AT_LEAST,
            amount=amount,
        )
    amount = _fixed_condition_amount(counter.group("count"))
    if amount is None or amount <= 0:
        return None
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST,
        amount=amount,
        counter_name=counter.group("counter"),
    )


def _fixed_public_state_condition(
    text: str,
    *,
    source_name: str,
) -> FixedPublicStateConditionSpec | None:
    from .public_condition_surfaces import normalize_public_condition_surface
    normalized = normalize_public_condition_surface(text.strip().rstrip("."))
    from .public_zone_conditions import public_zone_condition
    zone_condition = public_zone_condition(normalized)
    if zone_condition is not None:
        return zone_condition
    from .conditional_recipient_conditions import conditional_recipient_condition
    recipient_condition = conditional_recipient_condition(normalized)
    if recipient_condition is not None:
        return recipient_condition
    if normalized.casefold() in {"it's your turn","it’s your turn"}:
        normalized='your turn'
    if normalized.casefold().replace("’", "'") == "you don't control a ring-bearer":
        from ..continuous_conditions import FixedPublicStateFact

        return FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST,
            amount=1,
            schema_version=4,
            fact=FixedPublicStateFact.CONTROLLER_LACKS_RING_BEARER,
        )
    total = re.fullmatch(r'there are (?P<amount>one|two|three|four|five|six|seven|eight|nine|ten|[0-9]+) or more counters among creatures you control', normalized, re.I)
    if total is not None:
        from ..characteristic_fragments import CharacteristicQuantityReduction
        amount = _fixed_condition_amount(total['amount'])
        if amount is None or amount <= 0:
            return None
        return FixedPublicStateConditionSpec(FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST,
            amount=amount, schema_version=2, quantity=CharacteristicQuantitySpec(
                scope=CharacteristicQuantityScope.CONTROLLER_ZONE, schema_version=2,
                query=ObjectQuerySpec(zones=('battlefield',), types_all=('creature',)),
                reduction=CharacteristicQuantityReduction.TOTAL_COUNTERS))
    lore_total = re.fullmatch(
        r"there are (?P<amount>one|two|three|four|five|six|seven|eight|nine|ten|[0-9]+)"
        r" or more lore counters among Sagas you control", normalized, re.I,
    )
    if lore_total is not None:
        from ..characteristic_fragments import CharacteristicQuantityReduction
        amount = _fixed_condition_amount(lore_total["amount"])
        if amount is None or amount <= 0:
            return None
        return FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST, amount=amount, schema_version=2,
            quantity=CharacteristicQuantitySpec(
                scope=CharacteristicQuantityScope.CONTROLLER_ZONE, schema_version=2,
                query=ObjectQuerySpec(zones=("battlefield",), subtypes_any=("saga",)),
                counter_name="lore", reduction=CharacteristicQuantityReduction.NAMED_COUNTER_TOTAL,
            ),
        )
    if re.fullmatch(rf"{_condition_source_subject_pattern(source_name)} has (?:a|one or more) counters? on it", normalized, re.I):
        return FixedPublicStateConditionSpec(FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY,
            schema_version=2, predicate=ObjectQuerySpec(zones=('battlefield',),
                state_predicate=PermanentStatePredicateSpec(minimum_total_counter_count=1)))
    numeric = re.fullmatch(r'you control (?P<other>another|a) creature with (?P<stat>power|toughness) (?P<amount>[0-9]+) or (?P<bound>greater|less)', normalized, re.I)
    if numeric is not None:
        return FixedPublicStateConditionSpec(FixedPublicStateConditionKind.CONTROLLER_CREATURE_NUMERIC_EXISTS,
            predicate=ObjectQuerySpec(zones=('battlefield',), types_all=('creature',),
                exclude_ref='$source.zone_object' if numeric['other'].casefold() == 'another' else None,
                numeric_characteristic=TargetNumericCharacteristicSpec(TargetNumericCharacteristic(numeric['stat'].casefold()),
                    TargetNumericComparison.AT_LEAST if numeric['bound'].casefold() == 'greater' else TargetNumericComparison.AT_MOST,
                    int(numeric['amount']))), schema_version=5)
    legacy = _legacy_public_state_condition(normalized)
    if legacy is not None:
        return legacy
    public_fact = fixed_public_fact_condition(
        normalized,
        source_name=source_name, source_pattern=_condition_source_subject_pattern(source_name),
    )
    if public_fact is not None:
        return public_fact
    public_object = _object_public_state_condition(
        normalized,
        source_name=source_name,
    )
    if public_object is not None:
        return public_object
    return _source_history_public_state_condition(
        normalized,
        source_name=source_name,
    )


def fixed_public_state_condition(
    text: str,
    *,
    source_name: str,
) -> FixedPublicStateConditionSpec | None:
    """Parse one closed condition without coupling it to a result body."""

    def compile_atomic(term):
        from .static_recipient_qualifiers import negative_source_combat_condition
        negative = negative_source_combat_condition(term, source_name=source_name)
        if negative is not None:
            return negative
        from .player_maximum_templates import player_maximum_condition,opponent_more_metric_condition
        maximum=player_maximum_condition(term) or opponent_more_metric_condition(term)
        if maximum is not None:return maximum
        atomic=_fixed_public_state_condition(term,source_name=source_name)
        if atomic is not None:return atomic
        if term.casefold().startswith('you control no other '):
            other = _fixed_public_state_condition(
                re.sub('no other ', 'no ', term, count=1, flags=re.I), source_name=source_name,
            )
            if other is not None and other.quantity is not None:
                return replace(other, quantity=replace(other.quantity, exclude_source=True))
        from .public_characteristic_aggregates import public_creature_power_threshold
        from .public_history_conditions import fixed_public_history_condition
        return public_creature_power_threshold(term) or fixed_public_history_condition(
            term, source_pattern=_condition_source_subject_pattern(source_name),
        )
    atomic=compile_atomic(text)
    return atomic if atomic is not None else compose_public_conditions(text,
        compile_atomic=compile_atomic,
        source_pattern=_condition_source_subject_pattern(source_name))


def _explicit_condition_subject(condition: str, body: str) -> str:
    contraction = re.fullmatch(
        r"it['’]s (?P<quality>.+)",
        condition.strip(),
        re.IGNORECASE,
    )
    attached = re.match(
        r"(?P<subject>Enchanted (?:creature|land|permanent)|"
        r"Equipped creature)\b",
        body.strip(),
        re.IGNORECASE,
    )
    if contraction is None or attached is None:
        return condition
    return f"{attached.group('subject')} is {contraction.group('quality')}"


def fixed_public_state_parts(
    oracle_line: str,
    *,
    source_name: str,
) -> tuple[FixedPublicStateConditionSpec, str] | None:
    text = _TRAILING_REMINDER.sub("", oracle_line.strip()).strip()
    from .player_status_conditions import max_speed_condition_parts
    max_speed=max_speed_condition_parts(text)
    if max_speed is not None:return max_speed
    ability_word = re.fullmatch(
        r"[A-Z][A-Za-z' ]{0,80} — (?P<body>.+)",
        text,
    )
    if ability_word is not None:
        text = ability_word.group("body").strip()
    during = re.fullmatch(
        r"During (?P<condition>your turn|turns other than yours), "
        r"(?P<body>.+)",
        text,
        re.IGNORECASE,
    )
    if during is None:
        during = re.fullmatch(
            r"(?P<body>This creature has [^.]+) during (?P<condition>your turn)\.?",
            text, re.IGNORECASE,
        )
    if during is not None:
        condition = fixed_public_state_condition(
            _explicit_condition_subject(
                during.group("condition"),
                during.group("body"),
            ),
            source_name=source_name,
        )
        return public_condition_parts_result(condition,during.group('body'))
    prefix = re.fullmatch(
        r"As long as (?P<condition>.+?), (?P<body>.+)",
        text,
        re.IGNORECASE,
    )
    if prefix is not None:
        condition = fixed_public_state_condition(
            _explicit_condition_subject(
                prefix.group("condition"),
                prefix.group("body"),
            ),
            source_name=source_name,
        )
        return public_condition_parts_result(condition,prefix.group('body'))
    marker = text.casefold().rfind(" as long as ")
    if marker <= 0:
        return None
    body = text[:marker]
    condition = fixed_public_state_condition(
        _explicit_condition_subject(
            text[marker + len(" as long as ") :],
            body,
        ),
        source_name=source_name,
    )
    return public_condition_parts_result(condition,body)


__all__ = [
    "controlled_creature_fixed_modifier",
    "fixed_battlefield_query_subject",
    "fixed_characteristic_battlefield_query_subject",
    "fixed_power_toughness_battlefield_query",
    "fixed_public_state_parts",
    "fixed_public_state_condition",
]

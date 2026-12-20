from __future__ import annotations

"""Typed structural helpers for independently owned direct-target grammars."""

from dataclasses import dataclass, replace
from . import regex_working_set as re
from typing import Any, Mapping, Sequence

from ..rules.general_object_qualities import CurrentQuality, outlaw_permanent_query
from ..object_predicate import (
    ObjectQueryError,
    PermanentStatePredicateSpec,
)
from ..target_history import (
    TargetDamageHistoryKind,
    TargetDamageHistorySpec,
)
from ..target_numeric import (
    TargetNumericCharacteristic,
    TargetNumericCharacteristicSpec,
    TargetNumericComparison,
)
from .creature_subtypes import canonical_creature_subtype
from ..target_forms import TargetCharacteristicForm, EVENT_PLAYER_TARGET_REFERENCES
from ..type_subtype_vocabulary import PLANESWALKER_SUBTYPES
from .mixed_target_forms import (
    FLYING_CREATURE_ALTERNATIVES, canonicalize_mixed_direct_forms,
    mixed_permanent_target_fields, mixed_target_form_slug,
)
from .effect_template_result import EffectTemplate


CompiledDirectTarget = tuple[
    str,
    tuple[Mapping[str, Any], ...],
    Mapping[str, Any],
    tuple[str, ...],
]


_DIRECT_TYPE_ANY_VALUES = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "land",
        "planeswalker",
    }
)
DIRECT_NONCREATURE_SUBTYPES = frozenset('''
attraction blood bobblehead book clue contraption equipment food fortification
gold incubator infinity junk lander map mutagen powerstone spacecraft stone
treasure vehicle vibranium aura background cartouche case class curse plan
role room rune saga shard shrine cave desert forest gate island lair locus
mine mountain plains planet power-plant sphere swamp tower town urza's
'''.split())
DIRECT_PERMANENT_TYPES = _DIRECT_TYPE_ANY_VALUES | {"permanent"}
_DIRECT_SUPERTYPES = frozenset({"basic", "legendary", "snow"})
_DIRECT_KEYWORDS = frozenset(
    {"defender", "flying", "haste", "horsemanship", "islandwalk", "shadow"}
)
_DIRECT_KEYWORD_SUBJECT = re.compile(
    r"(?P<body>.+) (?P<relation>with|without) "
    rf"(?P<keyword>{'|'.join(sorted(_DIRECT_KEYWORDS))})"
)
_DIRECT_COLORS = frozenset({"W", "U", "B", "R", "G"})
_DIRECT_COLOR_WORDS = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}
_DIRECT_COMBAT_STATES = frozenset(
    {
        "attacking",
        "blocking",
        "attacking_or_blocking",
        "attacking_actor",
        "attacking_actor_or_planeswalker",
        "blocking_or_blocked_by_source",
        "blocking_or_tapped",
        "nonattacking",
        "attacking_alone",
        "attacking_actor_alone",
        "blocking_alone",
        "blocked_attacking",
        "unblocked_attacking",
        "blocking_source",
        "blocked_by_source",
    }
)


def _canonical_terms(
    values: Sequence[str],
    *,
    field: str,
) -> tuple[str, ...]:
    normalized = tuple(
        sorted(value.casefold() for value in _closed_values(values, field=field))
    )
    if len(set(normalized)) != len(normalized):
        raise ValueError(f"Direct-target {field} values must be unique")
    return normalized


def _canonical_colors(
    values: Sequence[str],
    *,
    field: str,
) -> tuple[str, ...]:
    normalized = tuple(
        sorted(value.upper() for value in _closed_values(values, field=field))
    )
    if len(set(normalized)) != len(normalized) or not set(
        normalized
    ).issubset(_DIRECT_COLORS):
        raise ValueError(f"Direct-target {field} values are unsupported")
    return normalized


def _validate_mana_value_predicate(
    spec: "DirectPermanentTargetSpec",
) -> None:
    values = (
        spec.mana_value_min,
        spec.mana_value_max,
        spec.mana_value_equal,
    )
    if sum(value is not None for value in values) > 1 or any(
        value is not None and (type(value) is not int or value < 0)
        for value in values
    ):
        raise ValueError("Direct permanent mana-value predicate is unsupported")
    if any(value is not None for value in values) and spec.state_predicate is not None:
        raise ValueError(
            "Direct permanent mana-value predicates cannot mix public "
            "state predicates"
        )


def _validate_numeric_characteristic_predicate(
    spec: "DirectPermanentTargetSpec",
) -> None:
    numeric = spec.numeric_characteristic
    if numeric is None:
        return
    if not isinstance(numeric, TargetNumericCharacteristicSpec):
        raise ValueError("Direct permanent numeric predicate must be typed")
    if _positive_direct_types(spec) != {"creature"}:
        raise ValueError(
            "Direct permanent numeric predicates require a creature target"
        )
    if (
        spec.state_predicate is not None
        or spec.damage_history is not None
        or spec.mana_value_min is not None
        or spec.mana_value_max is not None
        or spec.mana_value_equal is not None
    ):
        raise ValueError(
            "Direct permanent numeric predicates cannot mix other numeric, "
            "state, or history predicates"
        )


def _validate_damage_history_predicate(
    spec: "DirectPermanentTargetSpec",
) -> None:
    history = spec.damage_history
    if history is None:
        return
    if not isinstance(history, TargetDamageHistorySpec):
        raise ValueError("Direct permanent damage history must be typed")
    opposing_unit = (
        history.kind is TargetDamageHistoryKind.WAS_DEALT_DAMAGE
        and spec.types_any == ("creature", "planeswalker")
        and spec.controller_relation == "opponent"
    )
    if _positive_direct_types(spec) != {"creature"} and not opposing_unit:
        raise ValueError(
            "Direct damage history requires a creature or a supported opposing creature or planeswalker"
        )
    if (
        spec.state_predicate is not None
        or spec.numeric_characteristic is not None
        or spec.combat_state is not None
        or spec.mana_value_min is not None
        or spec.mana_value_max is not None
        or spec.mana_value_equal is not None
    ):
        raise ValueError(
            "Direct permanent damage history cannot mix another state predicate"
        )


def _validate_public_state_predicate(
    spec: "DirectPermanentTargetSpec",
) -> None:
    state = spec.state_predicate
    if state is None:
        return
    if not isinstance(state, PermanentStatePredicateSpec):
        raise ValueError("Direct permanent public-state predicate must be typed")
    if state.face_down is True:
        if replace(spec, state_predicate=None) != DirectPermanentTargetSpec(types_any=("creature",)):
            raise ValueError("Face-down status requires the unqualified creature target")
        return
    if state == PermanentStatePredicateSpec(attacking=True, equipped=True):
        if replace(spec, state_predicate=None) != DirectPermanentTargetSpec(types_any=("creature",)):
            raise ValueError("An attacking equipped target requires the original creature role")
        return
    if state.enchanted is not None:
        expected = DirectPermanentTargetSpec(types_any=("creature",) if spec.types_any or not state.enchanted else ())
        if (state != PermanentStatePredicateSpec(enchanted=state.enchanted)
                or replace(spec, state_predicate=None) != expected):
            raise ValueError("Enchanted status requires its original unqualified permanent or creature")
        return
    state_kinds = sum(
        (
            state.entered_this_turn,
            state.tapped is not None,
            state.counter_name is not None,
            state.minimum_total_counter_count is not None,
        )
    )
    creature_domain = spec.types_any == ("creature",) or spec.types_all == ("creature",)
    invalid_tap_or_entry_state = (
        state.entered_this_turn or state.tapped is not None
    ) and not (creature_domain or spec.token is True)
    invalid_counter_state = (
        (state.counter_name is not None or state.minimum_total_counter_count is not None)
        and spec.types_any not in {(), ("creature",)}
    )
    if state_kinds != 1 or invalid_tap_or_entry_state or invalid_counter_state:
        raise ValueError("Direct permanent public-state predicate is unsupported")


def _strip_mana_value_predicate(
    phrase: str,
) -> tuple[str, dict[str, int]]:
    match = re.fullmatch(
        r"(?P<body>.+) with mana value (?P<value>\d+)"
        r"(?: or (?P<direction>less|greater))?",
        phrase,
    )
    if match is None:
        return phrase, {}
    direction = match.group("direction")
    field = (
        "mana_value_max"
        if direction == "less"
        else "mana_value_min"
        if direction == "greater"
        else "mana_value_equal"
    )
    return match.group("body"), {field: int(match.group("value"))}


def _strip_numeric_characteristic_predicate(
    phrase: str,
) -> tuple[str, TargetNumericCharacteristicSpec | None]:
    match = re.fullmatch(
        r"(?P<body>.+) with (?P<characteristic>power|toughness|"
        r"power or toughness|total power and toughness) (?P<value>\d+) "
        r"or (?P<direction>less|greater)",
        phrase,
    )
    if match is None:
        return phrase, None
    characteristic = TargetNumericCharacteristic(
        match.group("characteristic").replace(" ", "_")
    )
    return (
        match.group("body"),
        TargetNumericCharacteristicSpec(
            characteristic=characteristic,
            comparison=(
                TargetNumericComparison.AT_MOST
                if match.group("direction") == "less"
                else TargetNumericComparison.AT_LEAST
            ),
            value=int(match.group("value")),
        ),
    )


def _strip_damage_history_predicate(
    phrase: str,
) -> tuple[str, TargetDamageHistorySpec | None]:
    for suffix, kind in (
        (
            " that was dealt damage this turn",
            TargetDamageHistoryKind.WAS_DEALT_DAMAGE,
        ),
        (
            " that dealt damage to you this turn",
            TargetDamageHistoryKind.DEALT_DAMAGE_TO_ACTOR,
        ),
        (
            " that dealt damage this turn",
            TargetDamageHistoryKind.DEALT_DAMAGE,
        ),
    ):
        if phrase.endswith(suffix):
            return phrase[: -len(suffix)], TargetDamageHistorySpec(kind)
    return phrase, None


def _strip_relative_combat_state(
    phrase: str,
) -> tuple[str, str | None]:
    for suffix, combat_state in (
        (" that's attacking you", "attacking_actor"),
        (" that's attacking you or a planeswalker you control", "attacking_actor_or_planeswalker"),
        (" that's attacking alone", "attacking_alone"),
        (" that's attacking you alone", "attacking_actor_alone"),
        (" that's blocking alone", "blocking_alone"),
        (" blocking or blocked by this creature", "blocking_or_blocked_by_source"),
        (" blocking or blocked by it", "blocking_or_blocked_by_source"),
        (" that's blocking this creature", "blocking_source"),
        (" that's blocking it", "blocking_source"),
        (" that's attacking or blocking", "attacking_or_blocking"),
        (" blocking this creature", "blocking_source"),
        (" blocking it", "blocking_source"),
        (" blocked by this creature", "blocked_by_source"),
        (" blocked by it", "blocked_by_source"),
        (" this creature is blocking", "blocked_by_source"),
        (" it's blocking", "blocked_by_source"),
    ):
        if phrase.endswith(suffix):
            return phrase[: -len(suffix)], combat_state
    return phrase, None


def _split_direct_or_terms(value: str) -> tuple[str, ...]:
    return tuple(
        term.strip()
        for term in re.split(r",\s*(?:or\s+)?|\s+or\s+", value)
        if term.strip()
    )


def _simple_direct_type_fields(phrase: str) -> dict[str, Any] | None:
    if phrase in DIRECT_PERMANENT_TYPES:
        return {} if phrase == "permanent" else {"types_any": (phrase,)}
    terms = _split_direct_or_terms(phrase)
    if len(terms) > 1 and set(terms).issubset(_DIRECT_TYPE_ANY_VALUES):
        return {"types_any": terms}
    conjunction = tuple(phrase.split())
    if (
        len(conjunction) == 2
        and set(conjunction).issubset(_DIRECT_TYPE_ANY_VALUES)
    ):
        return {"types_all": conjunction}
    return mixed_permanent_target_fields(phrase,card_types=_DIRECT_TYPE_ANY_VALUES,
        noncreature_subtypes=DIRECT_NONCREATURE_SUBTYPES)


def _excluded_direct_type_fields(phrase: str) -> dict[str, Any] | None:
    if phrase == "nonartifact, nonblack creature":
        return {"types_any": ("creature",), "types_none": ("artifact",), "colors_none": ("B",)}
    match=re.fullmatch(r'non(?P<excluded>artifact|creature|enchantment|land) (?P<body>.+)',phrase)
    if match is None:return None
    fields=_simple_direct_type_fields(match['body'])
    return {**fields,'types_none':(match['excluded'],)} if fields is not None else None


def _nontoken_subject_body(phrase: str) -> str | None:
    if phrase.startswith('nontoken '):
        body = phrase.removeprefix('nontoken ')
    else:
        combined = re.fullmatch(r'(?P<excluded>nonland|noncreature),? nontoken (?P<body>.+)', phrase)
        if combined is None:
            return None
        body = combined['excluded']+' '+combined['body']
    return None if {'token', 'nontoken'}.intersection(body.split()) else body


def _special_direct_characteristic_fields(
    phrase: str,
) -> dict[str, Any] | None:
    if phrase == (
        "legendary permanent that's an artifact, creature, or enchantment"
    ):
        return {
            "types_any": ("artifact", "creature", "enchantment"),
            "supertypes_any": ("legendary",),
        }
    if phrase == "noncreature artifact or noncreature enchantment":
        return {
            "types_any": ("artifact", "enchantment"),
            "types_none": ("creature",),
        }
    color_pair = phrase.removeprefix("creature or planeswalker that's ")
    if color_pair != phrase:
        words = color_pair.split(" or ")
        if len(words) != 2 or words[0] == words[1] or not all(word in _DIRECT_COLOR_WORDS for word in words):
            return None
        # The color restriction applies to both types, including multicolored objects.
        return {"types_any": ("creature", "planeswalker"),
                "colors_any": tuple(_DIRECT_COLOR_WORDS[word] for word in words)}
    if phrase == "multicolored creature or multicolored enchantment":
        return {
            "types_any": ("creature", "enchantment"),
            "color_count_min": 2,
        }
    non_basic_land = re.fullmatch(r"non-(plains|island|swamp|mountain|forest) land", phrase)
    if non_basic_land is not None:
        return {"types_any": ("land",), "subtypes_none": (non_basic_land[1],)}
    if phrase in {"outlaw", "outlaw creature", "non-outlaw creature"}:
        outlaw = outlaw_permanent_query(creature_only=phrase != "outlaw")
        if phrase == "non-outlaw creature":
            return {"types_any": outlaw.types_all, "subtypes_none": outlaw.subtypes_any}
        return {"types_all": outlaw.types_all, "subtypes_any": outlaw.subtypes_any}
    if phrase == "worthy creature":
        worthy = CurrentQuality.WORTHY.queries[0]
        return {
            "types_all": worthy.types_all,
            "supertypes_any": worthy.supertypes_all,
            "subtypes_none": worthy.excluded_subtypes,
            "colors_any": worthy.colors_any,
        }
    if phrase == "token":
        return {"token": True}
    if phrase == "token creature":
        return {"types_any": ("creature",), "token": True}
    token_type = phrase.removesuffix(" token")
    if token_type != phrase and token_type in _DIRECT_TYPE_ANY_VALUES:
        return {"types_any": (token_type,), "token": True}
    return None


def _closed_direct_characteristic_fields(
    phrase: str,
) -> dict[str, Any] | None:
    """Parse the bounded reusable public-characteristic target grammar."""
    if phrase in FLYING_CREATURE_ALTERNATIVES:
        return _simple_direct_type_fields(phrase)

    body = _nontoken_subject_body(phrase)
    if body is not None:
        fields = _closed_direct_characteristic_fields(body)
        return {**fields, 'token': False} if fields is not None and 'token' not in fields else None
    special = _special_direct_characteristic_fields(phrase)
    if special is not None:
        return special

    keyword_fields: dict[str, tuple[str, ...]] = {}
    keyword_match = _DIRECT_KEYWORD_SUBJECT.fullmatch(phrase)
    if keyword_match is not None:
        phrase = keyword_match.group("body")
        keyword_fields[
            "keywords_all"
            if keyword_match.group("relation") == "with"
            else "keywords_none"
        ] = (keyword_match.group("keyword"),)

    one_or_more = re.fullmatch(
        r"(?P<body>.+?)(?: that's| that is)? one or more colors",
        phrase,
    )
    if one_or_more is not None:
        fields = _simple_direct_type_fields(one_or_more.group("body"))
        return (
            {**fields, "color_count_min": 1, **keyword_fields}
            if fields is not None
            else None
        )

    quality_match = re.fullmatch(
        r"(?P<quality>legendary|snow|basic|nonlegendary|nonsnow|nonbasic) "
        r"(?P<body>.+)",
        phrase,
    )
    if quality_match is not None:
        fields = _simple_direct_type_fields(quality_match.group("body"))
        if fields is None:
            return None
        quality = quality_match.group("quality")
        negative = quality.startswith("non")
        supertype = quality[3:] if negative else quality
        return {
            **fields,
            "supertypes_none" if negative else "supertypes_any": (supertype,),
            **keyword_fields,
        }

    cardinality_match = re.fullmatch(
        r"(?P<quality>monocolored|multicolored) (?P<body>.+)",
        phrase,
    )
    if cardinality_match is not None:
        fields = _simple_direct_type_fields(cardinality_match.group("body"))
        if fields is None:
            return None
        return {
            **fields,
            (
                "color_count_equal"
                if cardinality_match.group("quality") == "monocolored"
                else "color_count_min"
            ): 1 if cardinality_match.group("quality") == "monocolored" else 2,
            **keyword_fields,
        }

    color_match = re.fullmatch(
        r"(?P<colors>(?:white|blue|black|red|green)"
        r"(?: or (?:white|blue|black|red|green))*) (?P<body>.+)",
        phrase,
    )
    if color_match is not None:
        fields = _simple_direct_type_fields(color_match.group("body"))
        colors = tuple(
            _DIRECT_COLOR_WORDS[value]
            for value in color_match.group("colors").split(" or ")
        )
        return (
            {**fields, "colors_any": colors, **keyword_fields}
            if fields is not None
            else None
        )

    negative_color_match = re.fullmatch(
        r"non(?P<color>white|blue|black|red|green) (?P<body>.+)",
        phrase,
    )
    if negative_color_match is not None:
        fields = _simple_direct_type_fields(negative_color_match.group("body"))
        return (
            {
                **fields,
                "colors_none": (
                    _DIRECT_COLOR_WORDS[negative_color_match.group("color")],
                ),
                **keyword_fields,
            }
            if fields is not None
            else None
        )

    if phrase.startswith("colorless "):
        body=phrase[len("colorless ") :]
        fields = _simple_direct_type_fields(body)
        if fields is None:fields=_excluded_direct_type_fields(body)
        return (
            {**fields, "colorless": True, **keyword_fields}
            if fields is not None
            else None
        )

    excluded_fields=_excluded_direct_type_fields(phrase)
    if excluded_fields is not None:return {**excluded_fields,**keyword_fields}

    fields = _simple_direct_type_fields(phrase)
    if fields is not None:
        return {**fields, **keyword_fields}
    return None


_DIRECT_TERM_FIELDS = (
    "types_any",
    "types_all",
    "types_none",
    "subtypes_any",
    "subtypes_none",
    "supertypes_any",
    "supertypes_none",
    "keywords_all",
    "keywords_none",
)


def _canonicalize_direct_target_spec(
    spec: "DirectPermanentTargetSpec",
) -> None:
    for field_name in _DIRECT_TERM_FIELDS:
        object.__setattr__(
            spec,
            field_name,
            _canonical_terms(getattr(spec, field_name), field=field_name),
        )
    for field_name in ("colors_any", "colors_none"):
        object.__setattr__(
            spec,
            field_name,
            _canonical_colors(getattr(spec, field_name), field=field_name),
        )


def _positive_direct_types(
    spec: "DirectPermanentTargetSpec",
) -> set[str]:
    return set(spec.types_any or spec.types_all)


def _validate_direct_type_predicates(
    spec: "DirectPermanentTargetSpec",
) -> None:
    if spec.types_any and spec.types_all:
        raise ValueError(
            "Direct permanent targets require one positive type predicate"
        )
    if spec.types_any and (
        len(spec.types_any) > 4
        or not set(spec.types_any).issubset(_DIRECT_TYPE_ANY_VALUES)
    ):
        raise ValueError(
            "Direct permanent target type disjunction is unsupported"
        )
    if spec.types_all and (
        len(spec.types_all) > 2
        or not set(spec.types_all).issubset(_DIRECT_TYPE_ANY_VALUES)
    ):
        raise ValueError("Direct permanent target type conjunction is unsupported")
    if spec.types_none and (
        len(spec.types_none) > 2
        or not set(spec.types_none).issubset(_DIRECT_TYPE_ANY_VALUES)
    ):
        raise ValueError(
            "Direct permanent excluded type predicate is unsupported"
        )
    if _positive_direct_types(spec).intersection(spec.types_none):
        raise ValueError("Direct permanent type predicates contradict each other")


def _validate_direct_subtype_predicates(
    spec: "DirectPermanentTargetSpec",
) -> None:
    if spec.subtypes_any:
        if (spec.types_all == ("planeswalker",) and not spec.types_any and not spec.types_none
                and len(spec.subtypes_any) == 1 and spec.subtypes_any[0] in PLANESWALKER_SUBTYPES):
            return
        if (
            spec.types_any
            or spec.types_all not in {(), ("creature",)}
            or spec.types_none
            or len(spec.subtypes_any) > 8
        ):
            raise ValueError(
                "Direct permanent subtype targets require one closed disjunction"
            )
        for subtype in spec.subtypes_any:
            if (
                canonical_creature_subtype(subtype) != subtype
                and subtype not in DIRECT_NONCREATURE_SUBTYPES
            ):
                raise ValueError(
                    f"Direct permanent target subtype {subtype!r} is unsupported"
                )
    if spec.subtypes_none:
        if (
            len(spec.subtypes_none) == 1
            and spec.subtypes_none[0] in {"plains", "island", "swamp", "mountain", "forest"}
            and spec.to_target_schema() == {
                "zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                "types_any": ["land"], "subtypes_none": list(spec.subtypes_none),
            }
        ):
            return
        if spec.subtypes_none == ("saga",) and spec.to_target_schema() == {
            "zones": ["battlefield"], "categories": ["permanent"], "count": 1,
            "controller_relation": "you", "token": True, "subtypes_none": ["saga"],
        }:
            return
        if (
            "creature" not in _positive_direct_types(spec)
            or len(spec.subtypes_none) > 8
        ):
            raise ValueError(
                "Direct permanent excluded subtypes require one closed creature predicate"
            )
        for subtype in spec.subtypes_none:
            if canonical_creature_subtype(subtype) != subtype:
                raise ValueError(
                    f"Direct permanent excluded subtype {subtype!r} is unsupported"
                )


def _validate_direct_supertype_predicates(
    spec: "DirectPermanentTargetSpec",
) -> None:
    if not (spec.supertypes_any or spec.supertypes_none):
        return
    if (
        len(spec.supertypes_any) > 1
        or len(spec.supertypes_none) > 1
        or not set(spec.supertypes_any).issubset(_DIRECT_SUPERTYPES)
        or not set(spec.supertypes_none).issubset(_DIRECT_SUPERTYPES)
        or set(spec.supertypes_any).intersection(spec.supertypes_none)
    ):
        raise ValueError("Direct permanent supertype predicate is unsupported")


def _validate_direct_keyword_predicates(
    spec: "DirectPermanentTargetSpec",
) -> None:
    if not (spec.keywords_all or spec.keywords_none):
        return
    has_creature_type = spec.types_any == ("creature",) or (
        "creature" in spec.types_all and not spec.types_any
    )
    if (
        not has_creature_type
        or len(spec.keywords_all) > 1
        or len(spec.keywords_none) > 1
        or not set(spec.keywords_all).issubset(_DIRECT_KEYWORDS)
        or not set(spec.keywords_none).issubset(_DIRECT_KEYWORDS)
        or set(spec.keywords_all).intersection(spec.keywords_none)
    ):
        raise ValueError(
            "Direct permanent keyword predicate requires one closed creature quality"
        )


def _validate_direct_color_predicates(
    spec: "DirectPermanentTargetSpec",
) -> None:
    if len(spec.colors_any) > 2 or len(spec.colors_none) > 1:
        raise ValueError("Direct permanent color predicate is unsupported")
    color_predicate_count = sum(
        bool(value)
        for value in (
            spec.colors_any,
            spec.colors_none,
            spec.colorless is not None,
            spec.color_count_min is not None,
            spec.color_count_equal is not None,
        )
    )
    if color_predicate_count > 1:
        raise ValueError("Direct permanent color predicates are mutually exclusive")
    if spec.colorless is not None and spec.colorless is not True:
        raise ValueError(
            "Direct permanent colorless predicates require the closed positive form"
        )
    for field_name in ("color_count_min", "color_count_equal"):
        value = getattr(spec, field_name)
        if value is not None and (
            type(value) is not int or not 1 <= value <= 5
        ):
            raise ValueError(
                "Direct permanent color-count predicate is unsupported"
            )


def _validate_direct_target_flags(
    spec: "DirectPermanentTargetSpec",
) -> None:
    if spec.token is not None and type(spec.token) is not bool:
        raise ValueError("Direct permanent token predicates require a strict boolean")
    if spec.controller_relation not in {"any", "you", "opponent"}:
        raise ValueError("Direct permanent target controller relation is unsupported")
    if spec.controller_seat is not None and (
        spec.controller_seat not in EVENT_PLAYER_TARGET_REFERENCES or spec.controller_relation != 'any'
    ):
        raise ValueError('Direct permanent occurrence controller requires a sealed event player')
    if type(spec.source_exclusion) is not bool:
        raise ValueError("Direct permanent target source exclusion must be boolean")
    if spec.commander is not None and (
        spec.commander is not True or spec.types_any != ("creature",)
    ):
        raise ValueError(
            "Direct permanent commander targets require a creature predicate"
        )
    if spec.combat_state is not None and (
        type(spec.combat_state) is not str
        or spec.combat_state not in _DIRECT_COMBAT_STATES
        or not (
            spec.types_any == ("creature",)
            or spec.types_all in {
                ("creature",),
                ("artifact", "creature"),
            }
            or bool(spec.subtypes_any)
        )
        or spec.state_predicate is not None
    ):
        raise ValueError(
            "Direct permanent combat-state predicates require one creature "
            "target without another public-state predicate"
        )


@dataclass(frozen=True, slots=True)
class DirectPermanentTargetSpec:
    """One closed, immutable direct-permanent target predicate.

    This is a compiler-owned semantic value.  Runtime target schemas are a
    deterministic serialization of it rather than a second Oracle-text
    interpretation.
    """

    types_any: tuple[str, ...] = ()
    types_all: tuple[str, ...] = ()
    types_none: tuple[str, ...] = ()
    subtypes_any: tuple[str, ...] = ()
    subtypes_none: tuple[str, ...] = ()
    supertypes_any: tuple[str, ...] = ()
    supertypes_none: tuple[str, ...] = ()
    keywords_all: tuple[str, ...] = ()
    keywords_none: tuple[str, ...] = ()
    colors_any: tuple[str, ...] = ()
    colors_none: tuple[str, ...] = ()
    colorless: bool | None = None
    color_count_min: int | None = None
    color_count_equal: int | None = None
    mana_value_min: int | None = None
    mana_value_max: int | None = None
    mana_value_equal: int | None = None
    numeric_characteristic: TargetNumericCharacteristicSpec | None = None
    state_predicate: PermanentStatePredicateSpec | None = None
    controller_relation: str = "any"
    controller_seat: str | None = None
    source_exclusion: bool = False
    token: bool | None = None
    commander: bool | None = None
    combat_state: str | None = None
    damage_history: TargetDamageHistorySpec | None = None
    controller_controls_island: bool = False
    power_at_most_controlled_islands: bool = False
    characteristic_forms_any: tuple[TargetCharacteristicForm, ...] = ()
    has_activated_tap_cost: bool = False

    def __post_init__(self) -> None:
        _canonicalize_direct_target_spec(self)
        canonicalize_mixed_direct_forms(self,card_types=_DIRECT_TYPE_ANY_VALUES,
            noncreature_subtypes=DIRECT_NONCREATURE_SUBTYPES)
        _validate_direct_type_predicates(self)
        _validate_direct_subtype_predicates(self)
        _validate_direct_supertype_predicates(self)
        _validate_direct_keyword_predicates(self)
        _validate_direct_color_predicates(self)
        _validate_mana_value_predicate(self)
        _validate_numeric_characteristic_predicate(self)
        _validate_public_state_predicate(self)
        _validate_direct_target_flags(self)
        _validate_damage_history_predicate(self)
        island_flags = (self.controller_controls_island, self.power_at_most_controlled_islands)
        if any(type(flag) is not bool for flag in island_flags) or all(island_flags):
            raise ValueError("A direct creature target can specify at most one Island qualification")
        if type(self.has_activated_tap_cost) is not bool or (self.has_activated_tap_cost and any(island_flags)):
            raise ValueError("A tap-symbol qualification requires a distinct creature target role")
        if any(island_flags) or self.has_activated_tap_cost:
            schema = self.to_target_schema()
            del schema["predicate"]
            creature = DirectPermanentTargetSpec(types_any=("creature",)).to_target_schema()
            if self.has_activated_tap_cost:
                if schema != creature:
                    raise ValueError("A tap-symbol qualification requires the exact creature target role")
            elif schema not in (creature, DirectPermanentTargetSpec(types_all=("creature",)).to_target_schema()):
                raise ValueError("An Island qualification requires the exact creature target role")

    @property
    def characteristic_slug(self) -> str:
        """Return the canonical characteristic-only predicate identity."""

        if self.characteristic_forms_any:
            predicate = "-or-".join(mixed_target_form_slug(form) for form in self.characteristic_forms_any)
        elif self.types_none == ("land",) and not (
            self.types_any or self.types_all
        ):
            predicate = "nonland-permanent"
        elif self.types_any:
            predicate = "-or-".join(self.types_any)
        elif self.types_all == ("planeswalker",) and self.subtypes_any:
            predicate = self.subtypes_any[0] + "-planeswalker"
        elif self.types_all:
            predicate = "-".join(self.types_all)
        elif self.subtypes_any:
            predicate = "-or-".join(self.subtypes_any)
        else:
            predicate = "permanent"
        if self.types_none and not (
            self.types_none == ("land",)
            and not (self.types_any or self.types_all)
        ):
            predicate += "-non-" + "-and-".join(self.types_none)
        if self.supertypes_any:
            predicate = "-and-".join(self.supertypes_any) + "-" + predicate
        if self.supertypes_none:
            predicate = (
                "non-"
                + "-and-".join(self.supertypes_none)
                + "-"
                + predicate
            )
        if self.colors_any:
            predicate = (
                "-or-".join(value.casefold() for value in self.colors_any)
                + "-"
                + predicate
            )
        if self.keywords_all:
            predicate += "-with-" + "-and-".join(self.keywords_all)
        if self.keywords_none:
            predicate += "-without-" + "-and-".join(self.keywords_none)
        if self.subtypes_none:
            predicate += "-non-" + "-and-".join(self.subtypes_none)
        if self.colors_none:
            predicate += "-non-" + "-and-".join(
                value.casefold() for value in self.colors_none
            )
        if self.colorless:
            predicate += "-colorless"
        if self.color_count_equal is not None:
            predicate += f"-exactly-{self.color_count_equal}-colors"
        elif self.color_count_min is not None:
            predicate += f"-at-least-{self.color_count_min}-colors"
        if self.token:
            predicate += "-token"
        if self.commander:
            predicate = f"commander-{predicate}"
        if self.mana_value_equal is not None:
            predicate += f"-mana-value-{self.mana_value_equal}"
        elif self.mana_value_min is not None:
            predicate += f"-mana-value-{self.mana_value_min}-or-greater"
        elif self.mana_value_max is not None:
            predicate += f"-mana-value-{self.mana_value_max}-or-less"
        if self.numeric_characteristic is not None:
            numeric = self.numeric_characteristic
            if numeric.comparison is TargetNumericComparison.EQUAL:
                return f"{predicate}-power-and-toughness-equal-{numeric.value}"
            predicate += (
                f"-{numeric.characteristic.value.replace('_', '-')}"
                f"-{numeric.value}-"
                + (
                    "or-greater"
                    if numeric.comparison is TargetNumericComparison.AT_LEAST
                    else "or-less"
                )
            )
        return predicate

    @property
    def slug(self) -> str:
        predicate = self.characteristic_slug
        if self.controller_relation != "any":
            predicate += f"-{self.controller_relation}"
        if self.controller_seat is not None:
            predicate += '-' + self.controller_seat.removeprefix('$context.').replace('_', '-')
        if self.source_exclusion:
            predicate += "-another"
        if self.state_predicate is not None:
            state = self.state_predicate
            if state.face_down is True:
                predicate += "-face-down"
            elif state.entered_this_turn:
                predicate += "-entered-this-turn"
            elif state.tapped is not None:
                predicate += "-tapped" if state.tapped else "-untapped"
            elif state.enchanted is not None:
                predicate += "-enchanted" if state.enchanted else "-not-enchanted"
            elif state.attacking and state.equipped:
                predicate += "-attacking-equipped"
            elif state.minimum_total_counter_count is not None:
                predicate += '-with-any-counter'
            else:
                assert state.counter_name is not None
                predicate += "-with-" + direct_target_slug(
                    state.counter_name
                ) + "-counter"
        if self.controller_controls_island:
            predicate += "-controller-controls-island"
        if self.power_at_most_controlled_islands:
            predicate += "-power-at-most-controlled-islands"
        if self.has_activated_tap_cost:
            predicate += "-with-activated-tap-cost"
        if self.combat_state is not None:
            predicate += "-" + self.combat_state.replace("_", "-")
        if self.damage_history is not None:
            predicate += "-" + self.damage_history.kind.value.replace("_", "-")
        return predicate

    @property
    def uses_compound_characteristics(self) -> bool:
        """Whether this spec exceeds the historical single type/subtype grammar."""

        return bool(
            self.characteristic_forms_any
            or self.types_all
            or self.types_none
            or self.supertypes_any
            or self.supertypes_none
            or self.keywords_all
            or self.keywords_none
            or len(self.types_any) > 1
            or len(self.subtypes_any) > 1
            or self.subtypes_none
            or self.colors_any
            or self.colors_none
            or self.colorless is not None
            or self.color_count_min is not None
            or self.color_count_equal is not None
            or self.token is not None
            or self.mana_value_min is not None
            or self.mana_value_max is not None
            or self.mana_value_equal is not None
            or self.numeric_characteristic is not None
            or self.has_activated_tap_cost
        )

    @property
    def uses_public_state(self) -> bool:
        return self.state_predicate is not None or self.combat_state is not None

    @property
    def uses_damage_history(self) -> bool:
        return self.damage_history is not None

    def to_target_schema(self) -> dict[str, Any]:
        schema: dict[str, Any] = {
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "count": 1,
        }
        for field_name in (
            "types_any",
            "types_all",
            "types_none",
            "subtypes_any",
            "subtypes_none",
            "supertypes_any",
            "supertypes_none",
            "keywords_all",
            "keywords_none",
            "colors_any",
            "colors_none",
        ):
            values = getattr(self, field_name)
            if values:
                schema[field_name] = list(values)
        if self.colorless is not None:
            schema["colorless"] = self.colorless
        if self.color_count_min is not None:
            schema["color_count_min"] = self.color_count_min
        if self.color_count_equal is not None:
            schema["color_count_equal"] = self.color_count_equal
        if self.mana_value_min is not None:
            schema["mana_value_min"] = self.mana_value_min
        if self.mana_value_max is not None:
            schema["mana_value_max"] = self.mana_value_max
        if self.mana_value_equal is not None:
            schema["mana_value"] = self.mana_value_equal
        if self.numeric_characteristic is not None:
            schema["numeric_characteristic"] = (
                self.numeric_characteristic.to_dict()
            )
        if self.state_predicate is not None:
            schema["state_predicate"] = self.state_predicate.to_dict()
        if self.controller_relation != "any":
            schema["controller_relation"] = self.controller_relation
        if self.controller_seat is not None:
            schema['controller_seat'] = self.controller_seat
        if self.source_exclusion:
            schema["source_exclusion"] = True
        if self.token is not None:
            schema["token"] = self.token
        if self.commander is not None:
            schema["commander"] = self.commander
        if self.combat_state is not None:
            schema["combat_state"] = self.combat_state
        if self.controller_controls_island or self.power_at_most_controlled_islands:
            from ..targets import CONTROLLER_ISLAND_TARGET_PREDICATE, ISLAND_COUNT_POWER_TARGET_PREDICATE
            schema["predicate"] = (
                CONTROLLER_ISLAND_TARGET_PREDICATE if self.controller_controls_island else ISLAND_COUNT_POWER_TARGET_PREDICATE
            )
        if self.has_activated_tap_cost:
            from ..targets import ACTIVATED_TAP_COST_TARGET_PREDICATE

            schema["predicate"] = ACTIVATED_TAP_COST_TARGET_PREDICATE
        if self.damage_history is not None:
            schema["damage_history"] = self.damage_history.to_dict()
        if self.characteristic_forms_any:
            schema['characteristic_forms_any']=[form.to_dict() for form in self.characteristic_forms_any]
        return schema

    @classmethod
    def from_target_schema(
        cls,
        value: Mapping[str, Any],
        *,
        allow_commander: bool = False,
    ) -> "DirectPermanentTargetSpec":
        if not isinstance(value, Mapping):
            raise ValueError("Direct permanent target schema must be an object")
        schema = dict(value)
        allowed = {
            "characteristic_forms_any",
            "zones",
            "categories",
            "count",
            "types_any",
            "types_all",
            "types_none",
            "subtypes_any",
            "subtypes_none",
            "supertypes_any",
            "supertypes_none",
            "keywords_all",
            "keywords_none",
            "colors_any",
            "colors_none",
            "colorless",
            "color_count_min",
            "color_count_equal",
            "mana_value_min",
            "mana_value_max",
            "mana_value",
            "numeric_characteristic",
            "state_predicate",
            "controller_relation",
            "controller_seat",
            "source_exclusion",
            "token",
            "combat_state",
            "predicate",
            "damage_history",
            *(('commander',) if allow_commander else ()),
        }
        from ..targets import (
            ACTIVATED_TAP_COST_TARGET_PREDICATE, CONTROLLER_ISLAND_TARGET_PREDICATE,
            ISLAND_COUNT_POWER_TARGET_PREDICATE,
        )

        if "predicate" in schema and schema["predicate"] not in (
            CONTROLLER_ISLAND_TARGET_PREDICATE, ISLAND_COUNT_POWER_TARGET_PREDICATE,
            ACTIVATED_TAP_COST_TARGET_PREDICATE,
        ):
            raise ValueError("Direct permanent target predicate is unsupported")
        if set(schema) - allowed:
            raise ValueError("Direct permanent target schema has unknown fields")
        if (
            schema.get("zones") != ["battlefield"]
            or schema.get("categories") != ["permanent"]
            or type(schema.get("count")) is not int
            or schema.get("count") != 1
        ):
            raise ValueError("Direct permanent target schema header is unsupported")
        source_exclusion = schema.get("source_exclusion", False)
        if type(source_exclusion) is not bool:
            raise ValueError("Direct permanent target source exclusion must be boolean")
        raw_state = schema.get("state_predicate")
        try:
            state_predicate = (
                PermanentStatePredicateSpec.from_dict(raw_state)
                if raw_state is not None
                else None
            )
        except ObjectQueryError as exc:
            raise ValueError(str(exc)) from exc
        spec = cls(
            characteristic_forms_any=tuple(TargetCharacteristicForm.from_mapping(form)
                for form in schema.get('characteristic_forms_any',())),
            types_any=tuple(schema.get("types_any", ())),
            types_all=tuple(schema.get("types_all", ())),
            types_none=tuple(schema.get("types_none", ())),
            subtypes_any=tuple(schema.get("subtypes_any", ())),
            subtypes_none=tuple(schema.get("subtypes_none", ())),
            supertypes_any=tuple(schema.get("supertypes_any", ())),
            supertypes_none=tuple(schema.get("supertypes_none", ())),
            keywords_all=tuple(schema.get("keywords_all", ())),
            keywords_none=tuple(schema.get("keywords_none", ())),
            colors_any=tuple(schema.get("colors_any", ())),
            colors_none=tuple(schema.get("colors_none", ())),
            colorless=schema.get("colorless"),
            color_count_min=schema.get("color_count_min"),
            color_count_equal=schema.get("color_count_equal"),
            mana_value_min=schema.get("mana_value_min"),
            mana_value_max=schema.get("mana_value_max"),
            mana_value_equal=schema.get("mana_value"),
            numeric_characteristic=(
                TargetNumericCharacteristicSpec.from_mapping(
                    schema["numeric_characteristic"]
                )
                if schema.get("numeric_characteristic") is not None
                else None
            ),
            state_predicate=state_predicate,
            controller_relation=schema.get("controller_relation", "any"),
            controller_seat=schema.get('controller_seat'),
            source_exclusion=source_exclusion,
            token=schema.get("token"),
            commander=schema.get("commander"),
            controller_controls_island=schema.get("predicate") == CONTROLLER_ISLAND_TARGET_PREDICATE,
            power_at_most_controlled_islands=schema.get("predicate") == ISLAND_COUNT_POWER_TARGET_PREDICATE,
            has_activated_tap_cost=schema.get("predicate") == ACTIVATED_TAP_COST_TARGET_PREDICATE,
            combat_state=schema.get("combat_state"),
            damage_history=(
                TargetDamageHistorySpec.from_mapping(schema["damage_history"])
                if schema.get("damage_history") is not None
                else None
            ),
        )
        if spec.to_target_schema() != schema:
            raise ValueError("Direct permanent target schema is not canonical")
        return spec


def _strip_public_state_predicate(phrase: str) -> tuple[str, PermanentStatePredicateSpec | None] | None:
    """Keep one exact counter or arrival qualifier before the target composition."""
    state_predicate: PermanentStatePredicateSpec | None = None
    total_counter = re.fullmatch(r'(?P<body>.+) with (?:a|one or more) counters? on it', phrase)
    if total_counter is not None:
        phrase = total_counter['body']
        state_predicate = PermanentStatePredicateSpec(minimum_total_counter_count=1)
    if " that has " in phrase:
        from ..native_rules import native

        phrase = native.normalized_target_counter_clause(phrase) or phrase
    counter_state = re.fullmatch(
        r"(?P<body>.+) with (?:a|an) "
        r"(?P<counter>[+-]\d+/[+-]\d+|[a-z][a-z'-]*(?: [a-z][a-z'-]*){0,2}) "
        r"counter on it",
        phrase,
    )
    if counter_state is not None:
        if counter_state.group("counter") == "counter":
            return None
        if state_predicate is not None:
            return None
        phrase = counter_state.group("body")
        try:
            state_predicate = PermanentStatePredicateSpec(
                counter_name=counter_state.group("counter"),
                minimum_counter_count=1,
            )
        except ObjectQueryError:
            return None
    else:
        for suffix in (
            " that entered the battlefield this turn",
            " that entered this turn",
        ):
            if phrase.endswith(suffix):
                if state_predicate is not None:
                    return None
                phrase = phrase[: -len(suffix)]
                state_predicate = PermanentStatePredicateSpec(
                    entered_this_turn=True
                )
                break

    return phrase, state_predicate


def _normalize_controlled_keyword_subject(phrase: str) -> str:
    """Place two explicit conjunctive qualities in the established parse order."""
    match=re.fullmatch(r"(?P<body>.+?) (?P<control>you control|an opponent controls|you don't control) "
        r"(?P<quality>(?:with|without) (?:defender|flying|horsemanship|islandwalk|shadow))",phrase)
    return f"{match['body']} {match['quality']} {match['control']}" if match is not None else phrase


def controlled_non_saga_token_target_spec() -> DirectPermanentTargetSpec:
    return DirectPermanentTargetSpec(subtypes_none=("saga",), controller_relation="you", token=True)


def _qualified_single_permanent(phrase: str) -> DirectPermanentTargetSpec | None:
    """Bind complete single-subject forms before splitting alternatives and shared qualifiers."""
    from ..native_rules import native

    creature_state = native.direct_creature_state(phrase)
    if creature_state == "face_down":
        return DirectPermanentTargetSpec(
            types_any=("creature",), state_predicate=PermanentStatePredicateSpec(face_down=True),
        )
    if creature_state == "attacking_equipped":
        return DirectPermanentTargetSpec(
            types_any=("creature",), state_predicate=PermanentStatePredicateSpec(attacking=True, equipped=True),
        )
    if phrase == "target enchanted permanent":
        return DirectPermanentTargetSpec(state_predicate=PermanentStatePredicateSpec(enchanted=True))
    if phrase.startswith("target ") and phrase.endswith(" planeswalker"):
        subtype = phrase.removeprefix("target ").removesuffix(" planeswalker")
        if subtype in PLANESWALKER_SUBTYPES:
            return DirectPermanentTargetSpec(types_all=("planeswalker",), subtypes_any=(subtype,))
    if pair := re.fullmatch(r"target ([0-9])/\1 creature", phrase):
        return DirectPermanentTargetSpec(
            types_any=("creature",),
            numeric_characteristic=TargetNumericCharacteristicSpec(
                TargetNumericCharacteristic.POWER_AND_TOUGHNESS, TargetNumericComparison.EQUAL, int(pair[1]),
            ),
        )
    if phrase == "target enchanted creature":
        return DirectPermanentTargetSpec(types_any=("creature",), state_predicate=PermanentStatePredicateSpec(enchanted=True))
    if phrase in {"target creature that isn't enchanted", "target creature that isn’t enchanted"}:
        return DirectPermanentTargetSpec(types_any=("creature",), state_predicate=PermanentStatePredicateSpec(enchanted=False))
    if phrase == "target creature whose controller controls an island":
        return DirectPermanentTargetSpec(types_any=("creature",), controller_controls_island=True)
    if phrase == "target creature with power less than or equal to the number of islands you control":
        return DirectPermanentTargetSpec(types_any=("creature",), power_at_most_controlled_islands=True)
    if phrase == "target creature that has an activated ability with {t} in its cost":
        return DirectPermanentTargetSpec(types_any=("creature",), has_activated_tap_cost=True)
    return None


def direct_permanent_target_spec(
    subject: str,
) -> DirectPermanentTargetSpec | None:
    """Parse one closed direct-permanent target predicate.

    Effect-family compilers share this grammar so counter placement, counter
    removal, and other direct-target clauses cannot disagree about the same
    Oracle subject.
    """

    if type(subject) is not str:
        return None
    phrase = " ".join(subject.casefold().split())
    if single := _qualified_single_permanent(phrase):
        return single
    exclude_source = phrase.startswith("another target ")
    if exclude_source:
        phrase = phrase[len("another target ") :]
    elif phrase.startswith("target "):
        phrase = phrase[len("target ") :]
    else:
        return None

    relation = "any"
    if _strip_relative_combat_state(phrase)[1] is None:
        for suffix, candidate in (
            (" an opponent controls", "opponent"),
            (" you don't control", "opponent"),
            (" you control", "you"),
        ):
            if phrase.endswith(suffix):
                phrase = phrase[: -len(suffix)]
                relation = candidate
                break

    phrase, numeric_characteristic = _strip_numeric_characteristic_predicate(
        phrase
    )
    trailing_numeric_relation = None
    if numeric_characteristic is None:
        numeric_with_control = re.fullmatch(
            r"(?P<body>.+ with (?:power|toughness|power or toughness|total power and toughness) \d+ or (?:less|greater)) "
            r"(?P<control>an opponent controls|you don't control|you control)",
            phrase,
        )
        if numeric_with_control is not None:
            stripped_body, parsed_numeric = _strip_numeric_characteristic_predicate(
                numeric_with_control.group("body")
            )
            if parsed_numeric is not None:
                phrase = stripped_body
                numeric_characteristic = parsed_numeric
                trailing_numeric_relation = (
                    "you"
                    if numeric_with_control.group("control") == "you control"
                    else "opponent"
                )
    if (numeric_characteristic and phrase == "artifact, enchantment, or creature"
            and numeric_characteristic.characteristic is TargetNumericCharacteristic.POWER
            and numeric_characteristic.comparison is TargetNumericComparison.AT_LEAST):
        return DirectPermanentTargetSpec(
            source_exclusion=exclude_source,
            characteristic_forms_any=(
                TargetCharacteristicForm(types_all=("artifact",)),
                TargetCharacteristicForm(types_all=("creature",), numeric_characteristic=numeric_characteristic),
                TargetCharacteristicForm(types_all=("enchantment",)),
            ),
        )
    phrase, damage_history = _strip_damage_history_predicate(phrase)
    phrase, suffix_combat_state = _strip_relative_combat_state(phrase)
    phrase, mana_value_fields = _strip_mana_value_predicate(phrase)
    public_state = _strip_public_state_predicate(phrase)
    if public_state is None:
        return None
    phrase, state_predicate = public_state

    phrase=_normalize_controlled_keyword_subject(phrase)
    if trailing_numeric_relation is not None:
        relation = trailing_numeric_relation
    if relation == "any":
        for suffix, candidate in (
            (" an opponent controls", "opponent"),
            (" you don't control", "opponent"),
            (" you control", "you"),
        ):
            if phrase.endswith(suffix):
                phrase = phrase[: -len(suffix)]
                relation = candidate
                break

    kwargs: dict[str, Any] = {
        "controller_relation": relation,
        "source_exclusion": exclude_source,
        "state_predicate": state_predicate,
        "numeric_characteristic": numeric_characteristic,
        "damage_history": damage_history,
        **mana_value_fields,
    }
    if suffix_combat_state is not None:
        kwargs["combat_state"] = suffix_combat_state
    color, _, body = phrase.partition(" ")
    if color.startswith("non") and color[3:] in _DIRECT_COLOR_WORDS and body == "attacking creature":
        phrase = f"attacking {color} creature"
    for prefix, combat_state in (
        ("tapped or blocking ", "blocking_or_tapped"),
        ("nonattacking ", "nonattacking"),
        ("unblocked ", "unblocked_attacking"),
        ("blocked ", "blocked_attacking"),
        ("attacking or blocking ", "attacking_or_blocking"),
        ("attacking ", "attacking"),
        ("blocking ", "blocking"),
    ):
        if phrase.startswith(prefix):
            if state_predicate is not None or suffix_combat_state is not None:
                return None
            phrase = phrase[len(prefix) :]
            kwargs["combat_state"] = combat_state
            break

    state_match = re.fullmatch(
        r"(?P<state>tapped|untapped) (?P<body>.+)",
        phrase,
    )
    if state_match is not None:
        if state_predicate is not None:
            return None
        phrase = state_match.group("body")
        kwargs["state_predicate"] = PermanentStatePredicateSpec(
            tapped=state_match.group("state") == "tapped"
        )

    characteristic_fields = _closed_direct_characteristic_fields(phrase)
    if characteristic_fields is not None:
        if (
            characteristic_fields.get("types_any") == ("creature",)
            and (
                characteristic_fields.get("keywords_all")
                or characteristic_fields.get("keywords_none")
            )
        ):
            characteristic_fields = dict(characteristic_fields)
            characteristic_fields.pop("types_any")
            characteristic_fields["types_all"] = ("creature",)
        kwargs.update(characteristic_fields)
    elif phrase.endswith(" creature") and all(
        value.startswith("non-")
        for value in _split_direct_or_terms(phrase[: -len(" creature")])
    ):
        raw_subtypes = tuple(
            value[len("non-") :].strip()
            for value in _split_direct_or_terms(phrase[: -len(" creature")])
            if value.strip()
        )
        subtypes = tuple(
            canonical_creature_subtype(value) for value in raw_subtypes
        )
        if not subtypes or any(value is None for value in subtypes):
            return None
        kwargs["types_any"] = ("creature",)
        kwargs["subtypes_none"] = tuple(
            value for value in subtypes if value is not None
        )
    else:
        explicit_creature = phrase.endswith(" creature")
        if explicit_creature:
            phrase = phrase[: -len(" creature")]
        raw_terms = _split_direct_or_terms(phrase)
        if not raw_terms:
            return None
        subtypes: list[str] = []
        for value in raw_terms:
            subtype = canonical_creature_subtype(value)
            if subtype is None and value not in DIRECT_NONCREATURE_SUBTYPES:
                return None
            subtypes.append(subtype or value)
        kwargs["subtypes_any"] = tuple(subtypes)
        if explicit_creature:
            kwargs["types_all"] = ("creature",)
    try:
        return DirectPermanentTargetSpec(**kwargs)
    except ValueError:
        return None


def _closed_values(
    values: Sequence[str],
    *,
    field: str,
    required: bool = False,
) -> list[str]:
    if not isinstance(values, (list, tuple)):
        raise ValueError(f"Direct-target {field} must be an array")
    normalized = list(values)
    if required and not normalized:
        raise ValueError(f"Direct-target {field} must not be empty")
    if any(type(value) is not str or not value for value in normalized):
        raise ValueError(
            f"Direct-target {field} values must be nonempty strings"
        )
    if len(set(normalized)) != len(normalized):
        raise ValueError(f"Direct-target {field} values must be unique")
    return normalized


def direct_target_slug(value: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError("Direct-target slugs require a nonempty value")
    return (
        value.casefold().replace(",", "").replace(" or ", "-or-").replace(" ", "-")
    )


def direct_target_effect(
    operation: str,
    *,
    reference_field: str,
) -> tuple[Mapping[str, Any], ...]:
    if type(operation) is not str or not operation:
        raise ValueError("Direct-target operations must be nonempty")
    if type(reference_field) is not str or not reference_field:
        raise ValueError("Direct-target reference fields must be nonempty")
    return ({"op": operation, reference_field: "$target.0"},)


def permanent_target_schema(
    *,
    types_any: Sequence[str] = (),
    types_none: Sequence[str] = (),
) -> Mapping[str, Any]:
    any_values = _closed_values(types_any, field="types_any")
    none_values = _closed_values(types_none, field="types_none")
    if types_any and types_none:
        raise ValueError("Direct permanent targets require one type predicate")
    schema: dict[str, Any] = {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "count": 1,
    }
    if any_values:
        schema["types_any"] = any_values
    if none_values:
        schema["types_none"] = none_values
    return schema


def stack_target_schema(
    *,
    categories: Sequence[str],
    types_any: Sequence[str] = (),
    types_none: Sequence[str] = (),
    subtypes_none: Sequence[str] = (),
    colors_any: Sequence[str] = (),
    predicate: str | None = None,
    colorless: bool | None = None,
) -> Mapping[str, Any]:
    category_values = _closed_values(
        categories,
        field="categories",
        required=True,
    )
    any_values = _closed_values(types_any, field="types_any")
    none_values = _closed_values(types_none, field="types_none")
    excluded_subtypes = _closed_values(subtypes_none, field="subtypes_none")
    color_values = _closed_values(colors_any, field="colors_any")
    predicates = sum(
        bool(value)
        for value in (
            any_values,
            none_values,
            excluded_subtypes,
            color_values,
            predicate,
            colorless,
        )
    )
    if predicates > 1:
        raise ValueError("Direct stack targets require one optional predicate")
    schema: dict[str, Any] = {
        "zones": ["stack"],
        "categories": category_values,
        "source_exclusion": True,
        "count": 1,
    }
    if any_values:
        schema["types_any"] = any_values
    elif none_values:
        schema["types_none"] = none_values
    elif excluded_subtypes:
        if category_values != ["spell"]:
            raise ValueError("Direct stack subtype exclusions require a spell target")
        schema["subtypes_none"] = excluded_subtypes
    elif color_values:
        schema["colors_any"] = color_values
    elif predicate is not None:
        if type(predicate) is not str or not predicate:
            raise ValueError("Direct stack predicates must be nonempty")
        schema["predicate"] = predicate
    elif colorless is not None:
        if type(colorless) is not bool:
            raise ValueError("Direct stack colorless predicates must be boolean")
        schema["colorless"] = colorless
    return schema


def compiled_direct_target(
    *,
    template_id: str,
    effects: tuple[Mapping[str, Any], ...],
    target_schema: Mapping[str, Any],
    mechanics: tuple[str, ...],
) -> CompiledDirectTarget:
    if type(template_id) is not str or not template_id:
        raise ValueError("Direct-target templates require an identity")
    if len(effects) != 1 or not isinstance(effects[0], Mapping):
        raise ValueError("Direct-target templates require one effect")
    if not isinstance(target_schema, Mapping):
        raise ValueError("Direct-target templates require a target schema")
    mechanic_values = _closed_values(
        mechanics,
        field="mechanics",
        required=True,
    )
    return template_id, effects, target_schema, tuple(mechanic_values)


class DirectTargetEffectTemplate(EffectTemplate[Mapping[str, Any]]):
    """Use the direct-target contract for a leaf's completed fields."""

    __slots__ = ()

    def compiled(self) -> CompiledDirectTarget:
        return compiled_direct_target(
            template_id=self.template_id,
            effects=self.effects,
            target_schema=self.target_schema,
            mechanics=self.mechanics,
        )


__all__ = [
    "CompiledDirectTarget",
    "DIRECT_NONCREATURE_SUBTYPES",
    "DIRECT_PERMANENT_TYPES",
    "DirectPermanentTargetSpec",
    "DirectTargetEffectTemplate",
    "compiled_direct_target",
    "direct_permanent_target_spec",
    "direct_target_effect",
    "direct_target_slug",
    "permanent_target_schema",
    "stack_target_schema",
]

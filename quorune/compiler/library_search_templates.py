from __future__ import annotations

"""Closed Oracle lowering for fixed library searches to the battlefield."""

from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Mapping

from ..creature_subtypes import CREATURE_SUBTYPES, canonical_creature_subtype
from ..named_search_model import LiteralNameBattlefieldSearchSpec
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..library_search_model import (
    SearchedLandUntapSearch,
    AnyNumberCreatureSubtypeSearch,
    AnyNumberTappedLandTypeSearch,
    FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,
    FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID,
    FixedCountedLibrarySearchTemplate,
    TargetNameLibrarySearchSpec,
    TARGET_PLAYER_BASIC_LAND_SEARCH_MECHANIC,
    SEARCH_ALTERNATIVES,
    artifact_or_dragon_battlefield_search,
    distinct_basic_or_town_battlefield_search,
    counted_search_selector_is_closed,
    search_selector,
    target_player_basic_land_search_effect,
    SEARCH_LAND_SUBTYPES,
    SEARCH_NONCREATURE_SUBTYPES,
    SEARCH_SUBTYPES,
)
from .direct_target import _split_direct_or_terms as _or_terms
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from .descriptor_template_common import player_target_schema


FIXED_LIBRARY_SEARCH_MECHANIC_ID = "fixed-library-search-to-battlefield"
FIXED_LIBRARY_SEARCH_CAPABILITY_ID = "library.search.fixed_to_battlefield"
FIXED_LIBRARY_SEARCH_TO_HAND_MECHANIC_ID = "fixed-library-search-to-hand"

_BASIC_LAND_SUBTYPES = frozenset(
    {"plains", "island", "swamp", "mountain", "forest"}
)
_LAND_SUBTYPES = SEARCH_LAND_SUBTYPES
_PERMANENT_TYPES = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)
_CARD_TYPES = _PERMANENT_TYPES | frozenset({"instant", "kindred", "sorcery"})
_NONCREATURE_SUBTYPES = SEARCH_NONCREATURE_SUBTYPES
_COLORS = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}
_FIXED_SEARCH = re.compile(
    rf"^Search your library for (?P<up_to>up to )?"
    rf"(?P<count>an|{FIXED_COUNT_PATTERN}) "
    rf"(?P<quality>.+?) card(?P<plural>s)?"
    rf"(?P<basic_land_type> with a basic land type| that each have a basic land type)?, "
    rf"(?:(?P<reveal>reveal (?P<reveal_pronoun>it|them|that card|those cards), ))?"
    rf"put (?P<pronoun>it|them|that card|those cards) "
    rf"(?:(?P<hand>into your hand)|onto the battlefield(?P<tapped> tapped)?), "
    rf"then shuffle\.$",
    re.IGNORECASE,
)
_BASIC_LAND_SEARCH_THEN_UNTAP = re.compile(
    r"Search your library for a basic land card, put it onto the battlefield tapped, then shuffle\. "
    rf"Then if you control (?P<minimum>{FIXED_COUNT_PATTERN}) or more lands, untap that land\.",
    re.IGNORECASE,
)
_FIXED_SEARCH_AND_PUT = re.compile(
    r"(?P<search>Search your library for .+? card) and "
    r"(?P<put>put (?:it|that card) onto the battlefield(?: tapped)?)\. Then shuffle\.",
    re.IGNORECASE,
)
_TARGET_PLAYER_BASIC_LAND_SEARCH = re.compile(
    r"Target player searches their library for a basic land card, "
    r"puts it onto the battlefield tapped, then shuffles\.",
    re.IGNORECASE,
)
_COUNTED_START = (
    rf"Search your library for (?P<optional>up to )?"
    rf"(?P<count>an|{FIXED_COUNT_PATTERN}) "
    r"(?:(?P<quality>[^,.;]+(?:, (?:(?:and/or|or) )?(?:artifact|battle|creature|enchantment|instant|kindred|land|planeswalker|sorcery)\b)*) )?card(?P<plural>s)?"
    r"(?: named (?P<name>.+?))?"
    r"(?: with mana value (?P<mv>[0-9]+)"
    r"(?: (?P<comparison>or less|or greater))?)?, "
)
_COUNTED_REVEAL = r"(?P<reveal>reveal (?P<reveal_pronoun>it|that card|them|those cards), )?"
_COUNTED_MOVE = re.compile(
    _COUNTED_START + _COUNTED_REVEAL
    + r"put (?P<pronoun>it|that card|them|those cards) "
    r"(?P<destination>into your hand|into your graveyard|"
    r"onto the battlefield(?: tapped)?), then shuffle\.", re.I,
)
_COUNTED_TOP = re.compile(
    _COUNTED_START + _COUNTED_REVEAL
    + r"then shuffle and put (?P<pronoun>it|that card|the card) on top\.", re.I,
)
_ALTERNATIVE_CONNECTOR = re.compile(r"(?:\s|,)\s*(?:and/or|or)\s+", re.I)
_ALTERNATIVE_SEPARATOR = re.compile(r",\s*(?:(?:and/or|or)\s+)?|\s+(?:and/or|or)\s+", re.I)
_ALTERNATIVE_ARTICLE = re.compile(r"^an?\s+", re.I)
_CARD_NOUN = re.compile(r"\s+cards?$", re.I)


def dragon_graveyard_copy_search_template(text, *, source_name):
    from ..rules.dragon_graveyard_search_copy import (
        DRAGON_GRAVEYARD_COPY_SEARCH_MECHANIC, dragon_graveyard_copy_search_effect,
    )
    from ..rules.source_references import SourceReferenceSpec

    match = re.fullmatch(
        r"Search your library for a Dragon permanent card and put it into your graveyard\. "
        r"If you do, (?P<source>.+?) becomes a copy of that card until end of turn\. Then shuffle\.",
        " ".join(text.split()), re.I,
    )
    if match is None or not SourceReferenceSpec(source_name).matches(match["source"]):
        return None
    return (
        "dragon-graveyard-search-and-self-copy-v1", (dragon_graveyard_copy_search_effect(),), None,
        (DRAGON_GRAVEYARD_COPY_SEARCH_MECHANIC,),
    )


def _permanent_query() -> ObjectQuerySpec:
    return ObjectQuerySpec(types_any=tuple(sorted(_PERMANENT_TYPES)))


def _search_query(
    quality: str,
    *,
    destination: str,
) -> ObjectQuerySpec | None:
    normalized = " ".join(quality.casefold().split())
    if normalized == "basic land":
        return ObjectQuerySpec(
            types_all=("land",),
            supertypes_all=("basic",),
        )
    if normalized == "land":
        return ObjectQuerySpec(types_all=("land",))
    if normalized == "snow land":
        return ObjectQuerySpec(
            types_all=("land",),
            supertypes_all=("snow",),
        )
    if normalized == "land with a basic land type":
        return ObjectQuerySpec(
            types_all=("land",),
            subtypes_any=tuple(sorted(_BASIC_LAND_SUBTYPES)),
        )

    basic = normalized.startswith("basic ")
    terms = _or_terms(normalized.removeprefix("basic "))
    if terms and all(term in _LAND_SUBTYPES for term in terms):
        return ObjectQuerySpec(
            types_all=("land",),
            subtypes_any=terms,
            supertypes_all=(("basic",) if basic else ()),
        )
    if basic:
        return None

    if normalized == "noncreature artifact" and destination == "battlefield":
        return ObjectQuerySpec(types_all=("artifact",), excluded_types=("creature",))
    if normalized == "permanent":
        return _permanent_query()
    if normalized == "snow permanent":
        return ObjectQuerySpec(types_any=tuple(sorted(_PERMANENT_TYPES)), supertypes_all=("snow",))
    if normalized in _PERMANENT_TYPES:
        return ObjectQuerySpec(types_all=(normalized,))
    if normalized == "equipment":
        return ObjectQuerySpec(
            types_all=("artifact",),
            subtypes_any=("equipment",),
        )
    if normalized == "aura":
        return ObjectQuerySpec(
            types_all=("enchantment",),
            subtypes_any=("aura",),
        )
    if normalized == "legendary" and destination == "hand":
        return ObjectQuerySpec(supertypes_all=("legendary",))
    if normalized.startswith("legendary "):
        subject = normalized.removeprefix("legendary ")
        if subject in _CARD_TYPES and (
            destination == "hand" or subject in _PERMANENT_TYPES
        ):
            return ObjectQuerySpec(
                types_all=(subject,),
                supertypes_all=("legendary",),
            )
        if subject.endswith(" permanent"):
            subtype = subject.removesuffix(" permanent").strip()
            if subtype in SEARCH_SUBTYPES and " " not in subtype:
                return ObjectQuerySpec(
                    types_any=tuple(sorted(_PERMANENT_TYPES)),
                    subtypes_any=(subtype,),
                    supertypes_all=("legendary",),
                )
        return None
    if normalized.endswith(" creature"):
        qualifier = normalized.removesuffix(" creature").strip()
        if qualifier in _COLORS:
            return ObjectQuerySpec(
                types_all=("creature",),
                colors_any=(_COLORS[qualifier],),
            )
        if qualifier in CREATURE_SUBTYPES:
            return ObjectQuerySpec(
                types_all=("creature",),
                subtypes_any=(qualifier,),
            )
        if _ALTERNATIVE_CONNECTOR.search(qualifier):
            terms = tuple(part.strip() for part in _ALTERNATIVE_SEPARATOR.split(qualifier))
            if all(term in CREATURE_SUBTYPES for term in terms):
                return ObjectQuerySpec(types_all=("creature",), subtypes_any=terms)
    qualifiers, _, kind = normalized.rpartition(" ")
    if (kind in (_PERMANENT_TYPES if destination == "battlefield" else _CARD_TYPES)
            and _ALTERNATIVE_CONNECTOR.search(qualifiers)):
        colors = tuple(part.strip() for part in _ALTERNATIVE_SEPARATOR.split(qualifiers))
        if all(color in _COLORS for color in colors):
            return ObjectQuerySpec(types_all=(kind,), colors_any=tuple(_COLORS[color] for color in colors))
    if normalized.endswith(" permanent"):
        qualifier = normalized.removesuffix(" permanent").strip()
        if qualifier in _COLORS:
            return ObjectQuerySpec(
                types_any=tuple(sorted(_PERMANENT_TYPES)),
                colors_any=(_COLORS[qualifier],),
            )
        if qualifier in SEARCH_SUBTYPES and " " not in qualifier:
            return ObjectQuerySpec(
                types_any=tuple(sorted(_PERMANENT_TYPES)),
                subtypes_any=(qualifier,),
            )
        return None

    if destination == "hand":
        if normalized in _CARD_TYPES:
            return ObjectQuerySpec(types_all=(normalized,))
        if normalized in _COLORS:
            return ObjectQuerySpec(colors_any=(_COLORS[normalized],))
        colored_type = re.fullmatch(
            r"(?P<color>white|blue|black|red|green) "
            r"(?P<card_type>artifact|battle|creature|enchantment|instant|kindred|land|planeswalker|sorcery)",
            normalized,
        )
        if colored_type is not None:
            return ObjectQuerySpec(
                types_all=(colored_type.group("card_type"),),
                colors_any=(_COLORS[colored_type.group("color")],),
            )
        if normalized in CREATURE_SUBTYPES | _NONCREATURE_SUBTYPES:
            return ObjectQuerySpec(subtypes_any=(normalized,))
        from ..native_rules import native

        if (pair := native.required_search_subtypes(normalized)) and set(pair) <= CREATURE_SUBTYPES:
            return ObjectQuerySpec(subtypes_all=pair)

    type_terms = tuple(
        part.strip()
        for part in (
            _ALTERNATIVE_SEPARATOR.split(normalized)
            if _ALTERNATIVE_CONNECTOR.search(normalized) else (normalized,)
        )
        if part.strip()
    )
    if type_terms and all(term in _PERMANENT_TYPES for term in type_terms):
        return ObjectQuerySpec(types_any=type_terms)
    if destination == "hand" and type_terms and all(
        term in _CARD_TYPES for term in type_terms
    ):
        return ObjectQuerySpec(types_any=type_terms)
    if destination == "hand" and type_terms and all(
        term in CREATURE_SUBTYPES | _NONCREATURE_SUBTYPES
        for term in type_terms
    ):
        return ObjectQuerySpec(subtypes_any=type_terms)
    return None


def _selector(query: ObjectQuerySpec) -> dict[str, list[str] | bool]:
    return search_selector(query)


def _disjunctive_selector(quality, *, destination, mana_value):
    if not _ALTERNATIVE_CONNECTOR.search(quality):
        return None
    parts = tuple(part.strip() for part in _ALTERNATIVE_SEPARATOR.split(quality))
    if not 2 <= len(parts) <= 4 or not all(parts):
        return None
    if "and/or" in quality.casefold() and any(_ALTERNATIVE_ARTICLE.match(part) for part in parts[1:]):
        # An explicit count on another branch can request an independent result.
        return None
    explicit_nouns = all(_CARD_NOUN.search(part) for part in parts[:-1])
    qualities = tuple(_CARD_NOUN.sub("", _ALTERNATIVE_ARTICLE.sub("", part)) for part in parts)
    simple_nouns = all(
        noun.casefold() == "basic land" or (" " not in noun and noun.casefold() not in _COLORS)
        for noun in qualities
    )
    if not explicit_nouns and (not simple_nouns or mana_value is not None):
        return None
    leaves = []
    for noun in qualities:
        query = _search_query(noun, destination=destination)
        if query is None:
            return None
        leaves.append(_selector(query))
    if mana_value is not None:
        # The prior branch's explicit card noun seals the final bound to its branch.
        leaves[-1]["mana_value"] = mana_value
    return {SEARCH_ALTERNATIVES: leaves}


def _counted_search_selector(match, *, destination):
    quality = match["quality"] or ""
    if quality.casefold().startswith("colorless "):
        from ..native_rules import native
        native_counted_search_colorless_creature = native.native_counted_search_colorless_creature

        query = (ObjectQuerySpec(types_all=("creature",), colorless=True)
                 if native_counted_search_colorless_creature(quality) else None)
    else:
        query = _search_query(quality, destination=destination) if quality else ObjectQuerySpec()
    mana_value = None
    if match["mv"] is not None:
        comparison = match["comparison"].casefold() if match["comparison"] else None
        key = {None: "equal", "or less": "maximum", "or greater": "minimum"}[comparison]
        mana_value = {key: int(match["mv"])}
    if query is None:
        if match["name"] is not None:
            return None
        return _disjunctive_selector(quality, destination=destination, mana_value=mana_value)
    selector = _selector(query)
    if match["name"] is not None:
        name = match["name"].strip()
        if (not name or not name[0].isupper()
                or any(value in name.casefold() for value in (" or ", "chosen", "same name", "this way"))):
            return None
        selector["names"] = [name]
    if mana_value is not None:
        selector["mana_value"] = mana_value
    return selector


def private_search_random_discard_effect_template(text: str):
    normalized = " ".join(text.split()).casefold()
    if normalized == (
        "search your library for a card, put that card into your hand, discard a card at random, then shuffle."
    ):
        from ..library_search_model import PRIVATE_SEARCH_RANDOM_DISCARD_MECHANIC
        from ..rules.search_random_discard import private_search_random_discard_effects

        return (
            "private-library-search-random-discard-v1", private_search_random_discard_effects(), None,
            (PRIVATE_SEARCH_RANDOM_DISCARD_MECHANIC,),
        )
    if normalized == (
        "search your library for a card, put it into your hand, shuffle, then discard a card at random."
    ):
        from ..library_search_model import FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID
        from ..random_discard import RANDOM_DISCARD_MECHANIC
        from ..rules.search_random_discard import search_shuffle_then_random_discard_effects

        return (
            "private-library-search-shuffle-then-random-discard-v1",
            search_shuffle_then_random_discard_effects(),
            None,
            (FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID, RANDOM_DISCARD_MECHANIC),
        )
    return None


def fixed_counted_library_search_effect_template(
    text: str,
) -> FixedCountedLibrarySearchTemplate | None:
    normalized = " ".join(text.strip().split())
    from ..native_rules import native

    if native.native_unrestricted_third_from_top_library_search(normalized):
        return FixedCountedLibrarySearchTemplate(1, False, FrozenMap({}), "library_third", False)
    if native.native_distinct_basic_or_town_search(normalized):
        return distinct_basic_or_town_battlefield_search()
    excluded_dragon_name = native.native_distinct_dragon_search_excluded_name(normalized)
    if excluded_dragon_name is not None:
        return FixedCountedLibrarySearchTemplate(
            5, True, FrozenMap({"subtypes_any": ["dragon"], "excluded_name": excluded_dragon_name}),
            "hand", True, different_names=True,
        )
    if normalized.casefold() == (
        "search your library for an artifact or dragon card, put that card onto the battlefield, then shuffle."
    ):
        return artifact_or_dragon_battlefield_search()
    distinct = re.fullmatch(
        r"Search your library for up to (?P<scope>two creature|three Aura) cards with different names, "
        r"reveal them, put them into your hand, then shuffle\.", normalized, re.I,
    )
    if distinct:
        count, quality = distinct["scope"].split()
        query = _search_query(quality, destination="hand")
        if query is None:
            return None
        return FixedCountedLibrarySearchTemplate(
            fixed_number(count), True, FrozenMap(_selector(query)), "hand", True, different_names=True,
        )
    if normalized.casefold() == ("search your library for up to two basic land cards that share a land type, "
                                  "put them onto the battlefield tapped, then shuffle."):
        return FixedCountedLibrarySearchTemplate(
            2, True, FrozenMap({"types": ["land"], "supertypes": ["basic"]}), "battlefield", False,
            enters_tapped=True, shared_land_type=True,
        )
    normalized = re.sub(r'^Search your library for any card(?=,)', 'Search your library for a card', normalized, flags=re.I)
    match = _COUNTED_MOVE.fullmatch(normalized) or _COUNTED_TOP.fullmatch(normalized)
    if match is None:
        return None
    count = fixed_number(match["count"])
    singular = count == 1
    pronouns = {"it", "that card", "the card"}
    if (
        not 1 <= count <= 10 or singular == bool(match["plural"])
        or singular != (match["pronoun"].casefold() in pronouns)
    ):
        return None
    if match["reveal_pronoun"] and singular != (match["reveal_pronoun"].casefold() in pronouns):
        return None
    top = match.re is _COUNTED_TOP
    destination = "library_top" if top else {
        "into your hand": "hand", "into your graveyard": "graveyard",
        "onto the battlefield": "battlefield", "onto the battlefield tapped": "battlefield",
    }[match["destination"].casefold()]
    selector = _counted_search_selector(match, destination="battlefield" if destination == "battlefield" else "hand")
    if selector is None:
        return None
    try:
        return FixedCountedLibrarySearchTemplate(
            count=count, optional_count=bool(match["optional"]),
            selector=FrozenMap(selector), destination=destination,
            reveal=bool(match["reveal"]),
            enters_tapped=not top and match["destination"].casefold().endswith("tapped"),
        )
    except ValueError:
        return None


@dataclass(frozen=True, slots=True)
class FixedLibrarySearchTemplate:
    count: int
    optional_count: bool
    query: ObjectQuerySpec
    destination: str
    reveal: bool
    enters_tapped: bool

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        None,
        tuple[str, ...],
    ]:
        effect: dict[str, Any] = {
            "op": "search",
            "zone": "library",
            "selector": _selector(self.query),
            "count": {
                "minimum": 0 if self.optional_count else self.count,
                "maximum": self.count,
            },
            "destination": self.destination,
            "shuffle_after": True,
        }
        if self.destination == "hand":
            effect["reveal"] = self.reveal
        if self.destination == "battlefield" and self.enters_tapped:
            effect["enters_tapped_override"] = True
        to_hand = self.destination == "hand"
        return (
            (
                "fixed-library-search-to-hand-v1"
                if to_hand
                else "fixed-library-search-to-battlefield-v1"
            ),
            (effect,),
            None,
            (
                (FIXED_LIBRARY_SEARCH_TO_HAND_MECHANIC_ID,)
                if to_hand
                else (FIXED_LIBRARY_SEARCH_MECHANIC_ID,)
            ),
        )


def any_number_tapped_land_type_search_template(text):
    match = re.fullmatch(
        r"Search your library for any number of (?P<subtype>Plains|Island|Swamp|Mountain|Forest) cards, "
        r"put them onto the battlefield tapped, then shuffle\.",
        " ".join(text.split()), re.IGNORECASE,
    )
    return AnyNumberTappedLandTypeSearch(match["subtype"].casefold()).compiled() if match is not None else None


def optional_literal_name_any_number_search_template(text):
    match = re.fullmatch(
        r"You may search your library for any number of cards named (?P<name>[A-Za-z][A-Za-z0-9'’ -]*), "
        r"reveal them, put them into your hand, then shuffle\.",
        " ".join(text.split()), re.IGNORECASE,
    )
    if match is None:
        return None
    from ..named_search_model import LiteralNameAnyNumberSearchSpec
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate

    return FixedOptionalEffectTemplate(
        component_template_id="literal-name-any-number-library-search-v1",
        _component_effects=(LiteralNameAnyNumberSearchSpec(match["name"]).effect(),),
        _target_schema=None,
        mechanic_ids=(FIXED_OPTIONAL_EFFECT_MECHANIC, FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID),
    ).compiled()


def creature_subset_mana_value_search_template(text: str):
    if " ".join(text.split()).casefold() != (
        "search your library for any number of creature cards with total mana value 6 or less, "
        "put them onto the battlefield, then shuffle."
    ):
        return None
    from ..library_search_model import CreatureSubsetManaValueSearch

    return (
        "creature-subset-total-mana-value-library-search-v23",
        (CreatureSubsetManaValueSearch(6).effect(),),
        None,
        (FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,),
    )


def optional_subtype_graveyard_search_template(text):
    match = re.fullmatch(
        r"You may search your library for any number of (?P<subtype>[^,.]+) cards, "
        r"put them into your graveyard, then shuffle\.",
        " ".join(text.split()), re.IGNORECASE,
    )
    if match is None:
        return None
    subtype = canonical_creature_subtype(match["subtype"])
    if subtype is None:
        return None
    from ..library_search_model import SubtypeGraveyardSearchSpec
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate

    return FixedOptionalEffectTemplate(
        component_template_id="creature-subtype-library-graveyard-search-v37",
        _component_effects=(SubtypeGraveyardSearchSpec(subtype).effect(),),
        _target_schema=None,
        mechanic_ids=(FIXED_OPTIONAL_EFFECT_MECHANIC, FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID),
    ).compiled()


def recruiting_library_search_template(text):
    match = re.fullmatch(
        r"Search your library for any number of (?P<subtype>[^,.]+) cards, "
        r"reveal them, then shuffle and put those cards on top in any order\.",
        " ".join(text.split()), re.IGNORECASE,
    )
    if match is None:
        return None
    from ..creature_subtypes import canonical_creature_subtype
    from ..library_search_model import RecruitingLibrarySearchSpec

    subtype = canonical_creature_subtype(match["subtype"])
    if subtype is None:
        return None
    return ("creature-subtype-library-top-search-v1", (RecruitingLibrarySearchSpec(subtype).effect(),), None,
            (FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,))


_BATTLEFIELD_LITERAL_NAME = r"[A-Z][A-Za-z0-9'’\-]*(?: (?!or )[\w'’\-]+)*"
_LITERAL_NAME_BATTLEFIELD_SEARCH = re.compile(
    rf"Search your library for a card named (?P<first>{_BATTLEFIELD_LITERAL_NAME})"
    rf"(?: or (?P<second>{_BATTLEFIELD_LITERAL_NAME}))?, "
    r"put (?:it|that card) onto the battlefield(?P<tapped> tapped)?, then shuffle\.",
    re.IGNORECASE,
)


def _literal_name_battlefield_search_template(text: str) -> LiteralNameBattlefieldSearchSpec | None:
    match = _LITERAL_NAME_BATTLEFIELD_SEARCH.fullmatch(text)
    if match is None:
        return None
    names = tuple(name for name in (match["first"], match["second"]) if name)
    if any(not name[0].isupper() for name in names):
        return None
    try:
        return LiteralNameBattlefieldSearchSpec(names, bool(match["tapped"]))
    except ValueError:
        return None


def fixed_creature_group_library_search_template(text):
    if " ".join(text.split()).casefold() != (
        "search your library for up to two creature cards, put those cards onto the battlefield, then shuffle."
    ):
        return None
    from ..library_search_model import fixed_creature_group_search_effect

    return ("fixed-creature-group-battlefield-search-v17", (fixed_creature_group_search_effect(),), None,
            (FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,))


def qualified_instant_library_cast_template(text: str):
    from ..mana_value_limit import ManaValueLimitSpec
    from ..rules.qualified_library_cast import MECHANIC, QualifiedLibraryCastSpec

    pattern = (
        r"Search your library for a (?P<first>white|blue|black|red|green) or "
        r"(?P<second>white|blue|black|red|green) instant card with mana value "
        r"(?P<maximum>0|[1-9][0-9]*) or less and cast that card without paying its mana cost\. Then shuffle\."
    )
    match = re.fullmatch(pattern, " ".join(text.split()), re.I)
    if match is None or match["first"].casefold() == match["second"].casefold():
        return None
    symbols = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}
    colors = tuple(sorted(symbols[match[group].casefold()] for group in ("first", "second")))
    spec = QualifiedLibraryCastSpec(ManaValueLimitSpec(int(match["maximum"])), colors)
    return ("fixed-qualified-library-cast-v1", (spec.effect(),), None, (MECHANIC,))


_SPENT_COLORS_LIBRARY_CAST = re.compile(
    r"(?:converge\s*[—–-]\s*)?search your library for a creature, instant, or sorcery card with mana value "
    r"(?:less than or equal to|no greater than) the number of colors of mana spent to cast this spell, "
    r"exile that card, then shuffle\. you may cast that card without paying its mana cost\.", re.I,
)


def spent_colors_library_cast_template(text):
    if _SPENT_COLORS_LIBRARY_CAST.fullmatch(" ".join(text.split())) is None:
        return None
    from ..rules.qualified_library_cast import MECHANIC, SpentColorsLibraryCastSpec

    return ("paid-colors-library-exile-cast-v2", (SpentColorsLibraryCastSpec().effect(),), None, (MECHANIC,))


def target_player_basic_land_search_template(text: str):
    """Lower the complete activated target-player search result."""
    if not _TARGET_PLAYER_BASIC_LAND_SEARCH.fullmatch(" ".join(text.split())):
        return None
    target = player_target_schema()
    return (
        "fixed-target-player-basic-land-search-v21",
        (target_player_basic_land_search_effect(),),
        target,
        (TARGET_PLAYER_BASIC_LAND_SEARCH_MECHANIC,),
    )


@dataclass(frozen=True, slots=True)
class FixedOpponentLandSearchTemplate:
    def compiled(self):
        from ..rules.fixed_opponent_land_search import MECHANIC, opponent_land_search_effect

        return "fixed-opponent-land-search-v1", (opponent_land_search_effect(),), None, (MECHANIC,)


def fixed_library_search_effect_template(
    text: str,
) -> (FixedLibrarySearchTemplate | FixedCountedLibrarySearchTemplate
      | TargetNameLibrarySearchSpec | LiteralNameBattlefieldSearchSpec | AnyNumberCreatureSubtypeSearch
      | FixedOpponentLandSearchTemplate | SearchedLandUntapSearch | None):
    """Lower one fixed restrictive library search directly to the battlefield."""

    normalized = " ".join(text.strip().split())
    if normalized.casefold().removeprefix("tempting offer — ") == (
        "search your library for a land card and put it onto the battlefield. "
        "each opponent may search their library for a land card and put it onto the battlefield. "
        "for each opponent who searches a library this way, search your library for a land card and put it onto the battlefield. "
        "then each player who searched a library this way shuffles."
    ):
        return FixedOpponentLandSearchTemplate()
    if normalized.casefold() == (
        "search your library for a basic land card, put it onto the battlefield tapped, then shuffle. "
        "then if you control four or more lands, untap that land."
    ):
        return SearchedLandUntapSearch()
    if match := _BASIC_LAND_SEARCH_THEN_UNTAP.fullmatch(normalized):
        minimum = fixed_number(match["minimum"])
        if not 1 <= minimum <= 10:
            return None
        return FixedCountedLibrarySearchTemplate(
            count=1, optional_count=False, selector=FrozenMap({"types": ["land"], "supertypes": ["basic"]}),
            destination="battlefield", reveal=False, enters_tapped=True,
            post_shuffle_untap_minimum_lands=minimum,
        )
    if literal := _literal_name_battlefield_search_template(normalized):
        return literal
    if normalized.casefold() == (
        "search your library for any number of creature cards, put them onto the battlefield, then shuffle."
    ):
        return AnyNumberCreatureSubtypeSearch()
    typed_any_number = re.fullmatch(
        r"Search your library for any number of (?P<subtype>[A-Za-z][A-Za-z '’-]*?) "
        r"(?P<creatures_only>creature )?cards, put them onto the battlefield, then shuffle\.",
        normalized, re.IGNORECASE,
    )
    if typed_any_number is not None:
        subtype = canonical_creature_subtype(typed_any_number["subtype"])
        return (AnyNumberCreatureSubtypeSearch(subtype, creature_only=typed_any_number["creatures_only"] is not None)
                if subtype is not None else None)
    if re.fullmatch(
        r"Search your library for a permanent card with the same name as target nontoken creature, "
        r"put that card onto the battlefield, then shuffle\.?", normalized, re.I,
    ):
        return TargetNameLibrarySearchSpec(permanent_to_battlefield=True)
    if re.fullmatch(
        r"Search your library for up to three cards with the same name as target creature, "
        r"reveal them, put them into your hand, then shuffle\.?", normalized, re.I,
    ):
        return TargetNameLibrarySearchSpec(permanent_to_battlefield=False)
    from .query_bound_search_templates import query_bound_library_search_template
    bounded = query_bound_library_search_template(normalized)
    if bounded is not None:
        return bounded
    from .qualified_library_search_templates import qualified_library_search_template
    if normalized.casefold() == ("search your library for a forest card and a plains card, "
                                  "put them onto the battlefield tapped, then shuffle."):
        return FixedCountedLibrarySearchTemplate(
            2, True, FrozenMap({"types": ["land"], "subtypes_any": ["forest", "plains"]}),
            "battlefield", False, enters_tapped=True, paired_land_subtypes=True,
        )
    qualified = qualified_library_search_template(normalized)
    if qualified is not None:
        return qualified
    from .named_search_templates import named_zone_search_template
    named = named_zone_search_template(normalized)
    if named is not None:
        return named
    match = _FIXED_SEARCH.fullmatch(normalized)
    if match is None:
        coordinated = _FIXED_SEARCH_AND_PUT.fullmatch(normalized)
        if coordinated is not None:
            match = _FIXED_SEARCH.fullmatch(f"{coordinated['search']}, {coordinated['put']}, then shuffle.")
    if match is None:
        return fixed_counted_library_search_effect_template(text)
    count = fixed_number(match.group("count"))
    if not 1 <= count <= 10:
        return None
    singular = count == 1
    singular_pronouns = {"it", "that card"}
    if singular != (match.group("pronoun").casefold() in singular_pronouns):
        return None
    reveal_pronoun = match.group("reveal_pronoun")
    if reveal_pronoun is not None and singular != (
        reveal_pronoun.casefold() in singular_pronouns
    ):
        return None
    if singular == bool(match.group("plural")):
        return None
    destination = "hand" if match.group("hand") else "battlefield"
    if destination == "hand" and count != 1:
        return fixed_counted_library_search_effect_template(text)
    quality = match.group("quality")
    basic_land_type = match.group("basic_land_type")
    if basic_land_type is not None:
        if quality.casefold() != "land" or singular and basic_land_type.casefold().startswith(" that each"):
            return None
        quality = "land with a basic land type"
    query = _search_query(quality, destination=destination)
    if query is None:
        # A reveal pronoun can make the broad quality capture span a counted
        # predicate. Let its complete, separately validated production decide.
        return fixed_counted_library_search_effect_template(text)
    if normalized.casefold() == "search your library for up to two forest cards, put them onto the battlefield, then shuffle.":
        from ..library_search_model import up_to_two_forest_search

        return up_to_two_forest_search()
    enters_tapped = bool(match.group("tapped"))
    if count > 1 and not (
        enters_tapped
        and query.types_all == ("land",)
        and not query.types_any
    ):
        # Multiple battlefield entrants need one simultaneous transaction.
        # This closed production admits only the uniform tapped-land shape;
        # untapped and nonland groups can require independent entry choices.
        return None
    return FixedLibrarySearchTemplate(
        count=count,
        optional_count=bool(match.group("up_to")),
        query=query,
        destination=destination,
        reveal=bool(match.group("reveal")),
        enters_tapped=enters_tapped,
    )


__all__ = [
    "FIXED_LIBRARY_SEARCH_CAPABILITY_ID",
    "FIXED_LIBRARY_SEARCH_MECHANIC_ID",
    "FIXED_LIBRARY_SEARCH_TO_HAND_MECHANIC_ID",
    "FixedLibrarySearchTemplate",
    "FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID",
    "FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID",
    "FixedCountedLibrarySearchTemplate",
    "counted_search_selector_is_closed",
    "fixed_counted_library_search_effect_template",
    "fixed_library_search_effect_template",
]

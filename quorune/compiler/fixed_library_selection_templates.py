from __future__ import annotations

"""Closed fixed-count library selection and remainder partitions."""

from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Mapping

from ..object_predicate import ObjectQuerySpec
from ..creature_subtypes import CREATURE_SUBTYPES
from .direct_target import DIRECT_NONCREATURE_SUBTYPES
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


FIXED_LIBRARY_SELECTION_CAPABILITY = "library.select.fixed_controller"
FIXED_LIBRARY_SELECTION_MECHANIC = "fixed-library-selection"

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
_PERMANENT_TYPES = tuple(
    sorted(_CARD_TYPES - {"instant", "kindred", "sorcery"})
)
_COLORS = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}
# Literal planeswalker and spell subtype data from pinned CR 205.3j-k.
_PLANESWALKER_SUBTYPES = frozenset('''
ajani aminatou angrath arlinn ashiok bahamut basri bolas calix chandra comet dack
dakkon daretti davriel dellian dihada domri dovin ellywick elminster elspeth estrid
freyalise garruk gideon grist guff huatli jace jared jaya jeska kaito karn kasmina
kaya kiora koth liliana lolth lukka minsc mordenkainen nahiri narset niko nissa
nixilis oko quintorius ral rowan saheeli samut sarkhan serra sivitri sorin szat
tamiyo tasha teferi teyo tezzeret tibalt tyvar ugin urza venser vivien vraska vronos
will windgrace wrenn xenagos yanggu yanling zariel
'''.split())
LIBRARY_SELECTION_SUBTYPES = (CREATURE_SUBTYPES | DIRECT_NONCREATURE_SUBTYPES
    | _PLANESWALKER_SUBTYPES | {'adventure', 'arcane', 'lesson', 'omen', 'saga', 'trap', 'siege'})

_START = re.compile(
    rf"(?P<verb>look at|reveal) the top "
    rf"(?P<count>{FIXED_COUNT_PATTERN}) cards? of your library(?:\.|,\s+then\b)",
    re.IGNORECASE,
)
_REMAINDER = re.compile(
    r"(?P<then>then )?(?:put )?the (?P<remainder>rest(?: of the cards)?|other) "
    r"(?P<destination>into your graveyard|on the bottom of your library"
    r"(?: in (?P<order>any|a random) order)?)\.?$",
    re.IGNORECASE,
)


def _query(**fields: Any) -> dict[str, Any]:
    return ObjectQuerySpec(zones=("library",), **fields).to_dict()


def _term_predicates(term: str) -> tuple[dict[str, Any], ...] | None:
    normalized = " ".join(term.strip().casefold().split())
    normalized = re.sub(r"^(?:a|an|one) ", "", normalized)
    normalized = re.sub(r" cards?$", "", normalized).replace('’', "'")
    if not normalized:
        return None
    if normalized == "historic":
        return (
            _query(types_any=("artifact",)),
            _query(supertypes_all=("legendary",)),
            _query(subtypes_any=("saga",)),
        )
    if normalized == "permanent":
        return (_query(types_any=_PERMANENT_TYPES),)
    if normalized == "nonland permanent":
        return (
            _query(
                types_any=_PERMANENT_TYPES,
                excluded_types=("land",),
            ),
        )
    if normalized == "colorless":
        return (_query(colorless=True),)
    if normalized in _COLORS:
        return (_query(colors_any=(_COLORS[normalized],)),)
    if normalized.startswith("legendary "):
        rest = normalized.removeprefix("legendary ")
        if rest in _CARD_TYPES:
            return (
                _query(
                    supertypes_all=("legendary",),
                    types_any=(rest,),
                ),
            )
        return None
    if normalized.startswith("snow "):
        rest = normalized.removeprefix("snow ")
        if rest == "permanent":
            return (
                _query(
                    supertypes_all=("snow",),
                    types_any=_PERMANENT_TYPES,
                ),
            )
        return None
    if normalized in _CARD_TYPES:
        return (_query(types_any=(normalized,)),)
    if normalized.startswith('non') and normalized[3:] in _CARD_TYPES:
        return (_query(excluded_types=(normalized[3:],)),)
    terms = normalized.split()
    if len(terms) > 1 and len(set(terms)) == len(terms) and all(term in _CARD_TYPES for term in terms):
        return (_query(types_all=tuple(terms)),)
    if normalized.endswith(' creature') and normalized[:-9] in CREATURE_SUBTYPES:
        return (_query(types_any=('creature',), subtypes_any=(normalized[:-9],)),)
    if normalized.startswith('non-') and normalized.endswith(' creature'):
        from ..native_rules import native
        native_excluded_creature_subtype_library_term = native.native_excluded_creature_subtype_library_term

        subtype = native_excluded_creature_subtype_library_term(normalized)
        if subtype in CREATURE_SUBTYPES:
            return (_query(types_any=('creature',), excluded_subtypes=(subtype,)),)
        return None
    if normalized.startswith('non-') and normalized.endswith(' permanent'):
        subtype = normalized[4:-10]
        if subtype in LIBRARY_SELECTION_SUBTYPES:
            return (_query(types_any=_PERMANENT_TYPES, excluded_subtypes=(subtype,)),)
        return None
    if normalized in {'basic', 'legendary', 'snow'}:
        return (_query(supertypes_all=(normalized,)),)
    if normalized == 'basic land':
        return (_query(types_any=('land',), supertypes_all=('basic',)),)
    if terms and terms[0] in _COLORS and len(terms) > 1:
        quality = ' '.join(terms[1:])
        parsed = _term_predicates(quality)
        if parsed is not None and all(not predicate['colors_any'] and predicate['colorless'] is None
                                      for predicate in parsed):
            return tuple({**predicate, 'colors_any': [_COLORS[terms[0]]]} for predicate in parsed)
    if normalized in LIBRARY_SELECTION_SUBTYPES:
        return (_query(subtypes_any=(normalized,)),)
    return None


def _selector_alternatives(
    phrase: str,
    *,
    allow_and: bool = False,
) -> tuple[dict[str, Any], ...] | None:
    normalized = " ".join(phrase.strip().casefold().split())
    normalized = re.sub(r"\bcards?$", "", normalized).strip()
    if normalized == "land or double-faced":
        from ..rules.library_selection_capability_shapes import land_or_double_faced_library_predicates

        return land_or_double_faced_library_predicates()
    if re.fullmatch(r"non[a-z]+, non[a-z]+", normalized):
        excluded = tuple(
            value.removeprefix("non")
            for value in normalized.split(", ")
        )
        if len(set(excluded)) == len(excluded) and all(value in _CARD_TYPES for value in excluded):
            return (_query(excluded_types=excluded),)
        return None
    separators = r",\s*(?:(?:or|and/or)\s+)?|\s+(?:or|and/or)\s+"
    if allow_and:
        separators = r",\s*(?:(?:or|and/or|and)\s+)?|\s+(?:or|and/or|and)\s+"
    terms = tuple(
        term for term in re.split(separators, normalized) if term
    )
    if not terms:
        return None
    predicates: list[dict[str, Any]] = []
    for term in terms:
        parsed = _term_predicates(term)
        if parsed is None:
            return None
        predicates.extend(parsed)
    identities = {repr(value) for value in predicates}
    return tuple(predicates) if len(identities) == len(predicates) else None


@dataclass(frozen=True, slots=True)
class FixedLibrarySelectionEffectTemplate:
    look_count: int
    public_reveal: bool
    selected_reveal: bool
    selection_policy: str
    minimum: int
    maximum: int
    predicate_groups: tuple[tuple[Mapping[str, Any], ...], ...]
    remainder_destination: str
    remainder_order: str
    selected_destination: str='hand'

    def compiled(
        self,
    ) -> tuple[str, tuple[Mapping[str, Any], ...], None, tuple[str, ...]]:
        return (
            "fixed-library-selection-v1",
            (
                {
                    "op": "fixed_library_selection",
                    "player": "$controller",
                    "look_count": self.look_count,
                    "public_reveal": self.public_reveal,
                    "selected_reveal": self.selected_reveal,
                    "selection_policy": self.selection_policy,
                    "minimum": self.minimum,
                    "maximum": self.maximum,
                    "predicate_groups": [
                        [dict(predicate) for predicate in group]
                        for group in self.predicate_groups
                    ],
                    "remainder_destination": self.remainder_destination,
                    "remainder_order": self.remainder_order,
                    **({'schema_version':2,'selected_destination':self.selected_destination} if self.selected_destination!='hand' else {}),
                },
            ),
            None,
            (FIXED_LIBRARY_SELECTION_MECHANIC,),
        )


def _selection_shape(
    text: str,
    *,
    look_count: int,
) -> tuple[
    str,
    int,
    int,
    tuple[tuple[Mapping[str, Any], ...], ...],
    bool,
] | None:
    # Repeated independently quantified cards are slots, before a single union.
    slots = _optional_slots_shape(text)
    if slots is not None:
        return slots
    fixed = re.fullmatch(
        rf"put (?P<count>{FIXED_COUNT_PATTERN}) of "
        r"(?:them|those cards) into your hand(?:\.| and)?",
        text,
        re.IGNORECASE,
    )
    if fixed is not None:
        count = fixed_number(fixed.group("count"))
        if 0 < count <= look_count:
            return "fixed_any", count, count, (), False
        return None
    if look_count == 2 and re.fullmatch(r"put one into your hand(?:\.| and)?", text, re.I):
        return "fixed_any", 1, 1, (), False

    patterns = (
        (
            "optional_one",
            re.compile(
                r"you may reveal (?:a|an|one) (?P<selector>.+?) card "
                r"from among them and put (?:it|that card) into your hand\.?",
                re.IGNORECASE,
            ),
        ),
        (
            "optional_one",
            re.compile(
                r"you may put (?:a|an|one) (?P<selector>.+?) card "
                r"from among them into your hand\.?",
                re.IGNORECASE,
            ),
        ),
        (
            "mandatory_one",
            re.compile(
                r"put (?:a|an|one) (?P<selector>.+?) card "
                r"from among them into your hand(?:\.| and)?",
                re.IGNORECASE,
            ),
        ),
    )
    for policy, pattern in patterns:
        match = pattern.fullmatch(text)
        if match is None:
            continue
        alternatives = _selector_alternatives(match.group("selector"))
        if alternatives is None:
            return None
        minimum = 1 if policy == "mandatory_one" else 0
        return (
            "up_to_matching",
            minimum,
            1,
            (alternatives,),
            "reveal" in text.casefold(),
        )

    bounded = re.fullmatch(
        rf"you may reveal up to (?P<count>{FIXED_COUNT_PATTERN}) "
        r"(?P<selector>.+?) cards from among them and put "
        r"(?:them|the revealed cards) into your hand\.?",
        text,
        re.IGNORECASE,
    )
    if bounded is None:
        bounded = re.fullmatch(
            rf"put up to (?P<count>{FIXED_COUNT_PATTERN}) "
            r"(?P<selector>.+?) cards from among them into your hand"
            r"(?:\.| and)?",
            text,
            re.IGNORECASE,
        )
    if bounded is not None:
        maximum = fixed_number(bounded.group("count"))
        alternatives = _selector_alternatives(
            bounded.group("selector"),
            allow_and=True,
        )
        if alternatives is None or not 0 < maximum <= look_count:
            return None
        return (
            "up_to_matching",
            0,
            maximum,
            (alternatives,),
            "reveal" in text.casefold(),
        )

    any_number = re.fullmatch(
        r"you may (?:reveal|put) any number of (?P<selector>.+?) cards "
        r"from among them(?: and put (?:them|the revealed cards) "
        r"into your hand)?\.?",
        text,
        re.IGNORECASE,
    )
    if any_number is not None:
        alternatives = _selector_alternatives(
            any_number.group("selector"),
            allow_and=True,
        )
        if alternatives is None:
            return None
        return (
            "up_to_matching",
            0,
            look_count,
            (alternatives,),
            "reveal" in text.casefold(),
        )

    all_matching = re.fullmatch(
        r"put all (?P<selector>.+?) cards revealed this way "
        r"into your hand(?:\.| and)?",
        text,
        re.IGNORECASE,
    )
    if all_matching is not None:
        alternatives = _selector_alternatives(
            all_matching.group("selector"),
            allow_and=True,
        )
        if alternatives is None:
            return None
        return "all_matching", 0, look_count, (alternatives,), False

    return _optional_slots_shape(text)


def _optional_slots_shape(
    text: str,
) -> tuple[
    str,
    int,
    int,
    tuple[tuple[Mapping[str, Any], ...], ...],
    bool,
] | None:
    slots = re.fullmatch(
        r"you may (?:reveal|put) (?:a|an) (?P<first>.+?) card "
        r"and/or (?:a|an) (?P<second>.+?) card(?: from among them)? "
        r"(?:and put (?:them|the revealed cards) into your hand|"
        r"from among them into your hand)\.?",
        text,
        re.IGNORECASE,
    )
    if slots is not None:
        groups = tuple(
            _selector_alternatives(slots.group(name))
            for name in ("first", "second")
        )
        if any(group is None for group in groups):
            return None
        return (
            "optional_slots",
            0,
            2,
            tuple(groups),  # type: ignore[arg-type]
            "reveal" in text.casefold(),
        )
    return None


@dataclass(frozen=True, slots=True)
class ChosenTypeLibrarySelectionEffectTemplate:
    def compiled(self):
        from ..rules.library_selection_capability_shapes import chosen_type_library_selection_effect

        return ("chosen-type-library-selection-v5", (chosen_type_library_selection_effect(),), None,
                (FIXED_LIBRARY_SELECTION_MECHANIC,))


@dataclass(frozen=True, slots=True)
class ChosenTypeTopSelectionEffectTemplate:
    may_put_in_graveyard: bool

    def compiled(self):
        from ..rules.library_selection_capability_shapes import chosen_type_top_selection_effect

        return ("chosen-type-top-selection-v6",
                (chosen_type_top_selection_effect(may_put_in_graveyard=self.may_put_in_graveyard),),
                None, (FIXED_LIBRARY_SELECTION_MECHANIC,))


@dataclass(frozen=True, slots=True)
class PrivateFixedTopTakeOrGraveyardEffectTemplate:
    quality: str

    def compiled(self):
        from ..rules.library_selection_capability_shapes import private_fixed_top_take_or_graveyard_effect

        return (
            "private-fixed-top-take-or-graveyard-v1",
            (private_fixed_top_take_or_graveyard_effect(self.quality),),
            None,
            (FIXED_LIBRARY_SELECTION_MECHANIC,),
        )


@dataclass(frozen=True, slots=True)
class PrivateTopLandEntryEffectTemplate:
    may_put_on_bottom: bool = False

    def compiled(self):
        from ..library_battlefield_model import private_top_land_entry_effect

        template = "private-top-land-entry-optional-bottom-v1" if self.may_put_on_bottom else "private-top-land-entry-v1"
        return (template, (private_top_land_entry_effect(may_put_on_bottom=self.may_put_on_bottom),),
                None, (FIXED_LIBRARY_SELECTION_MECHANIC,))


@dataclass(frozen=True, slots=True)
class PrivateTopLandOrHandEffectTemplate:
    def compiled(self):
        from ..library_battlefield_model import private_top_land_or_hand_effect

        return ("private-top-land-or-hand-v1", (private_top_land_or_hand_effect(),),
                None, (FIXED_LIBRARY_SELECTION_MECHANIC,))


@dataclass(frozen=True, slots=True)
class PrivateTopLandOrGoblinEffectTemplate:
    def compiled(self):
        from ..library_battlefield_model import private_top_land_or_goblin_effect

        return ("private-top-land-or-goblin-v1", (private_top_land_or_goblin_effect(),),
                None, (FIXED_LIBRARY_SELECTION_MECHANIC, "cr-111-tokens"))


@dataclass(frozen=True, slots=True)
class RevealedTopHandLifeEffectTemplate:
    repeat: bool = False
    saddled_opponent_branch: bool = False
    gain: bool = False

    def compiled(self):
        from ..rules.repeat_top_hand_life import REPEAT_TOP_HAND_LIFE_MECHANIC, repeat_top_hand_life_effect

        if self.repeat:
            return ("repeat-revealed-top-hand-life-v1", (repeat_top_hand_life_effect(),), None,
                    (FIXED_LIBRARY_SELECTION_MECHANIC, REPEAT_TOP_HAND_LIFE_MECHANIC))
        from ..rules.library_selection_capability_shapes import revealed_top_hand_life_effect

        if self.saddled_opponent_branch:
            return ("revealed-top-hand-life-saddled-branch-v1",
                    (revealed_top_hand_life_effect(saddled_opponent_branch=True, gain=self.gain),), None,
                    (FIXED_LIBRARY_SELECTION_MECHANIC,))
        return ("revealed-top-hand-life-v1", (revealed_top_hand_life_effect(gain=self.gain),), None,
                (FIXED_LIBRARY_SELECTION_MECHANIC,))


@dataclass(frozen=True, slots=True)
class RevealedTopHandOpponentLifeEffectTemplate:
    result: str

    def compiled(self):
        from ..rules.library_selection_capability_shapes import revealed_top_hand_opponent_life_effect

        return ("revealed-top-hand-opponent-life-v1", (revealed_top_hand_opponent_life_effect(self.result),),
                None, (FIXED_LIBRARY_SELECTION_MECHANIC,))


@dataclass(frozen=True, slots=True)
class PrivateHandBottomExileEffectTemplate:
    def compiled(self):
        from ..rules.library_play_partition import private_hand_bottom_exile_effect

        return ("private-hand-bottom-exile-play-v1", (private_hand_bottom_exile_effect(),),
                None, (FIXED_LIBRARY_SELECTION_MECHANIC,))


class FixedTargetPairLibrarySearchTemplate:
    def compiled(self):
        from ..rules.targeted_search_round import MECHANIC, target_pair_search_effect, target_pair_search_schema

        return (
            "target-pair-private-library-search-v1", (target_pair_search_effect(),),
            target_pair_search_schema(), (MECHANIC, "cr-115-targets"),
        )


@dataclass(frozen=True, slots=True)
class RevealedLegendaryTreasureTemplate:
    def compiled(self):
        from ..rules.revealed_legendary_graveyard_treasure import revealed_legendary_treasure_effect

        return ("revealed-legendary-graveyard-treasure-v1", (revealed_legendary_treasure_effect(),),
                None, (FIXED_LIBRARY_SELECTION_MECHANIC,))


def target_player_private_top_search_template(text):
    from ..rules.targeted_search_round import (
        TARGET_PLAYER_MECHANIC, TARGET_PLAYER_TEMPLATE, target_player_search_effect, target_player_search_schema,
    )

    if " ".join(text.casefold().split()) != (
        "target player searches their library for a card, then shuffles and puts that card on top."
    ):
        return None
    return (TARGET_PLAYER_TEMPLATE, (target_player_search_effect(),), target_player_search_schema(),
            (TARGET_PLAYER_MECHANIC, "cr-115-targets"))


@dataclass(frozen=True, slots=True)
class RevealedTopCreatureOrGraveyardTemplate:
    def compiled(self):
        from ..rules.library_selection_capability_shapes import revealed_top_creature_or_graveyard_effect

        return ("revealed-top-creature-or-optional-graveyard-v1", (revealed_top_creature_or_graveyard_effect(),),
                None, (FIXED_LIBRARY_SELECTION_MECHANIC,))


def _private_library_take_all_template(
    result: str, look_count: int,
) -> FixedLibrarySelectionEffectTemplate | None:
    from ..native_rules import native

    if not native.native_private_library_take_all_result(result):
        return None
    return FixedLibrarySelectionEffectTemplate(
        look_count=look_count,
        public_reveal=False,
        selected_reveal=False,
        selection_policy="all_matching",
        minimum=0,
        maximum=look_count,
        predicate_groups=((_query(),),),
        remainder_destination="library_bottom",
        remainder_order="chosen",
    )


def private_reveal_to_top_template(text):
    from ..native_rules import native
    from ..rules.library_selection_capability_shapes import revealed_top_random_bottom_selection

    count_text = native.native_reveal_to_top_library_window(" ".join(text.split()))
    if count_text is None or re.fullmatch(FIXED_COUNT_PATTERN, count_text, re.I) is None:
        return None
    count = fixed_number(count_text)
    if count < 2:
        return None
    return ("private-reveal-matching-to-top-v1", (revealed_top_random_bottom_selection(count),),
            None, (FIXED_LIBRARY_SELECTION_MECHANIC,))


@dataclass(frozen=True, slots=True)
class RevealedPermanentCounterTemplate:
    def compiled(self):
        from ..rules.library_selection_capability_shapes import revealed_permanent_counter_effect

        return ("revealed-permanent-counter-hand-v1", (revealed_permanent_counter_effect(),),
                None, (FIXED_LIBRARY_SELECTION_MECHANIC,))


def fixed_library_selection_effect_template(
    text: str,
) -> (FixedLibrarySelectionEffectTemplate | ChosenTypeLibrarySelectionEffectTemplate
      | ChosenTypeTopSelectionEffectTemplate | PrivateTopLandEntryEffectTemplate | PrivateTopLandOrHandEffectTemplate
      | PrivateTopLandOrGoblinEffectTemplate | RevealedTopHandLifeEffectTemplate
      | PrivateFixedTopTakeOrGraveyardEffectTemplate | PrivateHandBottomExileEffectTemplate
      | RevealedLegendaryTreasureTemplate | RevealedTopCreatureOrGraveyardTemplate
      | RevealedPermanentCounterTemplate | None):
    """Lower one complete fixed self-library hand/remainder instruction."""
    from ..native_rules import native

    normalized = " ".join(text.split())
    if normalized[:20].casefold().startswith("reveal the top six "):
        role = native.native_top_six_graveyard(normalized)
        if role == "enchantment_hand":
            return FixedLibrarySelectionEffectTemplate(
                6, True, False, "up_to_matching", 0, 3,
                ((_query(types_any=("enchantment",)),),), "graveyard", "chosen",
            )
        if role == "permanent_entry_then_hand":
            return RevealedPermanentCounterTemplate()

    if partition := native.private_hand_top_text(normalized):
        count, destination = partition
        return FixedLibrarySelectionEffectTemplate(
            count, False, False, "fixed_any", 1, 1, (), destination, "chosen",
        )

    if native.native_revealed_top_creature_or_graveyard_text(" ".join(text.split())):
        return RevealedTopCreatureOrGraveyardTemplate()

    if " ".join(text.split()).casefold() == (
        "reveal the top four cards of your library. put any number of legendary cards from among them "
        "into your hand and the rest into your graveyard. create a treasure token for each card "
        "put into your graveyard this way."
    ):
        return RevealedLegendaryTreasureTemplate()

    from .three_subtype_library import three_subtype_library_selection

    if three_subtypes := three_subtype_library_selection(text):
        return three_subtypes

    normalized = " ".join(text.strip().split())
    if normalized.casefold() == (
        "look at the top three cards of your library. put one of them into your hand, "
        "put one of them on the bottom of your library, and exile one of them. "
        "you may play the exiled card this turn."
    ):
        return PrivateHandBottomExileEffectTemplate()
    if normalized.casefold() == (
        "look at the top three cards of your library. "
        "you may reveal a creature card of the chosen type from among them and put it into your hand. "
        "put the rest on the bottom of your library in a random order."
    ):
        return ChosenTypeLibrarySelectionEffectTemplate()
    return _normalized_top_selection(normalized)


def _normalized_top_selection(
    normalized: str,
) -> (FixedLibrarySelectionEffectTemplate | ChosenTypeLibrarySelectionEffectTemplate
      | ChosenTypeTopSelectionEffectTemplate | PrivateTopLandEntryEffectTemplate | PrivateTopLandOrHandEffectTemplate
      | PrivateTopLandOrGoblinEffectTemplate | RevealedTopHandLifeEffectTemplate
      | PrivateFixedTopTakeOrGraveyardEffectTemplate | PrivateHandBottomExileEffectTemplate
      | RevealedLegendaryTreasureTemplate | RevealedTopCreatureOrGraveyardTemplate
      | RevealedPermanentCounterTemplate | None):
    top = normalized.casefold()
    top_land = "look at the top card of your library. if it's a land card, you may put it onto the battlefield tapped."
    normalized_top = top.replace("’", "'")
    bottom_unselected = re.fullmatch(
        r"look at the top card of your library\. if it's a (?P<quality>creature or planeswalker) card, "
        r"you may reveal it and put it into your hand\. "
        r"if you don't put the card into your hand, put it on the bottom of your library\.",
        normalized_top,
    )
    if bottom_unselected:
        alternatives = _selector_alternatives(bottom_unselected["quality"])
        if not alternatives:
            return None
        return FixedLibrarySelectionEffectTemplate(
            look_count=1, public_reveal=False, selected_reveal=True,
            selection_policy="up_to_matching", minimum=0, maximum=1,
            predicate_groups=(alternatives,), remainder_destination="library_bottom", remainder_order="chosen",
        )
    optional_fixed_top = re.fullmatch(
        r"look at the top card of your library\. if it's a (?P<quality>land|creature|zombie) card, "
        r"you may reveal it and put it into your hand\. "
        r"if you don't put the card into your hand, you may put it into your graveyard\.",
        normalized_top,
    )
    if optional_fixed_top is not None:
        return PrivateFixedTopTakeOrGraveyardEffectTemplate(optional_fixed_top["quality"])
    hand_reveal = "reveal the top card of your library and put that card into your hand. "
    if normalized_top == hand_reveal + "each opponent loses life equal to that card's mana value.":
        return RevealedTopHandOpponentLifeEffectTemplate("lose_life_each_opponent")
    if normalized_top == (
        "reveal the top card of your library and put it into your hand. "
        "each opponent loses x life and you gain x life, where x is that card's mana value."
    ):
        return RevealedTopHandOpponentLifeEffectTemplate("drain_each_opponent")
    if normalized_top == hand_reveal + (
        "you lose life equal to its mana value. you may repeat this process any number of times."
    ):
        return RevealedTopHandLifeEffectTemplate(repeat=True)
    if normalized_top == (
        "reveal the top card of your library and put it into your hand. "
        "you lose life equal to that card's mana value if this creature isn't saddled. "
        "otherwise, each opponent loses that much life."
    ):
        return RevealedTopHandLifeEffectTemplate(saddled_opponent_branch=True)
    if normalized_top in (
        hand_reveal + "you lose life equal to its mana value.",
        hand_reveal + "you lose life equal to that card's mana value.",
    ):
        return RevealedTopHandLifeEffectTemplate()
    if normalized_top in (
        hand_reveal + "you gain life equal to its mana value.",
        hand_reveal + "you gain life equal to that card's mana value.",
    ):
        return RevealedTopHandLifeEffectTemplate(gain=True)
    if normalized_top == top_land:
        return PrivateTopLandEntryEffectTemplate()
    if normalized_top in (
        top_land + " if you don't put the card onto the battlefield, put it into your hand.",
        top_land + " otherwise, put it into your hand.",
    ):
        return PrivateTopLandOrHandEffectTemplate()
    if normalized_top == (
        top_land + " if you didn't put a card onto the battlefield this way, create a 1/1 red goblin creature token."
    ):
        return PrivateTopLandOrGoblinEffectTemplate()
    if normalized_top == top_land + " if you don't put the card onto the battlefield, you may put it on the bottom of your library.":
        return PrivateTopLandEntryEffectTemplate(may_put_on_bottom=True)
    if top == (
        "look at the top card of your library. if it's a creature card of the chosen type, "
        "you may reveal it and put it into your hand."
    ):
        return ChosenTypeTopSelectionEffectTemplate(may_put_in_graveyard=False)
    if top == (
        "look at the top card of your library. if it's a card of the chosen type, "
        "you may reveal it and put it into your hand. "
        "if you don't put the card into your hand, you may put it into your graveyard."
    ):
        return ChosenTypeTopSelectionEffectTemplate(may_put_in_graveyard=True)
    if normalized.casefold() == (
        "choose two target players. each of them searches their library for a card, "
        "then shuffles and puts that card on top."
    ):
        return FixedTargetPairLibrarySearchTemplate()
    from .targeted_library_exile_templates import targeted_library_exile_template
    exile_search = targeted_library_exile_template(normalized)
    if exile_search is not None:return exile_search
    from .target_library_inspection_templates import target_library_inspection_template
    targeted = target_library_inspection_template(normalized)
    if targeted is not None:return targeted
    top_exile=re.fullmatch(rf'Look at the top (?P<count>{FIXED_COUNT_PATTERN}) cards of your library\. '
        r'You may put one of those cards back on top of your library\. Exile the rest\.?',normalized,re.I)
    if top_exile is not None:
        count=fixed_number(top_exile['count'])
        if count<=0:return None
        return FixedLibrarySelectionEffectTemplate(count,False,False,'up_to_any',0,1,
            (),'exile','chosen','library_top')
    start = _START.match(normalized)
    if start is None:
        return None
    count = fixed_number(start["count"])
    if start["verb"].casefold() == "look at":
        take_all = _private_library_take_all_template(normalized[start.end():].strip(), count)
        if take_all is not None:
            return take_all
    remainder = _REMAINDER.search(normalized)
    if remainder is None or start.end() > remainder.start():
        return None
    selection_text = normalized[start.end() : remainder.start()].strip()
    shape = _selection_shape(
        selection_text,
        look_count=fixed_number(start.group("count")),
    )
    if shape is None:
        return None
    policy, minimum, maximum, groups, selected_reveal = shape
    if (remainder.group("remainder").casefold() == "other"
            and (policy != "fixed_any" or minimum != maximum
                 or fixed_number(start.group("count")) - maximum != 1)):
        return None
    destination_text = remainder.group("destination").casefold()
    destination = (
        "graveyard"
        if destination_text == "into your graveyard"
        else "library_bottom"
    )
    raw_order = (remainder.group("order") or "any").casefold()
    order = "random" if raw_order == "a random" else "chosen"
    return FixedLibrarySelectionEffectTemplate(
        look_count=fixed_number(start.group("count")),
        public_reveal=start.group("verb").casefold() == "reveal",
        selected_reveal=selected_reveal,
        selection_policy=policy,
        minimum=minimum,
        maximum=maximum,
        predicate_groups=groups,
        remainder_destination=destination,
        remainder_order=order,
    )


__all__ = [
    "FIXED_LIBRARY_SELECTION_CAPABILITY",
    "FIXED_LIBRARY_SELECTION_MECHANIC",
    "FixedLibrarySelectionEffectTemplate",
    "fixed_library_selection_effect_template",
]

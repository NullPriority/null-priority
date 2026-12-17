from __future__ import annotations

"""Correlated subtype sets from pinned CR205.3, independent of card identity."""

from collections.abc import Iterable
from types import MappingProxyType
from .basic_land_types import LAND_SUBTYPES
from .creature_subtypes import CREATURE_SUBTYPES


# CR 205.2a. The Commander profile's card pool uses a subset of these types.
CARD_TYPES = (
    "artifact", "battle", "conspiracy", "creature", "dungeon", "enchantment", "instant",
    "kindred", "land", "phenomenon", "plane", "planeswalker", "scheme", "sorcery", "vanguard",
)
CARD_SUPERTYPES = frozenset({"basic", "legendary", "ongoing", "snow", "world"})
ARTIFACT_SUBTYPES=frozenset('attraction blood bobblehead book clue contraption equipment food fortification gold '
    'incubator infinity junk lander map mutagen powerstone spacecraft stone treasure vehicle vibranium'.split())
MOUNT_VEHICLE_SUBTYPES = ("mount", "vehicle")
ENCHANTMENT_SUBTYPES=frozenset('aura background cartouche case class curse plan role room rune saga shard shrine'.split())
PLANESWALKER_SUBTYPES=frozenset('ajani aminatou angrath arlinn ashiok bahamut basri bolas calix chandra comet dack '
    'dakkon daretti davriel dellian dihada domri dovin ellywick elminster elspeth estrid freyalise garruk gideon grist '
    'guff huatli jace jared jaya jeska kaito karn kasmina kaya kiora koth liliana lolth lukka minsc mordenkainen '
    'nahiri narset niko nissa nixilis oko quintorius ral rowan saheeli samut sarkhan serra sivitri sorin szat tamiyo '
    'tasha teferi teyo tezzeret tibalt tyvar ugin urza venser vivien vraska vronos will windgrace wrenn xenagos '
    'yanggu yanling zariel'.split())
SPELL_SUBTYPES=frozenset('adventure arcane lesson omen trap'.split())
CARD_TYPE_SUBTYPES = MappingProxyType({
    "artifact": ARTIFACT_SUBTYPES,
    "enchantment": ENCHANTMENT_SUBTYPES,
    "land": LAND_SUBTYPES,
    "planeswalker": PLANESWALKER_SUBTYPES,
    "battle": frozenset({"siege"}),
    "instant": SPELL_SUBTYPES,
    "sorcery": SPELL_SUBTYPES,
    "creature": CREATURE_SUBTYPES,
    "kindred": CREATURE_SUBTYPES,
})


# CR 205.3n. Spaces within these names are part of one subtype.
PLANAR_SUBTYPES = frozenset(
    "the abyss|alara|alfava metraxis|amonkhet|androzani minor|antausia|apalapucia|arcavios|"
    "arkhos|avishkar|azgol|belenon|bolas's meditation realm|capenna|cridhe|the dalek asylum|"
    "darillium|dominaria|earth|echoir|eldraine|equilor|ergamon|fabacin|fiora|gallifrey|"
    "gargantikar|gobakhan|horsehead nebula|ikoria|innistrad|iquatana|ir|ixalan|kaldheim|"
    "kamigawa|kandoka|karsus|kephalai|kinshala|kolbahan|kylem|kyneth|the library|lorwyn|"
    "luvion|mars|mercadia|mirrodin|moag|mongseng|moon|muraganda|necros|new earth|"
    "new phyrexia|outside mutter's spiral|phyrexia|pyrulea|rabiah|rath|ravnica|regatha|"
    "segovia|serra's realm|shadowmoor|shandalar|shenmeng|skaro|spacecraft|tarkir|theros|"
    "time|trenzalore|ulgrotha|unknown planet|valla|vryn|wildfire|xerex|zendikar|zhalfir".split("|")
)

# Compiler and admission consumers use the narrower CARD_TYPE_SUBTYPES.
# The layer evaluator needs all current terms, including non-Commander ones.
CORRELATED_CARD_TYPE_SUBTYPES = MappingProxyType({
    **CARD_TYPE_SUBTYPES,
    # CR 205.3r. Known empty domains must be distinguishable from missing data.
    "conspiracy": frozenset(),
    "phenomenon": frozenset(),
    "scheme": frozenset(),
    "vanguard": frozenset(),
    "plane": PLANAR_SUBTYPES,
    "dungeon": frozenset({"undercity"}),
    "artifact": ARTIFACT_SUBTYPES.union({"communicator", "heartwood"}),
    "planeswalker": PLANESWALKER_SUBTYPES.union({
        "arzakon", "dyfed", "feroz", "greensleeves", "sifa", "thomil", "worzel",
    }),
})


def validate_planar_subtypes(subtypes: Iterable[str], card_types: Iterable[str]) -> None:
    """CR 311.3 applies to the combined result of a type change."""
    if any(kind.casefold() == "plane" for kind in card_types):
        terms = {term.casefold().replace("’", "'") for term in subtypes}
        if len(terms) > 1 or not terms.issubset(PLANAR_SUBTYPES):
            raise ValueError("Expected a single recognized planar subtype")


def subtype_terms(suffix: str, card_types: set[str]) -> set[str]:
    """Split a single active Oracle type line, retaining compound terms."""
    words = suffix.casefold().replace("’", "'").split()
    if not words:
        return set()
    # A standalone empty family cannot supply any printed subtype. Preserve
    # the ordinary parser for mixed lines with another contributing family.
    if card_types == {"dungeon"} and " ".join(words) not in CORRELATED_CARD_TYPE_SUBTYPES["dungeon"]:
        raise ValueError("Expected a recognized dungeon subtype")
    if card_types and not any(CORRELATED_CARD_TYPE_SUBTYPES[kind] for kind in card_types):
        raise ValueError("This card type has no subtypes")
    if "plane" in card_types:
        # CR 311.3. Validate the entire phrase, never its individual words.
        term = " ".join(words)
        validate_planar_subtypes({term}, card_types)
        return {term}
    if not card_types.intersection({"creature", "kindred"}):
        return set(words)
    result = set()
    index = 0
    while index < len(words):
        pair = " ".join(words[index:index + 2])
        if index + 1 < len(words) and pair in CREATURE_SUBTYPES:
            result.add(pair)
            index += 2
        else:
            result.add(words[index])
            index += 1
    return result


def correlated_subtypes(subtypes: Iterable[str], card_types: Iterable[str]) -> set[str]:
    card_types = tuple(card_types)
    allowed = frozenset().union(*(
        CORRELATED_CARD_TYPE_SUBTYPES.get(kind.casefold(), frozenset()) for kind in card_types
    ))
    result = {word for word in subtypes if word.casefold().replace("’", "'") in allowed}
    # set_types consumes this result before replacing the previous family.
    validate_planar_subtypes(result, card_types)
    return result

from __future__ import annotations

"""Fixed self-library inspection whose selected permanents use owned entry."""

from . import regex_working_set as re

from ..mana_value_limit import ManaValueLimitSpec
from ..library_battlefield_model import (
    BUDGETED_NONLAND_ENTRY_VERSION, budgeted_nonland_entry_effect,
    LIBRARY_REVEALED_ENTRY_FOLLOWUP_VERSION, LIBRARY_SHUFFLE_REMAINDER, validate_library_battlefield_effect,
    land_count_creature_entry_effect, public_revealed_land_graveyard_effect, random_revealed_creature_entry_effect,
    PRIVATE_CREATURE_ENTRY_COUNTER_VERSION, private_creature_entry_counter_effect,
)
from ..native_rules import native
from .fixed_library_selection_templates import fixed_library_selection_effect_template
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from .oracle_source_text import without_ability_word_label


_RANDOM_REVEALED_CREATURE = re.compile(
    rf"Reveal the top (?P<count>{FIXED_COUNT_PATTERN}|thirteen) cards? of your library\. "
    r"Put a random creature card from among them onto the battlefield\. "
    r"Put the rest on the bottom of your library in a random order\.?", re.I,
)

_REVEALED_LAND_GRAVEYARD = re.compile(
    rf"Reveal the top (?P<count>{FIXED_COUNT_PATTERN}) cards? of your library\. "
    r"You may put a land card from among them onto the battlefield tapped\. "
    r"Put the rest into your graveyard\.", re.I,
)


_LAND_COUNT_CREATURE = re.compile(
    r"Look at the top (?:six|6) cards of your library\. "
    r"You may reveal a creature card with mana value less than or equal to the number of lands you control "
    r"from among them and put it onto the battlefield\. Put the rest on the bottom in a random order\.",
    re.I,
)


_BUDGETED_NONLAND_ENTRY = re.compile(
    rf"Look at the top (?P<count>{FIXED_COUNT_PATTERN}) cards of your library\. "
    r"Put any number of nonland permanent cards with total mana value (?P<budget>0|[1-9][0-9]*) or less "
    r"from among them onto the battlefield\. "
    r"Put the rest on the bottom of your library in a random order\.?",
    re.I,
)


def library_battlefield_selection_effect_template(text):
    material=without_ability_word_label(' '.join(text.strip().split()))
    if material is None or re.search(r'\btapped and attacking\b',material,re.I):return None
    if budgeted := _BUDGETED_NONLAND_ENTRY.fullmatch(material):
        count = fixed_number(budgeted["count"])
        budget = int(budgeted["budget"])
        if 1 <= count <= 20 and 0 <= budget <= 20:
            return (
                f"budgeted-nonland-battlefield-entry-v{BUDGETED_NONLAND_ENTRY_VERSION}",
                (budgeted_nonland_entry_effect(count, budget),),
                None,
                ("fixed-library-selection",),
            )
        return None
    if subtype := native.native_revealed_land_hand_subtype(material):
        from ..rules.revealed_land_hand import descriptor

        try:
            split = descriptor(subtype)
        except ValueError:
            return None
        return "public-revealed-land-hand-v47", (split,), None, ("fixed-library-selection",)
    if land := _REVEALED_LAND_GRAVEYARD.fullmatch(material):
        count = fixed_number(land["count"])
        if 1 <= count <= 10:
            return ("public-revealed-land-graveyard-v32", (public_revealed_land_graveyard_effect(count),),
                    None, ("fixed-library-selection",))
        return None
    if _LAND_COUNT_CREATURE.fullmatch(material):
        return ("private-land-count-creature-entry-v30", (land_count_creature_entry_effect(),), None,
                ("fixed-library-selection",))
    if random_entry := _RANDOM_REVEALED_CREATURE.fullmatch(material):
        count_text = random_entry["count"].casefold()
        count = 13 if count_text == "thirteen" else fixed_number(count_text)
        if count:
            return ("library-random-revealed-creature-entry-v28",
                    (random_revealed_creature_entry_effect(count),), None, ("fixed-library-selection",))
    if followup := _revealed_creature_entry_followup(material):
        return followup
    if native.native_private_creature_entry_counter_text(material):
        return (f"private-creature-entry-counters-v{PRIVATE_CREATURE_ENTRY_COUNTER_VERSION}",
                (private_creature_entry_counter_effect(),), None, ("fixed-library-selection",))
    destinations=list(re.finditer(r'onto the battlefield(?P<tapped> tapped)?',material,re.I))
    if len(destinations)!=1:return None
    destination=destinations[0]
    limits=list(re.finditer(r' with mana value (?P<limit>0|[1-9][0-9]*) or less',material,re.I))
    if len(limits)>1:return None
    limit=ManaValueLimitSpec(int(limits[0]['limit'])) if limits else None
    if limits and (limits[0].start()<material.find('.') or limits[0].end()>destination.start()):return None
    proxy=re.sub(r' with mana value (?:0|[1-9][0-9]*) or less','',material,flags=re.I)
    proxy=re.sub(r'onto the battlefield(?: tapped)?','into your hand',proxy,flags=re.I)
    proxy=re.sub(r'Put all (.+?) cards from among them into your hand',
        r'Put all \1 cards revealed this way into your hand',proxy,flags=re.I)
    # Both alternatives share the trailing creature-card requirement.
    proxy = proxy.replace("a Klingon or Warrior creature card", "a Klingon creature or Warrior creature card")
    fixed=fixed_library_selection_effect_template(proxy)
    if fixed is None:return None
    effect={**fixed.compiled()[1][0],'schema_version':3,'selected_destination':'battlefield',
        'entry_tapped':bool(destination['tapped']),'mana_value_limit':limit.to_dict() if limit else None}
    try:validate_library_battlefield_effect(effect)
    except (TypeError,ValueError,KeyError):return None
    return 'library-battlefield-selection-v3',(effect,),None,('fixed-library-selection',)


def _revealed_creature_entry_followup(text: str):
    match = re.fullmatch(
        r"(?P<reveal>Reveal the top ten cards of your library\.) "
        r"Put a creature card from among them onto the battlefield with three \+1/\+1 counters on it\. "
        r"It gains hexproof until your next turn\. Then shuffle\.?", text, re.I,
    )
    if match is None:
        return None
    selection = fixed_library_selection_effect_template(
        f"{match['reveal']} Put a creature card from among them into your hand. "
        "Put the rest on the bottom of your library in a random order."
    )
    if selection is None:
        return None
    _, (base,), _, mechanics = selection.compiled()
    effect = {**base, "schema_version": LIBRARY_REVEALED_ENTRY_FOLLOWUP_VERSION, "selected_destination": "battlefield",
              "entry_tapped": False, "mana_value_limit": None, "remainder_destination": LIBRARY_SHUFFLE_REMAINDER,
              "entry_followup": {"counters": 3}}
    validate_library_battlefield_effect(effect)
    return "library-revealed-creature-entry-followup-v4", (effect,), None, mechanics

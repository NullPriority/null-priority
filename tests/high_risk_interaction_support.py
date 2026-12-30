from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable
import unittest

from common import DB_PATH
from common import minimal_card_record
from quorune.card_programs import CardProgram, bind_card_program_runtime
from quorune.card_programs.adapters import (
    compile_best_available_card_program,
)
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.unlock_frontier import analyze_card_unlocks
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry


Pair = tuple[str, str]
CONDITIONAL_DRAW_STEP_REPLACEMENT = (
    "If you would begin your draw step while you have three or more cards in hand, skip that step instead."
)


@dataclass(frozen=True, slots=True)
class _Witness:
    name: str
    type_line: str
    oracle_text: str
    mana_cost: str = ""
    keywords: tuple[str, ...] = ()
    power: str | None = None
    toughness: str | None = None
    loyalty: str | None = None


_WITNESSES = {
    "entry-copy-target-boundary": _Witness(
        "Generic Entry Copy Target Boundary Fixture",
        "Creature — Shapeshifter",
        "You may have this creature enter as a copy of any creature on the battlefield.\n"
        "{1}: Put a +1/+1 counter on target creature with the chosen name.",
        "{2}{U}",
        power="2",
        toughness="2",
    ),
    "discard-multiple-damage-boundary": _Witness(
        "Generic Discard Damage Boundary Fixture",
        "Artifact",
        "{1}: Target opponent discards two cards and loses 4 life.\n"
        "{X}, {T}: This artifact deals X damage to "
        "target creature and 1 damage to target opponent.",
        "{2}",
    ),
    "bound-effect-replacement-boundary": _Witness(
        'Generic Bound Effect Replacement Boundary Fixture',
        'Artifact',
        'As this artifact enters, you may pay any amount of life. '
        'This artifact enters with that many charge counters on it.\n'
        '{1}: Untap target creature. It gains flying until end of turn.',
        '{2}',
    ),
    "temporary-target-replacement-boundary": _Witness(
        "Generic Temporary Target Replacement Boundary Fixture",
        "Artifact",
        "As this artifact enters, you may pay any amount of life. "
        "This artifact enters with that many charge counters on it.\n"
        "{1}: Target creature gains protection from artifacts until end of turn.",
        "{2}",
    ),
    "reanimation-saga-boundary": _Witness(
        "Generic Reanimation Saga Boundary Fixture",
        "Enchantment — Saga",
        "Read ahead (Choose a chapter and start with that many lore counters. "
        "Add one after your draw step. Skipped chapters don't trigger. "
        "Sacrifice after III.)\n"
        "I — Target opponent reveals their hand. You choose a creature card "
        "from it. That player discards that card.\n"
        # The fixed search is supported. A dynamic name keeps this witness
        # explicitly outside the represented chapter body contract.
        "II — Search your library for a card with the same name as that card, "
        "put that card into your hand, "
        "then shuffle. You lose 3 life.\n"
        "III — Put target creature card from a graveyard onto the battlefield "
        "under your control.",
        "{3}{B}{B}",
        ("Read Ahead",),
    ),
    "reanimation-conditional-boundary": _Witness(
        "Generic Conditional Reanimation Boundary Fixture",
        "Sorcery",
        "This spell costs {2} less to cast if it targets an attacking creature "
        "that dealt damage this turn.\n"
        "Put target creature card from a graveyard onto the battlefield under "
        "your control.\n"
        "Spell mastery — If there are two or more instant and/or sorcery cards in your "
        "graveyard, that creature enters with two additional +1/+1 counters "
        "on it.",
        "{4}{B}",
        ("Spell mastery",),
    ),
    "reanimation-multiple-target-boundary": _Witness(
        'Generic Aggregate Mana Value Reanimation Boundary Fixture',
        'Sorcery',
        'Return up to three target creature cards with total mana value 1 or less from your graveyard to the battlefield.\n'
        'Forecast — {5}{W}, Reveal this card from your hand: Return target creature card with mana value 1 or less from your graveyard to the battlefield. (Activate only during your upkeep and only once each turn.)',
        '{2}{W}',
        keywords=('Forecast',),
    ),
    "fixed-query-grant-entry-replacement": _Witness(
        "Generic Query Grant Entry Replacement Fixture",
        "Enchantment",
        "As this enchantment enters, sacrifice all lands you control.\n"
        'Lands you control have "{T}: Add two mana of any one color."',
        "{2}",
    ),
    # Mandatory one-color/type entry choices are supported. Compound choices
    # retain these independent exclusion pairs without altering their assertions.
    "restricted-mana-replacement-boundary": _Witness(
        "Generic Restricted Mana Replacement Boundary Compound Entry Boundary Fixture",
        "Artifact",
        "As this artifact enters, choose two creature types.\n"
        "{T}: Add {G}. Spend this mana only to cast an Elemental spell or "
        "activate an ability of an Elemental.",
        "{2}",
    ),
    "dynamic-self-entry-replacement-boundary": _Witness(
        "Generic Dynamic Self Entry Replacement Boundary Compound Entry Boundary Fixture",
        "Artifact",
        "As this artifact enters, choose two colors.\n"
        "This artifact enters with X charge counters on it.",
        "{X}",
    ),
    "fixed-characteristic-set-regeneration": _Witness(
        "Generic Fixed Characteristic Set Regeneration Boundary Fixture",
        "Sorcery",
        "Destroy all creatures with the chosen name. They can't be regenerated. "
        "Draw a card for each creature destroyed this way.\n"
        "Cycling {3}{B}{B}\n"
        "When you cycle this card, all creatures get -2/-2 until end of turn.",
        "{6}{B}{B}",
        ("Cycling",),
    ),
    "saga-chapter-boundary": _Witness(
        "Generic Saga Chapter Boundary Fixture",
        "Enchantment — Saga",
        "I — Draw a card.\n"
        "II — Exile the top card of your library. You may play that card this turn.\n"
        "III — Mill three cards.\n"
        "IV — Each opponent sacrifices a creature of their choice.\n"
        "V — Creatures you control get +1/+1 and gain flying until end of turn.\n"
        "VI — Exile all graveyards.\n"
        "VII — Put a +1/+1 counter on each of up to two target creatures.\n"
        "VIII — Choose a card name.\n"
        "IX — Exile target permanent.\n"
        "X — Return target creature to its owner's hand.\n"
        "Creatures you control have flying.\n"
        "Creatures you control with no abilities get +1/+1.\n"
        "As long as you've drawn two or more cards this turn, creatures "
        "you control get +1/+1.\n"
        # Token multiplication is supported. Its conditional replacement still needs ordering.
        "If one or more tokens would be created under your control, twice "
        "that many of those tokens are created instead unless you control an artifact.",
        "{2}",
    ),
    "saga-attached-boundary": _Witness(
        "Generic Attached Saga Boundary Fixture",
        "Enchantment — Aura Saga",
        "Enchant creature\n"
        "I — Draw a card.\n"
        "II — Choose a card name.\n"
        "Enchanted creature gets +1/+1.",
        "{2}",
        ("Enchant",),
    ),
    "saga-query-boundary": _Witness(
        "Generic Query Saga Boundary Fixture",
        "Enchantment Creature — Saga Spirit",
        "I — Draw a card.\n"
        "II — Choose a card name.\n"
        "This creature gets +1/+1 for each creature you control.",
        "{2}",
        power="1",
        toughness="1",
    ),
    "changeling-saga-boundary": _Witness(
        "Generic Changeling Saga Boundary Fixture",
        "Enchantment — Saga",
        "I — Create a 2/2 blue Shapeshifter creature token with changeling.\n"
        "II — Any number of target Shapeshifter creatures you control have "
        "base power and toughness 4/4.\n"
        "III — Choose up to one target creature or planeswalker. Each "
        "creature with power 4 or greater you control deals damage equal to "
        "its power to that permanent.",
        "{1}{G}{U}",
        ("Changeling",),
    ),
    "floating-shield": _Witness(
        "Generic Floating Shield Compound Entry Boundary Fixture",
        "Enchantment — Aura",
        "Enchant creature\n"
        "As this Aura enters, choose two colors.\n"
        "Enchanted creature has protection from the chosen color. This "
        "effect doesn't remove this Aura.\n"
        "Enchanted creature has all activated abilities of creature cards in your graveyard.\n"
        "{1}: Attach this Aura to target creature.\n"
        "Sacrifice this Aura: Target creature gains protection from the "
        "chosen color until end of turn.",
        "{2}{W}",
        ("Enchant",),
    ),
    # The ordinary single-type sacrifice is supported. This boundary requires
    # a separate payment for each of two entry designations.
    "etchings-of-the-chosen": _Witness(
        "Generic Etchings Of The Chosen Compound Entry Boundary Fixture",
        "Enchantment",
        "As this enchantment enters, choose two creature types.\n"
        "Creatures you control of either chosen type get +1/+1.\n"
        "{1}, Sacrifice a creature of each of the chosen types: Target creature you "
        "control gains indestructible until end of turn. (Damage and effects "
        'that say "destroy" don\'t destroy it.)',
        "{1}{W}{B}",
    ),
    "simple-aura-declaration-boundary": _Witness(
        "Generic Simple Aura Declaration Boundary Fixture",
        "Enchantment — Aura",
        "Enchant creature\n"
        "{1}: Attach this Aura to target creature.\n"
        "Enchanted creature can't be blocked by creatures with deathtouch.",
        "{1}{U}",
        ("Enchant",),
    ),
    "typed-floating-shield": _Witness(
        "Generic Typed Floating Shield Compound Entry Boundary Fixture",
        "Enchantment — Aura",
        "Enchant creature or Vehicle\n"
        "As this Aura enters, choose two colors.\n"
        "Enchanted creature has protection from the chosen color. This "
        "effect doesn't remove this Aura.\n"
        "Enchanted creature has all activated abilities of creature cards in your graveyard.\n"
        "Sacrifice this Aura: Target creature gains protection from the "
        "chosen color until end of turn.",
        "{2}{W}",
        ("Enchant",),
    ),
    "typed-aura-declaration-boundary": _Witness(
        "Generic Typed Aura Declaration Boundary Fixture",
        "Enchantment — Aura",
        "Enchant creature or Vehicle\n"
        "Enchanted creature can't be blocked by creatures with deathtouch.",
        "{1}{U}",
        ("Enchant",),
    ),
    "attached-declaration-damage-prevention": _Witness(
        "Generic Attached Declaration Damage Prevention Boundary Fixture",
        "Enchantment — Aura",
        "Enchant creature\n"
        "Enchanted creature gets +1/+1.\n"
        "Sacrifice this Aura: The next time a source of your choice with "
        "mana value greater than the number of creatures you control would "
        "deal damage to enchanted creature this turn, prevent that damage.",
        "{1}{W}",
        ("Enchant",),
    ),
    "starforged-sword": _Witness(
        'Generic Equipment Replacement Ordering Boundary',
        'Artifact — Equipment',
        'Equipped creature gets +3/+3 and loses flying.\n'
        "If equipped creature would die, put it on top of its owner's library instead.\n"
        'Equip {3}',
        '{4}',
        keywords=('Equip',),
    ),
    "stoneforge-masterwork": _Witness(
        "Generic Equip Chosen Name Continuous Boundary Fixture",
        "Artifact — Equipment",
        "Equipped creature gets +1/+1 for each other creature you control "
        "with the chosen name.\nEquip {2}",
        "{1}",
        ("Equip",),
    ),
    "restricted-equip-continuous-boundary": _Witness(
        "Generic Restricted Equip Continuous Boundary Fixture",
        "Artifact \N{EM DASH} Equipment",
        "Equipped creature gets +1/+1 for each other creature you control "
        "with the chosen name.\n"
        "Equip Human {3}",
        "{4}",
        ("Equip",),
    ),
    "equip-open-ability-duration-boundary": _Witness(
        "Generic Equip Unrepresented Ability Duration Boundary Fixture",
        "Artifact — Equipment",
        "{3}, Sacrifice another artifact: Equipped creature gains all activated abilities of target creature "
        "until end of turn.\n"
        "Equip {1}",
        "{1}{R}",
        ("Equip",),
    ),
    "soratami-cloud-chariot": _Witness(
        "Soratami Cloud Chariot",
        "Artifact",
        "{2}: Target creature you control gains flying until end of turn.\n"
        "{2}: Prevent all combat damage that would be dealt to and dealt by "
        "target creature you control this turn.",
        "{5}",
    ),
    "prismatic-circle": _Witness(
        "Generic Prismatic Circle Compound Entry Boundary Fixture",
        "Enchantment",
        "Cumulative upkeep {1}\n"
        "As this enchantment enters, choose two colors.\n"
        "{1}: The next time a source of your choice of one of the chosen colors would "
        "deal damage to you this turn, prevent that damage.",
        "{2}{W}",
        ("Cumulative upkeep",),
    ),
    "fixed-life-upkeep-prevention": _Witness(
        "Generic Fixed Life Upkeep Prevention Compound Entry Boundary Fixture",
        "Enchantment",
        "Cumulative upkeep—Pay 2 life.\n"
        "As this enchantment enters, choose two colors.\n"
        "{1}: The next time a source of your choice of one of the chosen colors would "
        "deal damage to you this turn, prevent that damage.",
        "{2}{W}",
        ("Cumulative upkeep",),
    ),
    "bewitching-leechcraft": _Witness(
        "Bewitching Leechcraft",
        "Enchantment — Aura",
        "Enchant creature\n"
        "When this Aura enters, tap enchanted creature.\n"
        "Enchanted creature has \"If this creature would untap during your "
        "untap step, remove a +1/+1 counter from it instead. If you do, "
        "untap it.\" (Otherwise, it doesn't untap.)",
        "{2}{U}",
        ("Enchant",),
    ),
    "tangle-kelp": _Witness(
        "Tangle Kelp",
        "Enchantment — Aura",
        "Enchant creature\n"
        "When this Aura enters, tap enchanted creature.\n"
        "Enchanted creature doesn't untap during its controller's untap "
        "step if it attacked during its controller's last turn.",
        "{U}",
        ("Enchant",),
    ),
    "pemmins-aura": _Witness(
        "Generic Three-Branch Attached Stat Boundary Fixture",
        "Enchantment — Aura",
        "Enchant creature\n"
        "{U}: Untap enchanted creature.\n"
        "{U}: Enchanted creature gains flying until end of turn.\n"
        "{U}: Enchanted creature gains shroud until end of turn. (It can't "
        "be the target of spells or abilities.)\n"
        # A third choice remains outside the two-alternative attached stat grammar.
        "{1}: Enchanted creature gets +1/-1 or -1/+1 or +2/-2 until end of turn.",
        "{1}{U}{U}",
        ("Enchant",),
    ),
    "untap-variable-entry-boundary": _Witness(
        "Generic Untap Variable Entry Boundary",
        "Creature — Faerie Wizard",
        "Flying, ward {2}\n"
        "This creature enters tapped with a stun counter on it for each "
        "card in your hand. (If it "
        "would become untapped, remove a stun counter from it instead.)\n"
        "{1}{U}: Untap this creature.",
        "{U}",
        ("Flying", "Ward"),
        "2",
        "1",
    ),
    "spike-weaver": _Witness(
        "Spike Weaver",
        "Creature — Spike",
        "This creature enters with three +1/+1 counters on it.\n"
        "{2}, Remove a +1/+1 counter from this creature: Put a +1/+1 "
        "counter on target creature.\n"
        "{1}, Remove a +1/+1 counter from this creature: Prevent all combat "
        "damage that would be dealt this turn.",
        "{2}{G}{G}",
        power="0",
        toughness="0",
    ),
    "tekuthal": _Witness(
        "Tekuthal, Inquiry Dominus",
        "Legendary Creature — Phyrexian Horror",
        "Flying\n"
        "If you would proliferate, proliferate twice instead.\n"
        "{1}{U/P}{U/P}, Remove three counters from among other artifacts, "
        "creatures, and planeswalkers you control: Put an indestructible "
        "counter on Tekuthal. ({U/P} can be paid with either {U} or 2 life.)",
        "{2}{U}{U}",
        ("Flying", "Proliferate"),
        "3",
        "5",
    ),
    "zabaz": _Witness(
        "Zabaz, the Glimmerwasp",
        "Legendary Artifact Creature — Insect",
        "Modular 1\n"
        "If a modular triggered ability would put one or more +1/+1 counters "
        "on a creature you control, that many plus one +1/+1 counters are put "
        "on it instead.\n"
        "{R}: Destroy target artifact you control.\n"
        "{W}: Zabaz gains flying until end of turn.",
        "{1}",
        ("Modular",),
        "0",
        "0",
    ),
    "jaya": _Witness(
        "Jaya, Venerated Firemage",
        "Legendary Planeswalker — Jaya",
        "If another red source you control would deal damage to a permanent "
        "or player, it deals that much damage plus 1 to that permanent or "
        "player instead.\n"
        "−2: Jaya deals 2 damage to any target.",
        "{4}{R}",
        loyalty="5",
    ),
    "jaya-task-mage": _Witness(
        "Jaya Ballard, Task Mage",
        "Legendary Creature — Human Spellshaper",
        "{R}, {T}, Discard a card: Destroy target blue permanent.\n"
        "{1}{R}, {T}, Discard a card: Jaya Ballard deals 3 damage to any "
        "target. A creature dealt damage this way can't be regenerated "
        "this turn.\n"
        "{5}{R}{R}, {T}, Discard a card: Jaya Ballard deals 6 damage to "
        "each creature and each player.",
        "{1}{R}{R}",
        power="2",
        toughness="2",
    ),
    "caldera-hellion": _Witness(
        "Caldera Hellion",
        "Creature — Hellion",
        "Devour 1 (As this creature enters, you may sacrifice any number "
        "of creatures. It enters with that many +1/+1 counters on it.)\n"
        "When this creature enters, it deals 3 damage to each creature.",
        "{3}{R}{R}",
        ("Devour",),
        power="3",
        toughness="3",
    ),
    "variable-life-entry-damage-boundary": _Witness(
        "Generic Variable Life Entry Damage",
        "Creature — Hellion",
        "As this creature enters, you may pay any amount of life. "
        "This creature enters with that many +1/+1 counters on it.\n"
        "When this creature enters, it deals 3 damage to each creature.",
        "{3}{R}{R}",
        (),
        power="3",
        toughness="3",
    ),
    "decode-transmissions": _Witness(
        "Generic Any Permanent Departure or Warp Boundary Fixture",
        "Sorcery",
        "You draw two cards and lose 2 life.\n"
        "Void — If a permanent left the battlefield this turn or a "
        "spell was warped this turn, instead you draw two cards and each "
        "opponent loses 2 life.",
        "{2}{B}",
        ("Void",),
    ),
    "damage-result-and-coin-replacement": _Witness(
        "Damage Result and Coin Replacement Fixture",
        "Creature — Human Wizard",
        "{T}: This creature deals 1 damage to any target.\n"
        "If you would flip a coin, instead flip two coins and ignore one.",
        "{1}{R}",
        power="2",
        toughness="2",
    ),
    # Keep these keys stable when replacing a promoted original with a residual sibling.
    "alhammarrets-archive": _Witness(
        "Generic Draw Exemption Across Turns Boundary Fixture",
        "Legendary Artifact",
        "If you would gain life, you gain twice that much life instead.\n"
        "If you would draw a card except the first one you draw in each of "
        "your draw steps and the first one you draw during each opponent's turn, "
        "draw two cards instead.",
        "{5}",
    ),
    "kor-haven": _Witness(
        "Kor Haven",
        "Legendary Land",
        "{T}: Add {C}.\n"
        "{1}{W}, {T}: Prevent all combat damage that would be dealt by target "
        "attacking creature this turn.",
    ),
    "mana-replacement-boundary": _Witness(
        "Generic Fixed Mana Replacement Boundary Fixture",
        "Land",
        "If you would flip a coin, instead flip two coins and ignore one.\n"
        "{T}: Add {R} or {G}.",
    ),
    "intrinsic-mana-replacement-boundary": _Witness(
        "Generic Intrinsic Forest Replacement Boundary Fixture",
        "Land — Forest",
        "({T}: Add {G}.)\n"
        "If you would flip a coin, instead flip two coins and ignore one.",
    ),
    "rancid-earth": _Witness(
        "Rancid Earth",
        "Sorcery",
        "Destroy target land.\n"
        "Threshold — If there are seven or more cards in your graveyard, "
        "instead destroy that land and this spell deals 1 damage to each "
        "creature and each player.",
        "{1}{B}{B}",
        ("Threshold",),
    ),
    "cleansing-meditation": _Witness(
        "Cleansing Meditation",
        "Sorcery",
        "Destroy all enchantments.\n"
        "Threshold — If there are seven or more cards in your graveyard, "
        "instead destroy all enchantments, then return all cards in your "
        "graveyard destroyed this way to the battlefield.",
        "{1}{W}{W}",
        ("Threshold",),
    ),
    "legacy-weapon": _Witness(
        "Generic Conditional Graveyard Replacement Boundary Fixture",
        "Legendary Artifact",
        "{4}: Exile target permanent.\n"
        "If this artifact would be put into a graveyard from the battlefield "
        "while it has a counter on it, reveal this artifact and shuffle it "
        "into its owner's library instead.",
        "{6}",
    ),
    "dauthi-voidwalker": _Witness(
        "Generic Graveyard Replacement Target Predicate Fixture",
        "Creature — Dauthi Rogue",
        "Shadow\n"
        "If a card would be put into an opponent's graveyard from anywhere, "
        "instead exile it with a void counter on it.\n"
        "{T}, Sacrifice this creature: Exile target creature with the chosen name.",
        "{B}{B}",
        ("Shadow",),
        "3",
        "2",
    ),
    "heartless-pillage": _Witness(
        "Generic Unsupported Conditional Discard Fixture",
        "Sorcery",
        "Target opponent discards two cards.\n"
        "If you control a creature of the chosen type, create a Treasure token.",
        "{2}{B}",
    ),
    "madness-conditional-choice": _Witness(
        "Generic Madness Conditional Choice Fixture",
        "Sorcery",
        "Target opponent discards two cards.\n"
        "If you control a creature of the chosen type, create a Treasure token.\n"
        "Madness {B}",
        "{2}{B}",
        ("Madness",),
    ),
    "madness-divided-choice": _Witness(
        "Generic Madness Derived Damage Boundary Fixture",
        "Instant",
        "This spell deals X damage divided as you choose among one or two targets, "
        "where X is the number of cards in your hand as you cast this spell.\nMadness {B}",
        "{2}{B}",
        ("Madness",),
    ),
    "madness-target-predicate": _Witness(
        "Generic Madness Target Predicate Fixture",
        "Instant",
        "Exile target creature with the chosen name, then return that card to the "
        "battlefield under its owner's control.\nMadness {B}",
        "{2}{B}",
        ("Madness",),
    ),
    "whirlwind-technique": _Witness(
        "Whirlwind Technique",
        "Instant — Lesson",
        "Target player draws two cards, then discards a card.\n"
        "Airbend up to two target creatures. (To airbend a creature, exile it. "
        "While it's exiled, its owner may cast it for {2} rather than its mana cost.)",
        "{4}{U}{U}",
    ),
    "bazaar-of-wonders": _Witness(
        "Bazaar of Wonders",
        "World Enchantment",
        "When this enchantment enters, exile all graveyards.\n"
        "Whenever a player casts a spell, counter it if a card with the same name is in a graveyard "
        "or a nontoken permanent with the same name is on the battlefield.",
        "{3}{U}{U}",
    ),
    "sphinxs-insight": _Witness(
        "Generic Draw and Conditional Effect Fixture",
        "Instant",
        "Draw two cards.\n"
        "If you control a creature of the chosen type, you gain 2 life.",
        "{2}{W}{U}",
    ),
    "variable-divided-damage-draw-boundary": _Witness(
        "Generic Variable Divided Damage Draw Boundary Fixture",
        "Instant",
        "This spell deals X damage divided as you choose among one or two "
        "targets.\nDraw a card.",
        "{X}{U}{R}",
    ),
    "variable-role-damage-draw-boundary": _Witness(
        "Generic Variable Role Damage Draw Boundary",
        "Instant",
        "This spell deals X damage to target creature and 1 damage to target "
        "player or planeswalker.\nDraw a card.",
        "{X}{U}{R}",
    ),
    "devour-divided-damage-boundary": _Witness(
        "Generic Devour Divided Damage Boundary",
        "Creature — Beast",
        "Devour 3\n"
        "{X}, {T}: This creature deals X damage divided as you choose among one or two targets.",
        "{2}{R}", keywords=("Devour",), power="2", toughness="2",
    ),
    "devour-multiple-damage-boundary": _Witness(
        "Generic Devour Multiple Damage Boundary",
        "Creature — Beast",
        "Devour 3\n"
        "{X}, {T}: This creature deals X damage to any target and 1 damage to you.",
        "{2}{R}", keywords=("Devour",), power="2", toughness="2",
    ),
    "greatest-power-regeneration-boundary": _Witness(
        "Generic Greatest Power Regeneration Boundary",
        "Creature — Cleric",
        "{R}{R}, {T}: Target creature with the greatest power can't be regenerated this turn.\n"
        "{B}{B}{R}, {T}: Regenerate target black or green creature.",
        "{2}{R}", power="2", toughness="2",
    ),
    "source-move-variable-damage-boundary": _Witness(
        "Generic Source Move Variable Damage Boundary",
        "Creature — Wizard",
        "{U}, {T}: Put target creature you control on top of its owner's library.\n"
        "{X}, {T}: This creature deals X damage to any target and 1 damage to you.",
        "{B}", power="1", toughness="1",
    ),
    "control-saga-chapter-boundary": _Witness(
        "Generic Control Saga Chapter Boundary",
        "Enchantment — Saga",
        "I — Gain control of target creature until end of turn. Untap it. It gains haste until end of turn.\n"
        "II — Regenerate each creature with the greatest power.\n"
        "III — Creatures you control get +1/+0 until end of turn.",
        "{3}{R}",
    ),
    "blink-draw-target-predicate": _Witness(
        "Generic Blink Draw Target Predicate Fixture",
        "Instant",
        "Exile target creature with the chosen name, then return that card to the "
        "battlefield under its owner's control.\nDraw a card.",
        "{2}{U}",
    ),
    "madblind-mountain": _Witness(
        "Generic Tapped Entry Chosen Name Condition Boundary Fixture",
        "Land — Mountain",
        "This land enters tapped.\n"
        "{R}, {T}: Shuffle your library. Activate only if you control a "
        "permanent with the chosen name.",
    ),
    "bretagard-stronghold": _Witness(
        "Bretagard Stronghold",
        "Land",
        "This land enters tapped.\n"
        "{T}: Add {G}.\n"
        "{G}{W}{W}, {T}, Sacrifice this land: Put a +1/+1 counter on each of "
        "up to two target creatures you control. They gain vigilance and "
        "lifelink until end of turn. Activate only as a sorcery.",
    ),
    "ebony-fly": _Witness(
        "Ebony Fly",
        "Artifact",
        "This artifact enters tapped.\n"
        "{T}: Add {C}.\n"
        "{4}: Roll a d6. Until end of turn, you may have this artifact become "
        "an X/X Insect artifact creature with flying, where X is the result.\n"
        "Whenever this artifact attacks, another target attacking creature "
        "gains flying until end of turn.",
        "{2}",
    ),
    "counter-cost-prevention-boundary": _Witness(
        "Generic Counter Cost Prevention Boundary",
        "Artifact Creature — Construct",
        "This creature enters with seven dream counters on it.\n"
        "Remove any number of dream counters from Generic Counter Cost "
        "Prevention Boundary: Add {C} for each counter removed this way.\n"
        "Remove a dream counter from Generic Counter Cost Prevention Boundary: "
        "Prevent the next 1 damage that would be dealt to Generic Counter Cost "
        "Prevention Boundary this turn.",
        "{4}",
        power="4",
        toughness="4",
    ),
    "rasputin": _Witness(
        "Rasputin Dreamweaver",
        "Legendary Creature — Human Wizard",
        "Rasputin enters with seven dream counters on it.\n"
        "Remove a dream counter from Rasputin: Add {C}.\n"
        "Remove a dream counter from Rasputin: Prevent the next 1 damage that "
        "would be dealt to Rasputin this turn.\n"
        "At the beginning of your upkeep, if Rasputin started the turn "
        "untapped, put a dream counter on it.\n"
        "Rasputin can't have more than seven dream counters on it.",
        "{4}{W}{U}",
        power="4",
        toughness="1",
    ),
    "chromatic-armor": _Witness(
        "Generic Chromatic Armor Compound Entry Boundary Fixture",
        "Enchantment — Aura",
        "Enchant creature\n"
        "As this Aura enters, choose two colors.\n"
        "This Aura enters with a sleight counter on it.\n"
        "Prevent all damage that would be dealt to enchanted creature by "
        "sources of the last chosen color.\n"
        "{X}: Put a sleight counter on this Aura and choose two colors. X is "
        "the number of sleight counters on this Aura.",
        "{1}{W}{U}",
        ("Enchant",),
    ),
    "dovin-hand-of-control": _Witness(
        "Dovin, Hand of Control",
        "Legendary Planeswalker — Dovin",
        "Artifact, instant, and sorcery spells your opponents cast cost {1} "
        "more to cast.\n"
        "−1: Until your next turn, prevent all damage that would be dealt to "
        "and dealt by target permanent an opponent controls.",
        "{2}{W/U}",
        loyalty="5",
    ),
    "continuous-prevention-boundary": _Witness(
        "Constructed Continuous Prevention Boundary",
        "Creature — Human Wizard",
        "This creature has all activated abilities of all creature cards in exile.\n"
        "{T}: Untap target attacking creature. Prevent all combat damage "
        "that would be dealt to and dealt by that creature this turn. "
        "You gain life equal to the damage prevented this way.",
        "{3}{W}{U}",
        power="3",
        toughness="5",
    ),
    "ovinomancer": _Witness(
        'Generic Conditional Phase Regeneration Boundary',
        'Creature — Human Wizard',
        'At the beginning of your third main phase, if you discarded more creature cards than noncreature cards this turn, draw a card.\n'
        "When this creature enters, sacrifice it unless you return three basic lands you control to their owner's hand.\n"
        "{T}, Return this creature to its owner's hand: Destroy target creature. It can't be regenerated. That creature's controller creates a 0/1 green Sheep creature token.\n"
        "{U}: Creatures with power greater than the number of cards in your hand can't be regenerated this turn.",
        '{2}{U}',
        power='0',
        toughness='1',
    ),
    "kirtars-wrath-three-spirit-sibling": _Witness(
        "Generic Three-Spirit Threshold Boundary",
        "Sorcery",
        "Destroy all creatures. They can't be regenerated.\n"
        "Threshold — If there are seven or more cards in your graveyard, "
        "instead destroy all creatures, then create three 1/1 white Spirit "
        "creature tokens with flying. Creatures destroyed this way can't be "
        "regenerated.",
        "{4}{W}{W}",
        ("Threshold",),
    ),
    "knight-of-the-holy-nimbus": _Witness(
        "Knight of the Holy Nimbus",
        "Creature — Human Rebel Knight",
        "Flanking (Whenever a creature without flanking blocks this creature, "
        "the blocking creature gets -1/-1 until end of turn.)\n"
        "If this creature would be destroyed, regenerate it. (Tap it, remove "
        "it from combat, and heal all damage on it.)\n"
        "{2}: This creature can't be regenerated this turn. Only your "
        "opponents may activate this ability.",
        "{W}{W}",
        ("Flanking", "Heal", "Regenerate"),
        "2",
        "2",
    ),
    "gideon-oathsworn": _Witness(
        'Generic Duration Dynamic Prevention Boundary',
        'Instant',
        'Until end of turn, the next time a source of your choice with mana value greater than the number of creatures you control would deal damage to you, prevent that damage.',
        '{W}',
    ),
    "gideon-ally-of-zendikar": _Witness(
        'Generic Token Dynamic Prevention Boundary',
        'Artifact',
        '{1}: Create a 2/2 white Knight Ally creature token.\n'
        '{1}: The next time a source of your choice with mana value greater than the number of creatures you control would deal damage to you this turn, prevent that damage.',
        '{3}',
    ),
    "gideon-jura": _Witness(
        'Generic Destruction Dynamic Prevention Boundary',
        'Artifact',
        '{1}: Destroy target tapped creature.\n'
        '{1}: The next time a source of your choice with mana value greater than the number of creatures you control would deal damage to you this turn, prevent that damage.',
        '{3}',
    ),
    "gideon-champion-of-justice": _Witness(
        "Gideon, Champion of Justice",
        "Legendary Planeswalker — Gideon",
        "+1: Put a loyalty counter on Gideon, Champion of Justice for each "
        "creature target opponent controls.\n"
        "0: Until end of turn, Gideon, Champion of Justice becomes an "
        "indestructible Human Soldier creature with power and toughness "
        "each equal to the number of loyalty counters on him. He's still a "
        "planeswalker. Prevent all damage that would be dealt to him this "
        "turn.\n"
        "−15: Exile all other permanents.",
        "{2}{W}{W}",
        loyalty="4",
    ),
    "oko-trickster": _Witness(
        "Oko, the Trickster",
        "Legendary Planeswalker — Oko",
        "+1: Put two +1/+1 counters on up to one target creature you "
        "control.\n"
        "0: Until end of turn, Oko becomes a copy of target creature you "
        "control. Prevent all damage that would be dealt to him this turn.\n"
        "−7: Until end of turn, each creature you control has base power "
        "and toughness 10/10 and gains trample.",
        "{4}{G}{U}",
        loyalty="4",
    ),
    "charge-counter-prevention-boundary": _Witness(
        "Generic Charge Counter Prevention Boundary",
        "Enchantment",
        "At the beginning of your upkeep, you may put a charge counter on "
        "this enchantment.\n"
        "Sacrifice this enchantment: Prevent the next X damage that would "
        "be dealt this turn to any number of targets, divided as you choose, "
        "where X is the number of charge counters on this enchantment.",
        "{W}",
    ),
    "charge-counter-destruction-boundary": _Witness(
        "Generic Charge Counter Destruction Boundary",
        "Enchantment",
        "At the beginning of your upkeep, you may put a charge counter on "
        "this enchantment.\n"
        "{1}{B}, Sacrifice this enchantment: Destroy up to X target nonblack "
        "creatures, where X is the number of charge counters on this "
        "enchantment. They can't be regenerated.",
        "{2}{B}{B}",
    ),
    "runesword": _Witness(
        "Runesword",
        "Artifact",
        "{3}, {T}: Target attacking creature gets +2/+0 until end of turn. "
        "When that creature leaves the battlefield this turn, sacrifice this "
        "artifact. If the creature deals damage to a creature this turn, the "
        "creature dealt damage can't be regenerated this turn. If a creature "
        "dealt damage by the targeted creature would die this turn, exile that "
        "creature instead.",
        "{6}",
    ),
    "kindred-discovery": _Witness(
        'Generic Kindred Discovery Compound Entry Boundary Fixture',
        'Enchantment',
        'As this enchantment enters, choose two creature types.\n'
        'Whenever a creature you control of the chosen type enters or attacks, draw a card.\n'
        'At the beginning of your third main phase, if you discarded more creature cards than noncreature cards this turn, draw a card.',
        '{3}{U}{U}',
    ),
    "teferis-moat": _Witness(
        "Generic Teferis Moat Compound Entry Boundary Fixture",
        "Enchantment",
        "As this enchantment enters, choose two colors.\n"
        "Creatures of the chosen color without flying can't attack you.",
        "{3}{W}{U}",
    ),
    "shieldmage-elder": _Witness(
        "Generic Shieldmage Elder Conditional Prevention Boundary Fixture",
        "Creature — Human Cleric Wizard",
        "Tap two untapped Clerics you control: Prevent all damage target "
        "creature would deal this turn.\n"
        "Tap two untapped Wizards you control: Prevent all damage target "
        "spell would deal this turn if its mana value is greater than the "
        "number of creatures you control.",
        "{5}{W}",
        power="2",
        toughness="3",
    ),
    "winds-of-qal-sisma": _Witness(
        "Generic Chosen Name Combat Prevention Boundary Fixture",
        "Instant",
        "Prevent all combat damage that would be dealt this turn.\n"
        "Ferocious — If you control a creature with the chosen name, "
        "instead prevent all combat damage that would be dealt this turn by "
        "creatures your opponents control.",
        "{1}{G}",
        ("Ferocious",),
    ),
    "chandra-pyromaster": _Witness(
        "Chandra, Pyromaster",
        "Legendary Planeswalker — Chandra",
        "+1: Chandra deals 1 damage to target player or planeswalker and 1 "
        "damage to up to one target creature that player or that "
        "planeswalker's controller controls. That creature can't block this "
        "turn.\n"
        "0: Exile the top card of your library. You may play it this turn.\n"
        "−7: Exile the top ten cards of your library. Choose an instant or "
        "sorcery card exiled this way and copy it three times. You may cast "
        "the copies without paying their mana costs.",
        "{2}{R}{R}",
        loyalty="4",
    ),
    "stella-lee-wild-card": _Witness(
        "Generic Impulse Chosen Name Activation Boundary Fixture",
        "Legendary Creature — Human Rogue",
        "Whenever you cast your second spell each turn, exile the top card "
        "of your library. Until the end of your next turn, you may play that "
        "card.\n"
        "{T}: Copy target instant or sorcery spell you control. You may "
        "choose new targets for the copy. Activate only if you control a "
        "permanent with the chosen name.",
        "{1}{U}{R}",
        power="2",
        toughness="4",
    ),
    "owner-zone-target-condition-boundary": _Witness(
        "Generic Owner-Zone Target Condition Boundary Fixture",
        "Instant",
        "This spell costs {2} less to cast if it targets an attacking "
        "creature that dealt damage this turn.\nPut target creature into its owner's library second "
        "from the top.",
        "{3}{U}",
    ),
    "public-tap-prevention-boundary": _Witness(
        "Generic Public Tap Prevention Boundary Fixture",
        "Legendary Planeswalker — Test",
        "+1: Tap all creatures target player controls.\n"
        "0: Prevent all damage that would be dealt to this planeswalker "
        "this turn.",
        "{3}{W}",
        loyalty="4",
    ),
    "private-hand-conditional-boundary": _Witness(
        "Generic Private Hand Conditional Boundary Fixture",
        "Creature — Test",
        "{1}, {T}: You may put a land card from your hand onto the "
        "battlefield tapped.\n"
        "{4}, {T}: Draw a card. If you control eight or more lands, draw "
        "X cards instead.",
        "{1}{G}{U}",
        power="2",
        toughness="3",
    ),
    "indestructible-dynamic-prevention-boundary": _Witness(
        "Generic Indestructible Dynamic Prevention Boundary", "Creature — Human",
        "Indestructible\n{1}: The next time a source of your choice with mana value greater than "
        "the number of creatures you control would deal damage to you this turn, prevent that damage.",
        "{2}", ("Indestructible",), power="1", toughness="1",
    ),
    "control-replacement-boundary": _Witness(
        "Generic Fixed Control Replacement Boundary", "Artifact",
        f"{CONDITIONAL_DRAW_STEP_REPLACEMENT}\n{{1}}: Gain control of target creature until end of turn. "
        "Untap that creature. It gains haste until end of turn.", "{3}",
    ),
    "quantity-mana-replacement-boundary": _Witness(
        "Generic Public Quantity Mana Replacement Boundary", "Artifact",
        f"{CONDITIONAL_DRAW_STEP_REPLACEMENT}\n{{T}}: Add {{G}} for each creature you control.", "{3}",
    ),
    "land-untap-replacement-boundary": _Witness(
        "Generic Land Untap Replacement Boundary", "Artifact",
        f"{CONDITIONAL_DRAW_STEP_REPLACEMENT}\n{{1}}: Untap up to three lands you control.", "{3}",
    ),
    "resolution-mana-replacement-boundary": _Witness(
        "Generic Resolution Mana Replacement Boundary", "Creature — Human",
        "When this creature enters, add {R}{R}.\n"
        f"When this creature enters, add one mana of any color.\n{CONDITIONAL_DRAW_STEP_REPLACEMENT}",
        "{3}", power="2", toughness="2",
    ),
}


def _pair(left: str, right: str) -> Pair:
    return tuple(sorted((left, right)))  # type: ignore[return-value]


DESTROY_DAMAGE_PREVENTION_PAIR = _pair(
    "capability.permanent.destroy.effect",
    "residual.replacement.damage-prevention",
)

DESTROY_REGENERATION_PAIR = _pair(
    "capability.permanent.destroy.effect",
    "residual.replacement.regeneration",
)

REGENERATION_PROHIBITION_AND_REPLACEMENT_PAIRS = tuple(
    _pair(
        "capability.permanent.destroy.regeneration_prohibition",
        residual,
    )
    for residual in (
        "residual.replacement.replacement-applicability",
        "residual.replacement.self-replacement-and-prevention-ordering",
    )
)

REGENERATION_PROHIBITION_AND_CONTINUOUS_PAIRS = (
    _pair(
        "capability.permanent.destroy.regeneration_prohibition",
        "residual.continuous_layer.affected-player-ordering",
    ),
)

CONTINUOUS_LAYER_AND_REGENERATION_RESIDUAL_PAIR = _pair(
    "residual.continuous_layer.continuous-effect-layers-and-dependencies",
    "residual.replacement.regeneration",
)

PREVENTION_AND_REPLACEMENT_PAIRS = (
    _pair(
        "capability.damage.prevention.persistent_amount",
        "residual.replacement.damage-prevention",
    ),
    _pair(
        "capability.damage.prevention.persistent_amount",
        "residual.replacement.replacement-applicability",
    ),
    _pair(
        "capability.damage.prevention.persistent_amount",
        "residual.replacement.self-replacement-and-prevention-ordering",
    ),
)

TOKEN_AND_DAMAGE_PREVENTION_PAIR = _pair(
    "capability.token.creation.fixed_definition",
    "residual.replacement.damage-prevention",
)

PUBLIC_OBJECT_MOVEMENT_RESIDUAL_PAIRS = (
    _pair(
        "capability.permanent.tap_state.fixed_set",
        "residual.replacement.damage-prevention",
    ),
    _pair(
        "capability.zone.move.fixed_private_hand_choice",
        "residual.target_or_choice.conditional-effect",
    ),
)

FIXED_SELF_ENTRY_AND_REPLACEMENT_PAIRS = (
    _pair(
        "capability.counter.producer.fixed_self_entry",
        "residual.replacement.damage-prevention",
    ),
    _pair(
        "capability.counter.producer.fixed_self_entry",
        "residual.replacement.replacement-applicability",
    ),
    _pair(
        "capability.counter.producer.fixed_self_entry",
        "residual.replacement.self-replacement-and-prevention-ordering",
    ),
)

TAP_STATE_HIGH_RISK_BOUNDARY_PAIRS = (
    _pair(
        "capability.attachment.reference.current_or_lki",
        "residual.continuous_layer.affected-player-ordering",
    ),
    _pair(
        "capability.attachment.reference.current_or_lki",
        "residual.continuous_layer.continuous-effect-layers-and-dependencies",
    ),
    _pair(
        "capability.attachment.reference.current_or_lki",
        "residual.duration.until-end-of-turn",
    ),
    _pair(
        "capability.permanent.tap.effect",
        "residual.replacement.replacement-applicability",
    ),
    _pair(
        "capability.permanent.tap.effect",
        "residual.replacement.self-replacement-and-prevention-ordering",
    ),
    _pair(
        "capability.permanent.untap.effect",
        "residual.replacement.replacement-applicability",
    ),
    _pair(
        "capability.permanent.untap.effect",
        "residual.replacement.self-replacement-and-prevention-ordering",
    ),
)

IMPULSE_ACCESS_AND_CHOICE_PAIRS = (
    _pair(
        "capability.zone.impulse_access.fixed",
        "residual.target_or_choice.multiple-damage-recipients",
    ),
    _pair(
        "capability.zone.impulse_access.fixed",
        "residual.target_or_choice.target-predicate",
    ),
    _pair(
        "capability.zone.impulse_access.fixed",
        "residual.target_or_choice.conditional-effect",
    ),
)

REANIMATION_RESIDUAL_BOUNDARY_PAIRS = (
    _pair(
        "capability.zone.reanimate.fixed_target",
        "residual.card_form.ordinary-saga-chapter-event-binding",
    ),
    _pair(
        "capability.zone.reanimate.fixed_target",
        "residual.target_or_choice.conditional-effect",
    ),
    _pair(
        "capability.zone.reanimate.fixed_target",
        "residual.target_or_choice.multiple-targets",
    ),
    _pair(
        "capability.zone.reanimate.fixed_target",
        "residual.target_or_choice.target-predicate",
    ),
)


SAGA_CHAPTER_HIGH_RISK_BOUNDARY_PAIRS = (
    _pair(
        "capability.continuous.characteristics.fixed_public_state",
        "residual.card_form.ordinary-saga-chapter-event-binding",
    ),
    _pair(
        "capability.continuous.power_toughness.fixed_anthem",
        "residual.card_form.ordinary-saga-chapter-event-binding",
    ),
    _pair(
        "capability.continuous.ability.fixed_query_keyword_grant",
        "residual.card_form.ordinary-saga-chapter-event-binding",
    ),
    _pair(
        "capability.continuous.attached.fixed_characteristics",
        "residual.card_form.ordinary-saga-chapter-event-binding",
    ),
    _pair(
        "capability.continuous.characteristics.query_count_modifier",
        "residual.card_form.ordinary-saga-chapter-event-binding",
    ),
    _pair(
        "capability.continuous.resolution.fixed_characteristics_until_end_of_turn",
        "residual.card_form.ordinary-saga-chapter-event-binding",
    ),
    _pair(
        "capability.counter.producer.fixed_permanent_target_set_effect",
        "residual.replacement.replacement-applicability",
    ),
    _pair(
        "capability.counter.producer.fixed_permanent_target_set_effect",
        "residual.replacement.self-replacement-and-prevention-ordering",
    ),
    _pair(
        "capability.counter.producer.saga_lore",
        "residual.replacement.replacement-applicability",
    ),
    _pair(
        "capability.counter.producer.saga_lore",
        "residual.replacement.self-replacement-and-prevention-ordering",
    ),
    _pair(
        "capability.permanent.return.owner_hand",
        "residual.replacement.replacement-applicability",
    ),
    _pair(
        "capability.permanent.return.owner_hand",
        "residual.replacement.self-replacement-and-prevention-ordering",
    ),
    _pair(
        "capability.zone.change.destination_replacement",
        "residual.card_form.ordinary-saga-chapter-event-binding",
    ),
    _pair(
        "capability.zone.draw.library_to_hand",
        "residual.card_form.ordinary-saga-chapter-event-binding",
    ),
    _pair(
        "capability.zone.impulse_access.fixed",
        "residual.card_form.ordinary-saga-chapter-event-binding",
    ),
    _pair(
        "capability.zone.mill.fixed",
        "residual.card_form.ordinary-saga-chapter-event-binding",
    ),
    _pair(
        "capability.zone.move.fixed_public_set",
        "residual.card_form.ordinary-saga-chapter-event-binding",
    ),
    _pair(
        "residual.card_form.ordinary-saga-chapter-event-binding",
        "residual.continuous_layer.affected-player-ordering",
    ),
    _pair(
        "residual.card_form.ordinary-saga-chapter-event-binding",
        "residual.continuous_layer.continuous-effect-layers-and-dependencies",
    ),
    _pair(
        "residual.event_binding.ordinary-saga-chapter-event-binding",
        "residual.replacement.replacement-applicability",
    ),
    _pair(
        "residual.event_binding.ordinary-saga-chapter-event-binding",
        "residual.replacement.self-replacement-and-prevention-ordering",
    ),
    _pair(
        "capability.continuous.characteristics.changeling",
        "residual.card_form.ordinary-saga-chapter-event-binding",
    ),
)


ATTACHMENT_AND_CONTINUOUS_PAIRS = (
    _pair("capability.attachment.aura.simple_object", "residual.continuous_layer.affected-player-ordering"),
    _pair("capability.attachment.aura.simple_object", "residual.continuous_layer.continuous-effect-layers-and-dependencies"),
    _pair("capability.attachment.aura.simple_object", "residual.duration.until-end-of-turn"),
    _pair("capability.attachment.aura.simple_object", "residual.static_clause.broader-evasion-and-group-constraints"),
    _pair("capability.attachment.aura.simple_object", "residual.static_clause.conditional-declaration-predicates"),
    _pair("capability.attachment.aura.simple_object", "residual.static_clause.temporary-declaration-restrictions"),
    _pair("capability.attachment.equip.fixed_mana", "residual.continuous_layer.affected-player-ordering"),
    _pair("capability.attachment.equip.fixed_mana", "residual.continuous_layer.continuous-effect-layers-and-dependencies"),
    _pair("capability.attachment.equip.fixed_mana", "residual.duration.until-end-of-turn"),
)

FIXED_ATTACHMENT_ACTION_AND_CONTINUOUS_PAIRS = tuple(
    _pair("capability.attachment.action.fixed_source", residual)
    for residual in (
        "residual.continuous_layer.affected-player-ordering",
        "residual.continuous_layer.continuous-effect-layers-and-dependencies",
        "residual.duration.until-end-of-turn",
        "residual.static_clause.broader-evasion-and-group-constraints",
        "residual.static_clause.conditional-declaration-predicates",
        "residual.static_clause.temporary-declaration-restrictions",
    )
)

FIXED_RESTRICTED_EQUIP_AND_CONTINUOUS_PAIRS = (
    _pair(
        "capability.attachment.equip.fixed_restricted",
        "residual.continuous_layer.continuous-effect-layers-and-dependencies",
    ),
)

TYPED_ATTACHMENT_AND_CONTINUOUS_PAIRS = tuple(
    _pair("capability.attachment.aura.typed_restriction", residual)
    for residual in (
        "residual.continuous_layer.affected-player-ordering",
        "residual.continuous_layer.continuous-effect-layers-and-dependencies",
        "residual.duration.until-end-of-turn",
        "residual.static_clause.broader-evasion-and-group-constraints",
        "residual.static_clause.conditional-declaration-predicates",
        "residual.static_clause.temporary-declaration-restrictions",
    )
)

EFFECT_AND_REPLACEMENT_PAIRS = (
    _pair("capability.counter.producer.cumulative_upkeep_fixed_mana", "residual.replacement.damage-prevention"),
    _pair("capability.counter.producer.cumulative_upkeep_fixed_mana", "residual.replacement.replacement-applicability"),
    _pair("capability.counter.producer.cumulative_upkeep_fixed_mana", "residual.replacement.self-replacement-and-prevention-ordering"),
    _pair("capability.counter.producer.fixed_effect", "residual.replacement.damage-prevention"),
    _pair("capability.counter.producer.fixed_effect", "residual.replacement.replacement-applicability"),
    _pair("capability.counter.producer.fixed_effect", "residual.replacement.self-replacement-and-prevention-ordering"),
    _pair("capability.counter.producer.modular", "residual.replacement.replacement-applicability"),
    _pair("capability.counter.producer.modular", "residual.replacement.self-replacement-and-prevention-ordering"),
    _pair("capability.damage.result.multitype_permanent", "residual.replacement.replacement-applicability"),
    _pair("capability.damage.result.multitype_permanent", "residual.replacement.self-replacement-and-prevention-ordering"),
    _pair("capability.damage.result.player_life", "residual.replacement.replacement-applicability"),
    _pair("capability.damage.result.player_life", "residual.replacement.self-replacement-and-prevention-ordering"),
    _pair("capability.life.change.effect", "residual.replacement.replacement-applicability"),
    _pair("capability.life.change.effect", "residual.replacement.self-replacement-and-prevention-ordering"),
    _pair("capability.life.gain.replacement.static_multiplier", "residual.replacement.replacement-applicability"),
    _pair("capability.life.gain.replacement.static_multiplier", "residual.replacement.self-replacement-and-prevention-ordering"),
    _pair("capability.mana.activated.fixed_output", "residual.replacement.replacement-applicability"),
    _pair("capability.mana.activated.fixed_output", "residual.replacement.self-replacement-and-prevention-ordering"),
    _pair("capability.permanent.destroy.effect", "residual.replacement.replacement-applicability"),
    _pair("capability.permanent.destroy.effect", "residual.replacement.self-replacement-and-prevention-ordering"),
    _pair("capability.permanent.destroy.fixed_set", "residual.replacement.replacement-applicability"),
    _pair("capability.permanent.destroy.fixed_set", "residual.replacement.self-replacement-and-prevention-ordering"),
    _pair("capability.permanent.exile.effect", "residual.replacement.replacement-applicability"),
    _pair("capability.permanent.exile.effect", "residual.replacement.self-replacement-and-prevention-ordering"),
    _pair("capability.permanent.indestructible.ordinary", "residual.replacement.replacement-applicability"),
    _pair("capability.permanent.indestructible.ordinary", "residual.replacement.self-replacement-and-prevention-ordering"),
    _pair("capability.counter.producer.fixed_permanent_target_set_effect", "residual.replacement.damage-prevention"),
    _pair("capability.counter.producer.fixed_effect", "residual.replacement.regeneration"),
    _pair("capability.counter.producer.optional_fixed_event_trigger", "residual.replacement.damage-prevention"),
    _pair("capability.counter.producer.optional_fixed_event_trigger", "residual.replacement.regeneration"),
    _pair("capability.counter.producer.cumulative_upkeep_fixed_life", "residual.replacement.damage-prevention"),
    _pair("capability.counter.producer.cumulative_upkeep_fixed_life", "residual.replacement.replacement-applicability"),
    _pair("capability.counter.producer.cumulative_upkeep_fixed_life", "residual.replacement.self-replacement-and-prevention-ordering"),
    DESTROY_DAMAGE_PREVENTION_PAIR,
    DESTROY_REGENERATION_PAIR,
)

FIXED_QUERY_GRANT_AND_REPLACEMENT_PAIRS = (
    _pair(
        "capability.continuous.ability.fixed_query_grant",
        "residual.replacement.replacement-applicability",
    ),
    _pair(
        "capability.continuous.ability.fixed_query_grant",
        "residual.replacement.self-replacement-and-prevention-ordering",
    ),
)

ATTACHED_CHARACTERISTIC_AND_DAMAGE_PREVENTION_PAIR = _pair(
    "capability.continuous.attached.fixed_characteristics",
    "residual.replacement.damage-prevention",
)

FIXED_CHARACTERISTIC_SET_AND_REGENERATION_PAIR = _pair(
    "capability.continuous.resolution.fixed_characteristics_until_end_of_turn",
    "residual.replacement.regeneration",
)

FIXED_SET_DAMAGE_AND_REGENERATION_PAIRS = tuple(
    _pair(capability, "residual.replacement.regeneration")
    for capability in (
        "capability.damage.amount.positive",
        "capability.damage.batch.fixed_set",
        "capability.damage.result.multitype_permanent",
        "capability.damage.result.player_life",
    )
)

FIXED_SET_DAMAGE_AND_REPLACEMENT_ORDERING_PAIRS = tuple(
    _pair("capability.damage.batch.fixed_set", residual)
    for residual in (
        "residual.replacement.replacement-applicability",
        "residual.replacement.self-replacement-and-prevention-ordering",
    )
)

ZONE_AND_CHOICE_PAIRS = (
    _pair("capability.zone.change.destination_replacement", "residual.target_or_choice.target-predicate"),
    _pair("capability.zone.draw.library_to_hand", "residual.target_or_choice.conditional-effect"),
    _pair("capability.zone.draw.library_to_hand", "residual.target_or_choice.divided-damage-allocation"),
    _pair("capability.zone.draw.library_to_hand", "residual.target_or_choice.multiple-damage-recipients"),
    _pair("capability.zone.draw.library_to_hand", "residual.target_or_choice.multiple-targets"),
    _pair("capability.zone.draw.library_to_hand", "residual.target_or_choice.target-predicate"),
    _pair("capability.zone.entry.tapped_state", "residual.target_or_choice.conditional-effect"),
    _pair("capability.zone.entry.tapped_state", "residual.target_or_choice.multiple-targets"),
    _pair("capability.zone.entry.tapped_state", "residual.target_or_choice.random-outcome"),
    _pair("capability.zone.change.destination_replacement", "residual.target_or_choice.conditional-effect"),
    _pair("capability.zone.change.destination_replacement", "residual.target_or_choice.multiple-targets"),
    _pair("capability.zone.move.fixed_public_set", "residual.target_or_choice.conditional-effect"),
    _pair("capability.zone.move.fixed_public_set", "residual.target_or_choice.target-predicate"),
)

FIXED_OWNER_ZONE_AND_CHOICE_PAIRS = tuple(
    _pair("capability.zone.single_owner_move.fixed_destination", residual)
    for residual in (
        "residual.target_or_choice.conditional-effect",
        "residual.target_or_choice.target-predicate",
    )
)

MADNESS_AND_CHOICE_PAIRS = (
    _pair(
        "capability.zone.change.destination_replacement",
        "residual.target_or_choice.divided-damage-allocation",
    ),
    _pair(
        "capability.zone.discard.typed_cause",
        "residual.target_or_choice.conditional-effect",
    ),
    _pair(
        "capability.zone.discard.typed_cause",
        "residual.target_or_choice.divided-damage-allocation",
    ),
    _pair(
        "capability.zone.discard.typed_cause",
        "residual.target_or_choice.multiple-targets",
    ),
    _pair(
        "capability.zone.discard.typed_cause",
        "residual.target_or_choice.target-predicate",
    ),
)

PUBLIC_SET_AND_CHOICE_PAIRS = ZONE_AND_CHOICE_PAIRS[-2:]

COST_AND_REPLACEMENT_PAIRS = tuple(
    _pair(cost, replacement)
    for cost in (
        "residual.activated_cost.complete-alternate-additional-cost-grammar",
        "residual.activated_cost.restricted-payment-predicates",
    )
    for replacement in (
        "residual.replacement.damage-prevention",
        "residual.replacement.regeneration",
        "residual.replacement.replacement-applicability",
        "residual.replacement.self-replacement-and-prevention-ordering",
    )
)

CAST_COST_MODIFIER_AND_DAMAGE_PREVENTION_PAIR = _pair(
    "capability.casting.cost.modifier.fixed_query",
    "residual.replacement.damage-prevention",
)

RESTRICTED_MANA_AND_REPLACEMENT_PAIRS = tuple(
    _pair("capability.mana.activated.restricted_fixed_output", replacement)
    for replacement in (
        "residual.replacement.replacement-applicability",
        "residual.replacement.self-replacement-and-prevention-ordering",
    )
)

TEMPORARY_TARGET_AND_REPLACEMENT_PAIRS = tuple(
    _pair("capability.continuous.resolution.temporary_target_interactions", replacement)
    for replacement in (
        "residual.replacement.replacement-applicability",
        "residual.replacement.self-replacement-and-prevention-ordering",
    )
)

BOUND_EFFECT_AND_REPLACEMENT_PAIRS = tuple(
    _pair("capability.resolution.effect_program.bound_references", replacement)
    for replacement in (
        "residual.replacement.replacement-applicability",
        "residual.replacement.self-replacement-and-prevention-ordering",
    )
)

DISCARD_ZONE_AND_MULTIPLE_DAMAGE_PAIR = _pair(
    "capability.zone.change.destination_replacement",
    "residual.target_or_choice.multiple-damage-recipients",
)

DYNAMIC_SELF_ENTRY_AND_REPLACEMENT_PAIRS = tuple(
    _pair("capability.counter.producer.dynamic_self_entry", replacement)
    for replacement in (
        "residual.replacement.replacement-applicability",
        "residual.replacement.self-replacement-and-prevention-ordering",
    )
)

CONTINUOUS_AND_REPLACEMENT_PAIRS = (
    _pair(
        "residual.continuous_layer.affected-player-ordering",
        "residual.replacement.damage-prevention",
    ),
    REGENERATION_PROHIBITION_AND_CONTINUOUS_PAIRS[0],
    _pair(
        "residual.continuous_layer.affected-player-ordering",
        "residual.replacement.replacement-applicability",
    ),
    _pair(
        "residual.continuous_layer.affected-player-ordering",
        "residual.replacement.self-replacement-and-prevention-ordering",
    ),
    _pair(
        "residual.continuous_layer.continuous-effect-layers-and-dependencies",
        "residual.replacement.damage-prevention",
    ),
    _pair(
        "residual.continuous_layer.continuous-effect-layers-and-dependencies",
        "residual.replacement.replacement-applicability",
    ),
    _pair(
        "residual.continuous_layer.continuous-effect-layers-and-dependencies",
        "residual.replacement.self-replacement-and-prevention-ordering",
    ),
    _pair(
        "residual.duration.until-end-of-turn",
        "residual.replacement.damage-prevention",
    ),
    _pair(
        "residual.duration.until-end-of-turn",
        "residual.replacement.regeneration",
    ),
    _pair(
        "residual.duration.until-end-of-turn",
        "residual.replacement.replacement-applicability",
    ),
    _pair(
        "residual.duration.until-end-of-turn",
        "residual.replacement.self-replacement-and-prevention-ordering",
    ),
)

TRIGGER_AND_REPLACEMENT_PAIRS = tuple(
    _pair(trigger, replacement)
    for trigger in (
        "residual.event_binding.intervening-if-and-reflexive-trigger-grammar",
        "residual.event_binding.normalized-event-binding",
    )
    for replacement in (
        "residual.replacement.damage-prevention",
        "residual.replacement.regeneration",
        "residual.replacement.replacement-applicability",
        "residual.replacement.self-replacement-and-prevention-ordering",
    )
)

DECLARATION_AND_REPLACEMENT_PAIRS = tuple(
    _pair(replacement, declaration)
    for replacement in (
        "residual.replacement.replacement-applicability",
        "residual.replacement.self-replacement-and-prevention-ordering",
    )
    for declaration in (
        "residual.static_clause.broader-evasion-and-group-constraints",
        "residual.static_clause.conditional-declaration-predicates",
        "residual.static_clause.temporary-declaration-restrictions",
    )
)

PROMOTED_DAMAGE_PREVENTION_SIBLING_PAIRS = tuple(
    _pair(capability, "residual.replacement.damage-prevention")
    for capability in (
        "capability.damage.amount.positive",
        "capability.damage.result.multitype_permanent",
        "capability.damage.source.stack_current_or_lki",
    )
)
PROMOTED_GRAVEYARD_SAGA_SIBLING_PAIR = _pair(
    "capability.zone.return.own_graveyard_choice",
    "residual.card_form.ordinary-saga-chapter-event-binding",
)

DEVOUR_AND_DAMAGE_CHOICE_PAIRS = (
    _pair("capability.zone.entry.devour", "residual.target_or_choice.divided-damage-allocation"),
    _pair("capability.zone.entry.devour", "residual.target_or_choice.multiple-damage-recipients"),
)

ALL_HIGH_RISK_BOUNDARY_PAIRS = tuple(
    sorted(
        {
            *ATTACHMENT_AND_CONTINUOUS_PAIRS,
            *FIXED_ATTACHMENT_ACTION_AND_CONTINUOUS_PAIRS,
            *FIXED_RESTRICTED_EQUIP_AND_CONTINUOUS_PAIRS,
            *TYPED_ATTACHMENT_AND_CONTINUOUS_PAIRS,
            *EFFECT_AND_REPLACEMENT_PAIRS,
            ATTACHED_CHARACTERISTIC_AND_DAMAGE_PREVENTION_PAIR,
            *FIXED_QUERY_GRANT_AND_REPLACEMENT_PAIRS,
            FIXED_CHARACTERISTIC_SET_AND_REGENERATION_PAIR,
            *FIXED_SET_DAMAGE_AND_REGENERATION_PAIRS,
            *FIXED_SET_DAMAGE_AND_REPLACEMENT_ORDERING_PAIRS,
            *ZONE_AND_CHOICE_PAIRS,
            *DEVOUR_AND_DAMAGE_CHOICE_PAIRS,
            *FIXED_OWNER_ZONE_AND_CHOICE_PAIRS,
            *MADNESS_AND_CHOICE_PAIRS,
            *COST_AND_REPLACEMENT_PAIRS,
            *RESTRICTED_MANA_AND_REPLACEMENT_PAIRS,
            *TEMPORARY_TARGET_AND_REPLACEMENT_PAIRS,
            *BOUND_EFFECT_AND_REPLACEMENT_PAIRS,
            DISCARD_ZONE_AND_MULTIPLE_DAMAGE_PAIR,
            *DYNAMIC_SELF_ENTRY_AND_REPLACEMENT_PAIRS,
            *CONTINUOUS_AND_REPLACEMENT_PAIRS,
            CONTINUOUS_LAYER_AND_REGENERATION_RESIDUAL_PAIR,
            *TRIGGER_AND_REPLACEMENT_PAIRS,
            *DECLARATION_AND_REPLACEMENT_PAIRS,
            *PREVENTION_AND_REPLACEMENT_PAIRS,
            TOKEN_AND_DAMAGE_PREVENTION_PAIR,
            *PUBLIC_OBJECT_MOVEMENT_RESIDUAL_PAIRS,
            *FIXED_SELF_ENTRY_AND_REPLACEMENT_PAIRS,
            *TAP_STATE_HIGH_RISK_BOUNDARY_PAIRS,
            *IMPULSE_ACCESS_AND_CHOICE_PAIRS,
            *REANIMATION_RESIDUAL_BOUNDARY_PAIRS,
            *REGENERATION_PROHIBITION_AND_REPLACEMENT_PAIRS,
            *SAGA_CHAPTER_HIGH_RISK_BOUNDARY_PAIRS,
            *PROMOTED_DAMAGE_PREVENTION_SIBLING_PAIRS,
            PROMOTED_GRAVEYARD_SAGA_SIBLING_PAIR,
        }
    )
)


_WITNESSES['zz-conditional-damage-recipient-redirection'] = _Witness(
    'Generic Conditional Damage Recipient Redirection Boundary',
    'Instant',
    'This spell deals 2 damage to target creature.\n'
    'If this spell would deal damage to a creature, it deals that much damage '
    "to that creature's controller instead.",
    '{R}',
)

# These keys follow the existing witnesses so their generated fixture IDs stay stable.
_WITNESSES["zz-variable-damage-prevention-sibling"] = _Witness(
    "Generic Damage and Prevention Sibling Fixture",
    "Creature — Human",
    "{T}: This creature deals 2 damage to target creature or planeswalker.\n"
    "{1}: Prevent the next X damage that would be dealt to this creature this turn, "
    "where X is the number of creatures you control.",
    "{2}{R}",
    power="2",
    toughness="2",
)
_WITNESSES["zz-unresolved-graveyard-saga-sibling"] = _Witness(
    "Generic Graveyard and Saga Sibling Fixture",
    "Enchantment — Saga",
    "I, II — Mill three cards. Then you may return a creature card from your graveyard to your hand.\n"
    "III — Choose a card name.",
    "{3}{G}",
)
_WITNESSES["zz-tekuthal-replacement-sibling"] = _Witness(
    "Generic Counter Indestructible Replacement Fixture",
    "Creature — Horror",
    "If you would draw a card, draw twice that many cards instead, then lose life equal to the number of cards drawn.\n"
    "{2}: Put an indestructible counter on this creature.",
    "{2}{U}",
    power="2",
    toughness="2",
)
_WITNESSES["zz-tapped-multiple-targets-sibling"] = _Witness(
    "Generic Tapped Multiple Targets Fixture",
    "Land",
    "This land enters tapped.\n{T}: Add {G}.\n{2}{G}: Choose up to two target creatures you control and target player.",
    "",
)
_WITNESSES["zz-tapped-random-outcome-sibling"] = _Witness(
    "Generic Tapped Random Outcome Fixture",
    "Artifact",
    "This artifact enters tapped.\n{T}: Add {C}.\n{4}: Roll a d6 and choose a creature at random to gain flying until end of turn.",
    "{2}",
)

_PAIR_WITNESS: dict[Pair, str] = {}


def _bind(witness: str, *pairs: Pair) -> None:
    for pair in pairs:
        if pair in _PAIR_WITNESS:
            raise AssertionError(f"duplicate high-risk witness pair: {pair}")
        _PAIR_WITNESS[pair] = witness


_bind("floating-shield", *ATTACHMENT_AND_CONTINUOUS_PAIRS[:3])
_bind(
    "floating-shield",
    *FIXED_ATTACHMENT_ACTION_AND_CONTINUOUS_PAIRS[:3],
)
_bind(
    "simple-aura-declaration-boundary",
    *ATTACHMENT_AND_CONTINUOUS_PAIRS[3:6],
)
_bind(
    "simple-aura-declaration-boundary",
    *FIXED_ATTACHMENT_ACTION_AND_CONTINUOUS_PAIRS[3:],
)
_bind(
    "attached-declaration-damage-prevention",
    ATTACHED_CHARACTERISTIC_AND_DAMAGE_PREVENTION_PAIR,
)
_bind(
    "typed-floating-shield",
    *TYPED_ATTACHMENT_AND_CONTINUOUS_PAIRS[:3],
)
_bind(
    "typed-aura-declaration-boundary",
    *TYPED_ATTACHMENT_AND_CONTINUOUS_PAIRS[3:],
)
_bind("starforged-sword", ATTACHMENT_AND_CONTINUOUS_PAIRS[6])
_bind("stoneforge-masterwork", ATTACHMENT_AND_CONTINUOUS_PAIRS[7])
_bind("equip-open-ability-duration-boundary", ATTACHMENT_AND_CONTINUOUS_PAIRS[8])
_bind(
    "restricted-equip-continuous-boundary",
    *FIXED_RESTRICTED_EQUIP_AND_CONTINUOUS_PAIRS,
)
_bind(
    "saga-chapter-boundary",
    *SAGA_CHAPTER_HIGH_RISK_BOUNDARY_PAIRS[:3],
    *SAGA_CHAPTER_HIGH_RISK_BOUNDARY_PAIRS[5:-1],
)
_bind(
    "saga-attached-boundary",
    SAGA_CHAPTER_HIGH_RISK_BOUNDARY_PAIRS[3],
)
_bind(
    "saga-query-boundary",
    SAGA_CHAPTER_HIGH_RISK_BOUNDARY_PAIRS[4],
)
_bind(
    "changeling-saga-boundary",
    SAGA_CHAPTER_HIGH_RISK_BOUNDARY_PAIRS[-1],
)
_bind("prismatic-circle", *EFFECT_AND_REPLACEMENT_PAIRS[:3])
_bind(
    "fixed-query-grant-entry-replacement",
    *FIXED_QUERY_GRANT_AND_REPLACEMENT_PAIRS,
)
_bind(
    "fixed-characteristic-set-regeneration",
    FIXED_CHARACTERISTIC_SET_AND_REGENERATION_PAIR,
)
_bind("charge-counter-prevention-boundary", EFFECT_AND_REPLACEMENT_PAIRS[3])
_bind("zz-tekuthal-replacement-sibling", *EFFECT_AND_REPLACEMENT_PAIRS[4:6])
_bind("zabaz", *EFFECT_AND_REPLACEMENT_PAIRS[6:8])
_bind("damage-result-and-coin-replacement", *EFFECT_AND_REPLACEMENT_PAIRS[8:12])
_bind("decode-transmissions", *EFFECT_AND_REPLACEMENT_PAIRS[12:14])
_bind("alhammarrets-archive", *EFFECT_AND_REPLACEMENT_PAIRS[14:16])
_bind("mana-replacement-boundary", *EFFECT_AND_REPLACEMENT_PAIRS[16:18])
_bind("rancid-earth", *EFFECT_AND_REPLACEMENT_PAIRS[18:20])
_bind("cleansing-meditation", *EFFECT_AND_REPLACEMENT_PAIRS[20:22])
_bind("legacy-weapon", *EFFECT_AND_REPLACEMENT_PAIRS[22:24])
_bind("zz-tekuthal-replacement-sibling", *EFFECT_AND_REPLACEMENT_PAIRS[24:26])
_bind("oko-trickster", EFFECT_AND_REPLACEMENT_PAIRS[26])
_bind("charge-counter-destruction-boundary", EFFECT_AND_REPLACEMENT_PAIRS[27])
_bind("charge-counter-prevention-boundary", EFFECT_AND_REPLACEMENT_PAIRS[28])
_bind("charge-counter-destruction-boundary", EFFECT_AND_REPLACEMENT_PAIRS[29])
_bind(
    "fixed-life-upkeep-prevention",
    *EFFECT_AND_REPLACEMENT_PAIRS[30:33],
)
_bind("gideon-jura", DESTROY_DAMAGE_PREVENTION_PAIR)
_bind("jaya-task-mage", DESTROY_REGENERATION_PAIR)
_bind(
    "jaya-task-mage",
    *FIXED_SET_DAMAGE_AND_REGENERATION_PAIRS,
)
_bind(
    "variable-life-entry-damage-boundary",
    *FIXED_SET_DAMAGE_AND_REPLACEMENT_ORDERING_PAIRS,
)
_bind("dauthi-voidwalker", ZONE_AND_CHOICE_PAIRS[0])
_bind("sphinxs-insight", ZONE_AND_CHOICE_PAIRS[1])
_bind("variable-divided-damage-draw-boundary", ZONE_AND_CHOICE_PAIRS[2], ZONE_AND_CHOICE_PAIRS[4])
_bind("variable-role-damage-draw-boundary", ZONE_AND_CHOICE_PAIRS[3])
_bind("devour-divided-damage-boundary", DEVOUR_AND_DAMAGE_CHOICE_PAIRS[0])
_bind("devour-multiple-damage-boundary", DEVOUR_AND_DAMAGE_CHOICE_PAIRS[1])
_bind("blink-draw-target-predicate", ZONE_AND_CHOICE_PAIRS[5])
_bind("madblind-mountain", ZONE_AND_CHOICE_PAIRS[6])
_bind("zz-tapped-multiple-targets-sibling", ZONE_AND_CHOICE_PAIRS[7])
_bind("zz-tapped-random-outcome-sibling", ZONE_AND_CHOICE_PAIRS[8])
_bind("heartless-pillage", ZONE_AND_CHOICE_PAIRS[9])
_bind("whirlwind-technique", ZONE_AND_CHOICE_PAIRS[10])
_bind("madness-conditional-choice", MADNESS_AND_CHOICE_PAIRS[1])
_bind(
    "madness-divided-choice",
    MADNESS_AND_CHOICE_PAIRS[0],
    MADNESS_AND_CHOICE_PAIRS[2],
    MADNESS_AND_CHOICE_PAIRS[3],
)
_bind("madness-target-predicate", MADNESS_AND_CHOICE_PAIRS[4])
_bind("bazaar-of-wonders", PUBLIC_SET_AND_CHOICE_PAIRS[0])
_bind("gideon-champion-of-justice", PUBLIC_SET_AND_CHOICE_PAIRS[1])
_bind(
    "counter-cost-prevention-boundary",
    COST_AND_REPLACEMENT_PAIRS[0],
    COST_AND_REPLACEMENT_PAIRS[4],
)
_bind(
    "ovinomancer",
    COST_AND_REPLACEMENT_PAIRS[1],
    COST_AND_REPLACEMENT_PAIRS[5],
)
_bind("etchings-of-the-chosen", *COST_AND_REPLACEMENT_PAIRS[2:4])
_bind("etchings-of-the-chosen", *COST_AND_REPLACEMENT_PAIRS[6:8])
_bind(
    "restricted-mana-replacement-boundary",
    *RESTRICTED_MANA_AND_REPLACEMENT_PAIRS,
)
_bind("temporary-target-replacement-boundary", *TEMPORARY_TARGET_AND_REPLACEMENT_PAIRS)
_bind("bound-effect-replacement-boundary", *BOUND_EFFECT_AND_REPLACEMENT_PAIRS)
_bind("discard-multiple-damage-boundary", DISCARD_ZONE_AND_MULTIPLE_DAMAGE_PAIR)
_bind("prismatic-circle", CONTINUOUS_AND_REPLACEMENT_PAIRS[0])
_bind("kirtars-wrath-three-spirit-sibling", CONTINUOUS_AND_REPLACEMENT_PAIRS[1])
_bind("floating-shield", *CONTINUOUS_AND_REPLACEMENT_PAIRS[2:4])
_bind("continuous-prevention-boundary", CONTINUOUS_AND_REPLACEMENT_PAIRS[4])
_bind("dovin-hand-of-control", CAST_COST_MODIFIER_AND_DAMAGE_PREVENTION_PAIR)
_bind(
    "knight-of-the-holy-nimbus",
    CONTINUOUS_LAYER_AND_REGENERATION_RESIDUAL_PAIR,
)
_bind("floating-shield", *CONTINUOUS_AND_REPLACEMENT_PAIRS[5:7])
_bind("gideon-oathsworn", CONTINUOUS_AND_REPLACEMENT_PAIRS[7])
_bind("runesword", CONTINUOUS_AND_REPLACEMENT_PAIRS[8])
_bind("floating-shield", *CONTINUOUS_AND_REPLACEMENT_PAIRS[9:11])
_bind("rasputin", TRIGGER_AND_REPLACEMENT_PAIRS[0], TRIGGER_AND_REPLACEMENT_PAIRS[4])
_bind("ovinomancer", TRIGGER_AND_REPLACEMENT_PAIRS[1], TRIGGER_AND_REPLACEMENT_PAIRS[5])
_bind("kindred-discovery", *TRIGGER_AND_REPLACEMENT_PAIRS[2:4])
_bind("kindred-discovery", *TRIGGER_AND_REPLACEMENT_PAIRS[6:8])
_bind("teferis-moat", *DECLARATION_AND_REPLACEMENT_PAIRS)
_bind("shieldmage-elder", PREVENTION_AND_REPLACEMENT_PAIRS[0])
_bind("winds-of-qal-sisma", *PREVENTION_AND_REPLACEMENT_PAIRS[1:])
_bind("gideon-ally-of-zendikar", TOKEN_AND_DAMAGE_PREVENTION_PAIR)
_bind(
    "public-tap-prevention-boundary",
    PUBLIC_OBJECT_MOVEMENT_RESIDUAL_PAIRS[0],
)
_bind(
    "private-hand-conditional-boundary",
    PUBLIC_OBJECT_MOVEMENT_RESIDUAL_PAIRS[1],
)
_bind("rasputin", FIXED_SELF_ENTRY_AND_REPLACEMENT_PAIRS[0])
_bind("chromatic-armor", *FIXED_SELF_ENTRY_AND_REPLACEMENT_PAIRS[1:])
_bind(
    "dynamic-self-entry-replacement-boundary",
    *DYNAMIC_SELF_ENTRY_AND_REPLACEMENT_PAIRS,
)
_bind(
    "bewitching-leechcraft",
    TAP_STATE_HIGH_RISK_BOUNDARY_PAIRS[0],
    *TAP_STATE_HIGH_RISK_BOUNDARY_PAIRS[3:5],
)
_bind("tangle-kelp", TAP_STATE_HIGH_RISK_BOUNDARY_PAIRS[1])
_bind("pemmins-aura", TAP_STATE_HIGH_RISK_BOUNDARY_PAIRS[2])
_bind("untap-variable-entry-boundary", *TAP_STATE_HIGH_RISK_BOUNDARY_PAIRS[5:])
_bind("chandra-pyromaster", *IMPULSE_ACCESS_AND_CHOICE_PAIRS[:2])
_bind("stella-lee-wild-card", IMPULSE_ACCESS_AND_CHOICE_PAIRS[2])
_bind(
    "reanimation-saga-boundary",
    REANIMATION_RESIDUAL_BOUNDARY_PAIRS[0],
)
_bind(
    "reanimation-conditional-boundary",
    REANIMATION_RESIDUAL_BOUNDARY_PAIRS[1],
    REANIMATION_RESIDUAL_BOUNDARY_PAIRS[3],
)
_bind(
    "reanimation-multiple-target-boundary",
    REANIMATION_RESIDUAL_BOUNDARY_PAIRS[2],
)
_bind(
    "owner-zone-target-condition-boundary",
    *FIXED_OWNER_ZONE_AND_CHOICE_PAIRS,
)
_bind(
    "kirtars-wrath-three-spirit-sibling",
    *REGENERATION_PROHIBITION_AND_REPLACEMENT_PAIRS,
)

_bind("zz-variable-damage-prevention-sibling", *PROMOTED_DAMAGE_PREVENTION_SIBLING_PAIRS)
_bind("zz-unresolved-graveyard-saga-sibling", PROMOTED_GRAVEYARD_SAGA_SIBLING_PAIR)

if set(_PAIR_WITNESS) != {
    *ALL_HIGH_RISK_BOUNDARY_PAIRS,
    CAST_COST_MODIFIER_AND_DAMAGE_PREVENTION_PAIR,
}:
    raise AssertionError("high-risk witness map is incomplete")


def _record(key: str) -> CardRecord:
    witness = _WITNESSES[key]
    ordinal = tuple(sorted(_WITNESSES)).index(key) + 1
    return minimal_card_record(
        oracle_id=f"00000000-0000-4000-8000-{ordinal:012d}",
        name=witness.name,
        mana_cost=witness.mana_cost,
        mana_value=0.0,
        type_line=witness.type_line,
        oracle_text=witness.oracle_text,
        power=witness.power,
        toughness=witness.toughness,
        loyalty=witness.loyalty,
        keywords=witness.keywords,
    )


def boundary_record(database: CardDatabase, name: str) -> CardRecord:
    """Resolve explicit synthetic controls and actual pinned originals in one place."""
    if name in _WITNESSES:
        return _record(name)
    record = database.lookup(name)
    if record is None:
        raise AssertionError(f"Missing original boundary record: {name}")
    return record


def _observed_piece_ids(row: dict) -> set[str]:
    observed: set[str] = set()
    for ability in row["abilities"]:
        blockers = ability.get("blockers", {})
        observed.update(
            f"capability.{capability_id}"
            for capability_id in blockers.get("capability_ids", ())
        )
        observed.update(
            "residual." + family_id.replace(":", ".", 1)
            for family_id in blockers.get("canonical_family_ids", ())
        )
    return observed


def assert_high_risk_boundary_pairs(
    case: unittest.TestCase,
    pairs: Iterable[Pair],
    *,
    database: CardDatabase | None = None,
) -> None:
    """Prove each declared boundary pair stays blocked at runtime admission."""

    expected = tuple(pairs)
    case.assertEqual(len(expected), len(set(expected)))
    registry = load_default_capability_registry()
    owned_database = database is None
    db = database or CardDatabase(DB_PATH)
    analyzed: dict[
        str, tuple[dict, CardProgram | None, dict | None, str | None]
    ] = {}
    try:
        for pair in expected:
            key = _PAIR_WITNESS[pair]
            analysis = analyzed.get(key)
            if analysis is None:
                record = _record(key)
                oracle_ir = compile_oracle_card(
                    record,
                    capability_registry=registry,
                    capability_profile="commander_review",
                )
                program_error = None
                try:
                    program = compile_best_available_card_program(
                        db,
                        record,
                        semantic_registry=SemanticRegistry(),
                        capability_registry=registry,
                        capability_profile="commander_review",
                    )
                except (KeyError, ValueError) as exc:
                    program = None
                    program_error = str(exc)
                row = analyze_card_unlocks(
                    oracle_ir,
                    program=program,
                    program_error=program_error,
                    capabilities=registry,
                    profile="commander_review",
                )
                binding = (
                    bind_card_program_runtime(
                        program,
                        capability_registry=registry,
                        profile="commander_review",
                    )
                    if program is not None
                    else None
                )
                analysis = (row, program, binding, program_error)
                analyzed[key] = analysis
            row, program, binding, program_error = analysis
            observed = _observed_piece_ids(row)
            with case.subTest(pair=pair, witness=row["card_name"]):
                case.assertLessEqual(set(pair), observed)
                case.assertEqual("residual", row["card_program_status"])
                case.assertIsNone(row["hard_construction_failure"])
                case.assertIsNone(program_error)
                case.assertIsNotNone(program)
                case.assertIsNotNone(binding)
                if program is None or binding is None:
                    case.fail("Residual witness did not reach runtime admission")
                case.assertEqual(
                    "unresolved",
                    program.trust_closure["trust_basis"],
                )
                case.assertFalse(
                    program.trust_closure["strict_capability_ready"]
                )
                case.assertFalse(binding["strict_capability_ready"])
                case.assertFalse(binding["compatible_ready"])
                case.assertIn("trust_basis:unresolved", binding["blockers"])
                for piece_id in pair:
                    if piece_id.startswith("capability."):
                        capability_id = piece_id.removeprefix("capability.")
                        capability = registry.capability(capability_id)
                        case.assertIsNotNone(capability)
                        case.assertEqual("trusted", capability["status"])
                        case.assertTrue(
                            any(
                                capability_id
                                in ability.get("blockers", {}).get(
                                    "capability_ids", ()
                                )
                                for ability in row["abilities"]
                            )
                        )
                    else:
                        family_id = piece_id.removeprefix("residual.").replace(
                            ".", ":", 1
                        )
                        case.assertTrue(
                            any(
                                ability["status"] != "exact"
                                and family_id
                                in ability.get("blockers", {}).get(
                                    "canonical_family_ids", ()
                                )
                                for ability in row["abilities"]
                            )
                        )
    finally:
        if owned_database:
            db.close()


__all__ = [
    "ALL_HIGH_RISK_BOUNDARY_PAIRS",
    "ATTACHED_CHARACTERISTIC_AND_DAMAGE_PREVENTION_PAIR",
    "CAST_COST_MODIFIER_AND_DAMAGE_PREVENTION_PAIR",
    "CONTINUOUS_LAYER_AND_REGENERATION_RESIDUAL_PAIR",
    "ATTACHMENT_AND_CONTINUOUS_PAIRS",
    "CONTINUOUS_AND_REPLACEMENT_PAIRS",
    "COST_AND_REPLACEMENT_PAIRS",
    "DECLARATION_AND_REPLACEMENT_PAIRS",
    "DESTROY_DAMAGE_PREVENTION_PAIR",
    "DESTROY_REGENERATION_PAIR",
    "DYNAMIC_SELF_ENTRY_AND_REPLACEMENT_PAIRS",
    "EFFECT_AND_REPLACEMENT_PAIRS",
    "FIXED_CHARACTERISTIC_SET_AND_REGENERATION_PAIR",
    "FIXED_ATTACHMENT_ACTION_AND_CONTINUOUS_PAIRS",
    "FIXED_RESTRICTED_EQUIP_AND_CONTINUOUS_PAIRS",
    "FIXED_SET_DAMAGE_AND_REGENERATION_PAIRS",
    "FIXED_SET_DAMAGE_AND_REPLACEMENT_ORDERING_PAIRS",
    "FIXED_QUERY_GRANT_AND_REPLACEMENT_PAIRS",
    "FIXED_SELF_ENTRY_AND_REPLACEMENT_PAIRS",
    "IMPULSE_ACCESS_AND_CHOICE_PAIRS",
    "MADNESS_AND_CHOICE_PAIRS",
    "PREVENTION_AND_REPLACEMENT_PAIRS",
    "PUBLIC_OBJECT_MOVEMENT_RESIDUAL_PAIRS",
    "PUBLIC_SET_AND_CHOICE_PAIRS",
    "REANIMATION_RESIDUAL_BOUNDARY_PAIRS",
    "REGENERATION_PROHIBITION_AND_CONTINUOUS_PAIRS",
    "REGENERATION_PROHIBITION_AND_REPLACEMENT_PAIRS",
    "RESTRICTED_MANA_AND_REPLACEMENT_PAIRS",
    "TEMPORARY_TARGET_AND_REPLACEMENT_PAIRS",
    "BOUND_EFFECT_AND_REPLACEMENT_PAIRS",
    "DISCARD_ZONE_AND_MULTIPLE_DAMAGE_PAIR",
    "TAP_STATE_HIGH_RISK_BOUNDARY_PAIRS",
    "TOKEN_AND_DAMAGE_PREVENTION_PAIR",
    "TRIGGER_AND_REPLACEMENT_PAIRS",
    "TYPED_ATTACHMENT_AND_CONTINUOUS_PAIRS",
    "ZONE_AND_CHOICE_PAIRS",
    "assert_high_risk_boundary_pairs",
]

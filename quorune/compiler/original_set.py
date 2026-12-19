"""CR 206.3 membership queries, independent of the physical printing.

The three lists below are transcribed from CR 206.3a-c, 2026-11-06
(524f5195a1e5). Each line is one name, including punctuation within names.
Only the selector is modeled here. Costs, source exclusions, restrictions
and zone changes belong to the consuming card programs.
"""

from __future__ import annotations

from enum import Enum
from functools import cache
from types import MappingProxyType
from typing import TYPE_CHECKING

from ..card_printing import normalized_printing_name
from ..carddb_characteristics import library_card_rules_names, public_object_rules_names

if TYPE_CHECKING:
    from ..carddb import CardRecord
    from ..engine import CommanderEngine


class OriginalSet(Enum):
    """Bind each erratum to its rule, set and permitted object domains."""

    CITY = ("206.3a", "City in a Bottle", "Arabian Nights")
    SYLEX = ("206.3b", "Golgothian Sylex", "Antiquities")
    CHIME = ("206.3c", "Apocalypse Chime", "Homelands")

    @classmethod
    def for_source(cls, source: str) -> OriginalSet:
        for selector in cls:
            if source == selector.value[1]:
                return selector
        raise ValueError("Unknown original-set reference")

    def _matches_names(self, names: tuple[str, ...]) -> bool:
        index = _name_index(self)
        return any(normalized_printing_name(name) in index for name in names)

    def matches_card(self, record: CardRecord) -> bool:
        """Evaluate a catalog card outside the stack, never a hidden object."""
        if self is not OriginalSet.CITY or record.layout in {
            "token", "double_faced_token", "emblem", "art_series",
        }:
            return False
        return self._matches_names(library_card_rules_names(record))

    def permanent_refs(self, engine: CommanderEngine) -> tuple[str, ...]:
        """Read one public snapshot, returning only matching public references.

        No effective names or object identities are cached across calls. Direct
        battlefield iteration avoids projecting choices for cards in hand.
        """
        refs = []
        for card in engine.state.cards.values():
            if (card.zone != "battlefield" or card.object_kind not in {"card", "token"}
                    or card.face_down or card.phased_out):
                continue
            names = public_object_rules_names(card, engine._effective_card_data(card))
            if self._matches_names(names):
                refs.append(card.ref)
        return tuple(sorted(refs))


@cache
def _name_index(selector: OriginalSet) -> frozenset[str]:
    # Reuse the engine's English aliases and punctuation normalization.
    return frozenset(
        normalized_printing_name(name) for name in _NAMES[selector].splitlines()
    )


_NAMES = MappingProxyType({
    OriginalSet.CITY: """\
Abu Ja’far
Aladdin
Aladdin’s Lamp
Aladdin’s Ring
Ali Baba
Ali from Cairo
Army of Allah
Bazaar of Baghdad
Bird Maiden
Bottle of Suleiman
Brass Man
Camel
City in a Bottle
City of Brass
Cuombajj Witches
Cyclone
Dancing Scimitar
Dandân
Desert
Desert Nomads
Desert Twister
Diamond Valley
Drop of Honey
Ebony Horse
Elephant Graveyard
El-Hajjâj
Erg Raiders
Erhnam Djinn
Eye for an Eye
Fishliver Oil
Flying Carpet
Flying Men
Ghazbán Ogre
Giant Tortoise
Guardian Beast
Hasran Ogress
Hurr Jackal
Ifh-Biff Efreet
Island Fish Jasconius
Island of Wak-Wak
Jandor’s Ring
Jandor’s Saddlebags
Jeweled Bird
Jihad
Junún Efreet
Juzám Djinn
Khabál Ghoul
King Suleiman
Kird Ape
Library of Alexandria
Magnetic Mountain
Merchant Ship
Metamorphosis
Mijae Djinn
Moorish Cavalry
Nafs Asp
Oasis
Old Man of the Sea
Oubliette
Piety
Pyramids
Repentant Blacksmith
Ring of Ma’rûf
Rukh Egg
Sandals of Abdallah
Sandstorm
Serendib Djinn
Serendib Efreet
Shahrazad
Sindbad
Singing Tree
Sorceress Queen
Stone-Throwing Devils
Unstable Mutation
War Elephant
Wyluli Wolf
Ydwen Efreet
""",
    OriginalSet.SYLEX: """\
Amulet of Kroog
Argivian Archaeologist
Argivian Blacksmith
Argothian Pixies
Argothian Treefolk
Armageddon Clock
Artifact Blast
Artifact Possession
Artifact Ward
Ashnod’s Altar
Ashnod’s Battle Gear
Ashnod’s Transmogrant
Atog
Battering Ram
Bronze Tablet
Candelabra of Tawnos
Circle of Protection: Artifacts
Citanul Druid
Clay Statue
Clockwork Avian
Colossus of Sardia
Coral Helm
Crumble
Cursed Rack
Damping Field
Detonate
Drafna’s Restoration
Dragon Engine
Dwarven Weaponsmith
Energy Flux
Feldon’s Cane
Gaea’s Avenger
Gate to Phyrexia
Goblin Artisans
Golgothian Sylex
Grapeshot Catapult
Haunting Wind
Hurkyl’s Recall
Ivory Tower
Jalum Tome
Martyrs of Korlis
Mightstone
Millstone
Mishra’s Factory
Mishra’s War Machine
Mishra’s Workshop
Obelisk of Undoing
Onulet
Orcish Mechanics
Ornithopter
Phyrexian Gremlins
Power Artifact
Powerleech
Priest of Yawgmoth
Primal Clay
The Rack
Rakalite
Reconstruction
Reverse Polarity
Rocket Launcher
Sage of Lat-Nam
Shapeshifter
Shatterstorm
Staff of Zegon
Strip Mine
Su-Chi
Tablet of Epityr
Tawnos’s Coffin
Tawnos’s Wand
Tawnos’s Weaponry
Tetravus
Titania’s Song
Transmute Artifact
Triskelion
Urza’s Avenger
Urza’s Chalice
Urza’s Mine
Urza’s Miter
Urza’s Power Plant
Urza’s Tower
Wall of Spears
Weakstone
Xenic Poltergeist
Yawgmoth Demon
Yotian Soldier
""",
    OriginalSet.CHIME: """\
Abbey Gargoyles
Abbey Matron
Aether Storm
Aliban’s Tower
Ambush
Ambush Party
Anaba Ancestor
Anaba Bodyguard
Anaba Shaman
Anaba Spirit Crafter
An-Havva Constable
An-Havva Inn
An-Havva Township
An-Zerrin Ruins
Apocalypse Chime
Autumn Willow
Aysen Abbey
Aysen Bureaucrats
Aysen Crusader
Aysen Highway
Baki’s Curse
Baron Sengir
Beast Walkers
Black Carriage
Broken Visage
Carapace
Castle Sengir
Cemetery Gate
Chain Stasis
Chandler
Clockwork Gnomes
Clockwork Steed
Clockwork Swarm
Coral Reef
Dark Maze
Daughter of Autumn
Death Speakers
Didgeridoo
Drudge Spell
Dry Spell
Dwarven Pony
Dwarven Sea Clan
Dwarven Trader
Ebony Rhino
Eron the Relentless
Evaporate
Faerie Noble
Feast of the Unicorn
Feroz’s Ban
Folk of An-Havva
Forget
Funeral March
Ghost Hounds
Giant Albatross
Giant Oyster
Grandmother Sengir
Greater Werewolf
Hazduhr the Abbot
Headstone
Heart Wolf
Hungry Mist
Ihsan’s Shade
Irini Sengir
Ironclaw Curse
Jinx
Joven
Joven’s Ferrets
Joven’s Tools
Koskun Falls
Koskun Keep
Labyrinth Minotaur
Leaping Lizard
Leeches
Mammoth Harness
Marjhan
Memory Lapse
Merchant Scroll
Mesa Falcon
Mystic Decree
Narwhal
Orcish Mine
Primal Order
Prophecy
Rashka the Slayer
Reef Pirates
Renewal
Retribution
Reveka, Wizard Savant
Root Spider
Roots
Roterothopter
Rysorian Badger
Samite Alchemist
Sea Sprite
Sea Troll
Sengir Autocrat
Sengir Bats
Serra Aviary
Serra Bestiary
Serra Inquisitors
Serra Paladin
Serrated Arrows
Shrink
Soraya the Falconer
Spectral Bears
Timmerian Fiends
Torture
Trade Caravan
Truce
Veldrane of Sengir
Wall of Kelp
Willow Faerie
Willow Priestess
Winter Sky
Wizards’ School
""",
})

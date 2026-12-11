"""An original Mind's Desire and its Storm copy each shuffle before free play."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.impulse_access import current_temporary_play_permission
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.impulse_access_capability_shapes import SHUFFLED_TOP_FREE_SPELL_CAPABILITY, fixed_impulse_access_node_capabilities
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database


DESIRE = "Mind's Desire"


class MindsDesireTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "minds-desire-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            cards = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in cards}
            ids = {card["oracle_id"] for card in cards}
            document["cards"] = cards
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "minds-desire.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(DESIRE, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_minds_desire_storm_copies_each_shuffle_and_keep_separate_original_free_play(self):
        game = self.session(702401)
        source = self.add(game.engine, DESIRE, zone="hand", ref="desire-source")
        earlier = self.add(game.engine, "Cremate", zone="hand", ref="desire-earlier-cast")
        earlier_target = self.add(game.engine, "Plains", seat="B", zone="graveyard", ref="desire-earlier-target")
        ZoneTransitionOwner(game.engine).move_cards_simultaneously(
            tuple((object_id, "exile") for object_id in game.state.players["A"].zones["library"]),
            reason="fixture library contents", log=False,
        )
        candidates = tuple(self.add(game.engine, "Grizzly Bears", zone="library", ref=f"desire-possible-{index}")
                           for index in range(3))
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 4, "U": 2, "B": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", earlier, [earlier_target.ref])
        self.resolve_top(game)
        self.assertEqual(2, len(game.state.players["A"].zones["library"]))
        shuffles = sum(event.code == "library.shuffle" and event.actor == "A" for event in game.state.events)
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.assertEqual("spell_copy", game.state.stack[-1].kind)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(shuffles + 1, sum(event.code == "library.shuffle" and event.actor == "A" for event in game.state.events))
        self.assertEqual(1, len(game.state.players["A"].zones["library"]))
        self.resolve_top(game)
        self.assertEqual(shuffles + 2, sum(event.code == "library.shuffle" and event.actor == "A" for event in game.state.events))
        granted = tuple(game.state.cards[card.object_id] for card in candidates
                        if game.state.cards[card.object_id].zone == "exile")
        self.assertEqual(2, len(granted))
        for card in granted:
            permission = current_temporary_play_permission(game.state, "A", card)
            self.assertTrue(permission["without_mana_cost"] and permission["allow_land"])
            self.assertIsNone(current_temporary_play_permission(game.state, "B", card))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        game = self.replay(game, load=True)
        self.cast_for(game, "A", granted[0])
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[granted[0].object_id].zone)
        self.assertIsNone(current_temporary_play_permission(game.state, "A", game.state.cards[granted[0].object_id]))
        self.assertTrue(current_temporary_play_permission(game.state, "A", game.state.cards[granted[1].object_id]))
        self.replay(game, load=True)

    def test_minds_desire_kills_exile_only_and_reordered_shuffle_mutations(self):
        card = self.db.lookup(DESIRE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status)
        spell, = (node for node in ir.faces[0].nodes if SHUFFLED_TOP_FREE_SPELL_CAPABILITY in node.capability_dependencies)
        self.assertEqual((), fixed_impulse_access_node_capabilities(
            effects=tuple(reversed(spell.effects)), target_schema=None, mechanic_ids=spell.mechanics,
        ))
        for old, new in (("Shuffle your library. Then ", ""), ("without paying its mana cost", "by paying {2}"),
                         ("the top card", "the top two cards")):
            changed = compile_oracle_card(replace(card, oracle_text=card.oracle_text.replace(old, new)), **options)
            self.assertFalse(any(SHUFFLED_TOP_FREE_SPELL_CAPABILITY in node.capability_dependencies
                                 for face in changed.faces for node in face.nodes))

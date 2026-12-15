from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.opponent_library_search import (
    OPPONENT_SEARCH_SACRIFICE_LIFE_CAPABILITY, opponent_library_search_runtime_dependencies,
)
from scripts.build_test_database import build_fixture_database


class OpponentLibrarySearchSacrificeLifeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "opponent-library-search-sacrifice.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/opponent-library-search-sacrifice-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Committed opponent search and sacrifice", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_printed_observer_requires_native_scope_and_unchanged_order_and_actor(self):
        record = self.db.lookup("Ob Nixilis, Unshackled", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = (node for node in ir.faces[0].nodes if node.event == "library.searched")
                self.assertIsNone(node.target_schema)
                self.assertIn(OPPONENT_SEARCH_SACRIFICE_LIFE_CAPABILITY, node.capability_dependencies)
                sacrifice, life = node.effects
                self.assertEqual(["$context.player"], sacrifice["players"])
                self.assertEqual({"op": "life", "player": "$context.player", "delta": -10}, life)
                with patch("quorune.native_rules.native.native_searcher_sacrifice_creature_and_life_text",
                           return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

        game = self.session(35090008)
        card = self.add(game.engine, record.name)
        trigger, = (program for program in game.engine.semantics.programs_for_oracle(card.oracle_id)
                    if program.event == "library.searched")
        sacrifice, life = trigger.effects
        for effects in ((life, sacrifice), (sacrifice, {**life, "player": "$controller"})):
            with self.assertRaisesRegex(ValueError, "original own-library event and result"):
                opponent_library_search_runtime_dependencies(replace(trigger, effects=effects))

    def test_opponent_completes_private_search_then_sacrifices_before_life_loss(self):
        for victim in (True, False):
            with self.subTest(victim=victim):
                game = self.session(35090009 + int(victim))
                source = self.add(game.engine, "Ob Nixilis, Unshackled")
                own = self.add(game.engine, "Worldly Tutor", zone="hand", ref="ob-own-search")
                opposing = self.add(game.engine, "Worldly Tutor", seat="B", zone="hand", ref="ob-opponent-search")
                hidden = self.add(game.engine, "Grizzly Bears", seat="B", zone="library", ref="ob-private-search")
                foreign = self.add(game.engine, "Grizzly Bears", seat="C", ref="ob-foreign-creature")
                creature = (self.add(game.engine, "Grizzly Bears", seat="B", ref="ob-eligible-creature")
                            if victim else None)
                self.assert_closed(game, source)
                self.prepare(game, mana={"G": 1})
                game.state.players["B"].mana_pool["G"] = 1
                self.checkpoint(game)
                life_before = {seat: game.state.players[seat].life for seat in "ABCD"}

                self.cast(game, "A", own)
                self.assertEqual("semantic.search", self.resolve(game).kind)
                response = {"action_id": "choose", "search_cards": []}
                result = game.act("pilot:A", response)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(0, self.trigger_count(game, source))

                self.cast(game, "B", opposing)
                self.assertEqual("semantic.search", self.resolve(game).kind)
                self.assertEqual(0, self.trigger_count(game, source))
                self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
                result = game.act("pilot:B", response)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(1, self.trigger_count(game, source))
                choice = self.resolve(game)
                if creature is not None:
                    self.assertEqual(("choice.apnap", ["B"]), (choice.kind, choice.actors))
                    self.assertEqual(life_before["B"], game.state.players["B"].life)
                    before = authoritative_state_hash(game.state)
                    for seat, ref in (("A", creature.ref), ("B", foreign.ref)):
                        result = game.act(f"pilot:{seat}", {"action_id": "choose", "cards": [ref]})
                        self.assertFalse(result.ok, result.summary)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    game = self.replay(game, load=True)
                    accepted = game.act("pilot:B", {"action_id": "choose", "cards": [creature.ref]})
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("graveyard", game.state.cards[creature.object_id].zone)
                else:
                    self.assertIsNone(choice)
                self.assertEqual(life_before["B"] - 10, game.state.players["B"].life)
                for seat in "ACD":
                    self.assertEqual(life_before[seat], game.state.players[seat].life)
                self.assertEqual(int(victim), game.state.cards[source.object_id].counters.get("+1/+1", 0))
                self.assertEqual("battlefield", game.state.cards[foreign.object_id].zone)
                self.replay(game, load=True)

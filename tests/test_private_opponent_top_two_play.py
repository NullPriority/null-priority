import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.mana_restrictions import exile_play_mana_mode
from quorune.oracle_ir import compile_oracle_card
from quorune.private_opponent_library_cast_model import (
    PRIVATE_OPPONENT_TOP_TWO_PLAY_CAPABILITY, validate_private_opponent_library_cast_selection,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.spell_mana_payments import cast_mana_spend_context
from scripts.build_test_database import build_fixture_database


class PrivateOpponentTopTwoPlayTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "private-opponent-top-two.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/private-opponent-top-two-play-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Opponent top two private play", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_native_printed_window_needs_its_opponent_and_single_bottom_card(self):
        record = self.db.lookup("Siphon Insight", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                spell, = (node for node in ir.faces[0].nodes if node.event == "resolve")
                self.assertIn(PRIVATE_OPPONENT_TOP_TWO_PLAY_CAPABILITY, spell.capability_dependencies)
                self.assertEqual("opponent", spell.target_schema["player_relation"])
                effect, = spell.effects
                for changed in ({"look_count": 3}, {"selected_reveal": True}, {"remainder_order": "random"}):
                    with self.assertRaises(ValueError):
                        validate_private_opponent_library_cast_selection({**effect, **changed})
                with patch("quorune.native_rules.native.is_private_opponent_top_two_play_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_real_private_selection_moves_one_card_to_original_opponents_bottom_and_plays_land(self):
        game = self.session(37680001)
        source = self.add(game.engine, "Siphon Insight", zone="hand")
        untouched = self.add(game.engine, "Grizzly Bears", seat="B", zone="library", ref="siphon-untouched")
        other = self.add(game.engine, "Swamp", seat="B", zone="library", ref="siphon-bottom")
        picked = self.add(game.engine, "Island", seat="B", zone="library", ref="siphon-selected-land")
        for card in (untouched, other, picked):
            card.known_to = []
            card.revealed_to = []
        self.assert_closed(game, source)
        self.prepare(game, mana={"U": 1, "B": 1})
        self.checkpoint(game)
        shuffles = game.state.players["B"].stats.get("shuffle_count", 0)

        self.cast(game, "A", source, ["B"])
        choice = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (choice.kind, choice.actors))
        a_packet = json.dumps(game.packet("pilot:A", full=True))
        self.assertIn(picked.ref, a_packet)
        self.assertIn(other.ref, a_packet)
        self.assertNotIn(untouched.ref, a_packet)
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(principal, full=True))
            self.assertNotIn(picked.ref, packet)
            self.assertNotIn(other.ref, packet)
        before = authoritative_state_hash(game.state)
        for seat, refs in (("A", [untouched.ref]), ("B", [picked.ref])):
            result = game.act(f"pilot:{seat}", {"action_id": "choose", "cards": refs})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))

        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "cards": [picked.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        card = game.state.cards[picked.object_id]
        self.assertTrue(card.face_down)
        self.assertEqual("exile", card.zone)
        library = game.state.players["B"].zones["library"]
        self.assertEqual((other.object_id, untouched.object_id), (library[0], library[-1]))
        self.assertEqual(shuffles, game.state.players["B"].stats.get("shuffle_count", 0))
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        land, = (row for row in actions if row.get("card") == card.ref and row["action"] == "play_land")
        result = game.act("pilot:A", {"action_id": land["id"]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(("B", "A", "battlefield"),
                         tuple(getattr(game.state.cards[picked.object_id], field)
                               for field in ("owner", "controller", "zone")))
        self.replay(game, load=True)

    def test_real_flashback_grants_colored_mana_spending_for_the_exiled_spell(self):
        game = self.session(37680002)
        source = self.add(game.engine, "Siphon Insight", zone="graveyard")
        stolen = self.add(game.engine, "Lightning Bolt", seat="B", zone="library", ref="siphon-stolen-bolt")
        white = self.add(game.engine, "Plains", ref="siphon-white-payment")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 1, "U": 1, "B": 1})
        self.checkpoint(game)

        flashback = self.action(game, "A", source)
        result = game.act("pilot:A", {"action_id": flashback["id"], "cost_option": "flashback",
                                     "targets": ["B"], "pay": "manual", "payment": {"C": 1, "U": 1, "B": 1}})
        self.assertTrue(result.ok, result.summary)
        choice = self.resolve(game)
        self.assertEqual(["A"], choice.actors)
        result = game.act("pilot:A", {"action_id": "choose", "cards": [stolen.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        exile = game.state.cards[stolen.object_id]
        self.assertEqual("exile", exile.zone)
        context = cast_mana_spend_context(game.engine, "A", exile, "Instant")
        self.assertEqual("any_color", exile_play_mana_mode(context, "A").value)
        self.assertFalse(game.state.cards[white.object_id].tapped)

        life = game.state.players["C"].life
        self.cast_for(game, "A", exile, ["C"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life - 3, game.state.players["C"].life)
        self.assertEqual("graveyard", game.state.cards[stolen.object_id].zone)
        self.replay(game, load=True)

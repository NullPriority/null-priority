"""A single land target precedes an optional set. Public hand size follows reveal."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class OrderedLandAndHandResultTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "ordered-results.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/independent-target-clause-cards.json",
            ROOT / "tests/fixtures/ordered-land-and-hand-results.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Ordered results", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_reveal_and_count_the_same_hand_before_controller_gain(self):
        game = self.session(60832000)
        spell = self.add(game.engine, "Search Warrant", zone="hand")
        witness = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand", ref="revealed-hand")
        hidden = self.add(game.engine, "Grizzly Bears", seat="C", zone="hand", ref="unrelated-hand")
        self.assert_closed(game, spell)
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        reveal, gain = program.effects
        for effects in ((gain, reveal), (reveal, {**gain, "delta": 2}), (reveal, {**gain, "player": "$target.0"})):
            changed = replace(program, effects=effects)
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile="commander_review",
            )["strict"])
        self.prepare(game, mana={"W": 1, "U": 1})
        self.checkpoint(game)
        self.cast(game, "A", spell, ["B"])
        game = self.replay(game, load=True)
        self.assertNotIn(witness.ref, json.dumps(game.packet("pilot:D", full=True)))
        hand_size = len(game.state.players["B"].zones["hand"])
        observations = []
        inspect = game.engine.inspect_hand_intent

        def observe(intent):
            observations.append((intent.player, game.state.players["A"].life, intent.public))
            return inspect(intent)

        with patch.object(game.engine, "inspect_hand_intent", side_effect=observe):
            self.assertIsNone(self.resolve(game))
        self.assertEqual([("B", 40, True)], observations)
        self.assertEqual(40 + hand_size, game.state.players["A"].life)
        self.assertEqual(40, game.state.players["B"].life)
        packet = json.dumps(game.packet("pilot:D", full=True))
        self.assertIn(witness.ref, packet)
        self.assertNotIn(hidden.ref, packet)
        self.replay(game, load=True)

    def test_destroy_land_then_prevent_only_selected_creatures_from_blocking(self):
        for count in (0, 2):
            with self.subTest(count=count):
                game = self.session(60832010 + count)
                spell = self.add(game.engine, "Seismic Shift", zone="hand")
                land = self.add(game.engine, "Island", seat="C")
                attacker = self.add(game.engine, "Grizzly Bears", ref="attacker")
                blockers = [self.add(game.engine, "Grizzly Bears", seat="B", ref=f"blocker-{i}") for i in range(3)]
                self.assert_closed(game, spell)
                self.prepare(game, mana={"R": 1, "C": 3})
                self.checkpoint(game)
                self.priority(game, "A")
                first = {"group": "clause_0", "ref": land.ref}
                rest = [{"group": "clause_1", "ref": card.ref} for card in blockers]
                command = {"action_id": "cast:" + spell.ref, "pay": "auto"}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {**command, "targets": [first, *rest]}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", {**command, "targets": [first, *rest[:count]]})
                self.assertTrue(result.ok, result.summary)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
                attacker = game.state.cards[attacker.object_id]
                for index, card in enumerate(blockers):
                    self.assertEqual(index >= count, game.engine._can_block(attacker, game.state.cards[card.object_id])[0])
                self.replay(game, load=True)

    def test_unowned_neighbors_remain_residual(self):
        for name, old, new in (("Search Warrant", "that player's hand", "another player's hand"),
                               ("Seismic Shift", "Up to two", "Up to X")):
            source = self.db.lookup(name)
            changed = replace(source, oracle_text=source.oracle_text.replace(old, new))
            ir = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", ir.status)

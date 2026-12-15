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
from scripts.build_test_database import build_fixture_database


class SubtletyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "subtlety.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/subtlety-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Subtlety owner’s library choice", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_exact_native_entry_targets_one_creature_or_planeswalker_spell(self):
        record = self.db.lookup("Subtlety", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                trigger, = (node for node in ir.faces[0].nodes if node.event == "permanent.enter.self")
                self.assertEqual(["creature", "planeswalker"], trigger.target_schema["types_any"])
                self.assertEqual(1, trigger.target_schema["up_to"])
                with patch("_quorune_rules_native.native_entry_spell_owner_library_text",
                           return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_uncounterable_spell_owner_selects_library_edge_and_replays(self):
        for position in ("top", "bottom"):
            with self.subTest(position=position):
                game = self.session(34640010 + (position == "bottom"))
                target = self.add(game.engine, "Carnage Tyrant", zone="hand")
                source = self.add(game.engine, "Subtlety", seat="B", zone="hand")
                hidden = self.add(game.engine, "Generic Bound Body", seat="D", zone="hand", ref="subtlety-hidden")
                self.assert_closed(game, target)
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 4, "G": 2})
                game.state.players["B"].mana_pool.update({"C": 2, "U": 2})
                self.checkpoint(game)

                self.cast(game, "A", target)
                target_ref = game.state.stack[-1].ref
                self.cast(game, "B", source)
                self.target(game, "B", [target_ref])
                decision = self.resolve(game)
                self.assertIsNotNone(decision)
                self.assertEqual(["A"], decision.actors)

                command = {"action_id": "choose", "choice": position}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                outcome = game.act("pilot:A", command)
                self.assertTrue(outcome.ok, outcome.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("library", game.state.cards[target.object_id].zone)
                library = game.state.players["A"].zones["library"]
                self.assertEqual(target.object_id, library[-1 if position == "top" else 0])
                self.assertNotIn(hidden.ref, repr(game.packet("pilot:B", full=True)))
                self.replay(game, load=True)

    def test_actual_entry_cannot_choose_an_instant_and_can_choose_zero(self):
        game = self.session(34640012)
        target = self.add(game.engine, "Generic Bound Body", seat="C")
        instant = self.add(game.engine, "Unsummon", zone="hand")
        source = self.add(game.engine, "Subtlety", seat="B", zone="hand")
        self.prepare(game, mana={"U": 1})
        game.state.players["B"].mana_pool.update({"C": 2, "U": 2})
        self.checkpoint(game)

        self.cast(game, "A", instant, [target.ref])
        instant_ref = game.state.stack[-1].ref
        self.cast(game, "B", source)
        self.until(game, lambda g: getattr(g.state.pending_decision, "kind", None) == "semantic.target")
        command = {"action_id": "choose", "targets": [instant_ref]}
        self.assertFalse(game.act("pilot:B", command).ok)
        self.target(game, "B", [])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[instant.object_id].zone)
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.replay(game, load=True)

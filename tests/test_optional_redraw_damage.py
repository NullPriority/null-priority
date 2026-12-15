from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.optional_whole_hand_redraw import DAMAGE_CAPABILITY, TABLE_REDRAW_THEN_DAMAGE_VERSION
from scripts.build_test_database import build_fixture_database


class OptionalRedrawDamageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "optional-redraw-damage.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/optional-redraw-damage-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Optional hand redraw with opposing damage", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_native_original_keeps_exact_redraw_damage_and_flashback_siblings(self):
        record = self.db.lookup("Snort", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                spell, = (node for node in ir.faces[0].nodes if node.event == "resolve")
                effect, = spell.effects
                self.assertEqual(TABLE_REDRAW_THEN_DAMAGE_VERSION, effect["schema_version"])
                self.assertEqual(5, effect["count"])
                self.assertIn(DAMAGE_CAPABILITY, spell.capability_dependencies)
                with patch.object(native, "DamageEventBindings", wraps=native.DamageEventBindings) as owner:
                    owner.optional_hand_redraw_damage_source.return_value = None
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_real_apnap_redraw_damages_only_accepting_opponents_including_an_empty_hand(self):
        game = self.session(38080001)
        spell = self.add(game.engine, "Snort", zone="hand")
        for object_id in tuple(game.state.players["B"].zones["hand"]):
            game.engine.move_card(object_id, "library", position="bottom", log=False, semantic_events=False)
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 7, "R": 3})
        self.checkpoint(game)
        life = {seat: game.state.players[seat].life for seat in "ABCD"}
        hand = {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABCD"}

        self.cast(game, "A", spell)
        decisions = {"A": "discard_and_draw", "B": "discard_and_draw", "C": "decline", "D": "discard_and_draw"}
        for seat, chosen in decisions.items():
            decision = self.resolve(game)
            self.assertEqual([seat], decision.actors)
            command = {"action_id": "choose", "choice": chosen}
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:" + ("B" if seat == "A" else "A"), command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            if seat == "D":
                game = self.replay(game, load=True)
            result = game.act("pilot:" + seat, command)
            self.assertTrue(result.ok, result.summary)
        for seat in ("A", "D"):
            order = self.resolve(game)
            self.assertEqual(("semantic.choice", [seat]), (order.kind, order.actors))
            schema = order.payload_by_actor[seat]["legal_actions"][0]["choice_schema"]
            self.assertEqual("bottom_to_top", schema["order"])
            self.assertEqual(hand[seat] - int(seat == "A"), len(schema["legal_refs"]))
            result = game.act("pilot:" + seat, {"action_id": "choose", "cards": schema["legal_refs"]})
            self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, hand["B"])
        for seat in "ABD":
            self.assertEqual(5, len(game.state.players[seat].zones["hand"]))
        self.assertEqual(hand["C"], len(game.state.players["C"].zones["hand"]))
        for seat in "ABCD":
            self.assertEqual(life[seat] - (5 if seat in "BD" else 0), game.state.players[seat].life)
        self.replay(game, load=True)

"""A modal trigger locks the mode on placement but counts when resolving."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.query_effect_amount_model import MAX_SHARED_TYPE_AMOUNT_CAPABILITY, maximum_shared_type_amount_spec
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class ControlledTypeMaximumActions(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "maximum.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
                                ROOT / "tests/fixtures/priority23-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Maximum", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_maximum_requires_exact_controller_and_capability(self):
        from quorune.compiler.public_query_effect_amounts import _fixed_shape_effects

        self.assert_requires_capability("496ecb73-f508-4ac7-b101-23e03404580f", MAX_SHARED_TYPE_AMOUNT_CAPABILITY)
        value = maximum_shared_type_amount_spec().to_dict()
        self.assertIsNone(_fixed_shape_effects([{"op": "life", "player": "$target.0", "delta": value}]))
        self.assertIsNone(_fixed_shape_effects([{"op": "draw", "player": "$controller", "count": value}]))

    def play_maximum(self, mode, response, count):
        game = self.session(603233010 + mode + 10 * response)
        source = self.add(game.engine, "Skemfar Shadowsage", zone="hand")
        self.assert_closed(game, source)
        if response:
            bear = self.add(game.engine, "Grizzly Bears", ref="bear-first")
            self.add(game.engine, "Grizzly Bears", ref="bear-second")
            self.add(game.engine, "Grizzly Bears", ref="bear-third")
            bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Grizzly Bears", seat="B", ref="foreign-first")
        self.add(game.engine, "Grizzly Bears", seat="C", ref="foreign-second")
        self.prepare(game, mana={"C": 3, "B": 1})
        if response:
            game.state.players["B"].mana_pool.update({"U": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        command = {"action_id": "choose", "modes": [f"mode_{mode}"], "targets": []}
        before = authoritative_state_hash(game.state)
        for pilot, selection in (("pilot:C", command), ("pilot:A", {**command, "modes": ["mode_1", "mode_2"]})):
            self.assertFalse(game.act(pilot, selection).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {**command, "modes": [f"mode_{3 - mode}"]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        if response:
            self.cast_for(game, "B", bounce, [bear.ref])
            self.resolve_top(game)
            self.assertEqual("hand", game.state.cards[bear.object_id].zone)
        game = self.replay(game, load=True)
        life = {seat: game.state.players[seat].life for seat in "ABCD"}
        self.assertIsNone(self.resolve(game))
        for seat, previous in life.items():
            change = (count if seat == "A" else 0) if mode == 2 else (0 if seat == "A" else -count)
            self.assertEqual(previous + change, game.state.players[seat].life, "maximum life mismatch")
        self.replay(game)

    def test_maximum_opponents_use_current_group_after_response(self):
        self.play_maximum(1, True, 2)

    def test_maximum_gain_includes_source_and_excludes_opposing_creatures(self):
        self.play_maximum(2, False, 1)

    def test_maximum_resolution_mutation_changes_actual_life(self):
        with patch("quorune.native_rules.native.native_shared_creature_maximum", return_value=3):
            with self.assertRaisesRegex(AssertionError, "maximum life mismatch"):
                self.play_maximum(1, True, 2)

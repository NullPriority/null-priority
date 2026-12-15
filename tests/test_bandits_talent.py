"""Level three reads current opponents' anonymous hand sizes in its own draw step."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.opponent_hand_threshold_draw import AMOUNT, CAPABILITY
from scripts.build_test_database import build_fixture_database


SOURCE = "Bandit's Talent"
COMMANDER = "Generic Bound Commander"
FILLER = "Generic Bound Plains"


class BanditsTalentTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        support["cards"] = [row for row in support["cards"] if row["name"] in {COMMANDER, FILLER}]
        support["rulings"] = []
        filtered = folder / "bound-support.json"
        filtered.write_text(json.dumps(support), encoding="utf-8")
        db = folder / "bandits-talent.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bandits-talent-cards.json", filtered], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(SOURCE, [DeckEntry(COMMANDER, 1, "commander"),
                                             DeckEntry(FILLER, 30)], [COMMANDER])

    def _keep_hand(self, game, seat, size):
        zones = game.state.players[seat].zones
        while len(zones["hand"]) > size:
            object_id = zones["hand"].pop()
            game.state.cards[object_id].zone = "library"
            zones["library"].append(object_id)

    def _start_upkeep(self, game):
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.started = True
        game.state.active_player = "A"
        game.state.phase = "beginning"
        game.state.phase_index = 1
        game.state.step = "upkeep"
        game.engine._grant_priority("A")
        game.engine.pump()
        self.checkpoint(game)

    def test_bandit_draws_only_at_level_three_and_reads_opponents_after_a_response(self):
        for level in (2, 3):
            with self.subTest(level=level):
                game = self.session(7133592 + level)
                source = self.add(game.engine, SOURCE, ref="bandit-class")
                source.class_level = level
                for seat, hand_size in (("A", 0), ("B", 0), ("C", 1), ("D", 1)):
                    self._keep_hand(game, seat, hand_size)
                response = self.add(game.engine, "Shock", seat="D", zone="hand", ref="bandit-response")
                self.add(game.engine, "Mountain", seat="D", ref="bandit-response-land")
                secret = self.add(game.engine, "Shock", zone="library", ref="bandit-private-top")
                self.assert_closed(game, source)
                self._start_upkeep(game)
                self.until(game, lambda state: state.state.step == "draw"
                           and state.state.pending_decision is not None
                           and state.state.pending_decision.kind == "priority")
                self.assertEqual("hand", game.state.cards[secret.object_id].zone)
                self.assertEqual(1, len(game.state.players["A"].zones["hand"]))
                self.assertEqual(level == 3, bool(self.trigger_count(game, source)))
                if level == 2:
                    self.replay(game, load=True)
                    continue

                self.assertEqual(2, len(game.state.players["D"].zones["hand"]))
                self.cast_for(game, "D", response, ["B"])
                self.resolve_top(game)
                self.assertEqual(1, len(game.state.players["D"].zones["hand"]))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(4, len(game.state.players["A"].zones["hand"]))
                hidden_ref = game.state.cards[secret.object_id].ref
                for seat in "BCD":
                    self.assertNotIn(hidden_ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
                self.replay(game, load=True)

    def test_bandit_requires_the_exact_private_hand_threshold_draw_matcher(self):
        import _quorune_rules_native as native

        card = self.db.lookup(SOURCE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if CAPABILITY in node.capability_dependencies)
        self.assertIsNone(trigger.target_schema)
        self.assertEqual(dict(AMOUNT), trigger.effects[0]["count"])
        self.assertTrue(trigger.effects[0]["private"])
        changed = replace(card, oracle_text=card.oracle_text.replace("one or fewer", "two or fewer"))
        result = compile_oracle_card(changed, **options)
        self.assertFalse(any(CAPABILITY in node.capability_dependencies for node in result.faces[0].nodes))
        compiler = native.OutcomeTemplates

        class WithdrawOpponentHandThreshold:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def opponent_hand_threshold_draw_text(self, _):
                return False

        with patch.object(native, "OutcomeTemplates", WithdrawOpponentHandThreshold()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)

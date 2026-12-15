"""A declared group remains sealed as participants leave combat or the battlefield."""

import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class DeclaredAttackGroupStatsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "declared-attack-group-stats.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "declared-attack-group-stats-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Declared group stats", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_champions_keeps_the_declared_cohort_across_removal_and_zone_change(self):
        for declared in (7, 8):
            with self.subTest(declared=declared):
                game = self.session(60367810 + declared)
                source = self.add(game.engine, "Champions from Beyond")
                cohort = [self.add(game.engine, "Grizzly Bears", ref=f"party-{index}") for index in range(declared)]
                for card in cohort:
                    card.acquired_control_turn_count = -1
                idle = self.add(game.engine, "Grizzly Bears", ref="idle-bear")
                bounce = self.add(game.engine, "Unsummon", zone="hand", seat="B")
                labyrinth = self.add(game.engine, "Labyrinth of Skophos", seat="B")
                self.add(game.engine, "Island", seat="B")
                for index in range(4):
                    self.add(game.engine, "Generic Bound Plains", seat="B", ref=f"labyrinth-payment-{index}")
                for card in (source, labyrinth, bounce):
                    self.assert_closed(game, card)
                self.prepare(game)
                self.checkpoint(game)
                hand = len(game.state.players["A"].zones["hand"])
                self.attack(game, [(card, "BCD"[index % 3]) for index, card in enumerate(cohort)])
                self.assertEqual(1 if declared == 7 else 2, self.trigger_count(game, source))
                self.cast_for(game, "B", bounce, [cohort[0].ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[cohort[0].object_id].zone)
                self.priority(game, "B")
                options = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                action, = (row for row in options if row["id"].startswith(f"activate:{labyrinth.ref}:")
                           and "target_schema" in row)
                result = game.act("pilot:B", {"action_id": action["id"], "targets": [cohort[1].ref], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.resolve_top(game)
                self.assertNotIn(cohort[1].object_id, game.state.combat.attackers)
                self.assertEqual("battlefield", game.state.cards[cohort[1].object_id].zone)

                game = self.replay(game, load=True)
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                schema = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
                result = game.act("pilot:A", {"action_id": "choose",
                                             "cards": {"top": schema["legal_refs"], "bottom": []}})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(hand + 2, len(game.state.players["A"].zones["hand"]))
                expected = 2 if declared == 7 else 6
                for card in cohort[1:]:
                    self.assertEqual((expected, expected), tuple(
                        game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness")
                    ))
                self.assertEqual(2, game.engine._numeric_stat(idle.object_id, "power"))
                self.replay(game, load=True)

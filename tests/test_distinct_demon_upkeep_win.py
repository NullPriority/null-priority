from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.characteristic_fragments import DISTINCT_PUBLIC_NAMES_CAPABILITY
from quorune.deck import DeckDefinition, DeckEntry
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class DistinctDemonUpkeepWinTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "distinct-demon-upkeep-win.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/distinct-demon-upkeep-win-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Distinct Demon upkeep win", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_native_condition_pins_the_distinct_demon_query_and_supported_profile(self):
        record = self.db.lookup("Liliana's Contract", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "step.begin")
        self.assertIn(DISTINCT_PUBLIC_NAMES_CAPABILITY, trigger.capability_dependencies)
        condition = trigger.event_condition["all"][1]["condition"]
        self.assertEqual(4, condition["amount"])
        self.assertEqual("distinct_public_names", condition["quantity"]["reduction"])
        self.assertEqual(["demon"], condition["quantity"]["query"]["subtypes_all"])
        with patch("quorune.rules.upkeep_game_win._victory", wraps=native.VictoryScope) as owner:
            owner.distinct_demon_upkeep_win_condition.return_value = None
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)
        for profile in ("traditional", "commander_duel"):
            gated = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
            self.assertNotEqual("exact", gated.status)

    def reach_upkeep(self, game):
        def a_upkeep(current):
            return current.state.active_player == "A" and current.state.step == "upkeep"

        self.until(game, lambda current: a_upkeep(current)
                   or getattr(current.state.pending_decision, "kind", None) == "cleanup.discard")
        if not a_upkeep(game):
            decision = game.state.pending_decision
            self.assertEqual(["D"], decision.actors)
            offered = decision.payload_by_actor["D"]
            cards = [row["id"] for row in offered["hand"][:offered["count"]]]
            result = game.act("pilot:D", {"action_id": "discard", "cards": cards})
            self.assertTrue(result.ok, result.summary)
            self.until(game, a_upkeep)

    def test_actual_upkeep_needs_four_distinct_live_demons_at_both_boundaries(self):
        for mode in ("duplicate", "removed", "win"):
            with self.subTest(mode=mode):
                game = self.session(35400011 + len(mode))
                source = self.add(game.engine, "Liliana's Contract")
                self.add(game.engine, "Demon of Catastrophes", ref="contract-catastrophes")
                self.add(game.engine, "Demonlord Belzenlok")
                self.add(game.engine, "Harvester of Souls")
                fourth = self.add(game.engine, "Demon of Catastrophes" if mode == "duplicate" else "Rune-Scarred Demon",
                                  ref="contract-fourth")
                self.add(game.engine, "Rune-Scarred Demon", seat="C", ref="contract-foreign")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                self.assert_closed(game, source)
                self.prepare(game, actor="D", active="D")
                game.state.last_normal_turn_player = "D"
                self.checkpoint(game)

                self.reach_upkeep(game)
                self.assertEqual(int(mode != "duplicate"), self.trigger_count(game, source))
                if mode == "removed":
                    self.cast_for(game, "B", bounce, [fourth.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[fourth.object_id].zone)

                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("A" if mode == "win" else None, game.state.winner)
                self.replay(game, load=True)

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.same_turn_life_gain_loss import CAPABILITY, FIELD
from scripts.build_test_database import build_fixture_database


class SameTurnLifeGainLossTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "same-turn-life-gain-loss.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/same-turn-life-gain-loss-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Life gain subscriptions", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_native_life_watch_template_validates_the_complete_second_activation(self):
        record = self.db.lookup("Vizkopa Guildmage", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = (node for node in ir.faces[0].nodes if any(FIELD in effect for effect in node.effects))
                self.assertIn(CAPABILITY, node.capability_dependencies)
                with patch("quorune.native_rules.native.native_same_turn_life_gain_loss_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_repeated_activations_survive_removal_and_count_only_own_gains_this_turn(self):
        game = self.session(38460011)
        source = self.add(game.engine, "Vizkopa Guildmage")
        gain = self.add(game.engine, "Revitalize", zone="hand", ref="vizkopa-own-gain")
        foreign_gain = self.add(game.engine, "Revitalize", seat="B", zone="hand", ref="vizkopa-foreign-gain")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="vizkopa-bounce")
        for index in range(2):
            self.add(game.engine, "Generic Bound Plains", seat="B", ref=f"vizkopa-b-plains-{index}")
            self.add(game.engine, "Island", seat="B", ref=f"vizkopa-b-island-{index}")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 3, "W": 3, "B": 2})
        game.state.last_normal_turn_player = "A"
        self.checkpoint(game)

        for _ in range(2):
            self.priority(game, "A")
            offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            offer = next(row for row in offers if row["id"].startswith(f"activate:{source.ref}:")
                         and "whenever you gain life" in row["label"].casefold())
            result = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            self.assertIsNone(self.resolve(game))
        self.assertEqual(2, sum(trigger.active and FIELD in trigger.condition for trigger in game.state.delayed_triggers))

        self.cast(game, "B", foreign_gain)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "B", bounce, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        life = {seat: game.state.players[seat].life for seat in "ABCD"}
        self.cast(game, "A", gain)
        decision = self.resolve(game)
        if decision is not None:
            self.assertEqual("trigger.order", decision.kind)
            refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
            self.assertEqual(2, len(refs))
            ordered = game.act("pilot:A", {"action_id": "order", "triggers": refs})
            self.assertTrue(ordered.ok, ordered.summary)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life["A"] + 3, game.state.players["A"].life)
        for seat in "BCD":
            self.assertEqual(life[seat] - 6, game.state.players[seat].life)

        def b_upkeep(current):
            return current.state.active_player == "B" and current.state.step == "upkeep"

        self.until(game, lambda current: b_upkeep(current)
                   or getattr(current.state.pending_decision, "kind", None) == "cleanup.discard")
        if not b_upkeep(game):
            decision = game.state.pending_decision
            offered = decision.payload_by_actor["A"]
            cards = [row["id"] for row in offered["hand"][:offered["count"]]]
            discarded = game.act("pilot:A", {"action_id": "discard", "cards": cards})
            self.assertTrue(discarded.ok, discarded.summary)
            self.until(game, b_upkeep)
        self.assertFalse(any(trigger.active and FIELD in trigger.condition for trigger in game.state.delayed_triggers))
        self.replay(game, load=True)

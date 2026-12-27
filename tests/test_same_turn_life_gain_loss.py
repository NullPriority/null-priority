import scenario_protocol_fixture as scenario
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from test_source_counter_distribution import LIFE_SOURCE, announce_gain, gain_placement
from native_database_fixture import bound_native_database_setup
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.same_turn_life_gain_loss import CAPABILITY, FIELD


class SameTurnLifeGainLossTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = bound_native_database_setup(
        filename="same-turn-life-gain-loss.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "same-turn-life-gain-loss-cards.json",
            "pinned-ci-backfill-part-01-cards.json",
            "damage-result-cards.json",
        ),
        deck_name="Life gain subscriptions",
    )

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
            result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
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
            ordered = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": refs})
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
            discarded = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "discard", "cards": cards})
            self.until(game, b_upkeep)
        self.assertFalse(any(trigger.active and FIELD in trigger.condition for trigger in game.state.delayed_triggers))
        self.replay(game, load=True)

    def test_lifeshares_each_end_step(self):
        for seat in "ABCD":
            with self.subTest(active=seat):
                game, _, own, _, _ = gain_placement(self, 62343000 + ord(seat), active=seat)
                self.assertEqual(seat, game.state.active_player)
                announce_gain(self, game, (own, 3))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(3, game.state.cards[own.object_id].counters["+1/+1"])

    def test_lifeshares_gain_not_net(self):
        game = self.session(62343001)
        source = self.add(game.engine, LIFE_SOURCE)
        recipient = self.add(game.engine, "Grizzly Bears")
        gain = self.add(game.engine, "Revitalize", zone="hand")
        bolts = [self.add(game.engine, "Lightning Bolt", zone="hand", ref=f"loss-{index}") for index in range(2)]
        scenario.prepare_checkpoint(self, game, source, mana={"W": 2, "R": 2})
        before = game.state.players["A"].life
        self.cast(game, "A", gain)
        self.assertIsNone(self.resolve(game))
        for bolt in bolts:
            self.cast(game, "A", bolt, ["A"])
            self.assertIsNone(self.resolve(game))
        self.assertEqual(before - 3, game.state.players["A"].life)
        self.until(game, lambda current: current.state.step == "end_step")
        announce_gain(self, game, (recipient, 3))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, game.state.cards[recipient.object_id].counters["+1/+1"])
        self.replay(game)

    def test_lifeshares_gain_replacements(self):
        game, _, own, _, _ = gain_placement(self, 62343002, others=(("Boon Reflection", "A", "battlefield"),))
        schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertEqual(6, schema["target_counter_allocation"]["total"])
        announce_gain(self, game, (own, 6))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(6, game.state.cards[own.object_id].counters["+1/+1"])
        self.replay(game)

    def test_lifeshares_lifelink_history(self):
        game = self.session(62343003)
        source = self.add(game.engine, LIFE_SOURCE)
        source.acquired_control_turn_count = -1
        own = self.add(game.engine, "Grizzly Bears")
        scenario.prepare_checkpoint(self, game, source)
        before = game.state.players["A"].life
        self.assertIn("lifelink", game.engine._combat_keywords(source))
        self.attack(game, [(source, "B")])
        self.until(game, lambda current: current.state.step == "end_step")
        self.assertEqual(before + 2, game.state.players["A"].life)
        announce_gain(self, game, (own, 2))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[own.object_id].counters["+1/+1"])
        self.replay(game, load=True)

    def test_lifeshares_intervening_if_and_reset(self):
        game = self.session(62343004)
        source = self.add(game.engine, LIFE_SOURCE)
        foreign = self.add(game.engine, "Revitalize", zone="hand", seat="B")
        scenario.prepare_checkpoint(self, game, source, actor="B", active="B", mana={"W": 2})
        self.cast(game, "B", foreign)
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda current: current.state.step == "end_step")
        self.assertEqual(0, self.trigger_count(game, source))

        game, source, own, _, _ = gain_placement(self, 62343005)
        announce_gain(self, game, (own, 2))
        original = self.replay(game, load=True)
        with patch("quorune.trigger_discovery.public_state_intervening_actual", return_value=False) as recheck:
            self.assertIsNone(self.resolve(game))
            self.assertTrue(recheck.called)
        self.assertNotIn("+1/+1", game.state.cards[own.object_id].counters)
        self.assertIsNone(self.resolve(original))
        turn = original.state.turn_sequence

        def next_end(current):
            return current.state.turn_sequence != turn and current.state.step == "end_step"

        self.until(original, lambda current: next_end(current) or
                   getattr(current.state.pending_decision, "kind", None) == "cleanup.discard")
        if not next_end(original):
            offer = original.state.pending_decision.payload_by_actor["A"]
            cards = [row["id"] for row in offer["hand"][:offer["count"]]]
            scenario.accepted_action(self, original.act, "pilot:A", {"action_id": "discard", "cards": cards})
            self.until(original, next_end)
        self.assertEqual(0, self.trigger_count(original, source))
        self.replay(original)

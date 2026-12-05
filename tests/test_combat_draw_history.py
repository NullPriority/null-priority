"""Native witnesses for controller draw history and a scheduled targeted result."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.drawing.restrictions import drawn_this_turn
from quorune.maximum_hand_size import effective_maximum_hand_size
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


MEMORY = "Proft's Eidetic Memory"


class CombatDrawHistoryTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "combat-draw-history.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/combat-draw-history-cards.json",
            ROOT / "tests/fixtures/additional-end-step-cards.json",
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Combat draw history", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 35),
        ], [commander])

    def hand(self, game, seat):
        return {game.state.cards[object_id].ref for object_id in game.state.players[seat].zones["hand"]}

    def drawn(self, game, seat):
        return drawn_this_turn(game.engine, seat)

    def combat(self, game):
        self.until(game, lambda current: current.state.step == "beginning_combat")

    def place_target(self, game, target):
        decision = game.state.pending_decision
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        result = game.act("pilot:A", {"action_id": "choose", "targets": [target.ref]})
        self.assertTrue(result.ok, result.summary)

    def counters(self, game, body):
        return game.state.cards[body.object_id].counters.get("+1/+1", 0)

    def setup_cards(self, seed, *, body=True):
        game = self.session(seed)
        memory = self.add(game.engine, MEMORY, zone="hand")
        study = self.add(game.engine, "Quick Study", zone="hand")
        own = self.add(game.engine, "Grizzly Bears", ref="own-creature") if body else None
        enemy = self.add(game.engine, "Grizzly Bears", seat="B", ref="opposing-creature")
        self.assert_closed(game, memory)
        return game, memory, study, own, enemy

    def test_actual_memory_counts_earlier_and_response_draws_after_source_departure(self):
        game, memory, study, own, enemy = self.setup_cards(121_603_001)
        later = self.add(game.engine, "Reach Through Mists", zone="hand")
        self.add(game.engine, "Island")
        answer = self.add(game.engine, "Disenchant", seat="C", zone="hand")
        for number in range(2):
            self.add(game.engine, "Plains", seat="C", ref=f"destroy-mana-{number}")
        self.prepare(game, mana={"U": 2, "C": 3})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.assertEqual(0, self.drawn(game, "A"))
        self.cast(game, "A", study)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, self.drawn(game, "A"))
        self.cast(game, "A", memory)
        self.resolve_top(game)
        self.assertEqual(2, self.drawn(game, "A"))
        entry, = game.state.stack
        self.assertEqual(("A", memory.object_id), (entry.controller, entry.source_object_id))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, self.drawn(game, "A"))
        self.assertEqual([None, 7, 7, 7], [
            effective_maximum_hand_size(game.engine, seat) for seat in "ABCD"
        ])
        self.combat(game)
        before = authoritative_state_hash(game.state)
        for actor, targets in (("A", []), ("A", [enemy.ref]), ("D", [own.ref])):
            self.assertFalse(game.act("pilot:" + actor, {"action_id": "choose", "targets": targets}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.place_target(game, own)
        self.cast_for(game, "C", answer, [memory.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[memory.object_id].zone)
        self.assertEqual(7, effective_maximum_hand_size(game.engine, "A"))
        before_draw = self.hand(game, "A")
        self.cast_for(game, "A", later)
        self.resolve_top(game)
        self.assertEqual(4, self.drawn(game, "A"))
        drawn_ref, = self.hand(game, "A") - before_draw
        for seat in "ABCD":
            projection = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertEqual(seat == "A", drawn_ref in projection)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, self.counters(game, own))
        self.assertEqual(0, self.counters(game, enemy))
        self.replay(game, load=True)

    def test_actual_memory_does_not_store_a_missed_or_targetless_combat(self):
        for case, seed in (("prohibited", 121_603_011), ("targetless", 121_603_012), ("illegalated", 121_603_013)):
            with self.subTest(case=case):
                game, memory, study, own, enemy = self.setup_cards(seed, body=case != "targetless")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                if case == "prohibited":
                    rule = self.add(game.engine, "Spirit of the Labyrinth", seat="C")
                    self.assert_closed(game, rule)
                    removal = self.add(game.engine, "Disenchant", zone="hand")
                    late_draw = self.add(game.engine, "Reach Through Mists", zone="hand")
                    self.add(game.engine, "Plains", ref="remove-restriction-mana")
                    for number in range(2):
                        self.add(game.engine, "Island", ref=f"late-draw-mana-{number}")
                self.prepare(game, mana={"U": 2, "C": 3})
                game.state.config.semantic_policy = "trusted_only"
                self.checkpoint(game)
                self.cast(game, "A", study)
                self.assertIsNone(self.resolve(game))
                self.cast(game, "A", memory)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1 if case == "prohibited" else 3, self.drawn(game, "A"))
                self.combat(game)
                if case == "illegalated":
                    self.place_target(game, own)
                    self.cast_for(game, "B", bounce, [own.ref])
                    self.resolve_top(game)
                    game = self.replay(game, load=True)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("hand", game.state.cards[own.object_id].zone)
                    self.assertEqual(0, self.counters(game, own))
                else:
                    self.assertEqual("priority", game.state.pending_decision.kind)
                    self.assertFalse(game.state.stack)
                if case == "prohibited":
                    self.cast_for(game, "A", removal, [rule.ref])
                    self.resolve_top(game)
                    self.cast_for(game, "A", late_draw)
                    self.resolve_top(game)
                    self.assertEqual(2, self.drawn(game, "A"))
                    self.assertEqual("beginning_combat", game.state.step)
                    self.assertFalse(game.state.stack)
                    self.assertEqual(0, self.counters(game, own))
                self.assertEqual(0, self.counters(game, enemy))
                self.replay(game, load=True)

    def test_actual_copied_memory_uses_its_own_controller_threshold_and_quantity(self):
        for opponent_drew in (False, True):
            with self.subTest(opponent_drew=opponent_drew):
                game, memory, study, own, enemy = self.setup_cards(121_603_021 + opponent_drew)
                favor = self.add(game.engine, "Return the Favor", seat="B", zone="hand")
                opponent_study = self.add(game.engine, "Quick Study", seat="B", zone="hand", ref="opponent-study")
                for number in range(3):
                    self.add(game.engine, "Mountain", seat="B", ref=f"favor-mana-{number}")
                self.assert_closed(game, favor)
                self.prepare(game, mana={"U": 2, "C": 3})
                game.state.players["B"].mana_pool.update({"U": 1, "C": 2})
                game.state.config.semantic_policy = "trusted_only"
                self.checkpoint(game)
                self.cast(game, "A", study)
                self.assertIsNone(self.resolve(game))
                if opponent_drew:
                    self.cast_for(game, "B", opponent_study)
                    self.assertIsNone(self.resolve(game))
                self.cast(game, "A", memory)
                self.assertIsNone(self.resolve(game))
                self.combat(game)
                self.place_target(game, own)
                original, = game.state.stack
                self.priority(game, "B")
                result = game.act("pilot:B", {
                    "action_id": "cast:" + favor.ref, "modes": ["mode_1"],
                    "targets": [original.ref], "pay": "auto",
                })
                self.assertTrue(result.ok, result.summary)
                target_choice = self.resolve(game)
                self.assertEqual(("semantic.choice", ["B"]), (target_choice.kind, target_choice.actors))
                result = game.act("pilot:B", {"action_id": "choose", "targets": [enemy.ref]})
                self.assertTrue(result.ok, result.summary)
                copied = game.state.stack[-1]
                self.assertEqual(("B", original.ref), (copied.controller, copied.context["copied_from_stack"]))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(1 if opponent_drew else 0, self.counters(game, enemy))
                failed_condition = any(
                    event.code == "stack.trigger.removed"
                    and event.details.get("stack") == copied.ref
                    and event.details.get("reason") == "intervening_condition_false"
                    for event in game.state.events
                )
                self.assertEqual(not opponent_drew, failed_condition)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2, self.counters(game, own))
                self.replay(game, load=True)

    def test_actual_memory_keeps_excess_hand_through_its_controllers_cleanup(self):
        game, memory, study, own, _ = self.setup_cards(121_603_031)
        off_turn_study = self.add(game.engine, "Quick Study", zone="hand", ref="off-turn-study")
        for number in range(3):
            self.add(game.engine, "Island", ref=f"off-turn-study-mana-{number}")
        self.prepare(game, mana={"U": 2, "C": 3})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.cast(game, "A", study)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", memory)
        self.assertIsNone(self.resolve(game))
        self.combat(game)
        self.place_target(game, own)
        self.assertIsNone(self.resolve(game))
        hand = self.hand(game, "A")
        self.assertGreater(len(hand), 7)
        self.until(game, lambda current: current.state.active_player == "B")
        self.assertEqual(hand, self.hand(game, "A"))
        self.assertEqual(0, self.drawn(game, "A"))
        self.until(game, lambda current: (
            current.state.active_player == "B" and current.state.phase == "precombat_main"
        ))
        self.cast_for(game, "A", off_turn_study)
        self.resolve_top(game)
        self.assertEqual(2, self.drawn(game, "A"))
        self.combat(game)
        self.assertFalse(game.state.stack)
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.replay(game, load=True)

    def test_draw_history_compiler_keeps_arbitrary_count_deductions_material(self):
        from dataclasses import replace

        record = self.db.lookup(MEMORY)
        for source in (
            record.oracle_text.replace("minus one", "minus two"),
            record.oracle_text.replace("drawn more than one", "discarded more than one"),
        ):
            with self.subTest(source=source):
                ir = compile_oracle_card(replace(record, oracle_text=source), capability_registry=self.registry)
                self.assertTrue(ir.material_residuals)

    def test_actual_draw_history_counter_mutation_is_killed(self):
        from quorune import scalar_effect_amounts as scalar
        from quorune.scalar_effect_amount_model import CONTROLLER_EXCESS_DRAWS_FACT

        owner = scalar.native.ScalarAmountRuntime
        original = owner.resolve_scalar_effect_amount

        def keep_first_draw(host, value, item, use_phased_source_lki):
            if value.get("history_fact") == CONTROLLER_EXCESS_DRAWS_FACT:
                return drawn_this_turn(host, item.controller)
            return original(host, value, item, use_phased_source_lki)

        scenario = self.test_actual_memory_counts_earlier_and_response_draws_after_source_departure
        with patch.object(owner, "resolve_scalar_effect_amount", side_effect=keep_first_draw):
            with self.assertRaisesRegex(AssertionError, "3 != 4"):
                scenario()

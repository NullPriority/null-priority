"""Committed attack counts and the resolving controller's direct-player exclusion."""

import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.attack_batches import OTHER_ATTACK_DRAW_CAPABILITY, OTHER_ATTACK_DRAW_FIELD
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


COMMANDO = "Firemane Commando"


class OtherAttackDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "other-attack-draws.sqlite3"
        fixture = ROOT / "tests/fixtures"
        build_fixture_database([
            fixture / "declared-attacker-controller-life-cards.json",
            fixture / "additional-end-step-cards.json",
            fixture / "other-attack-draw-cards.json",
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Committed attack observers", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 35),
        ], [commander])

    def hand(self, game, seat):
        return {game.state.cards[identifier].ref for identifier in game.state.players[seat].zones["hand"]}

    def attackers(self, game, count):
        result = [self.add(game.engine, "Grizzly Bears", ref=f"declared-bear-{i}") for i in range(count)]
        for creature in result:
            creature.acquired_control_turn_count = -1
        return result

    def start(self, game, *, mana=None):
        self.prepare(game, mana=mana or {})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)

    def private_draw(self, game, before):
        drawn_ref, = self.hand(game, "A") - before["A"]
        for seat in "ABCD":
            self.assertEqual(seat == "A", drawn_ref in json.dumps(game.packet("pilot:" + seat, full=True)))
            if seat != "A":
                self.assertEqual(before[seat], self.hand(game, seat))

    def watch(self, game, *, seat="B", zone="battlefield"):
        observer = self.add(game.engine, COMMANDO, seat=seat, zone=zone, ref=f"observer-{seat}")
        self.assert_closed(game, observer)
        return observer

    def test_actual_own_attack_draws_once_without_the_source_attacking(self):
        game = self.session(508_603_001)
        source = self.watch(game, seat="A", zone="hand")
        attackers = self.attackers(game, 2)
        removal = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        self.add(game.engine, "Island", seat="C")
        self.start(game, mana={"C": 3, "W": 1})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.attack(game, list(zip(attackers, ("B", "D"), strict=True)))
        trigger, = game.state.stack
        self.assertEqual(("A", source.object_id), (trigger.controller, trigger.source_object_id))
        self.cast_for(game, "C", removal, [attackers[0].ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[attackers[0].object_id].zone)
        before = {seat: self.hand(game, seat) for seat in "ABCD"}
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.private_draw(game, before)
        self.replay(game, load=True)

    def test_actual_other_attack_draws_across_planeswalker_battle_and_other_player(self):
        game = self.session(508_603_011)
        observer = self.watch(game)
        walker = self.add(game.engine, "Jace Beleren", seat="B")
        walker.counters["loyalty"] = 3
        battle = self.add(game.engine, "Invasion of Zendikar", seat="C")
        battle.counters["defense"], battle.battle_protector = 3, "B"
        attackers = self.attackers(game, 3)
        self.start(game)
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
        before = authoritative_state_hash(game.state)
        invalid = {"action_id": "attack", "attackers": {attackers[0].ref: "A"}}
        self.assertFalse(game.act("pilot:A", invalid).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.attack(game, list(zip(attackers, (walker.ref, battle.ref, "D"), strict=True)))
        trigger, = game.state.stack
        self.assertEqual(("B", observer.object_id), (trigger.controller, trigger.source_object_id))
        before = {seat: self.hand(game, seat) for seat in "ABCD"}
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.private_draw(game, before)
        self.replay(game, load=True)

    def direct_attack_witness(self):
        game = self.session(508_603_021)
        observer = self.watch(game)
        attackers = self.attackers(game, 3)
        removal = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        self.add(game.engine, "Island", seat="C")
        self.start(game)
        self.attack(game, list(zip(attackers, ("C", "D", "B"), strict=True)))
        trigger, = game.state.stack
        self.assertEqual(("B", observer.object_id), (trigger.controller, trigger.source_object_id))
        self.cast_for(game, "C", removal, [attackers[2].ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[attackers[2].object_id].zone)
        before = self.hand(game, "A")
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, len(self.hand(game, "A") - before), "a committed direct attack vetoes the draw")
        self.replay(game, load=True)

    def test_actual_other_attack_stacks_without_drawing_when_any_attacker_attacked_observer(self):
        self.direct_attack_witness()

    def test_zero_and_single_declarations_produce_neither_draw_trigger(self):
        for count in (0, 1):
            with self.subTest(count=count):
                game = self.session(508_603_031 + count)
                own, other = self.watch(game, seat="A"), self.watch(game, seat="B")
                attackers = self.attackers(game, count)
                self.start(game)
                self.attack(game, [(attacker, "C") for attacker in attackers])
                self.assertEqual((0, 0), (self.trigger_count(game, own), self.trigger_count(game, other)))
                self.replay(game, load=True)

    def test_actual_copied_attack_trigger_uses_new_observer_and_original_attacker(self):
        game = self.session(508_603_041)
        observer = self.watch(game)
        attackers = self.attackers(game, 2)
        favor = self.add(game.engine, "Return the Favor", seat="C", zone="hand")
        removal = self.add(game.engine, "Unsummon", seat="D", zone="hand")
        self.add(game.engine, "Island", seat="D")
        for number in range(3):
            self.add(game.engine, "Mountain", seat="C", ref=f"copy-mana-{number}")
        self.assert_closed(game, favor)
        self.start(game)
        self.attack(game, list(zip(attackers, ("B", "D"), strict=True)))
        original, = game.state.stack
        self.priority(game, "C")
        result = game.act("pilot:C", {
            "action_id": "cast:" + favor.ref, "modes": ["mode_1"], "targets": [original.ref], "pay": "auto",
        })
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        copied = game.state.stack[-1]
        self.assertEqual(("C", original.ref), (copied.controller, copied.context["copied_from_stack"]))
        self.cast_for(game, "D", removal, [observer.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[observer.object_id].zone)
        before = {seat: self.hand(game, seat) for seat in "ABCD"}
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.private_draw(game, before)
        self.assertIsNone(self.resolve(game))
        self.private_draw(game, before)
        self.replay(game, load=True)

    def test_compiler_and_binder_keep_the_exact_result_and_original_occurrence(self):
        game = self.session(508_603_051)
        source = self.watch(game)
        program, = [entry for entry in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if any(OTHER_ATTACK_DRAW_FIELD in effect for effect in entry.effects)]
        self.assertIn(OTHER_ATTACK_DRAW_CAPABILITY, program.capability_dependencies)
        ir = self.db.lookup(COMMANDO)
        for oracle in (
            ir.oracle_text.replace("none of those creatures attacked you", "none of those creatures attacked a battle"),
            ir.oracle_text.replace("they draw a card if", "if"),
        ):
            self.assertTrue(compile_oracle_card(replace(ir, oracle_text=oracle),
                capability_registry=self.registry).material_residuals)
        for modified in (
            replace(program, event="creature.unblocked"),
            replace(program, coverage=(*program.coverage, "intervening_condition")),
            replace(program, effects=({"op":"draw", OTHER_ATTACK_DRAW_FIELD: True},)),
        ):
            result = bind_semantic_program_runtime(modified, capability_registry=self.registry,
                                                   profile="commander_review")
            self.assertFalse(result["strict"], result)

    def test_result_mutation_that_ignores_direct_recipient_is_killed(self):
        def always_draw(host, item, effect):
            return {"op": "draw", "player": item.context["controller"], "count": 1, "private": True}

        with patch("quorune.rules.attack_batches.bind_other_attack_draw", side_effect=always_draw):
            with self.assertRaisesRegex(AssertionError, "a committed direct attack vetoes the draw"):
                self.direct_attack_witness()

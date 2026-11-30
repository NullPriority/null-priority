"""Native witnesses for a combat and main added after a resolving player's main."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.main_phase_combat_model import (
    CONTROLLED_ATTACKERS_CAPABILITY, SCHEDULE_FIELD, MainPhaseCombatInstruction,
    MainPhaseCombatSchedule, main_phase_combat_effect, main_phase_combat_instruction,
)
from quorune.model import GameState
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

NAME = "Overpowering Attack"


class CombatThenMainTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "combat-then-main.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        inputs = [fixtures / "overpowering-attack-cards.json"]
        existing = {
            "amplify-cards.json": {"Changeling Outcast"},
            "activation-paid-creature-subtype-cards.json": {"Isamaru, Hound of Konda"},
            "activation-result-views-cards.json": {"Mountain"},
            "activation-public-state-cards.json": {"Plains", "Wastes"},
            "ability-source-counter-cards.json": {"Grizzly Bears", "Vedalken Orrery"},
            "additional-beginning-originals-cards.json": {"Sphinx of the Second Sun"},
        }
        for filename, names in existing.items():
            data = json.loads((fixtures / filename).read_bytes())
            data["cards"] = [card for card in data["cards"] if card["name"] in names]
            assert {card["name"] for card in data["cards"]} == names
            oracle_ids = {card["oracle_id"] for card in data["cards"]}
            data["rulings"] = [ruling for ruling in data.get("rulings", []) if ruling["oracle_id"] in oracle_ids]
            target = database.with_name(filename)
            target.write_text(json.dumps(data), encoding="utf-8")
            inputs.append(target)
        build_fixture_database(inputs, database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Additional combat and main",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)], [commander])

    def offer(self, game, card, seat="A"):
        self.priority(game, seat)
        return self.action(game, seat, game.state.cards[card.object_id])

    def act(self, game, seat="A", **command):
        answer = game.act("pilot:" + seat, command)
        self.assertTrue(answer.ok, answer.summary)

    def phases(self, game):
        labels = ("main", "beginning_combat", "untap", "end_step")
        return [(event.phase, event.step) for event in game.state.events
                if event.code=="step.begin" and event.turn_sequence==game.state.turn_sequence and event.step in labels]

    def test_printed_and_freerunning_casts_keep_the_ordered_phases_and_attacked_incarnations(self):
        game = self.session(576790110)
        game.state.config.semantic_policy = "trusted_only"
        first = self.add(game.engine, NAME, zone="hand", ref="combat-main-first")
        second = self.add(game.engine, NAME, zone="hand", ref="combat-main-second")
        assassin = self.add(game.engine, "Changeling Outcast")
        assassin.acquired_control_turn_count = -1
        idle = self.add(game.engine, "Grizzly Bears")
        idle.tapped = True
        foreign = self.add(game.engine, "Grizzly Bears", seat="C", ref="foreign-tapped")
        foreign.tapped = True
        for index, name in enumerate(("Wastes", "Wastes", "Mountain")):
            self.add(game.engine, name, ref=f"combat-main-land-{index}")
        self.assert_closed(game, first)
        self.prepare(game, mana={"C": 3, "R": 2})
        self.checkpoint(game)
        offered = self.offer(game, first)
        self.assertFalse(any("freerunning" in value["id"] for value in offered["cost_options"]))
        self.act(game, action_id=offered["id"], pay="auto")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("combat", "postcombat_main"), game.state.main_phase_combat_schedule.pending)
        self.assertEqual("precombat_main", game.state.main_phase_combat_schedule.main_phase)
        self.assertTrue(game.state.cards[idle.object_id].tapped)
        game = self.replay(game, load=True)
        self.attack(game, [(assassin, "B")])
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertEqual(39, game.state.players["B"].life)
        self.assertTrue(game.state.cards[assassin.object_id].tapped)
        offered = self.offer(game, second)
        reduced, = [value for value in offered["cost_options"] if "freerunning" in value["id"]]
        self.assertEqual((2, 1), (reduced["requirements"]["GENERIC"], reduced["requirements"]["R"]))
        self.act(game, action_id=offered["id"], cost_option=reduced["id"], pay="auto")
        self.assertIsNone(self.resolve(game))
        self.assertEqual([False, True, True], [game.state.cards[card.object_id].tapped
                                              for card in (assassin, idle, foreign)])
        turn = game.state.turn_sequence
        original = game.state.main_phase_combat_schedule
        self.assertEqual(("combat", "postcombat_main"), original.pending)
        self.assertEqual("precombat_main", original.main_phase)
        game = self.replay(game, load=True)
        self.assertEqual(original, game.state.main_phase_combat_schedule)
        self.until(game, lambda current: current.state.step == "beginning_combat")
        self.assertEqual(turn, game.state.turn_sequence)
        self.assertEqual("combat", game.state.main_phase_combat_schedule.active_phase)
        self.assertEqual(("postcombat_main",), game.state.main_phase_combat_schedule.pending)
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertEqual("postcombat_main", game.state.main_phase_combat_schedule.active_phase)
        self.until(game, lambda current: current.state.step == "beginning_combat")
        self.assertEqual(turn, game.state.turn_sequence)
        self.assertIsNone(game.state.main_phase_combat_schedule)
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertEqual(turn, game.state.turn_sequence)
        self.until(game, lambda current: current.state.step == "end_step")
        self.assertEqual(turn, game.state.turn_sequence)
        self.replay(game, load=True)

    def test_added_main_beginning_trigger_and_following_phases_remain_in_the_same_turn(self):
        game = self.session(576790111)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, NAME, zone="hand")
        sphinx = self.add(game.engine, "Sphinx of the Second Sun")
        self.assert_closed(game, sphinx)
        for index, name in enumerate(("Mountain", "Mountain", "Wastes", "Wastes", "Wastes")):
            self.add(game.engine, name, ref=f"beginning-land-{index}")
        self.prepare(game)
        self.checkpoint(game)
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.additional_beginning_phases.pending)
        offer = self.offer(game, spell)
        self.act(game, action_id=offer["id"], pay="auto")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("combat", "postcombat_main", "beginning"),
                         game.state.main_phase_combat_schedule.pending)
        game = self.replay(game, load=True)
        self.until(game, lambda current: current.state.step == "end_step")
        self.assertEqual(
            [("combat", "beginning_combat"), ("postcombat_main", "main"),
             ("beginning", "untap"), ("beginning", "untap"), ("ending", "end_step")],
            self.phases(game)[-5:],
        )
        self.assertIsNone(game.state.additional_beginning_phases)
        self.assertIsNone(game.state.main_phase_combat_schedule)
        self.replay(game, load=True)

    def test_flash_during_an_opponents_main_does_not_add_phases(self):
        game = self.session(576790112)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, NAME, zone="hand")
        orrery = self.add(game.engine, "Vedalken Orrery")
        self.assert_closed(game, orrery)
        for index, name in enumerate(("Mountain", "Mountain", "Wastes", "Wastes", "Wastes")):
            self.add(game.engine, name, ref=f"offturn-mana-{index}")
        opponent_attacker = self.add(game.engine, "Grizzly Bears", seat="B")
        opponent_attacker.acquired_control_turn_count = -1
        self.prepare(game, active="B")
        self.checkpoint(game)
        self.until(
            game, lambda current: current.state.pending_decision is not None
            and current.state.pending_decision.kind == "combat.attackers",
        )
        packet = game.packet("pilot:B", full=True)
        self.assertEqual("combat.attackers", packet["decision"]["kind"])
        self.act(game, seat="B", action_id="attack", attackers={opponent_attacker.ref: "C"})
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertTrue(game.state.cards[opponent_attacker.object_id].tapped)
        offer = self.offer(game, spell)
        self.act(game, action_id=offer["id"], pay="auto")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.active_player)
        self.assertIsNone(game.state.main_phase_combat_schedule)
        self.assertFalse(any(event.code == "combat.extra.after_main.scheduled" for event in game.state.events))
        self.assertTrue(game.state.cards[opponent_attacker.object_id].tapped)
        self.replay(game, load=True)

    def test_exact_clause_and_versioned_phase_state_fail_closed(self):
        record = self.db.lookup(NAME)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status)
        self.assertIn(CONTROLLED_ATTACKERS_CAPABILITY, ir.faces[0].nodes[-1].capability_dependencies)
        with patch("quorune.compiler.main_phase_combats.controlled_attacker_combat_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=self.registry).status)
        for old, new in (("attacked this turn", "blocked this turn"), ("your main phase", "a combat phase")):
            other = replace(record, oracle_text=record.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(other, capability_registry=self.registry).status)
        state = self.session(576790113).state.to_dict()
        self.assertNotIn(SCHEDULE_FIELD, state)
        phase = MainPhaseCombatSchedule("precombat_main", ("combat", "postcombat_main"))
        self.assertEqual(phase, MainPhaseCombatSchedule.from_dict(phase.to_dict()))
        with self.assertRaisesRegex(ValueError, "inserted main must follow"):
            GameState.from_dict({**state, SCHEDULE_FIELD: {**phase.to_dict(), "pending": ["postcombat_main"]}})
        instruction = MainPhaseCombatInstruction.COMBAT_THEN_MAIN_CONTROLLED_ATTACKERS
        effect = main_phase_combat_effect(instruction)
        self.assertIs(instruction, main_phase_combat_instruction(effect))
        with self.assertRaises(ValueError):
            main_phase_combat_instruction({**effect, "controlled_only": False})

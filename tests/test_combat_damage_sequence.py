from __future__ import annotations

import unittest

import scenario_protocol_fixture as scenario
from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash

from quorune.combat_damage_assignment import DamageAssignment
from quorune.combat_damage_sequence import (
    CombatDamageAssignmentSequence,
    CombatDamageSequenceError,
)


class CombatDamageSequenceTests(unittest.TestCase):
    def test_apnap_announcements_are_typed_canonical_and_round_trip(self):
        sequence = CombatDamageAssignmentSequence(actors=("A", "B", "D"))
        sequence = sequence.announce(
            actor="A",
            proposal_id="proposal:a",
            assignments=(DamageAssignment("A1", "B1", 2),),
            automatic=False,
        )
        sequence = sequence.announce(
            actor="B",
            proposal_id="proposal:b",
            assignments=(),
            automatic=True,
        )

        self.assertEqual("D", sequence.pending_actor)
        self.assertEqual(
            (DamageAssignment("A1", "B1", 2),),
            sequence.collected_assignments,
        )
        self.assertEqual(
            sequence,
            CombatDamageAssignmentSequence.from_dict(sequence.to_dict()),
        )

    def test_sequence_rejects_wrong_actor_zero_rows_and_tampering(self):
        sequence = CombatDamageAssignmentSequence(actors=("A", "B"))
        with self.assertRaises(CombatDamageSequenceError):
            sequence.announce(
                actor="B",
                proposal_id="proposal:b",
                assignments=(),
                automatic=False,
            )
        with self.assertRaises(CombatDamageSequenceError):
            sequence.announce(
                actor="A",
                proposal_id="proposal:a",
                assignments=(DamageAssignment("A1", "B", 0),),
                automatic=False,
            )
        with self.assertRaises(CombatDamageSequenceError):
            CombatDamageAssignmentSequence.from_dict(
                {
                    "version": 1,
                    "actors": ["A"],
                    "cursor": True,
                    "announcements": [],
                }
            )
        with self.assertRaises(CombatDamageSequenceError):
            CombatDamageAssignmentSequence.from_dict(
                {
                    "version": 1,
                    "actors": ["A"],
                    "cursor": 0,
                    "announcements": [],
                    "unknown": True,
                }
            )


class CommanderDamageContinuationTests(InheritedNativeFixture, unittest.TestCase):
    """CR 510.3, 704.3 and 903.9a. Stabilize each committed damage step exactly once."""

    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from common import ROOT
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_native_database
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "controlled-combat-monarch-cards.json": {"Isamaru, Hound of Konda", "Plains", "Fencing Ace"},
            "brave-the-elements-cards.json": {"Savannah Lions", "Shock"},
            "combat-untap-prevention-cards.json": {"Serra Angel"},
            "public-graveyard-entry-cards.json": {"Youthful Knight"},
            "compiled-reviewed-trigger-cards.json": {"Zulaport Cutthroat", "Mountain"},
            "trigger-view-equivalence-cards.json": {"Bastion of Remembrance"},
        }
        pieces = [write_fixture_card_subset(ROOT / "tests/fixtures", folder, filename, names)
                  for filename, names in support.items()]
        database = folder / "commander-combat.sqlite3"
        build_fixture_database(pieces, database)
        finish_native_database(cls, database, deck_name="Commander combat", commander="Isamaru, Hound of Konda",
                               land="Plains")

    def _commander(self, game, seat):
        object_id, = game.state.players[seat].zones["command"]
        game.engine.move_card(object_id, "battlefield", controller=seat, log=False)
        return game.state.cards[object_id]

    def _attack_and_block(self, game, attackers, blocks):
        for creature in attackers:
            creature.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(card, "B") for card in attackers])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": blocks})

    def _choice(self, game, seat, choice):
        self.assertEqual(("state.commander_zone", [seat]),
                         (game.state.pending_decision.kind, game.state.pending_decision.actors))
        self.assertIsNone(game.packet("pilot:D", full=True)["decision"])
        command = {"action_id": choice}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, {"action_id": "pass"})
        scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    def _assert_damage_priority(self, game, step, life):
        self.assertEqual(("combat_damage", step, "priority", ["A"]), (
            game.state.step, game.state.combat.damage_step_index,
            game.state.pending_decision.kind, game.state.pending_decision.actors,
        ))
        self.assertIsNone(game.state.post_resolution_priority_seat)
        self.assertEqual(life, game.state.players["B"].life)
        self.assertEqual(list(range(1, step + 2)), [
            event.details["damage_step"] for event in game.state.events if event.code == "combat.damage"
        ])

    def test_single_damage_step_restores_a_usable_priority_window(self):
        for choice in ("command", "remain"):
            with self.subTest(choice=choice):
                game = self.session(510491)
                commander = self._commander(game, "A")
                lions = self.add(game.engine, "Savannah Lions")
                guard = self.add(game.engine, "Serra Angel", seat="B")
                shock = self.add(game.engine, "Shock", zone="hand", ref="damage-response")
                self.add(game.engine, "Mountain")
                game.state.players["B"].life = 10
                self._attack_and_block(game, [commander, lions], {guard.ref: commander.ref})
                self.until(game, lambda s: s.state.pending_decision.kind == "state.commander_zone")
                self.assertEqual(8, game.state.players["B"].life)
                self.assertFalse(game.state.combat.first_strike_step)
                self.assertIsNone(game.state.post_resolution_priority_seat)
                game = self.replay(game, load=True)
                self._choice(game, "A", choice)
                self._assert_damage_priority(game, 0, 8)
                self.cast_for(game, "A", shock, ["C"])
                self.resolve_top(game)
                self.assertEqual(38, game.state.players["C"].life)
                self._assert_damage_priority(game, 0, 8)
                self.until(game, lambda s: s.state.step == "end_combat")
                self.assertEqual(8, game.state.players["B"].life)
                self.replay(game, load=True)

    def test_lethal_first_strike_leaves_exactly_one_ordinary_step_for_survivors(self):
        for choice in ("command", "remain"):
            with self.subTest(choice=choice):
                game = self.session(510492)
                commander = self._commander(game, "A")
                lions = self.add(game.engine, "Savannah Lions")
                ace = self.add(game.engine, "Fencing Ace")
                knight = self.add(game.engine, "Youthful Knight", seat="B")
                game.state.players["B"].life = 10
                self._attack_and_block(game, [commander, ace, lions], {knight.ref: commander.ref})
                self.until(game, lambda s: s.state.pending_decision.kind == "state.commander_zone")
                self.assertTrue(game.state.combat.first_strike_step)
                self.assertEqual(9, game.state.players["B"].life)
                self._choice(game, "A", choice)
                self._assert_damage_priority(game, 0, 9)
                game = self.replay(game, load=True)
                self.until(game, lambda s: s.state.combat.damage_step_index == 1)
                self._assert_damage_priority(game, 1, 6)
                self.until(game, lambda s: s.state.step == "end_combat")
                self.assertEqual(6, game.state.players["B"].life)
                self.replay(game, load=True)

    def test_simultaneous_commanders_and_death_triggers_finish_before_priority(self):
        game = self.session(510493)
        attacking = self._commander(game, "A")
        blocking = self._commander(game, "B")
        lions = self.add(game.engine, "Savannah Lions")
        observers = [self.add(game.engine, name) for name in ("Zulaport Cutthroat", "Bastion of Remembrance")]
        self._attack_and_block(game, [attacking, lions], {blocking.ref: attacking.ref})
        self.until(game, lambda s: s.state.pending_decision.kind == "state.commander_zone")
        self._choice(game, "A", "remain")
        self.assertIsNone(game.state.priority_player)
        self.assertEqual("A", game.state.post_resolution_priority_seat)
        game = self.replay(game, load=True)
        self._choice(game, "B", "command")
        self.assertEqual("graveyard", game.state.cards[attacking.object_id].zone)
        self.assertEqual("command", game.state.cards[blocking.object_id].zone)
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        self.assertIsNone(game.state.priority_player)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
        self.assertEqual(2, len(rows))
        order = {"action_id": "order", "triggers": [row["id"] for row in rows]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", order)
        scenario.accepted_action(self, game.act, "pilot:A", order)
        self._assert_damage_priority(game, 0, 38)
        self.assertCountEqual([card.object_id for card in observers], [item.source_object_id for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([42, 36, 38, 38], [game.state.players[s].life for s in "ABCD"])
        self._assert_damage_priority(game, 0, 36)
        self.replay(game, load=True)

    def test_later_spell_resolution_keeps_its_own_deferred_priority(self):
        game = self.session(510494)
        commander = self._commander(game, "B")
        lions = self.add(game.engine, "Savannah Lions")
        shock = self.add(game.engine, "Shock", zone="hand")
        self.add(game.engine, "Mountain")
        self._attack_and_block(game, [lions], {})
        self.until(game, lambda s: s.state.step == "combat_damage")
        self._assert_damage_priority(game, 0, 38)
        self.cast_for(game, "A", shock, [commander.ref])
        self.assertEqual("state.commander_zone", self.resolve(game).kind)
        self.assertEqual("A", game.state.post_resolution_priority_seat)
        game = self.replay(game, load=True)
        self._choice(game, "B", "command")
        self._assert_damage_priority(game, 0, 38)
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()

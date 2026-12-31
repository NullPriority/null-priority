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


_DEPARTURE_FIXTURE = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "e666bae7-dd51-4921-8b89-7e8d423caba0",
            "name": "Gigantosaurus", "mana_cost": "{G}{G}{G}{G}{G}", "type_line": "Creature — Dinosaur",
            "oracle_text": "",
            "power": "10", "toughness": "10", "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "2026-09-02", "cmc": 5.0,
            "colors": ["G"], "color_identity": ["G"], "keywords": [], "produced_mana": [], "faces": [],
            "legalities": {
                "alchemy": "legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
                "duel": "legal", "future": "legal", "gladiator": "legal", "historic": "legal",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "legal", "paupercommander": "legal", "penny": "legal", "pioneer": "legal",
                "predh": "not_legal", "premodern": "not_legal", "standard": "legal", "standardbrawl": "legal",
                "timeless": "legal", "tlr": "not_legal", "vintage": "legal",
            },
        },
        {
            "oracle_id": "9d08af23-9f4a-4097-9abc-3b17475ab744",
            "name": "Act of Treason", "mana_cost": "{2}{R}", "type_line": "Sorcery",
            "oracle_text": "Gain control of target creature until end of turn. Untap that creature. It gains haste until end of turn. (It can attack and {T} this turn.)",
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "2011-07-15", "cmc": 3.0,
            "colors": ["R"], "color_identity": ["R"], "keywords": [], "produced_mana": [], "faces": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
                "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "legal", "paupercommander": "legal", "penny": "legal", "pioneer": "legal",
                "predh": "legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
                "timeless": "legal", "tlr": "legal", "vintage": "legal",
            },
        },
        {
            "oracle_id": "4457ed35-7c10-48c8-9776-456485fdf070",
            "name": "Lightning Bolt", "mana_cost": "{R}", "type_line": "Instant",
            "oracle_text": "Lightning Bolt deals 3 damage to any target.",
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "2023-12-01", "cmc": 1.0,
            "colors": ["R"], "color_identity": ["R"], "keywords": [], "produced_mana": [], "faces": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
                "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "banned",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "legal", "paupercommander": "legal", "penny": "not_legal", "pioneer": "not_legal",
                "predh": "legal", "premodern": "legal", "standard": "not_legal", "standardbrawl": "not_legal",
                "timeless": "legal", "tlr": "legal", "vintage": "legal",
            },
        },
    ],
    "rulings": [
        {
            "oracle_id": "9d08af23-9f4a-4097-9abc-3b17475ab744",
            "published_at": "2019-07-12", "source": "wotc",
            "comment": "Act of Treason can target any creature, even one that's untapped or one you already control.",
        },
        {
            "oracle_id": "9d08af23-9f4a-4097-9abc-3b17475ab744",
            "published_at": "2019-07-12", "source": "wotc",
            "comment": "Gaining control of a creature doesn't cause you to gain control of any Auras or Equipment attached to it.",
        },
    ],
}


class ActiveCombatDepartureTests(InheritedNativeFixture, unittest.TestCase):
    """CR 800.4a and 800.4j. The turn continues with priority for the surviving players."""

    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from common import ROOT
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_native_database
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        cards = folder / "active-departure.json"
        cards.write_text(json.dumps(_DEPARTURE_FIXTURE), encoding="utf-8")
        support = {
            "controlled-combat-monarch-cards.json": {"Isamaru, Hound of Konda", "Plains", "Fencing Ace"},
            "compiled-reviewed-trigger-cards.json": {"Mountain"},
        }
        pieces = [write_fixture_card_subset(ROOT / "tests/fixtures", folder, filename, names)
                  for filename, names in support.items()]
        database = folder / "active-departure.sqlite3"
        build_fixture_database([cards, *pieces], database)
        finish_native_database(cls, database, deck_name="Combat departure", commander="Isamaru, Hound of Konda",
                               land="Plains")

    def _response(self, *, borrowed=False, first_strike=False, seats="ABCD", burn="B", combat=True):
        from copy import deepcopy

        from common import keep_all
        from engine_advance_support import keep_all_and_reset_priority
        from quorune.model import GameConfig
        from quorune.session import CommanderSession

        seed = 800410
        game = CommanderSession.create(self.db, {seat: deepcopy(self.deck) for seat in seats}, first_player="B",
                                       seed=seed, config=GameConfig(seed=seed, auto_pass_empty_priority=False))
        engine = keep_all_and_reset_priority(game, keep_all_fn=keep_all, clear_passes=True)
        game.state.players["A"].life = 20
        game.state.players[burn].life = 3
        bolt = self.add(engine, "Lightning Bolt", zone="hand")
        self.add(engine, "Mountain", ref="bolt-land")
        body = self.add(engine, "Gigantosaurus", seat="C" if borrowed else "B")
        body.acquired_control_turn_count = -1
        attackers = {body.ref: "A"}
        if first_strike:
            ace = self.add(engine, "Fencing Ace", seat="B")
            ace.acquired_control_turn_count = -1
            attackers[ace.ref] = "A"
        if borrowed:
            body.tapped = True
            steal = self.add(engine, "Act of Treason", seat="B", zone="hand")
            for i in range(3):
                self.add(engine, "Mountain", seat="B", ref=f"steal-land-{i}")
            self.assert_closed(game, steal)
        scenario.prepare_checkpoint(self, game, bolt, active="B", actor="B")
        if borrowed:
            self.cast_for(game, "B", steal, [body.ref])
            self.assertIsNone(self.resolve(game))
            current = game.state.cards[body.object_id]
            self.assertEqual(("C", "B", False), (current.owner, current.controller, current.tapped))
        if combat:
            self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
            scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "attack", "attackers": attackers})
            self.assertIn(body.object_id, game.state.combat.attackers)
            if first_strike:
                self.until(game, lambda s: s.state.step == "combat_damage")
                self.assertEqual(19, game.state.players["A"].life)
                self.assertTrue(game.state.combat.first_strike_step)
        self.priority(game, "A")
        offer = self.action(game, "A", bolt)
        self.assertIn(burn, offer["target_schema"]["legal_refs"])
        command = {"action_id": offer["id"], "targets": [burn], "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.players[burn].in_game)
        self.assertEqual("graveyard", game.state.cards[bolt.object_id].zone)
        return game, body.object_id

    def _finish_departed_turn(self, game, *, first_strike=False):
        self.assertEqual("B", game.state.active_player)
        self.assertEqual({"A", "C", "D"}, set(game.engine.active_seats))
        self.assertEqual(["C"], game.state.pending_decision.actors)
        self.assertFalse(game.state.combat.attackers)
        self.assertFalse(game.state.combat.blockers)
        game = self.replay(game, load=True)
        self.until(game, lambda s: s.state.step == "combat_damage"
                   and s.state.combat.damage_step_index == int(first_strike))
        self.assertEqual(("B", "priority", ["C"]), (game.state.active_player, game.state.pending_decision.kind,
                                                    game.state.pending_decision.actors))
        self.assertEqual(19 if first_strike else 20, game.state.players["A"].life)
        steps = [e.details for e in game.state.events if e.code == "combat.damage"]
        self.assertEqual([1, 2] if first_strike else [1], [event["damage_step"] for event in steps])
        self.assertFalse(steps[-1]["declared_assignments"])
        self.assertFalse(steps[-1]["damage_events"])
        game = self.replay(game, load=True)
        self.until(game, lambda s: s.state.step == "end_combat")
        self.assertEqual("B", game.state.active_player)
        self.until(game, lambda s: s.state.active_player == "C")
        self.assertEqual(["C"], game.state.pending_decision.actors)
        self.assertEqual(len(steps), sum(e.code == "combat.damage" for e in game.state.events))
        self.replay(game, load=True)

    def test_active_attacker_loss_leaves_the_remaining_damage_step_empty(self):
        for borrowed in (False, True):
            with self.subTest(borrowed=borrowed):
                game, oid = self._response(borrowed=borrowed)
                body = game.state.cards[oid]
                if borrowed:
                    self.assertEqual(("battlefield", "C", "C", True),
                                     (body.zone, body.owner, body.controller, body.tapped))
                    self.assertIn(oid, game.state.players["C"].zones["battlefield"])
                else:
                    self.assertEqual("outside", body.zone)
                self._finish_departed_turn(game)

    def test_loss_after_first_strike_preserves_only_the_empty_ordinary_step(self):
        game, _ = self._response(first_strike=True)
        self._finish_departed_turn(game, first_strike=True)

    def test_duel_inactive_player_and_precombat_departures(self):
        duel, _ = self._response(seats="AB")
        self.assertTrue(duel.state.game_over)
        self.assertEqual("A", duel.state.winner)
        self.replay(duel, load=True)
        inactive, oid = self._response(burn="C")
        self.assertIn(oid, inactive.state.combat.attackers)
        self.until(inactive, lambda s: s.state.step == "combat_damage")
        self.assertEqual(("B", ["B"], 10), (inactive.state.active_player, inactive.state.pending_decision.actors,
                                             inactive.state.players["A"].life))
        self.replay(inactive, load=True)
        before, _ = self._response(combat=False)
        self.until(before, lambda s: s.state.active_player == "C")
        self.assertFalse(any(e.code == "combat.damage" for e in before.state.events))
        self.assertEqual(20, before.state.players["A"].life)
        self.replay(before, load=True)


if __name__ == "__main__":
    unittest.main()

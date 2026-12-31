from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import keep_all, load_assets, make_session, pass_current
from quorune import destruction
from quorune.ability_fragments import (
    ProtectionQualityKind,
    ProtectionSpec,
    ability_fragment_to_dict,
)
from quorune.combat import (
    DOUBLE_STRIKE,
    FIRST_STRIKE,
    assigns_in_damage_step,
    ordinary_second_step_combatants,
)
from quorune.model import CardInstance, CombatState
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.regeneration import create_regeneration_shield
from common import assert_saved_fixture_replay
from engine_advance_support import keep_all_and_reset_priority


class CombatDamageStepUnitTests(unittest.TestCase):
    def test_keyword_contracts_trace_the_pinned_rules(self):
        root = Path(__file__).resolve().parents[1]
        expected = {
            "deathtouch": {
                "702.2",
                "702.2a",
                "702.2b",
                "702.2c",
                "702.2d",
                "702.2e",
                "702.2f",
                "704.5h",
            },
            "defender": {"702.3", "702.3a", "702.3b", "702.3c"},
            "double-strike": {
                "702.4",
                "702.4a",
                "702.4b",
                "702.4c",
                "702.4d",
                "702.4e",
            },
            "first-strike": {
                "702.7",
                "702.7a",
                "702.7b",
                "702.7c",
                "702.7d",
            },
            "flanking": {
                "509",
                "603.2c",
                "603.3",
                "702.25",
                "702.25a",
                "702.25b",
            },
            "bushido": {
                "509",
                "603.2c",
                "603.3",
                "702.45",
                "702.45a",
                "702.45b",
            },
            "lifelink": {
                "702.15",
                "702.15a",
                "702.15b",
                "702.15c",
                "702.15d",
                "702.15e",
                "702.15f",
            },
            "infect": {
                "702.90",
                "702.90a",
                "702.90b",
                "702.90c",
                "702.90d",
                "702.90e",
                "702.90f",
            },
            "trample": {
                "702.19",
                "702.19a",
                "702.19b",
                "702.19c",
                "702.19d",
                "702.19e",
                "702.19f",
                "702.19g",
            },
            "toxic": {
                "702.164",
                "702.164a",
                "702.164b",
                "702.164c",
            },
            "wither": {
                "702.80",
                "702.80a",
                "702.80b",
                "702.80c",
                "702.80d",
            },
            "menace": {
                "702.111",
                "702.111a",
                "702.111b",
                "702.111c",
            },
        }
        for mechanic_id, references in expected.items():
            with self.subTest(mechanic_id=mechanic_id):
                contract = json.loads(
                    (
                        root
                        / "mechanics"
                        / "contracts"
                        / f"{mechanic_id}.json"
                    ).read_text(encoding="utf-8")
                )
                self.assertEqual(references, set(contract["rule_references"]))

    def test_second_step_uses_the_first_step_snapshot_and_current_double_strike(self):
        beginning = {
            "ordinary": frozenset(),
            "first": frozenset({FIRST_STRIKE}),
            "double": frozenset({DOUBLE_STRIKE}),
        }
        ordinary = ordinary_second_step_combatants(beginning)

        # Gaining first strike after the first step does not remove an
        # ordinary combatant from the second step (CR 510.4).
        self.assertTrue(
            assigns_in_damage_step(
                object_id="ordinary",
                current_keywords=frozenset({FIRST_STRIKE}),
                step_index=1,
                first_strike_step=True,
                ordinary_second_step=ordinary,
            )
        )
        # A first striker does not deal twice merely by retaining or losing
        # first strike after it dealt damage in the first step.
        for current in (frozenset({FIRST_STRIKE}), frozenset()):
            self.assertFalse(
                assigns_in_damage_step(
                    object_id="first",
                    current_keywords=current,
                    step_index=1,
                    first_strike_step=True,
                    ordinary_second_step=ordinary,
                )
            )
        # Double strike is checked again as the second step begins.
        self.assertTrue(
            assigns_in_damage_step(
                object_id="first",
                current_keywords=frozenset({DOUBLE_STRIKE}),
                step_index=1,
                first_strike_step=True,
                ordinary_second_step=ordinary,
            )
        )
        self.assertFalse(
            assigns_in_damage_step(
                object_id="double",
                current_keywords=frozenset(),
                step_index=1,
                first_strike_step=True,
                ordinary_second_step=ordinary,
            )
        )


class CombatKeywordRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        cls.prepared_rules_by_players.clear()
        cls.db.close()

    def make_session(
        self,
        seed: int,
        *,
        step: str = "combat_damage",
        players: int = 2,
    ):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
            prepared_rules_by_players=self.prepared_rules_by_players,
        )
        engine = keep_all_and_reset_priority(session, keep_all_fn=keep_all)
        engine.state.priority_passes = []
        engine.state.phase_index = 7 if step == "combat_damage" else 6
        engine.state.phase = "combat"
        engine.state.step = step
        engine.state.combat = CombatState()
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def token(
        engine,
        controller: str,
        name: str,
        *,
        power: int = 2,
        toughness: int = 2,
        keywords: tuple[str, ...] = (),
        colors: tuple[str, ...] = (),
        oracle_text: str = "",
        ability_fragments: tuple[dict, ...] = (),
    ):
        ref = engine.create_token(
            controller,
            name=name,
            characteristics={
                "type_line": "Token Creature — Test",
                "power": str(power),
                "toughness": str(toughness),
                "keywords": list(keywords),
                "colors": list(colors),
                "oracle_text": oracle_text,
                "ability_fragments": list(ability_fragments),
            },
        )[0]
        return engine._resolve_object(
            controller,
            ref,
            zones={"battlefield"},
        )

    @staticmethod
    def set_combat(engine, attacker, *blockers):
        attacker.attacking = "B"
        for blocker in blockers:
            blocker.blocking = attacker.object_id
        engine.state.combat = CombatState(
            attackers_declared=True,
            blockers_declared=True,
            had_attacking_creature=True,
            attackers={attacker.object_id: "B"},
            defending_players=["B"],
            blockers=(
                {attacker.object_id: [b.object_id for b in blockers]}
                if blockers
                else {}
            ),
        )

    @staticmethod
    def submit_damage(session, seat: str, assignments):
        result = session.act(
            f"pilot:{seat}",
            {"a": "dmg", "assignments": assignments},
        )
        return result

    def test_first_strike_destroys_blocker_before_ordinary_damage(self):
        session = self.make_session(51040)
        engine = session.engine
        attacker = self.token(
            engine,
            "A",
            "First striker",
            keywords=("First strike",),
        )
        blocker = self.token(engine, "B", "Ordinary blocker")
        self.set_combat(engine, attacker, blocker)

        engine._enter_step()

        self.assertTrue(engine.state.combat.first_strike_step)
        self.assertEqual("outside", blocker.zone)
        self.assertEqual(0, attacker.marked_damage)
        projected_combat = session.packet("pilot:A", full=True)["state"]["combat"]
        self.assertEqual(1, projected_combat["damage_step"])
        self.assertNotIn(
            "ordinary_second_damage_combatants", projected_combat
        )
        self.assertNotIn(attacker.object_id, json.dumps(projected_combat))

        self.assertIsNotNone(session.next_task())
        pass_current(session)
        pass_current(session)

        self.assertEqual(1, engine.state.combat.damage_step_index)
        self.assertEqual(0, attacker.marked_damage)
        self.assertEqual(
            2,
            session.packet("pilot:A", full=True)["state"]["combat"]["damage_step"],
        )

    def test_double_strike_creates_two_real_damage_steps_and_replays(self):
        session = self.make_session(51041)
        engine = session.engine
        attacker = self.token(
            engine,
            "A",
            "Double striker",
            keywords=("Double strike",),
        )
        self.set_combat(engine, attacker)

        engine._enter_step()
        self.assertEqual(38, engine.state.players["B"].life)
        self.assertEqual(0, engine.state.combat.damage_step_index)
        self.assertIsNotNone(session.next_task())
        session.initial_checkpoint = checkpoint_envelope(session.state)

        pass_current(session)
        pass_current(session)

        self.assertEqual(36, engine.state.players["B"].life)
        self.assertEqual(1, engine.state.combat.damage_step_index)
        begins = [
            event
            for event in engine.state.events
            if event.code == "step.begin"
            and event.phase == "combat"
            and event.step == "combat_damage"
        ]
        self.assertEqual(2, len(begins))
        damage_events = [
            event
            for event in engine.state.events
            if event.code == "combat.damage"
            and event.details.get("first_strike_step") is True
        ]
        self.assertEqual(
            [1, 2],
            [event.details["damage_step"] for event in damage_events],
        )

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "double-strike"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(2, replay["commands"])

    def test_commander_choice_after_ordinary_damage_resumes_priority_without_another_hit(self):
        from inherited_composition_fixture import InheritedNativeFixture
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        for choice, destination in (("command", "command"), ("remain", "graveyard")):
            with self.subTest(choice=choice):
                game = self.make_session(510490, step="declare_blockers", players=4)
                engine = game.engine
                commander = game.state.cards[game.state.players["A"].zones["command"][0]]
                engine.move_card(commander.object_id, "battlefield", controller="A", log=False)
                striker = self.token(engine, "A", "First striker", keywords=("First strike",), toughness=4)
                guard = self.token(engine, "B", "Guard", toughness=4)
                slayer = self.token(engine, "B", "Commander blocker", power=5, toughness=7)
                unblocked = [self.token(engine, "A", f"Unblocked {power}", power=power) for power in (6, 7)]
                self.set_combat(engine, commander, slayer)
                for attacker in [striker, *unblocked]:
                    attacker.attacking = "B"
                    game.state.combat.attackers[attacker.object_id] = "B"
                guard.blocking = striker.object_id
                game.state.combat.blockers[striker.object_id] = [guard.object_id]
                game.state.players["B"].life = 18
                engine._grant_priority("A")
                engine.pump()
                game.initial_checkpoint = checkpoint_envelope(game.state)

                for seat in "ABCD":
                    self.assertEqual("pilot:" + seat, pass_current(game))
                self.assertEqual((0, 2, 18), (game.state.combat.damage_step_index,
                                              game.state.cards[guard.object_id].marked_damage,
                                              game.state.players["B"].life))
                for seat in "ABCD":
                    self.assertEqual("pilot:" + seat, pass_current(game))
                self.assertEqual("state.commander_zone", game.state.pending_decision.kind)
                self.assertEqual(["A"], game.state.pending_decision.actors)
                self.assertEqual(5, game.state.players["B"].life)
                self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                game = InheritedNativeFixture.replay(self, game, load=True)
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", {"action_id": choice})
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": "pass"})
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": choice})
                self.assertEqual(destination, game.state.cards[commander.object_id].zone)
                self.assertEqual(5, game.state.players["B"].life)
                self.assertIn("B", game.engine.active_seats)
                self.assertEqual(("combat_damage", 1, "priority", "A"), (
                    game.state.step, game.state.combat.damage_step_index,
                    game.state.pending_decision.kind, game.state.priority_player,
                ))
                self.assertEqual([1, 2], [event.details["damage_step"] for event in game.state.events
                                           if event.code == "combat.damage"])
                for seat in "ABCD":
                    self.assertEqual("pilot:" + seat, pass_current(game))
                self.assertEqual("end_combat", game.state.step)
                self.assertEqual(5, game.state.players["B"].life)
                InheritedNativeFixture.replay(self, game, load=True)

    def test_double_strike_does_not_hit_player_after_its_blocker_dies(self):
        session = self.make_session(51048)
        engine = session.engine
        attacker = self.token(
            engine,
            "A",
            "Blocked double striker",
            keywords=("Double strike",),
        )
        blocker = self.token(engine, "B", "First-step blocker")
        self.set_combat(engine, attacker, blocker)
        life_before = engine.state.players["B"].life

        engine._enter_step()
        self.assertEqual("outside", blocker.zone)
        self.assertIsNotNone(session.next_task())
        pass_current(session)
        pass_current(session)

        self.assertEqual(life_before, engine.state.players["B"].life)
        self.assertEqual(1, engine.state.combat.damage_step_index)

    def test_lifelink_counts_only_damage_not_prevented_by_protection(self):
        session = self.make_session(51042)
        engine = session.engine
        attacker = self.token(
            engine,
            "A",
            "Green trampling lifelinker",
            power=5,
            toughness=5,
            keywords=("Trample", "Lifelink"),
            colors=("G",),
        )
        blocker = self.token(
            engine,
            "B",
            "Protected blocker",
            oracle_text="Protection from green",
            keywords=("Protection",),
            ability_fragments=(
                ability_fragment_to_dict(
                    ProtectionSpec(
                        ProtectionQualityKind.COLOR,
                        "G",
                    )
                ),
            ),
        )
        self.set_combat(engine, attacker, blocker)
        life_a = engine.state.players["A"].life
        life_b = engine.state.players["B"].life
        engine._begin_combat_damage()

        result_a = scenario.accepted_action(self, self.submit_damage,
            session,
            "A",
            [
                {"source": attacker.ref, "target": blocker.ref, "amount": 2},
                {"source": attacker.ref, "target": "B", "amount": 3},
            ],
        )
        self.assertEqual(life_a + 3, engine.state.players["A"].life)
        self.assertEqual(life_b - 3, engine.state.players["B"].life)
        self.assertEqual(0, blocker.marked_damage)
        combat_event = next(
            event
            for event in reversed(engine.state.events)
            if event.code == "combat.damage"
        )
        by_target = {
            value["target"]: value
            for value in combat_event.details["damage_events"]
        }
        self.assertEqual(0, by_target[blocker.ref]["amount"])
        self.assertEqual(2, by_target[blocker.ref]["prevented_amount"])
        self.assertEqual(3, by_target["B"]["amount"])
        self.assertEqual(0, by_target["B"]["prevented_amount"])

    def test_trample_assigns_lethal_over_indestructible_blocker(self):
        session = self.make_session(510421)
        engine = session.engine
        attacker = self.token(
            engine,
            "A",
            "Indestructible-checking trampler",
            power=5,
            toughness=5,
            keywords=("Trample",),
        )
        blocker = self.token(
            engine,
            "B",
            "Indestructible blocker",
            power=2,
            toughness=2,
            keywords=("Indestructible",),
        )
        self.set_combat(engine, attacker, blocker)
        engine._begin_combat_damage()

        result = scenario.accepted_action(self, self.submit_damage,
            session,
            "A",
            [
                {"source": attacker.ref, "target": blocker.ref, "amount": 2},
                {"source": attacker.ref, "target": "B", "amount": 3},
            ],
        )
        self.assertEqual(37, engine.state.players["B"].life)
        self.assertEqual("battlefield", blocker.zone)
        self.assertEqual(2, blocker.marked_damage)

    def test_trample_rejects_spill_before_lethal_atomically(self):
        session = self.make_session(51043)
        engine = session.engine
        attacker = self.token(
            engine,
            "A",
            "Trampler",
            power=5,
            toughness=5,
            keywords=("Trample",),
        )
        blocker = self.token(engine, "B", "Blocker")
        self.set_combat(engine, attacker, blocker)
        engine._begin_combat_damage()
        before = authoritative_state_hash(session.state)
        result = scenario.rejected_action_without_message(self, self.submit_damage,
            session,
            "A",
            [
                {"source": attacker.ref, "target": blocker.ref, "amount": 1},
                {"source": attacker.ref, "target": "B", "amount": 4},
            ],
        )
        self.assertIn("until", result.summary)
        self.assertIn("lethal damage", result.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertEqual(40, engine.state.players["B"].life)
        self.assertEqual(0, blocker.marked_damage)

    def test_trample_accepts_lethal_then_spill(self):
        session = self.make_session(51044)
        engine = session.engine
        attacker = self.token(
            engine,
            "A",
            "Trampler",
            power=5,
            toughness=5,
            keywords=("Trample",),
        )
        blocker = self.token(engine, "B", "Blocker")
        self.set_combat(engine, attacker, blocker)
        engine._begin_combat_damage()

        result = scenario.accepted_action(self, self.submit_damage,
            session,
            "A",
            [
                {"source": attacker.ref, "target": blocker.ref, "amount": 2},
                {"source": attacker.ref, "target": "B", "amount": 3},
            ],
        )
        self.assertEqual(37, engine.state.players["B"].life)
        self.assertEqual("outside", blocker.zone)

    def test_deathtouch_and_marked_damage_each_reduce_trample_lethal(self):
        for seed, blocker_toughness, marked, keywords, lethal in (
            (51045, 5, 0, ("Trample", "Deathtouch"), 1),
            (51046, 4, 2, ("Trample",), 2),
        ):
            with self.subTest(seed=seed):
                session = self.make_session(seed)
                engine = session.engine
                attacker = self.token(
                    engine,
                    "A",
                    "Lethal calculator",
                    power=5,
                    toughness=6,
                    keywords=keywords,
                )
                blocker = self.token(
                    engine,
                    "B",
                    "Damaged blocker",
                    power=1,
                    toughness=blocker_toughness,
                )
                blocker.marked_damage = marked
                self.set_combat(engine, attacker, blocker)
                engine._begin_combat_damage()
                result = scenario.accepted_action(self, self.submit_damage,
                    session,
                    "A",
                    [
                        {
                            "source": attacker.ref,
                            "target": blocker.ref,
                            "amount": lethal,
                        },
                        {
                            "source": attacker.ref,
                            "target": "B",
                            "amount": 5 - lethal,
                        },
                    ],
                )
                self.assertEqual(35 + lethal, engine.state.players["B"].life)

    def test_four_player_deathtouch_result_is_source_derived_and_replays(self):
        session = self.make_session(510451, players=4)
        engine = session.engine
        attacker = self.token(
            engine,
            "A",
            "Replay deathtoucher",
            power=2,
            toughness=8,
            keywords=("Deathtouch", "Trample"),
        )
        blocker = self.token(
            engine,
            "B",
            "Replay blocker",
            power=1,
            toughness=8,
        )
        self.set_combat(engine, attacker, blocker)
        engine._begin_combat_damage()
        session.initial_checkpoint = checkpoint_envelope(session.state)

        self.assertIsNone(session.packet("pilot:C", full=True)["decision"])
        first = scenario.accepted_action(self, self.submit_damage,
            session,
            "A",
            [
                {
                    "source": attacker.ref,
                    "target": blocker.ref,
                    "amount": 1,
                },
                {"source": attacker.ref, "target": "B", "amount": 1},
            ],
        )
        self.assertEqual("outside", blocker.zone)
        self.assertEqual("battlefield", attacker.zone)
        self.assertEqual(39, engine.state.players["B"].life)

        replay = assert_saved_fixture_replay(self, session, "deathtouch-four-player")
        self.assertEqual(1, replay["commands"])

    def _regeneration_combat(self, *, shields, keywords=("Deathtouch",)):
        engine = self.make_session(510452).engine
        attacker = self.token(
            engine, "A", "Source", power=1, toughness=8, keywords=keywords
        )
        blocker = self.token(engine, "B", "Guard", power=1, toughness=8)
        blocker.regeneration_shields = shields
        self.set_combat(engine, attacker, blocker)
        self.assertFalse(blocker.tapped)
        self.assertEqual(attacker.object_id, blocker.blocking)
        engine._begin_combat_damage()
        self.assertEqual(1, attacker.marked_damage)
        return engine, attacker, engine.state.cards[blocker.object_id]

    def test_regeneration_replaces_sublethal_deathtouch_destruction(self):
        engine, attacker, blocker = self._regeneration_combat(shields=1)
        self.assertEqual("battlefield", blocker.zone)
        self.assertEqual(0, blocker.regeneration_shields)
        self.assertTrue(blocker.tapped)
        self.assertEqual(0, blocker.marked_damage)
        self.assertFalse(blocker.deathtouch_damage)
        self.assertIsNone(blocker.blocking)
        self.assertNotIn(blocker.object_id, engine.state.combat.blockers.get(attacker.object_id, ()))
        self.assertFalse(engine._stabilize())
        self.assertEqual("battlefield", blocker.zone)

    def test_unshielded_deathtouch_destroys_token(self):
        _, _, blocker = self._regeneration_combat(shields=0)
        self.assertEqual("outside", blocker.zone)

    def test_ordinary_sublethal_damage_preserves_shield(self):
        _, attacker, blocker = self._regeneration_combat(shields=1, keywords=())
        self.assertEqual("battlefield", blocker.zone)
        self.assertEqual(1, blocker.regeneration_shields)
        self.assertEqual(1, blocker.marked_damage)
        self.assertFalse(blocker.tapped)
        self.assertEqual(attacker.object_id, blocker.blocking)

    def test_only_positive_toughness_replaces_pending_deathtouch(self):
        engine = self.make_session(702238, players=4).engine
        record = self.db.lookup("Forest")

        def creature(ref, toughness, pending):
            card = CardInstance(
                object_id=f"fixture:{ref}", ref=ref, oracle_id=record.oracle_id,
                printed_name=record.name, owner="A", controller="A", zone="battlefield",
                zone_timestamp=engine.state.event_sequence + 1,
                acquired_control_turn_count=-1, known_to=list(engine.seats),
                revealed_to=list(engine.seats),
            )
            card.annotations["copy_overrides"] = {
                "name": record.name, "type_line": "Creature — Treefolk",
                "power": "1", "toughness": str(toughness),
            }
            engine.state.cards[card.object_id] = card
            engine.state.players["A"].zones["battlefield"].append(card.object_id)
            create_regeneration_shield(
                engine, ref, actor="A", reason="deathtouch boundary",
                logical_object_id=card.logical_object_id,
            )
            card.marked_damage = 1
            card.deathtouch_damage = pending
            return card

        zero = creature("A-zero", 0, True)
        positive = creature("A-positive", 8, True)
        ordinary = creature("A-ordinary", 8, False)
        with patch.object(
            destruction, "apply_regeneration_replacement",
            wraps=destruction.apply_regeneration_replacement,
        ) as replace:
            for _ in range(2):
                engine._stabilize()
                self.assertIsNone(engine.state.pending_decision)
                self.assertEqual("graveyard", zero.zone)
                self.assertIn(zero.object_id, engine.state.players["A"].zones["graveyard"])
                replace.assert_called_once()
                self.assertEqual(positive.object_id, replace.call_args.args[1])
                for card, expected in (
                    (positive, ("battlefield", True, 0, 0)),
                    (ordinary, ("battlefield", False, 1, 1)),
                ):
                    self.assertEqual(expected, (
                        card.zone, card.tapped, card.marked_damage, card.regeneration_shields,
                    ))
                    self.assertFalse(card.deathtouch_damage)

    def test_indestructible_consumes_deathtouch_at_the_first_sba_check(self):
        session = self.make_session(510452)
        engine = session.engine
        attacker = self.token(
            engine,
            "A",
            "Deathtouch source",
            power=1,
            toughness=8,
            keywords=("Deathtouch",),
        )
        blocker = self.token(
            engine,
            "B",
            "Indestructible survivor",
            power=1,
            toughness=8,
            keywords=("Indestructible",),
        )
        self.set_combat(engine, attacker, blocker)
        engine._begin_combat_damage()

        self.assertEqual("battlefield", blocker.zone)
        self.assertEqual(1, blocker.marked_damage)
        self.assertFalse(blocker.deathtouch_damage)
        blocker.annotations["token_characteristics"]["keywords"] = []

        self.assertFalse(engine._stabilize())
        self.assertEqual("battlefield", blocker.zone)

    def test_old_deathtouch_marker_cannot_apply_after_type_or_phase_returns(self):
        session = self.make_session(510453)
        engine = session.engine
        former_creature = self.token(
            engine,
            "B",
            "Former creature",
            power=2,
            toughness=8,
        )
        former_creature.deathtouch_damage = True
        former_creature.annotations["copy_overrides"]["type_line"] = (
            "Token Artifact"
        )

        self.assertFalse(engine._stabilize())
        self.assertFalse(former_creature.deathtouch_damage)
        former_creature.annotations["copy_overrides"]["type_line"] = (
            "Token Artifact Creature — Test"
        )
        self.assertFalse(engine._stabilize())
        self.assertEqual("battlefield", former_creature.zone)

        phased = self.token(
            engine,
            "B",
            "Phased creature",
            power=2,
            toughness=8,
        )
        phased.deathtouch_damage = True
        phased.phased_out = True
        self.assertFalse(engine._stabilize())
        self.assertFalse(phased.deathtouch_damage)
        phased.phased_out = False
        self.assertFalse(engine._stabilize())
        self.assertEqual("battlefield", phased.zone)

    def test_trample_deals_to_defender_after_all_blockers_leave(self):
        session = self.make_session(51047)
        engine = session.engine
        attacker = self.token(
            engine,
            "A",
            "Persistent trampler",
            power=4,
            toughness=4,
            keywords=("Trample",),
        )
        blocker = self.token(engine, "B", "Departing blocker")
        self.set_combat(engine, attacker, blocker)
        engine.move_card(blocker.object_id, "graveyard")

        engine._begin_combat_damage()

        self.assertEqual(36, engine.state.players["B"].life)
        self.assertEqual(
            [{"source": attacker.ref, "target": "B", "amount": 4}],
            engine.state.combat.damage_assignments,
        )

    def test_menace_requires_zero_or_two_blockers_and_projects_the_minimum(self):
        session = self.make_session(50940, step="declare_blockers")
        engine = session.engine
        attacker = self.token(
            engine,
            "A",
            "Menacing attacker",
            keywords=("Menace", "MENACE"),
        )
        first = self.token(engine, "B", "First blocker")
        second = self.token(engine, "B", "Second blocker")
        attacker.attacking = "B"
        engine.state.combat = CombatState(
            attackers_declared=True,
            had_attacking_creature=True,
            attackers={attacker.object_id: "B"},
            defending_players=["B"],
        )
        engine._begin_blocker_decisions()
        packet = session.packet("pilot:B", full=True)
        self.assertEqual(
            {attacker.ref: 2},
            packet["decision"]["ctx"]["minimum_blockers"],
        )
        field = packet["decision"]["legal_actions"][0]["form"]["fields"][0]
        self.assertEqual(
            {attacker.ref: 2}, field["minimum_group_sizes"]
        )
        before = authoritative_state_hash(session.state)

        rejected = scenario.rejected_action_without_message(self, session.act,
            "pilot:B",
            {"a": "block", "blk": {first.ref: attacker.ref}},
        )
        self.assertIn("menace", rejected.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))

        accepted_session = self.make_session(50941, step="declare_blockers")
        accepted_engine = accepted_session.engine
        accepted_attacker = self.token(
            accepted_engine,
            "A",
            "Menacing attacker",
            keywords=("Menace",),
        )
        accepted_first = self.token(accepted_engine, "B", "First blocker")
        accepted_second = self.token(accepted_engine, "B", "Second blocker")
        accepted_attacker.attacking = "B"
        accepted_engine.state.combat = CombatState(
            attackers_declared=True,
            had_attacking_creature=True,
            attackers={accepted_attacker.object_id: "B"},
            defending_players=["B"],
        )
        accepted_engine._begin_blocker_decisions()
        accepted_session.initial_checkpoint = checkpoint_envelope(
            accepted_session.state
        )
        accepted = scenario.accepted_action(self, accepted_session.act,
            "pilot:B",
            {
                "a": "block",
                "blk": {
                    accepted_first.ref: accepted_attacker.ref,
                    accepted_second.ref: accepted_attacker.ref,
                },
            },
        )

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "menace-two-blockers"
            accepted_session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(1, replay["commands"])

    def test_effective_menace_gain_and_loss_change_the_shared_restriction(self):
        session = self.make_session(50942, step="declare_blockers")
        engine = session.engine
        attacker = self.token(engine, "A", "Changing Menace")
        self.token(engine, "B", "First blocker")
        self.token(engine, "B", "Second blocker")
        attacker.attacking = "B"
        engine.state.combat = CombatState(
            attackers_declared=True,
            had_attacking_creature=True,
            attackers={attacker.object_id: "B"},
            defending_players=["B"],
        )

        problem, _, unresolved, current = (
            engine._block_declaration_components("B")
        )
        self.assertFalse(unresolved)
        self.assertFalse(current)
        self.assertTrue(problem.evaluate({}).legal)

        attacker.temporary_keywords.append("Menace")
        problem, _, unresolved, current = (
            engine._block_declaration_components("B")
        )
        self.assertFalse(unresolved)
        self.assertEqual(
            [attacker.ref],
            [value.attacker_ref for value in current],
        )
        blockers = tuple(problem.domains)
        self.assertFalse(
            problem.evaluate({blockers[0]: attacker.ref}).legal
        )

        attacker.temporary_keywords.remove("Menace")
        problem, _, unresolved, current = (
            engine._block_declaration_components("B")
        )
        self.assertFalse(unresolved)
        self.assertFalse(current)
        self.assertTrue(
            problem.evaluate({blockers[0]: attacker.ref}).legal
        )

    def test_four_player_menace_is_seat_scoped_and_replays(self):
        session = self.make_session(
            50943,
            step="declare_blockers",
            players=4,
        )
        engine = session.engine
        attacker = self.token(
            engine,
            "A",
            "Four-player Menace",
            keywords=("Menace",),
        )
        first = self.token(engine, "C", "First C blocker")
        second = self.token(engine, "C", "Second C blocker")
        attacker.attacking = "C"
        engine.state.combat = CombatState(
            attackers_declared=True,
            had_attacking_creature=True,
            attackers={attacker.object_id: "C"},
            defending_players=["C"],
        )
        engine._begin_blocker_decisions()
        session.initial_checkpoint = checkpoint_envelope(session.state)

        decision = engine.state.pending_decision
        self.assertEqual(["C"], decision.actors)
        self.assertEqual({"C"}, set(decision.payload_by_actor))
        self.assertEqual(
            {attacker.ref: 2},
            decision.payload_by_actor["C"]["minimum_blockers"],
        )
        for hidden_seat in ("A", "B", "D"):
            self.assertIsNone(
                session.packet(
                    f"pilot:{hidden_seat}",
                    full=True,
                )["decision"]
            )
        projected = session.packet("pilot:C", full=True)["decision"]
        self.assertEqual(
            {attacker.ref: 2},
            projected["ctx"]["minimum_blockers"],
        )
        accepted = scenario.accepted_action(self, session.act,
            "pilot:C",
            {
                "a": "block",
                "blk": {
                    first.ref: attacker.ref,
                    second.ref: attacker.ref,
                },
            },
        )

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "menace-four-player"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(1, replay["commands"])

    def test_defender_is_not_offered_and_cannot_be_injected_as_an_attacker(self):
        session = self.make_session(50840, step="declare_blockers")
        engine = session.engine
        engine.state.phase_index = 5
        engine.state.step = "declare_attackers"
        defender = self.token(
            engine,
            "A",
            "Wall",
            keywords=("Defender", "DEFENDER", "Haste"),
        )
        ordinary = self.token(
            engine,
            "A",
            "Ordinary attacker",
            keywords=("Haste",),
        )
        engine._issue_attackers()
        candidates = {
            row["id"]
            for row in engine.state.pending_decision.payload_by_actor["A"]["candidates"]
        }
        self.assertNotIn(defender.ref, candidates)
        self.assertIn(ordinary.ref, candidates)
        before = authoritative_state_hash(session.state)

        result = scenario.rejected_action_without_message(self, session.act,
            "pilot:A",
            {"a": "attack", "atk": {defender.ref: "B"}},
        )
        self.assertIn("defender", result.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))

    def test_effective_defender_gain_and_loss_change_shared_legality(self):
        session = self.make_session(50841, step="declare_blockers")
        engine = session.engine
        engine.state.phase_index = 5
        engine.state.step = "declare_attackers"
        attacker = self.token(
            engine,
            "A",
            "Changing Defender",
            keywords=("Haste",),
        )
        ordinary = self.token(
            engine,
            "A",
            "Ordinary companion",
            keywords=("Haste",),
        )

        self.assertIsNone(engine._attack_declaration_error(attacker, "A"))
        attacker.temporary_keywords.append("Defender")
        self.assertIn(
            "defender",
            engine._attack_declaration_error(attacker, "A") or "",
        )
        engine._issue_attackers()
        candidates = {
            row["id"]
            for row in engine.state.pending_decision.payload_by_actor["A"][
                "candidates"
            ]
        }
        self.assertNotIn(attacker.ref, candidates)
        self.assertIn(ordinary.ref, candidates)

        engine.state.pending_decision = None
        attacker.temporary_keywords.remove("Defender")
        engine._issue_attackers()
        candidates = {
            row["id"]
            for row in engine.state.pending_decision.payload_by_actor["A"][
                "candidates"
            ]
        }
        self.assertIn(attacker.ref, candidates)
        self.assertIn(ordinary.ref, candidates)

    def test_four_player_defender_restriction_is_seat_scoped_and_replays(self):
        session = self.make_session(
            50842,
            step="declare_blockers",
            players=4,
        )
        engine = session.engine
        engine.state.phase_index = 5
        engine.state.step = "declare_attackers"
        wall = self.token(
            engine,
            "A",
            "Four-player Wall",
            keywords=("Defender", "Haste"),
        )
        attacker = self.token(
            engine,
            "A",
            "Four-player Attacker",
            keywords=("Haste",),
        )
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)

        decision = engine.state.pending_decision
        self.assertEqual({"A"}, set(decision.payload_by_actor))
        candidates = {
            row["id"]
            for row in decision.payload_by_actor["A"]["candidates"]
        }
        self.assertNotIn(wall.ref, candidates)
        self.assertIn(attacker.ref, candidates)

        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"a": "attack", "atk": {attacker.ref: "C"}},
        )
        self.assertEqual("C", attacker.attacking)

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "defender-four-player"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(1, replay["commands"])


if __name__ == "__main__":
    unittest.main()

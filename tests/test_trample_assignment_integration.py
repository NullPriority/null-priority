from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from common import keep_all, load_assets, make_session, pass_current
from quorune.combat_damage_assignment import (
    CombatDamageAssignmentError,
)
from quorune.combat_damage_projection import (
    damage_assignment_defaults,
    project_combat_damage_assignment,
)
from quorune.combat_damage_engine_adapter import (
    EngineCombatDamageQuery,
)
from quorune.model import CombatState
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)


class TrampleAssignmentIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.phase_index = 7
        engine.state.phase = "combat"
        engine.state.step = "combat_damage"
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def creature(
        engine,
        controller: str,
        name: str,
        *,
        power: int,
        toughness: int,
        keywords=(),
    ):
        ref = engine.create_token(
            controller,
            name=name,
            characteristics={
                "type_line": "Token Creature — Test",
                "power": str(power),
                "toughness": str(toughness),
            },
            temporary_keywords=tuple(keywords),
        )[0]
        return engine._resolve_object(
            controller,
            ref,
            zones={"battlefield"},
        )

    @staticmethod
    def combat(
        engine,
        attackers,
        blockers,
        *,
        target_context=None,
    ) -> None:
        defending_players = sorted(
            {
                str(context.get("defending_player"))
                for context in (target_context or {}).values()
            }
            | {
                str(target)
                for target in attackers.values()
                if str(target) in engine.state.players
            }
        )
        engine.state.combat = CombatState(
            attackers_declared=True,
            blockers_declared=True,
            had_attacking_creature=True,
            attackers=dict(attackers),
            attack_target_context=dict(target_context or {}),
            defending_players=defending_players,
            blockers={key: list(value) for key, value in blockers.items()},
        )

    def assert_replay(self, session, name: str, commands: int) -> None:
        expected_hash = authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / name
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(commands, replay["commands"])
        self.assertEqual(expected_hash, replay["final_state_hash"])

    @staticmethod
    def damage_sources(packet):
        form = packet["decision"]["legal_actions"][0]["form"]
        return form["fields"][0]["combat"]["damage_sources"]

    def walker_combat(self, *, keywords=("Trample over planeswalkers",),
                      helper=False, blocked=True, power=5):
        session = self.session(70219003, players=4)
        engine = session.engine
        ref = engine.create_token(
            "B", name="Loyalty Target",
            characteristics={"type_line": "Token Planeswalker — Test", "loyalty": "4"},
        )[0]
        walker = engine._resolve_object("A", ref, zones={"battlefield"})
        source = self.creature(engine, "A", "Overrun", power=power, toughness=6,
                               keywords=keywords)
        attackers = [source]
        if helper:
            attackers.append(self.creature(engine, "A", "Contributor", power=2, toughness=3))
        for attacker in attackers:
            attacker.attacking = walker.ref
        guard = self.creature(engine, "B", "Guard", power=0, toughness=2)
        if blocked:
            guard.blocking = source.object_id
        self.combat(
            engine, {card.object_id: walker.ref for card in attackers},
            {source.object_id: [guard.object_id]} if blocked else {},
            target_context={
                card.object_id: {
                    "target": walker.ref, "kind": "planeswalker", "defending_player": "B",
                    "logical_object_id": walker.logical_object_id,
                } for card in attackers
            },
        )
        return session, source, guard, walker, attackers[-1]

    def test_walker_loyalty_combines_simultaneous_assignments(self):
        session, source, guard, walker, other = self.walker_combat(helper=True)
        engine = session.engine
        engine._begin_combat_damage()
        options = self.damage_sources(session.packet("pilot:A", full=True))
        self.assertEqual([guard.ref, walker.ref, "B"], options[source.ref]["targets"])
        self.assertEqual([walker.ref], options[other.ref]["targets"])
        for seat in "BCD":
            self.assertIsNone(session.packet(f"pilot:{seat}", full=True)["decision"])
        session.initial_checkpoint = checkpoint_envelope(session.state)

        def split(blocker, loyalty):
            return [
                {"source": source.ref, "target": "B", "amount": 5 - blocker - loyalty},
                {"source": source.ref, "target": walker.ref, "amount": loyalty},
                {"source": source.ref, "target": guard.ref, "amount": blocker},
                {"source": other.ref, "target": walker.ref, "amount": 2},
            ]

        before = authoritative_state_hash(session.state)
        for illegal in (split(2, 1), split(1, 2)):
            rejected = session.act("pilot:A", {"a": "dmg", "assignments": illegal})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        proposal = project_combat_damage_assignment(EngineCombatDamageQuery(engine), "A")
        fixed, suggested = damage_assignment_defaults(proposal)
        self.assertIn(other.ref, fixed)
        self.assertNotIn(source.ref, fixed)
        self.assertEqual(
            {(source.ref, guard.ref): 2, (source.ref, walker.ref): 3,
             (other.ref, walker.ref): 2},
            {(row["source"], row["target"]): row["amount"] for row in suggested},
        )
        legal = split(2, 2)
        self.assertEqual(proposal.validate(legal), proposal.validate(legal[::-1]))
        accepted = session.act("pilot:A", {"a": "dmg", "assignments": legal})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(39, engine.state.players["B"].life)
        self.assertEqual("outside", engine.state.cards[walker.object_id].zone)
        self.assert_replay(session, "walker-aggregate", 1)

    def test_removed_walker_preserves_attack_and_blocker_gate(self):
        session, source, guard, walker, _ = self.walker_combat()
        engine = session.engine
        engine.move_card(walker.object_id, "graveyard")
        engine.move_card(walker.object_id, "battlefield")
        before = authoritative_state_hash(session.state)
        proposal = project_combat_damage_assignment(EngineCombatDamageQuery(engine), "A")
        self.assertEqual([guard.ref, "B"], proposal.projected_options()[source.ref]["targets"])
        with self.assertRaisesRegex(CombatDamageAssignmentError, "lethal"):
            proposal.validate([{"source": source.ref, "target": "B", "amount": 5}])
        rows = proposal.validate([
            {"source": source.ref, "target": guard.ref, "amount": 2},
            {"source": source.ref, "target": "B", "amount": 3},
        ])
        self.assertEqual([2, 3], [row.amount for row in rows])
        self.assertEqual(walker.ref, engine.state.combat.attackers[source.object_id])
        self.assertEqual(before, authoritative_state_hash(session.state))
        engine.state.combat.blockers[source.object_id] = []
        guard.blocking = None
        clear = project_combat_damage_assignment(EngineCombatDamageQuery(engine), "A")
        self.assertEqual([("B", 5)], [(row.target, row.amount)
                                      for row in clear.automatic_assignments()])

    def test_duplicate_grants_and_final_blocker_departure(self):
        variant = "Trample over planeswalkers"
        ordinary = "Trample"
        session, source, guard, walker, _ = self.walker_combat(
            keywords=(variant, variant, ordinary, ordinary),
        )
        engine = session.engine
        engine.state.combat.blockers[source.object_id] = []
        guard.blocking = None

        def current():
            return project_combat_damage_assignment(EngineCombatDamageQuery(engine), "A")

        both = current()
        self.assertEqual([walker.ref, "B"], both.projected_options()[source.ref]["targets"])
        with self.assertRaisesRegex(CombatDamageAssignmentError, "loyalty"):
            both.validate([
                {"source": source.ref, "target": walker.ref, "amount": 3},
                {"source": source.ref, "target": "B", "amount": 2},
            ])
        with self.assertRaisesRegex(CombatDamageAssignmentError, "only once"):
            both.validate([
                {"source": source.ref, "target": walker.ref, "amount": 4},
                {"source": source.ref, "target": "B", "amount": 1},
                {"source": source.ref, "target": "B", "amount": 0},
            ])
        source.temporary_keywords = [variant, ordinary]
        self.assertEqual(both.proposal_id, current().proposal_id)
        source.temporary_keywords = [ordinary, ordinary]
        self.assertEqual([walker.ref], current().projected_options()[source.ref]["targets"])
        source.temporary_keywords = []
        self.assertEqual([], current().projected_options()[source.ref]["targets"])

    def test_double_strike_recomputes_walker_loyalty_after_blocker_leaves(self):
        session, source, guard, walker, _ = self.walker_combat(
            keywords=("Double strike", "Trample over planeswalkers"),
        )
        engine = session.engine
        engine._begin_combat_damage()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        first = session.act("pilot:A", {"a": "dmg", "assignments": [
            {"source": source.ref, "target": guard.ref, "amount": 2},
            {"source": source.ref, "target": walker.ref, "amount": 3},
        ]})
        self.assertTrue(first.ok, first.summary)
        self.assertEqual(1, engine.state.cards[walker.object_id].counters["loyalty"])
        for _ in range(12):
            if engine.state.combat.damage_step_index == 1:
                break
            pass_current(session)
        self.assertEqual(1, engine.state.combat.damage_step_index)
        second = session.act("pilot:A", {"a": "dmg", "assignments": [
            {"source": source.ref, "target": walker.ref, "amount": 1},
            {"source": source.ref, "target": "B", "amount": 4},
        ]})
        self.assertTrue(second.ok, second.summary)
        self.assertEqual(36, engine.state.players["B"].life)
        self.assert_replay(session, "walker-double", len(session.commands))

    def test_unblocked_walker_uses_current_loyalty_and_immutable_proposal(self):
        session, source, _, walker, _ = self.walker_combat(blocked=False)
        engine = session.engine
        query = EngineCombatDamageQuery(engine)
        before = project_combat_damage_assignment(query, "A")
        assignments = [
            {"source": source.ref, "target": walker.ref, "amount": 4},
            {"source": source.ref, "target": "B", "amount": 1},
        ]
        self.assertEqual([walker.ref, "B"], before.projected_options()[source.ref]["targets"])
        walker.counters["loyalty"] = 5
        after = project_combat_damage_assignment(query, "A")
        self.assertNotEqual(before.proposal_id, after.proposal_id)
        self.assertEqual([4, 1], [row.amount for row in before.validate(assignments)])
        with self.assertRaisesRegex(CombatDamageAssignmentError, "loyalty"):
            after.validate(assignments)
        self.assertEqual(5, after.validate([
            {"source": source.ref, "target": walker.ref, "amount": 5},
        ])[0].amount)

    def test_departed_defender_transfers_choice_but_not_walker_damage(self):
        session, source, _, walker, _ = self.walker_combat(blocked=False)
        engine = session.engine
        engine.state.turn_order = list("ABCD")
        engine.state.players["B"].in_game = False
        query = EngineCombatDamageQuery(engine)
        target = query.attack_recipient(source.object_id)
        self.assertFalse(target.legal)
        self.assertFalse(target.defender_active)
        self.assertEqual("B", target.defending_player)
        self.assertEqual("C", target.defending_choice_player)
        self.assertIsNone(target.loyalty)
        self.assertEqual(walker.ref, target.reference)
        proposal = project_combat_damage_assignment(query, "A")
        self.assertEqual([], proposal.projected_options()[source.ref]["targets"])

    def test_double_strike_loses_walker_without_retargeting_attack(self):
        session, source, _, walker, _ = self.walker_combat(
            blocked=False, keywords=("Double strike", "Trample over planeswalkers"),
        )
        engine = session.engine
        engine._begin_combat_damage()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        accepted = session.act("pilot:A", {"a": "dmg", "assignments": [
            {"source": source.ref, "target": walker.ref, "amount": 4},
            {"source": source.ref, "target": "B", "amount": 1},
        ]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(39, engine.state.players["B"].life)
        self.assertEqual("outside", engine.state.cards[walker.object_id].zone)
        for _ in range(12):
            if engine.state.combat.damage_step_index == 1:
                break
            pass_current(session)
        self.assertEqual(1, engine.state.combat.damage_step_index)
        self.assertEqual(walker.ref, engine.state.combat.attackers[source.object_id])
        self.assertEqual(34, engine.state.players["B"].life)
        self.assert_replay(session, "walker-removed-double", len(session.commands))


    def test_trample_to_attacked_permanent_never_spills_to_controller(self) -> None:
        for seed, kind in ((70219001, "planeswalker"), (70219002, "battle")):
            with self.subTest(kind=kind):
                session = self.session(seed, players=3)
                engine = session.engine
                attacker = self.creature(
                    engine,
                    "A",
                    f"{kind.title()} Trampler",
                    power=5,
                    toughness=5,
                    keywords=("Trample",),
                )
                blocker = self.creature(
                    engine,
                    "B",
                    f"{kind.title()} Blocker",
                    power=1,
                    toughness=2,
                )
                if kind == "planeswalker":
                    target_ref = engine.create_token(
                        "B",
                        name="Trample Target Walker",
                        characteristics={
                            "type_line": "Token Planeswalker — Test",
                            "loyalty": "5",
                        },
                    )[0]
                    counter = "loyalty"
                else:
                    target_ref = engine.create_token(
                        "C",
                        name="Trample Target Battle",
                        battle_protector="B",
                        characteristics={
                            "type_line": "Token Battle — Siege",
                            "defense": "5",
                        },
                    )[0]
                    counter = "defense"
                target = engine._resolve_object(
                    "A", target_ref, zones={"battlefield"}
                )
                attacker.attacking = target.ref
                blocker.blocking = attacker.object_id
                self.combat(
                    engine,
                    {attacker.object_id: target.ref},
                    {attacker.object_id: [blocker.object_id]},
                    target_context={
                        attacker.object_id: {
                            "target": target.ref,
                            "kind": kind,
                            "defending_player": "B",
                            "logical_object_id": target.logical_object_id,
                            **({"battle_controller": target.controller} if kind == "battle" else {}),
                        }
                    },
                )
                engine._begin_combat_damage()
                sources = self.damage_sources(
                    session.packet("pilot:A", full=True)
                )
                self.assertEqual(
                    {blocker.ref, target.ref},
                    set(sources[attacker.ref]["targets"]),
                )
                self.assertNotIn("B", sources[attacker.ref]["targets"])
                session.initial_checkpoint = checkpoint_envelope(session.state)

                before = authoritative_state_hash(session.state)
                rejected = session.act(
                    "pilot:A",
                    {
                        "a": "dmg",
                        "assignments": [
                            {
                                "source": attacker.ref,
                                "target": blocker.ref,
                                "amount": 2,
                            },
                            {
                                "source": attacker.ref,
                                "target": "B",
                                "amount": 3,
                            },
                        ],
                    },
                )
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))

                accepted = session.act(
                    "pilot:A",
                    {
                        "a": "dmg",
                        "assignments": [
                            {
                                "source": attacker.ref,
                                "target": blocker.ref,
                                "amount": 2,
                            },
                            {
                                "source": attacker.ref,
                                "target": target.ref,
                                "amount": 3,
                            },
                        ],
                    },
                )
                self.assertTrue(accepted.ok, accepted.summary)
                current_target = engine._resolve_object(
                    "A", target.ref, zones={"battlefield"}
                )
                self.assertEqual(
                    2,
                    current_target.counters[counter],
                    [event.to_dict() for event in engine.state.events[-5:]],
                )
                self.assertEqual(40, engine.state.players["B"].life)
                self.assert_replay(session, f"trample-{kind}", 1)

    def test_pilot_sees_deathtouch_default_and_fixed_sources_without_changing_state(self):
        game = self.session(70219033)
        engine = game.engine
        dealer = self.creature(engine, "A", "Dealer", power=5, toughness=5, keywords=("Trample", "Deathtouch"))
        extra = self.creature(engine, "A", "Extra", power=2, toughness=2)
        wall = self.creature(engine, "B", "Wall", power=1, toughness=4)
        dealer.attacking = extra.attacking = "B"
        wall.blocking = dealer.object_id
        self.combat(engine, {dealer.object_id: "B", extra.object_id: "B"}, {dealer.object_id: [wall.object_id]})
        engine._begin_combat_damage()
        before = authoritative_state_hash(game.state)
        packet = game.packet("pilot:A", full=True)
        field = packet["decision"]["legal_actions"][0]["form"]["fields"][0]
        self.assertEqual([extra.ref], field["combat"]["fixed_sources"])
        amounts = {(row["source"], row["target"]): row["amount"] for row in field["default"]}
        self.assertEqual({(dealer.ref, wall.ref): 1, (dealer.ref, "B"): 4, (extra.ref, "B"): 2}, amounts)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])

    def test_four_player_trample_task_is_seat_scoped_and_replays(self) -> None:
        session = self.session(70219003, players=4)
        engine = session.engine
        first = self.creature(
            engine,
            "A",
            "First Trampler",
            power=5,
            toughness=5,
            keywords=("Trample", "Trample"),
        )
        second = self.creature(
            engine,
            "A",
            "Second Trampler",
            power=4,
            toughness=4,
            keywords=("Trample",),
        )
        blocker_b = self.creature(
            engine, "B", "B Blocker", power=1, toughness=2
        )
        blocker_c = self.creature(
            engine, "C", "C Blocker", power=1, toughness=3
        )
        first.attacking = "B"
        second.attacking = "C"
        blocker_b.blocking = first.object_id
        blocker_c.blocking = second.object_id
        self.combat(
            engine,
            {first.object_id: "B", second.object_id: "C"},
            {
                first.object_id: [blocker_b.object_id],
                second.object_id: [blocker_c.object_id],
            },
        )
        engine._begin_combat_damage()

        packet_a = session.packet("pilot:A", full=True)
        self.assertEqual(
            {first.ref, second.ref},
            set(self.damage_sources(packet_a)),
        )
        for seat in ("B", "C", "D"):
            self.assertIsNone(session.packet(f"pilot:{seat}", full=True)["decision"])
        session.initial_checkpoint = checkpoint_envelope(session.state)
        accepted = session.act(
            "pilot:A",
            {
                "a": "dmg",
                "assignments": [
                    {"source": first.ref, "target": blocker_b.ref, "amount": 2},
                    {"source": first.ref, "target": "B", "amount": 3},
                    {"source": second.ref, "target": blocker_c.ref, "amount": 3},
                    {"source": second.ref, "target": "C", "amount": 1},
                ],
            },
        )

        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(37, engine.state.players["B"].life)
        self.assertEqual(39, engine.state.players["C"].life)
        self.assertEqual(40, engine.state.players["D"].life)
        self.assertEqual(
            ["A", "B", "C"],
            [
                event.actor
                for event in engine.state.events
                if event.code == "combat.damage.assigned"
            ],
        )
        self.assert_replay(session, "four-player-trample", 1)

    def test_trample_does_not_change_a_blockers_damage_recipient(self) -> None:
        session = self.session(70219005)
        engine = session.engine
        attacker = self.creature(
            engine, "A", "Ordinary Attacker", power=4, toughness=4
        )
        blocker = self.creature(
            engine,
            "B",
            "Trampling Blocker",
            power=3,
            toughness=3,
            keywords=("Trample",),
        )
        attacker.attacking = "B"
        blocker.blocking = attacker.object_id
        self.combat(
            engine,
            {attacker.object_id: "B"},
            {attacker.object_id: [blocker.object_id]},
        )

        proposal = project_combat_damage_assignment(
            EngineCombatDamageQuery(engine), "B"
        )

        self.assertEqual(
            {blocker.ref: {"power": 3, "targets": [attacker.ref]}},
            proposal.projected_options(),
        )
        self.assertEqual((), proposal.trample_sources)

    def test_reentered_attack_target_is_not_replaced_by_controller(self) -> None:
        session = self.session(70219006, players=3)
        engine = session.engine
        attacker = self.creature(
            engine,
            "A",
            "Stranded Trampler",
            power=5,
            toughness=5,
            keywords=("Trample",),
        )
        blocker = self.creature(
            engine, "B", "Remaining Blocker", power=1, toughness=2
        )
        target_ref = engine.create_token(
            "B",
            name="Departing Walker",
            characteristics={
                "type_line": "Token Planeswalker — Test",
                "loyalty": "5",
            },
        )[0]
        target = engine._resolve_object("A", target_ref, zones={"battlefield"})
        attacker.attacking = target.ref
        blocker.blocking = attacker.object_id
        self.combat(
            engine,
            {attacker.object_id: target.ref},
            {attacker.object_id: [blocker.object_id]},
            target_context={
                attacker.object_id: {
                    "target": target.ref,
                    "kind": "planeswalker",
                    "defending_player": "B",
                    "logical_object_id": target.logical_object_id,
                }
            },
        )
        engine.move_card(target.object_id, "graveyard")
        engine.move_card(target.object_id, "battlefield")

        proposal = project_combat_damage_assignment(
            EngineCombatDamageQuery(engine), "A"
        )

        self.assertEqual(
            {attacker.ref: {"power": 5, "targets": [blocker.ref]}},
            proposal.projected_options(),
        )
        self.assertEqual(
            5,
            proposal.validate(
                [
                    {
                        "source": attacker.ref,
                        "target": blocker.ref,
                        "amount": 5,
                    }
                ]
            )[0].amount,
        )
        with self.assertRaisesRegex(
            CombatDamageAssignmentError,
            "illegal combat-damage target",
        ):
            proposal.validate(
                [
                    {
                        "source": attacker.ref,
                        "target": blocker.ref,
                        "amount": 2,
                    },
                    {"source": attacker.ref, "target": "B", "amount": 3},
                ]
            )

    def test_double_strike_trample_recomputes_after_blocker_leaves(self) -> None:
        session = self.session(70219004)
        engine = session.engine
        attacker = self.creature(
            engine,
            "A",
            "Double Trampler",
            power=4,
            toughness=4,
            keywords=("Double strike", "Trample"),
        )
        blocker = self.creature(
            engine, "B", "First Step Blocker", power=0, toughness=2
        )
        attacker.attacking = "B"
        blocker.blocking = attacker.object_id
        self.combat(
            engine,
            {attacker.object_id: "B"},
            {attacker.object_id: [blocker.object_id]},
        )
        engine._begin_combat_damage()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        accepted = session.act(
            "pilot:A",
            {
                "a": "dmg",
                "assignments": [
                    {"source": attacker.ref, "target": blocker.ref, "amount": 2},
                    {"source": attacker.ref, "target": "B", "amount": 2},
                ],
            },
        )

        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(
            "outside",
            engine.state.cards[blocker.object_id].zone,
        )
        passed_by: list[str] = []
        for _attempt in range(8):
            if engine.state.combat.damage_step_index == 1:
                break
            passed_by.append(pass_current(session))
        self.assertEqual(34, engine.state.players["B"].life)
        self.assertEqual(
            1,
            engine.state.combat.damage_step_index,
            passed_by,
        )
        self.assert_replay(
            session,
            "double-strike-trample",
            len(session.commands),
        )


if __name__ == "__main__":
    unittest.main()

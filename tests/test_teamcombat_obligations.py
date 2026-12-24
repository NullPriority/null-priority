"""Exercise the declaration boundary against actual battlefield objects."""
from __future__ import annotations

from dataclasses import replace
import unittest

from common import keep_all, load_assets, make_session
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.block_declaration import validate_block_assignments
from quorune.rules.team_combat import TeamCombat
from native_database_fixture import native_database_teardown


class TeamCombatObligations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def setUp(self):
        self.session = make_session(self.db, self.mishra, self.zimone, seed=80510)
        keep_all(self.session)
        self.engine = self.session.engine
        self.engine.permissions.invalidate_current()
        self.state = self.engine.state
        self.state.pending_decision = None
        self.state.priority_player = None
        self.state.priority_passes = []
        self.state.active_player = "A"
        self.ordinary = self.state.config
        self.state.config = replace(
            self.ordinary,
            format_name="two_headed_giant",
            giant_teams={"A": "red", "B": "red", "C": "blue", "D": "blue"},
        )

    def creature(self, seat):
        ref, = self.engine.create_token(
            seat, name="Guard", temporary_keywords=["Haste"],
            characteristics={"type_line": "Creature", "power": "2", "toughness": "2"},
        )
        return self.engine._resolve_object(seat, ref, zones={"battlefield"})

    def test_idle_partner_and_rotating_active_player(self):
        for active, attacking, defending in (
            ("A", ("A", "B"), ("C", "D")),
            ("B", ("A", "B"), ("C", "D")),
            ("C", ("C", "D"), ("A", "B")),
            ("D", ("C", "D"), ("A", "B")),
        ):
            self.state.active_player = active
            combat = TeamCombat.read(self.engine)
            self.assertEqual(combat.attacking, attacking)
            self.assertEqual(combat.defending, defending)
            for seat in attacking:
                with self.assertRaises(GameRuleError):
                    validate_block_assignments(self.engine, seat, {})
            for seat in defending:
                self.assertEqual(combat.defense(seat), defending)

    def test_stale_or_incomplete_team_metadata_fails_closed(self):
        self.state.config = replace(
            self.state.config, giant_teams={"A": "red", "B": "red", "C": "blue"}
        )
        with self.assertRaisesRegex(GameRuleError, "team assignment"):
            validate_block_assignments(self.engine, "C", {})

    def attack(self, attacker, recipient, *, kind="player"):
        target = recipient if kind == "player" else f"target-{attacker.ref}"
        self.state.combat.attackers[attacker.object_id] = target
        attacker.attacking = target
        context = {"target": target, "kind": kind, "defending_player": recipient}
        if kind != "player":
            context["logical_object_id"] = f"former-{attacker.object_id}"
        self.state.combat.attack_target_context[attacker.object_id] = context

    def test_partner_defense_uses_sealed_recipient_but_cannot_bypass_solver(self):
        attacker = self.creature("A")
        blocker = self.creature("D")
        for kind in ("player", "planeswalker", "battle"):
            with self.subTest(kind=kind):
                self.attack(attacker, "C", kind=kind)
                before = authoritative_state_hash(self.state)
                chosen, canonical = validate_block_assignments(
                    self.engine, "D", {blocker.ref: attacker.ref}
                )
                self.assertEqual(chosen, [(blocker, attacker)])
                self.assertEqual(canonical, {blocker.ref: attacker.ref})
                # The same side predicate now drives both submission and solver.
                problem = self.engine._block_declaration_problem("D")
                self.engine._validate_declaration_requirements(problem, canonical)
                self.assertIn(attacker.ref, problem.domains[blocker.ref])
                with self.assertRaises(GameRuleError):
                    self.engine._validate_declaration_requirements(problem, {blocker.ref: "unknown"})
                self.assertEqual(before, authoritative_state_hash(self.state))

    def test_attack_on_ally_and_uncontrolled_blocker_rejected_atomically(self):
        attacker = self.creature("A")
        ally = self.creature("B")
        guard = self.creature("C")
        self.attack(attacker, "B")
        before = authoritative_state_hash(self.state)
        for actor, blocker in (("B", ally), ("C", guard)):
            with self.assertRaises(GameRuleError):
                validate_block_assignments(self.engine, actor, {blocker.ref: attacker.ref})
            self.assertEqual(before, authoritative_state_hash(self.state))
        self.attack(attacker, "C")
        before = authoritative_state_hash(self.state)
        with self.assertRaises(GameRuleError):
            validate_block_assignments(self.engine, "C", {ally.ref: attacker.ref})
        self.assertEqual(before, authoritative_state_hash(self.state))

    def test_ordinary_defenders_remain_separate_and_reversed_input_is_stable(self):
        self.state.config = self.ordinary
        first, second = self.creature("A"), self.creature("A")
        left, right = self.creature("C"), self.creature("C")
        self.attack(first, "C")
        self.attack(second, "D", kind="battle")
        raw = {left.ref: first.ref, right.ref: second.ref}
        before = authoritative_state_hash(self.state)
        with self.assertRaises(GameRuleError):
            validate_block_assignments(self.engine, "C", raw)
        self.assertEqual(before, authoritative_state_hash(self.state))
        self.attack(second, "C", kind="battle")
        before = authoritative_state_hash(self.state)
        forward = validate_block_assignments(self.engine, "C", raw)
        reverse = validate_block_assignments(self.engine, "C", dict(reversed(raw.items())))
        self.assertEqual(forward, reverse)
        self.assertEqual(forward[1], raw)
        self.assertEqual(before, authoritative_state_hash(self.state))

    def test_second_attacking_controller_and_sealed_target_mismatch(self):
        attacker = self.creature("B")
        blocker = self.creature("C")
        self.attack(attacker, "D")
        raw = {blocker.ref: attacker.ref}
        self.assertEqual(validate_block_assignments(self.engine, "C", raw)[1], raw)
        context = self.state.combat.attack_target_context[attacker.object_id]
        for field in ("target", "defending_player"):
            context[field] = "C"
            before = authoritative_state_hash(self.state)
            with self.assertRaises(GameRuleError):
                validate_block_assignments(self.engine, "C", raw)
            self.assertEqual(before, authoritative_state_hash(self.state))
            context[field] = "D"
        attacker.phased_out = True
        with self.assertRaises(GameRuleError):
            validate_block_assignments(self.engine, "C", raw)

    def test_shared_edges_do_not_increase_capacity_or_waive_tap_requirement(self):
        first, second = self.creature("A"), self.creature("B")
        self.attack(first, "C")
        self.attack(second, "D")
        guard = self.creature("D")
        before = authoritative_state_hash(self.state)
        with self.assertRaisesRegex(GameRuleError, "at most 1"):
            validate_block_assignments(self.engine, "D", {guard.ref: [first.ref, second.ref]})
        self.assertEqual(before, authoritative_state_hash(self.state))
        guard.tapped = True
        with self.assertRaisesRegex(GameRuleError, "cannot block"):
            validate_block_assignments(self.engine, "D", {guard.ref: first.ref})

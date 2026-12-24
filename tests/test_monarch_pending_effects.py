"""CR 726.5 continuous restrictions must track the current monarch."""

import unittest

import test_monarch_rules as fixtures
from quorune.model import CombatState, GameState
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash


class MonarchPresenceTests(unittest.TestCase):
    setUpClass = classmethod(fixtures.MonarchRuleTests.setUpClass.__func__)
    tearDownClass = classmethod(fixtures.MonarchRuleTests.tearDownClass.__func__)
    session = fixtures.MonarchRuleTests.session
    creature = staticmethod(fixtures.MonarchRuleTests.creature)
    static_source = staticmethod(fixtures.MonarchRuleTests.static_source)

    def test_same_evasion_effect_waits_for_a_monarch_and_tracks_transfers(self):
        session = self.session(726510, players=3)
        engine = session.engine
        attacker = self.creature(
            engine, "A", "Evasion",
            oracle_text="This creature can't be blocked by creatures the monarch controls.",
        )
        blocker = self.creature(engine, "B", "Blocker")
        engine.state.phase_index = 6
        engine.state.phase = "combat"
        engine.state.step = "declare_blockers"
        engine.state.combat = CombatState(
            attackers={attacker.object_id: "B"}, attackers_declared=True, defending_players=["B", "C"],
        )
        attacker.attacking = "B"
        for monarch, can_block in ((None, True), ("C", True), ("B", False), ("A", True), ("B", False)):
            with self.subTest(monarch=monarch):
                if monarch is not None:
                    engine.become_monarch(monarch, reason="Evasion condition")
                self.assertEqual(monarch, engine.state.monarch)
                before = authoritative_state_hash(engine.state)
                self.assertEqual(can_block, engine._can_block(attacker, blocker)[0])
                restored = GameState.from_dict(engine.state.to_dict())
                self.assertEqual(monarch, restored.monarch)
                for seat in "ABC":
                    game = StateProjector(self.db, restored)._snapshot("pilot:" + seat)["game"]
                    self.assertEqual(monarch, game.get("monarch"))
                self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_only_the_current_monarch_gets_the_conditional_defense(self):
        engine = self.session(726511, players=3).engine
        small = self.creature(engine, "A", "At limit", power="2")
        large = self.creature(engine, "A", "Above limit", power="3")
        for seat in "BC":
            self.static_source(engine, seat, "As long as you're the monarch, creatures with power 2 or less can't attack you.")
        for monarch, expected in ((None, ("B", "C")), ("B", ("C",)), ("C", ("B",)), ("A", ("B", "C"))):
            with self.subTest(monarch=monarch):
                if monarch is not None:
                    engine.become_monarch(monarch, reason="Defense condition")
                before = authoritative_state_hash(engine.state)
                domains = engine._attack_declaration_problem("A").domains
                self.assertEqual(expected, domains[small.ref])
                self.assertEqual(("B", "C"), domains[large.ref])
                self.assertEqual(before, authoritative_state_hash(engine.state))

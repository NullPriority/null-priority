from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from quorune.errors import GameRuleError
from quorune.rules.influence import ChoiceKind, InfluenceChoice, eligible_choosers
from quorune.rules.influence_snapshot import (
    EffectCause, EffectOrigin, InfluenceError, InfluenceSnapshot, influence_snapshot,
)
from quorune.trigger_targeting import _observe_mandatory_position


class LocationTests(TestCase):
    ring = InfluenceSnapshot(tuple("ABCDE"), (1,) * 5, planechase=True)

    def test_planar_origin_requires_identity(self):
        frame = NS(controller="A", context={"currently_resolving": True},
                   source_object_id=None, card_object_id=None)
        state = NS(stack=[frame])
        for source, expected in ((None, False), ("plane", True)):
            frame.source_object_id = source
            cause = EffectCause.read(state, "C", "command", ("plane",), source)
            self.assertEqual("A", cause.controller)
            self.assertEqual(expected, "C" in self.ring.scope(cause.controller, cause.origin))
        melee = InfluenceSnapshot(self.ring.seats, self.ring.radii, True, True)
        self.assertNotIn("C", melee.scope("A", EffectOrigin.PLANAR))
        self.assertEqual(("C", "A"), melee.participants("A", ("C", "A"), EffectOrigin.RESTART))

    def test_frozen_membership(self):
        state = NS(influence_snapshot=self.ring, active_seats=lambda: tuple("ACDE"))
        self.assertFalse(influence_snapshot(state).reaches("A", "C"))
        state.influence_snapshot = InfluenceSnapshot(state.active_seats(), (1,) * 4)
        self.assertTrue(influence_snapshot(state).reaches("A", "C"))
        state.active_seats = lambda: tuple("ABCDE")
        with self.assertRaises(InfluenceError):
            influence_snapshot(state)

    def test_delegated_choice(self):
        self.assertEqual(("C",), eligible_choosers(self.ring, "A", ("D", "C")))
        self.assertTrue(InfluenceChoice("A", "C", ChoiceKind.OPTION).authorize(self.ring, "boost A"))
        self.assertFalse(InfluenceChoice("A", "C", ChoiceKind.PLAYER).authorize(self.ring, "A"))
        target = InfluenceChoice("A", "C", ChoiceKind.TARGET_OBJECT)
        card = NS(controller="C", battle_protector="B", types=("battle",))
        self.assertTrue(target.authorize(self.ring, card))
        card.types = "nonbattle"
        self.assertFalse(target.authorize(self.ring, card))

    def test_invalid_loop_witness(self):
        trace = Mock()
        trace.observe_trace.return_value = trace, NS(draw=True)
        state = NS(mandatory_linked_loop=trace, turn_order=self.ring.seats,
                   active_player="A", influence_snapshot=self.ring)
        roster = NS(active=self.ring.seats, ranges=())
        with patch("quorune.state_based_execution.OutcomeRoster.current", return_value=roster), \
                patch("quorune.state_based_execution.commit_effect_outcomes") as commit:
            with self.assertRaises(GameRuleError):
                _observe_mandatory_position(NS(state=state), (), 1, family="loop",
                                            reason="repeat", controllers=lambda: "AB")
            commit.assert_not_called()
            self.assertIs(trace, state.mandatory_linked_loop)

    def test_attack_rows(self):
        from tests.test_repair274_integrated_result import ResultIntegrationTests
        from quorune.rules.next_turn_attack_restrictions import attack_declaration_targets

        game = ResultIntegrationTests().engine(True)
        walkers = ({"id": s.lower(), "controller": s} for s in ("B", "D"))
        battles = [{"id": "near", "controller": "F", "protector": "F"},
                   {"id": "far", "controller": "D", "protector": "D"}]
        self.assertEqual(["B", "F", "b", "near"],
                         attack_declaration_targets(game, "A", walkers, battles))

    def test_activation_grantor(self):
        from quorune.rules.activation.query import activation_actor_allowed, GRANTOR_REDIRECTION_CAPABILITY

        program = NS(capability_dependencies=(GRANTOR_REDIRECTION_CAPABILITY,))
        host = NS(state=NS(influence_snapshot=self.ring), semantics={"grant": program},
                  _semantic_key_for_ability=lambda *_: "grant",
                  semantic_program_is_current_trusted=Mock(return_value=True))
        ability = NS(zones=("battlefield",), activation_grantor="A")
        source = NS(zone="battlefield", phased_out=False, controller="C")
        self.assertFalse(activation_actor_allowed(host, "A", source, ability))
        host.semantic_program_is_current_trusted.assert_not_called()
        source.controller = "B"
        self.assertTrue(activation_actor_allowed(host, "A", source, ability))
        host.semantic_program_is_current_trusted.return_value = False
        self.assertFalse(activation_actor_allowed(host, "A", source, ability))

    def test_target_proposal_and_resolution(self):
        from tests.test_repair274_integrated_result import ResultIntegrationTests
        from quorune.targets import TargetGroup

        game = ResultIntegrationTests().engine(True)
        group = TargetGroup(zones=("player",), categories=("player",))
        self.assertEqual(["A", "B", "F"],
                         [r["ref"] for r in game._target_candidate_rows("A", group)])
        for seat, expected in (("B", {"B"}), ("C", set())):
            one = TargetGroup(zones=("player",), categories=("player",), controller_seat=seat)
            result = game._resolution_target_candidates("A", NS(groups=(one,)), None, None)
            self.assertEqual(expected, result[one.group_id])

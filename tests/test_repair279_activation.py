from types import SimpleNamespace as NS
from unittest import TestCase

from quorune.abilities import _ability_zones
from quorune.activation_usage import ActivationLimit
from quorune.errors import GameRuleError
from quorune.rules.activation.commit import _activation_payment_context
from quorune.rules.activation.model import ActivationProposalRequest, ActivationProposalError
from quorune.rules.activation.payment_commit import _record_usage, commit_activation_payments
from quorune.rules.activation.proposal import _bind_activation_role, _check_bound_choices, unique_activation_instance
from quorune.rules.casting.proposal import AnnouncementRole


class ActivationRepair(TestCase):
    def test_repair279_activation_ActivationRepair_origins(self):
        def zones(line):
            return _ability_zones(line="{1}: " + line, cost_text="{1}", keyword_prefix=None,
                                  keywords=(), discard_source=False)

        movement = "At the beginning of the next end step, return this card from your graveyard to your hand."
        self.assertEqual(zones(movement + " Activate only from your hand or your graveyard."), ("graveyard",))
        with self.assertRaises(ValueError):
            zones(movement + " This ability does not function in your graveyard.")
        self.assertEqual(zones("This ability functions only outside the game."), ("outside_game",))
        self.assertNotIn("pregame", zones("This ability does not function before the game begins."))

    def test_repair279_activation_ActivationRepair_grant(self):
        from copy import deepcopy

        host = NS(state=NS(turn_sequence=4))
        source = NS(zone="battlefield", logical_object_id="I", annotations={})
        ability = NS(ability_id="grant:A", activation_limit=ActivationLimit.ONCE_PER_TURN, boast=False)
        _record_usage(host, source, ability, 1, "I")
        restored = deepcopy(source)
        with self.assertRaises(GameRuleError):
            commit_activation_payments(host, NS(seat="A"), restored, ability, {}, None)
        with self.assertRaises(ActivationProposalError):
            unique_activation_instance([ability, ability], ability.ability_id)
        other = NS(ability_id="grant:B", activation_limit=ability.activation_limit)
        self.assertIs(unique_activation_instance([ability, other], other.ability_id), other)
        _record_usage(host, restored, other, 1, "I")
        host.state.turn_sequence += 1
        _record_usage(host, restored, ability, 1, "I")
        fresh = NS(logical_object_id="J", annotations={})
        _record_usage(host, fresh, ability, 1, "I")
        self.assertEqual(fresh.annotations, {})

    def test_repair279_activation_ActivationRepair_roles(self):
        source = NS(ref="C1", logical_object_id="I")
        request = ActivationProposalRequest("A", "C1", ("battlefield",), "grant:A")
        active = ("A", "B", "C")
        role = AnnouncementRole.begin(request, source, "check", active[1:],
                                      (("targets", False), ("targets", True)))
        role = role.answer("A", role.cursor, active, "opponent", "C")
        with self.assertRaises(ValueError):
            role.answer("C", role.cursor, active, "targets", ["B"])
        role = role.answer("A", role.cursor, active, "targets", ["B"])
        role = role.answer("C", role.cursor, active, "targets", ["A"])
        host = NS(active_seats=active, pending_announcement=lambda *_: (role, "check"))
        bound, live = _bind_activation_role(host, request, source)
        self.assertEqual(bound.response()["targets"], ["B", "A"])
        self.assertEqual(request.response(), {})
        _check_bound_choices(host, source, request, bound, role=live)
        host.active_seats = active[:2]
        with self.assertRaises(ActivationProposalError):
            _check_bound_choices(host, source, request, bound, role=live)

    def test_price_history(self):
        facts = {"mana_value": 4, "types": ["Artifact"]}
        host = NS(state=NS(cards={"o": NS(ref="C1")}), _target_snapshot=lambda _: facts)
        history = _activation_payment_context(host, ["o"], None)
        facts["mana_value"] = 0
        facts["types"].clear()
        self.assertEqual(history["cost_object_snapshots"], [{"mana_value": 4, "types": ["Artifact"]}])
        self.assertEqual(history["cost_mana_value_plus_one"], 5)

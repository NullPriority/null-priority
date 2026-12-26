import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from quorune.rules import activated_companion as companion
from quorune.rules.activation.commit import _recheck_waterbend
from quorune.rules.activation.model import ActivationProposalRequest, ActivationProposalError
from quorune.rules.activation.proposal import _check_bound_choices
from quorune.rules.casting.proposal import AnnouncementRole, bind_announcement
from quorune.rules.creature_ability_activation import (
    CreatureAbilityActivation, publish_creature_ability_activation,
)
from quorune.waterbend import FixedWaterbendCost


class ActivationRepairs(unittest.TestCase):
    def test_substitution_rechecks_net_and_incarnation(self):
        source = NS(zone="battlefield")
        ability = NS(ability_id="bend", tap_source=False, waterbend=FixedWaterbendCost(2))
        host = NS(_effective_card_data=lambda _: {}, _cost_is_affordable=lambda _, cost, **kw: cost["GENERIC"] <= 1)
        card = NS(object_id="one", ref="p1", logical_object_id="old")
        receipt = {"schema_version": 1, "objects": [vars(card).copy()], "cost": ability.waterbend.to_dict()}
        def check(amount):
            return _recheck_waterbend(host, "A", source, ability, {"GENERIC": amount}, receipt)
        with patch("quorune.rules.waterbend_payments.waterbend_candidates", return_value=[card]):
            self.assertEqual({"GENERIC": 1}, check(2))
            with self.assertRaises(ValueError):
                check(3)
            with self.assertRaises(ValueError):
                check(0)
            card.logical_object_id = "new"
            with self.assertRaises(ValueError):
                check(2)

    def test_joint_target_seat_and_departure(self):
        source = NS(ref="p1", logical_object_id="one")
        request = ActivationProposalRequest("B", "p1", ("battlefield",), "tap")
        seats = ("A", "B", "C", "D")
        role = AnnouncementRole.begin(request, source, "one", ("A", "C"), (("targets", False), ("targets", True)))
        role = role.answer("B", role.cursor, seats, "opponent", "C")
        self.assertIsNone(role.prompt("C"))
        with self.assertRaises(ValueError):
            role.answer("C", role.cursor, seats, "targets", ["A"])
        role = role.answer("B", role.cursor, seats, "targets", ["A"])
        with self.assertRaises(ValueError):
            role.answer("A", role.cursor, seats, "targets", ["B"])
        role = role.answer("C", role.cursor, seats, "targets", ["D"])
        host = NS(active_seats=seats, pending_announcement=lambda *_: (role, "one"))
        bound = bind_announcement(host, request, source, ActivationProposalError)
        self.assertEqual(["A", "D"], bound.response()["targets"])
        _check_bound_choices(host, source, request, bound)
        host.active_seats = ("A", "B", "D")
        with self.assertRaises(ActivationProposalError):
            _check_bound_choices(host, source, request, bound)
        host.pending_announcement = None
        with self.assertRaises(ActivationProposalError):
            _check_bound_choices(host, source, request, bound)

    def test_companion_clause_and_duplicate_registration(self):
        line = "Companion — Each permanent card in your starting deck has an activated ability."
        self.assertEqual(companion.TEMPLATE, companion.companion_template(line))
        self.assertIsNone(companion.companion_template(line + " Except lands."))
        player = NS(stats={companion.ROLE_FIELD: {"used": True}})
        with patch.object(companion, "_validated_role", return_value=(None, None, None)):
            with self.assertRaisesRegex(ValueError, "already registered"):
                companion.register_companion(None, None, None, player, (), {})

    def test_boast_only_creature_observers(self):
        from quorune.boast import keyword_activation_restrictions

        limit, conditions, marker = keyword_activation_restrictions("boast", "", ())
        ability = NS(boast=marker, activation_limit=limit, activation_conditions=conditions,
                     mana_ability=False, zones=("battlefield",))
        host = Mock()
        occurrence = CreatureAbilityActivation("B", "p1", "old", observes_controlled_artifact=True)
        publish_creature_ability_activation(host, occurrence, ability=ability)
        creature, artifact = host._dispatch_semantic_event.call_args_list
        self.assertIs(True, creature.args[1]["boast"])
        self.assertNotIn("boast", artifact.args[1])
        ability.boast = False
        host.reset_mock()
        publish_creature_ability_activation(host, occurrence, ability=ability)
        for call in host._dispatch_semantic_event.call_args_list:
            self.assertNotIn("boast", call.args[1])

    def test_grant_and_allocation_frozen(self):
        from dataclasses import replace
        from quorune.rules.activation.proposal import _BoundActivation, validate_activation_announcement

        source = NS(logical_object_id="one")
        request = ActivationProposalRequest("B", "p1", ("battlefield",), "tap")
        grant = NS(ability_id="tap", activation_grantor="A", energy_payment=0)
        plan = _BoundActivation(
            seat="B", source_ref="p1", source_object_id="card", source_zone="battlefield",
            ability_id="tap", semantic_key=None, mana_ability=False, requirements={"GENERIC": 2},
            request=request, delegated=None, selected=grant, incarnation="one",
        )
        raw = {"allocation": [1, 2]}
        plan = replace(plan, seal=plan.announcement_hash(raw))
        validate_activation_announcement(plan, source, raw, host=NS(), original=grant)
        for changed, submission, original in (
            (plan, raw, NS(ability_id="tap", activation_grantor="C", energy_payment=0)),
            (plan, {"allocation": [2, 1]}, grant),
            (replace(plan, requirements={"GENERIC": 1}), raw, grant),
        ):
            with self.assertRaises(ActivationProposalError):
                validate_activation_announcement(changed, source, submission, host=NS(), original=original)
        receipt = plan.to_dict()
        receipt["requirements"]["GENERIC"] = 0
        self.assertEqual(2, plan.to_dict()["requirements"]["GENERIC"])
        self.assertNotIn("request", receipt)


import forecast_fixture as fixtures


class ForecastAnnouncement(fixtures.ForecastFixture, unittest.TestCase):
    def test_reveal_precedes_payment(self):
        from quorune.rules.activation import payment_commit
        from quorune.forecast_model import FORECAST_REVEAL_FIELD

        s = self.session(702057275)
        source = self.add(s.engine, "Spirit en-Dal", zone="hand")
        hidden = self.add(s.engine, "Regrowth", zone="hand")
        body = self.add(s.engine, "Grizzly Bears")
        lands = [self.add(s.engine, name) for name in ("Wastes", "Plains")]
        self.assert_closed(s, source)
        self.prepare_forecast(s)
        for land in lands:
            self.tap_for_mana(s, land)
        pay = payment_commit.commit_activation_payments
        observed = []

        def inspect(host, proposal, card, ability, *args):
            if ability.forecast:
                observed.append(card.ref)
                self.assertIn(FORECAST_REVEAL_FIELD, card.annotations)
                self.assertEqual(set("ABCD"), set(card.revealed_to) | {"A"})
                self.assertFalse(set("BCD") & set(host.state.cards[hidden.object_id].revealed_to))
            return pay(host, proposal, card, ability, *args)

        with patch.object(payment_commit, "commit_activation_payments", inspect):
            self.activate_forecast(s, source, [body.ref])
        self.assertIn(source.ref, observed)
        self.settle(s)
        self.private(s)
        self.replay(s, load=True)

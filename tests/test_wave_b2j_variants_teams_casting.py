"""Wave B2j tests for VariantSpec/Grand Melee, Team Permissions, OpeningOrder, and Casting Spells."""

from copy import deepcopy
from types import SimpleNamespace as NS
import unittest

from quorune.model import DecisionGroup, GameConfig, GameState, PlayerState, StackItem
from quorune.opening_hand_model import OpeningOrder
from quorune.permissions import CapabilityManager, PermissionDenied, current_turn_controller
from quorune.rules.casting.commit import _PlacedSpell, _StackPayment, _validate_cast_targets
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import AnnouncementRole
from quorune.rules.variant_spec import Attack, MeleeTurns, TurnRoster, Variant, VariantSpec
from quorune.team import TeamLedger


class WaveB2jVariantSpecTests(unittest.TestCase):
    def test_grand_melee_defaults_and_rejections(self):
        seats = tuple("ABCDEFGH")
        spec = VariantSpec.resolve(Variant.GRAND_MELEE, seats)
        self.assertEqual((spec.attack, spec.radius, spec.deploy, spec.teams), (Attack.LEFT, 1, False, ()))
        # Attack multiple, deploy, wrong radius, teams, or radii all rejected (CR 807.2c).
        for kwargs in (
            dict(attack=Attack.MULTIPLE),
            dict(attack=Attack.RIGHT),
            dict(radius=2),
            dict(radius=None),
            dict(deploy=True),
            dict(teams=tuple("AAAABBBB")),
            dict(radii=(1,) * 8),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                VariantSpec.resolve(Variant.GRAND_MELEE, seats, **kwargs)

    def test_randomized_seating_deterministic_and_melee_turns_extra_and_depart(self):
        seats = tuple("ABCDEFGH")
        r1 = VariantSpec.randomized(Variant.GRAND_MELEE, seats, starter="A", seed=99)
        r2 = VariantSpec.randomized(Variant.GRAND_MELEE, seats, starter="A", seed=99)
        self.assertEqual(r1, r2)
        self.assertEqual(set(r1.seats), set(seats))

        roster = TurnRoster(r1, r1.seats)
        turns = MeleeTurns.open(roster, r1.seats[0])
        self.assertEqual(len(turns.holders), 2)
        # Granting an extra turn to a waiting holder stays valid and preserves canonical snapshot.
        waiting = next(s for s in r1.seats if s not in turns.holders)
        after_extra = turns.grant_extra(waiting)
        self.assertIsNotNone(after_extra.marker_plan())
        # Departing a seat recomputes canonical snapshot cleanly.
        after_depart = turns.depart((waiting,))
        self.assertNotIn(waiting, after_depart.live)
        self.assertIsNotNone(after_depart.marker_plan())
        # Tampered snapshot is rejected.
        from dataclasses import replace
        with self.assertRaises(ValueError):
            replace(turns, live=turns.live[:-1]).marker_plan()


def _make_state(game_id: str, seats: str, *, started: bool = True):
    players = {s: PlayerState(s, s, life=30) for s in seats}
    return GameState(
        game_id=game_id,
        config=GameConfig(),
        players=players,
        cards={},
        deck_names={s: "d" for s in seats},
        commander_oracle_ids={s: [] for s in seats},
        turn_order=list(seats),
        current_turn=NS(player=seats[0]) if started else None,
        last_normal_turn_player=seats[0],
        active_player=seats[0],
        priority_player=seats[0],
        started=started,
    )


class WaveB2jTeamPermissionsTests(unittest.TestCase):
    def _team_state(self):
        state = _make_state("g1", "ABCD", started=True)
        state.config.format_name = "two_headed_giant"
        state.config.giant_teams = {"A": "T1", "B": "T1", "C": "T2", "D": "T2"}
        state.config.giant_order = (("A", "B"), ("C", "D"))
        return state

    def test_delegated_concession_stays_with_owner_principal(self):
        state = self._team_state()
        state.players["A"].stats["turn_controlled_by"] = "C"
        mgr = CapabilityManager(state)
        payload = {
            seat: {"legal": {"actions": [
                {"action": "pass"},
                {"action": "concede"},
            ]}}
            for seat in ("A", "B")
        }
        decision = mgr.issue(
            kind="priority", role="pilot", actors=["A"],
            allowed_actions=["pass", "concede"], payload_by_actor=payload,
        )
        caps = [c for c in state.capabilities.values() if c.decision_id == decision.decision_id]
        by_principal = {c.principal: c.allowed_actions for c in caps}
        # Controller C gets pass only; owner A retains concede exclusively.
        self.assertEqual(by_principal["pilot:C"], ["pass"])
        self.assertEqual(by_principal["pilot:A"], ["concede"])

    def test_team_priority_completion_semantics(self):
        state = _make_state("g2", "AB", started=True)
        mgr = CapabilityManager(state)
        decision = DecisionGroup(
            decision_id="D1", kind="priority", role="pilot", actors=["A", "B"],
            allowed_actions=["pass", "cast"], payload_by_actor={}, simultaneous=False,
        )
        state.pending_decision = decision
        # Neither answered -> incomplete.
        self.assertFalse(mgr.decision_complete())
        # One passes -> still waiting for teammate (CR 805.5b).
        decision.responses["A"] = {"action": "pass"}
        self.assertFalse(mgr.decision_complete())
        # Both pass -> complete.
        decision.responses["B"] = {"action": "pass"}
        self.assertTrue(mgr.decision_complete())
        # Any non-pass answer completes immediately (CR 805.5a).
        decision.responses.clear()
        decision.responses["A"] = {"action": "cast"}
        self.assertTrue(mgr.decision_complete())

    def test_conflicting_turn_control_representations_rejected(self):
        from quorune.compensated_turn_control import ACTIVE_GRANTS
        state = self._team_state()
        state.players["A"].stats["turn_controlled_by"] = "C"
        state.players["A"].stats[ACTIVE_GRANTS] = []
        with self.assertRaises(ValueError):
            current_turn_controller(state, "A")


class WaveB2jOpeningOrderTests(unittest.TestCase):
    def test_validate_round_rejects_mismatched_round_actor_and_started_state(self):
        state = _make_state("g3", "AB", started=False)
        for s in "AB":
            state.players[s].kept_hand = False
            state.players[s].mulligan_status = "pending"
        state.mulligan_round = 1
        order = OpeningOrder.read(state)
        data = {"round": 1, "actors": ["A", "B"], "mulliganers": [], "index": 0}
        order.validate_round(state, data, ["A"], "A")
        # Wrong round, wrong seat, started game all rejected.
        from quorune.errors import GameRuleError
        with self.assertRaises(GameRuleError):
            order.validate_round(state, {**data, "round": 2}, ["A"], "A")
        with self.assertRaises(GameRuleError):
            order.validate_round(state, data, ["B"], "B")
        state.started = True
        with self.assertRaises(GameRuleError):
            order.validate_round(state, data, ["A"], "A")


class WaveB2jCastingAnnouncementAndPaymentTests(unittest.TestCase):
    def test_announcement_role_joint_order_and_departure_checks(self):
        req = CastProposalRequest(actor="A", card_ref="c1", zones=("hand",))
        source = NS(ref="c1", logical_object_id="c1@0")
        role = AnnouncementRole.begin(
            req, source, "cp1", ("B", "C"),
            (("modes", False), ("modes", True), ("targets", False), ("targets", True)),
        )
        # Multiple eligible opponents -> controller selects opponent first (CR 601.7a).
        self.assertEqual(role.prompt("A", active=("A", "B", "C")), ("opponent", ("B", "C")))
        self.assertIsNone(role.prompt("B", active=("A", "B", "C")))
        role = role.answer("A", role.cursor, ("A", "B", "C"), "opponent", "C")
        # Joint choice: controller goes before opponent for modes, then targets (CR 601.7b).
        role = role.answer("A", role.cursor, ("A", "B", "C"), "modes", ["m1"])
        role = role.answer("C", role.cursor, ("A", "B", "C"), "modes", ["m2"])
        role = role.answer("A", role.cursor, ("A", "B", "C"), "targets", ["t1"])
        role = role.answer("C", role.cursor, ("A", "B", "C"), "targets", ["t2"])
        bound = role.bind(req, source, "cp1", ("A", "B", "C"))
        self.assertEqual(bound.modes, ("m1", "m2"))
        self.assertEqual(bound.response()["targets"], ["t1", "t2"])

        # Departed opponent fails bind cleanly.
        with self.assertRaises(ValueError):
            role.bind(req, source, "cp1", ("A", "B"))

    def test_stack_payment_601_8_preserves_prior_spell_and_activation_receipts(self):
        # Prior Crew/activation on stack with payment snapshot and derived mana value.
        crew_item = StackItem(
            stack_id="st-crew", ref="S1", kind="activated_ability", controller="A", label="Crew 2",
            context={
                "cost_objects": ["p1"],
                "cost_object_snapshots": {"p1": {"power": 2, "name": "Pilot"}},
                "cost_mana_value_plus_one": 3,
            },
        )
        # First spell cast (alters future costs).
        cost_changer = StackItem(
            stack_id="st-sp1", ref="S2", kind="spell", controller="A", label="Cost Changer",
            x_value=2, mana_colors_spent=("U",),
            context={"mana_spent_total": 3, "cost_option": "normal"},
        )
        prior_payments = _StackPayment.history([crew_item, cost_changer])
        # Second spell cast at the changed price.
        new_spell = StackItem(
            stack_id="st-sp2", ref="S3", kind="spell", controller="A", label="Discounted",
            x_value=2, mana_colors_spent=("U",),
            context={"mana_spent_total": 1, "cost_option": "normal"},
        )
        current_payment = _StackPayment.capture(new_spell)
        # Reordered stack with intact receipts validates cleanly (CR 601.8).
        _StackPayment.validate_stack([new_spell, crew_item, cost_changer], prior_payments, current_payment)

        # Rebuilt prior activation with mutated snapshot must be rejected.
        mutated_crew = deepcopy(crew_item)
        mutated_crew.context["cost_object_snapshots"]["p1"]["power"] = 9
        with self.assertRaises(CastProposalError):
            _StackPayment.validate_stack([new_spell, mutated_crew, cost_changer], prior_payments, current_payment)

        # Duplicate stack_id rejected.
        with self.assertRaises(CastProposalError):
            _StackPayment.validate_stack([new_spell, new_spell], prior_payments, current_payment)

        # Missing current spell rejected.
        with self.assertRaises(CastProposalError):
            _StackPayment.validate_stack([crew_item, cost_changer], prior_payments, current_payment)

    def test_placed_spell_and_validate_cast_targets_guards(self):
        item = StackItem(
            stack_id="st-1", ref="S1", kind="spell", controller="A", label="Bolt",
            card_object_id="c1", targets=["t1"], chosen_face="Bolt",
        )
        proposal = NS(targets=("t1",))
        _validate_cast_targets(item, proposal)
        item.targets = ["t2"]
        with self.assertRaises(CastProposalError):
            _validate_cast_targets(item, proposal)
        item.targets = ["t1"]

        card = NS(object_id="c1", zone="stack", active_face="Bolt", logical_object_id="c1@0")
        host = NS(state=NS(cards={"c1": card}, stack=[item]))
        placed = _PlacedSpell(item, "c1@0", "st-1", _PlacedSpell.capture(item))
        placed.validate(host, card)
        # Changing active face during payment fails closed (CR 601.2).
        card.active_face = "Other"
        with self.assertRaises(CastProposalError):
            placed.validate(host, card)

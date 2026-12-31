"""Rules B8-w2 live verification tests for CR 601/602/605/609/610."""
from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import find_fixture_card, keep_all, load_assets, make_session
from quorune.abilities import ActivatedAbility
from quorune.activation_cost_modifiers import (
    FixedActivationCostModifierSpec,
    activation_cost_prices,
)
from quorune.activation_usage import (
    ActivationLimit,
    ActivationUsageError,
    activation_usage_verdict,
    commit_activation_usage,
)
from quorune.attachments import attach_objects
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.mana_activation import available_mana_abilities, pending_mana_ability
from quorune.mana_spending_model import ManaSpendingMode, ManaSpendingPolicy
from quorune.model import CardInstance, StackItem
from quorune.phasing import (
    phase_in_permanents,
    phase_out_permanents,
    plan_untap_phasing,
    return_held_phasing_after_departures,
)
from quorune.rules.activation.model import ActivationProposalError, ActivationProposalRequest
from quorune.rules.activation.proposal import _bind_activation_role
from quorune.rules.activation.query import bind_donor_activation_catalog
from quorune.rules.casting.commit import _StackPayment
from quorune.rules.casting.model import CastProposalError
from quorune.rules.casting.proposal import (
    AnnouncementRole,
    _combined_cast_timing_permissions,
    _paid_timing_sources,
)
from engine_advance_support import keep_all_and_clear_pending, set_phase_step
from session_fixture_support import teardown_prepared_rules_cls


class RulesB8W2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        teardown_prepared_rules_cls(cls)

    def _make_engine(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            prepared_rules_by_players=self._prepared_rules_by_players,
        )
        engine = keep_all_and_clear_pending(session, keep_all_fn=keep_all)
        set_phase_step(engine, 'A')
        engine.state.stack.clear()
        engine.state.priority_player = "A"
        engine.state.priority_passes = []
        return engine

    def test_b8w2_601_3b_paid_timing_sources_control_proposal_flash_permissions(self):
        engine = self._make_engine(6013201)
        card = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(card.object_id, "hand", log=False)
        self.assertEqual(
            {"include_sneak": False, "include_surcharge": False, "include_offering": False,
             "include_tap_flash": False},
            _paid_timing_sources({}),
        )
        from quorune.cast_timing import CLASSIC_FLASH_HANDLER, SURCHARGE_FLASH_HANDLER, SURCHARGE_FLASH_OPTION_FIELD
        from quorune.rules.casting.offering_costs import OFFERING_FIELD
        from quorune.rules.tap_creatures_flash_cost import TAP_FLASH_HANDLER, TAP_FLASH_OPTION_FIELD

        paid = _paid_timing_sources({SURCHARGE_FLASH_OPTION_FIELD: True, OFFERING_FIELD: True})
        self.assertTrue(paid["include_surcharge"])
        self.assertTrue(paid["include_offering"])
        self.assertFalse(paid["include_sneak"])
        self.assertFalse(paid["include_tap_flash"])
        self.assertTrue(_paid_timing_sources({TAP_FLASH_OPTION_FIELD: {}})["include_tap_flash"])

        with (
            patch(
                "quorune.rules.casting.proposal.compiled_cast_timing_permissions",
                return_value=(),
            ) as compiled_mock,
            patch(
                "quorune.rules.casting.offering_costs.offering_timing_permissions",
                return_value=(),
            ) as offering_mock,
            patch(
                "quorune.rules.casting.proposal.static_cast_timing_permissions",
                return_value=(),
            ),
            patch(
                "quorune.rules.casting.proposal._temporary_spell_permissions",
                return_value=(),
            ),
        ):
            _combined_cast_timing_permissions(
                engine,
                "A",
                card,
                face=None,
                face_name=None,
                face_down=False,
                **paid,
            )
            self.assertEqual((TAP_FLASH_HANDLER,), compiled_mock.call_args.kwargs["exclude_handler_ids"])
            offering_mock.assert_called_once()

            offering_mock.reset_mock()
            _combined_cast_timing_permissions(
                engine,
                "A",
                card,
                face=None,
                face_name=None,
                face_down=False,
                include_classic=False,
                include_surcharge=False,
                include_offering=False,
                include_sneak=False,
            )
            self.assertEqual(
                (CLASSIC_FLASH_HANDLER, SURCHARGE_FLASH_HANDLER, TAP_FLASH_HANDLER),
                compiled_mock.call_args.kwargs["exclude_handler_ids"],
            )
            offering_mock.assert_not_called()

    def test_b8w2_601_6_stack_payment_rejects_retroactive_mutation_allows_reorder(self):
        prior = StackItem(
            stack_id="S-prior",
            ref="S-prior",
            kind="spell",
            controller="B",
            label="Prior",
            x_value=2,
            mana_colors_spent=["U", "R"],
            context={"cost_objects": ["obj-1"], "cost_object_snapshots": [{"mana_value": 3}]},
        )
        current = StackItem(
            stack_id="S-current",
            ref="S-current",
            kind="spell",
            controller="A",
            label="Current",
            x_value=1,
            mana_colors_spent=["G"],
            context={"kicked": True, "cost_objects": []},
        )
        history = _StackPayment.history([prior])
        cap = _StackPayment.capture(current)

        # Reordering, target changes, or an earlier item leaving the stack are allowed.
        prior.targets = ["C"]
        _StackPayment.validate_stack([current, prior], history, cap)
        _StackPayment.validate_stack([current], history, cap)

        # Mutating recorded payment details on an existing item must fail closed.
        prior.x_value = 5
        with self.assertRaises(CastProposalError) as ctx:
            _StackPayment.validate_stack([prior, current], history, cap)
        self.assertEqual("stale_cast_declaration", ctx.exception.reason)
        prior.x_value = 2

        # Mutating a nested snapshot dict must also fail closed (serialized by value).
        prior.context["cost_object_snapshots"][0]["mana_value"] = 9
        with self.assertRaises(CastProposalError) as ctx:
            _StackPayment.validate_stack([prior, current], history, cap)
        self.assertEqual("stale_cast_declaration", ctx.exception.reason)
        prior.context["cost_object_snapshots"][0]["mana_value"] = 3

        # Missing current item or duplicate stack_id must fail closed.
        with self.assertRaises(CastProposalError):
            _StackPayment.validate_stack([prior], history, cap)
        with self.assertRaises(CastProposalError):
            _StackPayment.validate_stack([current, current], history, cap)

    def test_b8w2_602_1e_activation_price_pipeline_applies_increase_then_reduction_and_minimum(self):
        base = {"GENERIC": 1, "U": 1}
        inc = FixedActivationCostModifierSpec(2, subject_relation="any")
        red = FixedActivationCostModifierSpec(-4, subject_relation="any", minimum_mana=1)
        prices = activation_cost_prices(base, (red, inc))
        # ({1}{U} + {2}) = {3}{U}; reduce up to {4} but keep total mana >= 1 -> {U} (never ({1}{U}-{4})+{2} = {2}{U}).
        self.assertTrue(prices)
        self.assertEqual(
            {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 1, "W": 0},
            dict(prices[0].requirements),
        )

        # Order difference when both unrestricted and minimum-1 reductions apply.
        unrestricted = FixedActivationCostModifierSpec(-1, subject_relation="any")
        red_min = FixedActivationCostModifierSpec(-2, subject_relation="any", minimum_mana=1)
        ordered = activation_cost_prices({"GENERIC": 3, "U": 0}, (unrestricted, red_min))
        orders = {p.order: dict(p.requirements)["GENERIC"] for p in ordered}
        self.assertEqual(0, orders["minimum_first"])
        self.assertEqual(1, orders["unrestricted_first"])

    def test_b8w2_602_3_3a_3b_activation_announcement_controller_first_and_elimination(self):
        seats = ("A", "B", "C", "D")
        source = SimpleNamespace(ref="relic", logical_object_id="obj:7")
        req = ActivationProposalRequest.from_submission("A", {"source": "relic", "ability": "ab1"})

        # CR 602.3a: activator selects one eligible opponent; eliminated seat is excluded.
        start = AnnouncementRole.begin(req, source, "cp1", ("B", "C", "D"), (("targets", True),))
        self.assertEqual(("opponent", ("B", "C", "D")), start.prompt("A", active=seats))
        self.assertIsNone(start.prompt("B", active=seats))
        self.assertEqual(("opponent", ("B", "D")), start.prompt("A", active=("A", "B", "D")))
        with self.assertRaises(ValueError):
            start.answer("A", start.cursor, ("A", "B", "D"), "opponent", "C")
        chosen = start.answer("A", start.cursor, ("A", "B", "D"), "opponent", "B")
        with self.assertRaises(ValueError):
            chosen.answer("B", chosen.cursor, ("A", "D"), "targets", ["D"])

        # CR 602.3b: simultaneous choice collects controller first, then chosen opponent.
        joint = AnnouncementRole.begin(
            req, source, "cp2", ("B", "C"), (("targets", False), ("targets", True))
        )
        joint = joint.answer("A", joint.cursor, seats, "opponent", "C")
        self.assertEqual(("targets", ()), joint.prompt("A", active=seats))
        self.assertIsNone(joint.prompt("C", active=seats))
        with self.assertRaises(ValueError):
            joint.answer("C", joint.cursor, seats, "targets", {"opp": ["B"]})
        after_ctrl = joint.answer("A", joint.cursor, seats, "targets", {"ctrl": ["A"]})
        self.assertEqual(("targets", ()), after_ctrl.prompt("C", active=seats))
        self.assertIsNone(after_ctrl.prompt("A", active=seats))
        with self.assertRaises(ValueError):
            after_ctrl.answer("C", after_ctrl.cursor, seats, "targets", {"ctrl": ["B"]})
        done = after_ctrl.answer("C", after_ctrl.cursor, seats, "targets", {"opp": ["D"]})

        host = SimpleNamespace(active_seats=seats, pending_announcement=lambda *_: (done, "cp2"))
        bound_req, live_role = _bind_activation_role(host, req, source)
        self.assertIs(done, live_role)
        self.assertEqual("A", bound_req.actor)
        self.assertEqual({"ctrl": ["A"], "opp": ["D"]}, bound_req.response()["targets"])

        # CR 602.3: precommitted or tampered choices fail closed.
        tampered = ActivationProposalRequest.from_submission(
            "A", {"source": "relic", "ability": "ab1", "targets": {"ctrl": ["A"]}}
        )
        with self.assertRaises(ActivationProposalError) as ctx:
            _bind_activation_role(host, tampered, source)
        self.assertEqual("invalid_announcement", ctx.exception.reason)

    def test_b8w2_602_5c_donor_provenance_isolates_identical_abilities_and_resets_on_reentry(self):
        recipient = CardInstance("rec", "REC", "o-rec", "Recipient", "A", "A", "battlefield")
        donor_one = CardInstance("d1", "D1", "o-d", "Donor", "A", "A", "battlefield")
        donor_two = CardInstance("d2", "D2", "o-d", "Donor", "A", "A", "battlefield")
        printed = ActivatedAbility(
            "loot",
            1,
            "{1}: Draw a card. Activate only once each turn.",
            "{1}",
            "Draw a card.",
            ("battlefield",),
            {"GENERIC": 1},
            activation_limit=ActivationLimit.ONCE_PER_TURN,
        )
        grant_one, = bind_donor_activation_catalog(
            donor_one,
            ((printed, "semantic"),),
            binding_identity=recipient.logical_object_id,
            ability_prefix="grant",
            first_line_index=1,
        )
        grant_two, = bind_donor_activation_catalog(
            donor_two,
            ((printed, "semantic"),),
            binding_identity=recipient.logical_object_id,
            ability_prefix="grant",
            first_line_index=2,
        )
        self.assertNotEqual(grant_one.ability_id, grant_two.ability_id)

        commit_activation_usage(
            recipient, ability_id=grant_one.ability_id, limit=ActivationLimit.ONCE_PER_TURN, turn_sequence=3
        )
        with self.assertRaises(ActivationUsageError):
            commit_activation_usage(
                recipient, ability_id=grant_one.ability_id, limit=ActivationLimit.ONCE_PER_TURN, turn_sequence=3
            )
        self.assertFalse(
            activation_usage_verdict(
                recipient, ability_id=grant_one.ability_id, limit=ActivationLimit.ONCE_PER_TURN, turn_sequence=3
            ).available
        )
        self.assertTrue(
            activation_usage_verdict(
                recipient, ability_id=grant_two.ability_id, limit=ActivationLimit.ONCE_PER_TURN, turn_sequence=3
            ).available
        )

        returned_donor = deepcopy(donor_one)
        returned_donor.zone_change_counter += 1
        fresh_grant, = bind_donor_activation_catalog(
            returned_donor,
            ((printed, "semantic"),),
            binding_identity=recipient.logical_object_id,
            ability_prefix="grant",
            first_line_index=1,
        )
        self.assertNotEqual(grant_one.ability_id, fresh_grant.ability_id)
        self.assertTrue(
            activation_usage_verdict(
                recipient, ability_id=fresh_grant.ability_id, limit=ActivationLimit.ONCE_PER_TURN, turn_sequence=3
            ).available
        )

    def test_b8w2_605_3c_pending_mana_ability_filters_discovery_and_isolates_incarnation(self):
        host = object()
        source = SimpleNamespace(object_id="land-1", logical_object_id="land-1@1")
        ab_g = SimpleNamespace(ability_id="mana_g")
        ab_u = SimpleNamespace(ability_id="mana_u")

        self.assertEqual((ab_g, ab_u), available_mana_abilities(host, source, (ab_g, ab_u)))
        with pending_mana_ability(host, source, "mana_g"):
            # Active ability is hidden from discovery and rejects re-entry.
            self.assertEqual((ab_u,), available_mana_abilities(host, source, (ab_g, ab_u)))
            with self.assertRaises(GameRuleError):
                with pending_mana_ability(host, source, "mana_g"):
                    self.fail("Re-entrant mana activation should have raised")
            # A distinct incarnation of the same object ID is a different ability.
            blinked = SimpleNamespace(object_id="land-1", logical_object_id="land-1@2")
            self.assertEqual((ab_g, ab_u), available_mana_abilities(host, blinked, (ab_g, ab_u)))
            with pending_mana_ability(host, blinked, "mana_g"):
                pass

        # Clean reset after exit, and clean reset after rollback exception.
        self.assertEqual((ab_g, ab_u), available_mana_abilities(host, source, (ab_g, ab_u)))
        with self.assertRaisesRegex(RuntimeError, "abort"):
            with pending_mana_ability(host, source, "mana_g"):
                raise RuntimeError("abort")
        self.assertEqual((ab_g, ab_u), available_mana_abilities(host, source, (ab_g, ab_u)))

    def test_b8w2_609_4b_as_though_mana_policy_preserves_actual_units_and_bounds(self):
        # ANY_COLOR covers WUBRG but NOT C; ANY_TYPE covers C too.
        any_color = ManaSpendingPolicy(frozenset({ManaSpendingMode.ANY_COLOR}))
        any_type = ManaSpendingPolicy(frozenset({ManaSpendingMode.ANY_TYPE}))
        white_as_red = ManaSpendingPolicy(frozenset({ManaSpendingMode.WHITE_AS_RED}))

        self.assertIsNone(any_color.allocate({"G": 1}, {"C": 1}))
        self.assertEqual({"G": 1, "W": 0, "U": 0, "B": 0, "R": 0, "C": 0}, any_type.allocate({"G": 1}, {"C": 1}))
        self.assertEqual({"W": 2, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}, white_as_red.allocate({"W": 2}, {"R": 2}))
        self.assertIsNone(white_as_red.allocate({"R": 2}, {"W": 2}))

        pool = {"W": 1, "U": 1}
        cost = {"R": 1}
        rem, spent = white_as_red.pay(pool, cost, {"W": 1})
        self.assertEqual({"W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0}, rem)
        self.assertEqual({"W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}, spent)
        self.assertEqual({"W": 1, "U": 1}, pool)
        self.assertEqual({"R": 1}, cost)

    def test_b8w2_610_4a_early_phase_in_cancels_pending_departure_hold(self):
        engine = self._make_engine(6104101)
        source = find_fixture_card(engine, "A", "Sol Ring")
        victim = find_fixture_card(engine, "A", "Goblin Engineer")
        equip = find_fixture_card(engine, "A", "Lightning Greaves")
        for card in (source, victim, equip):
            engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        attach_objects(
            engine.state.cards, equip, victim, source_timestamp=equip.zone_timestamp, players=engine.state.players
        )
        hold = ContinuousObjectIdentity(source.object_id, source.logical_object_id)

        phase_out_permanents(engine, (ContinuousObjectIdentity(victim.object_id, victim.logical_object_id),),
                             actor="A", reason="test hold", departure_hold=hold, linked_phase_in_tapped=True)
        self.assertTrue(victim.phased_out)
        self.assertTrue(equip.phasing_record.indirect)

        # Untap step must skip the held permanent.
        self.assertEqual((), plan_untap_phasing(engine, "A").transitions)

        # Independent phase-in returns both host and indirect attachment early without linked tap.
        returned = phase_in_permanents(
            engine, (ContinuousObjectIdentity(victim.object_id, victim.logical_object_id),)
        )
        self.assertEqual((victim.ref,), returned)
        self.assertFalse(victim.phased_out)
        self.assertFalse(victim.tapped)
        self.assertIsNone(victim.phasing_record)
        self.assertFalse(equip.phased_out)
        self.assertEqual(victim.object_id, equip.attached_to)

        # Re-phasing out normally must NOT inherit the cancelled hold.
        phase_out_permanents(
            engine, (ContinuousObjectIdentity(victim.object_id, victim.logical_object_id),),
            actor="A", reason="normal phase out",
        )
        self.assertIsNone(victim.phasing_record.battlefield_departure_hold)
        engine.move_card(source.object_id, "graveyard", log=False)
        return_held_phasing_after_departures(engine, (hold,))
        self.assertTrue(victim.phased_out)

    def test_b8w2_610_4c_pre_resolution_departure_cancels_phase_out(self):
        engine = self._make_engine(6104301)
        source = find_fixture_card(engine, "A", "Sol Ring")
        victim = find_fixture_card(engine, "A", "Goblin Engineer")
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        engine.move_card(victim.object_id, "battlefield", controller="A", log=False)
        hold = ContinuousObjectIdentity(source.object_id, source.logical_object_id)

        engine.move_card(source.object_id, "graveyard", log=False)
        before_events = len(engine.state.events)
        result = phase_out_permanents(
            engine, (ContinuousObjectIdentity(victim.object_id, victim.logical_object_id),),
            actor="A", reason="departed hold", departure_hold=hold,
        )
        self.assertEqual((), result)
        self.assertFalse(victim.phased_out)
        self.assertIsNone(victim.phasing_record)
        self.assertEqual(before_events, len(engine.state.events))

    def test_b8w2_610_4d_simultaneous_departure_batches_mixed_tapped_recipes(self):
        engine = self._make_engine(6104401)
        departing = find_fixture_card(engine, "A", "Sol Ring")
        staying = find_fixture_card(engine, "A", "Island")
        one = find_fixture_card(engine, "A", "Goblin Engineer")
        two = find_fixture_card(engine, "A", "Mishra, Eminent One")
        three = find_fixture_card(engine, "A", "Sai, Master Thopterist")
        for card in (departing, staying, one, two, three):
            engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        hold_dep = ContinuousObjectIdentity(departing.object_id, departing.logical_object_id)
        hold_stay = ContinuousObjectIdentity(staying.object_id, staying.logical_object_id)

        phase_out_permanents(
            engine, (ContinuousObjectIdentity(one.object_id, one.logical_object_id),),
            actor="A", reason="tapped hold", departure_hold=hold_dep, linked_phase_in_tapped=True,
        )
        phase_out_permanents(
            engine, (ContinuousObjectIdentity(two.object_id, two.logical_object_id),),
            actor="A", reason="untapped hold", departure_hold=hold_dep, linked_phase_in_tapped=False,
        )
        phase_out_permanents(
            engine, (ContinuousObjectIdentity(three.object_id, three.logical_object_id),),
            actor="A", reason="other hold", departure_hold=hold_stay, linked_phase_in_tapped=True,
        )

        before_events = len(engine.state.events)
        engine.move_card(departing.object_id, "graveyard", log=False)
        phase_in_logs = [
            ev for ev in engine.state.events[before_events:] if ev.code == "permanent.phase_in"
        ]
        self.assertEqual(1, len(phase_in_logs))
        self.assertEqual({one.ref, two.ref}, set(phase_in_logs[0].details["in"]))
        self.assertFalse(one.phased_out)
        self.assertTrue(one.tapped)
        self.assertFalse(two.phased_out)
        self.assertFalse(two.tapped)
        self.assertTrue(three.phased_out)
        self.assertEqual(hold_stay, three.phasing_record.battlefield_departure_hold)


if __name__ == "__main__":
    unittest.main()

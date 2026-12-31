"""Focused conformance tests for CR 614.12, 614.12b, and 614.17 (rw-614)."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.counter_permission import (
    CounterPermissionSnapshot,
    CounterProhibitionRule,
    FixedCounterProhibitionSpec,
)
from quorune.counter_permission_events import (
    apply_counter_permissions,
    counter_event_is_prohibited,
)
from quorune.entry_designations import (
    BASIC_LAND_ENTRY_HANDLER_ID,
    BASIC_LAND_ENTRY_LIFE_FIELD,
    BASIC_LAND_ENTRY_PAID_FIELD,
    EntryDesignationKind,
)
from quorune.errors import GameRuleError
from quorune.land_entry_coordination import preflight_batched_entry_life_payments
from quorune.replacement.chosen_basic_land_entry import available_basic_land_payments
from quorune.replacement.entry_reservations import share_entry_reservations
from quorune.replacement.model import (
    AffectedObject,
    EntryReplacementScope,
    ReplaceableEvent,
    ReplacementClass,
    ReplacementEffect,
    ReplacementEffectError,
    ReplacementEventBatch,
)
from quorune.replacement.operations import AddAmount, SetField
from quorune.replacement.ordering import advance_replacement_batch
from quorune.replacement_effects import apply_replacement, replacement_choice
from quorune.semantic_runtime.zone_replacement_inputs import _destination_allows_source_local_inspection


def _basic_land_event(obj_id: str, ref: str, *, life_budget: int, committed: int = 0, controller: str = "A") -> ReplaceableEvent:
    type_field = EntryDesignationKind.BASIC_LAND_TYPE.event_field
    return ReplaceableEvent(
        event_id=f"ev-{obj_id}",
        kind="zone.change",
        affected_player=None,
        affected_object=AffectedObject(obj_id, controller, controller),
        payload={
            "object_ref": ref,
            "destination": "battlefield",
            "destination_controller": controller,
            "object_types": ["land"],
            "entry_life_payment": committed,
            type_field: "island",
            BASIC_LAND_ENTRY_LIFE_FIELD: life_budget,
            BASIC_LAND_ENTRY_PAID_FIELD: None,
        },
        applied_effects=(f"{BASIC_LAND_ENTRY_HANDLER_ID}:{ref}:choose",),
    )


def _basic_land_payment_effect(ref: str, *, amount: int = 2) -> ReplacementEffect:
    return ReplacementEffect(
        effect_id=f"{BASIC_LAND_ENTRY_HANDLER_ID}:{ref}:pay",
        source_id=ref,
        event_kind="zone.change",
        replacement_class=ReplacementClass.OTHER,
        optional=True,
        conditions={"object_ref": {"eq": ref}, "destination": {"eq": "battlefield"}},
        operations=(AddAmount("entry_life_payment", amount), SetField(BASIC_LAND_ENTRY_PAID_FIELD, True)),
        decline_operations=(SetField("tapped", True), SetField(BASIC_LAND_ENTRY_PAID_FIELD, True)),
        label=f"Pay {amount} life",
        decline_label="Enter tapped",
    )


def _shock_event(
    obj_id: str,
    ref: str,
    *,
    destination: str = "battlefield",
    committed: int = 0,
    controller: str = "A",
    applied_effects: tuple[str, ...] = (),
) -> ReplaceableEvent:
    return ReplaceableEvent(
        event_id=f"ev-{obj_id}",
        kind="zone.change",
        affected_player=None,
        affected_object=AffectedObject(obj_id, controller, controller),
        payload={
            "object_ref": ref,
            "destination": destination,
            "destination_controller": controller,
            "object_types": ["land"],
            "entry_life_payment": committed,
        },
        applied_effects=applied_effects,
    )


def _shock_effect(ref: str, *, amount: int = 2, optional: bool = False) -> ReplacementEffect:
    # Matches EntryStateReplacementHandler effect_id prefix, which sorts AFTER entry-designation.
    return ReplacementEffect(
        effect_id=f"replacement.zone.entry-state.v1:{ref}:k:0",
        source_id=ref,
        event_kind="zone.change",
        replacement_class=ReplacementClass.OTHER,
        optional=optional,
        conditions={
            "destination": {"eq": "battlefield"},
            "object_ref": {"eq": ref},
            "object_types": {"contains_all": ["land"]},
        },
        operations=(AddAmount("entry_life_payment", amount),),
        decline_operations=(SetField("tapped", True),) if optional else (),
        label=f"Pay {amount} life as it enters",
        decline_label="Enter tapped" if optional else None,
    )


def _plan(
    object_id: str,
    *,
    controller: str | None = "A",
    destination: str = "battlefield",
    entry_life_payment: int = 0,
    requested_entry_pay_life: bool = False,
):
    return SimpleNamespace(
        object_id=object_id,
        destination=destination,
        destination_controller=controller,
        entry_life_payment=entry_life_payment,
        requested_entry_pay_life=requested_entry_pay_life,
    )


def _host_with_lives(lives: dict[str, int], *, giant_teams: dict[str, str] | None = None):
    players = {seat: SimpleNamespace(life=life) for seat, life in lives.items()}
    config = SimpleNamespace(
        format_name="two_headed_giant" if giant_teams is not None else "commander",
        giant_teams=giant_teams,
        giant_order=None,
        archenemy_seat=None,
        multiplayer=None,
        vanguard_modifiers=None,
    )
    state = SimpleNamespace(
        players=players,
        config=config,
        active_seats=lambda: list(players),
        continuous_effects=(),
    )
    return SimpleNamespace(state=state, semantics=None)


class Rw614ReplacementTests(unittest.TestCase):
    def test_rw614_12b_mandatory_shockland_reserves_life_before_basic_land_choice(self):
        # Player A has 3 life: shockland (mandatory 2 life, sorts AFTER entry-designation)
        # + chosen-basic-land (optional 2 life). Basic land must be forced tapped.
        basic = _basic_land_event("l1", "L1", life_budget=3)
        shock = _shock_event("s1", "S1")
        basic_fx = _basic_land_payment_effect("L1", amount=2)
        shock_fx = _shock_effect("S1", amount=2, optional=False)
        batch = ReplacementEventBatch(batch_id="rw614-12b-3life", events=(basic, shock), apnap_order=("A", "B"))

        updated = available_basic_land_payments(batch, (basic_fx, shock_fx))
        self.assertFalse(updated[0].optional)
        self.assertEqual(basic_fx.decline_operations, updated[0].operations)
        unchosen = replace(batch, events=(replace(basic, applied_effects=()), shock))
        self.assertTrue(available_basic_land_payments(unchosen, (basic_fx, shock_fx))[0].optional)

        # End-to-end batch resolution applies basic land tapped and commits shockland's 2 life.
        progress = advance_replacement_batch(batch, (basic_fx, shock_fx))
        self.assertIsNone(progress.pending)
        by_ref = {event.payload["object_ref"]: event for event in progress.batch.events}
        self.assertTrue(by_ref["L1"].payload["tapped"])
        self.assertEqual(0, by_ref["L1"].payload["entry_life_payment"])
        self.assertEqual(2, by_ref["S1"].payload["entry_life_payment"])

        # With 4 life, the chosen-basic-land remains optional (player can pay 2 + 2 = 4).
        batch4 = ReplacementEventBatch(
            batch_id="rw614-12b-4life",
            events=(_basic_land_event("l1", "L1", life_budget=4), shock),
            apnap_order=("A", "B"),
        )
        updated4 = available_basic_land_payments(batch4, (basic_fx, shock_fx))
        self.assertTrue(updated4[0].optional)

        # 3-card batch: life 5, shockland (2) + two chosen-basic-lands (2 each).
        # First basic stays optional; after paying it, second basic is forced tapped.
        b1 = _basic_land_event("l1", "L1", life_budget=5)
        b2 = _basic_land_event("l2", "L2", life_budget=5)
        b1_fx = _basic_land_payment_effect("L1", amount=2)
        b2_fx = _basic_land_payment_effect("L2", amount=2)
        batch5 = ReplacementEventBatch(batch_id="rw614-12b-5life", events=(b1, b2, shock), apnap_order=("A", "B"))
        first_step = advance_replacement_batch(batch5, (b1_fx, b2_fx, shock_fx))
        self.assertIsNotNone(first_step.pending)
        # Accept paying 2 life on L1 (leaving 5 - 2(L1) - 2(S1) = 1 < 2 for L2).
        after_first = advance_replacement_batch(
            batch5,
            (b1_fx, b2_fx, shock_fx),
            selections=(b1_fx.effect_id,),
        )
        self.assertIsNone(after_first.pending)
        by_ref5 = {event.payload["object_ref"]: event for event in after_first.batch.events}
        self.assertEqual(2, by_ref5["L1"].payload["entry_life_payment"])
        self.assertTrue(by_ref5["L2"].payload["tapped"])
        self.assertEqual(0, by_ref5["L2"].payload["entry_life_payment"])
        self.assertEqual(2, by_ref5["S1"].payload["entry_life_payment"])

    def test_rw614_12b_reservation_skips_applied_optional_and_non_battlefield_shock(self):
        basic = _basic_land_event("l1", "L1", life_budget=4)
        basic_fx = _basic_land_payment_effect("L1", amount=2)
        shock_fx = _shock_effect("S1", amount=2, optional=False)

        # Already-applied shockland with committed=2 must NOT be double-counted against budget 4.
        applied_shock = _shock_event("s1", "S1", committed=2, applied_effects=(shock_fx.effect_id,))
        batch_applied = ReplacementEventBatch(batch_id="b-applied", events=(basic, applied_shock), apnap_order=("A",))
        self.assertTrue(available_basic_land_payments(batch_applied, (basic_fx, shock_fx))[0].optional)

        # Non-battlefield destination must NOT reserve life.
        exiled_shock = _shock_event("s1", "S1", destination="exile")
        batch_exiled = ReplacementEventBatch(batch_id="b-exiled", events=(_basic_land_event("l1", "L1", life_budget=2), exiled_shock), apnap_order=("A",))
        self.assertTrue(available_basic_land_payments(batch_exiled, (basic_fx, shock_fx))[0].optional)

        # Optional shock effect must NOT be treated as mandatory reservation.
        opt_shock_fx = _shock_effect("S1", amount=2, optional=True)
        batch_opt = ReplacementEventBatch(batch_id="b-opt", events=(_basic_land_event("l1", "L1", life_budget=2), _shock_event("s1", "S1")), apnap_order=("A",))
        self.assertTrue(available_basic_land_payments(batch_opt, (basic_fx, opt_shock_fx))[0].optional)

    def test_rw614_12b_preflight_includes_replacement_chosen_and_shared_life_pools(self):
        # Mixed explicit shockland (2) + replacement-chosen basic land (2) at life 3 must fail.
        host3 = _host_with_lives({"A": 3, "B": 20})
        mixed = {
            "s1": _plan("s1", controller="A", entry_life_payment=2, requested_entry_pay_life=True),
            "l1": _plan("l1", controller="A", entry_life_payment=2, requested_entry_pay_life=False),
        }
        with self.assertRaises(GameRuleError):
            preflight_batched_entry_life_payments(host3, mixed, {"s1": True})

        # Same mixed batch at life 4 succeeds.
        host4 = _host_with_lives({"A": 4, "B": 20})
        preflight_batched_entry_life_payments(host4, mixed, {"s1": True})

        # Two replacement-chosen payments (no explicit request) at life 3 must fail; at 4 succeeds.
        repl_only = {
            "l1": _plan("l1", controller="A", entry_life_payment=2, requested_entry_pay_life=False),
            "l2": _plan("l2", controller="A", entry_life_payment=2, requested_entry_pay_life=False),
        }
        with self.assertRaises(GameRuleError):
            preflight_batched_entry_life_payments(host3, repl_only, None)
        preflight_batched_entry_life_payments(host4, repl_only, None)

        # Shared-life 2HG team: A and B share life 3; 2 + 2 exceeds shared pool.
        thg_host = _host_with_lives(
            {"A": 3, "B": 3, "C": 30, "D": 30},
            giant_teams={"A": "t1", "B": "t1", "C": "t2", "D": "t2"},
        )
        team_batch = {
            "l1": _plan("l1", controller="A", entry_life_payment=2),
            "l2": _plan("l2", controller="B", entry_life_payment=2),
        }
        with self.assertRaises(GameRuleError):
            preflight_batched_entry_life_payments(thg_host, team_batch, None)

        # Separate Commander pools at life 3 each allow A:2 and B:2 independently.
        sep_host = _host_with_lives({"A": 3, "B": 3})
        preflight_batched_entry_life_payments(sep_host, team_batch, None)

        # Non-battlefield replacement entry is ignored; missing controller on battlefield fails closed.
        preflight_batched_entry_life_payments(
            host3,
            {"l1": _plan("l1", controller="A", destination="graveyard", entry_life_payment=5)},
            None,
        )
        with self.assertRaises(GameRuleError):
            preflight_batched_entry_life_payments(
                host4,
                {"l1": _plan("l1", controller=None, entry_life_payment=2)},
                None,
            )

    def test_rw614_12b_shared_entry_reservations_union_across_simultaneous_events(self):
        scope1 = EntryReplacementScope(("n1", "n2"), ("n1",), ("old1",))
        scope2 = EntryReplacementScope(("n1", "n2"), ("n1",), ("old2",))
        e1 = replace(_shock_event("n1", "N1"), entry_scope=scope1)
        e2 = replace(_shock_event("n2", "N2"), entry_scope=scope2)
        shared = share_entry_reservations((e1, e2))
        for event in shared:
            self.assertEqual(("old1", "old2"), event.entry_scope.reserved_zone_changes)
            self.assertEqual((), event.entry_scope.eligible_zone_choices(("n1", "n2", "old1", "old2")))
            self.assertEqual(("old3",), event.entry_scope.eligible_zone_choices(("old3",)))

    def test_rw614_12_face_down_hidden_info_visibility_boundary(self):
        # CR 400.6 / 708.5: face-down permanent entering battlefield is inspectable
        # only by its destination controller, never by a non-controlling owner.
        card = SimpleNamespace(face_down=True)
        subj_same = SimpleNamespace(destination="battlefield", owner="A", destination_controller="A", origin="library")
        subj_other = SimpleNamespace(destination="battlefield", owner="A", destination_controller="B", origin="library")
        subj_hidden = SimpleNamespace(destination="hand", owner="A", destination_controller="A", origin="library")
        self.assertTrue(_destination_allows_source_local_inspection(None, card, subj_same))
        self.assertFalse(_destination_allows_source_local_inspection(None, card, subj_other))
        self.assertFalse(_destination_allows_source_local_inspection(None, card, subj_hidden))

    def test_rw614_17_prohibition_fails_closed_and_preserves_self_replacement_only(self):
        with self.assertRaisesRegex(ReplacementEffectError, "Unsupported replacement operation"):
            ReplacementEffect(
                effect_id="prohibit-op",
                source_id="SRC",
                event_kind="zone.change",
                replacement_class=ReplacementClass.OTHER,
                operations=({"op": "prohibit"},),
            )
        event = ReplaceableEvent(
            event_id="ev-ctr",
            kind="counter.place",
            affected_player=None,
            affected_object=AffectedObject("c1", "A", "A"),
            payload={
                "target_kind": "permanent",
                "target_controller": "A",
                "target_zone": "battlefield",
                "target_types": ["creature"],
                "counter_name": "+1/+1",
                "amount": 2,
                "requested_amount": 2,
            },
        )
        rule = CounterProhibitionRule(
            spec=FixedCounterProhibitionSpec(
                target_kind="permanent",
                relation="any",
                counter_name="+1/+1",
                types_any=("creature",),
            ),
            source_object_id="p1",
            source_controller="B",
        )
        denied = apply_counter_permissions(event, CounterPermissionSnapshot((rule,)))
        self.assertTrue(counter_event_is_prohibited(denied))
        self.assertEqual(0, denied.payload["amount"])
        other_fx = ReplacementEffect(
            effect_id="other-1",
            source_id="S",
            event_kind="counter.place",
            replacement_class=ReplacementClass.OTHER,
            operations=(AddAmount("amount", 1),),
        )
        self_fx = ReplacementEffect(
            effect_id="self-1",
            source_id="S",
            event_kind="counter.place",
            replacement_class=ReplacementClass.SELF_REPLACEMENT,
            operations=(SetField("amount", 0),),
        )
        choice = replacement_choice(denied, (other_fx, self_fx))
        self.assertIsNotNone(choice)
        self.assertEqual(("self-1",), choice.options)
        applied = apply_replacement(choice, (other_fx, self_fx), "self-1")
        self.assertEqual(("self-1",), applied.applied_effects)
        restored = apply_counter_permissions(denied, excluded_sources=("p1",))
        self.assertFalse(counter_event_is_prohibited(restored))
        self.assertEqual(2, restored.payload["amount"])


if __name__ == "__main__":
    unittest.main()

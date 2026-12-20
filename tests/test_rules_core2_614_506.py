from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.counter_permission import (
    CounterPermissionError,
    CounterPermissionSnapshot,
    CounterProhibitionRule,
    FixedCounterProhibitionSpec,
)
from quorune.counter_permission_events import (
    COUNTER_PROHIBITED_FIELD,
    apply_counter_permissions,
    counter_event_is_prohibited,
)
from quorune.counter_placement import (
    CounterPlacementError,
    log_counter_placement_replacements,
    plan_prepared_counter_placement_commit,
    prepare_counter_placement_specs,
)
from quorune.model import CombatState
from quorune.replacement.applicability import replacement_choice
from quorune.replacement_effects import (
    AffectedObject,
    ReplaceableEvent,
    ReplacementChoiceRequired,
    ReplacementClass,
    ReplacementEffect,
    ReplacementEffectError,
    SetField,
)
from quorune.semantic_runtime.counter_replacements import CounterPlacementEventSpec
from tests import test_combat_declaration_costs as costs


class Cr61417cProhibitedSelfReplacementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = costs.load_assets()
        cls.addClassCleanup(cls.db.close)

    def _player_energy_spec(self, *, event_id="player-energy", amount=2):
        return CounterPlacementEventSpec(
            event_id=event_id,
            subject_kind="player",
            subject_id="B",
            placing_player="A",
            counter_name="energy",
            amount=amount,
            source_ref=None,
            effect_generated=True,
        )

    def _player_prohibition(self):
        return CounterPermissionSnapshot(
            (
                CounterProhibitionRule(
                    FixedCounterProhibitionSpec("player", "any"),
                    "prohibition-source",
                    "A",
                ),
            )
        )

    def _self_effect(self, *, effect_id="self-counter-fix", optional=True, amount=1):
        return ReplacementEffect(
            effect_id=effect_id,
            source_id="self-source",
            event_kind="counter.place",
            replacement_class=ReplacementClass.SELF_REPLACEMENT,
            optional=optional,
            conditions={},
            operations=(SetField("amount", amount),),
        )

    def _non_self_effect(self, *, effect_id="double-counters"):
        return ReplacementEffect(
            effect_id=effect_id,
            source_id="doubler-source",
            event_kind="counter.place",
            replacement_class=ReplacementClass.OTHER,
            conditions={},
            operations=({"op": "multiply", "field": "amount", "factor": 2},),
        )

    def test_cr614_17c_live_host_allows_self_replacement_only_and_commits_cleanly(self):
        session = costs.CombatDeclarationCostTests.make_combat_session(self, 6141701)
        engine = session.engine
        spec = self._player_energy_spec()
        permissions = self._player_prohibition()
        self_eff = self._self_effect(optional=True, amount=1)
        other_eff = self._non_self_effect()

        with patch(
            "quorune.semantic_runtime.counter_permissions.collect_counter_permissions",
            return_value=permissions,
        ), patch(
            "quorune.counter_placement.collect_counter_placement_replacement_effects",
            return_value=(self_eff, other_eff),
        ):
            # Positive / interaction: only SELF_REPLACEMENT is offered; OTHER is hidden.
            with self.assertRaises(ReplacementChoiceRequired) as pending_ctx:
                prepare_counter_placement_specs(engine, (spec,), batch_id="cr614-17c-live")
            self.assertEqual(("self-counter-fix",), pending_ctx.exception.pending.choice.options)
            self.assertEqual((self_eff,), pending_ctx.exception.effects)

            # Negative: selecting the non-self replacement is rejected.
            with self.assertRaises(ReplacementEffectError):
                prepare_counter_placement_specs(
                    engine,
                    (spec,),
                    batch_id="cr614-17c-live",
                    selections=("double-counters",),
                )

            # Selecting the self-replacement succeeds end-to-end through commit planning.
            prepared = prepare_counter_placement_specs(
                engine,
                (spec,),
                batch_id="cr614-17c-live",
                selections=("self-counter-fix",),
            )
            self.assertEqual((self_eff,), prepared.effects)
            self.assertEqual(1, len(prepared.journal))
            self.assertEqual("self-counter-fix", prepared.journal[0].effect_id)
            self.assertEqual(("self-counter-fix",), prepared.events[0].applied_effects)

            # Commit planner re-checks permissions with prepared.effects and allows the
            # SELF_REPLACEMENT receipt while keeping the prohibited counter count at 0.
            plan = plan_prepared_counter_placement_commit(engine, prepared)
            self.assertEqual(1, len(plan.rows))
            self.assertEqual(0, plan.rows[0].amount)
            self.assertTrue(counter_event_is_prohibited(plan.rows[0].event))
            log_counter_placement_replacements(engine, prepared)
            replacement_logs = [
                event for event in session.state.events if event.code == "replacement.apply"
            ]
            self.assertEqual(1, len(replacement_logs))
            self.assertEqual("self-counter-fix", replacement_logs[0].details["effect_id"])

            # Cost context remains strictly forbidden on prohibited placements.
            with self.assertRaises(CounterPlacementError):
                prepare_counter_placement_specs(
                    engine, (spec,), batch_id="cr614-17c-cost", for_cost=True
                )

    def test_cr614_17c_mixed_batch_allows_other_only_on_unprohibited_event(self):
        engine = SimpleNamespace(active_seats=("A", "B"), apnap_order=lambda: ("A", "B"))
        prohibited_spec = CounterPlacementEventSpec(
            event_id="denied-player",
            subject_kind="player",
            subject_id="B",
            placing_player="A",
            counter_name="poison",
            amount=2,
            source_ref=None,
            effect_generated=True,
        )
        allowed_spec = CounterPlacementEventSpec(
            event_id="allowed-player",
            subject_kind="player",
            subject_id="B",
            placing_player="A",
            counter_name="energy",
            amount=2,
            source_ref=None,
            effect_generated=True,
        )
        permissions = CounterPermissionSnapshot(
            (
                CounterProhibitionRule(
                    FixedCounterProhibitionSpec("player", "any", "poison"),
                    "poison-ban",
                    "A",
                ),
            )
        )
        self_eff = self._self_effect(optional=False, amount=1)
        other_eff = self._non_self_effect()
        with patch(
            "quorune.semantic_runtime.counter_permissions.collect_counter_permissions",
            return_value=permissions,
        ), patch(
            "quorune.counter_placement.collect_counter_placement_replacement_effects",
            return_value=(self_eff, other_eff),
        ):
            prepared = prepare_counter_placement_specs(
                engine,
                (prohibited_spec, allowed_spec),
                batch_id="cr614-17c-mixed",
            )
        by_id = {event.event_id: event for event in prepared.events}
        self.assertEqual(("self-counter-fix",), by_id["denied-player"].applied_effects)
        self.assertTrue(counter_event_is_prohibited(by_id["denied-player"]))
        self.assertEqual(
            ("self-counter-fix", "double-counters"),
            by_id["allowed-player"].applied_effects,
        )
        self.assertEqual(2, by_id["allowed-player"].payload["amount"])

    def test_cr614_17c_permission_recheck_accepts_self_receipt_and_rejects_non_self(self):
        self_eff = self._self_effect(optional=False, amount=3)
        other_eff = self._non_self_effect()
        base = ReplaceableEvent(
            event_id="evt",
            kind="counter.place",
            affected_player="B",
            affected_object=None,
            payload={
                "target_kind": "player",
                "target_controller": "B",
                "counter_name": "energy",
                "amount": 2,
                "requested_amount": 2,
                "placing_player": "A",
                "effect_generated": True,
            },
        )
        denied = apply_counter_permissions(base, self._player_prohibition())

        # Direct applicability check: only SELF_REPLACEMENT is offered.
        choice = replacement_choice(denied, (self_eff, other_eff))
        self.assertIsNotNone(choice)
        self.assertEqual(("self-counter-fix",), choice.options)

        # SELF_REPLACEMENT receipt is accepted both when still prohibited and when unbanned.
        with_self = replace(
            denied,
            payload={**dict(denied.payload), "amount": 3},
            applied_effects=("self-counter-fix",),
        )
        still_denied = apply_counter_permissions(with_self, effects=(self_eff, other_eff))
        self.assertTrue(counter_event_is_prohibited(still_denied))
        self.assertEqual(0, still_denied.payload["amount"])

        now_allowed = apply_counter_permissions(
            with_self,
            CounterPermissionSnapshot(),
            effects=(self_eff, other_eff),
        )
        self.assertFalse(counter_event_is_prohibited(now_allowed))
        self.assertEqual(3, now_allowed.payload["amount"])
        self.assertNotIn(COUNTER_PROHIBITED_FIELD, now_allowed.payload)

        # Non-self receipt is rejected both when denied and when unbanned, and when effects omitted.
        with_other = replace(denied, applied_effects=("double-counters",))
        with self.assertRaises(CounterPermissionError):
            apply_counter_permissions(with_other, effects=(self_eff, other_eff))
        with self.assertRaises(CounterPermissionError):
            apply_counter_permissions(
                with_other, CounterPermissionSnapshot(), effects=(self_eff, other_eff)
            )
        with self.assertRaises(CounterPermissionError):
            apply_counter_permissions(with_self)

    def test_cr614_17c_permanent_prohibition_matches_direct_applicability(self):
        event = ReplaceableEvent(
            event_id="perm-counter",
            kind="counter.place",
            affected_player=None,
            affected_object=AffectedObject("target", "A", "A"),
            payload={
                "target_kind": "permanent",
                "target_zone": "battlefield",
                "target_controller": "A",
                "target_types": ["creature"],
                "counter_name": "+1/+1",
                "amount": 2,
                "requested_amount": 2,
                "placing_player": "A",
                "effect_generated": True,
            },
        )
        permissions = CounterPermissionSnapshot(
            (
                CounterProhibitionRule(
                    FixedCounterProhibitionSpec("permanent", "any", None, ("creature",)),
                    "solemnity",
                    "B",
                ),
            )
        )
        denied = apply_counter_permissions(event, permissions)
        self.assertIsNone(replacement_choice(denied, (self._non_self_effect(),)))
        choice = replacement_choice(denied, (self._self_effect(), self._non_self_effect()))
        self.assertIsNotNone(choice)
        self.assertEqual(("self-counter-fix",), choice.options)


class Cr5067HadToAttackSnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = costs.load_assets()
        cls.addClassCleanup(cls.db.close)

    def test_cr506_7_positive_negative_survives_goad_removal_blink_and_replay(self):
        fixture = costs.CombatDeclarationCostTests
        session = fixture.make_combat_session(self, 5060701)
        engine = session.engine
        forced = fixture.creature(engine, "A", "Forced", keywords=("Haste",))
        free = fixture.creature(engine, "A", "Free", keywords=("Haste",))
        forced_incarnation = forced.logical_object_id

        engine.apply_effect({"op": "goad", "card": forced.ref}, actor="B")
        engine._issue_attackers()

        # Before declaration completes, the snapshot is empty.
        self.assertEqual((), engine.state.combat.required_attackers)
        self.assertFalse(engine.had_to_attack(forced))
        self.assertFalse(engine.had_to_attack(free))

        result = session.act("pilot:A", {"a": "attack", "atk": {forced.ref: "C", free.ref: "B"}})
        self.assertTrue(result.ok, result.summary)

        # Positive & negative immediately after declaration.
        self.assertEqual((forced.ref,), engine.state.combat.required_attackers)
        self.assertEqual((forced_incarnation,), engine.state.combat.required_attacker_identities)
        self.assertTrue(engine.had_to_attack(forced))
        self.assertTrue(engine.state.combat.had_to_attack(forced.ref))
        self.assertTrue(engine.state.combat.had_to_attack(forced_incarnation))
        self.assertFalse(engine.had_to_attack(free))
        self.assertFalse(engine.state.combat.had_to_attack(free.ref))

        # Interaction: survives clearing goad / removing from combat.
        forced.goaded_by.clear()
        self.assertFalse(engine._current_attack_requirements(forced))
        engine.state.combat.attackers.pop(forced.object_id, None)
        self.assertTrue(engine.had_to_attack(forced))
        self.assertTrue(engine.state.combat.had_to_attack(forced.ref))

        # Replay / serialization round-trip preserves exact snapshot.
        encoded = engine.state.combat.to_dict()
        self.assertEqual([forced.ref], encoded["required_attackers"])
        self.assertEqual([forced_incarnation], encoded["required_attacker_identities"])
        restored = CombatState.from_dict(encoded)
        self.assertEqual((forced.ref,), restored.required_attackers)
        self.assertEqual((forced_incarnation,), restored.required_attacker_identities)
        self.assertTrue(restored.had_to_attack(forced.ref))
        self.assertFalse(restored.had_to_attack(free.ref))

        # CR 400.7 incarnation boundary: a blinked creature is a new object that
        # did not have to attack.
        forced.zone_change_counter += 1
        self.assertFalse(engine.had_to_attack(forced))

        # Next combat resets phase-local snapshot cleanly and omits empty keys.
        fresh = restored.fresh()
        self.assertEqual((), fresh.required_attackers)
        self.assertEqual((), fresh.required_attacker_identities)
        self.assertNotIn("required_attackers", fresh.to_dict())
        self.assertNotIn("required_attacker_identities", fresh.to_dict())

    def test_cr506_7_tapped_required_attacker_and_optional_pass(self):
        fixture = costs.CombatDeclarationCostTests
        # Required creature is tapped: automatic pass still snapshots CR 506.7.
        session = fixture.make_combat_session(self, 5060702)
        engine = session.engine
        tapped_req = fixture.creature(engine, "A", "TappedRequired", keywords=("Haste",))
        tapped_req.tapped = True
        engine.apply_effect({"op": "goad", "card": tapped_req.ref}, actor="B")
        engine._issue_attackers()
        self.assertTrue(engine.state.combat.attackers_declared)
        self.assertEqual((tapped_req.ref,), engine.state.combat.required_attackers)
        self.assertTrue(engine.had_to_attack(tapped_req))

        # No requirement: empty snapshot, omitted from serialized CombatState.
        session2 = fixture.make_combat_session(self, 5060703)
        engine2 = session2.engine
        tapped_opt = fixture.creature(engine2, "A", "TappedOptional", keywords=("Haste",))
        tapped_opt.tapped = True
        engine2._issue_attackers()
        self.assertTrue(engine2.state.combat.attackers_declared)
        self.assertEqual((), engine2.state.combat.required_attackers)
        self.assertFalse(engine2.had_to_attack(tapped_opt))
        self.assertNotIn("required_attackers", engine2.state.combat.to_dict())

    def test_cr506_7_rejects_malformed_snapshot_and_query_inputs(self):
        for bad in (
            [""],
            ["b", "a"],
            ["a", "a"],
            "a",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                CombatState(required_attackers=bad)
        with self.assertRaises(ValueError):
            CombatState().had_to_attack("")


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import copy
from types import SimpleNamespace
import unittest

from common import keep_all, load_assets, make_session, find_fixture_card
from quorune.errors import GameRuleError
from quorune.model import GameConfig, GameState
from quorune.semantics import SemanticProgram
from quorune.trigger_batches import (
    PendingTriggerBatch,
    PendingTriggerItem,
    TriggerBatchError,
    begin_pending_trigger_placement,
    complete_pending_trigger_group,
    create_pending_trigger_batch,
    equivalent_untargeted_trigger_refs,
    merge_pending_trigger_batch,
)
from quorune.trigger_processing import (
    collect_trigger_items,
    enqueue_trigger_batch,
)
from native_database_fixture import native_database_teardown


def trigger_payload(
    ref: str,
    controller: str,
    *,
    label: str | None = None,
    context: dict | None = None,
) -> dict:
    return {
        "stack_id": f"stack-{ref}",
        "ref": ref,
        "kind": "triggered_ability",
        "controller": controller,
        "label": label or ref,
        "visibility": ["A", "B", "C", "D"],
        "context": context or {},
    }


class TriggerBatchModelTests(unittest.TestCase):
    def test_identical_order_uses_exact_source_and_context_and_retains_copy_audit(self):
        program = SimpleNamespace(
            key="fixture:trigger", trust_level="trusted", requires_arbiter=False,
            handlers=(), target_schema=None, cost_schema=None,
            effects=({"op": "life", "player": "$controller", "delta": 1},),
            event_condition=None,
        )
        context = {"event": "permanent.enter", "source_logical_object_id": "source@2", "amount": 1}
        base = trigger_payload("S1", "A", label="Same ability", context=context)
        base.update(source_object_id="source", semantic_key=program.key)
        copy_row = {**base, "ref": "S2", "stack_id": "stack-S2",
                    "context": {**context, "additional_trigger_copy": 1,
                                "additional_trigger_source": {"schema_version": 1}}}
        first = PendingTriggerItem.from_dict(base)
        second = PendingTriggerItem.from_dict(copy_row)
        self.assertEqual(["S1", "S2"], equivalent_untargeted_trigger_refs((first, second), program))
        self.assertEqual(copy_row, second.to_dict())

        for changed in (
            {**copy_row, "source_object_id": "another-source"},
            {**copy_row, "context": {**context, "source_logical_object_id": "source@3"}},
            {**copy_row, "context": {**context, "amount": True}},
            {**copy_row, "context": {**context, "trigger_target_selection_pending": True}},
            {**copy_row, "context": {**context, "additional_trigger_copy": None}},
            {**copy_row, "targets": ["B"]},
            {**copy_row, "visibility": ["A"]},
        ):
            with self.subTest(changed=changed):
                self.assertIsNone(equivalent_untargeted_trigger_refs(
                    (first, PendingTriggerItem.from_dict(changed)), program,
                ))
        program.effects = ({"op": "life", "delta": "$context.additional_trigger_copy"},)
        self.assertIsNone(equivalent_untargeted_trigger_refs((first, second), program))
        program.effects = ({"op": "counter_stack", "target": "$stack"},)
        self.assertIsNone(equivalent_untargeted_trigger_refs((first, second), program))

    def test_identical_order_config_preserves_absence_for_old_replay(self):
        new = GameConfig().to_dict()
        self.assertEqual(2, new["identical_trigger_order_version"])
        self.assertEqual(1, GameConfig.from_dict({**new, "identical_trigger_order_version": 1}).identical_trigger_order_version)
        old = dict(new)
        old.pop("identical_trigger_order_version")
        restored = GameConfig.from_dict(old)
        self.assertIsNone(restored.identical_trigger_order_version)
        self.assertEqual(old, restored.to_dict())
        for invalid in (True, 0, 1.0, None):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                GameConfig.from_dict({**new, "identical_trigger_order_version": invalid})

    def test_pending_item_deep_freezes_caller_data(self):
        payload = trigger_payload(
            "S1",
            "A",
            context={"nested": {"values": [1, 2]}},
        )
        item = PendingTriggerItem.from_dict(payload)

        payload["controller"] = "B"
        payload["context"]["nested"]["values"].append(3)

        self.assertEqual("A", item.controller)
        self.assertEqual(
            [1, 2],
            item.to_dict()["context"]["nested"]["values"],
        )
        self.assertEqual(
            item,
            PendingTriggerItem.from_dict(
                {
                    "context": {"nested": {"values": [1, 2]}},
                    "visibility": ["A", "B", "C", "D"],
                    "label": "S1",
                    "controller": "A",
                    "kind": "triggered_ability",
                    "ref": "S1",
                    "stack_id": "stack-S1",
                }
            ),
        )

    def test_pending_item_rejects_malformed_nested_values(self):
        malformed_values = (
            {"targets": [4]},
            {"modes": [""]},
            {"visibility": ["A", "A"]},
            {"referred_object_ids": [""]},
            {"x_value": True},
        )
        for update in malformed_values:
            with self.subTest(update=update):
                payload = trigger_payload("S1", "A")
                payload.update(update)
                with self.assertRaises(TriggerBatchError):
                    PendingTriggerItem.from_dict(payload)

    def test_legacy_batch_shape_round_trips_to_versioned_shape(self):
        batch = create_pending_trigger_batch(
            batch_id="batch-1",
            ref="TB1",
            items=[trigger_payload("S1", "A")],
            apnap_order=("A", "B"),
            turn_sequence=3,
            priority_epoch=7,
        )
        legacy = batch.to_dict()
        legacy.pop("schema_version")

        restored = PendingTriggerBatch.from_dict(legacy)

        self.assertEqual(batch, restored)
        self.assertEqual(1, restored.to_dict()["schema_version"])

    def test_batch_deserialization_rejects_unknown_and_malformed_entries(self):
        valid = create_pending_trigger_batch(
            batch_id="batch-1",
            ref="TB1",
            items=[trigger_payload("S1", "A")],
            apnap_order=("A", "B"),
            turn_sequence=3,
            priority_epoch=7,
        ).to_dict()
        unknown = copy.deepcopy(valid)
        unknown["arbitrary"] = True
        malformed_item = copy.deepcopy(valid)
        malformed_item["groups"][0]["items"][0] = "not-a-mapping"
        malformed_started = copy.deepcopy(valid)
        malformed_started["placement_started"] = 1

        for value in (unknown, malformed_item, malformed_started):
            with self.subTest(value=value):
                with self.assertRaises(TriggerBatchError):
                    PendingTriggerBatch.from_dict(value)

    def test_batch_merges_only_before_placement_starts(self):
        batch = create_pending_trigger_batch(
            batch_id="batch-1",
            ref="TB1",
            items=[trigger_payload("S1", "A")],
            apnap_order=("A", "B", "C", "D"),
            turn_sequence=3,
            priority_epoch=7,
        )
        merged = merge_pending_trigger_batch(
            batch,
            [trigger_payload("S2", "B")],
            apnap_order=("A", "B", "C", "D"),
            priority_epoch=7,
        )
        self.assertIsNotNone(merged)
        assert merged is not None
        self.assertEqual(["A", "B"], [group.controller for group in merged.groups])

        started = begin_pending_trigger_placement(
            merged,
            apnap_order=("A", "B", "C", "D"),
        )
        assert started is not None
        self.assertTrue(started.placement_started)
        self.assertIsNone(
            merge_pending_trigger_batch(
                started,
                [trigger_payload("S3", "C")],
                apnap_order=("A", "B", "C", "D"),
                priority_epoch=7,
            )
        )
        placed, remaining = complete_pending_trigger_group(
            started,
            controller="A",
            refs=("S1",),
        )
        self.assertEqual(("S1",), tuple(item.ref for item in placed))
        self.assertIsNotNone(remaining)

    def test_inactive_controller_is_dropped_only_at_placement(self):
        batch = create_pending_trigger_batch(
            batch_id="batch-1",
            ref="TB1",
            items=[
                trigger_payload("S1", "A"),
                trigger_payload("S2", "B"),
            ],
            apnap_order=("A", "B"),
            turn_sequence=3,
            priority_epoch=7,
        )

        started = begin_pending_trigger_placement(
            batch,
            apnap_order=("A",),
        )

        assert started is not None
        self.assertEqual(("A",), started.apnap_order)
        self.assertEqual(("S1",), tuple(item.ref for item in started.items))


class UnifiedTriggerBatchIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_engine(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.stack.clear()
        engine.state.pending_trigger_batches.clear()
        engine.state.active_player = "A"
        return engine

    @staticmethod
    def card(engine, owner: str, name: str):
        return find_fixture_card(engine, owner, name)

    def test_committed_tap_and_stun_replacement_four_seats(self):
        from quorune.engine import CommanderEngine
        from quorune.tap_state import set_permanent_tapped

        base = self.make_engine(603205, players=4)
        base_state = copy.deepcopy(base.state.to_dict())

        def exercise():
            engine = CommanderEngine(
                base.card_db,
                GameState.from_dict(copy.deepcopy(base_state)),
                base.semantics,
            )
            source = self.card(engine, "A", "Sensei's Divining Top")
            for seat, event in (("B", "permanent.tap"), ("D", "permanent.untap")):
                engine.schedule_delayed_trigger(
                    controller=seat, event_kind=event, label=event,
                    condition={}, stack_template={"label": event},
                    once=False,
                )
            engine.move_card(
                source.object_id, "battlefield", controller="A", tapped=True,
                semantic_events=True, log=False,
            )
            self.assertTrue(source.tapped)

            def change(tapped):
                set_permanent_tapped(
                    engine, source.ref, actor="A", tapped=tapped, reason="instruction",
                )

            def pending():
                return [
                    (item.controller, item.label)
                    for batch in engine.state.pending_trigger_batches for item in batch.items
                ]

            self.assertEqual([], pending())
            change(True)
            self.assertEqual([], pending())
            source.counters["stun"] = 1
            change(False)
            self.assertTrue(source.tapped)
            self.assertEqual(0, source.counters.get("stun", 0))
            self.assertEqual([], pending())
            change(False)
            self.assertFalse(source.tapped)
            self.assertEqual([("D", "permanent.untap")], pending())
            change(False)
            change(True)
            change(True)
            self.assertCountEqual(
                [("B", "permanent.tap"), ("D", "permanent.untap")], pending(),
            )
            self.assertFalse(engine.state.stack)
            checkpoint = engine.state.to_dict()
            self.assertEqual(checkpoint, GameState.from_dict(checkpoint).to_dict())
            return [batch.to_dict() for batch in engine.state.pending_trigger_batches]

        self.assertEqual(exercise(), exercise())

    def test_simultaneous_tap_counts_each_changed_member_once(self):
        from quorune.tap_state import dispatch_tapped_cost_group, set_permanent_tapped

        engine = self.make_engine(603206, players=4)
        cards = [self.card(engine, "A", name) for name in ("Sensei's Divining Top", "Ichor Wellspring")]
        for card in cards:
            engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        for card, seat in zip(cards, ("B", "C")):
            engine.schedule_delayed_trigger(
                controller=seat, event_kind="permanent.tap", label=seat,
                condition={"card": card.ref}, stack_template={"label": seat}, once=False,
            )
            set_permanent_tapped(
                engine, card.ref, actor="A", tapped=True, reason="cost", semantic_events=False,
            )
        self.assertFalse(engine.state.pending_trigger_batches)
        dispatch_tapped_cost_group(engine, [cards[1], cards[0], cards[1]], reason="cost")
        batch, = engine.state.pending_trigger_batches
        self.assertEqual(["B", "C"], [group.controller for group in batch.groups])
        self.assertCountEqual(["B", "C"], [item.label for item in batch.items])
        self.assertFalse(engine.state.stack)

    def test_invalid_tap_transition_preserves_checkpoint(self):
        from quorune.tap_state import TapStateError, set_permanent_tapped

        engine = self.make_engine(603207, players=4)
        source = self.card(engine, "A", "Sensei's Divining Top")
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        for version, requested in ((1, 1), (True, True), (2, True)):
            with self.subTest(version=version, requested=requested):
                before = engine.state.to_dict()
                engine.state.tap_state_event_version = version
                with self.assertRaises(TapStateError):
                    set_permanent_tapped(
                        engine, source.ref, actor="A", tapped=requested, reason="invalid",
                    )
                self.assertIs(version, engine.state.tap_state_event_version)
                engine.state.tap_state_event_version = 1
                self.assertEqual(before, engine.state.to_dict())

    def test_repeated_actual_upkeep_and_skipped_boundary(self):
        from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec
        from quorune.turn_step_owner import TURN_STEPS

        engine = self.make_engine(603202, players=4)
        for seat in ("B", "D"):
            engine.schedule_delayed_trigger(
                controller=seat, event_kind="step.begin", label=seat,
                condition={"phase": "beginning", "step": "upkeep", "player": "A"},
                stack_template={"label": seat}, once=False,
            )

        def enter_boundary():
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            engine.state.priority_player = None
            engine.state.stack.clear()
            engine.state.phase_index = TURN_STEPS.index(("beginning", "upkeep"))
            engine._enter_step()
            return engine.state.step, [item.label for item in engine.state.stack]

        engine.turn_steps.schedule_skip("A", TurnSkipSpec(TurnBoundary.UPKEEP))
        self.assertEqual(("draw", []), enter_boundary())
        self.assertFalse(engine.state.scheduled_turn_skips)
        self.assertEqual(("upkeep", ["B", "D"]), enter_boundary())
        self.assertEqual(("upkeep", ["B", "D"]), enter_boundary())

    def test_two_additive_modifiers_make_three_enter_triggers(self):
        engine = self.make_engine(603204, players=4)
        for owner in ("A", "C"):
            modifier = self.card(engine, owner, "Panharmonicon")
            engine.move_card(modifier.object_id, "battlefield", controller="A", log=False)
        wellspring = self.card(engine, "A", "Ichor Wellspring")
        engine.move_card(
            wellspring.object_id, "battlefield", controller="A", semantic_events=True,
        )
        items = [
            item for batch in engine.state.pending_trigger_batches for item in batch.items
        ]
        printed = [
            item for item in items
            if item.get("source_object_id") == wellspring.object_id and item.get("semantic_key")
        ]
        self.assertEqual(3, len(printed))
        self.assertEqual(1, len({item["semantic_key"] for item in printed}))
        self.assertCountEqual(
            [0, 1, 2], [item["context"].get("additional_trigger_copy", 0) for item in printed],
        )
        self.assertFalse(engine.state.stack)

    def test_untap_cost_and_effect_share_only_committed_members(self):
        from quorune.tap_state import untap_all_creatures, untap_permanents_as_cost

        for cost in (False, True):
            with self.subTest(cost=cost):
                engine = self.make_engine(603208, players=4)
                cards = [self.card(engine, seat, "Marionette Apprentice") for seat in ("A", "C")]
                for card, observer in zip(cards, ("B", "D")):
                    engine.move_card(
                        card.object_id, "battlefield", controller="A", tapped=True, log=False,
                    )
                    engine.schedule_delayed_trigger(
                        controller=observer, event_kind="permanent.untap", label=observer,
                        condition={"card": card.ref}, stack_template={"label": observer},
                    )
                cards[0].counters["stun"] = 1
                if cost:
                    untap_permanents_as_cost(engine, cards, actor="A", reason="cost")
                else:
                    self.assertEqual(
                        [cards[1].ref], untap_all_creatures(engine, actor="A", reason="effect"),
                    )
                self.assertTrue(cards[0].tapped)
                self.assertFalse(cards[1].tapped)
                self.assertEqual(0, cards[0].counters.get("stun", 0))
                batch, = engine.state.pending_trigger_batches
                self.assertEqual(["D"], [item.controller for item in batch.items])
                self.assertFalse(engine.state.stack)

    def test_delayed_registration_during_dispatch_waits_for_next_event(self):
        from unittest.mock import patch

        engine = self.make_engine(603701, players=4)

        def create(*args, **kwargs):
            engine.schedule_delayed_trigger(
                controller="C", event_kind="test.later", condition={}, stack_template={}, label="Later",
            )

        with patch.object(engine, "_dispatch_semantic_event", side_effect=create):
            self.assertEqual([], collect_trigger_items(engine, "test.later", {}))
        self.assertTrue(engine.state.delayed_triggers[-1].active)
        item, = collect_trigger_items(engine, "test.later", {})
        self.assertEqual(("Later", "C"), (item.label, item.controller))
        self.assertEqual([], collect_trigger_items(engine, "test.later", {}))

    def test_delay_choice_rejects_cross_seat_without_consuming_any_match(self):
        from quorune.trigger_processing import TriggerProcessingOwner

        engine = self.make_engine(603702, players=4)
        owner = TriggerProcessingOwner(engine)
        turn = engine.state.turn_sequence
        def clock(seat, **scope):
            return engine.schedule_delayed_trigger(
                controller=seat, label="Observe", event_kind="test.matches", stack_template={},
                condition={"player": "D"}, **scope,
            )

        first = clock("B")
        second = clock("C")
        timed = clock("D", once=False, expires_turn_sequence=turn)
        events = ({"player": "D"}, {"player": "A"}, {"player": "D"})
        window = owner.delayed_event_window()
        before = engine.state.to_dict()
        for choice in (("B", 2), ("C", 1), ("C", False), ("C", 3), None):
            choices = {first.ref: ("B", 0)}
            if choice is not None:
                choices[second.ref] = choice
            with self.assertRaises(GameRuleError):
                owner.match_simultaneous_delays("test.matches", events, window=window, choices=choices)
            self.assertEqual(before, engine.state.to_dict())
        choices = {first.ref: ("B", 0), second.ref: ("C", 2)}
        expected = [(first.ref, 0), (second.ref, 2), (timed.ref, 0), (timed.ref, 2)]
        for state in (GameState.from_dict(before), engine.state):
            replay = TriggerProcessingOwner(SimpleNamespace(state=state))
            matches = replay.match_simultaneous_delays("test.matches", events, window=window, choices=choices)
            self.assertEqual(expected, [(trigger.ref, index) for trigger, index in matches])
        self.assertEqual([timed], owner.matching_delayed_triggers("test.matches", events[0]))
        engine.state.turn_sequence += 1
        self.assertEqual([], owner.matching_delayed_triggers("test.matches", events[0]))
        self.assertFalse(timed.active)

    def test_delayed_resolution_uses_stolen_spell_and_parent_ability_identity(self):
        from quorune.effect_runtime.delayed_trigger_results import _apply_delayed_trigger
        from quorune.model import StackItem
        from quorune.trigger_processing import TriggerProcessingOwner

        engine = self.make_engine(603703, players=4)
        source = self.card(engine, "A", "Sensei's Divining Top")
        from quorune.control_effects import gain_control_of_stack_spell
        from quorune.continuous_effect_state import ResolutionEffectSource

        from quorune.zone_transitions import ZoneTransitionOwner
        _zone_owner = ZoneTransitionOwner(engine)
        _zone_owner.remove_from_zone(source)
        _zone_owner.reset_zone_change(source, "stack")
        source.zone = "stack"
        source.controller = "A"
        original = source.logical_object_id
        spell = StackItem(
            "stack-fixture", "S901", "spell", "A", "Spell", card_object_id=source.object_id,
        )
        engine.state.stack.append(spell)
        gain_control_of_stack_spell(
            engine, stack_ref=spell.ref, actor="C",
            source=ResolutionEffectSource(stack_ref="S903"), reason="theft",
        )
        spell.context["currently_resolving"] = True
        effect = {"label": "Later", "event": "test.resolution", "condition": {"player": "controller"}}
        _apply_delayed_trigger(engine, effect, actor="C", operation="delayed_trigger", reason="spell")
        engine.state.stack.pop()
        engine.move_card(source.object_id, "battlefield", controller="B", log=False)
        self.assertNotEqual(original, source.logical_object_id)
        ability = StackItem(
            "ability-fixture", "S902", "activated_ability", "D", "Parent", source_object_id=source.object_id,
            context={"currently_resolving": True, "source_logical_object_id": original},
        )
        engine.state.stack.append(ability)
        _apply_delayed_trigger(engine, effect, actor="D", operation="delayed_trigger", reason="ability")
        engine.state.stack.pop()
        owner = TriggerProcessingOwner(engine)
        for seat in "AB":
            self.assertEqual([], owner.matching_delayed_triggers("test.resolution", {"player": seat}))
        for seat in "CD":
            delay, = owner.matching_delayed_triggers("test.resolution", {"player": seat})
            item = owner.materialize_delayed_trigger(delay)
            self.assertEqual((seat, source.object_id, original), (
                item.controller, item.source_object_id, item.context["source_logical_object_id"],
            ))

    def test_static_origin_rejects_declines_and_freezes_grantor(self):
        from quorune.trigger_processing import DelayedTriggerOrigin, TriggerProcessingOwner

        engine = self.make_engine(603704, players=4)
        source = self.card(engine, "A", "Sensei's Divining Top")
        engine.move_card(source.object_id, "battlefield", controller="B", log=False)
        owner = TriggerProcessingOwner(engine)
        kwargs = dict(label="Permission", event_kind="test.static", condition={}, stack_template={})
        before = engine.state.to_dict()
        for kind in ("permission", "replacement"):
            skipped = DelayedTriggerOrigin.static(source, kind=kind, committed=False)
            self.assertIsNone(owner.schedule_from_origin(skipped, **kwargs))
            frozen = DelayedTriggerOrigin.static(source, kind=kind, committed=True)
            with self.assertRaises(GameRuleError):
                owner.schedule_from_origin(frozen, controller="D", **kwargs)
        self.assertEqual(before, engine.state.to_dict())
        for kind in ("permission", "replacement"):
            origin = DelayedTriggerOrigin.static(source, kind=kind, committed=True)
            owner.schedule_from_origin(origin, **kwargs)
        engine.change_control(source.object_id, "C")
        self.assertEqual(["B", "B"], [
            trigger.controller for trigger in owner.matching_delayed_triggers("test.static", {"player": "D"})
        ])

    def test_two_pass_order_and_first_pending_batch_authority(self):
        from quorune.trigger_batches import SECONDARY_TRIGGER_CONTEXT
        from quorune.trigger_processing import begin_pending_trigger_batch, complete_trigger_order

        engine = self.make_engine(603705, players=4)
        values = [trigger_payload(f"{seat}{stage}", seat, context={SECONDARY_TRIGGER_CONTEXT: bool(stage)})
                  for stage in (1, 0) for seat in "DCBA"]
        values.append(trigger_payload("A2", "A"))
        batch = create_pending_trigger_batch(
            batch_id="first", ref="TB1", items=[PendingTriggerItem.from_dict(v) for v in values],
            apnap_order=engine.apnap_order(), turn_sequence=engine.state.turn_sequence,
            priority_epoch=engine.state.priority_epoch,
        )
        engine.state.pending_trigger_batches.append(batch)
        self.assertTrue(begin_pending_trigger_batch(engine))
        decision = engine.state.pending_decision
        self.assertEqual(["A"], decision.actors)
        self.assertEqual(["A0", "A2"], decision.continuation["trigger_refs"])
        self.assertEqual({"A"}, set(decision.payload_by_actor))
        from dataclasses import replace
        later = replace(engine.state.pending_trigger_batches[0], batch_id="later", ref="TB2")
        engine.state.pending_trigger_batches.append(later)
        unchanged = engine.state.to_dict()
        with self.assertRaises(GameRuleError):
            complete_trigger_order(engine, controller="A", values=["A0", "A2"],
                                   continuation={**decision.continuation, "trigger_batch_id": "later"})
        self.assertEqual(unchanged, engine.state.to_dict())
        engine.state.pending_trigger_batches.pop()
        before = engine.state.to_dict()
        for seat, refs in (("D", ["A0", "A2"]), ("A", ["A0", "A1"])):
            with self.assertRaises(GameRuleError):
                complete_trigger_order(engine, controller=seat, values=refs, continuation=decision.continuation)
            self.assertEqual(before, engine.state.to_dict())
        decision.responses["A"] = {"triggers": ["A2", "A0"]}
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._complete_trigger_order(decision)
        self.assertEqual(["A2", "A0", "B0", "C0", "D0", "A1", "B1", "C1", "D1"],
                         [item.ref for item in engine.state.stack])
        self.assertEqual("A", engine.state.priority_player)
        self.assertFalse(engine.state.pending_trigger_batches)
        self.assertEqual(before, GameState.from_dict(before).to_dict())

    def test_prior_observer_sees_control_loss_once_under_former_controller(self):
        engine = self.make_engine(603706, players=4)
        source = self.card(engine, "A", "Sensei's Divining Top")
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        engine.semantics.put(SemanticProgram(
            key=f"{source.oracle_id}:test:loss", label="Before loss", oracle_id=source.oracle_id,
            ability_id="test:loss", active_zone="battlefield", event="permanent.control_lost", effects=[],
        ))
        engine.change_control(source.object_id, "B")
        self.assertEqual("B", source.controller)
        engine.change_control(source.object_id, "B")
        engine._grant_priority("A")
        item, = engine.state.stack
        self.assertEqual(("A", "B"), (item.controller, item.context["new_controller"]))

    def test_co_phasing_source_observes_direct_and_indirect_departure(self):
        from quorune.attachments import attach_objects
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.phasing import PhaseTransition, _commit_phasing
        from quorune.phasing_model import PhasingRecord

        engine = self.make_engine(603707, players=4)
        source = self.card(engine, "A", "Sensei's Divining Top")
        other = self.card(engine, "C", "Sensei's Divining Top")
        for card in (source, other):
            engine.move_card(card.object_id, "battlefield", controller=card.owner, log=False)
        attach_objects(
            engine.state.cards, other, source,
            source_timestamp=other.zone_timestamp, players=engine.state.players,
        )
        engine.semantics.put(SemanticProgram(
            key=f"{source.oracle_id}:test:phase", label="Before phasing", oracle_id=source.oracle_id,
            ability_id="test:phase", active_zone="battlefield", event="permanent.phases_out", effects=[],
        ))
        root = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
        child = ContinuousObjectIdentity(other.object_id, other.logical_object_id)
        transitions = (
            PhaseTransition(root, PhasingRecord("A"), True),
            PhaseTransition(child, PhasingRecord("C", attached_object=root, indirect=True), True),
        )
        _commit_phasing(engine, transitions)
        batch, = engine.state.pending_trigger_batches
        self.assertEqual(["A", "C"], [group.controller for group in batch.groups])
        for group in batch.groups:
            self.assertCountEqual([(source.ref, False), (other.ref, True)], [
                (item.payload["context"]["card"], item.payload["context"]["indirect"]) for item in group.items
            ])
        before = engine.state.to_dict()
        with self.assertRaises(ValueError):
            _commit_phasing(engine, transitions)
        self.assertEqual(before, engine.state.to_dict())

    def test_semantic_and_delayed_occurrences_share_one_apnap_batch(self):
        engine = self.make_engine(60320)
        source = self.card(engine, "A", "Sensei's Divining Top")
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        engine.semantics.put(
            SemanticProgram(
                key=f"{source.oracle_id}:test:unified-trigger-batch",
                label="Static-source occurrence",
                oracle_id=source.oracle_id,
                ability_id="test:unified-trigger-batch",
                active_zone="battlefield",
                event="test.trigger.batch",
                effects=[],
            )
        )
        engine.schedule_delayed_trigger(
            controller="B",
            label="Delayed occurrence",
            event_kind="test.trigger.batch",
            condition={"player": "A"},
            stack_template={"label": "Delayed occurrence"},
        )

        occurrences = collect_trigger_items(
            engine,
            "test.trigger.batch",
            {"player": "A"},
        )
        enqueue_trigger_batch(engine, occurrences)

        self.assertEqual(2, len(occurrences))
        self.assertEqual(1, len(engine.state.pending_trigger_batches))
        batch = engine.state.pending_trigger_batches[0]
        self.assertEqual(
            ["A", "B"],
            [group.controller for group in batch.groups],
        )
        self.assertEqual(
            {"Static-source occurrence", "Delayed occurrence"},
            {item.label for item in batch.items},
        )

        checkpoint = engine.state.to_dict()
        restored = GameState.from_dict(checkpoint)
        self.assertEqual(checkpoint, restored.to_dict())

        engine._grant_priority("A")

        self.assertEqual(
            ["Static-source occurrence", "Delayed occurrence"],
            [item.label for item in engine.state.stack],
        )
        self.assertEqual("A", engine.state.priority_player)
        self.assertFalse(engine.state.pending_trigger_batches)

    def test_malformed_checkpoint_batch_fails_without_mutating_live_state(self):
        engine = self.make_engine(60321)
        before = engine.state.to_dict()
        malformed = copy.deepcopy(before)
        malformed["pending_trigger_batches"] = [
            {
                "schema_version": 1,
                "batch_id": "batch-1",
                "ref": "TB1",
                "apnap_order": ["A", "B"],
                "groups": [None],
                "turn_sequence": 1,
                "priority_epoch": 1,
                "placement_started": False,
            }
        ]

        with self.assertRaises(TriggerBatchError):
            GameState.from_dict(malformed)

        self.assertEqual(before, engine.state.to_dict())

    def test_same_controller_uses_one_order_continuation_for_all_sources(self):
        engine = self.make_engine(60322)
        source = self.card(engine, "A", "Sensei's Divining Top")
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        engine.semantics.put(
            SemanticProgram(
                key=f"{source.oracle_id}:test:unified-trigger-order",
                label="Static-source occurrence",
                oracle_id=source.oracle_id,
                ability_id="test:unified-trigger-order",
                active_zone="battlefield",
                event="test.trigger.order",
                effects=[],
            )
        )
        engine.schedule_delayed_trigger(
            controller="A",
            label="Delayed occurrence",
            event_kind="test.trigger.order",
            condition={},
            stack_template={"label": "Delayed occurrence"},
        )
        occurrences = collect_trigger_items(
            engine,
            "test.trigger.order",
            {},
        )
        by_label = {item.label: item.ref for item in occurrences}
        enqueue_trigger_batch(engine, occurrences)

        engine._grant_priority("A")

        decision = engine.state.pending_decision
        assert decision is not None
        self.assertEqual("trigger.order", decision.kind)
        self.assertEqual(
            {"trigger_batch_id", "trigger_refs"},
            set(decision.continuation),
        )
        self.assertNotIn("trigger_ids", decision.continuation)
        self.assertNotIn("groups", decision.continuation)
        self.assertTrue(
            engine.state.pending_trigger_batches[0].placement_started
        )
        checkpoint = engine.state.to_dict()
        self.assertEqual(checkpoint, GameState.from_dict(checkpoint).to_dict())

        decision.responses["A"] = {
            "triggers": [
                by_label["Delayed occurrence"],
                by_label["Static-source occurrence"],
            ]
        }
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._complete_trigger_order(decision)

        self.assertEqual(
            ["Delayed occurrence", "Static-source occurrence"],
            [item.label for item in engine.state.stack],
        )
        self.assertFalse(engine.state.pending_trigger_batches)

    def test_draw_order_labels_show_the_different_seats_without_changing_recorded_choices(self):
        from quorune.model import StackItem
        from quorune.session import _state_projector

        engine = self.make_engine(60331, players=4)
        enqueue_trigger_batch(engine, [
            StackItem.from_dict(trigger_payload(
                f"S{index}", "A", label="Draw trigger", context={"event": "card.drawn", "player": drawer},
            ))
            for index, drawer in enumerate(("B", "C"), start=1)
        ])
        engine._grant_priority("A")
        decision = engine.state.pending_decision
        self.assertEqual("trigger.order", decision.kind)
        projector = _state_projector(self.db, engine)
        projected = projector._decision("pilot:A")
        self.assertEqual(
            {"Seat B drew a card · Draw trigger", "Seat C drew a card · Draw trigger"},
            {option["label"] for option in projected["legal_actions"][0]["form"]["fields"][0]["options"]},
        )
        self.assertEqual(
            {"Draw trigger"}, {row["label"] for row in decision.payload_by_actor["A"]["triggers"]},
        )
        self.assertIsNone(projector._decision("pilot:B"))

    def test_historical_semantic_batch_continuation_is_explicitly_compatible(self):
        engine = self.make_engine(60323)
        first = PendingTriggerItem.from_dict(
            trigger_payload("S-historical-1", "A", label="First")
        )
        second = PendingTriggerItem.from_dict(
            trigger_payload("S-historical-2", "A", label="Second")
        )
        engine.state.pending_trigger_batches.append(
            begin_pending_trigger_placement(
                create_pending_trigger_batch(
                    batch_id="historical-batch",
                    ref="TB-historical",
                    items=(first, second),
                    apnap_order=("A", "B"),
                    turn_sequence=engine.state.turn_sequence,
                    priority_epoch=engine.state.priority_epoch,
                ),
                apnap_order=("A", "B"),
            )
        )
        decision = SimpleNamespace(
            actors=["A"],
            responses={
                "A": {
                    "triggers": ["S-historical-2", "S-historical-1"]
                }
            },
            continuation={
                "semantic_trigger_batch_id": "historical-batch",
                "trigger_refs": ["S-historical-1", "S-historical-2"],
            },
        )

        engine._complete_trigger_order(decision)

        self.assertEqual(["Second", "First"], [item.label for item in engine.state.stack])

    def test_historical_delayed_order_validates_tree_before_stack_mutation(self):
        engine = self.make_engine(60324)
        first = engine.schedule_delayed_trigger(
            controller="A",
            label="Historical first",
            event_kind="test.historical",
            condition={},
            stack_template={"label": "Historical first"},
        )
        second = engine.schedule_delayed_trigger(
            controller="A",
            label="Historical second",
            event_kind="test.historical",
            condition={},
            stack_template={"label": "Historical second"},
        )
        before = engine.state.to_dict()
        malformed = SimpleNamespace(
            actors=["A"],
            responses={"A": {"triggers": [second.ref, first.ref]}},
            continuation={
                "groups": [
                    {
                        "controller": "B",
                        "trigger_ids": ["missing-trigger"],
                    }
                ],
                "after": "grant_priority",
                "trigger_ids": [first.trigger_id, second.trigger_id],
            },
        )

        with self.assertRaises(GameRuleError):
            engine._complete_trigger_order(malformed)
        self.assertEqual(before, engine.state.to_dict())

        compatible = SimpleNamespace(
            actors=["A"],
            responses={"A": {"triggers": [second.ref, first.ref]}},
            continuation={
                "groups": [],
                "after": "grant_priority",
                "trigger_ids": [first.trigger_id, second.trigger_id],
            },
        )
        engine._complete_trigger_order(compatible)

        self.assertEqual(
            ["Historical second", "Historical first"],
            [item.label for item in engine.state.stack],
        )


if __name__ == "__main__":
    unittest.main()

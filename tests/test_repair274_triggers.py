import unittest
from copy import copy
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.errors import GameRuleError, StateInvariantError
from quorune.rules.entrant_x_reflexive import (
    ENTRANT_X_DEPENDENCIES, ENTRANT_X_COUNTER_CONTEXT, entrant_x_condition, entrant_x_effect,
)
from quorune.semantic_choices.completed_choice import _intent_data, _restore
from quorune.semantic_choices.entrant_x_reflexive import complete_entrant_x_payment
from quorune.semantic_runtime.stack_execution import execute_stack_intent
from quorune.trigger_processing import TriggerProcessingOwner, collect_trigger_items, dispatch_prior_event
from quorune.trigger_targeting import begin_pending_trigger_target_selection
from quorune.zone_trigger_processing import capture_zone_trigger_snapshot
from tests import test_impl255_28 as reflexive
from tests.test_trigger_targeting import _Host, _item


class TriggerRepairTests(unittest.TestCase):
    def test_payment_receipts(self):
        for amount in (0, 5):
            fixture = reflexive.ReflexiveDispatchTests()
            fixture.setUp()
            host, parent = fixture.host, fixture.parent
            parent.semantic_key = "entry"
            parent.context.update(to="battlefield", types=["creature"], card="C1",
                                  card_object_identity="entered", card_zone_change_counter=1)
            host.semantics["entry"] = NS(
                effects=(entrant_x_effect(),), handlers=(), event="creature.enter",
                active_zone="battlefield", cost_schema=None, target_schema=None,
                event_condition=entrant_x_condition(), capability_dependencies=ENTRANT_X_DEPENDENCIES,
            )
            host.semantic_program_is_current_trusted = lambda p: p is host.semantics["entry"]
            frame = NS(stack_ref="S0", semantic_frame=NS(controller="B"), note="",
                       effect={**entrant_x_effect(), "player": "B", "_payable_x": 5})
            self.assertFalse(complete_entrant_x_payment(frame, {"pay": False}, host).intents)
            intent = complete_entrant_x_payment(frame, {"pay": True, "x": amount}, host).intents[-1]
            self.assertEqual(("S0/entrant-x",), intent.payment_receipts)
            self.assertNotIn("payment_receipts", _intent_data(replace(intent, payment_receipts=None)))
            restored = type(intent)(**_restore(_intent_data(intent)))
            for invalid in ((), intent.payment_receipts * 2, ("S2/entrant-x",)):
                with self.assertRaises(ValueError):
                    replace(intent, payment_receipts=invalid)
            host.state.stack.append(copy(parent))
            with self.assertRaises(GameRuleError):
                execute_stack_intent(host, restored)
            host.state.stack.pop()
            self.assertEqual(("B", "S1"), execute_stack_intent(host, restored))
            batch, = host.state.pending_trigger_batches
            item, = batch.groups[0].items
            self.assertEqual(amount, item.to_dict()["context"][ENTRANT_X_COUNTER_CONTEXT]["paid_x"])
            self.assertNotIn("S0/entrant-x", repr(batch.to_dict()))

    def test_repair274_triggers_TriggerRepairTests_snapshot(self):
        host = NS(state=NS())
        card = NS(object_id="C1", controller="A", zone="battlefield", phased_out=False)
        snapshot = capture_zone_trigger_snapshot(host, [card, card], capture_lki=False)
        card.controller, card.phased_out = "B", True
        observer, = snapshot.sources
        self.assertEqual(("A", False), (observer.controller, observer.phased_out))
        with self.assertRaises(StateInvariantError):
            capture_zone_trigger_snapshot(host, [card, copy(card)], capture_lki=False)
        with patch("quorune.trigger_discovery.dispatch_semantic_event") as emit:
            for event in ("permanent.phases_out", "permanent.control_lost"):
                dispatch_prior_event(host, None, event, {})
                dispatch_prior_event(host, snapshot, event, {})
                self.assertIs(snapshot.sources, emit.call_args.kwargs["sources"])
            self.assertEqual(2, emit.call_count)

    def test_target_binding(self):
        stale, legal = _item("S1", "secret"), _item("S2", "ok")
        host = _Host([stale, legal], {"ok": {"legal_refs": ["A"], "count": 1}})
        stale.context["target_schema_override"] = {}
        stale.context["trigger_target_selection_pending"] = 1
        def begin():
            return begin_pending_trigger_target_selection(host, decision_role="pilot", log_reason_field="reason")
        with self.assertRaises(GameRuleError):
            begin()
        self.assertFalse(host.permissions.issued or host.logs)
        stale.context["trigger_target_selection_pending"] = True
        self.assertTrue(begin())
        self.assertEqual([legal], host.state.stack)
        self.assertEqual(["B"], host.permissions.issued[0]["actors"])

    def test_delayed_identity(self):
        host = NS(state=NS(turn_sequence=1, delayed_triggers=[], cards={}), seats=("A", "B"),
                  _next_ref=lambda kind: kind+"1", _stable_runtime_id=lambda kind, ref: kind+ref,
                  _semantic_pause_annotation=lambda: None, _log=lambda *a, **kw: None,
                  _dispatch_semantic_event=lambda *a, **kw: None)
        owner = TriggerProcessingOwner(host)
        delay = owner.schedule_delayed_trigger(controller="A", label="Later", event_kind="life.gained",
                                               condition={"player": "A"}, stack_template={})
        host.state.delayed_triggers.append(copy(delay))
        with self.assertRaises(GameRuleError):
            collect_trigger_items(host, "life.gained", {"player": "A"})
        self.assertTrue(delay.active)
        host.state.delayed_triggers.pop()
        self.assertFalse(collect_trigger_items(host, "life.gained", {"player": "B"}))
        item, = collect_trigger_items(host, "life.gained", {"player": "A"})
        self.assertEqual(delay.ref, item.context["delayed_trigger_ref"])
        self.assertFalse(collect_trigger_items(host, "life.gained", {"player": "A"}))

    def test_replayed_payment(self):
        from quorune.semantic_choices import completed_choice as codec
        from quorune.semantic_choices.model import SemanticChoiceError
        frame = NS(stack_ref="S0", semantic_frame=NS(controller="B"), note="", to_dict=lambda: {},
                   effect={**entrant_x_effect(), "player": "B", "_payable_x": 3})
        response = {"pay": True, "x": 3}
        completion = complete_entrant_x_payment(frame, response, NS(active_seats=("A", "B")))
        saved = codec.encode_remaining_completion(frame, "B", response, completion, 1)
        with patch("quorune.semantic_choices.defaults.default_semantic_choice_registry") as registry:
            registry.return_value.decode_continuation.return_value = None, frame
            self.assertEqual(3, codec.decode_remaining_completion(saved)[3].intents[0].paid_mana)
            with self.assertRaises(SemanticChoiceError):
                codec.decode_remaining_completion({**saved, "intents": saved["intents"] * 2})
            with self.assertRaises(SemanticChoiceError):
                codec.decode_remaining_completion({**saved, "response": {"pay": True, "x": 1}})

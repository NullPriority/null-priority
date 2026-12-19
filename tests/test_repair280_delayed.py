import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.model import StackItem, DelayedTrigger
from quorune.rules.entrant_x_reflexive import entrant_x_effect
from quorune.semantic_choices import completed_choice as codec
from quorune.semantic_choices.entrant_x_reflexive import complete_entrant_x_payment
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.trigger_processing import DelayedTriggerOrigin


class DelayedTests(unittest.TestCase):
    def test_repair280_delayed_DelayedTests_quote(self):
        frame = NS(stack_ref="S0", semantic_frame=NS(controller="B"), note="", to_dict=lambda: {},
                   effect={**entrant_x_effect(), "player": "B", "_payable_x": 3})
        with patch("quorune.semantic_choices.defaults.default_semantic_choice_registry") as registry:
            registry.return_value.decode_continuation.return_value = None, frame
            for x in (0, 3):
                response = {"pay": True, "x": x}
                completed = complete_entrant_x_payment(frame, response, NS(active_seats=("A", "B")))
                saved = codec.encode_remaining_completion(frame, "B", response, completed, int(x > 0))
                self.assertEqual(completed.intents[-1], codec.decode_remaining_completion(saved)[3].intents[0])
                for change in (dict(repeat_effect=True), dict(prepend_effects=[{"op": "draw"}]),
                               dict(actor="A"), dict(response={"pay": False})):
                    with self.assertRaises(SemanticChoiceError):
                        codec.decode_remaining_completion({**saved, **change})
            frame.effect["_payable_x"] = 2
            with self.assertRaises(SemanticChoiceError):
                codec.decode_remaining_completion(saved)

    def test_unless(self):
        from tests.test_fixed_optional_mana_payment_triggers import BoundEventPaymentRuntimeTests as Fixture
        from quorune.engine import TURN_STEPS

        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        fixture = Fixture()
        session = fixture.session(332177)
        source = fixture.add(session.engine, "Force of Nature")
        state = session.state
        state.started = True
        state.active_player = "A"
        state.phase_index = TURN_STEPS.index(("beginning", "upkeep"))
        session.engine._enter_step()
        session.engine.pump()
        self.assertEqual([source.object_id], [item.source_object_id for item in state.stack])
        self.assertEqual("priority", state.pending_decision.kind)
        self.assertFalse(state.players["A"].mana_pool.get("G"))
        state.players["A"].mana_pool.update(G=4)
        fixture.checkpoint(session)
        self.assertEqual("semantic.choice", fixture.resolve(session).kind)
        session = fixture.replay(session, load=True)
        self.assertTrue(session.act("pilot:A", {"action_id": "choose", "pay": True}).ok)
        self.assertIsNone(fixture.resolve(session))
        self.assertEqual(40, session.state.players["A"].life)
        self.assertFalse(session.state.players["A"].mana_pool.get("G"))

    def test_draws(self):
        from tests.test_repair279_delayed import ReceiptTests
        f = ReceiptTests()
        f.setUp()
        parent = StackItem("one", "P", "activated_ability", "B", "Parent", source_object_id="oid",
                           context={"currently_resolving": True, "source_logical_object_id": "old"})
        f.state.stack.append(parent)
        template = {"context": {"dynamic_effects": [{"op": "draw", "count": "$x"},
                                                    {"op": "draw", "count": 2}]}}
        for parent.x_value in (4, 0):
            f.apply(stack=template)
        f.state.stack.clear()
        f.state.cards.clear()
        for row, x in zip(reversed(f.state.delayed_triggers), (0, 4), strict=True):
            item = f.owner.materialize_delayed_trigger(DelayedTrigger.from_dict(row.to_dict()))
            self.assertEqual([x, 2], [e["count"] for e in item.context["dynamic_effects"]])

    def test_static(self):
        from tests.test_repair279_delayed import ReceiptTests
        for kind in ("replacement", "permission"):
            f = ReceiptTests()
            f.setUp()
            f.source.zone = "battlefield"
            skipped = DelayedTriggerOrigin.static(f.source, kind=kind, committed=False)
            self.assertIsNone(f.owner.schedule_from_origin(skipped, **f.args))
            f.host._next_ref.assert_not_called()
            origin = DelayedTriggerOrigin.static(f.source, kind=kind, committed=True)
            f.source.controller = "C"
            f.source.logical_object_id = "new"
            f.owner.schedule_from_origin(origin, **f.args)
            f.state.cards.clear()
            f.check_receipt()

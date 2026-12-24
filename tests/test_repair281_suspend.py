import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from quorune.engine import CommanderEngine
from quorune.rules import entry_cast_information as entry
from quorune.semantic_choices.completed_choice import choice_parent, resume_completed_choice
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.spell_mana_counts import SpellManaSpentCounts
from quorune.stack_resolution import ResolutionCompleted


class ResolutionTests(unittest.TestCase):
    def test_parent_below_children_and_changed_controller(self):
        item = NS(ref="S1", controller="B")
        stack = [item, NS(ref="S3"), NS(ref="S2")]
        host = NS(state=NS(stack=stack), _validate_semantic_frame=Mock())
        frame = NS(controller="B", to_dict=lambda: {"stack_object": "S1"})
        continuation = NS(stack_ref="S1", semantic_frame=frame)
        self.assertIs(choice_parent(host, continuation), item)
        host._validate_semantic_frame.assert_called_once_with(frame.to_dict(), item)
        for invalid in ([*stack, item], stack[1:], [NS(ref="S1", controller="A")]):
            host.state.stack = invalid
            with patch("quorune.semantic_choices.completed_choice.decode_remaining_completion",
                       return_value=(continuation, "C", {}, None)), self.assertRaises(SemanticChoiceError):
                resume_completed_choice(host, {"kind": "prepared_semantic_request"})
        self.assertEqual(1, host._validate_semantic_frame.call_count)

    def test_payment_roundtrip_and_blink(self):
        card = NS(object_id="card", logical_object_id="card@2", zone="stack", owner="A")
        payment = SpellManaSpentCounts.from_payment(card, {"W": 2, "G": 1})
        item = NS(ref="S1", kind="spell", card_object_id="card", mana_spent_counts=payment,
                  context={"mana_spent_total": 3, "cast_origin": "hand"})
        history = NS(schema_version=1, turn_sequence=1, events=(
            NS(kind="spell_cast", actor="A", origin="hand", object_incarnation="card@2"),
        ))
        host = NS(state=NS(cards={"card": card}, players={"A": None}, stack=[item],
                           turn_history=history, turn_sequence=1))
        receipt = entry.CastSpellReceipt("A", "hand", "A", "S1", "card@2")
        departure = NS(origin="stack", logical_object_id="card@2")
        with patch("quorune.rules.unpaid_creature_entry.reader_present", return_value=True), \
                patch.object(entry, "capture_stack_cast_receipt", return_value=receipt):
            with entry.resolving_entry_cast_information(host, item):
                card.zone, card.logical_object_id = "battlefield", "card@3"
                wire = entry.information_for_committed_entry(host, card, departure)
                info = entry.EntryCastInformation.from_dict(wire)
                self.assertTrue(info.was_paid_with("G", source=info.source))
                self.assertFalse(info.was_paid_with("R", source=info.source))
                departure.logical_object_id = "card@4"
                with self.assertRaises(ValueError):
                    entry.information_for_committed_entry(host, card, departure)
                card.logical_object_id = "card@5"
                departure.origin = "exile"
                blink = entry.EntryCastInformation.from_dict(
                    entry.information_for_committed_entry(host, card, departure))
                self.assertFalse(blink.was_paid_with("G", source=blink.source))
                with self.assertRaises(ValueError):
                    info.was_paid_with("G", source=blink.source)
            self.assertIsNone(entry._RESOLVING_ENTRY.get())

    def test_planeswalk_dispatch_after_pop_only(self):
        from tests import test_repair274_planar as planar

        f = planar.PlanarRepair()
        f.setUp()
        f.state.planar_table = f.table
        with patch(planar.rolls.SAMPLE, return_value=2):
            table, staged = f.table.forced(f.host, f.a)
        item = staged.state.stack[-1]
        seen = []
        host = NS(state=staged.state, _revalidate_resolution_targets=Mock(return_value=False),
                  semantics=NS(programs_for_event=lambda name: name == "stack.resolved"),
                  _semantic_event_sources=lambda **kwargs: (),
                  _dispatch_semantic_event=lambda name, data, **kwargs:
                  seen.append((name, data["stack_ref"], len(staged.state.stack),
                               staged.state.planar_table.events[-1].resolved)))
        CommanderEngine._begin_resolve_item(host, item, [], None)
        self.assertEqual([], seen)
        self.assertIs(table, staged.state.planar_table)
        host._revalidate_resolution_targets.return_value = True
        CommanderEngine._begin_resolve_item(host, item, [], None)
        self.assertEqual([("stack.resolved", item.ref, 0, True)], seen)

    def test_merge_dispatch_after_composition(self):
        from tests import test_mutate_cast_native as native

        class Fixture(native.MutateCastNativeTests):
            pass

        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        fixture = Fixture()
        session, root, source, *_ = fixture.scene(2816003)
        spell = fixture.mutate(session, source, root)
        seen = []

        def observe(event, host):
            if event.stack_ref == spell.ref:
                seen.append((event.controller, source.object_id in host.state.cards,
                             host.state.cards[root.object_id].permanent_composition.topology.mutation_count))

        with patch.object(ResolutionCompleted, "dispatch", observe):
            fixture.choose_merge(session, "bottom")
        self.assertEqual([("A", False, 1)], seen)

    def test_saved_reflexive_cannot_duplicate_or_redirect_payment(self):
        from quorune.reflexive_trigger_model import QueueReflexiveTriggerIntent, ReflexiveTriggerProgram
        from quorune.semantic_choices import completed_choice as codec
        from quorune.semantic_choices.model import SemanticChoiceCompletion

        child = ReflexiveTriggerProgram(({"op": "gain_life", "amount": 1},), None, ("gain_life",))
        intent = QueueReflexiveTriggerIntent("B", "S0", child.to_dict())
        frame = NS(stack_ref="S0", semantic_frame=NS(controller="B"), to_dict=lambda: {},
                   effect={"_choice_actor": "B", "_parent_stack_ref": "S0",
                           "reflexive_program": child.to_dict()})
        saved = codec.encode_remaining_completion(
            frame, "B", {"pay": True}, SemanticChoiceCompletion(intents=(intent,)), 0)
        with patch("quorune.semantic_choices.defaults.default_semantic_choice_registry") as registry:
            registry.return_value.decode_continuation.return_value = None, frame
            self.assertEqual((intent,), codec.decode_remaining_completion(saved)[3].intents)
            for change in (dict(actor="A"), dict(intents=saved["intents"] * 2),
                           dict(repeat_effect={}), dict(prepend_effects=[{"op": "draw"}])):
                with self.assertRaises(SemanticChoiceError):
                    codec.decode_remaining_completion({**saved, **change})
            frame.stack_ref = "S1"
            with self.assertRaises(SemanticChoiceError):
                codec.decode_remaining_completion(saved)

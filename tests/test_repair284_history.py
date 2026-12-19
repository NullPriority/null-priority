import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from quorune.errors import GameRuleError
from quorune.model import DelayedTrigger, StackItem
from quorune.trigger_processing import pin_resolving_spell_departure, place_trigger_items, validate_delayed_receipt


class HistoryTests(unittest.TestCase):
    def setUp(self):
        from tests.test_repair279_delayed import ReceiptTests
        self.f = ReceiptTests()
        self.f.setUp()

    def test_departed_spell(self):
        from quorune.continuous_effect_state import ResolutionEffectSource

        f = self.f
        f.source.is_spell_copy = False
        item = StackItem("one", "P", "spell", "B", "Spell", card_object_id="oid",
                         context={"currently_resolving": True})
        f.state.stack.append(item)
        pin_resolving_spell_departure(f.host, f.source)
        f.source.zone, f.source.logical_object_id, f.source.controller = "graveyard", "new", "A"
        f.state.stack[:] = [StackItem.from_dict(item.to_dict())]
        with self.assertRaises(GameRuleError):
            f.apply(_runtime_source=ResolutionEffectSource("P", "oid", "new", "C1").to_dict())
        f.host._next_ref.assert_not_called()
        f.apply(_runtime_source=ResolutionEffectSource("P", "oid", "old", "C1").to_dict())
        f.state.cards.clear()
        row = DelayedTrigger.from_dict(f.state.delayed_triggers[0].to_dict())
        delay = f.owner.materialize_delayed_trigger(row)
        self.assertEqual(("B", "oid", "old"), (delay.controller, delay.source_object_id,
                                                delay.context["source_logical_object_id"]))

    def test_repair284_history_HistoryTests_permission(self):
        from quorune.rules import classic_flash as flash
        from quorune.rules.action_proposals import freeze_json

        f = self.f
        f.source.is_spell_copy = False
        f.source.zone_change_counter = 1
        f.state.permanent_entry_identity_version = None
        proposal = SimpleNamespace(details=freeze_json({}), seat="A", face=None)
        self.assertIsNone(flash.commit_classic_flash_permission(f.host, proposal, f.source))
        f.host._next_ref.assert_not_called()
        proposal.details = freeze_json({flash.CLASSIC_FLASH_MARK: flash.ClassicFlashCastMark().to_dict()})
        with patch.object(flash, "has_classic_flash_permission", return_value=True):
            row = flash.commit_classic_flash_permission(f.host, proposal, f.source)
        f.source.controller, f.source.logical_object_id = "C", "next"
        self.assertEqual(("B", "oid", "old"), (row.controller, row.source_object_id, row.source_logical_object_id))

    def test_rebound(self):
        import quorune.cast_lifecycles as lifecycle
        from quorune.rules.staged_cast_lifecycles import resolve_rebound_cast_trigger
        from tests.test_recovered265_01 import KeywordIdentityTests

        f = self.f
        spec = KeywordIdentityTests.lifecycle("Rebound")
        f.source.zone, f.source.logical_object_id, f.source.controller = "exile", "oid@3", "A"
        f.source.printed_name, f.source.object_kind = "Spell", "card"
        item = StackItem("one", "P", "spell", "B", "Spell", card_object_id="oid",
                         context={"rebound_from_hand": True})
        def finish(source):
            lifecycle._complete_rebound_resolution(
                f.host, item=item, card=f.source, spec=spec, resolved_logical_object_id=source,
                applied_replacement_effect_ids=[lifecycle.fixed_cast_lifecycle_replacement_effect_id(spec.kind, "oid@2")],
            )
        finish("oid@1")
        f.host._next_ref.assert_not_called()
        finish("oid@2")
        row = DelayedTrigger.from_dict(f.state.delayed_triggers[0].to_dict())
        trigger = f.owner.materialize_delayed_trigger(row)
        self.assertEqual(("B", "oid@2", "oid@3"), (trigger.controller, trigger.context["source_logical_object_id"],
                                                   trigger.context["rebound_exile_identity"]))
        validate_delayed_receipt(f.state, trigger)
        f.host._one_shot_exile_cast_options = Mock(return_value=({"id": "cast"},))
        f.host._begin_one_shot_exile_cast_choice = Mock()
        f.host._finish_one_shot_exile_cast_resolution = Mock()
        resolve_rebound_cast_trigger(f.host, trigger)
        f.host._begin_one_shot_exile_cast_choice.assert_called_once()
        f.source.logical_object_id = "oid@5"
        resolve_rebound_cast_trigger(f.host, trigger)
        f.host._finish_one_shot_exile_cast_resolution.assert_called_once()
        trigger.context["rebound_exile_identity"] = "oid@5"
        with self.assertRaises(GameRuleError):
            validate_delayed_receipt(f.state, trigger)

    def test_repair284_history_HistoryTests_placement(self):
        f = self.f
        f.state.players = {seat: SimpleNamespace(in_game=seat != "B") for seat in f.host.seats}
        group = [StackItem(seat, "S" + seat, "triggered_ability", seat, "Trigger").to_dict()
                 for seat in ("C", "B", "A")]
        group[-1]["context"]["trigger_target_selection_pending"] = 1
        with self.assertRaises(GameRuleError):
            place_trigger_items(f.host, group)
        self.assertFalse(f.state.stack)
        f.host._log.assert_not_called()
        group[-1]["context"]["trigger_target_selection_pending"] = True
        place_trigger_items(f.host, group)
        self.assertEqual(["C", "A"], [x.controller for x in f.state.stack])
        self.assertEqual(["C", "A"], [call.args[0] for call in f.host._log.call_args_list])

    def test_recurring(self):
        from tests.test_paradigm_rules import ParadigmRecurringOwnerTests, RetainedSpellCopySnapshotTests
        from quorune.rules.paradigm import schedule_paradigm_resolution

        f = self.f
        host, original = ParadigmRecurringOwnerTests().host()
        card = host.state.cards["physical"]
        card.object_id, card.logical_object_id = "physical", "physical@2"
        card.ref = "physical-ref"
        card.controller, card.is_spell_copy = "A", False
        host.state.stack = [StackItem("one", original.ref, "spell", "A", "Lesson", card_object_id="physical",
                                     semantic_key=original.semantic_key, context={"currently_resolving": True})]
        host.state.delayed_triggers = []
        host.state.turn_sequence = 2
        host._next_ref, host._stable_runtime_id, host._log = f.host._next_ref, f.host._stable_runtime_id, f.host._log
        values = dict(RetainedSpellCopySnapshotTests().snapshot().characteristics)
        with patch("quorune.token_copy_faces.spell_copy_characteristics", return_value=values):
            with self.assertRaises(GameRuleError):
                schedule_paradigm_resolution(host, StackItem.from_dict(host.state.stack[0].to_dict()))
            host._next_ref.assert_not_called()
            schedule_paradigm_resolution(host, host.state.stack[0])
        host.state.cards.clear()
        row = host.state.delayed_triggers[0]
        self.assertFalse(row.once)
        self.assertEqual(("A", "physical", "physical@2"),
                         (row.controller, row.source_object_id, row.source_logical_object_id))

    def test_repair284_history_HistoryTests_usage(self):
        from quorune.rules import trigger_limits as limits

        f = self.f
        spec = {"schema_version": 3, "kind": limits.OPTIONAL_RESULT_LIMIT_KIND}
        program = SimpleNamespace(key="p", ability_id="a", trigger_limit=spec, active_zone="battlefield",
                                  event="creature.enter", event_condition=None, target_schema=None,
                                  capability_dependencies=limits.trigger_limit_capabilities(spec),
                                  effects=[{"op": "offer_optional_effect", "player": "$controller",
                                            "effects": [{"op": "draw", "player": "$controller", "count": 1}]}])
        f.host.semantics = {"p": program}
        f.source.logical_object_id = "oid@2"
        history = SimpleNamespace(schema_version=1, turn_sequence=2, events=[])
        f.state.turn_history = history
        f.host._record_turn_history = lambda kind, **kw: history.events.append(SimpleNamespace(kind=kind, **kw))
        def available():
            return limits.trigger_usage_plan(f.state, f.source, program, ()) is not None
        context = limits.event_source_usage_context(f.source, program, 2)
        context["source_logical_object_id"] = f.source.logical_object_id
        item = StackItem("one", "P", "triggered_ability", "B", "Draw", source_object_id="oid",
                         semantic_key="p", context=context)
        self.assertTrue(available())
        self.assertTrue(available())
        self.assertEqual([], history.events)
        limits.commit_optional_result_usage(f.host, item, "B")
        self.assertFalse(available())
        f.source.controller = "A"
        self.assertTrue(available())
        with self.assertRaises(ValueError):
            limits.commit_optional_result_usage(f.host, item, "B")
        f.state.turn_sequence += 1
        with self.assertRaises(ValueError):
            available()
        f.source.controller = "B"
        history.turn_sequence += 1
        history.events.clear()
        self.assertTrue(available())

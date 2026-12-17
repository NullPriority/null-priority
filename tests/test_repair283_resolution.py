import unittest
from types import SimpleNamespace as Row
from unittest.mock import patch


class Resolution(unittest.TestCase):
    def test_repair283_resolution_Resolution_craft(self):
        from quorune.stack_resolution import _finish_craft_return
        card = Row(object_id="c", zone="battlefield", active_face=1, is_token=False,
                   zone_change_counter=4, annotations={})
        host = Row(state=Row(cards={"c": card}))
        for generation in (3, 1):
            card.annotations.clear()
            item = Row(source_object_id="c", context={"resolving_craft": True,
                       "craft_exile_identity": f"c@{generation}", "craft_materials": []})
            _finish_craft_return(host, item)
            self.assertEqual("craft_materials" in card.annotations, generation == 3)
            self.assertNotIn("resolving_craft", item.context)

    def test_cast_history(self):
        from copy import copy
        from tests.test_source_entry_cast_information import EntryCastCaptureTests
        from quorune.rules.entry_cast_information import capture_stack_cast_receipt
        host, card = EntryCastCaptureTests().host()
        self.assertEqual(capture_stack_cast_receipt(host, card).caster, "A")
        with self.assertRaises(ValueError):
            capture_stack_cast_receipt(host, copy(card))
        host.state.stack.append(Row(kind="triggered_ability", ref="SPELL", card_object_id=None))
        with self.assertRaises(ValueError):
            capture_stack_cast_receipt(host, card)

    def test_saved_cast(self):
        from quorune.semantic_choices import completed_choice as saved
        intent = saved.typed.SettleNamedCardCopyIntent("B", "parent", "copy")
        parent = Row(stack_ref="parent", to_dict=lambda: {})
        completion = Row(intents=(intent,), prepend_effects=(), repeat_effect=None)
        wire = saved.encode_remaining_completion(parent, "B", {}, completion, 0)
        with patch("quorune.semantic_choices.defaults.default_semantic_choice_registry") as registry:
            registry.return_value.decode_continuation.return_value = None, parent
            self.assertEqual(saved.decode_remaining_completion(wire)[3].intents, (intent,))
            for field in ("actor", "stack_ref"):
                with self.assertRaises(saved.SemanticChoiceError):
                    saved.decode_remaining_completion({**wire, field: "other"} if field == "actor"
                        else {**wire, "intents": [{"kind": type(intent).__name__,
                              "fields": {**wire["intents"][0]["fields"], field: "other"}}]})

    def test_position(self):
        from quorune.semantic_runtime.stack_instruction_preparation import (
            SemanticNodeError, prepare_source_bound_resolution,
        )
        from quorune.target_player_query_amount_model import target_player_creature_count_amount
        item = Row(context={"targets_revalidated": True}, targets=[None])
        effect = {"op": "create_token", "quantity": target_player_creature_count_amount().to_dict()}
        bind = prepare_source_bound_resolution
        self.assertEqual(bind(None, item, effect, 0), (True, None))
        for invalid in (False, -1, 0.0):
            with self.assertRaises(SemanticNodeError):
                bind(None, item, effect, invalid)

    def test_ties(self):
        from quorune.errors import GameRuleError
        from quorune.semantic_choices.simultaneous_movement import IndividualAction, order_individual_actions
        parent = Row(ref="parent", controller="C", context={"currently_resolving": True})
        child = Row(ref="child", controller="B", context={})
        host = Row(state=Row(stack=[parent, child]), apnap_order=lambda: ["A", "B", "C"])
        player, obj, later = IndividualAction("A"), IndividualAction("A", "x"), IndividualAction("B")

        def ordered(chooser):
            return order_individual_actions(host, (later, player, obj), chooser=chooser,
                                            stack_ref="parent", ordered_ties=(obj, player))

        self.assertEqual(ordered("C"), (obj, player, later))
        with self.assertRaises(GameRuleError):
            ordered("A")
        child.ref = "parent"
        with self.assertRaises(GameRuleError):
            ordered("C")

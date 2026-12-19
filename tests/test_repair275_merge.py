import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.composition_departure_commit import _component_move_plan
from quorune.effect_runtime.persistent_public_copy import original_copy_permanent
from quorune.entry_copy import COPIABLE_FACE_FIELD, COPIABLE_ORACLE_FIELD
from quorune.errors import GameRuleError
from quorune.face_down_characteristics_model import reveals_face_down_departure
from quorune.rules.composition_capture import projected_copy_values
from quorune.semantic_runtime import entry_copy
from quorune.token_copy_recipes import TokenCopyExceptionSpec
from quorune.zone_transition_model import ZoneMovePlan


class MergeTests(unittest.TestCase):
    def test_repair275_merge_MergeTests_departure(self):
        state = NS(face_down_departure_reveal_version=1)
        part = NS(object_id="part", zone="battlefield", face_down=True, is_card_object=True)
        plan = ZoneMovePlan(part, "hand", "hand", "battlefield", True, None, "", None,
                            None, None, None, None)
        group = NS(plan=plan, subject=NS(component_destinations={"part": "library"}, position=None))
        physical = _component_move_plan(state, group, part)
        self.assertEqual(("library", False, True), (physical.destination,
                         physical.origin_identity_public, physical.reveal_face_down_departure))
        self.assertFalse(plan.reveal_face_down_departure)
        group.plan = physical
        part.face_down = False
        self.assertFalse(_component_move_plan(state, group, part).reveal_face_down_departure)
        part.zone, part.face_down = "stack", True
        self.assertFalse(reveals_face_down_departure(state, part, "battlefield"))
        self.assertTrue(reveals_face_down_departure(state, part, "graveyard"))
        state.face_down_departure_reveal_version = None
        self.assertFalse(reveals_face_down_departure(state, part, "graveyard"))

    def test_repair275_merge_MergeTests_recopy(self):
        values = {"name": "Other", "type_line": "Creature", "color_indicator": ["R"],
                  COPIABLE_ORACLE_FIELD: "other", COPIABLE_FACE_FIELD: "back",
                  "ability_fragments": [{"value": 1}]}
        donor = NS(face_down=False, oracle_id="physical")
        host = NS(_copyable_characteristics=lambda card: values, card_record=lambda card: None)
        first = projected_copy_values(host, donor)
        self.assertEqual(["R"], first["colors"])
        first["ability_fragments"][0]["value"] = 2
        self.assertEqual([{"value": 1}], values["ability_fragments"])
        for key in ("chosen_card_name", "controller", "counters"):
            values[key] = "secret"
            with self.assertRaises(ValueError):
                projected_copy_values(host, donor)
            del values[key]

    def test_hidden(self):
        donor = NS(face_down=True)
        row = dict(name="", type_line="Creature", power="2", toughness="2", mana_cost="",
                   mana_value=0, colors=[], keywords=[], ability_fragments=[],
                   produced_mana=["R"], oracle_text="secret", ref="secret")
        host = NS(state=NS(face_down_characteristics_version=1),
                  _effective_card_data=lambda *a, **kw: row)
        spec = NS(exception=TokenCopyExceptionSpec(), conditional_vanishing=False,
                  conditional_exception=None, legendary_snow=False, retains_color=False)
        mask = {"name": "", "mana_cost": "", "mana_value": 0, "card_types": ["Creature"],
                "power": 2, "toughness": 2, "colors": [], "abilities": [], "text": ""}
        with patch("quorune.face_down_copy._status_mask", return_value=mask):
            values = entry_copy._copiable_values(host, donor, spec)
        self.assertNotIn("secret", repr(values))
        self.assertEqual([], values["produced_mana"])
        self.assertEqual("custom-copy:face-down", values[COPIABLE_ORACLE_FIELD])

    def test_reference(self):
        card = NS(object_id="a", logical_object_id="a@1", ref="A", phased_out=False,
                  zone_change_counter=1, name="Changed")
        snap = dict(object_id="a", ref="A", zone_change_counter=1, name="Old")
        item = NS(controller="B", context={"target_snapshots": {"A": snap}})
        host = NS(_resolve_object=lambda *a, **kw: card)
        self.assertIs(card, original_copy_permanent(host, item, "A"))
        snap["ref"] = "B"
        with self.assertRaises(GameRuleError):
            original_copy_permanent(host, item, "A")
        snap.update(ref="A", zone_change_counter=0)
        with self.assertRaises(GameRuleError):
            original_copy_permanent(host, item, "A")

    def test_preview(self):
        card = NS(object_id="a", logical_object_id="a@1", ref="A", controller="B",
                  zone="battlefield", zone_timestamp=1, phased_out=False, face_down=True)
        host = NS(state=NS(cards={"a": card}))
        preview = NS(**{**vars(card), "face_down": False})
        with patch.object(entry_copy, "face_up_copy_spec_for", return_value=None) as lookup:
            self.assertIsNone(entry_copy.resolve_face_up_copy(host, card, preview=preview, selections=[]))
            preview.logical_object_id = "a@2"
            with self.assertRaises(entry_copy.SemanticNodeError):
                entry_copy.resolve_face_up_copy(host, card, preview=preview, selections=[])
            lookup.assert_called_once()
        self.assertTrue(card.face_down)

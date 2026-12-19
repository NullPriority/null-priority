from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from quorune.card_inspection_projection import CardInspectionProjection
from quorune.compiled_cast_timing import prospective_conditional_flash_spell_data, prospective_mask_face
from quorune.manifest import is_manifested, is_cloaked, library_face_down_annotations
from quorune.model import CardInstance
from quorune.morph import (
    EFFECT_FACE_DOWN_ANNOTATION, MORPH_FACE_DOWN_ANNOTATION, MorphError,
    is_turned_face_down_by_effect, validated_face_down_mask,
)
from quorune.permanent_transform import physical_entry_plan
from quorune.semantic_runtime.static_cast_rules import spell_query_result
from quorune.shared_type_doors import DoorInstruction, SharedTypeDoors


class HiddenTests(TestCase):
    def card(self):
        return CardInstance("obj", "ref", "oid", "Secret Land", "A", "A", "hand")

    def test_masks(self):
        for cloak, predicate in ((True, is_cloaked), (False, is_manifested)):
            card = self.card()
            card.zone = "battlefield"
            card.face_down = True
            card.annotations.update(library_face_down_annotations(cloaked=cloak))
            self.assertTrue(predicate(card))
            mask = validated_face_down_mask(card)
            self.assertEqual(mask["abilities"], ["Ward {2}"] if cloak else [])
            self.assertEqual(mask["card_types"], ["Creature"])
            self.assertEqual((mask["name"], mask["text"], mask["mana_cost"], mask["subtypes"]), ("", "", "", []))
            mask["card_types"].append("Land")
            self.assertTrue(predicate(card))
            card.annotations[EFFECT_FACE_DOWN_ANNOTATION] = {"schema_version": 1}
            self.assertFalse(predicate(card))
            with self.assertRaises(MorphError):
                is_turned_face_down_by_effect(card)
            card.annotations = {EFFECT_FACE_DOWN_ANNOTATION: {"schema_version": 1},
                                MORPH_FACE_DOWN_ANNOTATION: library_face_down_annotations(
                                    cloaked=False)[MORPH_FACE_DOWN_ANNOTATION]}
            self.assertTrue(is_turned_face_down_by_effect(card))
            card.annotations[MORPH_FACE_DOWN_ANNOTATION]["power"] = 3
            with self.assertRaises(MorphError):
                is_turned_face_down_by_effect(card)

    def test_hidden_stack(self):
        card = self.card()
        def read(view):
            self.assertEqual((view.zone, view.controller, view.face_down), ("stack", "B", True))
            return dict(validated_face_down_mask(view), type_line="Creature", keywords=())
        host = NS(_effective_card_data=read, _type_parts=lambda line: ([line], [], []))
        face = prospective_mask_face(host, card, "B", "morph")
        self.assertEqual(face, prospective_conditional_flash_spell_data(host, card, "B", face_down_method="morph"))
        row = spell_query_result(host, card, face=face, casting_player="B")
        self.assertEqual((row.types, row.printed_name, row.zone), (("creature",), "", "stack"))
        self.assertEqual((card.zone, card.controller, card.face_down), ("hand", "A", False))
        with self.assertRaises(MorphError):
            prospective_mask_face(host, card, "B", "other")
        card.zone = "stack"
        card.face_down = True
        card.annotations[MORPH_FACE_DOWN_ANNOTATION] = validated_face_down_mask(
            NS(face_down=True, annotations=library_face_down_annotations(cloaked=False)))
        self.assertIsNone(physical_entry_plan(host, card, "Secret Land").face)
        card.annotations[MORPH_FACE_DOWN_ANNOTATION]["name"] = "Secret Land"
        with self.assertRaises(MorphError):
            physical_entry_plan(host, card, None)

    def test_sides(self):
        card = self.card()
        for layout in ("transform", "modal_dfc", "meld", "split"):
            rec = NS(layout=layout, oracle_id="oid", faces=(
                {"name": "One", "type_line": "Creature", "internal": "secret"},
                {"name": "Two", "type_line": "Land"}))
            db = NS(by_oracle_id=Mock(return_value=rec))
            host = NS(card_db=db, _card_visible=lambda c, principal: principal == "A")
            obj = {}
            CardInspectionProjection._add_printed_sides(host, obj, card, "spectator")
            db.by_oracle_id.assert_not_called()
            self.assertEqual(obj, {})
            CardInspectionProjection._add_printed_sides(host, obj, card, "A")
            if layout in ("transform", "modal_dfc"):
                self.assertEqual([s["name"] for s in obj["printed_sides"]], ["One", "Two"])
                self.assertNotIn("internal", obj["printed_sides"][0])
            else:
                self.assertEqual(obj, {})

    def test_cleanup(self):
        from quorune.engine import CommanderEngine, GameRuleError
        for layout in ("split", "adventure"):
            cards = {key: CardInstance(key, key, layout, "Left // Right", "A", "A", "hand")
                     for key in ("one", "two")}
            player = NS(zones={"hand": list(cards)})
            host = Mock(state=NS(cards=cards, players={"A": player}, game_over=False,
                                 active_player="A", phase="ending", step="cleanup",
                                 priority_player=None))
            host._resolve_object.side_effect = lambda seat, ref, **kwargs: cards[ref]
            decision = NS(actors=["A"],
                          payload_by_actor={"A": {"count": 2, "hand": [{"id": key} for key in cards]}},
                          responses={"A": {"cards": ["one", "one"]}})
            with patch("quorune.engine.effective_maximum_hand_size", return_value=0):
                with self.assertRaises(GameRuleError):
                    CommanderEngine._complete_cleanup_discard(host, decision)
                host._move_cards_simultaneously.assert_not_called()
                decision.responses["A"]["cards"] = list(cards)
                CommanderEngine._complete_cleanup_discard(host, decision)
                self.assertEqual(host._move_cards_simultaneously.call_args.args[0],
                                 [("one", "graveyard"), ("two", "graveyard")])

    def test_doors(self):
        before = SharedTypeDoors(("Left", "Right"), ("Left",))
        self.assertEqual(before.eligible(DoorInstruction.UNLOCK), ("Right",))
        after = before.unlock("Right")
        self.assertEqual(after.lock("Right"), before)
        with self.assertRaises(ValueError):
            before.lock("Right")
        with self.assertRaises(ValueError):
            before.unlock("Left")

import unittest
from dataclasses import replace

from quorune.replacement_effects import (
    AffectedObject, EntryReplacementScope, ReplaceableEvent, apply_replacement,
    replacement_choice, resolve_replacements,
)
from quorune.rules.linked_graveyard_play import PRIOR_CONTROL_FIELD, ZONE_LIFE_FIELD
from tests.test_impl255_25 import TOKEN, token_multiplier
from tests.test_replacement_event_tree import effect


class NestedTests(unittest.TestCase):
    def propose(self, *events):
        root = ReplaceableEvent("root", "damage", "A", {"amount": 1},
                                entry_scope=EntryReplacementScope(("in",), ("in",)))
        make = effect("make", "damage", *({"op": "nested_event", "event": e} for e in events))
        return resolve_replacements(root, (make,), selections=("make",))

    def move(self, card, **fields):
        return {"kind": "zone.change", "affected_object": AffectedObject(card, "B").to_dict(),
                "payload": {"origin": "library", "destination": "battlefield", **fields}}

    def test_sibling_moves(self):
        pair = self.propose(self.move("x"), self.move("y"))
        self.assertEqual(["x", "y"], [c.affected_object.object_id for c in pair.children])
        for cards in (("x", "x"), ("in", "y")):
            with self.assertRaises(ValueError):
                self.propose(self.move(cards[0]), {"kind": "counter.add", "children": [self.move(cards[1])]})
        self.assertEqual(pair.to_dict(), self.propose(self.move("x"), self.move("y")).to_dict())

    def test_unearned_outcomes(self):
        self.assertEqual("B", self.propose(self.move("x")).children[0].chooser)
        for key in (PRIOR_CONTROL_FIELD, ZONE_LIFE_FIELD, "entry_chosen_faction",
                    "entry_chosen_jeskai_temur_faction", "entry_chosen_temur_sultai_faction",
                    "prevention_applied"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.propose(self.move("x", **{key: "B"}))

    def test_origin_recheck(self):
        def create(token):
            return self.propose({"kind": "token.create", "payload": {"tokens": [token]}}).children[0]

        event = create(TOKEN)
        effects = (token_multiplier(),)
        choice = replacement_choice(event, effects)
        result = apply_replacement(choice, effects, "twice")
        self.assertEqual(2, len(result.payload["tokens"]))
        with self.assertRaisesRegex(ValueError, "history"):
            create(result.to_dict()["payload"]["tokens"][1])
        changed = replace(event, payload={**event.payload, "effect_generated": False})
        self.assertIsNone(replacement_choice(changed, effects))
        with self.assertRaisesRegex(ValueError, "stale"):
            apply_replacement(replace(choice, event=changed), effects, "twice")

    def test_selected_face_type(self):
        from dataclasses import dataclass
        from types import SimpleNamespace
        from unittest.mock import patch
        from quorune.semantic_runtime.zone_replacement_inputs import zone_change_subject_characteristics

        @dataclass
        class Card:
            object_id: str
            zone = "library"
            owner: str
            active_face: str
            annotations: dict

        card = Card("x", "A", "Front", {})
        record = SimpleNamespace(faces=({"name": "Front"}, {"name": "Back"}))
        host = SimpleNamespace(card_record=lambda _: record, _type_parts=lambda line: ({line}, set(), set()))

        def project(host, subject, data, *, destination_controller):
            self.assertEqual("B", destination_controller)
            return dict(data, type_line="land" if subject.active_face == "Back" else "creature")

        with patch("quorune.semantic_runtime.fixed_characteristic_settings.prospective_creature_type_characteristics", project):
            for name, expected in (("Back", "land"), ("Front", "creature")):
                result = zone_change_subject_characteristics(
                    host, card, "battlefield", {"x": {"name": name}}, {"x": "B"})
                self.assertEqual({expected}, result[2])
                self.assertEqual("Front", card.active_face)

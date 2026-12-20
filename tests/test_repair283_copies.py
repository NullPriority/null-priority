from types import SimpleNamespace as NS
from unittest import TestCase

from quorune.copy_value_types import COPIABLE_ORACLE_FIELD
from quorune.entry_copy import finalized_copy_event
from quorune.model import CardInstance
from quorune.replacement.face_status_copy import (
    CopyExpiry, CopyValueState, ENTRY_COPY_HISTORY_FIELD, ScopedCopyValues,
)
from quorune.replacement.operations import SetField
from quorune.rules.copied_flip_faces import COPIED_FLIP_FACES
from quorune.semantic_runtime.entry_copy import _copy_form_view


class CopyChainTests(TestCase):
    def test_repair283_copies_CopyChainTests_projection(self):
        card = CardInstance("1", "R", "O", "Card", "A", "B", "exile")
        card.annotations[ENTRY_COPY_HISTORY_FIELD] = {"old": True}
        values = {COPIABLE_ORACLE_FIELD: "o", "keywords": ["Flying"], "mana_cost": "{U}"}
        view = _copy_form_view(card, values)
        values["keywords"].append("Flying")
        self.assertEqual(view.annotations, {"copy_overrides": {
            COPIABLE_ORACLE_FIELD: "o", "keywords": ["Flying"], "mana_cost": "{U}", "colors": ["U"]}})
        self.assertIn(ENTRY_COPY_HISTORY_FIELD, card.annotations)
        values[COPIED_FLIP_FACES] = dict(schema_version=1, normal={"name": "A"},
                                        alternative={"name": "B", "linked_exile": "hidden"})
        with self.assertRaises(ValueError):
            _copy_form_view(card, values)

    def test_chain(self):
        def choice(key, prior):
            return NS(effect_id=key, occurrence_id=key,
                      operations=(SetField("entry_copy", {"name": key}), SetField("entry_copy_form", key)),
                      conditions={"object_ref": {"eq": "entrant"}, "entry_copy_form": {"eq": prior}})
        choices = [choice("one", None), choice("two", "one")]
        rows = [NS(effect_id=c.effect_id, event_id="e", path=()) for c in choices]
        event = NS(event_id="e", payload={"object_ref": "entrant", "entry_copy": {"name": "two"},
                                          "entry_copy_form": "two"}, children=())
        self.assertIs(finalized_copy_event(event, choices, rows), event)
        with self.assertRaises(ValueError):
            finalized_copy_event(event, choices, rows + rows)
        with self.assertRaises(ValueError):
            finalized_copy_event(event, [choices[0], choice("two", "other")], rows)
        event.payload["object_ref"] = "blink"
        with self.assertRaises(ValueError):
            finalized_copy_event(event, choices, rows)

    def test_repair283_copies_CopyChainTests_scope(self):
        values = {"power": 1}
        for baseline, power, valid in ((None, 1, True), (None, True, False), ({"linked_exile": "x"}, 1, False)):
            scope = ScopedCopyValues(CopyValueState(baseline)).apply(
                CopyExpiry.FACE_DOWN, CopyValueState({"power": power})).to_dict()
            event = NS(event_id="e", payload={"entry_copy": values, ENTRY_COPY_HISTORY_FIELD: scope})
            effect = NS(effect_id="c", occurrence_id="o",
                        operations=(SetField("entry_copy", values), SetField(ENTRY_COPY_HISTORY_FIELD, scope)))
            rows = [NS(effect_id="c", event_id="e", path=())]
            if valid:
                self.assertIs(finalized_copy_event(event, [effect], rows), event)
            else:
                with self.assertRaises(ValueError):
                    finalized_copy_event(event, [effect], rows)

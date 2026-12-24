from unittest import TestCase

from quorune.compiler.token_templates import fixed_token_creation_effect_template
from quorune.continuous_effects import (
    CharacteristicState, ContinuousEffectError, ContinuousOperation, _apply_operation,
)
from quorune.station_symbol_model import StationSymbolSpec, StationSymbolsSpec
from quorune.type_subtype_vocabulary import subtype_terms


class TypeRules(TestCase):
    def test_token(self):
        def create(extra):
            template = fixed_token_creation_effect_template(f"Create a Treasure token{extra}.")
            return template.effect["characteristics"]

        plain = create("")
        modified = create(" with indestructible")
        self.assertEqual(modified, {**plain, "keywords": ["Indestructible"]})
        modified["keywords"].clear()
        self.assertEqual(create(""), plain)
        self.assertEqual(create(" with indestructible")["keywords"], ["Indestructible"])

    def test_plane(self):
        terms = subtype_terms("Serra's Realm", {"plane"})
        self.assertEqual(terms, {"serra's realm"})
        state = CharacteristicState("Plane", card_types={"plane"}, subtypes=terms.copy())
        with self.assertRaises((ValueError, ContinuousEffectError)):
            _apply_operation(state, ContinuousOperation("add_types", ["dominaria"], field="subtypes"), {})
        self.assertEqual(state.subtypes, terms)
        _apply_operation(state, ContinuousOperation("set_types", ["dominaria"], field="subtypes"), {})
        self.assertEqual(state.subtypes, {"dominaria"})

    def test_station(self):
        boxes = (StationSymbolSpec(2, 3, 4), StationSymbolSpec(4, 5, 6))
        spec = StationSymbolsSpec(boxes)
        self.assertEqual(StationSymbolsSpec.from_dict(spec.to_dict()), spec)
        for counters, count in ((1, 0), (2, 1), (3, 1), (4, 2), (5, 2), (1, 0)):
            active = tuple(box for box in boxes if box.active({"charge": counters}))
            self.assertEqual(active, boxes[:count])
        with self.assertRaises(ValueError):
            StationSymbolsSpec((*boxes, StationSymbolSpec(6)))

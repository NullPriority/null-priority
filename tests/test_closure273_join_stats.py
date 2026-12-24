from unittest import TestCase

import test_absorb_limits as prevention
from quorune.ability_fragments import ability_fragment_to_dict
from quorune.characteristic_evaluation import evaluate_card_characteristics as evaluate, type_parts
from quorune.characteristic_fragments import (
    CharacteristicQuantityScope, CharacteristicQuantitySpec, QueryPowerToughnessDefinitionSpec,
)
from quorune.continuous_effect_model import ContinuousEffectError, Layer, ContinuousEffect, ContinuousOperation
from quorune.model import CardInstance
from quorune.object_query import exact_numeric_characteristic, ObjectQuerySpec
from quorune.type_subtype_vocabulary import correlated_subtypes


def card(zone="battlefield"):
    return CardInstance("obj", "ref", "oracle", "Secret", "A", "A", zone)


class StatTests(TestCase):
    def test_vehicle(self):
        obj = card()
        base = dict(type_line="Artifact — Vehicle", power="3", toughness="4")
        for line in ("Artifact", base["type_line"]):
            view = evaluate(obj, dict(base, type_line=line), include_base_power=True)
            self.assertIsNone(view["power"])
            self.assertIsNone(view["toughness"])
            self.assertIsNone(view["base_power"])
        obj.annotations["continuous_add_types"] = ["Creature"]
        animated = evaluate(obj, base)
        self.assertEqual(("3", "4"), (animated["power"], animated["toughness"]))
        hand = evaluate(card("hand"), base)
        self.assertEqual(("3", "4"), (hand["power"], hand["toughness"]))
        effect = ContinuousEffect("set", "obj", Layer.POWER_TOUGHNESS, "7b", 1,
                                  (ContinuousOperation("set_power_toughness", [3, 4]),))
        view = evaluate(card("hand"), {"type_line": "Artifact"}, runtime_effects=(effect,))
        self.assertIsNone(view.get("power"))
        self.assertIsNone(view.get("toughness"))

    def test_conspiracy(self):
        obj = card("command")
        obj.face_down = True
        base = dict(name="Secret", type_line="Conspiracy", oracle_text="Secret",
                    colors=["U"], keywords=["Hidden agenda"], private_metadata="Secret")
        view = evaluate(obj, base)
        self.assertNotIn("Secret", repr(view))
        self.assertEqual((set(), set(), set()), type_parts(view["type_line"]))
        self.assertFalse(view["keywords"])
        self.assertFalse(view["colors"])
        self.assertEqual("Secret", evaluate(obj, base, ignore_face_down=True)["name"])
        self.assertEqual(view, evaluate(obj, base))
        obj.face_down = False
        self.assertEqual({"conspiracy"}, type_parts(evaluate(obj, base)["type_line"])[0])

    def test_closure273_join_stats_StatTests_definition(self):
        spec = QueryPowerToughnessDefinitionSpec(
            CharacteristicQuantitySpec(CharacteristicQuantityScope.CONTROLLER_ZONE,
                                       ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))),
            True, True, schema_version=2, toughness_adjustment=1,
        )
        base = dict(type_line="Creature", power="*", toughness="*+1",
                    ability_fragments=[ability_fragment_to_dict(spec)])
        for zone in ("outside", "hand"):
            obj = card(zone)
            for count in (None, 3, 1):
                resolver = None if count is None else lambda quantity: count
                view = evaluate(obj, base, query_count_resolver=resolver)
                self.assertEqual((str(count or 0), str((count or 0) + 1)),
                                 (view["power"], view["toughness"]))
            for bad in (None, False, -1, "2"):
                with self.assertRaises(ContinuousEffectError):
                    evaluate(obj, base, query_count_resolver=lambda quantity: bad)

    def test_counter(self):
        obj = card()
        boost = ContinuousEffect("boost", "obj", Layer.POWER_TOUGHNESS, "7c", 1,
                                 (ContinuousOperation("modify_power_toughness", [4, 4]),))
        for count in (1, 0):
            obj.counters = {"+1/+1": 1} if count else {}
            view = evaluate(obj, dict(type_line="Creature", power="0", toughness="1"),
                            runtime_effects=(boost,), include_base_power=True)
            self.assertEqual((0, 1), (view["base_power"], view["base_toughness"]))
            self.assertEqual([4 + count, 5 + count],
                             [exact_numeric_characteristic(obj, view, stat) for stat in ("power", "toughness")])

    def test_subtypes(self):
        for family, terms in (("Enchantment", "Aura Role"), ("Instant", "Arcane Trap"),
                              ("Sorcery", "Arcane Trap"), ("Planeswalker", "Jace Chandra")):
            types, subtypes, supers = type_parts(f"Legendary {family} — {terms}")
            self.assertEqual({family.lower()}, types)
            self.assertEqual({"legendary"}, supers)
            self.assertEqual(set(terms.lower().split()), subtypes)
            self.assertEqual(subtypes, correlated_subtypes(subtypes, types))

    def test_colors(self):
        for line, colors in (("Artifact", ["U"]), ("Creature", [])):
            view = evaluate(card(), dict(type_line=line, colors=colors))
            self.assertEqual(colors, view["colors"])
            self.assertEqual({line.lower()}, type_parts(view["type_line"])[0])

    def test_absorb(self):
        fixture = prevention.AbsorbTests()
        fixture.setUp()
        for combat in (True, False):
            packet = fixture.packet("hit", combat=combat)
            for n in (1, 2):
                fixture.data = evaluate(card(), dict(type_line="Creature", keywords=["Absorb 1"] * n))
                self.assertEqual(["Absorb 1"], fixture.data["keywords"])
                choices = fixture.resolve(packet).pending.choice.options if n == 2 else (None,)
                self.assertEqual(n, len(set(choices)))
                for choice in choices:
                    self.assertEqual([3 - n], fixture.amounts(packet, choices=(choice,) if choice else ()))
                self.assertEqual([3], fixture.amounts(fixture.packet("locked", combat=combat, locked=True)))

from unittest import TestCase

from quorune.ability_fragments import ability_fragment_to_dict as wire
from quorune.all_colors import AllColorsCharacteristicDefinitionSpec
from quorune.characteristic_evaluation import evaluate_card_characteristics as evaluate
from quorune.characteristic_evaluation_host import _carries_query_power_toughness_definition
from quorune.characteristic_fragments import (
    CharacteristicQuantityScope, CharacteristicQuantitySpec, ColorlessCharacteristicDefinitionSpec,
    QueryPowerToughnessDefinitionSpec,
)
from quorune.model import CardInstance
from quorune.morph import MORPH_FACE_DOWN_ANNOTATION, MORPH_CAST_METHOD, face_down_characteristics
from quorune.object_query import ObjectQuerySpec


def card(zone):
    return CardInstance("obj", "ref", "oracle", "Body", "A", "A", zone)


class TraitTests(TestCase):
    def test_intrinsic_origin(self):
        query = CharacteristicQuantitySpec(
            CharacteristicQuantityScope.CONTROLLER_ZONE,
            ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
        )
        definition = wire(QueryPowerToughnessDefinitionSpec(query, True, True, schema_version=2))
        base = dict(type_line="Creature", power="1", toughness="2", colors=["G"])
        fragments = [definition, wire(AllColorsCharacteristicDefinitionSpec())]
        for zone in ("outside", "exile", "hand"):
            obj = card(zone)
            obj.annotations["granted_ability_fragments"] = fragments
            granted = evaluate(obj, base, query_count_resolver=lambda q: self.fail("grant as CDA"))
            self.assertEqual(("1", "2", ["G"]), (granted["power"], granted["toughness"], granted["colors"]))
            obj.annotations.clear()
            obj.annotations["copy_overrides"] = {"ability_fragments": fragments}
            self.assertTrue(_carries_query_power_toughness_definition(obj, base))
            copied = evaluate(obj, base, query_count_resolver=lambda q: 4)
            self.assertEqual(("4", "4", list("WUBRG")), (copied["power"], copied["toughness"], copied["colors"]))
            obj.annotations["copy_overrides"] = {"ability_fragments": []}
            printed = dict(base, ability_fragments=fragments)
            self.assertFalse(_carries_query_power_toughness_definition(obj, printed))
            self.assertEqual(["G"], evaluate(obj, printed)["colors"])

    def test_conceal_definition(self):
        obj = card("battlefield")
        obj.face_down = True
        obj.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics(MORPH_CAST_METHOD)
        base = dict(type_line="Creature", colors=["R"],
                    ability_fragments=[wire(ColorlessCharacteristicDefinitionSpec())])
        from unittest.mock import patch
        from quorune import characteristic_evaluation as module

        with patch.object(module, "evaluate_continuous_effects", wraps=module.evaluate_continuous_effects) as layers:
            evaluate(obj, base)
            self.assertFalse(any(effect.characteristic_defining for effect in layers.call_args.args[1]))
        self.assertEqual([], evaluate(obj, base, ignore_face_down=True)["colors"])
        self.assertEqual([], evaluate(obj, base)["ability_fragments"])

    def test_animation_defaults(self):
        obj = card("battlefield")
        obj.annotations["continuous_add_types"] = ["Creature"]
        for p, t, expected in ((None, "2", (0, 2)), ("-2", None, (-2, 0)), (None, None, (0, 0))):
            base = dict(type_line="Artifact", power=p, toughness=t)
            view = evaluate(obj, base, include_base_power=True, _defer_live_stats=True)
            self.assertEqual(expected, (view["base_power"], view["base_toughness"]))
            self.assertEqual(tuple(map(str, expected)), (view["power"], view["toughness"]))
            self.assertEqual((p, t), (base["power"], base["toughness"]))

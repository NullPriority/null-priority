from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune import object_query as q
from quorune.dynamic_characteristics import _reduce_characteristic_collection
from quorune.characteristic_fragments import CharacteristicQuantityReduction
from quorune.trigger_batches import TriggerOccurrence
from quorune.variant_setup import Card, CommandZone, Kind, Profile, VariantSetup
from tests.test_object_domains import card, facts


class JoinedQueryTests(TestCase):
    def test_waiting_source(self):
        obj = card("a", "graveyard")
        original = facts(obj)
        trigger = TriggerOccurrence.from_dict(dict(
            stack_id="s", ref="S", kind="triggered_ability", label="Ability",
            controller="B", source_object_id=obj.object_id,
            context={"source_logical_object_id": obj.logical_object_id},
        ))
        obj.zone_change_counter += 1
        obj.controller = "C"
        description = q.ObjectDescription.for_source(q.ObjectQuerySpec(), trigger)
        rows = (facts(obj), facts(card("b", "graveyard")), original)
        self.assertEqual(q.query_objects(rows, description), (original,))
        self.assertEqual(q.contextual_you(trigger), "B")
        self.assertEqual(q.contextual_you(obj), "A")
        self.assertEqual(q.contextual_you(obj, attempting_player="D"), "D")
        with self.assertRaises(q.ObjectQueryError):
            q.contextual_you(trigger, attempting_player="C")
        obj.zone = "battlefield"
        self.assertEqual(q.contextual_you(obj), "C")

    def test_variant_control(self):
        for kind, profile in ((Kind.SCHEME, Profile.ARCHENEMY),
                              (Kind.VANGUARD, Profile.VANGUARD),
                              (Kind.CONSPIRACY, Profile.CONSPIRACY_DRAFT)):
            item = Card("x", "Example", kind, kind is not Kind.CONSPIRACY)
            zone = CommandZone("A", (), (item,), ())
            setup = VariantSetup(profile, "A", (), (), (), (), (zone,), ())
            obj = card("x", "command")
            obj.controller = "C"
            row = q.object_query_result(obj, {}, type_parts=((), (), ()), known_to_actor=True,
                                        attached_to_ref=None, variant_setup=setup)
            self.assertEqual(row.controller, "A")
            self.assertIsNone(facts(obj).controller)
            with self.assertRaises(q.ObjectQueryError):
                q.variant_controller(setup, "missing")
            obj.zone = "graveyard"
            self.assertIsNone(facts(obj).controller)
            self.assertEqual(facts(obj).asked_controller, "A")
            obj.zone = "stack"
            self.assertEqual(facts(obj).controller, "C")

    def test_characteristic_projection(self):
        obj = card("x", "battlefield")
        row = q.object_query_result(
            obj, dict(defense=3, hand_modifier=-1, life_modifier=0, targets=("x",)),
            type_parts=(("battle",), (), ()), known_to_actor=True, attached_to_ref=None,
        )
        values = row.characteristics
        self.assertEqual([values[k] for k in ("defense", "hand_modifier", "life_modifier")], [3, -1, 0])
        changed = replace(row, tapped=True, controller="C", owner="B", attached_to_ref="Y")
        self.assertEqual(values, changed.characteristics)
        self.assertFalse(set(values) & {"targets", "owner", "controller", "attached_to_ref", "tapped"})
        with self.assertRaises(q.ObjectQueryError):
            _ = replace(row, known_to_actor=False).characteristics

    def test_effect_selection(self):
        rows = tuple(replace(facts(card(str(i), "battlefield")),
                             colors=("U", "R") if i % 2 else ("U",)) for i in range(10))
        grave = replace(rows[1], zone="graveyard", controller=None)
        spec = q.ObjectQuerySpec(colors_any=("R",))
        effect = q.ObjectDescription.for_effect(spec)
        self.assertEqual(q.query_objects(rows, effect), rows[1::2])
        with patch.object(q, "_quorune_rules_native", None):
            self.assertEqual(q.query_objects((*rows, grave), effect), rows[1::2])
        explicit = q.ObjectDescription.for_effect(replace(spec, zones=("graveyard",)))
        self.assertEqual(q.query_objects((*rows, grave), explicit), (grave,))

    def test_stale_public_index(self):
        host = SimpleNamespace(state=SimpleNamespace(cards={"x": card("x", "hand")}))
        quantity = SimpleNamespace(query=q.ObjectQuerySpec(zones=("graveyard",)),
                                   reduction=CharacteristicQuantityReduction.OBJECT_COUNT,
                                   mana_colors=(), counter_name=None)
        with patch("quorune.dynamic_characteristics.read_object_query_characteristics") as read:
            result = _reduce_characteristic_collection(
                host, None, quantity, "graveyard", ("x",),
                enforce_applicability=True, maximum_layer=None,
            )
            read.assert_not_called()
            self.assertEqual(result, 0)

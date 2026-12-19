import json
import unittest
from dataclasses import replace
from types import SimpleNamespace

from quorune.characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
from quorune.event_counter_reference import (
    EVENT_COUNTER_OBJECT, event_counter_recipient_context, resolve_sealed_event_object_value,
)
from quorune.model import CardInstance
from quorune.object_predicate import ObjectQuerySpec
from quorune.object_query import ObjectDescription, ObjectDomain, ObjectQueryResult, object_matches_query
from quorune.query_effect_amount_model import PublicQueryAmountError, PublicQueryAmountSpec
from quorune.semantic_runtime.query_effect_amounts import resolve_public_query_amount


class ResolutionQueryTests(unittest.TestCase):
    def setUp(self):
        players = {seat: SimpleNamespace(zones={"battlefield": [], "hand": []}) for seat in "ABC"}
        cards = {}
        self.colors = {}
        for index, (seat, zone, colors) in enumerate((
            ("A", "battlefield", ["R", "U"]), ("A", "battlefield", ["U"]),
            ("A", "hand", ["R"]), ("B", "battlefield", ["R"]),
        )):
            key = str(index)
            cards[key] = CardInstance(object_id=key, ref="C" + key, printed_name="Body",
                                      oracle_id="test:body", owner=seat, controller=seat, zone=zone)
            self.colors[key] = colors
            players[seat].zones[zone].append(key)
        self.reads = []

        def read(card, **options):
            self.assertEqual("battlefield", card.zone)
            self.reads.append(card.object_id)
            return {"type_line": "Creature", "colors": self.colors[card.object_id]}

        self.host = SimpleNamespace(state=SimpleNamespace(players=players, cards=cards),
                                    _effective_card_data=read,
                                    _type_parts=lambda line: ({line.lower()}, set(), set()))
        self.item = SimpleNamespace(ref="stack:1", controller="A", context={})
        query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), colors_all=("R",))
        quantity = CharacteristicQuantitySpec(CharacteristicQuantityScope.CONTROLLER_ZONE, query)
        self.amount = PublicQueryAmountSpec(quantity, schema_version=2, binding_id="node:1:x")

    def resolve(self, amount):
        return resolve_public_query_amount(self.host, amount.to_dict(), self.item)

    def test_declared_red_count_survives_resume_and_independent_read_changes(self):
        self.assertEqual(1, self.resolve(self.amount))
        self.assertEqual(["0", "1"], self.reads)
        self.colors["0"] = ["U"]
        self.item.context = json.loads(json.dumps(self.item.context))
        self.assertEqual(-1, self.resolve(replace(self.amount, coefficient=-1)))
        self.assertEqual(["0", "1"], self.reads)
        self.assertEqual(0, self.resolve(PublicQueryAmountSpec(self.amount.quantity)))
        for seat, expected in (("B", 1), ("C", 0)):
            self.item.controller = seat
            with self.assertRaises(PublicQueryAmountError):
                self.resolve(self.amount)
            self.assertEqual(expected, self.resolve(PublicQueryAmountSpec(self.amount.quantity)))

    def test_failed_first_read_leaves_no_continuation_and_retry_replays(self):
        self.host.state.players.pop("A")
        with self.assertRaises((KeyError, ValueError)):
            self.resolve(self.amount)
        self.assertEqual({}, self.item.context)
        self.host.state.players["A"] = SimpleNamespace(zones={"battlefield": ["0", "1"]})
        self.assertEqual(1, self.resolve(self.amount))
        expected = json.dumps(self.item.context, sort_keys=True)
        self.item.context = {}
        self.assertEqual(1, self.resolve(self.amount))
        self.assertEqual(expected, json.dumps(self.item.context, sort_keys=True))

    def test_bool_cannot_alias_quantity_schema_on_resume(self):
        self.assertEqual(1, self.resolve(self.amount))
        saved = self.item.context["declared_public_amounts"][self.amount.binding_id]
        self.assertEqual(1, saved["quantity"]["schema_version"])
        saved["quantity"]["schema_version"] = True
        with self.assertRaises(PublicQueryAmountError):
            self.resolve(self.amount)

    def test_trigger_subject_survives_type_loss_but_not_blink(self):
        subject = self.host.state.cards["0"]
        program = SimpleNamespace(effects=[{"target": EVENT_COUNTER_OBJECT}], target_schema=None)
        self.item.context = event_counter_recipient_context(program, "creature.enter", {
            "card": subject.ref, "card_object_identity": subject.logical_object_id,
        })
        self.host._effective_card_data = lambda *args, **kwargs: {"type_line": "Land"}
        self.assertEqual(0, self.resolve(self.amount))
        self.assertEqual((True, subject.ref),
                         resolve_sealed_event_object_value(self.host, self.item, EVENT_COUNTER_OBJECT))
        subject.zone_change_counter += 2
        self.host._effective_card_data = lambda *args, **kwargs: {"type_line": "Creature", "colors": ["R"]}
        self.assertEqual((True, None),
                         resolve_sealed_event_object_value(self.host, self.item, EVENT_COUNTER_OBJECT))

    def test_artifact_domain_default_and_explicit_graveyard(self):
        query = ObjectQuerySpec(types_all=("artifact",))
        default = ObjectDescription(query)
        explicit = ObjectDescription(replace(query, zones=("graveyard",)), ObjectDomain.CARD)
        row = ObjectQueryResult("1", "C1", "Rock", "A", "A", "battlefield", types=("artifact",))
        self.assertTrue(object_matches_query(row, default))
        self.assertFalse(object_matches_query(row, explicit))
        grave = replace(row, zone="graveyard")
        self.assertFalse(object_matches_query(grave, default))
        self.assertTrue(object_matches_query(grave, explicit))
        hidden = replace(row, zone="hand", known_to_actor=False)
        self.assertFalse(object_matches_query(hidden, default))
        self.assertFalse(object_matches_query(hidden, explicit))

    def test_source_power_uses_live_update_then_last_public_value_after_bounce(self):
        from quorune.scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec
        from quorune.scalar_effect_amounts import (
            pin_scalar_characteristic_departures, resolve_scalar_effect_amount, scalar_source_context,
        )

        source = self.host.state.cards["0"]
        spec = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, characteristic="power")
        effects = ({"op": "gain_life", "amount": spec.to_dict()},)
        self.host.semantics = SimpleNamespace(get=lambda key: SimpleNamespace(effects=effects))
        self.host.state.stack = [self.item]
        self.item.source_object_id = source.object_id
        self.item.card_object_id = None
        self.item.targets = []
        self.item.semantic_key = "program"
        self.item.context["source_logical_object_id"] = source.logical_object_id
        data = {"type_line": "Creature", "power": "2", "toughness": "3", "mana_value": 2.0}

        def read(card, **options):
            self.assertEqual("battlefield", card.zone)
            return data

        self.host._effective_card_data = read
        self.item.context.update(scalar_source_context(self.host, source, effects))
        data["power"] = "5"
        self.assertEqual(5, resolve_scalar_effect_amount(self.host, spec.to_dict(), self.item))
        data["power"] = "7"
        pin_scalar_characteristic_departures(self.host, [source])
        source.zone = "hand"
        source.zone_change_counter += 1
        zones = self.host.state.players["A"].zones
        zones["battlefield"].remove(source.object_id)
        zones["hand"].append(source.object_id)
        data["power"] = "99"
        self.item.context = json.loads(json.dumps(self.item.context))
        self.assertEqual(7, resolve_scalar_effect_amount(self.host, spec.to_dict(), self.item))

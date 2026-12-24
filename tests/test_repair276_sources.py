from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.errors import GameRuleError
from quorune.mana import ProductionChoice
from quorune.mana_ability_runtime import declared_production
from quorune.mana_activation import _observe_resolved_production, requested_mana_step, _consume_mana_request
from quorune.mana_provenance import ManaProvenanceHostMixin, mana_origin_lots, transfer_unspent_mana
from quorune.object_query import ObjectDescription, ObjectQueryError, ObjectQuerySpec, query_objects
from quorune.triggered_mana import ManaProduction, TapManaSource
from tests.test_repair275_identity import make, row


class Production(TestCase):
    def test_repair276_sources_Production_departure(self):
        card = make("graveyard")
        original = row(card)
        identity = (card.object_id, card.logical_object_id)
        card.zone_change_counter += 1
        host = SimpleNamespace()
        with patch.object(ObjectDescription, "for_source", wraps=ObjectDescription.for_source) as read:
            self.assertFalse(_observe_resolved_production(host, "B", None, {"G": 2}, None, captured=identity))
        event = read.call_args.args[1]
        self.assertIsNone(event.tap)
        description = ObjectDescription.for_source(ObjectQuerySpec(), event)
        self.assertEqual((original,), query_objects((row(card), replace(original, known_to_actor=False),
                                                    original), description))
        for invalid in (replace(event, captured=None), replace(event, bundle={"G": 0})):
            with self.assertRaises(ObjectQueryError):
                ObjectDescription.for_source(ObjectQuerySpec(), invalid)
        with self.assertRaises(GameRuleError):
            replace(event, tap=TapManaSource(card.object_id, card.logical_object_id, card.ref,
                                              frozenset(), frozenset(), frozenset()))

    def test_credit_transfer(self):
        left, right = (SimpleNamespace(stats={}, mana_pool={}) for _ in range(2))
        host = SimpleNamespace(state=SimpleNamespace(players={"A": left, "B": right}))
        credit = ManaProvenanceHostMixin._add_mana_to_pool
        with patch("quorune.printed_mana_cost_model.records_mana_origins", return_value=True):
            with self.assertRaises(GameRuleError):
                credit(host, "A", {"U": 3}, producer_identity=("id", ""))
            self.assertEqual({}, left.mana_pool)
            credit(host, "A", {"U": 3}, snow_source=True, source_ref="producer",
                   producer_identity=("id", "id@1"))
        before = mana_origin_lots(left)
        self.assertTrue(before[0].snow)
        self.assertEqual("producer", before[0].source_ref)
        self.assertEqual({"U": 3}, transfer_unspent_mana(left, right))
        self.assertEqual(before, mana_origin_lots(right))
        self.assertEqual((), mana_origin_lots(left))

    def test_repair276_sources_Production_outputs(self):
        for printed, raw in (("{3}", {"C": 3}), ("{0}", {}), ("{2/W}", {"W": 1}),
                             ("{R/P}", {"R": 1}), ("{S}{S}", {"C": 2})):
            self.assertEqual(ProductionChoice.parse(printed).select(raw), declared_production(raw))
        for invalid in (None, {"C": 2, "c": 1}, {"R": True}, {"S": 2}, {"W": -1}):
            with self.assertRaises(GameRuleError):
                declared_production(invalid)

    def test_repair276_sources_Production_payment(self):
        host = object()
        step = {"source": "land"}
        with self.assertRaises(GameRuleError), requested_mana_step(host, "A", None, step):
            self.fail()
        with requested_mana_step(host, "A", "contribution:1", step):
            with self.assertRaises(GameRuleError):
                _consume_mana_request(host, "A", "contribution:1", [None], True)
            _consume_mana_request(host, "A", "contribution:1", [step], True)

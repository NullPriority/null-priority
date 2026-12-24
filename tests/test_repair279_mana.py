from types import SimpleNamespace
from unittest import TestCase

from quorune.mana_provenance import (
    ManaProvenanceError, ManaProvenanceLot, mana_origin_lots,
    spend_mana, transfer_unspent_mana,
)
from quorune.triggered_mana import ManaProduction


class ManaTests(TestCase):
    def test_private_transfer(self):
        a, b = (SimpleNamespace(stats={}, mana_pool={}) for _ in range(2))
        state = SimpleNamespace(players={"A": a, "B": b})
        for i in ("old", "new"):
            event = ManaProduction("A", {"G": 3}, captured=("obj", i))
            self.assertEqual(event.outputs(()), ())
            event.credit(state, source_ref="P1", restriction="creature", snow=True)
        self.assertEqual(transfer_unspent_mana(a, a), {"G": 6})
        self.assertEqual(transfer_unspent_mana(a, b), {"G": 6})
        self.assertEqual(mana_origin_lots(a), ())
        self.assertEqual([lot.producer_identity for lot in mana_origin_lots(b)],
                         [("obj", "old"), ("obj", "new")])
        payment = dict(snow_payment={"G": 2}, spend_context="creature")
        with self.assertRaises(ManaProvenanceError):
            spend_mana(b, {"G": 2}, restriction_allows=lambda *_: False, **payment)
        spend_mana(b, {"G": 2}, restriction_allows=lambda r, c: r == c, **payment)
        old, new = mana_origin_lots(b)
        self.assertEqual((old.bundle, new.bundle), ((("G", 1),), (("G", 3),)))
        self.assertEqual(old.producer_identity, ("obj", "old"))
        self.assertEqual(old.restriction, "creature")

    def test_invalid_identity(self):
        wire = ManaProvenanceLot.create({"R": 1}, source_ref="P1").to_dict()
        self.assertNotIn("producer_identity", wire)
        for bad in (None, [], ["x", ""], ["x", True], "xy"):
            with self.assertRaises(ManaProvenanceError):
                ManaProvenanceLot.from_dict(dict(wire, producer_identity=bad))

    def test_turn_controller(self):
        from quorune.all_player_turn_rule_model import ResolvedTurnLandManaTrigger, TurnLandManaTriggerSpec
        from quorune.triggered_mana import resolved_turn_mana_providers

        spec = TurnLandManaTriggerSpec("forest", "G")
        cls = ResolvedTurnLandManaTrigger
        wire = cls("E1", "S1", 1, spec, controller="B").to_dict()
        host = SimpleNamespace(state=SimpleNamespace(continuous_effects=[cls.from_dict(wire)]))
        provider, = resolved_turn_mana_providers(host)
        self.assertEqual(provider.options({"G": 1})[0].controller, "B")
        legacy = cls("E1", "S1", 1, spec).to_dict()
        self.assertEqual(cls.from_dict(legacy).to_dict(), legacy)
        for bad in (dict(wire, controller=None), dict(wire, schema_version=1)):
            with self.assertRaises(ValueError):
                cls.from_dict(bad)

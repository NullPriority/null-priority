import unittest

from tests import test_fixed_zone_cast_lifecycles as zone
from quorune.cast_lifecycles import compile_fixed_cast_lifecycle
from quorune.compiled_madness import current_fixed_cast_lifecycle_spec
from quorune.rules.casting.proposal import build_cast_offer
from quorune.zone_object_state import mark_foretold_by_effect


class CostTests(unittest.TestCase):
    def fixture(self, cls):
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        return cls()

    def test_repair287_cost_CostTests_foretold(self):
        fx = self.fixture(zone.FixedZoneCastLifecycleRuntimeTests)
        session = fx.session(286143, players=3)
        engine = session.engine
        card = fx.add_card(session, name="Foretell Lifecycle Fixture", ref="FT", zone="exile")
        engine.state.players["A"].mana_pool.update({"C": 4, "U": 1})
        fx.prepare_main(session)
        line = "Foretell {4}"
        granted = compile_fixed_cast_lifecycle(material_line=line, oracle_line=line, line_index=0)
        mark_foretold_by_effect(card, turn_sequence=engine.state.turn_sequence,
                                viewers=engine.seats, spec=granted)
        self.assertIsNone(build_cast_offer(engine, "A", card).offer)
        zone.advance_fixture_turn(engine)
        fx.prepare_main(session)
        self.assertIsNone(build_cast_offer(engine, "B", card).offer)
        action = fx.action(engine, card=card, action="cast")
        first, second = [opt["id"] for opt in action["cost_options"]]
        self.assertEqual(first, "foretell")
        self.assertTrue(second.startswith("foretell:"))
        self.assertEqual(granted, current_fixed_cast_lifecycle_spec(
            engine, card, granted.kind, option_id=first))
        self.assertIsNone(current_fixed_cast_lifecycle_spec(
            engine, card, granted.kind, option_id=second + "0"))
        result = session.act("pilot:A", {"action_id": action["id"], "pay": "auto",
                                         "cost_option": second})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(engine.state.stack[-1].context["was_foretold"])
        self.assertFalse(any(event.code == "card.foretell" for event in engine.state.events))

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_impl244_10 as fixtures
from quorune.compiler.attraction_templates import provisional_attraction_program
from quorune.rules.attractions import AttractionDeckSpec, prepare_attractions
from random import Random


class VisitIntegrity(unittest.TestCase):
    def setUp(self):
        self.game = fixtures.AttractionInstructionTests()
        self.game.setUp()

    def test_bind_cross_table(self):
        g = self.game
        g.table.bind(g.host, g.piles[::-1], g.ids)
        for mode in ("constructed", "limited"):
            entries = (tuple(fixtures.printing(i) for i in range(10)) if mode == "constructed"
                       else (fixtures.printing(0, white=frozenset({6})),) * 3)
            other = prepare_attractions(
                players=("B",), decks=(AttractionDeckSpec("B", mode, entries),),
                pools={} if mode == "constructed" else {"B": entries}, main_ids=frozenset(),
                opponents={}, actions=(), rng=Random(17))
            with self.assertRaisesRegex(ValueError, "formats|printing facts"):
                g.table.bind(g.host, g.piles[:1] + other, g.ids)

    def test_command_membership(self):
        g = self.game
        top = g.ids["A"][-1]
        duplicate = g.host.state.players["B"].zones["command"]
        duplicate.append(top)
        with self.assertRaises(ValueError):
            g.run_action()
        self.assertFalse(g.host.moves)
        duplicate.remove(top)
        self.assertEqual(g.run_action(), (None, (top + "@1",)))
        replay = fixtures.restored(g.item)
        replay.context["attraction_resolution_0"]["binding"][-1] = False
        with self.assertRaises(ValueError):
            g.run_action(item=replay)
        self.assertEqual(len(g.host.events), 1)

    def test_visit_sources(self):
        g = self.game
        g.enter_all()
        card = g.cards[g.ids["A"][0]]
        with patch.object(g.host, "_semantic_event_sources", return_value=(card, card)):
            with self.assertRaises(ValueError):
                g.run_action("Roll to visit your Attractions.")
            with self.assertRaises(ValueError):
                g.table.visit_precombat(g.host, g.item, trigger_batch=[])
        self.assertFalse(g.host.logs)
        self.assertFalse(g.host.events)
        self.assertEqual(len(g.table.visit_subjects(g.host, "A")), 3)

    def test_closed_program(self):
        program = SimpleNamespace(
            trust_level="provisional", trigger_limit=None, ability_id="spell:front",
            destination=None, capability_dependencies=(), version=1, event="resolve",
            active_zone="stack", requires_arbiter=False, handlers=[], event_condition=None,
            cost_schema=None, target_schema=None, provenance={"template_id": "attraction-visit-v1"},
            effects=[{"op": "attraction_instruction", "action": "visit", "schema_version": 1}])
        self.assertTrue(provisional_attraction_program(program))
        program.version = True
        self.assertFalse(provisional_attraction_program(program))
        self.assertIsNone(fixtures.attraction_instruction("Visit — Claim the prize.\nPrize — Draw a card."))

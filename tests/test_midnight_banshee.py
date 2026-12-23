"""CR 105.2, 122.1, 603.2 and 608.2c for a current noncolor counter set."""

import scenario_protocol_fixture as scenario
import unittest
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.compiler.counter_placement_templates import fixed_counter_placement_set_effect_template
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.counter_placement_capability_shapes import fixed_counter_placement_set_node_capabilities
from test_qualified_zone_event_queries import query_record


class MidnightBansheeCompilerTests(unittest.TestCase):
    def test_color_exclusion_is_exact_and_requires_its_native_query_capability(self):
        text = "Put a -1/-1 counter on each nonblack creature."
        template = fixed_counter_placement_set_effect_template(text)
        self.assertIsNotNone(template)
        self.assertEqual(("B",), template.spec.query.colors_none)
        self.assertIsNone(template.target_schema)
        dependencies = fixed_counter_placement_set_node_capabilities(
            effects=template.effects, target_schema=None, mechanic_ids=template.mechanics,
        )
        self.assertIn("state_query.permanent.negative_color", dependencies)
        self.assertIn("counter.producer.fixed_permanent_set_effect", dependencies)
        for neighbor in (
            "Put a -1/-1 counter on each nonblack creature you control.",
            "Put a -1/-1 counter on each nonblack or green creature.",
            "Put a -1/-1 counter on each noncolorless creature.",
        ):
            with self.subTest(neighbor=neighbor):
                self.assertIsNone(fixed_counter_placement_set_effect_template(neighbor))
        forged = {**template.effects[0], "set": replace(template.spec, exclude_source=True).to_dict()}
        self.assertEqual((), fixed_counter_placement_set_node_capabilities(
            effects=(forged,), target_schema=None, mechanic_ids=template.mechanics,
        ))

        record = query_record("At the beginning of your upkeep, " + text[0].lower() + text[1:])
        ir = compile_oracle_card(
            record, capability_registry=load_default_capability_registry(), capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("step.begin", node.event)
        self.assertEqual(record.oracle_text, node.text)
        self.assertIn("state_query.permanent.negative_color", node.capability_dependencies)


class MidnightBansheeNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "midnight-banshee.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "public-negative-color-cards.json",
            fixtures / "midnight-banshee-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Upkeep counters", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_pinned_banshee_marks_all_nonblack_creatures_on_its_controllers_upkeep(self):
        game = self.session(122105002)
        # Each opponent can draw for the turn and finish cleanup with seven cards.
        for seat in "BCD":
            hand = game.state.players[seat].zones["hand"]
            game.engine.move_card(hand[-1], "library", position="bottom", log=False)
        source = self.add(game.engine, "Midnight Banshee", zone="hand")
        bear = self.add(game.engine, "Grizzly Bears")
        colorless = self.add(game.engine, "Generic Negative Colorless", seat="C")
        black_green = self.add(game.engine, "Yargle and Multani", seat="B")
        land = self.add(game.engine, "Generic Bound Plains", seat="D")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 3, "B": 3})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))

        self.until(game, lambda session: session.state.active_player == "B" and session.state.step == "upkeep")
        self.assertEqual(0, self.trigger_count(game, source))
        self.until(game, lambda session: session.state.active_player == "A" and session.state.step == "upkeep")
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertFalse(game.state.stack[-1].targets)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "pass"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertIsNone(self.resolve(game))

        for card, count in ((bear, 1), (colorless, 1), (black_green, 0), (source, 0), (land, 0)):
            self.assertEqual(count, game.state.cards[card.object_id].counters.get("-1/-1", 0), card.ref)
        self.replay(game)

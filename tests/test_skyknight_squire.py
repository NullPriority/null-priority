"""The source continuously gains flying and an additive type at its +1/+1 threshold."""

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

NAME = "Skyknight Squire"


class SkyknightSquireTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='source-counter-continuous.sqlite3',
        sources=('skyknight-squire-cards.json', 'bound-effect-program-cards.json'),
        deck_name='Source counter threshold',
        commander='Generic Bound Commander',
        land='Generic Bound Plains',
    )

    def test_compiler_uses_the_original_threshold_and_two_additions(self):
        card = self.db.lookup(NAME, fuzzy=False)

        def compile_card(text):
            return compile_oracle_card(replace(card, oracle_text=text),
                                       capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(card.oracle_text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = [node for node in ir.faces[0].nodes if node.kind == "static_ability"]
        descriptor, = node.handlers
        condition = FixedPublicStateConditionSpec.from_dict(descriptor["source_condition"])
        self.assertEqual(FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST, condition.kind)
        self.assertEqual((3, "+1/+1"), (condition.amount, condition.counter_name))
        self.assertEqual("source", descriptor["target"]["kind"])
        self.assertIn("Flying", descriptor["modifier"]["add_abilities"])
        typed, = descriptor["modifier"]["type_operations"]
        self.assertEqual(("add_types", "subtypes", ("Knight",)),
                         (typed["op"], typed["field"], tuple(typed["values"])))
        for changed in (
            card.oracle_text.replace("it has flying", "that creature has flying"),
            card.oracle_text.replace("a Knight in addition to its other types", "exactly a Knight"),
        ):
            self.assertNotEqual("exact", compile_card(changed).status)
        type_first = compile_card(card.oracle_text.replace(
            "has flying and is a Knight in addition to its other types",
            "is a Knight in addition to its other types and has flying",
        ))
        self.assertEqual("exact", type_first.status, type_first.material_residuals)

    def test_actual_creature_entries_cross_the_threshold_and_preserve_printed_types(self):
        game = self.session(2071923)
        source = self.add(game.engine, NAME, zone="hand")
        own = [self.add(game.engine, "Generic Bound Body", zone="hand", ref=f"own-creature-{i}") for i in range(3)]
        scenario.prepare_checkpoint(self, game, source, mana={"W": 5})

        def assert_source(current_game, count):
            current = current_game.state.cards[source.object_id]
            self.assertEqual("battlefield", current.zone)
            self.assertEqual(count, current.counters.get("+1/+1", 0))
            self.assertEqual(count >= 3, "flying" in current_game.engine._combat_keywords(current))
            data = current_game.engine._effective_card_data(current)
            _, subtypes, _ = current_game.engine._type_parts(data["type_line"])
            self.assertTrue({"cat", "scout"} <= set(subtypes))
            self.assertEqual(count >= 3, "knight" in subtypes)

        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        assert_source(game, 0)
        for count, card in enumerate(own, 1):
            self.cast(game, "A", card)
            self.assertIsNone(self.resolve(game))
            assert_source(game, count)
        resumed = self.replay(game, load=True)
        assert_source(resumed, 3)

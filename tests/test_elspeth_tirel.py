"""Elspeth Tirel resolves its printed fixed-set loyalty destruction."""

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

ELSPETH = "Elspeth Tirel"


class ElspethTirelTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='elspeth-tirel.sqlite3',
        sources=(
            'elspeth-tirel-cards.json',
            'attached-destruction-set-cards.json',
            'bound-effect-program-cards.json',
            'combat-removal-cards.json',
        ),
        deck_name='Elspeth Tirel',
        land='Generic Bound Plains',
    )

    def test_all_printed_loyalty_abilities_compile_exactly(self):
        card = self.db.lookup(ELSPETH, fuzzy=False)
        ir = compile_oracle_card(
            card, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(3, len(ir.faces[0].nodes))
        destruction = ir.faces[0].nodes[-1]
        self.assertIn("permanent.destroy.fixed_set", destruction.capability_dependencies)
        self.assertIsNone(destruction.target_schema)
        effect, = destruction.effects
        self.assertEqual("$source.zone_object", effect["source"])
        self.assertEqual(1, effect["source_incarnation_exclusion_version"])

    def test_minus_five_pays_loyalty_and_resolves_through_the_normal_action(self):
        for loyalty in (5, 6):
            with self.subTest(loyalty=loyalty):
                game = self.session(690050 + loyalty)
                source = self.add(game.engine, ELSPETH)
                source.counters["loyalty"] = loyalty
                land = self.add(game.engine, "Forest", seat="B")
                token = self.add(game.engine, "Grizzly Bears", seat="C", ref="fixture-bear-token")
                token.is_token = True
                token.object_kind = "token"
                creature = self.add(game.engine, "Grizzly Bears", seat="A")
                artifact = self.add(game.engine, "Sol Ring", seat="D")
                scenario.prepare_checkpoint(self, game, source)

                self.priority(game, "A")
                ability, = [row for row in game.engine._activated_abilities(source) if row.loyalty_delta == -5]
                action_id = f"activate:{source.ref}:{ability.ability_id}"
                offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                self.assertIn(action_id, {row["id"] for row in offered})
                command = {"action_id": action_id, "pay": "auto"}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                accepted = game.act("pilot:A", command)
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(loyalty - 5, game.state.cards[source.object_id].counters.get("loyalty", 0))
                self.assertEqual("battlefield", game.state.cards[artifact.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))

                for permanent, zone in (
                    (source, "battlefield" if loyalty == 6 else "graveyard"),
                    (land, "battlefield"),
                    (token, "battlefield"),
                    (creature, "graveyard"),
                    (artifact, "graveyard"),
                ):
                    self.assertEqual(zone, game.state.cards[permanent.object_id].zone, permanent.ref)
                self.replay(game, load=True)

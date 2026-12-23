"""A printed X target does not depend on its announced value."""

import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class PrintedXStackCounterTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="printed-x-stack-counter.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "printed-x-stack-counter-cards.json",
        ),
        deck_name="Printed X stack target",
        commander="Generic Bound Commander",
        land="Generic Bound Plains",
    )

    def test_frontline_medic_targets_printed_x_at_zero_and_preserves_the_payment(self):
        for paid in (False, True):
            with self.subTest(paid=paid):
                game = self.session(60368040 + paid)
                source = self.add(game.engine, "Frontline Medic")
                ordinary = self.add(game.engine, "Ornithopter", seat="B", zone="hand")
                variable = self.add(game.engine, "Walking Ballista", seat="B", zone="hand")
                scenario.prepare_checkpoint(self, game, source, actor="B", active="B", mana={"C": 5})

                self.cast_for(game, "B", ordinary)
                self.priority(game, "A")
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                self.assertFalse(any(row["id"].startswith(f"activate:{source.ref}:") for row in actions))
                self.resolve_top(game)
                self.assertEqual("battlefield", game.state.cards[ordinary.object_id].zone)

                self.priority(game, "B")
                option = self.action(game, "B", variable)
                result = game.act("pilot:B", {"action_id": option["id"], "x": int(paid), "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.priority(game, "A")
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                activation, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
                original, = game.state.stack
                self.assertEqual([original.ref], activation["target_schema"]["legal_refs"])
                result = game.act("pilot:A", {"action_id": activation["id"], "targets": [original.ref], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
                game = self.replay(game, load=True)
                result = game.act("pilot:B", {"action_id": "choose", "pay": paid})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield" if paid else "graveyard", game.state.cards[variable.object_id].zone)
                self.replay(game, load=True)

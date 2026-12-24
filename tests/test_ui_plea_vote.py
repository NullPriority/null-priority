"""An exact Plea for Power node alone cannot authorize a public ballot."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quorune import GameService
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.draw_library_plea_sail_runtime import (
    PLEA_FOR_POWER_NAME, PLEA_FOR_POWER_OP, PLEA_FOR_POWER_ORACLE_ID,
)
from scripts.build_test_database import build_fixture_database
from test_public_library_piles import FIXTURES, PublicLibraryPileFixture


class PleaVoteTests(PublicLibraryPileFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Plea", [DeckEntry("Generic Bound Commander", 1, "commander"),
                     DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"],
        )
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        path = Path(temporary.name)
        card = {
            "name": PLEA_FOR_POWER_NAME, "oracle_id": PLEA_FOR_POWER_ORACLE_ID,
            "mana_cost": "{3}{U}", "cmc": 4, "type_line": "Sorcery",
            "layout": "normal", "colors": ["U"], "color_identity": ["U"],
            "legalities": {"commander": "legal"},
            "oracle_text": "Will of the council \u2014 Starting with you, each player votes for time or knowledge. "
                           "If time gets more votes, take an extra turn after this one. "
                           "If knowledge gets more votes or the vote is tied, draw three cards.",
        }
        fixture = path / "plea.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [card]}), encoding="utf8")
        build_fixture_database([FIXTURES / "bound-effect-program-cards.json", fixture], path / "db")
        cls.db = CardDatabase(path / "db")

    def test_exact_vote_requires_arbitration_and_has_no_strict_cast(self):
        record = self.db.lookup(PLEA_FOR_POWER_NAME)
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertIn(PLEA_FOR_POWER_OP, default_semantic_choice_registry().operations)
        program, = generated_programs(self.db, record, capability_registry=self.registry)
        self.assertEqual([PLEA_FOR_POWER_OP], [effect["op"] for effect in program.effects])
        self.assertEqual("provisional", program.trust_level)
        self.assertTrue(program.requires_arbiter)

        game, spell, *_ = self.scene(53124, seats="AB", count=0, spell_name=PLEA_FOR_POWER_NAME)
        native = compile_best_available_card_program(
            self.db, record, semantic_registry=game.engine.semantics,
            capability_registry=self.registry, capability_profile="commander_review",
        )
        binding = bind_card_program_runtime(native, capability_registry=self.registry, profile="commander_review")
        ability, = binding["ability_bindings"]
        self.assertTrue(ability["capability_closure"]["trusted"])
        self.assertEqual([PLEA_FOR_POWER_OP], ability["unregistered_legacy_operations"])
        self.assertEqual(["trust_basis:unresolved"], binding["blockers"])
        self.assertFalse(binding["strict_capability_ready"])
        self.assertEqual("trusted_only", game.state.config.semantic_policy)
        self.prepare(game, actor="A", active="A", mana={"C": 3, "U": 1})
        decision = GameService(game).observe("pilot:A", full=True)["decision"]
        self.assertEqual("priority", decision["kind"])
        actions = {row["id"] for row in decision["legal_actions"]}
        self.assertIn("pass", actions)
        self.assertNotIn("cast:" + spell.ref, actions)

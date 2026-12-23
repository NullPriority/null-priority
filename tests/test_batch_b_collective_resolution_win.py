"""Original collective land/color win, public scope and replay witnesses."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.upkeep_game_win import COLLECTIVE_RESOLUTION_WIN_FIELD
from scripts.build_test_database import build_fixture_database


class CollectiveResolutionWinWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "chromatic-atlas.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": [], "color_identity": [], "mana_cost": "", "cmc": 0, "oracle_text": ""}
        colors = ["W", "U", "B", "R", "G"]
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000901178", "name": "Complete the Atlas",
             "type_line": "Sorcery", "mana_cost": "{1}", "cmc": 1,
             "oracle_text": "If you control a land of every basic land type and a creature of every color, you win the game."},
            {"oracle_id": "00000000-0000-4000-8000-000000901179", "name": "Great Confluence",
             "type_line": "Land — Plains Island Swamp Mountain Forest"},
            {"oracle_id": "00000000-0000-4000-8000-000000901180", "name": "Spectrum Caravan",
             "type_line": "Creature — Construct", "colors": colors, "color_identity": colors,
             "mana_cost": "{W}{U}{B}{R}{G}", "cmc": 5, "power": "2", "toughness": "2"},
            {"oracle_id": "00000000-0000-4000-8000-000000901181", "name": "Chromatic Emblem",
             "type_line": "Artifact", "colors": colors, "color_identity": colors,
             "mana_cost": "{W}{U}{B}{R}{G}", "cmc": 5},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        path = folder / "chromatic-atlas.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Complete the Atlas", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _begin(self, seed, *, case):
        game = self.session(seed)
        spell = self.add(game.engine, "Complete the Atlas", zone="hand")
        land = self.add(game.engine, "Great Confluence", seat="B" if case == "foreign_land" else "A")
        if case == "phased_land":
            land.phased_out = True
        self.add(game.engine, "Chromatic Emblem" if case == "noncreature" else "Spectrum Caravan",
                 seat="C" if case == "foreign_creature" else "A")
        scenario.prepare_checkpoint(self, game, spell, mana={"C": 1})
        self.cast(game, "A", spell)
        self.assertFalse(game.state.game_over)
        return game, spell

    def test_multityped_nonbasic_land_and_multicolored_creature_can_cover_every_term(self):
        for case in ("winner", "foreign_land", "phased_land", "foreign_creature", "noncreature"):
            with self.subTest(case=case):
                game, _ = self._begin(901178 + len(case), case=case)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual((case == "winner", "A" if case == "winner" else None),
                                 (game.state.game_over, game.state.winner))
                self.replay(game, load=True)

    def test_only_the_whole_original_untargeted_spell_may_bind_the_condition(self):
        game, spell = self._begin(901187, case="winner")
        ir = compile_oracle_card(self.db.lookup("Complete the Atlas"), capability_registry=self.registry,
                                 capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        instruction, = program.effects
        self.assertEqual(1, instruction[COLLECTIVE_RESOLUTION_WIN_FIELD])
        for program_variant in (replace(program, event="step.begin", active_zone="battlefield"),
                                replace(program, effects=({**instruction, "player": "B"},)),
                                replace(program, effects=({**instruction, COLLECTIVE_RESOLUTION_WIN_FIELD: True},))):
            result = bind_semantic_program_runtime(program_variant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)

    def test_bypassing_one_coverage_mask_changes_the_meaning(self):
        game, _ = self._begin(901188, case="noncreature")
        with patch("quorune.rules.upkeep_game_win.bind_collective_resolution_win",
                   side_effect=lambda host, stack, original: {"op": "win_game", "player": stack.controller}) as bypass:
            self.assertIsNone(self.resolve(game))
        bypass.assert_called_once()
        self.assertEqual("A", game.state.winner)

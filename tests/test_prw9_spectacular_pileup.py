"""PRW9: Spectacular Pileup (creatures and Vehicles union query) and python_power_aggregate library controller=None."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"
CARDS = [
    {
        "oracle_id": "prw9-spectacular-pileup",
        "name": "Spectacular Pileup",
        "mana_cost": "{3}{W}{W}",
        "cmc": 5.0,
        "type_line": "Sorcery",
        "oracle_text": (
            "All creatures and Vehicles lose indestructible until end of turn, "
            "then destroy all creatures and Vehicles.\n"
            "Cycling {2} ({2}, Discard this card: Draw a card.)"
        ),
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": ["Cycling"],
        "layout": "normal",
        "released_at": "2025-02-14",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "prw9-indestructible-creature",
        "name": "PRW9 Indestructible Creature",
        "mana_cost": "{2}",
        "cmc": 2.0,
        "type_line": "Creature — Golem",
        "oracle_text": "Indestructible",
        "power": "2",
        "toughness": "2",
        "colors": [],
        "color_identity": [],
        "keywords": ["Indestructible"],
        "layout": "normal",
        "released_at": "2025-02-14",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "prw9-indestructible-vehicle",
        "name": "PRW9 Indestructible Vehicle",
        "mana_cost": "{2}",
        "cmc": 2.0,
        "type_line": "Artifact — Vehicle",
        "oracle_text": "Indestructible",
        "power": "4",
        "toughness": "4",
        "colors": [],
        "color_identity": [],
        "keywords": ["Indestructible"],
        "layout": "normal",
        "released_at": "2025-02-14",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "prw9-indestructible-artifact",
        "name": "PRW9 Indestructible Relic",
        "mana_cost": "{2}",
        "cmc": 2.0,
        "type_line": "Artifact",
        "oracle_text": "Indestructible",
        "colors": [],
        "color_identity": [],
        "keywords": ["Indestructible"],
        "layout": "normal",
        "released_at": "2025-02-14",
        "legalities": {"commander": "legal"},
    },
]


class _FakeRow:
    __slots__ = (
        "zone", "controller", "types", "subtypes", "supertypes",
        "colors", "keywords", "phased_out", "effective_power", "effective_toughness",
    )

    def __init__(self, *, zone, controller, types, power=None, toughness=None):
        self.zone = zone
        self.controller = controller
        self.types = types
        self.subtypes = ()
        self.supertypes = ()
        self.colors = ()
        self.keywords = ()
        self.phased_out = False
        self.effective_power = power
        self.effective_toughness = toughness


class SpectacularPileupAndPowerAggregateTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        tmp = Path(cls.temporary.name)
        fixture_path = tmp / "prw9-cards.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "source": "PRW9 Spectacular Pileup", "cards": CARDS}),
            encoding="utf-8",
        )
        db_path = tmp / "prw9.sqlite3"
        build_fixture_database(
            [fixture_path, ROOT / "tests/fixtures/bound-effect-program-cards.json"],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition(
            "PRW9 Spectacular Pileup",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [commander],
        )

    def test_prw9_spectacular_pileup_destroys_creatures_and_uncrewed_vehicles_only(self):
        record = self.db.lookup("Spectacular Pileup", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile=PROFILE, trust_level="trusted",
        )
        self.assertEqual(3, len(programs))
        for program in programs:
            bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)
            self.assertTrue(bound["strict"], bound["blockers"])

        game = self.session(901_001)
        pileup = self.add(game.engine, "Spectacular Pileup", zone="hand")
        creature = self.add(game.engine, "PRW9 Indestructible Creature", seat="B")
        vehicle = self.add(game.engine, "PRW9 Indestructible Vehicle", seat="C")
        relic = self.add(game.engine, "PRW9 Indestructible Relic", seat="D")
        self.prepare(game, mana={"C": 3, "W": 2})
        self.priority(game, "A")
        self.checkpoint(game)
        self.cast(game, "A", pileup)
        self.assertIsNone(self.resolve(game))

        self.assertEqual("graveyard", game.state.cards[creature.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[vehicle.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[relic.object_id].zone)
        self.assertIn(
            "indestructible",
            {kw.casefold() for kw in game.engine._effective_card_data(game.state.cards[relic.object_id]).get("keywords", ())},
        )
        self.replay(game, load=True)

    def test_prw9_power_aggregate_handles_none_controller_in_library(self):
        rows = (
            _FakeRow(zone="library", controller=None, types=("creature",), power=5, toughness=5),
            _FakeRow(zone="battlefield", controller="A", types=("creature",), power=3, toughness=3),
        )
        # Non-battlefield library row with controller=None must not abort numeric_creature_positions.
        # predicate=(0, False, 5) matches power == 5 / at_least / at_most — assert non-None list returned.
        lib_positions = native.numeric_creature_positions(rows, _FakeRow, None, (0, True, 4), zone="library")
        self.assertIsNotNone(lib_positions)
        bf_positions = native.numeric_creature_positions(rows, _FakeRow, "A", (0, True, 4), zone="library")
        self.assertEqual([], bf_positions)
        # Public battlefield total skips the library row with controller=None rather than aborting.
        self.assertEqual((3, 1), native.public_power_totals(rows, _FakeRow))

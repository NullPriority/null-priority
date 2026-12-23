from __future__ import annotations
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from common import ROOT
from quorune.carddb import CardDatabase, CardRecord
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


def focused_card_database(directory: str) -> CardDatabase:
    database = Path(directory) / "fixed-source-sequences.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "counter-replacement-cards.json",
            ROOT / "tests" / "fixtures" / "exhaust-source-sequences.json",
        ],
        database,
    )
    return CardDatabase(database)


class FixedSourceEffectSequenceCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.pacesetter = cls.db.lookup("Pacesetter Paragon")
        cls.loot = cls.db.lookup("Loot, the Pathfinder")
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown()

    def record(
        self,
        text: str,
        *,
        name: str = "Exhaust Fixture",
        type_line: str = "Creature — Test",
        keywords: tuple[str, ...] = ("Exhaust",),
    ) -> CardRecord:
        return replace(
            self.pacesetter,
            oracle_id="fixture:fixed-source-sequence",
            name=name,
            oracle_text=text,
            type_line=type_line,
            keywords=keywords,
        )

    def compile(self, text: str, **kwargs):
        return compile_oracle_card(
            self.record(text, **kwargs),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_exhaust_turn_exception_requires_player_activation_start_history(self):
        base = (
            "Exhaust — {0}: Put a +1/+1 counter on this creature. "
            "It gains flying until end of turn."
        )
        self.assertEqual("exact", self.compile(base).status)
        conditional = self.compile(
            base + "\nYou may activate exhaust abilities of permanents you control as though "
            "they hadn’t been activated if you haven’t activated an exhaust ability this turn."
        )
        self.assertNotEqual("exact", conditional.status)
        self.assertTrue(conditional.material_residuals)

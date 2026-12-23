"""Narrow fixture database for ordinary multiplayer activation and replay tests."""

from pathlib import Path
import tempfile

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from scripts.build_test_database import build_fixture_database
from native_database_fixture import finish_bound_native_database


class ActivatedOracleFixture(InheritedNativeFixture):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "activation.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures" / cls.fixture,
        ], path)
        finish_bound_native_database(cls, path, deck_name="Activation")

    def play(self, game, action, **fields):
        self.priority(game, "A")
        result = game.act("pilot:A", {"action_id": action, **fields})
        self.assertTrue(result.ok, result.summary)

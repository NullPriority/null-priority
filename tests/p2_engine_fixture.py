"""Portable card sources for the P2 engine suites."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from quorune.carddb import CardDatabase
from scripts.build_test_database import build_fixture_database


def engine_fixture_database(cls: type[TestCase], *sources: str) -> CardDatabase:
    directory = TemporaryDirectory()
    cls.addClassCleanup(directory.cleanup)
    path = Path(directory.name) / "engine.sqlite3"
    fixtures = Path(__file__).parent / "fixtures"
    build_fixture_database([
        fixtures / "bounded-hand-cast-cards.json",
        fixtures / "commander-identity-mana-cards.json",
        *(fixtures / name for name in sources),
    ], path)
    db = CardDatabase(path)
    cls.addClassCleanup(db.close)
    return db

"""Shared construction for native database fixtures with fixed literal inputs."""

from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


def finish_native_database(
    cls,
    path,
    *,
    deck_name: str | None = None,
    commander: str = "Isamaru, Hound of Konda",
    land: str = "Plains",
    land_count: int = 30,
    registry: bool = True,
    cleanup_database: bool = False,
):
    """Open a built fixture and attach its requested class-owned resources."""
    cls.db = CardDatabase(path)
    if cleanup_database:
        cls.addClassCleanup(cls.db.close)
    if registry:
        cls.registry = load_default_capability_registry()
    if deck_name is not None:
        cls.deck = DeckDefinition(
            deck_name,
            [DeckEntry(commander, 1, "commander"), DeckEntry(land, land_count)],
            [commander],
        )


def native_database_setup(
    *,
    filename: str,
    sources: tuple[str, ...],
    deck_name: str | None = None,
    commander: str = "Isamaru, Hound of Konda",
    land: str = "Plains",
    land_count: int = 30,
    registry: bool = True,
    cleanup_temporary: bool = False,
    cleanup_database: bool = False,
) -> classmethod:
    """Keep a local classmethod with fixed inputs and fresh owned resources.

    Existing callers retain their registry, two-entry deck and teardown policy.
    Cleanup registrations are opt-in and occur immediately after acquisition.
    """
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        if cleanup_temporary:
            cls.addClassCleanup(cls.temporary.cleanup)
        path = Path(cls.temporary.name) / filename
        build_fixture_database(
            [ROOT / "tests/fixtures" / name for name in sources],
            path,
        )
        finish_native_database(
            cls, path, deck_name=deck_name, commander=commander,
            land=land, land_count=land_count, registry=registry,
            cleanup_database=cleanup_database,
        )

    return setUpClass

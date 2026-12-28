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
    original: tuple[str, str, str] | None = None,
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
        inputs = [ROOT / "tests/fixtures" / name for name in sources]
        if original is not None:
            from fixture_db_support import verified_original_fixture

            filename_in_sources, card_name, oracle_id = original
            if sources.count(filename_in_sources) != 1:
                raise ValueError("Expected one compact source for the verified card")
            index = sources.index(filename_in_sources)
            inputs[index], _ = verified_original_fixture(
                inputs[index], path.parent, card_name, oracle_id, keep_support=True,
            )
        build_fixture_database(inputs, path)
        finish_native_database(
            cls, path, deck_name=deck_name, commander=commander,
            land=land, land_count=land_count, registry=registry,
            cleanup_database=cleanup_database,
        )

    return setUpClass


def bound_native_database_setup(
    *,
    filename: str,
    sources: tuple[str, ...],
    original: tuple[str, str, str] | None = None,
    deck_name: str,
    land_count: int = 30,
    cleanup_temporary: bool = False,
    cleanup_database: bool = False,
) -> classmethod:
    """Build a native fixture with the shared Generic Bound commander and land."""
    return native_database_setup(
        filename=filename, sources=sources, deck_name=deck_name, original=original,
        commander="Generic Bound Commander", land="Generic Bound Plains",
        land_count=land_count, cleanup_temporary=cleanup_temporary,
        cleanup_database=cleanup_database,
    )


def finish_bound_native_database(cls, path, *, deck_name: str, land_count: int = 30):
    """Attach the database, registry and Generic Bound deck after a local build."""
    finish_native_database(
        cls, path, deck_name=deck_name,
        commander="Generic Bound Commander", land="Generic Bound Plains",
        land_count=land_count,
    )


def native_database_teardown(
    *,
    database_attributes: tuple[str, ...] = ("db",),
    temporary_attribute: str | None = "temporary",
) -> classmethod:
    """Close fixture databases in order, then release the temporary directory.

    A failed close stops teardown at that operation. Resource attributes are
    resolved on the receiving class when reached, including for inherited or
    borrowed teardown methods. Each fixture keeps its own named descriptor.
    """
    @classmethod
    def tearDownClass(cls):
        for attribute in database_attributes:
            getattr(cls, attribute).close()
        if temporary_attribute is not None:
            getattr(cls, temporary_attribute).cleanup()

    return tearDownClass

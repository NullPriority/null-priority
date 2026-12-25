"""Shared fixture-backed CardDatabase helper builders for test modules."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from quorune.carddb import CardDatabase
from scripts.build_test_database import build_fixture_database

ROOT = Path(__file__).resolve().parents[1]
FIXTURES_DIR = ROOT / "tests" / "fixtures"


def resolve_fixture_path(fixture: str | Path) -> Path:
    """Resolve a fixture filename under ``tests/fixtures`` or preserve a path."""
    path = Path(fixture)
    return path if path.is_absolute() else FIXTURES_DIR / path


def build_fixture_card_database(
    directory: str | Path,
    db_filename: str,
    fixtures: Sequence[str | Path],
) -> CardDatabase:
    """Build a fixture-backed ``CardDatabase`` in ``directory / db_filename``."""
    database = Path(directory) / db_filename
    build_fixture_database(
        [resolve_fixture_path(item) for item in fixtures],
        database,
    )
    return CardDatabase(database)

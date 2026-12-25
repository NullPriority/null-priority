"""Shared fixture-backed CardDatabase helper builders for test modules."""

from __future__ import annotations

from collections.abc import Sequence
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from quorune.carddb import CardDatabase
from scripts.build_test_database import build_fixture_database

ROOT = Path(__file__).resolve().parents[1]
FIXTURES_DIR = ROOT / "tests" / "fixtures"
DEFAULT_BOUND_FIXTURES: tuple[Path, ...] = (
    FIXTURES_DIR / "bound-effect-program-cards.json",
)
DEFAULT_BOUND_COMMANDER = "Generic Bound Commander"
DEFAULT_BOUND_DECK_ENTRIES: tuple[tuple[str, int], ...] = (
    (DEFAULT_BOUND_COMMANDER, 1),
    ("Generic Bound Body", 29),
    ("Generic Bound Plains", 30),
)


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


def setup_bound_effect_program_cls(
    cls: Any,
    db_filename: str,
    pinned_db_path: str | Path,
    *,
    fixture_paths: Sequence[str | Path] | None = None,
    deck_name: str = "Bound",
    deck_entries: Sequence[tuple[str, int]] | None = None,
    commanders: Sequence[str] | None = None,
) -> None:
    """Populate bound-effect-program test class fixtures on ``cls``."""
    from quorune.deck import DeckDefinition, DeckEntry
    from quorune.rules.capabilities import load_default_capability_registry

    cls.temporary = TemporaryDirectory()
    path = Path(cls.temporary.name) / db_filename
    fixtures = (
        [resolve_fixture_path(item) for item in fixture_paths]
        if fixture_paths is not None
        else list(DEFAULT_BOUND_FIXTURES)
    )
    build_fixture_database(fixtures, path)
    cls.db = CardDatabase(path)
    cls.pinned_db = CardDatabase(pinned_db_path)
    cls.registry = load_default_capability_registry()
    entries = (
        list(deck_entries)
        if deck_entries is not None
        else list(DEFAULT_BOUND_DECK_ENTRIES)
    )
    commander_names = (
        list(commanders)
        if commanders is not None
        else [DEFAULT_BOUND_COMMANDER]
    )
    cls.deck = DeckDefinition(
        deck_name,
        [DeckEntry(name, count) for name, count in entries],
        commander_names,
    )


def setup_inline_cards_fixture_cls(
    cls: Any,
    db_filename: str,
    fixture_filename: str,
    source_label: str,
    cards: Sequence[dict[str, Any]],
    *,
    extra_fixture_paths: Sequence[str | Path] | None = None,
    deck_name: str | None = None,
    commander: str = DEFAULT_BOUND_COMMANDER,
    plains_name: str = "Generic Bound Plains",
    plains_count: int = 30,
) -> None:
    """Populate inline-card fixture test class state with cleanup hooks."""
    from quorune.deck import DeckDefinition, DeckEntry
    from quorune.rules.capabilities import load_default_capability_registry

    cls.temporary = TemporaryDirectory()
    cls.addClassCleanup(cls.temporary.cleanup)
    tmp = Path(cls.temporary.name)
    fixture_path = tmp / fixture_filename
    fixture_path.write_text(
        json.dumps({"schema_version": 1, "source": source_label, "cards": list(cards)}),
        encoding="utf-8",
    )
    db_path = tmp / db_filename
    extras = (
        [resolve_fixture_path(item) for item in extra_fixture_paths]
        if extra_fixture_paths is not None
        else list(DEFAULT_BOUND_FIXTURES)
    )
    build_fixture_database([fixture_path, *extras], db_path)
    cls.db = CardDatabase(db_path)
    cls.addClassCleanup(cls.db.close)
    cls.registry = load_default_capability_registry()
    cls.deck = DeckDefinition(
        deck_name if deck_name is not None else source_label,
        [DeckEntry(commander, 1, "commander"), DeckEntry(plains_name, plains_count)],
        [commander],
    )


def assert_b10_compiles_exact_strict(
    tc: Any,
    card_name: str,
    *,
    profile: str = "commander_review",
) -> None:
    """Assert a card compiles exact, closes capability trust, and binds strictly."""
    from quorune.card_programs.adapters import compile_best_available_card_program
    from quorune.card_programs.binding import bind_card_program_runtime
    from quorune.oracle_ir import compile_oracle_card
    from quorune.semantics import SemanticRegistry

    record = tc.pinned_db.lookup(card_name, fuzzy=False)
    ir = compile_oracle_card(
        record, capability_registry=tc.registry, capability_profile=profile,
    )
    tc.assertEqual("exact", ir.status, ir.material_residuals)
    tc.assertEqual((), ir.material_residuals)
    program = compile_best_available_card_program(
        tc.pinned_db,
        record,
        semantic_registry=SemanticRegistry(),
        capability_registry=tc.registry,
        capability_profile=profile,
    )
    tc.assertEqual("capability_closed", program.trust_closure.get("trust_basis"))
    tc.assertEqual([], program.trust_closure.get("blockers"))
    bound = bind_card_program_runtime(
        program, capability_registry=tc.registry, profile=profile,
    )
    tc.assertEqual([], bound.get("blockers"))

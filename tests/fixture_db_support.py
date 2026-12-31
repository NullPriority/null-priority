"""Shared fixture-backed CardDatabase helper builders for test modules."""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

from quorune.carddb import CardDatabase, CardRecord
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
    record: CardRecord,
    *,
    profile: str = "commander_review",
) -> None:
    """Assert a card compiles exact, closes capability trust, and binds strictly."""
    from quorune.card_programs.adapters import compile_best_available_card_program
    from quorune.card_programs.binding import bind_card_program_runtime
    from quorune.oracle_ir import compile_oracle_card
    from quorune.semantics import SemanticRegistry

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


def setup_bound_fixture_class(
    cls: Any,
    fixture_files: Sequence[str | Path],
    *,
    deck_name: str,
    db_filename: str = "cards.sqlite3",
    commander: str = DEFAULT_BOUND_COMMANDER,
    land: str = "Generic Bound Plains",
    land_count: int = 30,
) -> None:
    """Populate bound fixture test class state without extra cleanup hooks."""
    from quorune.deck import DeckDefinition, DeckEntry
    from quorune.rules.capabilities import load_default_capability_registry

    cls.temporary = TemporaryDirectory()
    db_path = Path(cls.temporary.name) / db_filename
    build_fixture_database([resolve_fixture_path(item) for item in fixture_files], db_path)
    cls.db = CardDatabase(db_path)
    cls.registry = load_default_capability_registry()
    cls.deck = DeckDefinition(
        deck_name,
        [DeckEntry(commander, 1, "commander"), DeckEntry(land, land_count)],
        [commander],
    )


def assert_original_and_native_mutation_blocks(
    test_case: Any,
    record: CardRecord,
    patch_target: str,
    *,
    compile_fn: Callable[..., Any],
    return_value: Any = False,
) -> None:
    """Assert exact commander_review compile and fail-closed native patch mutation."""
    opts = {
        "capability_registry": test_case.registry,
        "capability_profile": "commander_review",
    }
    ir = compile_fn(record, **opts)
    test_case.assertEqual("exact", ir.status, ir.material_residuals)
    with patch(patch_target, return_value=return_value):
        test_case.assertNotEqual("exact", compile_fn(record, **opts).status)


def compile_commander_review_programs(
    test_case: Any,
    record: CardRecord,
    expected_count: int,
    *,
    compile_fn: Callable[..., Any],
    generated_programs_fn: Callable[..., Any],
) -> tuple[CardRecord, Any, list[Any]]:
    """Lookup card, assert exact commander_review IR, and assert program count."""
    ir = compile_fn(
        record,
        capability_registry=test_case.registry,
        capability_profile="commander_review",
    )
    test_case.assertEqual(ir.status, "exact")
    test_case.assertEqual(ir.faces[0].residuals, ())
    programs = generated_programs_fn(
        test_case.db,
        record,
        capability_registry=test_case.registry,
        capability_profile="commander_review",
    )
    test_case.assertEqual(len(programs), expected_count)
    return record, ir, programs


def attach_fixture_db_deck(
    cls: Any,
    db_path: str | Path,
    deck_name: str,
    *,
    commander: str = DEFAULT_BOUND_COMMANDER,
    land: str = "Generic Bound Plains",
    land_count: int = 30,
    db: CardDatabase | None = None,
) -> None:
    """Attach ``db``, default capability ``registry``, and a 2-entry ``deck``."""
    from quorune.deck import DeckDefinition, DeckEntry
    from quorune.rules.capabilities import load_default_capability_registry

    cls.db = db if db is not None else CardDatabase(db_path)
    cls.registry = load_default_capability_registry()
    cls.deck = DeckDefinition(
        deck_name,
        [DeckEntry(commander, 1, "commander"), DeckEntry(land, land_count)],
        [commander],
    )


def setup_pinned_db_path_cls(cls: Any) -> None:
    """Attach default capability ``registry`` and resolved ``pinned_db`` path."""
    from quorune.rules.capabilities import load_default_capability_registry
    from common import resolve_pinned_card_db

    cls.registry = load_default_capability_registry()
    cls.pinned_db = resolve_pinned_card_db()


def verified_original_fixture(
    compact: Path, folder: Path, name: str, oracle_id: str, *, keep_support: bool = False,
) -> tuple[Path, dict]:
    """Use the configured catalog for gameplay and keep the compact row as an independent control."""
    import os
    from scripts.build_test_database import export_fixture
    from scripts.compact_ci_dependencies import read_card_fixture

    data = read_card_fixture(compact)
    if data.get("schema_version") != 1:
        raise ValueError(f"Unsupported original fixture: {compact}")
    card, = [c for c in data["cards"] if c["oracle_id"] == oracle_id or c["name"] == name]
    if (card["oracle_id"], card["name"]) != (oracle_id, name):
        raise ValueError(f"Unexpected compact identity for {name}")
    rulings = [r for r in data.get("rulings", ()) if r["oracle_id"] == oracle_id]
    expected = {"schema_version": 1, "cards": [card], "rulings": rulings}
    selected = folder / f"original-{oracle_id}.json"
    pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
    if pinned is None and "QUORUNE_PINNED_ORACLE_SHA256" not in os.environ:
        if keep_support:
            return compact, expected
        selected.write_text(json.dumps(expected), encoding="utf-8")
        return selected, expected
    if not pinned or not Path(pinned).is_absolute() or not Path(pinned).is_file():
        raise ValueError("A pinned fixture requires an absolute catalog file")
    export_fixture(Path(pinned), selected, deck_paths=[], extra_names=[name])
    actual = read_card_fixture(selected)
    if (actual.get("schema_version") != 1 or actual["cards"] != expected["cards"]
            or actual["rulings"] != expected["rulings"]):
        raise ValueError(f"Pinned card or rulings differ from {compact.name} for {name}")
    if not keep_support:
        return selected, expected

    # Preserve the rest of this fixture without ever merging two copies of the primary.
    combined = folder / f"with-support-{oracle_id}.json"
    data["cards"] = [actual["cards"][0] if c["oracle_id"] == oracle_id else c for c in data["cards"]]
    data["rulings"] = [r for r in data.get("rulings", ()) if r["oracle_id"] != oracle_id] + actual["rulings"]
    combined.write_text(json.dumps(data), encoding="utf-8")
    return combined, expected


def write_fixture_card_subset(
    fixtures_dir: str | Path,
    folder: str | Path,
    basename: str,
    names: Collection[str],
    *,
    by_sorted_key: bool = False,
) -> Path:
    """Filter a JSON fixture's cards and rulings by exact name set and write it."""
    data = json.loads((Path(fixtures_dir) / basename).read_bytes())
    wanted = set(names)
    rows = data["cards"]
    if isinstance(rows, dict):
        rows = [rows[name] for name in sorted(wanted)] if by_sorted_key else rows.values()
    cards = [row for row in rows if row.get("name") in wanted]
    assert wanted == {row["name"] for row in cards}
    ids = {row["oracle_id"] for row in cards}
    data["cards"] = cards
    data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
    path = Path(folder) / basename
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def assert_selected_card_matches_fixture(test_case, name):
    """Compare the exercised record and all rulings with the selected catalog, when provided."""
    import os
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from scripts.build_test_database import export_fixture
    from scripts.compact_ci_dependencies import read_card_fixture

    with TemporaryDirectory() as temp:
        for key in ("MTG_CARD_DB", "QUORUNE_PINNED_CARD_DB"):
            if source := os.environ.get(key):
                selected = Path(temp) / (key + ".json")
                export_fixture(Path(source), selected, deck_paths=[], extra_names=[name])
                actual = read_card_fixture(selected)
                from scripts.build_test_database import _card_payload

                card = test_case.db.lookup(name, fuzzy=False)
                test_case.assertEqual([_card_payload(card)], actual["cards"], key)
                rulings = [
                    {"oracle_id": row.oracle_id, "comment": row.comment, "source": row.source,
                     "published_at": row.published_at}
                    for row in test_case.db.rulings(card)
                ]
                test_case.assertCountEqual(rulings, actual["rulings"], key)


def assert_effect_profile_boundary(test_case, *, name, owner, marker, prior_name, prior_owner, prior_db=None):
    """Exercise normal registration, original lowering and independent per-profile rebinding."""
    from dataclasses import replace
    from quorune.card_programs.binding import bind_semantic_program_runtime
    from quorune.oracle_ir import compile_oracle_card
    from test_controller_creature_keyword_absence import register_card_record

    registry = test_case.registry
    previous = prior_db if prior_db is not None else test_case.db
    original = test_case.db.lookup(name, fuzzy=False)
    prior = previous.lookup(prior_name, fuzzy=False)
    ready, semantics = register_card_record(test_case.db, registry, original)
    test_case.assertTrue(ready["strict_capability_ready"], ready["blockers"])
    programs = list(semantics.programs_for_oracle(original.oracle_id))
    current, = [p for p in programs if owner in p.capability_dependencies]
    ready, old_semantics = register_card_record(previous, registry, prior)
    test_case.assertTrue(ready["strict_capability_ready"], ready["blockers"])
    prior_program, = [p for p in old_semantics.programs_for_oracle(prior.oracle_id)
                      if prior_owner in p.capability_dependencies]

    def check_binding(program, profile, *, strip_owner=False):
        dependencies = tuple(key for key in program.capability_dependencies if not strip_owner or key != owner)
        closure = registry.closure(dependencies, profile=profile).to_dict()
        # Preserve the trusted source and review metadata when withdrawing the owner.
        metadata = dict(program.provenance)
        if strip_owner:
            test_case.assertIn(owner, program.capability_dependencies)
            test_case.assertNotIn(owner, dependencies)
        metadata["capability_closure_fingerprint"] = closure["fingerprint"]
        scoped = replace(program, capability_dependencies=dependencies, capability_closure=closure,
                         provenance=metadata)
        return bind_semantic_program_runtime(scoped, capability_registry=registry, profile=profile)

    for profile in ("commander_review", "commander_duel", "traditional"):
        with test_case.subTest(profile=profile):
            old = compile_oracle_card(prior, capability_registry=registry, capability_profile=profile)
            test_case.assertEqual("exact", old.status, old.material_residuals)
            retained = check_binding(prior_program, profile)
            test_case.assertTrue(retained["strict"], retained["blockers"])
            for sibling in programs:
                if sibling is not current:
                    retained = check_binding(sibling, profile)
                    test_case.assertTrue(retained["strict"], retained["blockers"])
            ir = compile_oracle_card(original, capability_registry=registry, capability_profile=profile)
            result = check_binding(current, profile)
            if profile == "commander_review":
                test_case.assertEqual("exact", ir.status, ir.material_residuals)
                test_case.assertTrue(result["strict"], result["blockers"])
                continue
            blocker = f"profile:{marker}:{profile}"
            test_case.assertNotEqual("exact", ir.status)
            test_case.assertIn(blocker, {b for row in ir.material_residuals for b in row.blockers})
            for bound in (result, check_binding(current, profile, strip_owner=True)):
                test_case.assertFalse(bound["strict"])
                test_case.assertIn(blocker, bound["blockers"])
                test_case.assertNotIn("capability:closure_binding_mismatch", bound["blockers"])

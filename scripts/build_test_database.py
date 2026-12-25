from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import tempfile
import threading
import time
import sys
import uuid

_MODULE_ROOT = Path(__file__).resolve().parents[1]
ROOT = _MODULE_ROOT
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if __package__:
    from .tooling_io import read_json
else:
    _scripts_dir = str(Path(__file__).resolve().parent)
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)
    from tooling_io import read_json

from quorune.carddb import CardDatabase, CardRecord, SCHEMA_VERSION, build_card_database
from quorune.deck import DeckLoader
from quorune.util import stable_json
from scripts.compact_ci_dependencies import (
    fixture_paths as dependency_fixture_paths,
    read_card_fixture,
)
from scripts.compact_ci_report import (
    build_dependency_report,
    reuse_local_dependency_artifact,
    store_dependency_artifact,
    verify_dependency_artifact,
)


COMPACT_CI_FIXTURE_MANIFEST = (
    ROOT / "tests" / "fixtures" / "compact-ci-fixtures.json"
)
COMPACT_CI_SCRIPT_CONSUMERS = (
    "scripts/local_merge_gate.py",
    "scripts/quick_gate.py",
)

FIXTURE_DB_CACHE_SCHEMA_VERSION = 1
FIXTURE_DB_CACHE_DIR_ENV = "QUORUNE_FIXTURE_DB_CACHE_DIR"
FIXTURE_DB_CACHE_DISABLE_ENV = "QUORUNE_DISABLE_FIXTURE_DB_CACHE"
DEFAULT_FIXTURE_DB_CACHE_DIR = ROOT / "local" / "cache" / "fixture-dbs"
_COPY_CHUNK_BYTES = 1024 * 1024
_ORPHAN_CACHE_GRACE_SECONDS = 30.0
_BUILDER_SOURCE_FILES: tuple[str, ...] = (
    "scripts/build_test_database.py",
    "scripts/compact_ci_dependencies.py",
    "quorune/carddb.py",
    "quorune/card_printing.py",
    "quorune/util.py",
    "quorune/rules/face_characteristic_values.py",
    "quorune/cast_timing.py",
    "quorune/characteristic_evaluation.py",
)
_BUILDER_DIGEST_LOCK = threading.Lock()
_BUILDER_FILE_DIGEST_CACHE: dict[Path, tuple[tuple[int, int], str]] = {}
_TRUTHY_ENV_VALUES = frozenset({"1", "true", "yes", "on"})


def compact_ci_fixture_paths(
    manifest_path: Path | None = None,
    *,
    root: Path = ROOT,
) -> tuple[Path, ...]:
    """Load the one canonical compact-CI fixture set, failing closed."""

    if manifest_path is None:
        manifest_path = root / "tests" / "fixtures" / "compact-ci-fixtures.json"
    return dependency_fixture_paths(manifest_path, root=root)


def validate_compact_ci_consumers(*, root: Path = ROOT) -> dict[str, object]:
    """Prove every compact database consumer uses the manifest-backed command."""

    workflow_root = root / ".github" / "workflows"
    workflow_consumers = tuple(
        sorted(
            path.relative_to(root).as_posix()
            for pattern in ("*.yml", "*.yaml")
            for path in workflow_root.glob(pattern)
            if "scripts/build_test_database.py"
            in path.read_text(encoding="utf-8")
        )
    )
    consumers = (*workflow_consumers, *COMPACT_CI_SCRIPT_CONSUMERS)
    invocation_count = 0
    for relative in consumers:
        path = root / relative
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        command_sites = [
            index
            for index, line in enumerate(lines)
            if "scripts/build_test_database.py" in line
        ]
        if not command_sites:
            raise ValueError(f"Compact CI consumer has no database build: {relative}")
        allowed = ("validate-ci-dependencies", "validate-ci", "build-ci")
        commands = []
        for index in command_sites:
            window = " ".join(lines[index : index + 5])
            commands.append(next((name for name in allowed if name in window), None))
        if any(command is None for command in commands) or "--fixture" in text:
            raise ValueError(
                "Compact CI consumer maintains an independent fixture list: "
                f"{relative}"
            )
        build_count = sum(command == "build-ci" for command in commands)
        if not build_count:
            raise ValueError(f"Compact CI consumer has no database build: {relative}")
        invocation_count += build_count
    fixtures = compact_ci_fixture_paths(root=root)
    return {
        "ok": True,
        "manifest": (
            root / "tests" / "fixtures" / "compact-ci-fixtures.json"
        ).relative_to(root).as_posix(),
        "fixtures": [path.relative_to(root).as_posix() for path in fixtures],
        "consumers": list(consumers),
        "invocations": invocation_count,
    }


def _card_payload(card: CardRecord) -> dict:
    return {
        "oracle_id": card.oracle_id,
        "name": card.name,
        "mana_cost": card.mana_cost,
        "cmc": card.mana_value,
        "type_line": card.type_line,
        "oracle_text": card.oracle_text,
        "power": card.power,
        "toughness": card.toughness,
        "loyalty": card.loyalty,
        "defense": card.defense,
        "colors": list(card.colors),
        "color_identity": list(card.color_identity),
        "keywords": list(card.keywords),
        "produced_mana": list(card.produced_mana),
        "layout": card.layout,
        "released_at": card.released_at,
        "legalities": card.legalities,
        **({"card_faces": list(card.faces)} if card.faces else {}),
    }


def export_fixture(
    source_db: Path,
    output: Path,
    deck_paths: list[Path],
    extra_names: list[str],
) -> dict:
    with CardDatabase(source_db) as db:
        loader = DeckLoader(db)
        names = set(extra_names)
        for deck_path in deck_paths:
            deck = loader.load(deck_path)
            names.update(
                entry.name
                for entry in deck.entries
                if entry.board in {"mainboard", "commander"}
            )
        cards = {
            card.oracle_id: card
            for card in (db.lookup(name) for name in sorted(names))
        }
        rulings = [
            {
                "oracle_id": ruling.oracle_id,
                "published_at": ruling.published_at,
                "source": ruling.source,
                "comment": ruling.comment,
            }
            for card in cards.values()
            for ruling in db.rulings(card)
        ]
    payload = {
        "schema_version": 1,
        "fixture_kind": "public_exact-list_card_data",
        "source": "Scryfall Oracle/rulings subset for offline tests",
        "cards": [
            _card_payload(card)
            for card in sorted(cards.values(), key=lambda value: value.name)
        ],
        "rulings": sorted(
            rulings,
            key=lambda value: (
                value["oracle_id"],
                value["published_at"],
                value["comment"],
            ),
        ),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(stable_json(payload) + "\n", encoding="utf-8")
    return {
        "output": str(output),
        "cards": len(payload["cards"]),
        "rulings": len(payload["rulings"]),
    }


def _collect_fixture_records(fixture_paths):
    """Read one canonical set for validation and SQLite generation."""
    cards_by_oracle: dict[str, dict] = {}
    oracle_by_name: dict[str, str] = {}
    ruling_counts: Counter[str] = Counter()
    ruling_values: dict[str, dict] = {}
    for fixture in fixture_paths:
        payload = read_card_fixture(fixture)
        if int(payload.get("schema_version", 0)) != 1:
            raise ValueError(
                f"Unsupported public card fixture schema: {fixture}"
            )
        for card in payload.get("cards", []):
            oracle_id = str(card.get("oracle_id") or "")
            name = str(card.get("name") or "")
            if not oracle_id or not name:
                raise ValueError(f"Card fixture entry is missing identity: {fixture}")
            # Some fixtures explicitly spell out the empty list for single-face cards.
            if card.get("faces") == []:
                card = {key: value for key, value in card.items() if key != "faces"}
            existing = cards_by_oracle.get(oracle_id)
            if existing is not None and existing != card:
                # Prefer the most recent printing only when release date is
                # the sole difference and both snapshots specify a date.
                if ("released_at" in existing and "released_at" in card
                        and {**existing, "released_at": card["released_at"]} == card
                        and all(isinstance(row["released_at"], str) for row in (existing, card))):
                    card = max((existing, card), key=lambda row: row["released_at"])
                    existing = card
            if existing is not None and existing != card:
                raise ValueError(
                    f"Conflicting card fixture for Oracle ID {oracle_id}"
                )
            named_oracle = oracle_by_name.get(name.casefold())
            if named_oracle is not None and named_oracle != oracle_id:
                raise ValueError(f"Conflicting card fixture name: {name}")
            cards_by_oracle[oracle_id] = card
            oracle_by_name[name.casefold()] = oracle_id
        # Preserve a snapshot's genuine multiplicity without multiplying the
        # same publication when several overlapping fixtures contain it.
        snapshot_counts = Counter()
        for ruling in payload.get("rulings", []):
            identity = stable_json(ruling)
            ruling_values[identity] = ruling
            snapshot_counts[identity] += 1
        ruling_counts |= snapshot_counts
    ruling_rows = [ruling_values[identity] for identity, count in ruling_counts.items() for _ in range(count)]
    return cards_by_oracle, ruling_rows


def _cache_disabled_by_env() -> bool:
    flag = os.environ.get(FIXTURE_DB_CACHE_DISABLE_ENV, "").strip().casefold()
    if flag in _TRUTHY_ENV_VALUES:
        return True
    # Always honor explicit source-pin enforcement inside build_card_database.
    return (
        "QUORUNE_PINNED_CARD_DB" in os.environ
        or "QUORUNE_PINNED_ORACLE_SHA256" in os.environ
    )


def _resolve_cache_dir(cache_dir: Path | None) -> Path:
    if cache_dir is not None:
        return Path(cache_dir)
    configured = os.environ.get(FIXTURE_DB_CACHE_DIR_ENV, "").strip()
    if configured:
        return Path(configured)
    return ROOT / "local" / "cache" / "fixture-dbs"


def _builder_source_digest() -> str:
    digest = hashlib.sha256()
    with _BUILDER_DIGEST_LOCK:
        for relative in _BUILDER_SOURCE_FILES:
            source = _MODULE_ROOT / relative
            info = source.stat()
            signature = (info.st_size, info.st_mtime_ns)
            cached = _BUILDER_FILE_DIGEST_CACHE.get(source)
            if cached is None or cached[0] != signature:
                file_digest = hashlib.sha256(source.read_bytes()).hexdigest()
                _BUILDER_FILE_DIGEST_CACHE[source] = (signature, file_digest)
            else:
                file_digest = cached[1]
            digest.update(f"{relative}:{file_digest}\0".encode("utf-8"))
    return digest.hexdigest()


def _fixture_cache_key(fixture_paths: list[Path]) -> str:
    digest = hashlib.sha256()
    digest.update(
        f"fixture-db-cache-v{FIXTURE_DB_CACHE_SCHEMA_VERSION}\0".encode("utf-8")
    )
    digest.update(
        f"schema:{SCHEMA_VERSION}\0sqlite:{sqlite3.sqlite_version}\0".encode("utf-8")
    )
    digest.update(f"builder:{_builder_source_digest()}\0".encode("utf-8"))
    digest.update(f"count:{len(fixture_paths)}\0".encode("utf-8"))
    shared_digests: dict[Path, bytes] = {}
    for index, fixture in enumerate(fixture_paths):
        raw = Path(fixture).read_bytes()
        digest.update(f"fixture:{index}:{len(raw)}\0".encode("utf-8"))
        digest.update(raw)
        if b"fixture_card" in raw or b"\\u" in raw:
            pool_path = Path(fixture).with_name("shared-card-records.json")
            resolved_pool = pool_path.resolve()
            pool_token = shared_digests.get(resolved_pool)
            if pool_token is None:
                if pool_path.is_file():
                    pool_raw = pool_path.read_bytes()
                    pool_digest = hashlib.sha256(pool_raw).hexdigest()
                    pool_token = (
                        f"shared-present:{len(pool_raw)}:{pool_digest}\0".encode(
                            "utf-8"
                        )
                    )
                else:
                    pool_token = b"shared-absent\0"
                shared_digests[resolved_pool] = pool_token
            digest.update(pool_token)
    return digest.hexdigest()


def _read_cache_receipt(receipt_path: Path, cache_key: str) -> dict | None:
    try:
        data = read_json(receipt_path)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("schema_version") != FIXTURE_DB_CACHE_SCHEMA_VERSION:
        return None
    if data.get("cache_key") != cache_key:
        return None
    db_size = data.get("db_size")
    db_sha256 = data.get("db_sha256")
    result = data.get("result")
    if (
        type(db_size) is not int
        or db_size <= 0
        or not isinstance(db_sha256, str)
        or len(db_sha256) != 64
        or not isinstance(result, dict)
    ):
        return None
    required_keys = {"cards", "aliases", "image_references", "rulings", "fts_enabled"}
    if not required_keys.issubset(result):
        return None
    return data


def _copy_file_hashed(source: Path, dest: Path) -> tuple[int, str]:
    size = 0
    digest = hashlib.sha256()
    with source.open("rb") as src, dest.open("wb") as dst:
        while chunk := src.read(_COPY_CHUNK_BYTES):
            dst.write(chunk)
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def _try_copy_from_cache(
    cache_db: Path,
    receipt_path: Path,
    output_path: Path,
    cache_key: str,
) -> tuple[dict | None, bool]:
    """Return (result_dict, saw_corrupt_entry) without sharing writable handles."""
    receipt = _read_cache_receipt(receipt_path, cache_key)
    if receipt is None:
        return None, False
    if not cache_db.is_file():
        return None, True
    try:
        if cache_db.stat().st_size != receipt["db_size"]:
            return None, True
    except OSError:
        return None, False
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{output_path.name}.",
        suffix=".tmp",
        dir=output_path.parent,
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        copied_size, copied_sha256 = _copy_file_hashed(cache_db, tmp_path)
        if (
            copied_size != receipt["db_size"]
            or copied_sha256 != receipt["db_sha256"]
        ):
            return None, True
        os.replace(tmp_path, output_path)
        tmp_path = None
        return dict(receipt["result"], database=str(output_path)), False
    except OSError:
        return None, False
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def _publish_cache_entry(
    cache_db: Path,
    receipt_path: Path,
    source_db: Path,
    cache_key: str,
    build_result: dict,
    *,
    replace_existing: bool,
) -> None:
    """Copy a newly built DB into the read-only content-addressed cache."""
    db_tmp: Path | None = None
    receipt_tmp: Path | None = None
    token = f"{os.getpid()}.{uuid.uuid4().hex}"
    try:
        cache_db.parent.mkdir(parents=True, exist_ok=True)
        db_tmp = cache_db.parent / f".{cache_key}.{token}.sqlite3.tmp"
        db_size, db_sha256 = _copy_file_hashed(source_db, db_tmp)
        try:
            os.chmod(db_tmp, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
        except OSError:
            pass
        installed_db = False
        if replace_existing:
            try:
                if cache_db.exists():
                    os.chmod(cache_db, stat.S_IREAD | stat.S_IWRITE)
                os.replace(db_tmp, cache_db)
                db_tmp = None
                installed_db = True
            except OSError:
                return
        else:
            try:
                os.rename(db_tmp, cache_db)
                db_tmp = None
                installed_db = True
            except FileExistsError:
                if receipt_path.is_file():
                    return
                try:
                    age = time.time() - cache_db.stat().st_mtime
                except OSError:
                    return
                if age <= _ORPHAN_CACHE_GRACE_SECONDS:
                    return
                try:
                    os.chmod(cache_db, stat.S_IREAD | stat.S_IWRITE)
                    os.replace(db_tmp, cache_db)
                    db_tmp = None
                    installed_db = True
                except OSError:
                    return
        if not installed_db:
            return
        receipt = {
            "schema_version": FIXTURE_DB_CACHE_SCHEMA_VERSION,
            "cache_key": cache_key,
            "db_sha256": db_sha256,
            "db_size": db_size,
            "result": {
                "cards": build_result["cards"],
                "aliases": build_result["aliases"],
                "image_references": build_result["image_references"],
                "rulings": build_result["rulings"],
                "fts_enabled": build_result["fts_enabled"],
            },
        }
        receipt_tmp = receipt_path.parent / f".{cache_key}.{token}.json.tmp"
        receipt_tmp.write_text(stable_json(receipt) + "\n", encoding="utf-8")
        os.replace(receipt_tmp, receipt_path)
        receipt_tmp = None
    except OSError:
        return
    finally:
        for leftover in (db_tmp, receipt_tmp):
            if leftover is not None:
                try:
                    os.chmod(leftover, stat.S_IREAD | stat.S_IWRITE)
                except OSError:
                    pass
                try:
                    leftover.unlink(missing_ok=True)
                except OSError:
                    pass


def _build_fixture_database_uncached(
    fixture_paths: list[Path],
    output_path: Path,
    *,
    cache_target: tuple[Path, Path, str, bool] | None = None,
) -> dict:
    cards_by_oracle, ruling_rows = _collect_fixture_records(fixture_paths)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output_path.parent) as temporary:
        work = Path(temporary)
        oracle_path = work / "oracle-cards.jsonl"
        rulings_path = work / "rulings.jsonl"
        oracle_path.write_text(
            "".join(
                json.dumps(card, sort_keys=True, separators=(",", ":")) + "\n"
                for card in sorted(
                    cards_by_oracle.values(),
                    key=lambda value: (value["name"], value["oracle_id"]),
                )
            ),
            encoding="utf-8",
        )
        rulings_path.write_text(
            "".join(
                json.dumps(ruling, sort_keys=True, separators=(",", ":")) + "\n"
                for ruling in sorted(
                    ruling_rows,
                    key=lambda value: (
                        str(value.get("oracle_id") or ""),
                        str(value.get("published_at") or ""),
                        str(value.get("source") or ""),
                        str(value.get("comment") or ""),
                    ),
                )
            ),
            encoding="utf-8",
        )
        staged_db = work / "staged.sqlite3"
        result = build_card_database(
            oracle_path,
            rulings_path,
            staged_db,
            overwrite=True,
        )
        if cache_target is not None:
            cache_db, receipt_path, cache_key, replace_existing = cache_target
            _publish_cache_entry(
                cache_db,
                receipt_path,
                staged_db,
                cache_key,
                result,
                replace_existing=replace_existing,
            )
        os.replace(staged_db, output_path)
    result["database"] = str(output_path)
    result["fixture"] = str(fixture_paths[0])
    result["fixtures"] = [str(fixture) for fixture in fixture_paths]
    return result


def build_fixture_database(
    fixtures: Path | list[Path],
    output: Path,
    *,
    use_cache: bool = True,
    cache_dir: Path | None = None,
) -> dict:
    fixture_paths = [fixtures] if isinstance(fixtures, Path) else list(fixtures)
    output_path = Path(output)
    if not use_cache or not fixture_paths or _cache_disabled_by_env():
        return _build_fixture_database_uncached(fixture_paths, output_path)

    cache_key = _fixture_cache_key(fixture_paths)
    resolved_cache_dir = _resolve_cache_dir(cache_dir)
    cache_db = resolved_cache_dir / f"{cache_key}.sqlite3"
    receipt_path = resolved_cache_dir / f"{cache_key}.json"
    cached_result, saw_corrupt_entry = _try_copy_from_cache(
        cache_db,
        receipt_path,
        output_path,
        cache_key,
    )
    if cached_result is not None:
        cached_result["fixture"] = str(fixture_paths[0])
        cached_result["fixtures"] = [str(fixture) for fixture in fixture_paths]
        return cached_result

    return _build_fixture_database_uncached(
        fixture_paths,
        output_path,
        cache_target=(cache_db, receipt_path, cache_key, saw_corrupt_entry),
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export or build the compact, public CI card-data fixture."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    export = subparsers.add_parser("export")
    export.add_argument("--source-db", required=True, type=Path)
    export.add_argument("--output", required=True, type=Path)
    export.add_argument("--deck", action="append", type=Path, default=[])
    export.add_argument("--extra-card", action="append", default=[])

    build = subparsers.add_parser("build")
    build.add_argument(
        "--fixture", required=True, action="append", type=Path
    )
    build.add_argument("--output", required=True, type=Path)
    build.add_argument("--no-cache", action="store_true")

    build_ci = subparsers.add_parser("build-ci")
    build_ci.add_argument("--output", required=True, type=Path)
    build_ci.add_argument("--no-cache", action="store_true")

    subparsers.add_parser("validate-ci")
    validate_dependencies = subparsers.add_parser("validate-ci-dependencies")
    artifact_mode = validate_dependencies.add_mutually_exclusive_group()
    artifact_mode.add_argument("--emit-artifact", type=Path)
    artifact_mode.add_argument("--verify-artifact", type=Path)
    artifact_mode.add_argument("--reuse-local-artifact", action="store_true")

    args = parser.parse_args()
    if args.command == "export":
        deck_paths = args.deck or [
            ROOT / "examples" / "mishra-eminent-one.txt",
            ROOT / "examples" / "zimone-and-dina.txt",
        ]
        result = export_fixture(
            args.source_db,
            args.output,
            deck_paths,
            args.extra_card,
        )
    elif args.command == "build":
        result = build_fixture_database(
            args.fixture,
            args.output,
            use_cache=not args.no_cache,
        )
    elif args.command == "build-ci":
        result = build_fixture_database(
            list(compact_ci_fixture_paths()),
            args.output,
            use_cache=not args.no_cache,
        )
        result["fixture_manifest"] = (
            COMPACT_CI_FIXTURE_MANIFEST.relative_to(ROOT).as_posix()
        )
    elif args.command == "validate-ci":
        result = validate_compact_ci_consumers()
        _collect_fixture_records(compact_ci_fixture_paths())
    else:
        if args.verify_artifact is not None:
            result = verify_dependency_artifact(artifact_dir=args.verify_artifact, root=ROOT)
        else:
            result = reuse_local_dependency_artifact(root=ROOT) if args.reuse_local_artifact else None
            if result is None:
                result = build_dependency_report(root=ROOT)
            else:
                print("Verified an exact local compact dependency artifact.", file=sys.stderr)
        if not result["closed"]:
            print(json.dumps(result, indent=2, sort_keys=True))
            return 1
        if args.emit_artifact is not None:
            store_dependency_artifact(result, artifact_dir=args.emit_artifact, root=ROOT)
        result = {
            "closed": True,
            "modules_inspected": result["modules_inspected"],
            "requirements_discovered": result["requirements_discovered"],
            "requirements_explicitly_declared": result[
                "requirements_explicitly_declared"
            ],
            "fixture_count": result["fixture_count"],
            "card_count": result["card_count"],
        }
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

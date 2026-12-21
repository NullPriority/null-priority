"""Prepare advisory precon badges for a stamped release, never play authorization."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.mtgjson_precons import ResolvedPrecon, load_precon_cache

from .precon_catalog import _capability_registry_stamp, _compute_readiness, _groups

_ROOT = Path(__file__).resolve().parents[1]
_SNAPSHOT = _ROOT / ".precon-readiness.json"


def _key(cache: Path, db: CardDatabase) -> str:
    build = (_ROOT / ".quorune-build").read_text(encoding="ascii").strip()
    if not build:
        raise ValueError("A stamped release is required")
    digest = hashlib.sha256(build.encode())
    digest.update(json.dumps(_capability_registry_stamp()).encode())
    for path in (cache / "catalog.json", db.path):
        with Path(path).open("rb") as stream:
            digest.update(hashlib.file_digest(stream, "sha256").digest())
    return digest.hexdigest()


def read_snapshot(cache: Path, db: CardDatabase) -> dict[str, tuple[str, dict[str, Any], tuple[str, ...]]]:
    if not _SNAPSHOT.is_file():
        return {}
    try:
        data = json.loads(_SNAPSHOT.read_bytes())
        if data["key"] == _key(cache, db):
            return {key: (status, report, tuple(issues)) for key, (status, report, issues) in data["rows"].items()}
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        pass
    return {}


def _assess(path: Path, decks: list[ResolvedPrecon]) -> dict[str, Any]:
    db = CardDatabase(path)
    try:
        with db.pinned_reads():
            return {deck.precon.precon_id: _compute_readiness(db, deck) for deck in decks}
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("precons", type=Path)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    db = CardDatabase(args.catalog)
    try:
        key = _key(args.precons, db)
        with db.pinned_reads():
            decks = [group[0] for group in _groups(load_precon_cache(args.precons), db)]
        workers = max(1, min(args.workers, len(decks)))
        with ProcessPoolExecutor(max_workers=workers) as pool:
            jobs = [pool.submit(_assess, args.catalog, decks[i::workers]) for i in range(workers)]
            rows = {}
            for job in jobs:
                rows.update(job.result())
                print(len(rows), "of", len(decks), flush=True)
        if not rows or _key(args.precons, db) != key:
            raise ValueError("Empty catalog or source changed during preparation")
        temp = _SNAPSHOT.with_suffix(".tmp")
        temp.write_text(json.dumps({"key": key, "rows": rows}), encoding="utf8")
        temp.replace(_SNAPSHOT)
    finally:
        db.close()


if __name__ == "__main__":
    main()

"""Private, local factory state. The campaign ledger remains authoritative.

Check request keys and record intent together in update(). Only run native
actions after it returns. On uncertain outcomes reconcile the saved intent
with native observations before retrying. Never wait for jobs in a callback.
"""

import hashlib
import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any


class JournalError(RuntimeError):
    """Stop admission until the private journal can be reconciled."""


def _digest(payload: str) -> str:
    return hashlib.sha256(payload.encode()).hexdigest()


def _load(db: sqlite3.Connection) -> tuple[dict, str]:
    row = db.execute("SELECT payload, digest FROM factory_v1 WHERE id = 1").fetchone()
    if not row or not isinstance(row[0], str) or _digest(row[0]) != row[1]:
        raise JournalError("Missing or damaged factory state")
    try:
        state = json.loads(row[0])
    except (ValueError, RecursionError) as exc:
        raise JournalError("Invalid factory state") from exc
    if not isinstance(state, dict):
        raise JournalError("Expected a factory state object")
    return state, row[0]


class Journal:
    """One controller-owned directory on a local filesystem per campaign."""

    def __init__(self, root: str | Path):
        root = Path(root).absolute()
        self.path = root / "factory.sqlite3"
        marker = root / "factory.initialized"
        try:
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not marker.exists():
                with self._open(create=True) as db:
                    db.execute("BEGIN IMMEDIATE")
                    empty = db.execute("SELECT 1 FROM sqlite_schema").fetchone() is None
                    if empty and not marker.exists():
                        db.execute(
                            "CREATE TABLE factory_v1 (id INTEGER PRIMARY KEY CHECK(id=1), "
                            "payload TEXT NOT NULL, digest TEXT NOT NULL) STRICT"
                        )
                        db.execute("INSERT INTO factory_v1 VALUES (1, '{}', ?)", (_digest("{}"),))
                    _load(db)
                # Only bootstrap empty state. Never recreate a lost database
                # as a new assignment pool on restart.
                marker.touch(mode=0o600)
        except OSError as exc:
            raise JournalError("Cannot initialize private factory directory") from exc

    @contextmanager
    def _open(self, *, create: bool = False) -> Iterator[sqlite3.Connection]:
        mode = "rwc" if create else "rw"
        try:
            with closing(sqlite3.connect(f"{self.path.as_uri()}?mode={mode}", uri=True)) as db:
                db.execute("PRAGMA synchronous=EXTRA")
                with db:
                    yield db
        except sqlite3.Error as exc:
            raise JournalError(f"Factory journal unavailable: {exc}") from exc

    def read(self) -> dict[str, Any]:
        with self._open() as db:
            return _load(db)[0]

    def update[T](self, callback: Callable[[dict[str, Any]], T]) -> T:
        """Serialize read/decide/write across processes. Never replay callbacks."""
        with self._open() as db:
            db.execute("BEGIN IMMEDIATE")
            state, prior = _load(db)
            result = callback(state)
            try:
                payload = json.dumps(state, allow_nan=False, sort_keys=True, separators=(",", ":"))
                if json.loads(payload) != state:
                    raise JournalError("Factory state must round-trip through JSON")
            except (TypeError, ValueError, RecursionError) as exc:
                raise JournalError("Factory state must be JSON compatible") from exc
            if payload != prior:
                db.execute(
                    "UPDATE factory_v1 SET payload=?, digest=? WHERE id=1",
                    (payload, _digest(payload)),
                )
        return result

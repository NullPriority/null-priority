"""Shared combined card-database proxy helper for test modules."""

from __future__ import annotations

from typing import Any


def build_combined_fixture_db(primary_db: Any, fallback_db: Any) -> Any:
    """Return a thin database proxy trying primary_db before falling back to fallback_db."""

    class _CombinedDb:
        def __getattr__(self, name: str) -> Any:
            return getattr(primary_db, name)

        def lookup(self, name: str, *args: Any, **kwargs: Any) -> Any:
            try:
                return primary_db.lookup(name, *args, **kwargs)
            except KeyError:
                return fallback_db.lookup(name, *args, **kwargs)

        def by_oracle_id(self, oracle_id: str) -> Any:
            try:
                return primary_db.by_oracle_id(oracle_id)
            except KeyError:
                return fallback_db.by_oracle_id(oracle_id)

    return _CombinedDb()

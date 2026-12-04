"""Network transport adapter for the Null Priority rules runtime."""

from os import environ as _environ

if _environ.get("QUORUNE_RUST_MIGRATION_PACK"):
    import quorune as _quorune

from .app import ServerSettings, create_app

__all__ = ["ServerSettings", "create_app"]

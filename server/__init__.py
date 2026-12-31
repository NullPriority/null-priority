"""Network transport adapter for the Null Priority rules runtime."""

from os import environ as _environ
from typing import TYPE_CHECKING

if _environ.get("QUORUNE_RUST_MIGRATION_PACK"):
    import quorune as _quorune

if TYPE_CHECKING:
    from .app import ServerSettings, create_app

__all__ = ["ServerSettings", "create_app"]


def __getattr__(name: str):
    # The managed restart supervisor owns a pipe and a worker, never a game.
    # Only the worker needs to load the application and the rules runtime.
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from .app import ServerSettings, create_app

    globals().update(ServerSettings=ServerSettings, create_app=create_app)
    return globals()[name]

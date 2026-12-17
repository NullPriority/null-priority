"""Reuse the public permanent entry transaction, including Aura and battle choices."""
from dataclasses import dataclass

from ..rules.cast_x_nonland import DEPENDENCIES, OPERATION
from .announced_permanent_reveal import AnnouncedPermanentRevealHandler


@dataclass(frozen=True, slots=True)
class CastXNonlandHandler(AnnouncedPermanentRevealHandler):
    operation: str = OPERATION
    handler_id: str = "choice.library.cast-x-nonland-entry.v1"
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    mutation_path: tuple[str, ...] = (
        "RevealLibraryCardsIntent", "RevealedBattlefieldMoveIntent", "ShuffleLibraryIntent",
    )
    replay_fixture: str = "cast-x-nonland-entry"
    test_modules: tuple[str, ...] = ("tests.test_cast_x_nonland",)

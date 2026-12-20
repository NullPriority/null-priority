"""Shared deterministic seeded RNG/shuffle and top-of-library ops for ``p2_*`` modules.

Orientation is always explicit via ``top_at_end``:
- ``top_at_end=True``: canonical ``CommanderEngine`` library (top = ``library[-1]``, bottom = ``library[0]``).
- ``top_at_end=False``: front-indexed sequence (top = ``library[0]``, bottom = ``library[-1]``).
"""

from __future__ import annotations

from collections.abc import Sequence
import hashlib
import random
from typing import Any, TypeVar

T = TypeVar("T")

__all__ = [
    "move_to_bottom_in_place",
    "peek_top_card",
    "peek_top_cards",
    "project_private_card_set",
    "sha256_seeded_rng",
    "shuffle_in_place_seeded",
    "shuffle_sequence_seeded",
    "split_top_cards",
]


def sha256_seeded_rng(seed_material: str, *, digest_bytes: int = 8) -> random.Random:
    """Return a deterministic ``random.Random`` seeded from a big-endian SHA-256 prefix.

    ``digest_bytes=8`` matches ``int(hexdigest[:16], 16)`` (64-bit prefix);
    ``digest_bytes=16`` matches ``int.from_bytes(digest[:16], "big")`` (128-bit prefix).
    """
    if type(digest_bytes) is not int or not (1 <= digest_bytes <= 32):
        raise ValueError(f"digest_bytes must be an integer in 1..32, got {digest_bytes!r}")
    digest = hashlib.sha256(seed_material.encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:digest_bytes], "big"))


def shuffle_in_place_seeded(
    items: list[T],
    *,
    seed_material: str,
    digest_bytes: int = 8,
) -> tuple[T, ...]:
    """Shuffle ``items`` in place using a SHA-256-seeded RNG and return the result tuple."""
    sha256_seeded_rng(seed_material, digest_bytes=digest_bytes).shuffle(items)
    return tuple(items)


def shuffle_sequence_seeded(
    items: Sequence[T],
    *,
    seed_material: str,
    digest_bytes: int = 8,
) -> tuple[T, ...]:
    """Return a deterministically shuffled tuple copy of ``items``."""
    out = list(items)
    return shuffle_in_place_seeded(out, seed_material=seed_material, digest_bytes=digest_bytes)


def peek_top_card(library: Sequence[T], *, top_at_end: bool = True) -> T | None:
    """Return the top element of ``library``, or ``None`` if empty."""
    if not library:
        return None
    return library[-1] if top_at_end else library[0]


def peek_top_cards(library: Sequence[T], count: int, *, top_at_end: bool = True) -> tuple[T, ...]:
    """Return up to ``count`` elements from the top of ``library``, ordered top-down."""
    if count <= 0 or not library:
        return ()
    return tuple(reversed(library[-count:])) if top_at_end else tuple(library[:count])


def split_top_cards(
    library: Sequence[T],
    count: int,
    *,
    top_at_end: bool = True,
) -> tuple[tuple[T, ...], tuple[T, ...]]:
    """Split ``library`` into ``(top_cards_top_down, remaining_in_original_order)``."""
    if count <= 0 or not library:
        return (), tuple(library)
    n = min(count, len(library))
    if top_at_end:
        return tuple(reversed(library[-n:])), tuple(library[:-n])
    return tuple(library[:n]), tuple(library[n:])


def move_to_bottom_in_place(
    library: list[T],
    items: Sequence[T],
    *,
    top_at_end: bool = True,
) -> None:
    """Remove any existing occurrences of ``items`` and place them on the bottom of ``library``."""
    for item in items:
        if item in library:
            library.remove(item)
    if top_at_end:
        library[0:0] = items
    else:
        library.extend(items)


def project_private_card_set(
    cards: Sequence[Any],
    *,
    viewer_seat: str,
    controller: str,
    revealed: bool = False,
) -> dict[str, Any]:
    """Privacy-safe projection helper for hidden/revealed card sets."""
    if revealed or viewer_seat == controller:
        return {
            "visible": True,
            "count": len(cards),
            "refs": tuple(card.ref for card in cards),
        }
    return {
        "visible": False,
        "count": len(cards),
        "refs": (),
    }

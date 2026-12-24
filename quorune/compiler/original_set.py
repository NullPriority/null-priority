"""CR 206.3 membership queries, independent of the physical printing.

The three lists below are transcribed from CR 206.3a-c, 2026-11-06
(524f5195a1e5). Each line is one name, including punctuation within names.
Only the selector is modeled here. Costs, source exclusions, restrictions
and zone changes belong to the consuming card programs.
"""

from __future__ import annotations

from enum import Enum
from functools import cache, lru_cache
import json
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING

from ..card_printing import normalized_printing_name
from ..carddb_characteristics import library_card_rules_names, public_object_rules_names

if TYPE_CHECKING:
    from ..carddb import CardRecord
    from ..engine import CommanderEngine


class OriginalSet(Enum):
    """Bind each erratum to its rule, set and permitted object domains."""

    CITY = ("206.3a", "City in a Bottle", "Arabian Nights")
    SYLEX = ("206.3b", "Golgothian Sylex", "Antiquities")
    CHIME = ("206.3c", "Apocalypse Chime", "Homelands")

    @classmethod
    def for_source(cls, source: str) -> OriginalSet:
        for selector in cls:
            if source == selector.value[1]:
                return selector
        raise ValueError("Unknown original-set reference")

    def _matches_names(self, names: tuple[str, ...]) -> bool:
        index = _name_index(self)
        return any(normalized_printing_name(name) in index for name in names)

    def matches_card(self, record: CardRecord) -> bool:
        """Evaluate a catalog card outside the stack, never a hidden object."""
        if self is not OriginalSet.CITY or record.layout in {
            "token", "double_faced_token", "emblem", "art_series",
        }:
            return False
        return self._matches_names(library_card_rules_names(record))

    def permanent_refs(self, engine: CommanderEngine) -> tuple[str, ...]:
        """Read one public snapshot, returning only matching public references.

        No effective names or object identities are cached across calls. Direct
        battlefield iteration avoids projecting choices for cards in hand.
        """
        refs = []
        for card in engine.state.cards.values():
            if (card.zone != "battlefield" or card.object_kind not in {"card", "token"}
                    or card.face_down or card.phased_out):
                continue
            names = public_object_rules_names(card, engine._effective_card_data(card))
            if self._matches_names(names):
                refs.append(card.ref)
        return tuple(sorted(refs))


@cache
def _name_index(selector: OriginalSet) -> frozenset[str]:
    # Reuse the engine's English aliases and punctuation normalization.
    return frozenset(
        normalized_printing_name(name) for name in _NAMES[selector].splitlines()
    )


@lru_cache(maxsize=1)
def _load_original_set_names() -> dict[str, list[str]]:
    spec_path = Path(__file__).resolve().parent / "specs" / "cdata_1.json"
    return json.loads(spec_path.read_text(encoding="utf-8"))["original_set_names"]


_NAMES = MappingProxyType({
    selector: "\n".join(_load_original_set_names()[selector.name]) + "\n"
    for selector in OriginalSet
})

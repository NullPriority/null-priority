"""Published 100-card practice decks. No campaign save, deck import or pilot is needed to browse."""
from __future__ import annotations

from functools import lru_cache
import json

from .campaign_content import DATA


@lru_cache(maxsize=1)
def practice_lists() -> tuple[dict, ...]:
    """Expose only curated starters. The ordinary room independently resolves and reviews each submission."""
    book = json.loads((DATA / "starter_decks.json").read_text(encoding="utf-8"))
    cards = json.loads((DATA / "starter_cards.json").read_text(encoding="utf-8"))
    result = []
    for key, row in book["starters"].items():
        commander = row["commander"]
        entries = [*(row["lands"].items()), *((name, 1) for name in row["library"])]
        result.append({
            "name": row["name"], "commander": commander, "cid": cards[commander][0],
            "list": "\n".join(f"{count} {name}" for name, count in entries),
            "style": book["archetypes"][key], "plan": row["plan"], "bracket": row.get("bracket"),
        })
    return tuple(result)

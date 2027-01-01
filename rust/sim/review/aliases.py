"""Stable deck labels for offline reports.

Use deck_aliases on the full roster before rotating seats or filtering games.
The exact registered name remains the game input and replay identity. Labels
are for display, not anonymization or identity matching.

Run python aliases.py FILE.jsonl for a seat or input-slot legend.
"""

import argparse
import hashlib
import json
from pathlib import Path

# Each row pairs ordinary words that work together. Keep the order stable.
_GROUPS = (
    ("Nosy Sleepy Bashful Clumsy Hungry Grumpy Drowsy Playful",
     "Otter Badger Ferret Pigeon Rabbit Walrus Lizard Donkey"),
    ("Patient Retired Clever Forgetful Cheerful Local Helpful Tired",
     "Baker Plumber Barber Nurse Farmer Librarian Gardener Painter"),
    ("Rusty Bent Loose Crooked Broken Dented Spare Missing",
     "Hinge Spoon Key Handle Nail Fork Screw Hook"),
    ("Soggy Striped Woolly Knitted Oversized Plaid Faded Mended",
     "Scarf Mitten Sweater Blanket Sock Hat Shawl Jacket"),
    ("Empty Crowded Dusty Quiet Busy Corner Tiny Noisy",
     "Cafe Diner Workshop Bakery Market Bookshop Grocery Pharmacy"),
    ("Bumpy Winding Narrow Steep Dusty Shaded Muddy Rocky",
     "Footpath Road Trail Alley Driveway Lane Track Path"),
    ("Warm Fresh Homemade Toasted Plain Stale Crusty Buttered",
     "Biscuit Bagel Muffin Bun Roll Crumpet Scone Waffle"),
    ("Lazy Rainy Chilly Long Windy Sunny Foggy Quiet",
     "Morning Afternoon Evening Sunday Weekend Holiday Monday Thursday"),
    ("Late Early Slow Delayed Last Daily Overnight Express",
     "Train Bus Flight Delivery Shipment Ferry Shuttle Tram"),
    ("Chipped Painted Glazed Antique Little Ceramic Plain Round",
     "Bowl Cup Vase Plate Teapot Pitcher Jar Saucer"),
    ("Ripe Juicy Sweet Bruised Sliced Frozen Pickled Soft",
     "Peach Plum Apple Pear Mango Apricot Cherry Fig"),
    ("Creaky Wooden Wobbly Folding Old Sturdy Heavy Painted",
     "Ladder Stool Chair Table Bench Desk Shelf Gate"),
)
_LABELS = tuple(
    f"{adjective} {noun}"
    for adjectives, nouns in _GROUPS
    for adjective in adjectives.split()
    for noun in nouns.split()
)


def _index(name: str) -> int:
    if not isinstance(name, str) or not name.isprintable() or not name.strip():
        raise ValueError("expected a printable deck name")
    digest = hashlib.blake2s(name.encode("utf-8"), person=b"deck-v1").digest()
    return int.from_bytes(digest, "big") % len(_LABELS)


def deck_alias(name: str) -> str:
    """Preferred label for one deck, independent of pilot, seed and seat."""
    return _LABELS[_index(name)]


def deck_aliases(names) -> dict[str, str]:
    """Resolve collisions consistently within a roster, including duplicates."""
    starts = {name: _index(name) for name in names}
    if len(starts) > len(_LABELS):
        raise ValueError("too many distinct decks for a single display roster")
    used = set()
    result = {}
    for name, pos in sorted(starts.items()):
        while pos in used:
            pos = (pos + 1) % len(_LABELS)
        used.add(pos)
        result[name] = _LABELS[pos]
    return result


def legend(header):
    if header["type"] not in ("benchmark", "trial"):
        raise ValueError("expected a trial or benchmark header")
    names = header["decks"]
    if not isinstance(names, list) or not names:
        raise ValueError("missing deck roster")
    labels = deck_aliases(names)
    key = "input_slot" if header["type"] == "benchmark" else "seat"
    return [{key: i, "deck_alias": labels[name]} for i, name in enumerate(names)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        with args.file.open(encoding="utf-8-sig") as stream:
            print(json.dumps(legend(json.loads(stream.readline())), indent=2))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))

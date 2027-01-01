"""Independent printed-card expectations for the fixed four-deck regression pod."""
import argparse
import hashlib
import json
import re
import sqlite3
from pathlib import Path

DATABASE = "e06bcd972a0b54b4cf79e56e9606bffec35351204479b3b189ad4cf850bb5d04"
PACK = "7804d67023cfc1ee884835d8fc4926f867eeef32c11c3961c1f9691b20e8e8d3"
ROSTER = ("Armory", "Sky patrol", "Cinder line", "Wing guard")
NUMBERS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4}
KEYWORDS = ("double strike", "first strike", "flying", "haste", "vigilance",
            "indestructible", "hexproof", "lifelink", "deathtouch", "trample", "reach")


def check_file(path, pin):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != pin:
            raise ValueError(f"expected the reviewed file at {path}")


def case(printed):
    text = printed["oracle_text"] or ""
    types = printed["type_line"].lower()
    row = {"name": printed["name"], "type": "permanent"}
    if "land" in types.split(" — ")[0].split():
        row["type"] = "land"
    elif "equipment" in types:
        row["type"] = "equip"
    elif "creature" in types:
        row.update(power=int(printed["power"]), toughness=int(printed["toughness"]),
                   keywords=[k.lower().replace(" ", "_") for k in json.loads(printed["keywords_json"])
                             if k != "Landfall"])
        # Landfall is an ability word. Check the actual land-entry payoff in play.
        if "Landfall" in json.loads(printed["keywords_json"]):
            if text != "Landfall — Whenever a land you control enters, you gain 1 life and draw a card.":
                raise ValueError(f"unreviewed landfall trigger {row['name']}")
            row["landfall_draw_and_life"] = True
    elif "instant" in types or "sorcery" in types:
        if match := re.fullmatch(r"Draw (\w+) cards\.", text):
            row.update(type="draw", count=NUMBERS[match[1]])
        elif match := re.match(r"Create (\w+) (\d+)/(\d+) ", text):
            row.update(type="tokens", count=NUMBERS[match[1]], power=int(match[2]), toughness=int(match[3]))
        elif match := re.search(r"deals (\d+) damage to any target", text):
            row.update(type="burn", count=int(match[1]))
        elif text == "Destroy target creature.":
            row["type"] = "destroy"
        elif re.fullmatch(r"Target creature gets -[234]/-[234] until end of turn\.", text):
            row["type"] = "shrink"
        elif text == "Counter target spell.":
            row["type"] = "counter"
        elif text == "Return target creature to its owner's hand.":
            row["type"] = "bounce"
        elif text.startswith(("Target creature", "Target permanent")):
            row.update(type="trick", count=int("Draw a card." in text))
        else:
            raise ValueError(f"unreviewed spell {row['name']}")
    if row["type"] in ("equip", "trick", "tokens"):
        # Ancient Crab is not an artifact. Blacksmith's Skill grants only the
        # first sentence. Ignore equip costs and reminder text.
        clause = text.split(" (")[0].split(".")[0].lower()
        row["keywords"] = [k.replace(" ", "_") for k in KEYWORDS if k in clause]
        delta = re.search(r"([+-]\d+)/([+-]\d+)", clause)
        if row["type"] != "tokens":
            row.update(power=1 + (int(delta[1]) if delta else 0),
                       toughness=5 + (int(delta[2]) if delta else 0))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("pack", "catalog", "out"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--all-fixtures", action="store_true",
                        help="also generate probes for decks still awaiting qualification")
    args = parser.parse_args()
    check_file(args.pack, PACK)
    check_file(args.catalog, DATABASE)
    decks = json.loads(args.pack.read_text(encoding="utf-8-sig"))["decks"]
    ids = set()
    for name in ([d["name"] for d in decks] if args.all_fixtures else ROSTER):
        deck, = [d for d in decks if d["name"] == name]
        ids.add(deck["commander"])
        ids.update(entry["card"] for entry in deck["main"])
    db = sqlite3.connect(args.catalog.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    db.row_factory = sqlite3.Row
    try:
        rows = {oid: case(db.execute("SELECT * FROM cards WHERE oracle_id=?", (oid,)).fetchone())
                for oid in sorted(ids)}
    finally:
        db.close()
    with args.out.open("x", encoding="utf8") as f:
        json.dump(rows, f, indent=2)
    print(len(rows), "printed cases")


if __name__ == "__main__":
    main()

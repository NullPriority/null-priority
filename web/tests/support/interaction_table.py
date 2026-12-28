"""Build display-only seat dressing from public precon lists for the offline review table."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import shutil

from interaction_art import ROOT, CardDatabase, CardImageCache, identify, publish


DECKS = {
    "dungeon": "dungeonsofdeath_afc",
    "elves": "elvenempire_khc",
    "soldiers": "rebellionrising_onc",
    "artifacts": "mishrasburnishedbanner_brc",
    "dragons": "draconicdestruction_scd",
    "exile": "exitfromexile_clb",
    "graveyard": "mindflayarrrs_clb",
    "counters": "tokentriumph_scd",
}
MOVEMENT = [
    "Ornithopter", "Staunch Throneguard", "Kozilek, Butcher of Truth", "Blightsteel Colossus", "Jodah, the Unifier",
    "Azorius Guildmage", "Coiling Oracle", "Rafiq of the Many", "Sedris, the Traitor King",
    "Kresh the Bloodbraided", "Mayael the Anima", "Anafenza, the Foremost", "Narset, Enlightened Master",
    "Sidisi, Brood Tyrant", "Zurgo Helmsmasher", "Surrak Dragonclaw", "Breya, Etherium Shaper",
    "Yidris, Maelstrom Wielder", "Saskia the Unyielding", "Kynaios and Tiro of Meletis",
    "Atraxa, Praetors' Voice", "Return to the Ranks",
    "Primordial Hydra", "Ponder",
    "Grenzo, Dungeon Warden", "Darksteel Myr", "Zulaport Cutthroat",
    "Invasion of Zendikar // Awakened Skyclave", "Lightning Greaves", "Swords to Plowshares",
    "Wrath of God", "Farewell", "Lightning Bolt", "Lightning Helix", "Shock", "Doom Blade",
    "Revitalize", "Serra Angel", "Counterspell", "Blasphemous Act", "Plains", "Island",
    "Swamp", "Mountain", "Forest", "Grizzly Bears", "Universal Automaton", "Sol Ring",
    "Lost Mine of Phandelver", "Tomb of Annihilation", "Dungeon of the Mad Mage", "Undercity // The Initiative",
]


def definition(record, face=0):
    data = {"cid": record.oracle_id[:8], "n": record.name, "m": record.mana_cost, "mv": record.mana_value,
            "t": record.type_line, "o": record.oracle_text, "colors": list(record.colors)}
    if record.power is not None:
        data.update(p=record.power, q=record.toughness)
    if record.keywords:
        data["k"] = list(record.keywords)
    if record.produced_mana:
        data["produced_mana"] = list(record.produced_mana)
    if face:
        data["face"] = face
    return data


def compile_roster(db, precons):
    cards, decks = {}, {}
    for theme, deck in DECKS.items():
        listing = json.loads((precons / "decks" / f"{deck}.json").read_bytes())
        by_type = {"commander": [], "lands": [], "creatures": [], "support": [], "hand": []}
        for row in listing["cards"]:
            if row["board"] not in ("main", "mainboard", "commander"):
                continue
            oid = row.get("scryfall_oracle_id")
            if not oid:
                continue
            try:
                card = db.by_oracle_id(oid)
            except KeyError:
                continue
            if card.layout not in ("normal", "saga") or not db.image_uris(card.oracle_id):
                continue
            line = card.type_line.split(" — ")[0].split()
            if row["board"] == "commander":
                kind = "commander"
            elif "Land" in line:
                kind = "lands"
            elif "Creature" in line and card.mana_value <= 5:
                kind = "creatures"
            elif ("Artifact" in line or "Enchantment" in line) and card.mana_value <= 4:
                kind = "support"
            else:
                kind = "hand"
            limit = {"commander": 1, "lands": 5, "creatures": 5, "support": 3, "hand": 5}
            if len(by_type[kind]) >= limit[kind] or card.name in by_type[kind]:
                continue
            by_type[kind].append(card.name)
            cards[card.name] = definition(card)
        assert all(by_type.values()), (deck, by_type)
        decks[theme] = {"name": listing["name"], "colors": listing["color_identity"], **by_type}
    for name in MOVEMENT:
        record = db.lookup(name, fuzzy=False)
        cards[name] = definition(record)
        if name.startswith("Invasion of Zendikar"):
            cards["Awakened Skyclave"] = {**definition(record, 1), "n": "Awakened Skyclave"}
    # Elspeth's ability creates ordinary white 1/1 Soldiers. A name lookup also
    # matches artifact, enchantment, red and keyworded versions of this token.
    cards["Soldier"] = definition(db.by_oracle_id("eac25f12-6459-438c-a09e-93e23d2cf80d"))
    return {"cards": cards, "decks": decks}


async def prepare(args):
    local = ROOT / "local/interaction-audit"
    target = args.output.resolve() / "card-art"
    if target.is_relative_to(ROOT) and not target.is_relative_to(ROOT / "local"):
        raise ValueError("Keep local image data outside the source tree")
    index = json.loads((local / "art-index.json").read_bytes())
    paths = json.loads((local / "art.json").read_bytes())
    with CardDatabase(args.db) as db:
        roster = compile_roster(db, args.precons)
        rows, skipped = identify(db, roster["cards"])
        if skipped:
            raise ValueError(f"Unresolved display cards {skipped}")
        publish(local / "contexts.json", roster)
        print("Themes", list(roster["decks"]), "faces", len(rows), "existing", len(paths), flush=True)
        cache = CardImageCache(args.cache, lambda: [db])
        target.mkdir(exist_ok=True, parents=True)
        for key, row in rows.items():
            if key in paths:
                assert index["cards"][key]["oracle_id"] == row["oracle_id"]
                continue
            try:
                file, media = await cache.get_preview(row["oracle_id"], face=row["face"], size="normal", width=488)
            except (KeyError, ValueError, OSError) as error:
                print("No cached preview", row["name"], type(error).__name__, flush=True)
                continue
            assert media == "image/webp"
            name = key.replace("/", "-") + ".webp"
            dest = target / name
            if not dest.exists():
                shutil.copyfile(file, dest)
            assert dest.read_bytes() == file.read_bytes()
            row["sha256"] = hashlib.sha256(dest.read_bytes()).hexdigest()
            paths[key] = "./card-art/" + name
            index["cards"][key] = row
            await asyncio.sleep(.12)
        publish(local / "art-index.json", index)
        publish(local / "art.json", paths)
    print("Total verified previews", len(paths))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    for name in ("db", "cache", "precons", "output"):
        cli.add_argument("--" + name, type=Path, required=True)
    asyncio.run(prepare(cli.parse_args()))

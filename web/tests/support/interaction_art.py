"""Resolve visible synthetic-game cards from the selected local Oracle database.

Run after export_interaction_audit.py. Runtime images never enter the source
tree, browser distribution or test fixtures. No game or account is opened.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import shutil
import sys
from urllib.parse import urlparse
from uuid import UUID

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from quorune.carddb import CardDatabase
from server.data import CardImageCache


def visible(value):
    if isinstance(value, dict):
        if value.get("fd") or value.get("tok") or value.get("n") == "?":
            return
        if isinstance(value.get("n"), str) and isinstance(value.get("cid"), str):
            yield value
        for child in value.values():
            yield from visible(child)
    elif isinstance(value, list):
        for child in value:
            yield from visible(child)


def printing_id(uri, face):
    source = urlparse(uri)
    pieces = source.path.strip("/").split("/")
    if (source.scheme != "https" or source.hostname != "cards.scryfall.io"
            or len(pieces) != 5 or pieces[0] != "normal"
            or face not in (0, 1) or pieces[1] != ("front" if face == 0 else "back")):
        raise ValueError("Expected the selected database's face-specific Scryfall scan")
    identifier = str(UUID(Path(pieces[-1]).stem))
    if pieces[2:4] != list(identifier[:2]):
        raise ValueError("Image path does not match its printing")
    return identifier


def identify(db, snapshots):
    by_prefix = {}
    for oid, name, kind in db.connection.execute("SELECT oracle_id, name, type_line FROM cards"):
        by_prefix.setdefault(oid[:8], []).append((oid, name, kind))
    hits, declined = {}, set()
    for row in visible(snapshots):
        cid, name = row["cid"], row["n"]
        candidates = [item for item in by_prefix.get(cid[:8], ())
                      if item[0].startswith(cid) and name in (item[1], *item[1].split(" // "))]
        if len(candidates) != 1:
            declined.add((cid, name))
            continue
        oid, title, kind = candidates[0]
        face = row.get("face", 0)
        if type(face) is not int or face not in (0, 1):
            continue
        links = [entry for entry in db.image_uris(oid)
                 if entry["face_index"] == face and entry.get("normal")]
        if len(links) != 1:
            declined.add((cid, name))
            continue
        entry = links[0]
        ident = printing_id(entry["normal"], face)
        supplied = row.get("printing")
        if supplied and supplied.get("scryfall_id") != ident:
            # Preserve an explicitly selected edition. Never guess its image.
            declined.add((cid, name))
            continue
        row["printing"] = {**(supplied or {}), "scryfall_id": ident}
        if not row.get("t") and kind:
            row["t"] = kind.split(" // ")[min(face, kind.count(" // "))]
        key = f"{ident}/{face}"
        if key in hits and hits[key]["oracle_id"] != oid:
            raise ValueError("One image appeared under different Oracle records")
        hits[key] = dict(oracle_id=oid, name=title, face=face, scryfall_id=ident, uri=entry["normal"])
    return hits, sorted(declined)


def publish(path, payload):
    temporary = path.with_suffix(".part")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    temporary.replace(path)


async def make(db, inputs, target, cache_dir):
    snapshots = json.loads((inputs / "auditNative.json").read_text(encoding="utf-8"))
    rows, unmatched = identify(db, snapshots)
    cache = CardImageCache(cache_dir, lambda: [db])
    art = {}
    target.mkdir(parents=True, exist_ok=True)
    preferred = {"Aarakocra Sneak", "Underdark Explorer", "Undercity // The Initiative", "Plains", "Isamaru, Hound of Konda"}
    ordered = sorted(rows, key=lambda k: (rows[k]["name"] not in preferred, rows[k]["name"]))
    print("Selected print faces", len(rows), "unmatched fixture labels", len(unmatched), flush=True)
    for n, key in enumerate(ordered, 1):
        row = rows[key]
        try:
            path, mime = await cache.get_preview(row["oracle_id"], face=row["face"], size="normal", width=488)
            if mime != "image/webp":
                raise ValueError("Unexpected image type")
            name = key.replace("/", "-") + ".webp"
            dest = target / name
            if not dest.exists():
                shutil.copyfile(path, dest)
            elif not dest.is_file() or dest.read_bytes() != path.read_bytes():
                raise ValueError("Existing artwork does not match this printing")
            row["sha256"] = hashlib.sha256(dest.read_bytes()).hexdigest()
            art[key] = "./card-art/" + name
            if n in (5, 15) or n % 25 == 0:
                print("Cached", n, len(art), flush=True)
                publish(inputs / "art.json", art)
                publish(inputs / "auditNative.json", snapshots)
        except (KeyError, ValueError, OSError) as err:
            print("No verified scan", row["name"], type(err).__name__, str(err)[:100], flush=True)
        await asyncio.sleep(.12)
    publish(inputs / "auditNative.json", snapshots)
    publish(inputs / "art.json", art)
    publish(inputs / "art-index.json", {"cards": rows, "unmatched": unmatched})
    print("Mapped", len(art), "of", len(rows), "distinct print faces")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="Ignored, local runtime directory containing the explorer")
    parser.add_argument("--cache", type=Path, default=ROOT / "local/interaction-audit/images")
    args = parser.parse_args()
    target = args.output.resolve()
    if target.is_relative_to(ROOT) and not target.is_relative_to(ROOT / "local"):
        parser.error("Use an external or ignored local output directory")
    with CardDatabase(args.db) as db:
        asyncio.run(make(db, ROOT / "local/interaction-audit", target / "card-art", args.cache))


if __name__ == "__main__":
    main()

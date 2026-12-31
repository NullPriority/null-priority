"""Compare the reviewed English printing aliases to the staged Scryfall archives.

Run python -m scripts.audit_printing_aliases after staging both archives.
Use --candidate to print a proposed review document without changing any pin.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

if __package__:
    from .tooling_io import read_json
else:
    _SCRIPTS_DIR = str(Path(__file__).resolve().parent)
    if _SCRIPTS_DIR not in sys.path:
        sys.path.insert(0, _SCRIPTS_DIR)
    from tooling_io import read_json

from quorune.carddb import file_sha256
from quorune.card_printing import reviewed_printing_aliases, validate_printing_aliases
from quorune.util import iter_jsonl, normalize_card_name


ROOT = Path(__file__).resolve().parents[1]


def _archive(root, manifest, key):
    entry = manifest[key]
    path = (root / entry["file"]).resolve()
    if not path.is_relative_to(root.resolve()) or file_sha256(path) != entry["sha256"]:
        raise ValueError(f"{key} archive identity mismatch")
    return path


def collect_aliases(cards, printings):
    by_id = {}
    known = {}
    for card in cards:
        oid, name = card["oracle_id"], card["name"]
        if not oid or not name or oid in by_id:
            raise ValueError("Missing or duplicate Oracle identity")
        by_id[oid] = name
        for spelling in [name, *name.split(" // "), *(face["name"] for face in card.get("card_faces", []))]:
            known.setdefault(normalize_card_name(spelling), set()).add(oid)
    if not by_id:
        raise ValueError("Empty Oracle inventory")
    aliases = {}
    seen = set()
    for printing in printings:
        printed = printing.get("printed_name")
        if printing.get("lang") != "en" or not printed or printing.get("flavor_name"):
            continue
        oid, name = printing["oracle_id"], printing["name"]
        if not oid or by_id.get(oid) != name:
            raise ValueError("English printing does not match the pinned Oracle record")
        key = normalize_card_name(printed)
        if not key:
            raise ValueError("Empty printing alias")
        if key == normalize_card_name(name):
            continue
        if known.get(key, set()) - {oid}:
            raise ValueError(f"Printing conflicts with an existing catalog name: {printed}")
        row = aliases.setdefault(key, [oid, name, printed, []])
        if row[:3] != [oid, name, printed]:
            raise ValueError(f"Conflicting English printing aliases: {printed}")
        if printing["id"] in seen:
            raise ValueError(f"Duplicate printing identity: {printed}")
        seen.add(printing["id"])
        row[3].append(printing["id"])
    if not aliases:
        raise ValueError("No distinct English printing aliases")
    return [[oid, name, printed, sorted(ids)] for _, (oid, name, printed, ids) in sorted(aliases.items())]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, default=ROOT / "local" / "source-updates")
    parser.add_argument("--candidate", action="store_true")
    args = parser.parse_args()
    root = args.sources
    manifest = read_json(root / "current.json")
    oracle = _archive(root, manifest, "oracle_cards")
    all_cards = _archive(root, manifest, "all_cards")
    rows = collect_aliases(iter_jsonl(oracle), iter_jsonl(all_cards))
    candidate = {
        "schema_version": 1, "oracle_sha256": manifest["oracle_cards"]["sha256"],
        "printings_sha256": manifest["all_cards"]["sha256"], "aliases": rows,
    }
    validate_printing_aliases(candidate)
    if args.candidate:
        print(json.dumps(candidate, sort_keys=True))
        return
    if reviewed_printing_aliases() != candidate:
        raise ValueError("Printing aliases changed. Compare --candidate with the reviewed file.")
    print(json.dumps({"aliases": len(rows), "printings": sum(len(r[3]) for r in rows), "ok": True}))


if __name__ == "__main__":
    main()

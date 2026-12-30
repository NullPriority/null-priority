"""Select saved animation feedback from an administrator's downloaded JSON export."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import re


def select_feedback(data, *, scene=None, category=None, world=None):
    """Keep user feedback as data. Do not evaluate markup, links or commands."""
    if not isinstance(data, dict) or not isinstance(data.get("notes"), list):
        raise ValueError("Choose an animation notes export from Administration.")
    feedback = []
    seen = set()
    for note in data["notes"]:
        if not isinstance(note, dict):
            raise ValueError("Malformed feedback row.")
        key, version = note.get("scene_id"), note.get("revision")
        if (not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", key)
                or key in seen or type(version) is not int or not 0 < version < 2**63):
            raise ValueError("Invalid or duplicate scene or revision.")
        seen.add(key)
        for field, length in (("text", 4000), ("map", 64), ("view", 64), ("updated_at", 64)):
            if not isinstance(note.get(field), str) or len(note[field]) > length:
                raise ValueError(f"Invalid {field} in {key}.")
        updated = datetime.fromisoformat(note["updated_at"])
        if updated.tzinfo is None:
            raise ValueError(f"Update time for {key} must have a time zone.")
        if (not note["text"].strip() or (scene and scene != key) or (world and note["map"] != world)
                or (category and key.split("/", 1)[0] != category)):
            continue
        feedback.append({k: note[k] for k in ("scene_id", "revision", "updated_at", "map", "view", "text")})
    return sorted(feedback, key=lambda row: row["scene_id"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="Local animation-notes.json downloaded by an administrator")
    parser.add_argument("--scene", help="Exact scene ID including playback variant")
    parser.add_argument("--category", help="ID prefix such as engine or table")
    parser.add_argument("--map", help="Map ID, for example tide")
    parser.add_argument("--list", action="store_true", help="Omit feedback text")
    args = parser.parse_args()
    try:
        rows = select_feedback(json.loads(args.export.read_text(encoding="utf-8-sig")),
                               scene=args.scene, category=args.category, world=args.map)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    if args.list:
        for row in rows:
            del row["text"]
    print(json.dumps({"notes": rows}, indent=2))


if __name__ == "__main__":
    main()

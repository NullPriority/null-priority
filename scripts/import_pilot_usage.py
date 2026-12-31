"""Import numeric usage from local Null Priority pilot chats. Dry-run unless --write."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server.admin_dashboard import record_usage
from server.store import ServerStore

if __package__:
    from .tooling_io import read_json
else:
    _SCRIPTS_DIR = str(Path(__file__).resolve().parent)
    if _SCRIPTS_DIR not in sys.path:
        sys.path.insert(0, _SCRIPTS_DIR)
    from tooling_io import read_json


def identify(prompt):
    if prompt.startswith("Null Priority Commander pilot, prompt version"):
        return "game"
    if prompt.startswith("Advise the author of this Magic: The Gathering Commander deck"):
        task = prompt.split("Deck data (JSON):", 1)[0]
        if "Review object schema" in task:
            return "review"
        if "Write a standalone Markdown piloting" in task:
            return "primer"
    return None


def known_games(db, root):
    result = []
    for row in db.execute("""SELECT g.game_id,g.created_at,g.updated_at,s.seat,s.thread_id,s.model,
              s.reasoning_effort FROM games g JOIN room_codex_seats s USING(room_id)"""):
        path = (root / row["game_id"] / "checkpoint.json").resolve()
        if path.parent.parent != root or path.parent.name != row["game_id"]:
            continue
        result.append(dict(row, path=path))
    return result


def match_game(row, games, at, data, cache):
    exact = [g for g in games if g["thread_id"] == row["id"]]
    if len(exact) == 1:
        return exact[0]
    # Older runs did not transmit a game id. Require a unique seat, time,
    # model and at least two matching reference / Oracle-id pairs.
    seat = data.get("seat")
    player = data.get("game", {}).get("players", {}).get(seat, {})
    refs = {c["id"]: c["cid"] for zone in ("hand","cmd","bf","ex","gy")
            for c in player.get(zone, []) if isinstance(c, dict) and c.get("id") and c.get("cid")}
    candidates = []
    for g in games:
        if not (g["seat"] == seat and g["created_at"][:19] <= at[:19] <= g["updated_at"][:19]
                and g["model"] == row["model"]):
            continue
        path = g["path"]
        if path not in cache:
            try:
                cards = read_json(path)["state"]["cards"].values()
                cache[path] = {c["ref"]: c["oracle_id"] for c in cards if c.get("oracle_id") and not c.get("is_token")}
            except (KeyError, OSError, ValueError):
                cache[path] = {}
        known = cache[path]
        common = known.keys() & refs.keys()
        if len(common) >= 2 and all(known[k].startswith(refs[k]) for k in common):
            candidates.append(g)
    return candidates[0] if len(candidates) == 1 else None


def totals(row, home):
    # Never follow arbitrary file paths from the index or retain messages.
    path = Path(row["rollout_path"].removeprefix("\\\\?\\")).resolve()
    base = {"totalTokens": row["tokens_used"]}
    if (not path.is_file() or not path.name.endswith("-" + row["id"] + ".jsonl")
            or not any(path.is_relative_to((home / part).resolve()) for part in ("sessions", "archived_sessions"))):
        return base, None
    latest, reports = {}, 0
    with path.open("rb") as stream:
        for line in stream:
            if b'"token_count"' not in line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            payload = event.get("payload") or {}
            if event.get("type") != "event_msg" or payload.get("type") != "token_count":
                continue
            usage = (payload.get("info") or {}).get("total_token_usage") or {}
            if usage.get("total_tokens", 0) > latest.get("total_tokens", 0):
                latest = usage
                reports += 1
    if not latest or latest["total_tokens"] < row["tokens_used"]:
        return base, None
    return {"totalTokens": latest["total_tokens"], "cachedInputTokens": latest.get("cached_input_tokens"),
            "outputTokens": latest.get("output_tokens")}, reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    db_path = args.store.resolve() / "server.sqlite3"
    if args.project.name != "Null Priority Pilots" or not db_path.is_file():
        parser.error("Specify the game data directory and the dedicated pilot project")
    index = sqlite3.connect(args.index.resolve().as_uri() + "?mode=ro", uri=True)
    index.row_factory = sqlite3.Row
    db = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    games = known_games(db, db_path.parent / "games")
    db.close()
    store = ServerStore(db_path) if args.write else None
    counts, cache = Counter(), {}
    paths = (str(args.project.absolute()), str(args.project.resolve()))
    for row in index.execute("""SELECT id,rollout_path,created_at,model,reasoning_effort,tokens_used,first_user_message
        FROM threads WHERE cwd COLLATE NOCASE IN (?,?,?,?)""",
        (*paths, *("\\\\?\\" + p for p in paths))):
        prompt = row["first_user_message"] or ""
        kind = identify(prompt)
        if not kind:
            counts["unrecognized"] += 1
            continue
        at = datetime.fromtimestamp(row["created_at"], timezone.utc).isoformat()
        try:
            data = json.loads(prompt.splitlines()[-1])
        except ValueError:
            data = {}
        match = match_game(row, games, at, data, cache) if kind == "game" else None
        game = match["game_id"] if match else None
        seat = match["seat"] if match else data.get("seat") if kind == "game" else None
        label = "Game pilot" if kind == "game" else str(data.get("name") or kind.title())[:100]
        usage, reports = totals(row, args.index.parent)
        counts[kind if kind != "game" or game else "unmatched game"] += 1
        if not usage["totalTokens"]:
            counts["unknown usage"] += 1
        if store and record_usage(store, (game, seat, 0), row["id"], usage, 0, kind=kind, label=label,
                                  model=row["model"] or "Unknown", effort=row["reasoning_effort"] or "Unknown",
                                  fast=None, at=at, reports=reports, historical=True):
            counts["imported"] += 1
    index.close()
    print(json.dumps(counts, sort_keys=True))


if __name__ == "__main__":
    main()

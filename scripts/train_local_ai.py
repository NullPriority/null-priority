"""Generate public, anonymized self-play features and fit a small table value model locally."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import multiprocessing
import os
from pathlib import Path
import random
import time
import traceback

from scripts.local_ai_eval import DECKS, ROOT, Trial, offline, peak_mib, play
from scripts.local_ai_gauntlet import open_game, prepare_block, strategist_digest
from scripts.tooling_io import read_json, sha256_file, write_json


def source_key(db):
    """Fingerprint engine, reference policy, encoder and development inputs before and after collection."""
    digest = hashlib.sha256(strategist_digest().encode())
    for path in sorted((ROOT / "quorune").rglob("*")):
        if (path.suffix in (".py", ".json") and "__pycache__" not in path.parts
                and not path.name.startswith("local_ai")):
            digest.update(path.relative_to(ROOT).as_posix().encode() + bytes.fromhex(sha256_file(path)))
    for path in (*DECKS, ROOT / "server/deck_readiness.py", ROOT / "server/room_rules.py",
                 ROOT / "quorune/local_ai_value.py", ROOT / "quorune/local_ai_features.py",
                 ROOT / "scripts/local_ai_eval.py", ROOT / "scripts/local_ai_gauntlet.py",
                 *sorted(ROOT.glob("_quorune_rules_native*.*")), Path(__file__), db):
        if path.is_file():
            digest.update(bytes.fromhex(sha256_file(path)))
    return digest.hexdigest()


def sample_game(trial, target, key):
    started = time.perf_counter()
    blocked, frames, seen = [], [], set()
    metadata = {"seed": trial.seed, "seats": len(trial.decks), "rows": frames, "source": key}
    metrics = {}
    try:
        with offline(blocked):
            from quorune import CardDatabase
            from quorune.local_ai import LocalPilot
            from quorune.local_ai_observation import Position
            from quorune.local_ai_value import FEATURES, table_features
            from quorune.service import GameService

            class Recorder(LocalPilot):
                def decide(self, observation, decision, memory):
                    answer = super().decide(observation, decision, memory)
                    turn = self.history.turn
                    if turn > 0 and turn not in seen and not observation.get("retry"):
                        board = Position(self.history, decision, True)
                        if len(board.players) > 1:
                            seen.add(turn)
                            frames.append(table_features(board))
                    return answer

            with CardDatabase(trial.db) as db:
                session = open_game(db, prepare_block(db, trial.decks), trial.seed)
                pilots = {seat: Recorder(difficulty=4) for seat in trial.decks}
                outcome = play(GameService(session), pilots, trial.decisions, metrics, target.with_suffix(".progress"))
            metadata.update(outcome=outcome, winner=metrics.get("winner"), features=FEATURES,
                            accepted=metrics["accepted"], invalid=metrics["invalid"], peak_mib=peak_mib(),
                            combat_integrity=metrics.get("combat_integrity"))
    except Exception as error:
        metadata.update(outcome="failure", error=type(error).__name__,
                        where=[f"{Path(f.filename).name}:{f.lineno}" for f in traceback.extract_tb(error.__traceback__)[-5:]])
    metadata["blocked"] = len(blocked)
    metadata["wall_s"] = round(time.perf_counter() - started, 3)
    write_json(target, metadata, compact=True, atomic=True)


def collect(trial, path, timeout, key):
    if (path.parent / "STOP").exists():
        return False
    if path.exists():
        raise FileExistsError(f"Refusing to replace earlier game {path}")
    worker = multiprocessing.get_context("spawn").Process(target=sample_game, args=(trial, path, key))
    worker.start()
    try:
        worker.join(timeout)
        if worker.is_alive():
            worker.kill()
            worker.join()
            write_json(path, {"outcome": "timeout", "seed": trial.seed}, atomic=True)
    finally:
        if worker.is_alive():
            worker.kill()
            worker.join()
    if not path.exists():
        write_json(path, {"outcome": "interrupted", "seed": trial.seed}, atomic=True)
    record = read_json(path)
    print(trial.seed, len(trial.decks), record["outcome"], len(record.get("rows", ())),
          record.get("invalid"), record.get("wall_s"), flush=True)
    return record["outcome"] == "win" and not record.get("blocked")


def games(pool, count, start):
    # Shuffle the development lists before assignment. A match is the split
    # unit: adjacent frames from one match can never land on both sides.
    for i in range(start, start + count):
        seats = 4 if i % 3 == 2 else 2
        seed = 710000 + i
        deck_order = random.Random(seed).sample(pool, seats)
        yield seed, dict(zip("ABCD"[:seats], deck_order, strict=True))


def loss(rows, weights):
    from quorune.local_ai_value import predict

    return sum(-math.log(max(1e-12, predict(table, weights)[winner])) * importance
               for table, winner, importance in rows) / sum(row[-1] for row in rows)


def fit(rows, width, penalty, epochs):
    """Multinomial logistic regression with positive monotone features and L2 shrinkage."""
    from quorune.local_ai_value import predict
    weights = [0.] * width
    normalizer = sum(r[-1] for r in rows)
    for _ in range(epochs):
        grad = [0.] * width
        for table, winner, importance in rows:
            for seat, prob in predict(table, weights).items():
                factor = ((seat == winner) - prob) * importance
                for j, v in enumerate(table[seat]):
                    grad[j] += v * factor
        weights = [max(0., w + .5 * (g / normalizer - penalty * w)) for w, g in zip(weights, grad)]
    return tuple(round(v, 8) for v in weights)


def train(folder, epochs):
    from quorune.local_ai_value import FEATURES

    training, validation, included, excluded = [], [], [], []
    seeds, sources = set(), set()
    # Old or interrupted experiments must never silently become a training corpus.
    manifest = read_json(folder / "collection.json")
    if not manifest.get("complete") or manifest.get("source") != manifest.get("end_source"):
        raise ValueError("Need a completed, source-stable self-play collection")
    if len(list(folder.glob("game-*.json"))) != manifest["count"]:
        raise ValueError("Incomplete collection or unexpected extra game")
    for path in sorted(folder.glob("game-*.json")):
        game = read_json(path)
        if (game.get("outcome") != "win" or game.get("blocked") != 0 or game.get("invalid") != 0
                or not game.get("rows") or (game.get("combat_integrity") or {}).get("violations") != 0):
            excluded.append(path.name)
            continue
        if game.get("source") != manifest["source"] or not game.get("source"):
            raise ValueError("Mixed engine or policy inputs")
        if game["seed"] in seeds or not manifest["start"] <= game["seed"] < manifest["start"] + manifest["count"]:
            raise ValueError("Duplicate or out-of-range game")
        seeds.add(game["seed"])
        sources.add(game["source"])
        if tuple(game["features"]) != FEATURES:
            raise ValueError("Mismatched feature encoder")
        included.append((path.name, sha256_file(path)))
        target = validation if game["seed"] % 5 == 0 else training
        for row in game["rows"]:
            if game["winner"] not in row:
                raise ValueError("Winner absent from a sampled table")
            target.append((row, game["winner"], 1 / len(game["rows"])))
    if not training or not validation:
        raise ValueError("Training and validation both need at least one completed clean deal")
    started = time.perf_counter()
    weights = fit(training, len(FEATURES), .025, epochs)
    by_format = {}
    for n in (2, 4):
        subset = [row for row in validation if len(row[0]) == n]
        if subset:
            by_format[n] = dict(rows=len(subset), loss=loss(subset, weights),
                                uniform=loss(subset, (0.,) * len(weights)))
    return dict(features=FEATURES, weights=weights, epochs=epochs, penalty=.025, train=len(training),
                training_deals=sum(seed % 5 != 0 for seed in seeds),
                validation_deals=sum(seed % 5 == 0 for seed in seeds), source=next(iter(sources)),
                validation_live_seats=by_format, collection_s=manifest["wall_s"],
                validation=len(validation), included=included, excluded=excluded,
                train_loss=loss(training, weights), valid_loss=loss(validation, weights),
                uniform_loss=loss(validation, (0.,) * len(weights)), fit_s=time.perf_counter() - started)


def export_model(result, destination):
    """A small, inspectable artifact. No game records or external file access at runtime."""
    output = [
        '"""Frozen public-board coefficients from scripts.train_local_ai fit --export."""',
        "",
        f'GAMES = {len(result["included"])}',
        f'TRAINING_GAMES = {result["training_deals"]}',
        f'VALIDATION_GAMES = {result["validation_deals"]}',
        f'TRAINING_FRAMES = {result["train"]}',
        f'VALIDATION_FRAMES = {result["validation"]}',
        "WEIGHTS = (",
    ]
    for name, coefficient in zip(result["features"], result["weights"], strict=True):
        output.append(f"    {coefficient:.9f},  # {name}")
    output.extend((")", ""))
    destination.write_text("\n".join(output), encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("collect", "fit"))
    parser.add_argument("--out", type=Path, default=ROOT / "local/next-ai/train")
    parser.add_argument("--db", type=Path, default=os.environ.get("MTG_CARD_DB", ROOT / "data/scryfall-current.sqlite3"))
    parser.add_argument("--games", type=int, default=45)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--workers", type=int, choices=range(1, 7), default=1)
    parser.add_argument("--epochs", type=int, default=200)
    parser.add_argument("--export", action="store_true", help="Write the fitted policy coefficients")
    args = parser.parse_args()
    if args.export and args.mode != "fit":
        parser.error("--export requires fit")
    if min(args.games, args.epochs, args.timeout) <= 0 or args.start < 0:
        parser.error("Use positive limits and a nonnegative start")
    args.out.mkdir(exist_ok=True, parents=True)
    if args.mode == "fit":
        result = train(args.out, args.epochs)
        write_json(args.out / "model.json", result, atomic=True)
        if args.export:
            export_model(result, ROOT / "quorune/local_ai_weights.py")
        print({k: v for k, v in result.items() if k != "included"})
        return 0
    meta = args.out / "collection.json"
    if meta.exists() or any(args.out.glob("game-*.json")):
        parser.error("Use a fresh directory for a new collection")
    started = time.perf_counter()
    inputs = source_key(args.db)
    manifest = dict(source=inputs, start=710000 + args.start, count=args.games, workers=args.workers, complete=False)
    write_json(meta, manifest, atomic=True)
    pool = [d for path in DECKS for d in read_json(path)]
    with ThreadPoolExecutor(args.workers) as ex:
        runs = [ex.submit(collect, Trial(seed, "strategist", decks, args.db, 4000),
                          args.out / f"game-{seed}.json", args.timeout, inputs)
                for seed, decks in games(pool, args.games, args.start)]
        results = [f.result() for f in runs]
    manifest.update(end_source=source_key(args.db), wall_s=round(time.perf_counter() - started, 3),
                    complete=len(list(args.out.glob("game-*.json"))) == args.games,
                    victories=sum(bool(x) for x in results))
    write_json(meta, manifest, atomic=True)
    return int(not all(results) or manifest["end_source"] != inputs)


if __name__ == "__main__":
    raise SystemExit(main())

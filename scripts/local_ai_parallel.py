"""Run independent local Commander tables on separate application processes."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import nullcontext
import math
import multiprocessing
import os
from pathlib import Path
import time
from types import SimpleNamespace

from scripts.local_ai_table_worker import StartClock, worker
from scripts.tooling_io import read_json, write_json

ROOT = Path(__file__).resolve().parents[1]


def distribution(data):
    values = sorted(data)
    return {k: round(values[math.ceil(q * len(values)) - 1], 3) for k, q in (
        ("p50", .5), ("p95", .95), ("max", 1.))} if values else None


def split(tables, workers):
    if not 1 <= workers <= tables <= 10:
        raise ValueError("Choose one to ten tables and at most one worker per table")
    q, extra = divmod(tables, workers)
    return [q + int(i < extra) for i in range(workers)]


def peak_overlap(ranges):
    """Half-open intervals, with endings processed before simultaneous starts."""
    marks = [(t, step) for a, b in ranges if b > a for t, step in ((a, 1), (b, -1))]
    active = peak = 0
    for _, step in sorted(marks):
        active += step
        peak = max(peak, active)
    return peak


def _burst(workers):
    rows = [r for w in workers for r in w.get("burst", ()) if not r.get("missing")]
    ranges = [item for r in rows for item in r["intervals"]]
    pending = [item for r in rows for item in r.get("queued", ())]
    return dict(
        mode=next((w["replay_mode"] for w in workers if "replay_mode" in w), None),
        peak_outstanding=peak_overlap(pending) if pending else None,
        end_to_end_ms=distribution((b - a) / 1e6 for a, b in pending),
        late_including_wait=sum(r.get("late", 0) for r in rows) if pending else None,
        exhausted=sum(r.get("exhausted", 0) for r in rows),
        native_nodes=sum(r.get("native_nodes", 0) for r in rows),
        seats=len(rows), seats_with_lookahead=sum(bool(r["continuations"] or r.get("native_nodes")) for r in rows),
        completed=len(ranges), lookaheads=sum(r["continuations"] for r in rows),
        mismatches=sum(r["mismatches"] for r in rows), exceeded=sum(r["over_budget"] for r in rows),
        peak_decisions=peak_overlap(ranges), failed_workers=sum(bool(w.get("burst_failed")) for w in workers),
        peak_batches=peak_overlap((r["intervals"][0][0], r["intervals"][-1][1]) for r in rows),
        latency_ms=distribution(v for r in rows for v in r["samples"]),
    )


def aggregate(rows, table_count, worker_count, seed, rounds):
    """Only counts, public game links, status and timings go to the dashboard."""
    tables = sorted([t for w in rows for t in w["tables"]], key=lambda t: t["seed"])
    if len(set(t["seed"] for t in tables)) != len(tables):
        raise ValueError("Duplicate table")
    if not all(seed <= t["seed"] < seed + table_count for t in tables):
        raise ValueError("Unexpected table")
    intervals = [(w["started"], w["sampled"]) for w in rows if "started" in w]
    elapsed = max((end for _, end in intervals), default=0.) - min((start for start, _ in intervals), default=0.)
    commands = sum(w.get("accepted", 0) for w in rows)
    cpu = sum(w.get("game_cpu_s", 0.) for w in rows)
    def observations(key):
        return distribution(n for w in rows for n in w.get("durations", {}).get(key, ()))
    listed = []
    periods = []
    for w in rows:
        for t in w["tables"]:
            item = {k: t[k] for k in ("seed", "turns", "status", "winner", "pilots", "watch", "seats_used",
                                      "planning_seats", "continuations", "planned", "rejected", "fallback",
                                      "policy_ms", "same_table_gap_ms", "matched_s") if k in t}
            item.update(worker=w["worker"] + 1, number=t["seed"] - seed + 1,
                        moves=sum(t.get("accepted", {}).values()))
            listed.append(item)
            if "started" in w and t.get("matched_s"):
                periods.append((w["started"], w["started"] + t["matched_s"]))
    statuses = Counter(t["status"] for t in listed)
    active = sum(w.get("phase") == "playing" for w in rows)
    ready = sum(w.get("phase") == "ready" for w in rows)
    complete = len(rows) == worker_count and all(w.get("phase") == "finished" for w in rows)
    seats = sum(w.get("pilots", 0) for w in rows)
    flags = dict(
        invalid=sum(w.get("rejected", 0) for w in rows),
        blocked=sum(w.get("blocked", 0) for w in rows),
        fallback=sum(t.get("fallback", 0) for t in tables),
        over_budget=sum(t.get("over_budget", 0) for t in tables),
        violations=sum((t.get("combat_integrity") or {}).get("violations", 0) for t in tables),
    )
    clean = (complete and len(tables) == table_count and statuses["win"] + statuses["draw"] == table_count
             and all(t.get("pilots") == 4 and t.get("seats_used") == 4 and t.get("combat_integrity") for t in tables)
             and not any(flags.values()))
    replay = _burst(rows) if rounds else None
    games_clean = clean
    if replay:
        clean = (clean and replay["completed"] == rounds * 4 * table_count and not replay["failed_workers"]
                 and not replay["mismatches"] and not replay["exceeded"] and not replay["exhausted"]
                 and not replay["late_including_wait"])
    return dict(
        complete=complete, clean=bool(clean), games_clean=bool(games_clean), tables=sorted(listed, key=lambda t: t["number"]), statuses=dict(statuses),
        requested_tables=table_count, requested_workers=worker_count, workers_ready=ready, workers_playing=active,
        pilots=seats, planning_seats=sum(t.get("planning_seats", 0) for t in tables),
        continuations=sum(t.get("continuations", 0) for t in tables),
        native_nodes=sum(t.get("native_nodes", 0) for t in tables),
        engine_payments=sum(t.get("engine_payments", 0) for t in tables),
        combat_previews=sum(t.get("combat_previews", 0) for t in tables),
        planned=sum(t.get("planned", 0) for t in tables), accepted=commands, **flags,
        game_wall_s=round(elapsed, 3), cpu_seconds=round(cpu, 3),
        cpu_cores=round(cpu / elapsed, 3) if elapsed else None,
        accepted_per_s=round(commands / elapsed, 3) if elapsed else None,
        peak_active_games=peak_overlap(periods), peak_worker_runs=peak_overlap(intervals),
        sum_process_peaks_mib=round(sum(w.get("process_peak_mib", 0.) for w in rows), 1),
        same_table_gap_ms=observations("gap"), policy_ms=observations("policy"), replay=replay,
    )


def options(args, group, n, offset, directory):
    folder = directory / f"worker-{group + 1:02d}"
    folder.mkdir()
    return SimpleNamespace(db=args.db.resolve(strict=True), tables=n, index=group, seed=args.seed + offset,
                           client=args.client.resolve(strict=True) if args.port else None, rounds=args.replay_rounds,
                           images=args.images.resolve() if args.port and args.images else None,
                           port=args.port + group + 1 if args.port else 0, out=folder / "metrics.json",
                           timeout=args.timeout, commands=args.commands, checkpoint=args.checkpoint, level=5)


def run(args, directory, *, show=None):
    # Spawn even on Unix. No worker inherits an open database, seat state or event loop.
    ctx = multiprocessing.get_context("spawn")
    cancel, release = ctx.Event(), ctx.Event()
    gate, clock = None, None
    if args.replay_rounds:
        if args.replay_mode == "queue":
            clock = ctx.Value("Q", 0)
            gate = ctx.Barrier(args.workers, action=StartClock(clock))
        else:
            gate = ctx.Barrier(args.tables * 4)
    started = time.monotonic()
    ready, jobs, owners = [], [], []
    offset = 0
    step = None
    reported = []
    code = 1
    try:
        for i, n in enumerate(split(args.tables, args.workers)):
            opt = options(args, i, n, offset, directory)
            opt.replay_mode, opt.release_clock = args.replay_mode, clock
            offset += n
            owners.append(opt)
            prepared = ctx.Event()
            ready.append(prepared)
            proc = ctx.Process(target=worker, args=(opt, cancel, prepared, release, gate),
                               name=f"commander-table-owner-{i + 1}")
            proc.start()
            jobs.append(proc)
        while not cancel.is_set():
            if (directory / "STOP").exists():
                print("Stopping the local tables.", flush=True)
                break
            if any(job.exitcode not in (None, 0, 1) for job in jobs):
                raise RuntimeError("An application worker exited. See its error.json.")
            if not release.is_set() and all(signal.is_set() for signal in ready):
                step = time.monotonic()
                print("All rooms prepared. Beginning together.", flush=True)
                release.set()
            current = time.monotonic()
            if step is None and current - started > args.prepare_timeout:
                raise TimeoutError("Not all rooms passed preparation in time")
            if step is not None and current - step > args.timeout + 180:
                raise TimeoutError("A worker stopped reporting after its game deadline")
            rows = [read_json(o.out) for o in owners if o.out.exists()]
            finished = {row["worker"] for row in rows if row.get("phase") == "finished"}
            if any(p.exitcode is not None and i not in finished and
                   (not owners[i].out.exists() or read_json(owners[i].out).get("phase") != "finished")
                   for i, p in enumerate(jobs)):
                raise RuntimeError("A worker exited without a final game receipt")
            data = aggregate(rows, args.tables, args.workers, args.seed, args.replay_rounds)
            data.update(setup_s=round((step or current) - started, 3), elapsed_s=round(current - started, 3))
            write_json(directory / "summary.json", data, atomic=True)
            if show:
                show.publish(data)
            status = (data["workers_ready"], data["accepted"] // 100, len(data["tables"]),
                      data["statuses"], data["complete"])
            if status != reported:
                print("Prepared", len(data["tables"]), "accepted", data["accepted"], data["statuses"],
                      "running cores", data["cpu_cores"], flush=True)
                reported = status
            if data["complete"]:
                code = int(not data["clean"])
                if show:
                    print("All tables have stopped. Press Ctrl+C to close the local viewer.", flush=True)
                    while not cancel.wait(1.):
                        if (directory / "STOP").exists() or any(p.exitcode is not None for p in jobs):
                            break
                break
            cancel.wait(1.)
    except KeyboardInterrupt:
        print("Stopping the local tables.", flush=True)
    finally:
        cancel.set()
        release.set()
        if gate:
            gate.abort()
        stop = time.monotonic() + 30
        for job in jobs:
            job.join(max(0, stop - time.monotonic()))
        for job in jobs:
            if job.is_alive():
                job.terminate()
                job.join(5.)
        if any(job.exitcode for job in jobs):
            code = 1
    return code


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, default=Path(os.environ.get("MTG_CARD_DB", ROOT / "data/scryfall-current.sqlite3")))
    p.add_argument("--tables", type=int, default=10)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--seed", type=int, default=61001)
    p.add_argument("--timeout", type=int, default=7200)
    p.add_argument("--prepare-timeout", type=int, default=900)
    p.add_argument("--commands", type=int, default=4000)
    p.add_argument("--replay-rounds", type=int, default=10)
    p.add_argument("--replay-mode", choices=("queue", "threaded"), default="queue",
                   help="Release all seats simultaneously per round, or stress uncapped interpreter thread contention")
    p.add_argument("--checkpoint", type=int, default=5)
    p.add_argument("--out", type=Path, default=ROOT / "local/parallel-tables")
    p.add_argument("--port", type=int, help="Show loopback-only dashboard and public watch links")
    p.add_argument("--client", type=Path, default=ROOT / "web/dist")
    p.add_argument("--images", type=Path, default=ROOT / "data/images", help="Local image cache for the viewer")
    args = p.parse_args(argv)
    if (not 1 <= args.workers <= args.tables <= 10 or not args.db.is_file() or
            min(args.commands, args.timeout, args.prepare_timeout, args.checkpoint) < 1
            or not 0 <= args.replay_rounds <= 100):
        p.error("Use an installed catalog, one to ten tables, workers up to tables, and positive bounds.")
    if args.port is not None and (not 1024 <= args.port <= 65535 - args.workers
                                  or not (args.client / "index.html").is_file()):
        p.error("Supply unused local ports and build the tabletop client before using the viewer.")
    folder = args.out.resolve() / str(time.time_ns())
    folder.mkdir(parents=True)
    print(folder, flush=True)
    viewer = nullcontext()
    if args.port:
        from scripts.local_ai_table_view import Dashboard
        viewer = Dashboard(args.port)
    with viewer as display:
        return run(args, folder, show=display)


if __name__ == "__main__":
    raise SystemExit(main())

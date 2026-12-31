"""Measure complete local Commander tables sharing one ordinary server, without a network listener."""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from dataclasses import dataclass, field
import os
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
from threading import Event
from time import perf_counter, process_time
from unittest.mock import AsyncMock, patch

from scripts.local_ai_eval import DECKS, ROOT, combat_integrity, distribution, offline, peak_mib, source_fingerprints
from scripts.tooling_io import read_json, sha256_file, write_json


_PHASES = ("Rules execution", "Persistence", "Index command receipt", "View projection")


@dataclass
class Workload:
    """Collect detached numeric phase timings, with no room, stack or response data."""
    phases: dict = field(default_factory=dict)
    loop_lag: list[float] = field(default_factory=list)

    def observe(self, payload):
        for row in payload.get("phases", ()):
            name = row.get("name")
            if name in _PHASES:
                wall, cpu = self.phases.setdefault(name, ([], []))
                wall.append(float(row["wall_ms"]))
                cpu.append(float(row["cpu_ms"]))

    async def heartbeat(self):
        loop = asyncio.get_running_loop()
        while True:
            expected = loop.time() + .25
            await asyncio.sleep(.25)
            self.loop_lag.append(max(0., loop.time() - expected) * 1000)

    def report(self):
        return {
            "loop_lag_ms": distribution(self.loop_lag),
            "phases": {
                name: dict(samples=len(cpu), cpu_ms=distribution(cpu), wall_ms=distribution(wall),
                           cpu_total_s=round(sum(cpu) / 1000, 3))
                for name, (wall, cpu) in self.phases.items()
            },
        }


@dataclass
class Meter:
    seed: int
    setup_s: float = 0
    decisions: list[float] = field(default_factory=list)
    receipts: list[float] = field(default_factory=list)
    queue: list[float] = field(default_factory=list)
    execute: list[float] = field(default_factory=list)
    persist: list[float] = field(default_factory=list)
    gap: list[float] = field(default_factory=list)
    accepted: Counter = field(default_factory=Counter)
    rejected: int = 0
    fallback: int = 0
    over_budget: int = 0
    pilots: int = 0
    previous: float = 0
    status: str = "waiting"
    turns: int = 0
    winner: str | None = None
    combat_check: dict | None = None
    continuations: int = 0
    plans: int = 0
    native_nodes: int = 0
    engine_payments: int = 0
    combat_previews: int = 0
    active_seats: set[str] = field(default_factory=set)
    planning_seats: set[str] = field(default_factory=set)
    probe: object | None = None

    def wrap(self, factory):
        def make(**options):
            pilot = factory(**options)
            self.pilots += 1
            choose = pilot.decide

            def measure(observation, decision, memory):
                sample = self.probe.before(pilot, observation, decision, memory) if self.probe else None
                before = perf_counter()
                result = choose(observation, decision, memory)
                elapsed = 1000 * (perf_counter() - before)
                self.decisions.append(elapsed)
                stats = getattr(pilot, "last_metrics", {})
                self.continuations += stats.get("continuations", 0)
                self.plans += stats.get("planned", 0)
                self.native_nodes += stats.get("native_nodes", 0)
                self.engine_payments += stats.get("mana_previews", 0)
                self.combat_previews += stats.get("damage_previews", 0)
                seat = observation.get("principal")
                if isinstance(seat, str) and seat.startswith("pilot:"):
                    self.active_seats.add(seat)
                    if stats.get("continuations") or stats.get("combat_nodes") or stats.get("native_nodes"):
                        self.planning_seats.add(seat)
                if sample is not None:
                    self.probe.after(sample, result, stats)
                self.over_budget += int(elapsed > pilot.milliseconds)
                self.fallback += int(bool(result.automatic_fallback))
                return result

            pilot.decide = measure
            return pilot
        return make

    def measure_command(self, actor):
        command = actor.command

        async def submit(principal, envelope, **kwargs):
            before = perf_counter()
            receipt = await command(principal, envelope, **kwargs)
            after = perf_counter()
            if receipt.ok and receipt.state_changed and not receipt.replayed:
                self.accepted[principal] += 1
                self.receipts.append((after - before) * 1000)
                self.gap.append((after - self.previous) * 1000)
                self.previous = after
                # Detached timings only. No room contents or replies are logged.
                sample = actor._last_command_by_principal.get(principal, {})
                if sample.get("interaction_id") == envelope.command_id:
                    self.queue.append(sample["queue_ms"])
                    self.execute.append(sample["execution_ms"])
                    self.persist.append(sample["persistence_ms"])
            elif not receipt.ok:
                self.rejected += 1
            return receipt
        return submit

    def report(self, start):
        return dict(seed=self.seed, setup_s=round(self.setup_s, 3), status=self.status,
                    turns=self.turns, winner=self.winner, pilots=self.pilots, combat_integrity=self.combat_check,
                    accepted=dict(self.accepted), rejected=self.rejected, decisions=len(self.decisions),
                    seats_used=len(self.active_seats), planning_seats=len(self.planning_seats),
                    continuations=self.continuations, planned=self.plans, native_nodes=self.native_nodes,
                    engine_payments=self.engine_payments, combat_previews=self.combat_previews,
                    fallback=self.fallback, over_budget=self.over_budget,
                    matched_s=round(self.previous - start, 3) if self.previous else None,
                    policy_ms=distribution(self.decisions), command_ms=distribution(self.receipts),
                    same_table_gap_ms=distribution(self.gap))


def summary(tables, start, cpu, blocked):
    elapsed = max(.000001, perf_counter() - start)
    total = sum(sum(t.accepted.values()) for t in tables)
    return dict(tables=[t.report(start) for t in tables],
                statuses=dict(Counter(t.status for t in tables)),
                accepted=total, rejected=sum(t.rejected for t in tables),
                pilots=sum(t.pilots for t in tables), blocked=len(blocked),
                game_wall_s=round(elapsed, 3), game_cpu_s=round(process_time() - cpu, 3),
                accepted_per_s=round(total / elapsed, 3), process_peak_mib=peak_mib(),
                policy_ms=distribution([v for t in tables for v in t.decisions]),
                command_ms=distribution([v for t in tables for v in t.receipts]),
                queue_ms=distribution([v for t in tables for v in t.queue]),
                execution_ms=distribution([v for t in tables for v in t.execute]),
                persistence_ms=distribution([v for t in tables for v in t.persist]),
                timed_commands=sum(len(t.queue) for t in tables),
                same_table_gap_ms=distribution([v for t in tables for v in t.gap]))


def _submit(client, decks, index, seed, level, *, watchable=False):
    client.cookies.clear()
    headers = {"X-Commander-Tab": f"{index + 1:032x}"}

    def call(method, url, **body):
        result = client.request(method, "/api/v1/" + url, headers=headers, json=body)
        result.raise_for_status()
        return result.json()

    headers["X-CSRF-Token"] = call("POST", "guests", display_name=f"Observer {index + 1}")["csrf_token"]
    room = call("POST", "rooms", seed=seed, player_count=4, visibility="public" if watchable else "invite")["room"]
    path = "rooms/" + room["room_id"]
    for seat in "BCDA":
        row = decks["ABCD".index(seat)]
        lobby = call("PUT", path + "/local-ai-seats/" + seat, name=row["name"], decklist=row["list"],
                     commander=row["commander"], difficulty=level, replace_own_seat=seat == "A")
        placed = next(s for s in lobby["room"]["seats"] if s["seat"] == seat)
        if not placed["ready"] or placed.get("local_ai_difficulty") != level:
            raise RuntimeError("Server did not bind the requested local level")
    return call("POST", path + "/start", first_player="A")["game_id"]


async def _watch(actors, tables, start, cpu, args, save, blocked, stop):
    checkpoint = start
    while True:
        for table, actor in zip(tables, actors, strict=True):
            if table.status not in ("waiting", "active"):
                continue
            life = await actor.inspect()
            table.turns = life["turn_sequence"]
            table.winner = life.get("winner")
            if life["game_over"]:
                table.combat_check = combat_integrity(actor.service.session.state.events)
                table.status = "draw" if life["draw"] else "win"
                if table.combat_check["violations"]:
                    table.status = "combat_integrity_failure"
            elif getattr(args, "cancel", None) is not None and args.cancel.is_set():
                table.status = "stopped"
            elif life["status"] != "active":
                table.status = life["status"]
            elif life["commands"] >= args.commands:
                table.status = "limit"
            elif perf_counter() - start >= args.timeout:
                table.status = "timeout"
            else:
                table.status = "active"
            if table.status != "active":
                stop.add(actor.game_id)
        finished = all(t.status != "active" for t in tables)
        if finished or perf_counter() - checkpoint > getattr(args, "checkpoint", 20):
            save(summary(tables, start, cpu, blocked))
            checkpoint = perf_counter()
        if finished:
            return
        await asyncio.sleep(.25)


def run(args, directory, *, group=None):
    from fastapi.testclient import TestClient
    from server import ServerSettings, create_app
    from server.game_performance import GamePerformance
    from server.data import CardImageCache
    from server.local_ai import run_local_ai

    static = directory / "static"
    static.mkdir()
    (static / "index.html").write_text("<title>Capacity</title>", encoding="utf-8")
    settings = ServerSettings(card_db=args.db.resolve(strict=True), database=directory / "server.sqlite3",
                              game_root=directory / "games", static_dir=getattr(args, "client", None) or static,
                              allowed_origins=(group.origin,) if group and group.origin else (),
                              image_cache=getattr(args, "images", None) or directory / "images",
                              card_snapshot_dir=directory / "snapshots", auto_pass_empty_priority=True,
                              local_ai_presets=DECKS[0])
    tables = [Meter(args.seed + i) for i in range(args.tables)]
    decks = read_json(DECKS[0])[:4]
    if group is not None:
        group.bind(tables)
    released = Event()
    stop, blocked, meters = set(), group.blocked if group else [], {}
    metadata = dict(python=platform.python_version(), difficulty=args.level, table_count=args.tables,
                    deck_names=[r["name"] for r in decks], timeout_s=args.timeout, command_limit=args.commands,
                    files={**source_fingerprints(), "capacity": sha256_file(Path(__file__)),
                           "runner": sha256_file(ROOT / "server/local_ai.py"), "roster": sha256_file(DECKS[0])},
                    transport=("in-process HTTP with loopback viewer" if group and group.origin else
                               "in-process HTTP, persisted rooms, no browser or card images"))

    measured = Workload()
    record = GamePerformance.observe

    def collect(profiler, game, turn, revision, payload):
        if released.is_set() and game in meters:
            measured.observe(payload)
        return record(profiler, game, turn, revision, payload)

    def save(row):
        if group:
            row = group.measure(row, tables, start)
            group.publish({**metadata, **row, **measured.report()})
        else:
            write_json(args.out, {**metadata, **row, **measured.report()}, atomic=True)

    async def watch():
        timer = asyncio.create_task(measured.heartbeat())
        try:
            await _watch(actors, tables, start, cpu, args, save, blocked, stop)
        finally:
            timer.cancel()
            await asyncio.gather(timer, return_exceptions=True)

    async def synchronized(actor, hub, seats, factory, *, enrich, bound):
        # Start at a barrier after the real server has accepted all decks.
        while not released.is_set():
            await asyncio.sleep(.025)
        meter = meters[actor.game_id]
        with patch.object(actor, "command", meter.measure_command(actor)):
            await run_local_ai(actor, hub, seats, meter.wrap(factory), enrich=enrich,
                               bound=lambda: bound() and actor.game_id not in stop)

    get_card = CardImageCache.get

    async def cached_only(images, oracle_prefix, **kwargs):
        # A viewer may reuse its installed art. Missing art follows the
        # normal text fallback without any network attempt during a benchmark.
        kwargs["cached_only"] = True
        return await get_card(images, oracle_prefix, **kwargs)

    with patch.object(CardImageCache, "get", cached_only), patch.object(CardImageCache, "prefetch", new_callable=AsyncMock), \
            patch.object(GamePerformance, "observe", collect), \
            patch("server.local_ai.run_local_ai", synchronized), TestClient(create_app(settings)) as client, \
            offline(blocked):
        runtime = client.app.state.runtime
        actors = []
        setup = perf_counter()
        for index, table in enumerate(tables):
            before = perf_counter()
            game = _submit(client, decks, index, table.seed, args.level,
                           watchable=bool(group and group.origin))
            actors.append(runtime._game_actor(game))
            meters[game] = table
            table.setup_s = perf_counter() - before
            print("Prepared", index + 1, round(table.setup_s, 2), "s", peak_mib(), "MiB peak", flush=True)
        metadata.update(setup_wall_s=round(perf_counter() - setup, 3), setup_peak_mib=peak_mib())
        if len(meters) != len(tables) or any(actor is None for actor in actors):
            raise RuntimeError("Expected separate active game actors")
        if group:
            group.synchronize(client, meters, metadata)
        start, cpu = perf_counter(), process_time()
        for table in tables:
            table.previous = start
        released.set()
        try:
            client.portal.call(watch)
            if group:
                group.finish(args.out, tables, client)
        finally:
            if group:
                group.close()
    report = read_json(args.out)
    if group is None:
        print({k: v for k, v in report.items() if k not in ("tables", "files")})
    return int(any(t.status not in {"win", "draw"} or t.rejected or t.pilots != 4 for t in tables)
               or bool(blocked))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, default=Path(os.environ.get("MTG_CARD_DB", ROOT / "data/scryfall-current.sqlite3")))
    p.add_argument("--tables", type=int, choices=range(1, 11), default=1)
    p.add_argument("--level", type=int, choices=range(1, 6), default=5)
    p.add_argument("--seed", type=int, default=61001)
    p.add_argument("--timeout", type=int, default=7200)
    p.add_argument("--commands", type=int, default=4000)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists() or min(args.commands, args.timeout) < 1:
        p.error("Supply a new report file and positive bounds")
    args.out.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=args.out.parent) as tmp:
        folder = Path(tmp).resolve()
        home = folder / "no-provider"
        home.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith(("QUORUNE_CODEX_", "MTG_", "QUORUNE_ARTWORK_"))}
        env.update(CODEX_HOME=str(home), QUORUNE_ARTWORK_PROVIDER="off", MTG_CARD_DB=str(args.db.resolve()))
        with patch.dict(os.environ, env, clear=True):
            return run(args, folder)


if __name__ == "__main__":
    raise SystemExit(main())

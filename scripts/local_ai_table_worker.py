"""A process owns its app, store, projection cursors and seat-local controllers."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
import os
from pathlib import Path
import sys
from threading import BrokenBarrierError
from time import perf_counter, perf_counter_ns, sleep

from scripts.tooling_io import read_json, write_json


def _report_access(operation, *args, **kwargs):
    """Windows can briefly deny a read or rename while another process opens the same receipt."""
    for delay in (.005, .01, .02, .04, .08):
        try:
            return operation(*args, **kwargs)
        except PermissionError:
            sleep(delay)
    return operation(*args, **kwargs)


def read_report(path):
    return _report_access(read_json, path)


def publish_report(path, payload):
    _report_access(write_json, path, payload, atomic=True)


@dataclass
class Sample:
    """Never serialized. A real synthetic seat's own input, without its command capability."""
    history: object
    observation: dict
    decision: dict
    memory: object
    expected: tuple | None = None
    lookahead: int = 0


class Examples:
    def __init__(self):
        self.by_seat = {}

    def before(self, pilot, observation, decision, memory):
        principal = observation.get("principal")
        actor = decision.get("actor")
        turn = (observation.get("state") or {}).get("turn", {})
        if (not actor or principal != f"pilot:{actor}" or "cap" in decision or "decision" in observation
                or decision.get("kind") != "priority" or observation.get("retry")
                or turn.get("active") != actor or turn.get("step") != "main"
                or not any(a.get("action") in ("cast", "play_land") or
                           a.get("action") == "activate" and not a.get("mana_ability")
                           for a in decision["legal_actions"])):
            return None
        if principal in self.by_seat and self.by_seat[principal].lookahead:
            return None
        return Sample(deepcopy(pilot.history), deepcopy(observation), deepcopy(decision), deepcopy(memory))

    def after(self, sample, result, stats):
        if result.automatic_fallback or stats.get("budget_exhausted"):
            return
        sample.expected = result.action_id, deepcopy(result.choices)
        sample.lookahead = stats.get("continuations", 0) + stats.get("native_nodes", 0)
        key = sample.observation["principal"]
        if key not in self.by_seat or sample.lookahead:
            self.by_seat[key] = sample


def _replay(sample, rounds, gate, seconds):
    """Measure CPU-planning overlap separately. Never submit or save any of these choices."""
    from quorune.local_ai_next import NextPilot

    pilot = NextPilot()
    samples, intervals = [], []
    misses = continuations = exceeded = native_nodes = exhausted = 0
    if sample is not None:
        # A fresh copy preserves the history and memory leading up to the granted move.
        pilot.history, memory = deepcopy(sample.history), deepcopy(sample.memory)
    gate.wait(timeout=seconds)
    if sample is None:
        return {"missing": True}
    for i in range(rounds):
        if i:
            pilot.history, memory = deepcopy(sample.history), deepcopy(sample.memory)
        started = perf_counter_ns()
        reply = pilot.decide(sample.observation, sample.decision, memory)
        ended = perf_counter_ns()
        delta = (ended - started) / 1e6
        intervals.append((started, ended))
        samples.append(round(delta, 5))
        misses += (reply.action_id, reply.choices) != sample.expected
        continuations += int(pilot.last_metrics.get("continuations", 0))
        native_nodes += pilot.last_metrics.get("native_nodes", 0)
        exhausted += int(pilot.last_metrics.get("budget_exhausted", False))
        exceeded += int(delta > pilot.milliseconds or reply.automatic_fallback)
    return dict(intervals=intervals, samples=samples, mismatches=misses,
                continuations=continuations, over_budget=exceeded, native_nodes=native_nodes, exhausted=exhausted)


@dataclass
class StartClock:
    """Time each round from one shared release, including waiting behind other seats."""
    stamp: object

    def __call__(self):
        self.stamp.value = perf_counter_ns()


def _batch(items, rounds, gate, start, seconds):
    """Release every request together, with one bounded CPU queue per app process.

    The next round cannot start until every process finishes. Rotate which
    seat goes first. Input copies are outside the timed planning interval.
    """
    from quorune.local_ai_next import NextPilot

    results = [dict(intervals=[], samples=[], queued=[], mismatches=0, continuations=0,
                    over_budget=0, late=0, exhausted=0, native_nodes=0) if s else {"missing": True} for s in items]
    pilots = [NextPilot() if sample else None for sample in items]
    for i in range(rounds):
        memory = []
        for pilot, sample in zip(pilots, items, strict=True):
            if sample:
                pilot.history = deepcopy(sample.history)
            memory.append(deepcopy(sample.memory) if sample else None)
        gate.wait(timeout=seconds)
        released = start.value
        for j in range(len(items)):
            index = (j + i) % len(items)
            sample, pilot, row = items[index], pilots[index], results[index]
            if sample is None:
                continue
            tick = perf_counter_ns()
            reply = pilot.decide(sample.observation, sample.decision, memory[index])
            end = perf_counter_ns()
            elapsed, total = (end - tick) / 1e6, (end - released) / 1e6
            row["intervals"].append((tick, end))
            row["samples"].append(round(elapsed, 5))
            row["queued"].append((released, end))
            row["late"] += int(total > pilot.milliseconds)
            row["over_budget"] += int(elapsed > pilot.milliseconds or reply.automatic_fallback)
            row["exhausted"] += int(pilot.last_metrics.get("budget_exhausted", False))
            row["continuations"] += pilot.last_metrics.get("continuations", 0)
            row["native_nodes"] += pilot.last_metrics.get("native_nodes", 0)
            row["mismatches"] += int((reply.action_id, reply.choices) != sample.expected)
    return results


@contextmanager
def _serve(app, host, port):
    """Serve exactly the existing ASGI application on the event loop of its test transport."""
    import uvicorn
    from server.__main__ import MAX_INBOUND_WEBSOCKET_MESSAGE_BYTES

    config = uvicorn.Config(app, host=host, port=port, lifespan="off",
                            ws_max_size=MAX_INBOUND_WEBSOCKET_MESSAGE_BYTES,
                            log_level="warning", access_log=False, proxy_headers=False)
    server = uvicorn.Server(config)
    try:
        yield server
    finally:
        server.should_exit = True


class Group:
    def __init__(self, options, cancel, ready, release, gate):
        self.options = options
        self.cancel, self.ready, self.release, self.gate = cancel, ready, release, gate
        self.blocked = []
        self.host = "127.0.0." + str(options.index + 2)
        self.origin = f"http://{self.host}:{options.port}" if options.port else None
        self.urls = {}
        self.server = self.serving = None

    def bind(self, tables):
        for table in tables:
            if self.options.rounds:
                table.probe = Examples()

    def publish(self, row):
        publish_report(self.options.out, row)

    def synchronize(self, client, meters, metadata):
        for game, table in meters.items():
            if self.origin:
                self.urls[table.seed] = f"{self.origin}/#/watch/{game}"
        if self.origin:
            self.server = _serve(client.app, self.host, self.options.port)
            server = self.server.__enter__()
            self.serving = client.portal.start_task_soon(server.serve)
            for _ in range(250):
                if self.serving.done():
                    self.serving.result()
                    raise RuntimeError("Observer app failed to start")
                if server.started:
                    break
                if self.cancel.wait(.04):
                    raise InterruptedError
            if not server.started:
                raise TimeoutError("Observer app unavailable")
        self.publish({**metadata, "ready": True, "worker": self.options.index,
                      "phase": "ready", "tables": [
            {"seed": t.seed, "status": "ready", "watch": self.urls.get(t.seed)} for t in meters.values()
        ]})
        self.ready.set()
        while not self.release.wait(.2):
            if self.cancel.is_set():
                raise InterruptedError
        if self.cancel.is_set():
            raise InterruptedError

    def measure(self, row, tables, start):
        for table in row["tables"]:
            if table["seed"] in self.urls:
                table["watch"] = self.urls[table["seed"]]
        return {**row, "worker": self.options.index, "phase": "playing", "started": start,
                "sampled": perf_counter(), "durations": {
                    "policy": [round(v, 4) for t in tables for v in t.decisions],
                    "gap": [round(v, 4) for t in tables for v in t.gap],
                }}

    def finish(self, path, tables, client):
        result = read_report(path)
        result["phase"] = "finished"
        if self.options.rounds and not self.cancel.is_set():
            items = [t.probe.by_seat.get("pilot:" + s) for t in tables for s in "ABCD"]
            result["phase"] = "replay"
            publish_report(path, result)
            result["replay_mode"] = self.options.replay_mode
            try:
                if self.options.replay_mode == "queue":
                    result["burst"] = _batch(items, self.options.rounds, self.gate, self.options.release_clock,
                                             self.options.timeout + 60)
                else:
                    result["burst"] = self._threaded(items)
            except BrokenBarrierError:
                result["burst_failed"] = True
        result["phase"] = "finished"
        result["blocked"] = max(result.get("blocked", 0), len(self.blocked))
        publish_report(path, result)
        for table in tables:
            table.probe = None
        if self.origin:
            while not self.cancel.wait(.5):
                if self.serving.done():
                    self.serving.result()
                    break

    def _threaded(self, items):
        # Original stress mode. Each simultaneous seat competes for the interpreter lock.
        with ThreadPoolExecutor(max_workers=len(items)) as pool:
            jobs = [pool.submit(_replay, sample, self.options.rounds, self.gate, self.options.timeout + 60)
                    for sample in items]
            return [job.result() for job in jobs]

    def close(self):
        if self.server is not None:
            self.server.__exit__(None, None, None)
            self.server = None
            if self.serving is not None:
                self.serving.result(timeout=15)


def worker(options, cancel, ready, release, gate):
    """Never inherit a player's provider configuration or point at an existing room store."""
    folder = options.out.parent
    home = folder / "no-provider"
    home.mkdir(exist_ok=False)
    for key in tuple(os.environ):
        if key.startswith(("QUORUNE_CODEX_", "MTG_", "QUORUNE_ARTWORK_")):
            del os.environ[key]
    os.environ.update(CODEX_HOME=str(home.resolve()), QUORUNE_ARTWORK_PROVIDER="off",
                      MTG_CARD_DB=str(options.db), MTG_AUTO_UPDATE_CARDS="0",
                      RAYON_NUM_THREADS="1", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    if os.path.lexists(home / "AGENTS.md") or os.environ.get("QUORUNE_CODEX_PILOT_AGENTS_SHA256"):
        raise RuntimeError("A parallel worker requires its own empty instruction home")
    options.cancel = cancel
    group = Group(options, cancel, ready, release, gate)
    try:
        with (folder / "process.log").open("w", encoding="utf-8") as stream:
            from contextlib import redirect_stdout
            with redirect_stdout(stream):
                from scripts.local_ai_capacity import run
                rc = run(options, folder, group=group)
    except BaseException as exc:
        cancel.set()
        if gate:
            gate.abort()
        import traceback
        write_json(folder / "error.json", {
            "type": type(exc).__name__,
            "where": [f"{Path(t.filename).name}:{t.lineno}" for t in traceback.extract_tb(exc.__traceback__)[-8:]],
        }, atomic=True)
        sys.exit(2)
    finally:
        group.close()
    sys.exit(rc)

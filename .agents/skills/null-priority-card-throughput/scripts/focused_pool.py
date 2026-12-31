"""Optional subprocess partitions inside one sealed focused-unittest execution."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

from campaign_guard import artifact, decode, digest, require, strings
from hub_jobs import partition, reservation_key, terminal


def settings(selectors, slots, isolated_modules, *, stats=(), events=(), setup_seconds=None):
    """Read prior closed runs at dispatch time. Only numeric hints enter the sealed request."""
    seconds = {}
    for path in events:
        started = {}
        for line in Path(path).read_bytes().splitlines():
            row = decode(line)
            name = row["id"]
            if row["kind"] == "started":
                started[name] = row["time"]
            elif row["kind"] == "passed" and name in started:
                seconds[name] = (row["time"] - started.pop(name)) / 1e9
    for path in stats:
        seconds.update(decode(Path(path).read_bytes())["methods_seconds"])
    modules = {s.rsplit(".", 2)[0] for s in selectors}
    return dict(slots=slots, isolated_modules=sorted(isolated_modules),
                methods_seconds={k: seconds[k] for k in selectors if k in seconds},
                setup_seconds={k: v for k, v in (setup_seconds or {}).items() if k in modules})


def _groups(request):
    cfg = request["runtime"]["focused"]
    require(isinstance(cfg, dict) and {"slots", "isolated_modules"} <= cfg.keys()
            <= {"slots", "isolated_modules", "methods_seconds", "setup_seconds"},
            "invalid focused settings")
    slots = cfg["slots"]
    require(type(slots) is int and 1 <= slots <= 8, "focused slots outside 1..8")
    isolated = strings(cfg["isolated_modules"], "isolated modules", allow_empty=True)
    selectors = request["required_selectors"]
    modules = {s: s.rsplit(".", 2)[0] for s in selectors}
    require(isolated <= set(modules.values()) and not any(m.startswith("local.") for m in isolated),
            "unknown or local fixture cannot be parallelized")
    seconds, setup = cfg.get("methods_seconds", {}), cfg.get("setup_seconds", {})
    require(isinstance(seconds, dict) and seconds.keys() <= modules.keys()
            and isinstance(setup, dict) and setup.keys() <= set(modules.values()),
            "unrelated focused timing hints")
    if slots == 1 or len(isolated) < 2:
        return []
    parallel = [s for s in selectors if modules[s] in isolated]
    exclusive = [s for s in selectors if modules[s] not in isolated]
    plan = partition(parallel, seconds, setup, slots)
    stages = [[exclusive]] if exclusive else []
    stages.append([part["selectors"] for part in plan["shards"]])
    require(sorted(s for phase in stages for part in phase for s in part) == sorted(selectors),
            "incomplete partition")
    return stages


def _run(folder, request):
    folder.mkdir()
    command = [sys.executable, "-I", "-B", str(Path(__file__).with_name("hub_evidence.py")),
               "produce", str(folder), "request.json"]
    data = json.dumps(dict(request, command=command), sort_keys=True).encode()
    with (folder / "request.json").open("xb") as stream:
        stream.write(data)
    row = dict(folder=folder.name, command=command, request_sha256=digest(data), code=None)
    start = time.monotonic()
    with (folder / "process.log").open("xb") as log:
        try:
            process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
        except OSError as exc:
            log.write(f"Focused launch failed: {exc}\n".encode())
            return row
        row.update(pid=process.pid, code=process.wait(), elapsed_seconds=time.monotonic() - start)
    terminal(folder, request, row["code"])
    return row


def run(root, request, save):
    """Leave default serial produce unchanged. Only the parent owns a reservation."""
    work = reservation_key(request)
    stages = _groups(request)
    if not stages:
        return False
    require(request["backend"] == "focused-unittest" and request["platform"] == sys.platform,
            "incompatible focused backend")
    expected = request.get("required_subcases", {})
    stats = dict(work=work, processes=[], methods_seconds={}, subcase_counts={})
    folders = []
    ids, cases = [], {}
    try:
        for stage in stages:
            # Threads supervise real interpreters. Never import test fixtures in these threads.
            with ThreadPoolExecutor(max_workers=len(stage)) as pool:
                pending = []
                for names in stage:
                    child = dict(request, required_selectors=names,
                                 required_subcases={k: expected[k] for k in names if k in expected},
                                 runtime={k: v for k, v in request["runtime"].items() if k != "focused"})
                    folder = root / f"part-{len(folders)}"
                    folders.append((folder, child))
                    pending.append(pool.submit(_run, folder, child))
            for future in pending:
                row = future.result()
                stats["processes"].append(row)
                with (root / row["folder"] / "process.log").open("rb") as log:
                    shutil.copyfileobj(log, sys.stdout.buffer)
        sys.stdout.buffer.flush()
        require(all(row["code"] == 0 for row in stats["processes"]), "focused subprocess failed")
        for (folder, child), row in zip(folders, stats["processes"], strict=True):
            require(digest((folder / "request.json").read_bytes()) == row["request_sha256"],
                    "child request changed")
            report = decode((folder / "result.json").read_bytes())
            side = artifact(folder, report["sidecar"], True)
            names = sorted(child["required_selectors"])
            subcases = {k: sorted(v) for k, v in child["required_subcases"].items()}
            require(type(report.get("schema_version")) is int
                    and side == {"ids": names, **({"subcases": subcases} if subcases else {})}
                    and report == dict(schema_version=1, backend="focused-unittest", platform=sys.platform,
                                       suite=request["suite"], execution_id=request["execution_id"],
                                       candidate=request["candidate"], sidecar=report["sidecar"], passed=names),
                    "focused child evidence mismatch")
            ids.extend(side["ids"])
            cases.update(side.get("subcases", {}))
            measured = decode((folder / "execution-stats.json").read_bytes())
            counts = measured["subcase_counts"]
            require(sorted(measured["methods_seconds"]) == names and counts.keys() <= set(names)
                    and all(counts.get(k) == len(v) for k, v in subcases.items()),
                    "child timings or case counts incomplete")
            for field in ("methods_seconds", "subcase_counts"):
                stats[field].update(measured[field])
        ids.sort()
        require(ids == sorted(request["required_selectors"])
                and cases == {k: sorted(v) for k, v in expected.items()}, "incomplete focused union")
    finally:
        with (root / "execution-stats.json").open("x", encoding="utf8") as stream:
            json.dump(stats, stream)
    sidecar = save(root, {"ids": ids, **({"subcases": cases} if cases else {})})
    with (root / "result.json").open("x", encoding="utf8") as stream:
        json.dump(dict(report, sidecar=sidecar, passed=ids), stream)
    return True

"""Read-only admission limit for Null Priority work. This never launches workers."""
import argparse
import ctypes
import json
import math
import os
from pathlib import Path
import shutil
import time


def memory_floor():
    """Read the same checkout's policy even when an isolated CLI changes cwd."""
    def unique(items):
        result = dict(items)
        if len(result) != len(items):
            raise ValueError("Duplicate flow configuration key")
        return result

    config = Path(__file__).resolve().parents[1] / "flow.json"
    try:
        floor = json.loads(config.read_bytes(), object_pairs_hook=unique)["verification"]["reserve_gib"]
    except (KeyError, TypeError) as exc:
        raise ValueError("Missing verification.reserve_gib") from exc
    if type(floor) not in (int, float) or not math.isfinite(floor) or floor < 2:
        raise ValueError("Invalid verification.reserve_gib")
    return floor


def windows_sample():
    if os.name != "nt":
        raise ValueError("Pass live --ram-gib and --cpu on this platform")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)

    def times():
        values = [ctypes.c_uint64() for _ in range(3)]
        if not kernel.GetSystemTimes(*(ctypes.byref(v) for v in values)):
            raise ctypes.WinError(ctypes.get_last_error())
        idle, system, user = (v.value for v in values)
        return idle, system + user

    idle, total = times()
    time.sleep(1)
    idle2, total2 = times()
    if total2 <= total:
        raise ValueError("No CPU sample")
    # MEMORYSTATUSEX has two DWORDs followed by seven DWORDLONG fields.
    memory = (ctypes.c_uint64 * 8)()
    memory[0] = ctypes.sizeof(memory)
    if not kernel.GlobalMemoryStatusEx(ctypes.byref(memory)):
        raise ctypes.WinError(ctypes.get_last_error())
    # ullAvailPageFile is the process commit allowance, capped by system
    # headroom. Also check the system-wide page counts from PERFORMANCE_INFORMATION.
    class Performance(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("counts", ctypes.c_size_t * 10),
                    ("handles", ctypes.c_uint32), ("processes", ctypes.c_uint32),
                    ("threads", ctypes.c_uint32)]

    info = Performance()
    info.size = ctypes.sizeof(info)
    if not ctypes.WinDLL("psapi", use_last_error=True).GetPerformanceInfo(ctypes.byref(info), info.size):
        raise ctypes.WinError(ctypes.get_last_error())
    used, limit, page_size = info.counts[0], info.counts[1], info.counts[9]
    if not limit or not page_size:
        raise ValueError("No commit sample")
    commit = min(memory[4], max(0, limit - used) * page_size)
    return 100 * (1 - (idle2 - idle) / (total2 - total)), memory[2] / 2**30, commit / 2**30


def evaluate(cpu, ram, disk, queue, active, limit, streak, reserve=0, quota=False, hold=False,
             *, commit_free_gib=None, commit_cost=None):
    """Reserve is projected demand in addition to the configured safety floor."""
    floor = memory_floor()
    if commit_cost is None:
        commit_cost = reserve
    return _evaluate(cpu, ram, disk, queue, active, limit, streak, reserve, quota, hold,
                     floor, commit_free_gib, commit_cost)


def _evaluate(cpu, ram, disk, queue, active, limit, streak, reserve, quota, hold, floor,
              commit, commit_cost):
    if (not all(type(n) in (int, float) and math.isfinite(n) and n >= 0
                for n in (cpu, ram, disk, reserve, commit_cost, commit if commit is not None else 0))
            or any(type(n) is not int or n < 0 for n in (active, limit, queue, streak))
            or type(quota) is not bool or type(hold) is not bool or cpu > 100 or limit > 129):
        raise ValueError("Invalid load sample or count")
    available = ram - reserve
    if commit is not None:
        available = min(available, commit - commit_cost)
    if quota or available < 2 or cpu > 90 or queue > 75 or disk < 25:
        state = "red"
    elif hold or available < floor or cpu >= 80 or queue > 40:
        state = "amber"
    else:
        state = "green"
    streak = streak + 1 if state == "green" else 0
    return dict(state=state, hold=hold, green_streak=streak, cpu_pct=cpu,
                available_gib=ram, after_reserve_gib=available, floor_gib=floor, quota=quota,
                commit_free_gib=commit, projected_gib=reserve, projected_commit_gib=commit_cost,
                disk_gib=disk, queue=queue, active=active, limit=limit,
                max_add=min(2, max(0, limit - active)) if streak >= 2 else 0)


def evaluate_model(cpu, ram, disk, queue, active, limit, streak, reserve, model_gib, quota, hold,
                   *, commit_free_gib=None, model_commit_gib=None, heavy_gib=None, heavy_commit_gib=None):
    return _project(cpu, ram, disk, queue, active, limit, streak, reserve, model_gib, quota, hold,
                    commit_free_gib, model_commit_gib, heavy_gib, heavy_commit_gib, memory_floor())


def _project(cpu, ram, disk, queue, active, limit, streak, reserve, model_gib, quota, hold,
             commit, model_commit, heavy, heavy_commit, floor, *, historical=False):
    """Project bounded author overhead. Keep full precision for admission replay."""
    if (any(type(n) is not int or n < 0 for n in (queue, active, limit, streak)) or limit > 129
            or any(type(n) not in (int, float) or not math.isfinite(n) or n < 0
                   for n in (cpu, ram, disk, reserve, model_gib))
            or not model_gib or type(quota) is not bool or type(hold) is not bool):
        raise ValueError("Invalid measured author overhead or host sample")
    if model_commit is None:
        model_commit = model_gib
    if heavy_commit is None:
        heavy_commit = heavy
    for cost in (model_commit, heavy, heavy_commit):
        if cost is not None and (type(cost) not in (int, float) or not math.isfinite(cost) or cost <= 0):
            raise ValueError("Invalid projected memory cost")
    if commit is not None and (type(commit) not in (int, float) or not math.isfinite(commit) or commit < 0):
        raise ValueError("Invalid commit headroom")
    slots = max(0, limit - active)
    while slots > 1 and (ram - (reserve + slots * model_gib) < floor or
                         (commit is not None and commit - (reserve + slots * model_commit) < floor)):
        slots -= 1
    projected = reserve + max(1, slots) * model_gib
    projected_commit = reserve + max(1, slots) * model_commit
    sample = _evaluate(cpu, ram, disk, queue, active, limit, streak, projected, quota, hold,
                       floor, commit, projected_commit)
    model_only = (heavy is None or ram - (projected + heavy) < floor or
                  (commit is not None and commit - (projected_commit + heavy_commit) < floor))
    if historical:
        # Pre-consolidation receipts used 6 GiB for authors and 8 GiB for mixed work.
        model_only = ram - projected < 8
        for key in ("floor_gib", "commit_free_gib", "projected_gib", "projected_commit_gib"):
            del sample[key]
    else:
        sample.update(model_commit_gib=model_commit, heavy_gib=heavy, heavy_commit_gib=heavy_commit)
    sample.update(reserve_gib=reserve, model_gib=model_gib, model_only=model_only,
                  model_max_add=slots if sample["green_streak"] >= 2 else 0)
    if sample["model_only"]:
        sample["max_add"] = 0
    return sample


def _model_slots(observation):
    """Use the model sample only. Heavy operations retain the legacy governor."""
    active, limit = observation.get("active"), observation.get("limit")
    queue = observation.get("queue")
    slots = observation.get("model_max_add", observation["max_add"])
    cpu, ram, disk = (observation.get(k) for k in ("cpu_pct", "after_reserve_gib", "disk_gib"))
    if (observation.get("hold") is not False or observation.get("quota", False) is not False
            or any(type(n) is not int or n < 0 for n in (active, limit, queue, slots))
            or any(type(n) not in (int, float) for n in (cpu, ram, disk))):
        raise ValueError("Missing or held model governor sample")
    if any(k in observation for k in ("model_only", "model_gib", "reserve_gib")):
        streak = observation.get("green_streak")
        if type(streak) is not int or streak < 2 or type(observation.get("model_only")) is not bool:
            raise ValueError("Measured authors require two green readings")
        args = (cpu, observation.get("available_gib"), disk, queue, active, limit, streak - 1,
                observation.get("reserve_gib"), observation.get("model_gib"),
                observation.get("quota"), observation["hold"])
        if "floor_gib" in observation:
            checked = evaluate_model(*args, commit_free_gib=observation.get("commit_free_gib"),
                                     model_commit_gib=observation.get("model_commit_gib"),
                                     heavy_gib=observation.get("heavy_gib"),
                                     heavy_commit_gib=observation.get("heavy_commit_gib"))
        else:
            checked = _project(*args, None, None, None, None, 6, historical=True)
            if ram < memory_floor() or any(k in observation for k in ("commit_free_gib", "projected_gib")):
                raise ValueError("Stale model capacity")
        if checked["state"] != "green" or any(k not in observation or observation[k] != v
                                              for k, v in checked.items()):
            raise ValueError("Invalid projected model capacity")
        return checked["model_max_add"]
    # Recheck measured headroom after model reservations. A slot estimate
    # cannot override host pressure, quota or actual native limits.
    if "floor_gib" in observation:
        streak = observation.get("green_streak")
        if type(streak) is not int or streak < 2:
            raise ValueError("Two green readings required")
        checked = evaluate(cpu, observation.get("available_gib"), disk, queue, active, limit,
                           streak - 1, observation.get("projected_gib"),
                           commit_free_gib=observation.get("commit_free_gib"),
                           commit_cost=observation.get("projected_commit_gib"))
        if any(k not in observation or observation[k] != v for k, v in checked.items()):
            raise ValueError("Invalid host projection")
    else:
        if ram < 8:
            raise ValueError("Invalid legacy headroom")
        checked = evaluate(cpu, ram, disk, queue, active, limit, 0)
    if observation["state"] != "green" or checked["state"] != "green":
        raise ValueError("Host pressure forbids model admission")
    return min(slots, observation["max_add"], max(0, limit - active))


def bounded_capacity(capacity, observation, *, factory_author=False):
    """Apply measured host pressure after support and review reservations."""
    if (not isinstance(capacity, dict) or not isinstance(observation, dict)
            or observation.get("state") not in ("red", "amber", "green")
            or type(observation.get("max_add")) is not int or observation["max_add"] < 0):
        raise ValueError("Invalid host observation")
    if not factory_author and any(k in observation for k in ("model_only", "model_gib")):
        raise ValueError("Measured author-only headroom cannot admit legacy or heavy work")
    active, ceiling = capacity.get("active_authors", 0), capacity.get("author_cap")
    if type(active) is not int or type(ceiling) is not int or min(active, ceiling) < 0:
        raise ValueError("Invalid slot count")
    extra = observation["max_add"] if observation["state"] == "green" else 0
    if factory_author or ("floor_gib" in observation and observation["state"] == "green"):
        extra = _model_slots(observation)
    return {**capacity, "author_cap": min(ceiling, active + extra)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("active", "limit", "queue"):
        parser.add_argument("--" + name, type=int, required=True)
    parser.add_argument("--green-streak", type=int, default=0)
    parser.add_argument("--reserve-gib", type=float, default=0,
                        help="Additional pending costs beyond the safety floor from flow.json")
    parser.add_argument("--disk-root", default=".")
    for name in ("cpu", "ram-gib", "disk-gib", "commit-free-gib"):
        parser.add_argument("--" + name, type=float)
    parser.add_argument("--quota-error", action="store_true")
    parser.add_argument("--hold", action="store_true")
    a = parser.parse_args()
    try:
        cpu, ram = a.cpu, a.ram_gib
        if (cpu is None) != (ram is None):
            raise ValueError("Supply both CPU and RAM or neither")
        commit = a.commit_free_gib
        if cpu is None:
            if commit is not None:
                raise ValueError("Do not override live commit headroom")
            cpu, ram, commit = windows_sample()
        disk = a.disk_gib if a.disk_gib is not None else shutil.disk_usage(a.disk_root).free / 2**30
        print(json.dumps(evaluate(cpu, ram, disk, a.queue, a.active, a.limit, a.green_streak,
                                  a.reserve_gib, a.quota_error, a.hold, commit_free_gib=commit)))
    except (OSError, ValueError) as exc:
        print(json.dumps(dict(state="hold", max_add=0, green_streak=0, reason=str(exc))))
        raise SystemExit(1)


if __name__ == "__main__":
    main()

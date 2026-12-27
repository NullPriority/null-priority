"""Read-only admission limit for Null Priority work. This never launches workers."""
import argparse
import ctypes
import json
import math
import os
import shutil
import time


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
    return 100 * (1 - (idle2 - idle) / (total2 - total)), memory[2] / 2**30


def evaluate(cpu, ram, disk, queue, active, limit, streak, reserve=0, quota=False, hold=False):
    """The legacy and heavy process floor remains 8 GiB after reservations."""
    return _evaluate(cpu, ram, disk, queue, active, limit, streak, reserve, quota, hold, 8)


def _evaluate(cpu, ram, disk, queue, active, limit, streak, reserve, quota, hold, floor):
    if (not all(math.isfinite(n) and n >= 0 for n in (cpu, ram, disk, reserve))
            or cpu > 100 or min(active, limit, queue, streak) < 0 or limit > 129):
        raise ValueError("Invalid load sample or count")
    available = ram - reserve
    if quota or available < 5 or cpu > 90 or queue > 75 or disk < 25:
        state = "red"
    elif hold or available < floor or cpu >= 80 or queue > 40:
        state = "amber"
    else:
        state = "green"
    streak = streak + 1 if state == "green" else 0
    return dict(state=state, hold=hold, green_streak=streak, cpu_pct=round(cpu, 1),
                available_gib=round(ram, 2), after_reserve_gib=round(available, 2),
                disk_gib=round(disk, 1), queue=queue, active=active, limit=limit,
                max_add=min(2, max(0, limit - active)) if streak >= 2 else 0)


def evaluate_model(cpu, ram, disk, queue, active, limit, streak, reserve, model_gib, quota, hold):
    """Project bounded author overhead. Keep full precision for admission replay."""
    if (any(type(n) is not int or n < 0 for n in (queue, active, limit, streak)) or limit > 129
            or any(type(n) not in (int, float) or not math.isfinite(n) or n < 0
                   for n in (cpu, ram, disk, reserve, model_gib))
            or not model_gib or type(quota) is not bool or type(hold) is not bool):
        raise ValueError("Invalid measured author overhead or host sample")
    slots = max(0, limit - active)
    while slots > 1 and ram - (reserve + slots * model_gib) < 6:
        slots -= 1
    projected = reserve + max(1, slots) * model_gib
    sample = _evaluate(cpu, ram, disk, queue, active, limit, streak, projected, quota, hold, 6)
    sample.update(cpu_pct=cpu, available_gib=ram, disk_gib=disk, quota=quota,
                  reserve_gib=reserve, model_gib=model_gib, after_reserve_gib=ram - projected,
                  model_only=ram - projected < 8,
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
        checked = evaluate_model(cpu, observation.get("available_gib"), disk, queue, active, limit,
                                 streak - 1, observation.get("reserve_gib"), observation.get("model_gib"),
                                 observation.get("quota"), observation["hold"])
        if checked["state"] != "green" or any(observation.get(k) != v for k, v in checked.items()):
            raise ValueError("Invalid projected model capacity")
        return checked["model_max_add"]
    # Recheck measured headroom after model reservations. A slot estimate
    # cannot override host pressure, quota or actual native limits.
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
    if factory_author:
        extra = _model_slots(observation)
    return {**capacity, "author_cap": min(ceiling, active + extra)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("active", "limit", "queue"):
        parser.add_argument("--" + name, type=int, required=True)
    parser.add_argument("--green-streak", type=int, default=0)
    parser.add_argument("--reserve-gib", type=float, default=0)
    parser.add_argument("--disk-root", default=".")
    for name in ("cpu", "ram-gib", "disk-gib"):
        parser.add_argument("--" + name, type=float)
    parser.add_argument("--quota-error", action="store_true")
    parser.add_argument("--hold", action="store_true")
    a = parser.parse_args()
    try:
        cpu, ram = a.cpu, a.ram_gib
        if (cpu is None) != (ram is None):
            raise ValueError("Supply both CPU and RAM or neither")
        if cpu is None:
            cpu, ram = windows_sample()
        disk = a.disk_gib if a.disk_gib is not None else shutil.disk_usage(a.disk_root).free / 2**30
        print(json.dumps(evaluate(cpu, ram, disk, a.queue, a.active, a.limit, a.green_streak,
                                  a.reserve_gib, a.quota_error, a.hold)))
    except (OSError, ValueError) as exc:
        print(json.dumps(dict(state="hold", max_add=0, green_streak=0, reason=str(exc))))
        raise SystemExit(1)


if __name__ == "__main__":
    main()

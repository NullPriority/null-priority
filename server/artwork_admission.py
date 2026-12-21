"""Bound image work by measured host headroom, independently of account capacity."""
from __future__ import annotations

import asyncio
import ctypes
import os
from pathlib import Path
import shutil
from time import monotonic


class HostSampler:
    def __init__(self, directory):
        self.directory = directory
        self.previous = None

    def __call__(self):
        if os.name == "nt":
            kernel = ctypes.windll.kernel32
            memory = (ctypes.c_ulonglong * 8)()
            memory[0] = ctypes.sizeof(memory)
            idle, system, user = (ctypes.c_ulonglong() for _ in range(3))
            if not kernel.GlobalMemoryStatusEx(ctypes.byref(memory)) or not kernel.GetSystemTimes(
                ctypes.byref(idle), ctypes.byref(system), ctypes.byref(user)
            ):
                raise OSError("Host resource sample unavailable")
            available = memory[2]
            counters = idle.value, system.value + user.value
        else:
            lines = Path("/proc/meminfo").read_text(encoding="ascii").splitlines()
            available = int(next(line for line in lines if line.startswith("MemAvailable:")).split()[1]) * 1024
            values = list(map(int, Path("/proc/stat").read_text(encoding="ascii").splitlines()[0].split()[1:9]))
            counters = values[3], sum(values)
        prior, self.previous = self.previous, counters
        cpu = None
        if prior and counters[1] > prior[1]:
            cpu = 1 - (counters[0] - prior[0]) / (counters[1] - prior[1])
        return available / 2**30, shutil.disk_usage(self.directory).free / 2**30, cpu


class AdaptiveAdmission:
    """Re-evaluate between jobs. Never interrupt in-flight renders to reduce load."""

    def __init__(self, capacity, directory):
        self.ceiling = min(capacity, 12, max(2, os.cpu_count() or 2))
        self.limit = min(4, self.ceiling)
        self.sample = HostSampler(directory)
        self.refresh_at = 0.0
        self.backoff_until = 0.0
        self.running = 0
        self.changed = asyncio.Condition()

    def congestion(self):
        self.limit = max(1, self.limit // 2)
        self.backoff_until = monotonic() + 30

    def refresh(self):
        now = monotonic()
        if now < self.refresh_at:
            return
        self.refresh_at = now + 5
        try:
            ram, disk, cpu = self.sample()
        except (OSError, ValueError, IndexError, StopIteration, AttributeError):
            self.limit = min(self.limit, 2)
            return
        if ram < 4 or disk < 5 or (cpu is not None and cpu > .9):
            self.congestion()
        elif ram < 8 or disk < 15 or (cpu is not None and cpu > .75):
            self.limit = min(self.limit, 3)
        elif cpu is not None and now >= self.backoff_until:
            self.limit = min(self.limit + 1, self.ceiling, max(1, int(ram - 4)))

    async def __aenter__(self):
        async with self.changed:
            while True:
                self.refresh()
                if self.running < self.limit:
                    self.running += 1
                    return self
                try:
                    await asyncio.wait_for(self.changed.wait(), 5)
                except TimeoutError:
                    pass

    async def __aexit__(self, *_):
        async with self.changed:
            self.running -= 1
            self.changed.notify_all()

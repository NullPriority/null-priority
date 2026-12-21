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


# Provider operations mostly wait for remote work. Local fitting, OCR and
# persistence have independent budgets and must not set the remote ceiling.
BASELINE_RENDERS = 200
MAX_RENDERS = 500


class AdaptiveAdmission:
    """Re-evaluate between jobs. Never interrupt in-flight renders to reduce load."""

    def __init__(self, capacity, directory):
        self.ceiling = min(capacity, MAX_RENDERS)
        self.baseline = min(BASELINE_RENDERS, self.ceiling)
        self.limit = self.baseline
        self.completions = 0
        self.errors = 0
        self.proofs_pending = 0
        self.sample = HostSampler(directory)
        self.admitted_since_sample = 0
        self.refresh_at = 0.0
        self.backoff_until = 0.0
        self.running = 0
        self.changed = asyncio.Condition()

    def congestion(self):
        now = monotonic()
        # A single burst of simultaneous failures should cause one reduction.
        if now >= self.backoff_until:
            self.limit = max(1, self.limit // 2)
        self.backoff_until = now + 30
        self.completions = self.errors = 0

    def refresh(self):
        now = monotonic()
        # Check headroom during a large first wave, before the normal timer expires.
        if now < self.refresh_at and self.admitted_since_sample < 10:
            return
        self.admitted_since_sample = 0
        self.refresh_at = now + 5
        try:
            ram, disk, cpu = self.sample()
        except (OSError, ValueError, IndexError, StopIteration, AttributeError):
            self.limit = min(self.limit, 2)
            return
        if ram < 4 or disk < 5:
            self.congestion()
            self.limit = min(self.limit, max(1, int(min(ram, disk))))
        elif self.proofs_pending >= 16 or self.errors >= 3 or (cpu is not None and cpu > .9):
            self.congestion()
        elif now >= self.backoff_until and cpu is not None and cpu <= .75 and disk >= 15:
            if self.limit < self.baseline:
                self.limit = min(self.baseline, self.limit + 25)
            elif (self.completions >= 10 and self.running >= self.limit - 1
                  and ram >= 8 and not self.proofs_pending and not self.errors):
                self.limit = min(self.ceiling, self.limit + 25)
                self.completions = 0
        self.errors = 0

    async def __aenter__(self):
        async with self.changed:
            while True:
                self.refresh()
                if self.running < self.limit:
                    self.running += 1
                    self.admitted_since_sample += 1
                    return self
                try:
                    await asyncio.wait_for(self.changed.wait(), 5)
                except TimeoutError:
                    pass

    async def __aexit__(self, exc_type, *_):
        async with self.changed:
            self.running -= 1
            if exc_type is None:
                self.completions += 1
            elif issubclass(exc_type, (TimeoutError, OSError, RuntimeError)):
                self.errors += 1
                if self.errors >= 3:
                    self.congestion()
            self.changed.notify(1)

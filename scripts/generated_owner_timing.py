"""Execution-local measurements. These never supply an identity or authorize reuse."""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from pathlib import Path
import time
import uuid


_CURRENT = ContextVar("generated_owner_timing", default=None)


class OwnerTiming:
    def __init__(self):
        self.started = self.mark = time.monotonic()
        self.phase = "dispatch"
        self.seconds = Counter()
        self.calls = Counter()
        self.byte_counts = Counter()
        self.identity = None
        self.execution_id = uuid.uuid4().hex

    def switch(self, name):
        stop = time.monotonic()
        self.seconds[self.phase] += stop - self.mark
        self.mark = stop
        self.phase = name

    def summary(self):
        self.switch("complete")
        return {
            "execution_id": self.execution_id,
            "wall_seconds": round(self.mark - self.started, 6),
            "phase_seconds": {k: round(t, 6) for k, t in sorted(self.seconds.items())},
            "calls": dict(self.calls),
            "bytes": dict(self.byte_counts),
        }


@contextmanager
def phase(name):
    current = _CURRENT.get()
    if current is None:
        yield
        return
    previous = current.phase
    current.calls[name] += 1
    current.switch(name)
    try:
        yield
    finally:
        current.switch(previous)


def measured(name):
    def decorator(function):
        @wraps(function)
        def call(*args, **kwargs):
            label = name
            if name == "owner_command":
                label = "validation" if args[0].startswith("check:") else "generation"
            with phase(label):
                result = function(*args, **kwargs)
                current = _CURRENT.get()
                if current and name == "identity" and current.identity is None:
                    current.identity = result
                return result
        return call
    return decorator


def byte_count(label, path: Path):
    current = _CURRENT.get()
    if current is not None:
        current.byte_counts[label] += path.stat().st_size


@contextmanager
def measured_lease(lease):
    from contextlib import ExitStack

    with ExitStack() as stack:
        with phase("lease_wait"):
            stack.enter_context(lease)
        yield


def trace_owner(function):
    @wraps(function)
    def execute(*args, **kwargs):
        meter = OwnerTiming()
        token = _CURRENT.set(meter)
        try:
            result = function(*args, **kwargs)
            result["timing"] = meter.summary()
            if meter.identity is not None:
                identity = meter.identity
                result["input_summary"] = {
                    "manifest": identity.manifest_fingerprint,
                    "database": identity.database_fingerprint,
                    "dependencies": dict(identity.dependency_output_fingerprints),
                    "source_count": len(identity.source_entries),
                }
            return result
        finally:
            _CURRENT.reset(token)
    return execute

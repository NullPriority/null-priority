"""Execution-local measurements. These never supply an identity or authorize reuse."""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from functools import partial, wraps
from pathlib import Path
import time
import uuid

from scripts.tooling_io import write_json


_CURRENT = ContextVar("generated_owner_timing", default=None)


class OwnerTiming:
    def __init__(self):
        self.started_ns = time.time_ns()
        self.started = self.mark = time.monotonic()
        self.phase = "dispatch"
        self.seconds = Counter()
        self.calls = Counter()
        self.byte_counts = Counter()
        self.identity = None
        self.execution_id = uuid.uuid4().hex
        self.source = self.failure_phase = None
        self.links = {}

    def switch(self, name):
        stop = time.monotonic()
        self.seconds[self.phase] += stop - self.mark
        self.mark = stop
        self.phase = name

    def summary(self):
        self.switch(self.phase)
        return {
            "execution_id": self.execution_id,
            "wall_seconds": round(self.mark - self.started, 6),
            "phase_seconds": {k: round(t, 6) for k, t in sorted(self.seconds.items())},
            "calls": dict(self.calls),
            "bytes": dict(self.byte_counts),
        }

    def emit(self, root, owner, operation, status, *, reason=None):
        """An interrupted writer leaves an unknown result, never an inferred success."""
        try:
            directory = root.resolve() / "local/generated-owner-timing"
            path = directory / (self.execution_id + ".json")
            if path.resolve() != path:
                return
            summary = self.summary()
            if status == "unknown":
                summary["wall_seconds"] = None
            write_json(path, {
                "schema_version": 1, "authoritative": False, "operation": operation,
                "owner": owner, "source_commit": self.source, "status": status, "reason": reason,
                "started_ns": self.started_ns, "finished_ns": None if status == "unknown" else time.time_ns(),
                "input_fingerprint": self.identity.fingerprint if self.identity is not None else None,
                "failure_phase": self.failure_phase, "validation_ids": self.links,
                **summary,
            }, atomic=True)
        except Exception:
            # Diagnostics must never change a successful run or mask its original error.
            pass


def source_commit(source):
    current = _CURRENT.get()
    if current is not None:
        current.source = source


def link_envelope(receipt):
    current = _CURRENT.get()
    if current is not None and isinstance(receipt.get("validation"), dict):
        current.links[receipt["owner"]] = receipt["validation"].get("execution_id")


def deferred(root, owner, reason):
    OwnerTiming().emit(root, owner, "owner", "deferred", reason=reason)


@contextmanager
def _trace(root, owner, operation):
    from scripts.generated_owner_cache import OwnerCacheBusy

    meter = OwnerTiming()
    token = _CURRENT.set(meter)
    try:
        meter.emit(root, owner, operation, "unknown")
        yield meter
    except BaseException as exc:
        meter.failure_phase = meter.failure_phase or meter.phase
        status = "failed"
        if isinstance(exc, (KeyboardInterrupt, InterruptedError, SystemExit)):
            status = "interrupted"
        elif isinstance(exc, OwnerCacheBusy) or (
            len(exc.args) == 1 and type(exc.args[0]) is str and exc.args[0] == "owner_budget_reached_cache_miss"
        ):
            status = "deferred"
        meter.emit(root, owner, operation, status, reason=type(exc).__name__)
        raise
    else:
        status = "deferred" if operation == "history_refresh" and not meter.links else "success"
        meter.emit(root, owner, operation, status)
    finally:
        _CURRENT.reset(token)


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
    except BaseException:
        current.failure_phase = current.failure_phase or name
        raise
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


def trace_owner(root):
    return partial(_trace_owner, root)


def _trace_owner(root, function):
    @wraps(function)
    def execute(*args, **kwargs):
        owner = args[0] if args else kwargs["owner"]
        with _trace(root(), owner, "owner") as meter:
            result = function(*args, **kwargs)
            link_envelope(result)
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
    return execute


def trace_history(function):
    @wraps(function)
    def execute(specs, *, root, database):
        with _trace(root, None, "history_refresh"):
            return function(specs, root=root, database=database)
    return execute

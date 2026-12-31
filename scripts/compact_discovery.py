"""Reuse test dependency discovery, never closure decisions, from a verified local report.

This accelerator is private to the Git repository. CI, standalone checks and
unverified writes discover from source. The primary result remains the current
report and every resolution and shard is recomputed, including on a cache hit.
"""
from __future__ import annotations

from collections import defaultdict
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import sys
import subprocess
from tempfile import NamedTemporaryFile

from scripts.compact_ci_dependencies import (
    DependencySourceScope,
    DynamicSite,
    Provenance,
    Requirement,
    discover_module_requirements,
)


def _digest(value) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _implementation() -> str:
    here = Path(__file__).resolve().parents[1]
    dependencies = (
        "scripts/compact_ci_dependencies.py", "scripts/compact_ci_report.py",
        "scripts/compact_discovery.py", "scripts/source_syntax.py",
        "scripts/tooling_io.py", "scripts/update_compact_ci_dependencies.py",
        "quorune/util.py",
    )
    return _digest([sys.version, sys.platform, sys.implementation.cache_tag,
                    [(name, sha256((here / name).read_bytes()).hexdigest()) for name in dependencies]])


class _Inputs(DependencySourceScope):
    """Include failed probes, even for support files shared by many tests."""

    def __init__(self, index):
        super().__init__()
        self.index = index
        self.unstable = set()
        self.probes: set[Path] = set()
        self._dependencies = {}

    def _observe(self, path):
        self.probes.add(path)
        if path != self.index.root and path not in self.unstable:
            try:
                relative = path.relative_to(self.index.root).as_posix()
                _facts(self.index.root, relative, self.index.files)
            except (OSError, ValueError, RuntimeError):
                self.unstable.add(path)

    def resolved(self, path):
        self._observe(path)
        return super().resolved(path)

    def is_file(self, path):
        self._observe(path)
        return super().is_file(path)

    def _trace(self, key, action):
        if key in self._dependencies:
            self.probes.update(self._dependencies[key])
            return action()
        outer = self.probes
        self.probes = set()
        try:
            result = action()
            self._dependencies[key] = frozenset(self.probes)
            return result
        finally:
            outer.update(self.probes)
            self.probes = outer

    def support_imports(self, path, *, root):
        analyze = super().support_imports
        return self._trace(("imports", path, root), lambda: analyze(path, root=root))

    def environments(self, parsed, *, root):
        analyze = super().environments
        return self._trace(("environment", parsed.tree, root), lambda: analyze(parsed, root=root))


def _facts(root: Path, relative: str, memo: dict) -> str:
    if relative in memo:
        return memo[relative]
    path = root / relative
    if not path.is_relative_to(root):
        raise ValueError("External dependency path")
    if (not relative or "\\" in relative or ":" in relative or ".." in Path(relative).parts
            or path.relative_to(root).as_posix() != relative or path.resolve() != path):
        raise ValueError("Unstable dependency path")
    try:
        if path.exists() and not path.is_file():
            raise ValueError("Dependency is not an ordinary file")
        with path.open("rb") as stream:
            result = file_digest(stream, "sha256").hexdigest()
    except FileNotFoundError:
        result = "absent"
    memo[relative] = result
    return result


def _row_digest(requirements):
    return _digest([r.to_dict() for r in sorted(requirements)])


class DiscoveryIndex:
    """A single previous report, with an atomic host-local dependency index.

    The index contains locations and content digests. Never deserialize a
    code object or reuse a resolved card, a verdict or a full-owner envelope.
    """

    def __init__(self, directory: Path, output: Path, root: Path):
        self.root = root.resolve()
        self.directory = directory
        self.output = output
        self.policy = _implementation()
        self.key = _digest([str(self.root), self.policy])
        self.sources = _Inputs(self)
        self.old = {}
        self.witnesses = {}
        self.declared = {}
        self.files = {}
        self.next = {}
        self.hits = 0
        self.misses = 0
        self._load()

    @property
    def path(self):
        return self.directory / (self.key + ".json")

    def _load(self):
        from scripts.compact_ci_report import load_dependency_report

        try:
            if self.path.resolve() != self.path or self.output.resolve() != self.output:
                return
            if not self.path.is_file() or self.path.stat().st_size > 64 * 1024 * 1024:
                return
            prior = json.loads(self.path.read_bytes())
            data = prior["data"]
            if (prior["digest"] != _digest(data) or data["scope"] != self.key
                    or not isinstance(data["modules"], dict)
                    or sha256(self.output.read_bytes()).hexdigest() != data["report"]):
                return
            report = load_dependency_report(self.output)
            if report["closed"] is not True or sha256(self.output.read_bytes()).hexdigest() != data["report"]:
                return
            static = defaultdict(list)
            declared = defaultdict(set)
            for row in report["requirement_provenance"]:
                if row["provenance"]["module"] not in data["modules"]:
                    continue
                origin = Provenance(**row["provenance"])
                if row["discovery"] == "static":
                    static[origin.module].append(Requirement(row["kind"], row["value"], "static", origin))
                elif row["discovery"] == "declared":
                    declared[origin.module].add(origin)
                else:
                    return
            self.declared = declared
            self.old = data["modules"]
            self.witnesses = static
        except (OSError, AttributeError, ValueError, KeyError, TypeError, RecursionError, RuntimeError):
            # Includes missing/truncated metadata and old or damaged reports.
            return

    def _matches(self, module, entry, declared_sites):
        try:
            observed = entry["files"]
            if not isinstance(observed, dict) or f"tests/{module}.py" not in observed:
                return False
            if any(_facts(self.root, name, self.files) != value for name, value in observed.items()):
                return False
            sites = [site for site in declared_sites if site[0] in observed]
            # Only the call locations survive. Current declarations still have
            # to resolve through the current fixture index and shard policy.
            dynamic = tuple(DynamicSite(**row) for row in entry["dynamic"])
            locations = {Provenance(s.module, s.source, s.symbol, s.line) for s in dynamic}
            return (locations == self.declared.get(module, set())
                    and all((s.source, s.symbol) in declared_sites for s in dynamic)
                    and entry["sites"] == _digest(sorted(sites))
                    and entry["facts"] == _row_digest(self.witnesses.get(module, ())))
        except (KeyError, ValueError, TypeError, OSError, RuntimeError):
            return False

    def discover(self, module, declared_sites):
        entry = self.old.get(module)
        if entry is not None and self._matches(module, entry, declared_sites):
            self.hits += 1
            self.next[module] = entry
            dynamic = tuple(DynamicSite(**row) for row in entry["dynamic"])
            return tuple(self.witnesses.get(module, ())), dynamic, ()
        self.misses += 1
        self.sources.probes = set()
        self.sources._observe(self.root / "tests" / f"{module}.py")
        rows, dynamic, errors = discover_module_requirements(
            module, root=self.root, sources=self.sources, declared_sites=declared_sites
        )
        if (not errors and not self.sources.unstable.intersection(self.sources.probes)
                and all((s.source, s.symbol) in declared_sites for s in dynamic)
                and all(row.discovery == "static" for row in rows)):
            try:
                files = {}
                for path in self.sources.probes - {self.root}:
                    name = path.relative_to(self.root).as_posix()
                    files[name] = _facts(self.root, name, self.files)
                sites = [s for s in declared_sites if s[0] in files]
                self.next[module] = {
                    "files": files, "facts": _row_digest(rows), "sites": _digest(sorted(sites)),
                    "dynamic": [site.to_dict() for site in dynamic],
                }
            except (OSError, RuntimeError, ValueError):
                pass  # External or redirected file. Always rediscover this module.
        return rows, dynamic, errors

    def validate(self) -> None:
        checked = {}
        if (self.policy != _implementation()
                or any(_facts(self.root, path, checked) != value for path, value in self.files.items())):
            raise ValueError("Compact discovery inputs changed during validation")

    def publish(self, compressed: bytes) -> bool:
        """Publish only after the complete producer verified its current bytes."""
        temp = None
        try:
            self.validate()
            if (self.directory.resolve() != self.directory or self.output.resolve() != self.output
                    or self.output.read_bytes() != compressed):
                return False
            data = {"scope": self.key, "report": sha256(compressed).hexdigest(), "modules": self.next}
            self.directory.mkdir(exist_ok=True, parents=True)
            with NamedTemporaryFile(dir=self.directory, delete=False, mode="w", encoding="utf-8") as out:
                temp = Path(out.name)
                json.dump({"data": data, "digest": _digest(data)}, out, sort_keys=True, separators=(",", ":"))
            temp.replace(self.path)
            return True
        except OSError:
            return False
        finally:
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass


def local_discovery(root: Path, output: Path) -> DiscoveryIndex | None:
    """Never consume a local acceleration record as a hosted check."""
    if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS") or os.environ.get("QUORUNE_COLD_DISCOVERY"):
        return None
    from scripts.generated_owner_cache import repository_owner_cache_root
    try:
        directory = repository_owner_cache_root(root=root) / "compact-discovery-v1"
        if directory.resolve() != directory:
            return None
        return DiscoveryIndex(directory, output, root)
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError):
        return None

#!/usr/bin/env python3
"""Bounded, read-only source census and conservative Python review candidates.

Python 3.12 standard library only. This does not establish semantic equivalence,
dead code, runtime dependency safety, or Rust structural similarity.
"""

from __future__ import annotations

import argparse
import ast
import collections
import datetime
import fnmatch
import hashlib
import io
import json
import os
from pathlib import Path, PureWindowsPath
import stat
import subprocess
import sys
import tempfile
import tokenize


DEFAULTS = {
    "generated": [], "vendor": ["vendor/**", "third_party/**", "**/vendor/**"],
    "tests": ["tests/**", "**/tests/**", "test_*.py", "**/test_*.py", "**/*_test.py"],
    "tools": ["scripts/**", "tools/**"], "exclude": [], "module_roots": [".", "src"],
    "min_statements": 4, "min_function_lines": 8, "max_files": 20000,
    "max_file_bytes": 1048576, "max_total_bytes": 67108864,
    "max_ast_nodes": 100000, "max_functions": 50000, "max_import_edges": 100000,
    "max_candidates": 200, "max_hotspots": 50, "max_issues": 1000,
}
CEILINGS = {
    "min_statements": 10000, "min_function_lines": 100000, "max_files": 100000,
    "max_file_bytes": 8388608, "max_total_bytes": 536870912,
    "max_ast_nodes": 500000, "max_functions": 200000, "max_import_edges": 500000,
    "max_candidates": 1000, "max_hotspots": 500, "max_issues": 5000,
}
EXCLUDED_DIRS = {".git", ".venv", "venv", "target", "node_modules", "__pycache__",
                 ".cache", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
CATEGORIES = ("authored-production", "tests", "tools", "generated", "vendor")
ROLE_ORDER = {role: index for index, role in enumerate(CATEGORIES)}
MEMBER_LIMIT = 30
LIMITATIONS = [
    "Physical/nonblank lines are not logical SLOC; classification is per file.",
    "Rust cfg(test) items within production files are not separated or parsed.",
    "Generated markers are hints; only configured generated patterns are authoritative.",
    "AST body and local-rename shape matches are review candidates, not semantic equivalence.",
    "Body fingerprints omit signatures/decorators but retain docstrings and literal values.",
    "The import graph is a conservative authored-Python graph, not a runtime dependency graph.",
    "This supplemental, ephemeral graph does not replace the repository's architecture audit or policy checks.",
    "Conditional/function-local imports are included; dynamic imports and environment resolution are not modeled.",
    "Rust structural/clone/module analysis requires separately configured tools such as jscpd, ast-grep, or cargo-modules.",
    "The before/after snapshot check detects observed changes; it is not an atomic filesystem snapshot.",
    "Safe source opens require POSIX descriptor APIs; use Linux or WSL, not native Windows.",
]


class AuditError(Exception):
    """Visible setup or bounded-read failure."""


class Issues:
    def __init__(self, limit):
        self.limit, self.items, self.total = limit, [], 0
        self.counts = collections.Counter()

    def add(self, code, path=None, **details):
        self.total += 1
        self.counts[code] += 1
        if len(self.items) < self.limit:
            self.items.append({"code": code, **({"path": path} if path else {}), **details})

    def report(self):
        return {"total": self.total, "dropped": self.total - len(self.items),
                "counts": dict(self.counts), "items": self.items}


def config_from(path):
    config = {k: list(v) if isinstance(v, list) else v for k, v in DEFAULTS.items()}
    if not path:
        return config
    with open(path, "rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise AuditError("config exceeds 64 KiB")
    supplied = json.loads(raw)
    if not isinstance(supplied, dict) or supplied.keys() - DEFAULTS.keys():
        raise AuditError("config must be an object containing only documented keys")
    for key, value in supplied.items():
        if key in CEILINGS:
            if type(value) is not int or not 1 <= value <= CEILINGS[key]:
                raise AuditError(f"{key} must be an integer from 1 to {CEILINGS[key]}")
            config[key] = value
        else:
            if (not isinstance(value, list) or len(value) > 200 or
                    any(not isinstance(p, str) or not p or len(p) > 500 or
                        p.startswith("/") or ".." in p.split("/") or "\\" in p for p in value)):
                raise AuditError(f"{key} must contain bounded relative POSIX patterns")
            if key == "module_roots" and (not value or any(any(c in p for c in "*?[]") for p in value)):
                raise AuditError("module_roots must be nonempty relative directories, not glob patterns")
            config[key] = value if key == "module_roots" else config[key] + value
    return config


def git(root, *args, allowed=(0,)):
    # Optional locks and fsmonitor are disabled; stdout is bounded before loading.
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        result = subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false",
                                 "-C", str(root), *args], stdout=output, stderr=errors,
                                timeout=30, check=False)
        if result.returncode not in allowed:
            raise AuditError(f"git {args[0]} failed (exit {result.returncode})")
        if output.tell() > 8388608:
            raise AuditError("git output exceeds 8 MiB; audit stopped")
        output.seek(0)
        return output.read()


def paths_from_git(root, include_untracked, config):
    tracked = set(os.fsdecode(p) for p in git(root, "ls-files", "--cached", "-z").split(b"\0") if p)
    untracked = set()
    if include_untracked:
        untracked = {os.fsdecode(p) for p in git(root, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0") if p}
    eligible, excluded = [], 0
    for path in sorted(tracked | untracked):
        if not path.endswith((".py", ".rs")):
            continue
        if EXCLUDED_DIRS.intersection(path.split("/")[:-1]) or matches(path, config["exclude"]):
            excluded += 1
        else:
            eligible.append(path)
    return eligible, tracked, excluded


def paths_in_scope(paths, scopes):
    for scope in scopes:
        if (any(part in ("", ".", "..") for part in scope.split("/")) or
                PureWindowsPath(scope).drive or "\\" in scope or
                any(ord(char) < 32 or ord(char) == 127 for char in scope)):
            raise AuditError(f"unsafe --path {scope!r}; use a repository-relative POSIX file or directory")
    selected, matched = [], set()
    for path in paths:
        candidate = path
        in_scope = False
        while candidate:
            if candidate in scopes:
                matched.add(candidate)
                in_scope = True
            candidate = candidate.rpartition("/")[0]
        if in_scope:
            selected.append(path)
    if missing := scopes - matched:
        choices = ", ".join(repr(path) for path in sorted(missing))
        raise AuditError(f"--path matched no eligible source files: {choices}")
    return selected


def git_snapshot(root, include_untracked):
    head = git(root, "rev-parse", "--verify", "--quiet", "HEAD", allowed=(0, 1)).decode().strip() or None
    raw = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=" + ("all" if include_untracked else "no"))
    entries, dirty, index = raw.split(b"\0"), [], 0
    while index < len(entries) and entries[index]:
        entry = entries[index]
        index += 1
        code, path = entry[:2].decode("ascii"), os.fsdecode(entry[3:])
        original = None
        if "R" in code or "C" in code:
            original = os.fsdecode(entries[index])
            index += 1
        if path.endswith((".py", ".rs")) or (original and original.endswith((".py", ".rs"))):
            dirty.append({"status": code, "path": path, **({"original_path": original} if original else {})})
    return {"head": head, "dirty_source_paths": dirty}


def matches(path, patterns):
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def category(path, config):
    for role in ("generated", "vendor", "tests", "tools"):
        if matches(path, config[role]):
            return role
    return "authored-production"


def read_source(root, relative, limit):
    """Open every component without following symlinks, and reject special files."""
    parts = relative.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise AuditError("unsafe source path")
    descriptors = []
    try:
        descriptors.append(os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW))
        for part in parts[:-1]:
            descriptors.append(os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                       dir_fd=descriptors[-1]))
        descriptor = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                             dir_fd=descriptors[-1])
        descriptors.append(descriptor)
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise AuditError("source is not a regular file")
        if before.st_size > limit:
            raise AuditError("source exceeds byte limit")
        chunks, remaining = [], limit + 1
        while remaining:
            chunk = os.read(descriptor, min(65536, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data, after = b"".join(chunks), os.fstat(descriptor)
        if len(data) > limit:
            raise AuditError("source exceeds byte limit")
        identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        if identity(before) != identity(after) or len(data) != after.st_size:
            raise AuditError("source changed while reading")
        return data
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def digest_body(body, renames=None):
    """Iterative AST serialization preserves fields and constants, not positions."""
    digest, pending = hashlib.sha256(), [body]
    while pending:
        value = pending.pop()
        if isinstance(value, ast.AST):
            token = "AST:" + type(value).__name__
            fields = list(ast.iter_fields(value))
            pending.append("END_AST")
            for field, child in reversed(fields):
                if renames and isinstance(value, ast.Name) and field == "id":
                    child = renames.get(child, child)
                pending.extend((child, "FIELD:" + field))
        elif isinstance(value, list):
            token = "LIST:" + str(len(value))
            pending.extend(reversed(value))
        else:
            token = type(value).__name__ + ":" + repr(value)
        encoded = token.encode("utf-8", "backslashreplace")
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)
    return digest.hexdigest()


def local_renames(node):
    # Skip scope/binding constructs requiring a real symbol table. Callee names,
    # attributes, keyword names and external identifiers always remain intact.
    excluded = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda,
                ast.Global, ast.Nonlocal, ast.Import, ast.ImportFrom, ast.ExceptHandler,
                ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.Match)
    nodes = [n for statement in node.body for n in ast.walk(statement)]
    if any(isinstance(n, excluded) for n in nodes):
        return None
    args = node.args
    names = [a.arg for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]]
    names += [a.arg for a in (args.vararg, args.kwarg) if a]
    names += [n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del))]
    callees = {n.func.id for n in nodes if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    return {name: f"@local:{index}" for index, name in enumerate(dict.fromkeys(names)) if name not in callees}


def module_for(path, roots):
    candidates = []
    for root in roots:
        prefix = "" if root == "." else root.strip("/") + "/"
        if path.startswith(prefix):
            candidates.append((len(prefix), path[len(prefix):-3]))
    if not candidates:
        return None
    stem = max(candidates)[1]
    parts = stem.split("/")
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts) if parts and all(p.isidentifier() for p in parts) else None


def import_targets(node, module, package_file):
    if isinstance(node, ast.Import):
        return {alias.name for alias in node.names}
    package = module.split(".") if package_file else module.split(".")[:-1]
    if node.level:
        if node.level > len(package):
            return set()
        prefix = package[:len(package) - node.level + 1]
        base = ".".join(prefix + ([node.module] if node.module else []))
    else:
        base = node.module or ""
    # A package initializer already executes in its own package. Do not turn
    # that implied ImportFrom base into a self-cycle; explicit Import nodes
    # above still retain their targets, and imported children remain below.
    targets = {base} if base and not (package_file and base == module) else set()
    targets.update(base + "." + a.name for a in node.names if base and a.name != "*")
    return targets


def strongly_connected(graph):
    """Iterative Kosaraju traversal; deep package graphs cannot exhaust recursion."""
    seen, order = set(), []
    for start in sorted(graph):
        if start in seen:
            continue
        seen.add(start)
        pending = [(start, iter(sorted(graph[start])))]
        while pending:
            node, children = pending[-1]
            child = next(children, None)
            if child is None:
                order.append(node)
                pending.pop()
            elif child not in seen:
                seen.add(child)
                pending.append((child, iter(sorted(graph[child]))))
    reverse = {node: set() for node in graph}
    for node, children in graph.items():
        for child in children:
            reverse[child].add(node)
    seen, components = set(), []
    for start in reversed(order):
        if start in seen:
            continue
        pending, component = [start], []
        seen.add(start)
        while pending:
            node = pending.pop()
            component.append(node)
            for child in reverse[node] - seen:
                seen.add(child)
                pending.append(child)
        if len(component) > 1 or start in graph[start]:
            components.append(sorted(component))
    return sorted(components, key=lambda c: (-len(c), c))


class PythonAudit:
    def __init__(self, records, config, issues):
        self.config, self.issues = config, issues
        self.exact, self.renamed = collections.defaultdict(list), collections.defaultdict(list)
        self.functions, self.edges, self.stats = [], {}, collections.Counter()
        candidates = collections.defaultdict(list)
        for record in records:
            if record["language"] == "python" and record["category"] not in ("generated", "vendor"):
                module = module_for(record["path"], config["module_roots"])
                if module:
                    candidates[module].append(record["path"])
        self.modules = {name: paths[0] for name, paths in candidates.items() if len(paths) == 1}
        self.by_path = {path: name for name, path in self.modules.items()}
        for name, paths in candidates.items():
            if len(paths) > 1:
                issues.add("ambiguous_module", module=name, file_count=len(paths))

    def consume(self, record, data):
        path = record["path"]
        self.stats["attempted_files"] += 1
        try:
            tree = ast.parse(data, filename=path)
            if sum(1 for _ in ast.walk(tree)) > self.config["max_ast_nodes"]:
                raise AuditError("AST exceeds node limit")
        except (SyntaxError, ValueError, RecursionError, AuditError) as error:
            self.stats["failed_files"] += 1
            self.issues.add("python_parse_or_limit", path, error=type(error).__name__,
                            line=getattr(error, "lineno", None))
            return
        self.stats["parsed_files"] += 1
        module = self.by_path.get(path)
        pending = [(tree, "", False, False)]
        while pending:
            node, scope, in_function, conditional = pending.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualified = scope + node.name
                self.function(node, record, qualified)
                scope, in_function = qualified + ".", True
            elif isinstance(node, ast.ClassDef):
                scope += node.name + "."
            if isinstance(node, (ast.If, ast.Try, ast.TryStar, ast.For, ast.AsyncFor,
                                 ast.While, ast.With, ast.AsyncWith, ast.Match)):
                conditional = True
            if module and isinstance(node, (ast.Import, ast.ImportFrom)):
                for target in sorted(import_targets(node, module, path.endswith("/__init__.py"))):
                    if target in self.modules:
                        self.edge(module, target, node.lineno, in_function, conditional)
                    else:
                        self.stats["unresolved_import_targets"] += 1
            pending.extend((child, scope, in_function, conditional) for child in reversed(list(ast.iter_child_nodes(node))))

    def function(self, node, record, name):
        self.stats["functions_seen"] += 1
        if len(self.functions) >= self.config["max_functions"]:
            self.stats["functions_dropped"] += 1
            return
        statements = sum(isinstance(n, ast.stmt) for body in node.body for n in ast.walk(body))
        ref = {"path": record["path"], "name": name, "line": node.lineno,
               "end_line": node.end_lineno, "span_lines": node.end_lineno - node.lineno + 1,
               "body_statement_nodes": statements, "category": record["category"]}
        self.functions.append(ref)
        if statements < self.config["min_statements"] or ref["span_lines"] < self.config["min_function_lines"]:
            return
        kind = type(node).__name__
        exact = digest_body(node.body)
        self.exact[(record["category"], kind, exact)].append(ref)
        renames = local_renames(node)
        if renames:
            shape = digest_body(node.body, renames)
            self.renamed[(record["category"], kind, shape)].append((exact, ref))

    def edge(self, source, target, line, in_function, conditional):
        key = (source, target)
        if key not in self.edges:
            if len(self.edges) >= self.config["max_import_edges"]:
                self.stats["import_edges_dropped"] += 1
                return
            self.edges[key] = {"source": source, "target": target, "sites": [], "site_count": 0}
        edge = self.edges[key]
        edge["site_count"] += 1
        if len(edge["sites"]) < 5:
            edge["sites"].append({"line": line, "inside_function": in_function, "conditional": conditional})

    def report(self):
        groups = []
        for (role, kind, digest), members in sorted(self.exact.items()):
            if len(members) > 1:
                groups.append({"kind": "identical_ast_body_candidate", "category": role,
                               "function_kind": kind, "fingerprint": digest, "members": members})
        for (role, kind, digest), entries in sorted(self.renamed.items()):
            if len({e[0] for e in entries}) > 1:
                groups.append({"kind": "local_rename_shape_candidate", "category": role,
                               "function_kind": kind, "fingerprint": digest, "members": [e[1] for e in entries]})
        groups.sort(key=lambda g: (ROLE_ORDER[g["category"]], -len(g["members"]), g["kind"], g["fingerprint"]))
        total_groups = len(groups)
        groups = groups[:self.config["max_candidates"]]
        for group in groups:
            group["member_count"] = len(group["members"])
            group["members_dropped"] = max(0, len(group["members"]) - MEMBER_LIMIT)
            group["members"] = group["members"][:MEMBER_LIMIT]
        graph = {name: set() for name in self.modules}
        for source, target in self.edges:
            graph[source].add(target)
        components = strongly_connected(graph)
        for key in ("functions_dropped", "import_edges_dropped"):
            if self.stats[key]:
                self.issues.add(key, count=self.stats[key])
        hidden = {"candidate_groups": total_groups - len(groups),
                  "candidate_members": sum(g["members_dropped"] for g in groups),
                  "cycle_components": max(0, len(components) - self.config["max_candidates"]),
                  "cycle_members": sum(max(0, len(c) - MEMBER_LIMIT) for c in components[:self.config["max_candidates"]])}
        if any(hidden.values()):
            self.issues.add("report_truncated", **hidden)
        return {"stats": dict(self.stats), "limitations": LIMITATIONS,
                "candidates_total": total_groups, "candidates": groups, "dropped": hidden,
                "function_hotspots": sorted(self.functions, key=lambda f: (ROLE_ORDER[f["category"]], -f["span_lines"], f["path"], f["line"]))[:self.config["max_hotspots"]],
                "function_hotspots_omitted": max(0, len(self.functions) - self.config["max_hotspots"]),
                "import_graph": {"modules": self.modules, "edges": list(self.edges.values()),
                                 "cycle_components_total": len(components),
                                 "cycle_components": [{"modules": c[:MEMBER_LIMIT], "module_count": len(c),
                                                       "modules_dropped": max(0, len(c) - MEMBER_LIMIT)}
                                                      for c in components[:self.config["max_candidates"]]]}}


def reserve_output(output, root):
    output = Path(os.path.abspath(output))
    if any(p.is_symlink() for p in (output, *output.parents)):
        raise AuditError("output path must not contain symlinks")
    if output == root or root in output.parents:
        raise AuditError("output must be outside the audited repository")
    if not output.parent.is_dir():
        raise AuditError("output parent directory must already exist")
    output.mkdir(mode=0o700)  # Existing directories/files are never reused.
    return output


def audit(root, output, config, include_untracked=False, path_scope=()):
    issues = Issues(config["max_issues"])
    before = git_snapshot(root, include_untracked)
    all_paths, tracked, excluded = paths_from_git(root, include_untracked, config)
    scopes = set(path_scope)
    eligible_paths = paths_in_scope(all_paths, scopes) if scopes else all_paths
    output = reserve_output(output, root)
    selected = eligible_paths[:config["max_files"]]
    if len(selected) < len(eligible_paths):
        issues.add("file_limit", omitted=len(eligible_paths) - len(selected))
    records = [{"path": p, "tracked": p in tracked, "language": "python" if p.endswith(".py") else "rust",
                "category": category(p, config), "read_status": "not_read"} for p in selected]
    python = PythonAudit(records, config, issues)
    used, stopped = 0, False
    for record in records:
        path = record["path"]
        try:
            remaining = config["max_total_bytes"] - used
            if remaining <= 0:
                raise AuditError("total byte limit reached")
            data = read_source(root, path, min(config["max_file_bytes"], remaining))
            used += len(data)
            record.update(read_status="read", bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
            encoding = tokenize.detect_encoding(io.BytesIO(data).readline)[0] if path.endswith(".py") else "utf-8"
            source = data.decode(encoding)
            lines = list(io.StringIO(source, newline=None))
            record.update(physical_lines=len(lines), nonblank_lines=sum(bool(line.strip()) for line in lines))
            record["generated_marker_hint"] = any(
                line.lstrip().startswith(("#", "//", "/*", "*")) and
                any(word in line.lower() for word in ("generated by", "auto-generated", "autogenerated", "do not edit"))
                for line in lines[:80])
            if record["language"] == "python" and record["category"] not in ("generated", "vendor"):
                python.consume(record, data)
        except (OSError, AuditError, UnicodeError, SyntaxError) as error:
            record["read_status"] = "failed_or_limited"
            stopped = stopped or (isinstance(error, AuditError) and str(error) == "source changed while reading")
            issues.add("source_read_or_decode", path, error=type(error).__name__,
                       reason=str(error) if isinstance(error, AuditError) else "read/decode failed; source text omitted")
    structure = python.report()
    try:
        after = git_snapshot(root, include_untracked)
        final_paths, _, _ = paths_from_git(root, include_untracked, config)
        if before != after or all_paths != final_paths:
            stopped = True
            issues.add("repository_snapshot_changed")
        for record in records:
            if "sha256" in record:
                try:
                    digest = hashlib.sha256(read_source(root, record["path"], config["max_file_bytes"])).hexdigest()
                    record["recheck_sha256"] = digest
                    if digest != record["sha256"]:
                        raise AuditError("content hash changed")
                except (OSError, AuditError):
                    stopped = True
                    issues.add("source_changed_or_recheck_failed", record["path"])
    except (AuditError, OSError, subprocess.TimeoutExpired) as error:
        after = {"error": type(error).__name__}
        stopped = True
        issues.add("snapshot_recheck_failed", error=type(error).__name__)
    status = "stopped_source_changed" if stopped else "partial" if issues.total else "complete"
    totals = {role: {"files": 0, "read_files": 0, "physical_lines": 0, "nonblank_lines": 0} for role in CATEGORIES}
    for record in records:
        bucket = totals[record["category"]]
        bucket["files"] += 1
        if "physical_lines" in record:
            bucket["read_files"] += 1
            for key in ("physical_lines", "nonblank_lines"):
                bucket[key] += record[key]
    census = {"schema_version": 1, "status": status, "root": str(root),
              "created_utc": datetime.datetime.now(datetime.UTC).isoformat(), "config": config,
              "snapshot_before": before, "snapshot_after": after, "include_untracked": include_untracked,
              "eligible_source_files": len(eligible_paths), "selected_source_files": len(records),
              "excluded_source_files": excluded, "categories": totals, "files": records,
              "issues": issues.report(), "limitations": LIMITATIONS}
    structure.update(schema_version=1, status=status, issues=issues.report())
    scope_summary = [
        "Counts are file-level physical/nonblank lines, not logical SLOC. A complete run is not a code-health pass.",
        f"Eligible source files: {len(eligible_paths)}. Selected: {len(records)}. Explicitly excluded: {excluded}.",
    ]
    limitations = LIMITATIONS
    if scopes:
        out_of_scope = len(all_paths) - len(eligible_paths)
        scope_report = {"path_scope": sorted(scopes), "out_of_scope_source_files": out_of_scope,
                        "repository_eligible_source_files": len(all_paths),
                        "eligible_source_files": len(eligible_paths), "selected_source_files": len(records),
                        "excluded_source_files": excluded}
        limitations = [*LIMITATIONS, "Structural findings and import edges cover only the selected files."]
        census.update(scope_report, limitations=limitations)
        structure.update(scope_report, limitations=limitations)
        scope_summary = [
            f"Path-scoped audit covering {json.dumps(scope_report['path_scope'])}.",
            "Counts are file-level physical/nonblank lines, not logical SLOC. Completeness applies to this scope.",
            f"Eligible in scope: {len(eligible_paths)}. Selected: {len(records)}. Eligible outside scope: {out_of_scope}.",
            f"Repository-wide eligible: {len(all_paths)}. Repository-wide exclusions: {excluded}.",
        ]
    summary = ["# Source audit bootstrap", "", f"Status: **{status}**", "", *scope_summary,
               f"Issues: {issues.total} (details omitted by cap: {issues.report()['dropped']}).", "",
               "| File category | Files | Read files | Physical lines | Nonblank lines |", "|---|---:|---:|---:|---:|"]
    for role, counts in totals.items():
        summary.append(f"| {role} | {counts['files']} | {counts['read_files']} | {counts['physical_lines']} | {counts['nonblank_lines']} |")
    summary += ["", f"Python candidate groups: {structure['candidates_total']}; retained in JSON: {len(structure['candidates'])}.",
                f"Static import cycle components: {structure['import_graph']['cycle_components_total']} (conditional and function-local imports included).",
                f"Dropped report entries: {json.dumps(structure['dropped'], sort_keys=True)}.", "",
                "## Candidate examples (up to 5)", ""]
    for group in structure["candidates"][:5]:
        members = ", ".join(json.dumps(f"{m['path']}:{m['line']} ({m['name']})") for m in group["members"][:3])
        summary.append(f"- {group['kind']}: {group['member_count']} members; examples: {members}.")
    if not structure["candidates"]:
        summary.append("No candidates were retained; check run status, thresholds and issues before interpreting this.")
    summary += ["", "## Function span hotspots (up to 10)", ""]
    for item in structure["function_hotspots"][:10]:
        location = json.dumps(f"{item['path']}:{item['line']} ({item['name']})")
        summary.append(f"- {location}: {item['span_lines']} physical span lines; {item['body_statement_nodes']} body statement nodes.")
    summary += ["", f"Hotspots omitted from JSON by cap: {structure['function_hotspots_omitted']}.", "",
                "## Issues by code", "", *[f"- {code}: {count}" for code, count in sorted(issues.counts.items())], "",
                "## Interpretation", "", *[f"- {item}" for item in limitations], "",
                "See census.json for per-file hashes/read failures and python-structure.json for bounded candidates, hotspots, cycle membership and dropped counts.", ""]
    if status != "complete":
        summary += ["**Incomplete evidence: missing or failed analysis is not zero findings. Rerun after resolving issues.**", ""]
    if stopped:
        summary += ["**Source snapshot changed or could not be rechecked. Do not act on these candidates; rerun against stable source.**", ""]
    for name, value in (("census.json", census), ("python-structure.json", structure)):
        with (output / name).open("x", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, sort_keys=True, ensure_ascii=True)
            stream.write("\n")
    with (output / "summary.md").open("x", encoding="utf-8") as stream:
        stream.write("\n".join(summary))
    return 0 if status == "complete" else 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new directory outside the repository")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--include-untracked", action="store_true")
    parser.add_argument("--max-files", type=int)
    parser.add_argument("--path", action="append", default=[], metavar="PATH",
                        help="literal repository-relative source file or directory (repeatable)")
    args = parser.parse_args(argv)
    try:
        if (sys.version_info < (3, 12) or os.name != "posix" or
                not all(hasattr(os, key) for key in ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK")) or
                os.open not in os.supports_dir_fd):
            raise AuditError("requires CPython 3.12+ and POSIX safe-open APIs; run in WSL/Linux")
        root = args.root.resolve(strict=True)
        top = Path(os.fsdecode(git(root, "rev-parse", "--show-toplevel")).strip()).resolve()
        if root != top:
            raise AuditError("--root must be the Git worktree root")
        config = config_from(args.config)
        if args.max_files is not None:
            if not 1 <= args.max_files <= CEILINGS["max_files"]:
                raise AuditError("--max-files is outside the supported bound")
            config["max_files"] = args.max_files
        return audit(root, args.output, config, args.include_untracked, args.path)
    except (AuditError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"audit setup/report error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

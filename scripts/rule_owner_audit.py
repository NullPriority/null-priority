"""Resolve conformance owner citations without importing application modules."""
from __future__ import annotations

import ast
import re
from collections import defaultdict
from importlib.util import resolve_name
from pathlib import Path


class OwnerIndex:
    """Follow explicit Python bindings, re-exports and inherited members.

    A unique top-level definition can disambiguate historical short names.
    Resolution supplies traceability only, never proof of behavior.
    """

    def __init__(self, root: Path):
        self.root = root
        self.locations = defaultdict(set)
        self.short = defaultdict(set)
        self.aliases = defaultdict(set)
        self.parents = defaultdict(list)
        for path in sorted(p for package in ("quorune", "server") for p in (root / package).rglob("*.py")):
            relative = path.relative_to(root)
            module = ".".join(relative.with_suffix("").parts)
            package = module.rpartition(".")[0]
            if path.name == "__init__.py":
                module = package
            filename = relative.as_posix()
            self.locations[module].add(filename)
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=filename)
            self._record(tree.body, module, package, filename, module)

    def _record(self, nodes, scope, package, filename, module):
        for node in nodes:
            if isinstance(node, ast.ImportFrom):
                prefix = "." * node.level + (node.module or "")
                origin = resolve_name(prefix, package)
                for alias in node.names:
                    if alias.name != "*":
                        self.aliases[f"{scope}.{alias.asname or alias.name}"].add(
                            f"{origin}.{alias.name}"
                        )
                continue
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                names = [node.name]
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names = [target.id for target in targets if isinstance(target, ast.Name)]
            else:
                continue
            for name in names:
                key = f"{scope}.{name}"
                self.locations[key].add(f"{filename}:{node.lineno}")
                if scope == module and module.split(".", 1)[0] == "quorune":
                    self.short[name].add(key)
                if isinstance(node, ast.ClassDef):
                    self.parents[key] = [
                        f"{module}.{base.id}" for base in node.bases if isinstance(base, ast.Name)
                    ]
                    self._record(node.body, key, package, filename, module)

    def _locations(self, key, seen):
        if key in seen:
            return set()
        seen.add(key)
        if key in self.locations:
            return self.locations[key]
        prefix, _, suffix = key.rpartition(".")
        if not prefix:
            return set()
        found = set()
        for base in self.parents.get(prefix, ()):
            found.update(self._locations(f"{base}.{suffix}", seen))
        while prefix:
            if prefix in self.aliases:
                for source in self.aliases[prefix]:
                    found.update(self._locations(source + key[len(prefix):], seen))
                break
            prefix = prefix.rpartition(".")[0]
        for target in self.aliases.get(key, ()):
            found.update(self._locations(target, seen))
        return found

    def resolve(self, citation):
        # Registry entries may cite a Rust source file or a crate-root module.
        # Never guess by basename or silently accept a missing nested module.
        module = re.fullmatch(r"rust\.([a-z][a-z0-9_-]*)\.([a-z_][a-z0-9_]*)", citation)
        source = re.fullmatch(r"rust/[a-z][a-z0-9_-]*/src/(?:[a-z_][a-z0-9_]*/)*[a-z_][a-z0-9_]*\.rs", citation)
        if module or source:
            if module:
                crate, name = module.groups()
                paths = [f"rust/{crate}/src/{name}.rs", f"rust/{crate}/src/{name}/mod.rs"]
            else:
                paths = [citation]
            matches = [path for path in paths if (self.root / path).is_file()
                       and (self.root / path).resolve().is_relative_to(self.root.resolve())]
            return matches[0] if len(matches) == 1 else None
        spec = re.fullmatch(r"quorune\.compiler\.p2_wire_specs\.([a-z_][a-z0-9_]*)", citation)
        if spec:
            relative = f"quorune/compiler/p2_wire_specs/{spec[1]}.json"
            candidate = self.root / relative
            if candidate.is_file() and candidate.resolve().is_relative_to(self.root.resolve()):
                return relative
            return None
        if citation == "rules/rule-index.json":
            return citation if (self.root / citation).is_file() else None
        if citation.startswith("mechanics/contracts/"):
            candidate = Path(citation)
            if (candidate.parent == Path("mechanics/contracts") and candidate.suffix == ".json"
                    and (self.root / candidate).is_file()):
                return citation
            return None
        if not all(part.isidentifier() for part in citation.split(".")):
            return None
        if citation.startswith("server."):
            # Require a direct definition. Server aliases and basename guesses
            # cannot supply evidence for a production admission boundary.
            matches = self.locations.get(citation, ())
            if len(matches) == 1 and not self.aliases.get(citation):
                location = next(iter(matches))
                if ":" in location:
                    return location
            return None
        if citation.startswith("quorune."):
            candidates = [citation]
        else:
            head = citation.split(".")[0]
            candidates = ["quorune." + citation]
            if "quorune." + head not in self.locations:
                candidates.extend(symbol + citation[len(head):] for symbol in self.short.get(head, ()))
        found = set()
        for candidate in candidates:
            found.update(self._locations(candidate, set()))
        return next(iter(found)) if len(found) == 1 else None


def owner_locations(root, cases, *, additional=()):
    index = OwnerIndex(root)
    labels = {
        owner for case in cases
        if case["status"] in {"passing", "definition_only"}
        for owner in case["implementation_components"]
    }
    labels.update(additional)
    return {owner: index.resolve(owner) for owner in sorted(labels)}

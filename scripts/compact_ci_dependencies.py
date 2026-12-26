from __future__ import annotations

import ast
import re
from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import sys
from typing import Iterable, Mapping
from types import MappingProxyType

if __package__:
    from scripts.tooling_io import read_json
else:
    _tooling_dir = str(Path(__file__).resolve().parent)
    if _tooling_dir not in sys.path:
        sys.path.insert(0, _tooling_dir)
    from tooling_io import read_json  # type: ignore[no-redef]

from quorune.util import normalize_card_name
from scripts.source_syntax import SourceFiles, SyntaxSnapshot


MANIFEST_SCHEMA_VERSION = 2
MANIFEST_KIND = "compact_ci_card_database_inputs"


class CompactCIDependencyError(ValueError):
    """The compact CI dependency model is malformed or not closed."""


@dataclass(frozen=True, order=True)
class Provenance:
    module: str
    source: str
    symbol: str
    line: int

    def to_dict(self) -> dict[str, object]:
        return {
            "module": self.module,
            "source": self.source,
            "symbol": self.symbol,
            "line": self.line,
        }


@dataclass(frozen=True, order=True)
class Requirement:
    kind: str
    value: str
    discovery: str
    provenance: Provenance

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "value": self.value,
            "discovery": self.discovery,
            "provenance": self.provenance.to_dict(),
        }


@dataclass(frozen=True, order=True)
class DynamicSite:
    module: str
    source: str
    symbol: str
    line: int
    kind: str

    def to_dict(self) -> dict[str, object]:
        return {
            "module": self.module,
            "source": self.source,
            "symbol": self.symbol,
            "line": self.line,
            "kind": self.kind,
        }


@dataclass(frozen=True)
class WrapperSpec:
    name: str
    parameter: str
    position: int
    kind: str
    default_values: tuple[str, ...] = ()
    database_parameter: tuple[str, int] | None = None
    branch: tuple[str, int, bool | None, bool] | None = None

    def may_run(self, call: ast.Call) -> bool:
        if self.branch is None:
            return True
        name, position, default, expected = self.branch
        if any(isinstance(arg, ast.Starred) for arg in call.args) or any(kw.arg is None for kw in call.keywords):
            return True
        argument = _call_argument(call, name, position)
        if argument is None:
            return default is None or default is expected
        return not (isinstance(argument, ast.Constant) and type(argument.value) is bool) or argument.value is expected


def _canonical_relative_path(value: str, *, field: str) -> str:
    path = PurePosixPath(value)
    if (
        not value
        or "\\" in value
        or path.is_absolute()
        or PureWindowsPath(value).is_absolute()
        or ".." in path.parts
        or path.as_posix() != value
    ):
        raise CompactCIDependencyError(
            f"{field} must be a canonical repository-relative POSIX path: {value}"
        )
    return value


def _strict_strings(value: object, *, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item for item in value
    ):
        raise CompactCIDependencyError(
            f"{field} must be a list of nonempty strings"
        )
    if value != sorted(set(value)):
        raise CompactCIDependencyError(
            f"{field} must be sorted and contain no duplicates"
        )
    return tuple(value)


def _validate_manifest_fixtures(
    raw_fixtures: object,
    *,
    root: Path,
) -> tuple[str, ...]:
    fixtures = _strict_strings(raw_fixtures, field="fixtures")
    if not fixtures:
        raise CompactCIDependencyError("fixtures cannot be empty")
    resolved_fixtures: list[str] = []
    root_resolved = root.resolve()
    for entry in fixtures:
        _canonical_relative_path(entry, field="fixtures")
        fixture = (root / entry).resolve(strict=False)
        try:
            fixture.relative_to(root_resolved)
        except ValueError as exc:
            raise CompactCIDependencyError(
                f"Compact CI fixture resolves outside the repository: {entry}"
            ) from exc
        if not fixture.is_file():
            raise CompactCIDependencyError(
                f"Compact CI fixture does not exist: {entry}"
            )
        resolved_fixtures.append(entry)
    return tuple(resolved_fixtures)


def _normalize_dynamic_requirements(
    declarations: object,
) -> tuple[dict[str, object], ...]:
    if not isinstance(declarations, list):
        raise CompactCIDependencyError("dynamic_requirements must be a list")
    normalized: list[dict[str, object]] = []
    seen_declarations: set[tuple[str, str]] = set()
    declaration_fields = {
        "source",
        "symbol",
        "card_names",
        "oracle_ids",
        "deck_files",
        "fixture_files",
        "rationale",
    }
    for index, declaration in enumerate(declarations):
        if not isinstance(declaration, dict) or set(declaration) != declaration_fields:
            raise CompactCIDependencyError(
                f"dynamic_requirements[{index}] has an invalid shape"
            )
        source = _canonical_relative_path(
            str(declaration["source"]), field=f"dynamic_requirements[{index}].source"
        )
        symbol = declaration["symbol"]
        rationale = declaration["rationale"]
        if not isinstance(symbol, str) or not symbol:
            raise CompactCIDependencyError(
                f"dynamic_requirements[{index}].symbol must be nonempty"
            )
        if not isinstance(rationale, str) or not rationale.strip():
            raise CompactCIDependencyError(
                f"dynamic_requirements[{index}].rationale must be nonempty"
            )
        identity = (source, symbol)
        if identity in seen_declarations:
            raise CompactCIDependencyError(
                f"Duplicate dynamic requirement declaration: {source}::{symbol}"
            )
        seen_declarations.add(identity)
        card_names = _strict_strings(
            declaration["card_names"],
            field=f"dynamic_requirements[{index}].card_names",
        )
        oracle_ids = _strict_strings(
            declaration["oracle_ids"],
            field=f"dynamic_requirements[{index}].oracle_ids",
        )
        deck_files = _strict_strings(
            declaration["deck_files"],
            field=f"dynamic_requirements[{index}].deck_files",
        )
        fixture_files = _strict_strings(
            declaration["fixture_files"],
            field=f"dynamic_requirements[{index}].fixture_files",
        )
        for entry in (*deck_files, *fixture_files):
            _canonical_relative_path(
                entry, field=f"dynamic_requirements[{index}] path"
            )
        if not any((card_names, oracle_ids, deck_files, fixture_files)):
            raise CompactCIDependencyError(
                f"dynamic_requirements[{index}] declares no requirement"
            )
        normalized.append(
            {
                "source": source,
                "symbol": symbol,
                "card_names": card_names,
                "oracle_ids": oracle_ids,
                "deck_files": deck_files,
                "fixture_files": fixture_files,
                "rationale": rationale.strip(),
            }
        )
    return tuple(normalized)


def _normalize_full_database_exclusions(
    exclusions: object,
) -> tuple[dict[str, str], ...]:
    if not isinstance(exclusions, list):
        raise CompactCIDependencyError("full_database_only must be a list")
    normalized: list[dict[str, str]] = []
    seen_modules: set[str] = set()
    for index, exclusion in enumerate(exclusions):
        if not isinstance(exclusion, dict) or set(exclusion) != {"module", "reason"}:
            raise CompactCIDependencyError(
                f"full_database_only[{index}] has an invalid shape"
            )
        module = exclusion["module"]
        reason = exclusion["reason"]
        if (
            not isinstance(module, str)
            or not module.startswith("test_")
            or "." in module
            or module in seen_modules
        ):
            raise CompactCIDependencyError(
                f"full_database_only[{index}].module is invalid or duplicated"
            )
        if not isinstance(reason, str) or not reason.strip():
            raise CompactCIDependencyError(
                f"full_database_only[{index}].reason must be nonempty"
            )
        seen_modules.add(module)
        normalized.append({"module": module, "reason": reason.strip()})
    return tuple(normalized)


def load_dependency_manifest(
    path: Path,
    *,
    root: Path,
) -> dict[str, object]:
    try:
        value = read_json(path)
    except (OSError, json.JSONDecodeError) as exc:
        raise CompactCIDependencyError(
            f"Compact CI fixture manifest cannot be read: {path}"
        ) from exc
    expected = {
        "schema_version",
        "fixture_kind",
        "fixtures",
        "dynamic_requirements",
        "full_database_only",
    }
    if not isinstance(value, dict) or set(value) != expected:
        raise CompactCIDependencyError(
            "Compact CI fixture manifest has unknown or missing fields"
        )
    if value["schema_version"] != MANIFEST_SCHEMA_VERSION:
        raise CompactCIDependencyError(
            "Unsupported compact CI fixture manifest schema"
        )
    if value["fixture_kind"] != MANIFEST_KIND:
        raise CompactCIDependencyError("Unexpected compact CI fixture manifest kind")

    return {
        "fixtures": _validate_manifest_fixtures(value["fixtures"], root=root),
        "dynamic_requirements": _normalize_dynamic_requirements(
            value["dynamic_requirements"]
        ),
        "full_database_only": _normalize_full_database_exclusions(
            value["full_database_only"]
        ),
    }


def fixture_paths(
    manifest_path: Path,
    *,
    root: Path,
) -> tuple[Path, ...]:
    manifest = load_dependency_manifest(manifest_path, root=root)
    return tuple(root / relative for relative in manifest["fixtures"])


def _aliases(card: Mapping[str, object]) -> dict[str, int]:
    # Mirror CardDatabase's canonical (100), face (90), split-name (80) order.
    name = str(card.get("name") or "")
    aliases = {name: 100} if name else {}
    if " // " in name:
        for alias in name.split(" // "):
            aliases[alias] = max(aliases.get(alias, 0), 80)
    faces = card.get("card_faces") or []
    if isinstance(faces, list):
        for face in faces:
            if isinstance(face, dict) and face.get("name"):
                alias = str(face["name"])
                aliases[alias] = max(aliases.get(alias, 0), 90)
    return aliases


def read_card_fixture(path: Path) -> object:
    """Read public fixture data, expanding explicit references to shared cards."""
    payload = read_json(path)
    if not isinstance(payload, dict) or not isinstance(payload.get("cards"), list):
        return payload

    cards = payload["cards"]
    def shared_key(card: object) -> bool:
        return isinstance(card, dict) and card.keys() == {"fixture_card"}

    if not any(shared_key(card) for card in cards):
        return payload

    pool_file = path.with_name("shared-card-records.json")
    pool = read_json(pool_file)
    if (
        not isinstance(pool, dict)
        or pool.keys() != {"schema_version", "cards"}
        or type(pool["schema_version"]) is not int
        or pool["schema_version"] != 1
        or not isinstance(pool["cards"], dict)
    ):
        raise CompactCIDependencyError(f"Unsupported shared card records: {pool_file}")

    for index, card in enumerate(cards):
        if not shared_key(card):
            continue
        key = card["fixture_card"]
        record = pool["cards"].get(key) if isinstance(key, str) else None
        if not isinstance(record, dict) or not record.get("oracle_id") or not record.get("name"):
            raise CompactCIDependencyError(f"Unknown shared fixture card {key!r}: {path}")
        # Fixtures and their individual rows may be edited by test callers.
        cards[index] = deepcopy(record)
    return payload


def index_fixture_ownership(
    paths: Iterable[Path],
    *,
    root: Path,
) -> dict[str, object]:
    by_oracle: dict[str, dict[str, object]] = {}
    alias_matches: dict[str, tuple[tuple[bool, int], set[str]]] = {}
    conflicts: list[dict[str, object]] = []
    ruling_count = 0
    for path in paths:
        relative = path.relative_to(root).as_posix()
        payload = read_card_fixture(path)
        if not isinstance(payload, dict) or payload.get("schema_version") != 1:
            raise CompactCIDependencyError(
                f"Unsupported public card fixture schema: {relative}"
            )
        cards = payload.get("cards", [])
        rulings = payload.get("rulings", [])
        if not isinstance(cards, list) or not isinstance(rulings, list):
            raise CompactCIDependencyError(
                f"Fixture cards and rulings must be lists: {relative}"
            )
        ruling_count += len(rulings)
        for card in cards:
            if not isinstance(card, dict):
                raise CompactCIDependencyError(
                    f"Fixture card entry must be an object: {relative}"
                )
            oracle_id = str(card.get("oracle_id") or "")
            name = str(card.get("name") or "")
            if not oracle_id or not name:
                raise CompactCIDependencyError(
                    f"Card fixture entry is missing identity: {relative}"
                )
            normalized = normalize_card_name(name)
            existing = by_oracle.get(oracle_id)
            if existing is not None and existing["payload"] != card:
                conflicts.append(
                    {
                        "kind": "oracle_id",
                        "identity": oracle_id,
                        "fixtures": sorted({*existing["owners"], relative}),
                    }
                )
                continue
            if existing is None:
                existing = {
                    "oracle_id": oracle_id,
                    "canonical_name": name,
                    "normalized_name": normalized,
                    "aliases": set(),
                    "owners": set(),
                    "payload": card,
                }
                by_oracle[oracle_id] = existing
            existing["owners"].add(relative)
            # CardDatabase ranks game cards before art-series records, then
            # considers canonical-name, face and split-name priority.
            playable = card.get("layout") != "art_series"
            for alias, priority in _aliases(card).items():
                normalized_alias = normalize_card_name(alias)
                existing["aliases"].add(alias)
                rank = (playable, priority)
                matched = alias_matches.get(normalized_alias)
                if matched is None or rank > matched[0]:
                    alias_matches[normalized_alias] = (rank, {oracle_id})
                elif rank == matched[0]:
                    matched[1].add(oracle_id)

    by_name: dict[str, str] = {}
    for alias, ((_, priority), ids) in alias_matches.items():
        ordered_ids = sorted(ids)
        by_name[alias] = ordered_ids[0]
        if len(ordered_ids) > 1:
            conflicts.append({
                "kind": "normalized_name" if priority == 100 else "alias",
                "identity": alias,
                "oracle_ids": ordered_ids,
            })

    ownership = [
        {
            "oracle_id": row["oracle_id"],
            "canonical_name": row["canonical_name"],
            "normalized_name": row["normalized_name"],
            "aliases": sorted(row["aliases"]),
            "fixture_owners": sorted(row["owners"]),
            "provided_identically_by_multiple_fixtures": len(row["owners"]) > 1,
        }
        for row in sorted(by_oracle.values(), key=lambda item: item["oracle_id"])
    ]
    return {
        "cards": ownership,
        "card_count": len(ownership),
        "ruling_count": ruling_count,
        "conflicts": sorted(
            conflicts,
            key=lambda row: (str(row["kind"]), str(row["identity"])),
        ),
        "oracle_by_normalized_name": by_name,
        "owners_by_oracle": {
            oracle_id: sorted(row["owners"])
            for oracle_id, row in sorted(by_oracle.items())
        },
    }


def _expression_values(
    node: ast.AST | None,
    environment: Mapping[str, tuple[str, ...]],
) -> tuple[str, ...] | None:
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return (node.value,)
    if isinstance(node, ast.Name):
        return environment.get(node.id)
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        values: set[str] = set()
        for element in node.elts:
            resolved = _expression_values(element, environment)
            if resolved is None:
                return None
            values.update(resolved)
        return tuple(sorted(values))
    if isinstance(node, ast.Dict):
        values: set[str] = set()
        for element in node.values:
            resolved = _expression_values(element, environment)
            if resolved is None:
                return None
            values.update(resolved)
        return tuple(sorted(values))
    if isinstance(node, ast.IfExp):
        left = _expression_values(node.body, environment)
        right = _expression_values(node.orelse, environment)
        if left is None or right is None:
            return None
        return tuple(sorted({*left, *right}))
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left = _expression_values(node.left, environment)
        right = _expression_values(node.right, environment)
        if left is None or right is None:
            return None
        return tuple(
            sorted(
                {
                    (Path(prefix) / suffix).as_posix()
                    for prefix in left
                    for suffix in right
                }
            )
        )
    if isinstance(node, ast.Call):
        name = _call_name(node.func)
        if name in {"Path", "str"} and len(node.args) == 1:
            return _expression_values(node.args[0], environment)
        if isinstance(node.func, ast.Attribute) and node.func.attr in {
            "resolve",
            "as_posix",
        }:
            return _expression_values(node.func.value, environment)
    return None


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _class_for_symbol(symbol: str) -> str:
    return symbol.split(".", 1)[0] if "." in symbol else ""


def _source_symbol(
    node: ast.AST,
    functions: tuple[tuple[int, int, str], ...],
) -> str:
    line = int(getattr(node, "lineno", 0))
    candidates = [
        (end - start, symbol)
        for start, end, symbol in functions
        if start <= line <= end
    ]
    return min(candidates, default=(0, "<module>"))[1]


def _function_inventory(tree: ast.AST) -> tuple[tuple[int, int, str], ...]:
    inventory: list[tuple[int, int, str]] = []

    def visit(node: ast.AST, parents: tuple[str, ...]) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                visit(child, (*parents, child.name))
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                symbol = ".".join((*parents, child.name))
                inventory.append(
                    (
                        int(child.lineno),
                        int(getattr(child, "end_lineno", child.lineno)),
                        symbol,
                    )
                )
                visit(child, (*parents, child.name))
            else:
                visit(child, parents)

    visit(tree, ())
    return tuple(sorted(inventory))


def _database_builder_functions(
    tree: ast.AST,
    *,
    syntax: SyntaxSnapshot | None = None,
) -> tuple[ast.FunctionDef | ast.AsyncFunctionDef, ...]:
    walk = ast.walk if syntax is None else syntax.walk
    return tuple(
        node
        for node in walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and any(
            isinstance(child, ast.Call)
            and _call_name(child.func) in {"build_card_database", "build_fixture_database"}
            for child in walk(node)
        )
    )


class DependencySourceScope:
    """Reuse immutable source-local facts in one build; binding contexts stay per module."""

    def __init__(self) -> None:
        self.files = SourceFiles()
        self._functions: dict[ast.AST, tuple[tuple[int, int, str], ...]] = {}
        self._native_setups: dict[ast.AST, tuple[_NativeSetupUse, ...]] = {}
        self._resolved: dict[Path, Path] = {}
        self._file_exists: dict[Path, bool] = {}
        self._imports: dict[tuple[Path, Path], tuple[Path, ...]] = {}
        self._classes: dict[ast.AST, tuple[ast.ClassDef, ...]] = {}
        self._database_modes: dict[ast.AST, tuple[Mapping, Mapping]] = {}
        self._builder_functions: dict[ast.AST, tuple[ast.FunctionDef | ast.AsyncFunctionDef, ...]] = {}
        self._environments: dict[tuple[ast.AST, Path], Mapping] = {}
        self._wrapper_classes: dict[ast.AST, tuple[str, ...]] = {}
        self._wrappers: dict[tuple[ast.AST, tuple[str | None, ...]], tuple[WrapperSpec, ...]] = {}

    def functions(self, tree: ast.AST) -> tuple[tuple[int, int, str], ...]:
        if tree not in self._functions:
            self._functions[tree] = _function_inventory(tree)
        return self._functions[tree]

    def native_setups(self, parsed) -> tuple[_NativeSetupUse, ...]:
        if parsed.tree not in self._native_setups:
            self._native_setups[parsed.tree] = _native_setup_inventory(
                parsed.tree, syntax=parsed.syntax, functions=self.functions(parsed.tree),
            )
        return self._native_setups[parsed.tree]

    def resolved(self, path: Path) -> Path:
        if path not in self._resolved:
            self._resolved[path] = path.resolve()
        return self._resolved[path]

    def is_file(self, path: Path) -> bool:
        if path not in self._file_exists:
            self._file_exists[path] = path.is_file()
        return self._file_exists[path]

    def support_imports(self, path: Path, *, root: Path) -> tuple[Path, ...]:
        key = (path, root)
        if key not in self._imports:
            parsed = self.files.read(path)
            candidates = []
            for node in parsed.syntax.walk():
                modules = []
                if isinstance(node, ast.ImportFrom) and node.module:
                    if node.module == "tests":
                        modules.extend(alias.name for alias in node.names)
                    else:
                        modules.append(node.module)
                elif isinstance(node, ast.Import):
                    modules.extend(alias.name for alias in node.names)
                for module in modules:
                    leaf = module.removeprefix("tests.").split(".")[0]
                    candidate = root / "tests" / f"{leaf}.py"
                    if self.is_file(candidate):
                        candidates.append(candidate)
            self._imports[key] = tuple(candidates)
        return self._imports[key]

    def class_nodes(self, tree: ast.AST, *, syntax: SyntaxSnapshot) -> tuple[ast.ClassDef, ...]:
        if tree not in self._classes:
            self._classes[tree] = tuple(node for node in syntax.walk() if isinstance(node, ast.ClassDef))
        return self._classes[tree]

    def builder_functions(
        self, tree: ast.AST, *, syntax: SyntaxSnapshot,
    ) -> tuple[ast.FunctionDef | ast.AsyncFunctionDef, ...]:
        if tree not in self._builder_functions:
            self._builder_functions[tree] = _database_builder_functions(tree, syntax=syntax)
        return self._builder_functions[tree]

    def database_modes(self, parsed) -> tuple[Mapping, Mapping]:
        tree = parsed.tree
        if tree not in self._database_modes:
            modes = _database_modes(
                tree, syntax=parsed.syntax, functions=self.functions(tree),
                builder_functions=self.builder_functions(tree, syntax=parsed.syntax),
            )
            self._database_modes[tree] = tuple(MappingProxyType(dict(part)) for part in modes)
        return self._database_modes[tree]

    def wrappers(self, parsed, *, class_modes: Mapping[str, str]) -> tuple[WrapperSpec, ...]:
        tree = parsed.tree
        functions = self.functions(tree)
        if tree not in self._wrapper_classes:
            self._wrapper_classes[tree] = tuple(sorted({
                _class_for_symbol(symbol) for _, _, symbol in functions
            }))
        # Only receiver modes for this file's symbols affect its wrapper inventory.
        key = (tree, tuple(class_modes.get(name) for name in self._wrapper_classes[tree]))
        if key not in self._wrappers:
            self._wrappers[key] = _wrapper_inventory(
                tree, class_modes=class_modes, name_modes=self.database_modes(parsed)[1],
                syntax=parsed.syntax, functions=functions,
            )
        return self._wrappers[key]

    def imported_literals(self, tree, root):
        """Read direct, immutable Python data without executing gameplay modules."""
        values = {}
        for node in tree.body:
            if not (isinstance(node, ast.ImportFrom) and not node.level and node.module
                    and node.module.startswith("quorune.")):
                continue
            aliases = [alias for alias in node.names if alias.name.isupper()]
            if not aliases:
                continue
            path = root.joinpath(*node.module.split(".")).with_suffix(".py")
            if not self.is_file(path) or not self.resolved(path).is_relative_to(self.resolved(root)):
                continue
            literals = {}
            for statement in self.files.read(path).tree.body:
                if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
                    continue
                targets = statement.targets if isinstance(statement, ast.Assign) else (statement.target,)
                expression = statement.value
                if isinstance(expression, (ast.Constant, ast.Tuple)):
                    literal = _expression_values(expression, literals)
                else:
                    literal = None
                for target in targets:
                    if isinstance(target, ast.Name):
                        literals.pop(target.id, None)
                        if literal and target.id.isupper():
                            literals[target.id] = literal
            for alias in aliases:
                if alias.name in literals:
                    values[alias.asname or alias.name] = literals[alias.name]
        return values

    def environments(self, parsed, *, root: Path) -> Mapping:
        key = (parsed.tree, root)
        if key not in self._environments:
            values = _environments(parsed.tree, root=root, syntax=parsed.syntax,
                imported=self.imported_literals(parsed.tree, root),
                functions=self.functions(parsed.tree))
            self._environments[key] = MappingProxyType({name: MappingProxyType(dict(value))
                for name, value in values.items()})
        return self._environments[key]


def _environments(
    tree: ast.AST,
    *,
    root: Path,
    imported: Mapping[str, tuple[str, ...]] | None = None,
    syntax: SyntaxSnapshot | None = None,
    functions: tuple[tuple[int, int, str], ...] | None = None,
) -> dict[str, dict[str, tuple[str, ...]]]:
    base = {
        "ROOT": (root.as_posix(),),
        "TESTS": ((root / "tests").as_posix(),),
    }
    # Resolve explicit Oracle identifiers, imported records and their
    # immutable aliases. Other module data can be mappings, not card lists.
    constants = dict(imported or {})
    for statement in tree.body:
        if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
            continue
        targets = statement.targets if isinstance(statement, ast.Assign) else (statement.target,)
        expression = statement.value
        value = None
        if isinstance(expression, ast.Constant) and isinstance(expression.value, str):
            if re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", expression.value):
                value = (expression.value,)
        elif isinstance(expression, ast.Name):
            value = constants.get(expression.id)
        elif isinstance(expression, ast.Tuple) and any(
                isinstance(item, ast.Name) and item.id in constants for item in expression.elts):
            value = _expression_values(expression, constants)
        for target in targets:
            if isinstance(target, ast.Name):
                constants.pop(target.id, None)
                if target.id.isupper() and value is not None:
                    constants[target.id] = value
    result: dict[str, dict[str, tuple[str, ...]]] = {"<module>": dict(base)}
    functions = _function_inventory(tree) if functions is None else functions
    walk = ast.walk if syntax is None else syntax.walk
    nodes_by_symbol: dict[str, ast.AST] = {}
    for node in walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbol = _source_symbol(node, functions)
            nodes_by_symbol[symbol] = node
    for symbol, node in nodes_by_symbol.items():
        shadowed = {
            child.id for child in walk(node)
            if isinstance(child, ast.Name) and isinstance(child.ctx, (ast.Store, ast.Del))
        }
        shadowed.update(child.arg for child in walk(node) if isinstance(child, ast.arg))
        environment = {**base, **{k: v for k, v in constants.items() if k not in shadowed}}
        for candidate in walk(node):
            if isinstance(candidate, (ast.Assign, ast.AnnAssign)):
                targets = (
                    candidate.targets
                    if isinstance(candidate, ast.Assign)
                    else [candidate.target]
                )
                values = _expression_values(candidate.value, environment)
                if values is not None:
                    for target in targets:
                        if isinstance(target, ast.Name):
                            environment[target.id] = values
            elif isinstance(candidate, ast.For) and isinstance(
                candidate.target, ast.Name
            ):
                values = _expression_values(candidate.iter, environment)
                if values is not None:
                    environment[candidate.target.id] = values
            elif (
                isinstance(candidate, ast.For)
                and isinstance(candidate.target, (ast.Tuple, ast.List))
                and isinstance(candidate.iter, (ast.Tuple, ast.List))
            ):
                columns: list[set[str]] = [
                    set() for _ in candidate.target.elts
                ]
                valid = True
                for row in candidate.iter.elts:
                    if (
                        not isinstance(row, (ast.Tuple, ast.List))
                        or len(row.elts) != len(columns)
                    ):
                        valid = False
                        break
                    for index, cell in enumerate(row.elts):
                        values = _expression_values(cell, environment)
                        if values is None:
                            valid = False
                            break
                        columns[index].update(values)
                if valid:
                    for target, values in zip(
                        candidate.target.elts, columns, strict=True
                    ):
                        if isinstance(target, ast.Name):
                            environment[target.id] = tuple(sorted(values))
        result[symbol] = environment
    return result


def _assignment_mode(
    value: ast.AST,
    *,
    has_local_builder: bool,
    local_builders: frozenset[str] = frozenset(),
    name_modes: Mapping[tuple[str, str], str] = (),
    class_modes: Mapping[str, str] = (),
    symbol: str = "",
) -> str | None:
    if isinstance(value, ast.Call):
        name = _call_name(value.func)
        if name == "load_assets":
            return "compact"
        if name == "CardDatabase":
            if value.args and isinstance(value.args[0], ast.Name):
                return "compact" if value.args[0].id == "DB_PATH" else "local"
            return "local"
        if name in local_builders:
            return "local"
        if name == "DeckLoader" and value.args:
            arg_mode = _receiver_mode(
                value.args[0], symbol=symbol, class_modes=class_modes, name_modes=name_modes,
            )
            if arg_mode is not None:
                return arg_mode
        if any(marker in name.casefold() for marker in ("focused", "fixture")):
            return "local"
    if (
        has_local_builder
        and isinstance(value, ast.Attribute)
        and value.attr in {"db", "database"}
    ):
        return "local"
    return None


def _returns_fixture_first(function):
    """Prove the first returned item is the database built on this path."""
    paths, databases = set(), set()
    for statement in function.body:
        if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call):
            call = statement.value
            if (_call_name(call.func) == "build_fixture_database" and len(call.args) == 2
                    and isinstance(call.args[1], ast.Name)):
                paths.add(call.args[1].id)
        elif isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            name = statement.targets[0]
            if not isinstance(name, ast.Name):
                continue
            paths.discard(name.id)
            databases.discard(name.id)
            call = statement.value
            if (isinstance(call, ast.Call) and _call_name(call.func) == "CardDatabase"
                    and call.args and isinstance(call.args[0], ast.Name) and call.args[0].id in paths):
                databases.add(name.id)
        elif isinstance(statement, ast.Return):
            value = statement.value
            return (isinstance(value, ast.Tuple) and bool(value.elts)
                    and isinstance(value.elts[0], ast.Name) and value.elts[0].id in databases)
        elif not isinstance(statement, ast.Expr):
            return False
    return False


def _record_mock_database_classes(
    tree: ast.AST,
    *,
    walk: Callable[[ast.AST], Iterable[ast.AST]],
    class_modes: dict[str, str],
) -> None:
    """Mark in-memory mock classes defining non-delegating lookup methods."""
    for cls_node in walk(tree):
        if not isinstance(cls_node, ast.ClassDef):
            continue
        for member in cls_node.body:
            if (
                isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef))
                and member.name in {"lookup", "by_oracle_id"}
                and not any(
                    isinstance(child, ast.Call)
                    and isinstance(child.func, ast.Attribute)
                    and child.func.attr in {"lookup", "by_oracle_id"}
                    for child in walk(member)
                )
            ):
                class_modes.setdefault(cls_node.name, "local")
                break


def _record_with_database_modes(
    node: ast.With,
    *,
    symbol: str,
    class_name: str | None,
    has_local_builder: bool,
    local_builders: frozenset[str],
    name_modes: dict[tuple[str, str], str],
    class_modes: dict[str, str],
) -> None:
    for item in node.items:
        if item.optional_vars is None:
            continue
        mode = _assignment_mode(
            item.context_expr,
            has_local_builder=has_local_builder,
            local_builders=local_builders,
            name_modes=name_modes,
            class_modes=class_modes,
            symbol=symbol,
        )
        if mode is None:
            continue
        if isinstance(item.optional_vars, ast.Name):
            name_modes[(symbol, item.optional_vars.id)] = mode
        elif (
            isinstance(item.optional_vars, ast.Attribute)
            and item.optional_vars.attr in {"db", "database"}
            and class_name
        ):
            class_modes[class_name] = mode


def _record_assign_database_modes(
    node: ast.Assign | ast.AnnAssign,
    *,
    symbol: str,
    class_name: str | None,
    fixture_pairs: set[str],
    has_local_builder: bool,
    local_builders: frozenset[str],
    name_modes: dict[tuple[str, str], str],
    class_modes: dict[str, str],
) -> None:
    value = node.value
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    if isinstance(value, ast.Call):
        method = value.func
        if isinstance(method, ast.Name):
            factory = method.id
        elif (
            isinstance(method, ast.Attribute)
            and isinstance(method.value, ast.Name)
            and method.value.id in {"self", "cls"}
        ):
            factory = f"{class_name}.{method.attr}"
        else:
            factory = None
        if factory in fixture_pairs:
            for target in targets:
                if isinstance(target, ast.Tuple) and target.elts:
                    first = target.elts[0]
                    if isinstance(first, ast.Attribute) and first.attr == "db" and class_name:
                        class_modes[class_name] = "local"
                    elif isinstance(first, ast.Name):
                        name_modes[(symbol, first.id)] = "local"
    if isinstance(value, ast.Call) and _call_name(value.func) == "load_assets":
        for target in targets:
            if isinstance(target, (ast.Tuple, ast.List)) and target.elts:
                first = target.elts[0]
                if isinstance(first, ast.Name):
                    name_modes[(symbol, first.id)] = "compact"
                elif isinstance(first, ast.Attribute) and class_name:
                    class_modes[class_name] = "compact"
        return
    mode = _assignment_mode(
        value,
        has_local_builder=has_local_builder,
        local_builders=local_builders,
        name_modes=name_modes,
        class_modes=class_modes,
        symbol=symbol,
    )
    if mode is None:
        return
    for target in targets:
        if isinstance(target, ast.Attribute) and target.attr == "fixture_db":
            name_modes[(symbol, target.attr)] = mode
        if isinstance(target, ast.Name):
            name_modes[(symbol, target.id)] = mode
        elif (
            isinstance(target, ast.Attribute)
            and target.attr in {"db", "database"}
            and class_name
        ):
            class_modes[class_name] = mode


def _record_deck_loader_modes(
    tree: ast.AST,
    *,
    walk: Callable[[ast.AST], Iterable[ast.AST]],
    functions: tuple[tuple[int, int, str], ...],
    has_local_builder: bool,
    local_builders: frozenset[str],
    name_modes: dict[tuple[str, str], str],
    class_modes: dict[str, str],
) -> None:
    """Catch `loader = DeckLoader(db)` when `db` was assigned earlier or later."""
    for node in walk(tree):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        value = node.value
        if not (isinstance(value, ast.Call) and _call_name(value.func) == "DeckLoader"):
            continue
        symbol = _source_symbol(node, functions)
        class_name = _class_for_symbol(symbol)
        mode = _assignment_mode(
            value,
            has_local_builder=has_local_builder,
            local_builders=local_builders,
            name_modes=name_modes,
            class_modes=class_modes,
            symbol=symbol,
        )
        if mode is None:
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            if isinstance(target, ast.Name):
                name_modes[(symbol, target.id)] = mode
            elif isinstance(target, ast.Attribute) and target.attr == "loader" and class_name:
                class_modes[class_name] = mode


def _database_modes(
    tree: ast.AST,
    *,
    syntax: SyntaxSnapshot | None = None,
    functions: tuple[tuple[int, int, str], ...] | None = None,
    builder_functions: tuple[ast.FunctionDef | ast.AsyncFunctionDef, ...] | None = None,
) -> tuple[dict[str, str], dict[tuple[str, str], str]]:
    functions = _function_inventory(tree) if functions is None else functions
    walk = ast.walk if syntax is None else syntax.walk
    has_local_builder = any(
        isinstance(node, ast.Call) and _call_name(node.func) == "build_fixture_database"
        for node in walk(tree)
    )
    fixture_pairs: set[str] = set()
    local_builders: set[str] = set()
    if builder_functions is None:
        builder_functions = _database_builder_functions(tree, syntax=syntax)
    for node in builder_functions:
        symbol = _source_symbol(node, functions)
        if _returns_fixture_first(node):
            fixture_pairs.add(symbol)
        local_builders.add(node.name)
        class_name = _class_for_symbol(symbol)
        if class_name:
            local_builders.add(f"self.{node.name}")
            local_builders.add(f"cls.{node.name}")
            local_builders.add(f"{class_name}.{node.name}")
    frozen_local_builders = frozenset(local_builders)
    class_modes: dict[str, str] = {}
    name_modes: dict[tuple[str, str], str] = {}
    _record_mock_database_classes(tree, walk=walk, class_modes=class_modes)
    for node in walk(tree):
        if isinstance(node, ast.With):
            symbol = _source_symbol(node, functions)
            _record_with_database_modes(
                node,
                symbol=symbol,
                class_name=_class_for_symbol(symbol),
                has_local_builder=has_local_builder,
                local_builders=frozen_local_builders,
                name_modes=name_modes,
                class_modes=class_modes,
            )
            continue
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            symbol = _source_symbol(node, functions)
            _record_assign_database_modes(
                node,
                symbol=symbol,
                class_name=_class_for_symbol(symbol),
                fixture_pairs=fixture_pairs,
                has_local_builder=has_local_builder,
                local_builders=frozen_local_builders,
                name_modes=name_modes,
                class_modes=class_modes,
            )
    _record_deck_loader_modes(
        tree,
        walk=walk,
        functions=functions,
        has_local_builder=has_local_builder,
        local_builders=frozen_local_builders,
        name_modes=name_modes,
        class_modes=class_modes,
    )
    return class_modes, name_modes


def _receiver_mode(
    receiver: ast.AST,
    *,
    symbol: str,
    class_modes: Mapping[str, str],
    name_modes: Mapping[tuple[str, str], str],
    local_builders: frozenset[str] = frozenset(),
) -> str | None:
    if isinstance(receiver, ast.Call):
        name = _call_name(receiver.func)
        if name in local_builders or (name == "CardDatabase" and (
            not receiver.args or not isinstance(receiver.args[0], ast.Name) or receiver.args[0].id != "DB_PATH"
        )):
            return "local"
        return None
    if isinstance(receiver, ast.Name):
        return name_modes.get((symbol, receiver.id))
    if isinstance(receiver, ast.Attribute) and receiver.attr == "fixture_db":
        return name_modes.get((symbol, receiver.attr))
    if isinstance(receiver, ast.Attribute) and receiver.attr in {"db", "database"}:
        if isinstance(receiver.value, ast.Name) and receiver.value.id in class_modes:
            return class_modes[receiver.value.id]
        if isinstance(receiver.value, ast.Attribute) and receiver.value.attr in class_modes:
            return class_modes[receiver.value.attr]
        if isinstance(receiver.value, ast.Name) and (symbol, receiver.value.id) in name_modes:
            return name_modes[(symbol, receiver.value.id)]
        class_name = _class_for_symbol(symbol)
        return class_modes.get(class_name)
    return None


def _wrapper_inventory(
    tree: ast.AST,
    *,
    class_modes: Mapping[str, str],
    name_modes: Mapping[tuple[str, str], str],
    syntax: SyntaxSnapshot | None = None,
    functions: tuple[tuple[int, int, str], ...] | None = None,
) -> tuple[WrapperSpec, ...]:
    wrappers: set[WrapperSpec] = set()
    functions = _function_inventory(tree) if functions is None else functions
    walk = ast.walk if syntax is None else syntax.walk
    for node in walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        symbol = _source_symbol(node, functions)
        positional = [*node.args.posonlyargs, *node.args.args]
        offset = 1 if positional and positional[0].arg in {"self", "cls"} else 0
        parameter_positions = {
            parameter.arg: index - offset
            for index, parameter in enumerate(positional)
            if index >= offset
        }
        parameter_positions.update(
            {parameter.arg: -1 for parameter in node.args.kwonlyargs}
        )
        defaults: dict[str, tuple[str, ...]] = {}
        positional_defaults = [None] * (
            len(positional) - len(node.args.defaults)
        ) + list(node.args.defaults)
        for parameter, default in zip(
            positional, positional_defaults, strict=True
        ):
            resolved = _expression_values(default, {})
            if resolved is not None:
                defaults[parameter.arg] = resolved
        for parameter, default in zip(
            node.args.kwonlyargs, node.args.kw_defaults, strict=True
        ):
            resolved = _expression_values(default, {})
            if resolved is not None:
                defaults[parameter.arg] = resolved
        statements = node.body[1:] if ast.get_docstring(node, clean=False) is not None else node.body
        first_value = getattr(statements[0], "value", None) if statements else None
        # The first expression can choose a name or an Oracle ID lookup.
        # Never infer the selected lookup from the spelling of its operand.
        branches = {}
        if isinstance(first_value, ast.IfExp) and isinstance(first_value.test, ast.Name):
            flag = first_value.test.id
            if flag in parameter_positions:
                parameters = [*positional, *node.args.kwonlyargs]
                raw_defaults = [*positional_defaults, *node.args.kw_defaults]
                raw = next(d for p, d in zip(parameters, raw_defaults, strict=True) if p.arg == flag)
                default = raw.value if isinstance(raw, ast.Constant) and type(raw.value) is bool else None
                for arm, expected in ((first_value.body, True), (first_value.orelse, False)):
                    branches[arm] = (flag, parameter_positions[flag], default, expected)
        for candidate in walk(node):
            if not isinstance(candidate, ast.Call) or not candidate.args:
                continue
            kind = {
                "lookup": "card_name",
                "by_oracle_id": "oracle_id",
            }.get(_call_name(candidate.func))
            receiver = (
                candidate.func.value
                if isinstance(candidate.func, ast.Attribute)
                else None
            )
            argument = candidate.args[0]
            if (
                kind is None
                or receiver is None
                or _receiver_mode(
                    receiver,
                    symbol=symbol,
                    class_modes=class_modes,
                    name_modes=name_modes,
                )
                == "local"
                or not isinstance(argument, ast.Name)
                or argument.id not in parameter_positions
            ):
                continue
            database_parameter = None
            # A direct first lookup receives the caller's database unchanged.
            if (
                candidate is first_value
                and isinstance(receiver, ast.Name)
                and receiver.id in parameter_positions
            ):
                database_parameter = receiver.id, parameter_positions[receiver.id]
            wrappers.add(
                WrapperSpec(
                    name=node.name,
                    parameter=argument.id,
                    position=parameter_positions[argument.id],
                    kind=kind,
                    default_values=defaults.get(argument.id, ()),
                    database_parameter=database_parameter,
                    branch=branches.get(candidate),
                )
            )
    return tuple(sorted(wrappers, key=lambda row: (
        row.name, row.kind, row.position, row.parameter, row.default_values,
        row.database_parameter or ("", -1), repr(row.branch),
    )))


def _call_argument(call: ast.Call, parameter: str, position: int) -> ast.AST | None:
    if 0 <= position < len(call.args):
        return call.args[position]
    return next((item.value for item in call.keywords if item.arg == parameter), None)


def _local_support_paths(
    test_path: Path, *, root: Path, sources: DependencySourceScope | None = None,
) -> tuple[Path, ...]:
    visited: set[Path] = set()
    sources = DependencySourceScope() if sources is None else sources

    def visit(path: Path) -> None:
        resolved = sources.resolved(path)
        if resolved in visited or not sources.is_file(path):
            return
        visited.add(resolved)
        for candidate in sources.support_imports(path, root=root):
            visit(candidate)

    visit(test_path)
    return tuple(sorted((Path(path) for path in visited), key=lambda path: path.as_posix()))


def _receiver_is_deck_loader(node: ast.AST) -> bool:
    if isinstance(node, ast.Name):
        return "loader" in node.id.casefold()
    if isinstance(node, ast.Attribute):
        return "loader" in node.attr.casefold()
    if isinstance(node, ast.Call):
        return _call_name(node.func) == "DeckLoader"
    return False


def _relative_requirement_path(value: str, *, root: Path, sources: DependencySourceScope) -> str | None:
    path = Path(value)
    if not path.is_absolute():
        path = root / path
    try:
        return sources.resolved(path).relative_to(sources.resolved(root)).as_posix()
    except ValueError:
        return None


def _builder_module_literals(
    tree: ast.Module, environment: Mapping[str, tuple[str, ...]],
) -> dict[str, tuple[str, ...]]:
    literals = dict(environment)
    for statement in tree.body:
        if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
            continue
        targets = statement.targets if isinstance(statement, ast.Assign) else (statement.target,)
        names = [target.id for target in targets if isinstance(target, ast.Name) and target.id.isupper()]
        if not names:
            continue
        values = _expression_values(statement.value, literals)
        for name in names:
            if values is None:
                literals.pop(name, None)
            else:
                literals[name] = values
    return literals


def _fixture_argument_values(
    argument: ast.AST, environment: Mapping[str, tuple[str, ...]],
) -> tuple[str, ...]:
    if isinstance(argument, (ast.List, ast.Tuple)):
        return tuple(
            value
            for item in argument.elts
            for value in _fixture_argument_values(item, environment)
        )
    if isinstance(argument, ast.ListComp) and len(argument.generators) == 1:
        generator, = argument.generators
        if isinstance(generator.target, ast.Name) and not generator.ifs and not generator.is_async:
            values = _expression_values(generator.iter, environment)
            if values is not None:
                return _expression_values(argument.elt, {**environment, generator.target.id: values}) or ()
    return _expression_values(argument, environment) or ()


@dataclass(frozen=True)
class _NativeSetupUse:
    node: ast.AST
    owner: ast.ClassDef | None
    symbol: str
    error: str | None = None
    api: str = "native_database_setup"


_NATIVE_SETUP_MODULES = frozenset(
    {"native_database_fixture", "tests.native_database_fixture"}
)
_NATIVE_FACTORY_NAMES = frozenset(
    {"native_database_setup", "bound_native_database_setup"}
)
_NATIVE_FINISHER_NAMES = frozenset(
    {"finish_native_database", "finish_bound_native_database"}
)
_NATIVE_FUNCTION_TYPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_NATIVE_COMPREHENSION_TYPES = (
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
)


def _has_native_setup_import(syntax: SyntaxSnapshot) -> bool:
    imports = [
        node for node in syntax.walk() if isinstance(node, (ast.Import, ast.ImportFrom))
    ]
    return any(
        isinstance(node, ast.Import)
        and any(alias.name in _NATIVE_SETUP_MODULES for alias in node.names)
        or isinstance(node, ast.ImportFrom)
        and not node.level
        and (
            node.module in _NATIVE_SETUP_MODULES
            or node.module == "tests"
            and any(alias.name == "native_database_fixture" for alias in node.names)
        )
        for node in imports
    )


def _index_native_setup_scopes(
    tree: ast.Module,
    syntax: SyntaxSnapshot,
) -> tuple[
    dict[ast.AST, ast.AST | None],
    dict[ast.AST, ast.AST],
    dict[ast.AST, dict[str, set[str]]],
    dict[ast.AST, dict[str, list[ast.AST]]],
    dict[tuple[ast.AST, str], str],
]:
    scopes: dict[ast.AST, ast.AST | None] = {tree: None}
    locations: dict[ast.AST, ast.AST] = {}
    bindings: dict[ast.AST, dict[str, set[str]]] = {tree: {}}
    writes: dict[ast.AST, dict[str, list[ast.AST]]] = {tree: {}}
    directives: dict[tuple[ast.AST, str], str] = {}

    def locate(node: ast.AST, scope: ast.AST) -> None:
        locations[node] = scope
        if isinstance(node, (*_NATIVE_FUNCTION_TYPES, ast.ClassDef, *_NATIVE_COMPREHENSION_TYPES)):
            scopes[node] = scope
            bindings[node] = {}
            writes[node] = {}
            for child in ast.iter_child_nodes(node):
                inner = isinstance(node, _NATIVE_COMPREHENSION_TYPES) or (
                    child is node.body
                    if isinstance(node, ast.Lambda)
                    else child in getattr(node, "body", ())
                )
                locate(child, node if inner else scope)
            if isinstance(node, _NATIVE_COMPREHENSION_TYPES):
                locate(node.generators[0].iter, scope)
            return
        for child in ast.iter_child_nodes(node):
            locate(child, scope)

    locate(tree, tree)
    for node in syntax.walk():
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            directive = "global" if isinstance(node, ast.Global) else "nonlocal"
            for name in node.names:
                directives[(locations[node], name)] = directive
    return scopes, locations, bindings, writes, directives


def _collect_native_setup_bindings(
    tree: ast.Module,
    syntax: SyntaxSnapshot,
    *,
    scopes: dict[ast.AST, ast.AST | None],
    locations: dict[ast.AST, ast.AST],
    bindings: dict[ast.AST, dict[str, set[str]]],
    writes: dict[ast.AST, dict[str, list[ast.AST]]],
    directives: dict[tuple[ast.AST, str], str],
) -> tuple[list[ast.ImportFrom], dict[tuple[ast.AST, str], ast.AST | None]]:
    parents = syntax.parents

    def outer(scope: ast.AST | None) -> ast.AST | None:
        if scope is None:
            return None
        scope = scopes[scope]
        while isinstance(scope, ast.ClassDef):
            scope = scopes[scope]
        return scope

    def bind(scope: ast.AST, name: str, kind: str, node: ast.AST) -> None:
        if directives.get((scope, name)) == "global":
            scope = tree
        bindings[scope].setdefault(name, set()).add(kind)
        writes[scope].setdefault(name, []).append(node)

    unknown_imports: list[ast.ImportFrom] = []
    for node in syntax.walk():
        scope = locations[node]
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                kind = "other"
                if not node.level and node.module in _NATIVE_SETUP_MODULES:
                    if alias.name in _NATIVE_FACTORY_NAMES | _NATIVE_FINISHER_NAMES:
                        kind = "factory" if alias.name in _NATIVE_FACTORY_NAMES else "finisher"
                    elif alias.name == "*":
                        unknown_imports.append(node)
                elif not node.level and node.module == "tests" and alias.name == "native_database_fixture":
                    kind = "module"
                bind(scope, alias.asname or alias.name, kind, node)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                kind = "other"
                if alias.name in _NATIVE_SETUP_MODULES:
                    kind = "package" if alias.name.startswith("tests.") and not alias.asname else "module"
                bind(scope, alias.asname or alias.name.split(".")[0], kind, node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bind(scope, node.name, "other", node)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            parent = parents.get(node)
            if (
                isinstance(parent, ast.AnnAssign)
                and parent.value is None
                and isinstance(scope, (ast.Module, ast.ClassDef))
            ):
                continue
            if isinstance(parent, ast.NamedExpr) and parent.target is node:
                while isinstance(scope, _NATIVE_COMPREHENSION_TYPES):
                    scope = scopes[scope] or tree
            bind(scope, node.id, "other", node)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            bind(scope, node.name, "other", node)
        elif isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name:
            bind(scope, node.name, "other", node)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            bind(scope, node.rest, "other", node)
        if isinstance(node, _NATIVE_FUNCTION_TYPES):
            for argument in (
                *node.args.posonlyargs,
                *node.args.args,
                *node.args.kwonlyargs,
                node.args.vararg,
                node.args.kwarg,
            ):
                if argument is not None:
                    bind(node, argument.arg, "other", argument)

    redirects: dict[tuple[ast.AST, str], ast.AST | None] = {}
    for (scope, name), directive in directives.items():
        destination = tree if directive == "global" else outer(scope)
        if directive == "nonlocal":
            while destination is not None and name not in bindings[destination]:
                destination = outer(destination)
            if destination is not None and name in bindings[scope]:
                bindings[destination].setdefault(name, set()).update(bindings[scope].pop(name))
        redirects[(scope, name)] = destination
    return unknown_imports, redirects


def _classify_native_setup_finisher(
    node: ast.Call,
    *,
    assignment: ast.AST | None,
    locations: dict[ast.AST, ast.AST],
    parents: dict[ast.AST, ast.AST],
    writes: dict[ast.AST, dict[str, list[ast.AST]]],
    directives: dict[tuple[ast.AST, str], str],
    error: str | None,
) -> tuple[ast.ClassDef | None, str | None]:
    method = locations[node]
    candidate = parents.get(method)
    previous = None
    if isinstance(method, ast.FunctionDef) and assignment in method.body:
        index = method.body.index(assignment)
        if index:
            previous = method.body[index - 1]
    if (
        isinstance(method, ast.FunctionDef)
        and method.name == "setUpClass"
        and isinstance(candidate, ast.ClassDef)
        and [ast.unparse(item) for item in method.decorator_list] == ["classmethod"]
        and len(method.args.args) == 1
        and method.args.args[0].arg == "cls"
        and not method.args.posonlyargs
        and not method.args.kwonlyargs
        and method.args.vararg is None
        and method.args.kwarg is None
        and len(node.args) == 2
        and isinstance(node.args[0], ast.Name)
        and node.args[0].id == "cls"
        and isinstance(node.args[1], ast.Name)
        and isinstance(assignment, ast.Expr)
        and len(writes[method].get("cls", ())) == 1
        and (method, "cls") not in directives
        and isinstance(previous, ast.Expr)
        and isinstance(previous.value, ast.Call)
        and isinstance(previous.value.func, ast.Name)
        and previous.value.func.id == "build_fixture_database"
        and len(previous.value.args) == 2
        and ast.dump(previous.value.args[1], include_attributes=False)
        == ast.dump(node.args[1], include_attributes=False)
    ):
        return candidate, error
    if isinstance(method, ast.FunctionDef) and method.name == "setUpClass":
        return None, "native fixture resource owner is not an unmodified classmethod receiver"
    return None, error


def _classify_native_setup_factory(
    node: ast.Call,
    *,
    assignment: ast.AST | None,
    parents: dict[ast.AST, ast.AST],
    scopes: dict[ast.AST, ast.AST | None],
    writes: dict[ast.AST, dict[str, list[ast.AST]]],
    directives: dict[tuple[ast.AST, str], str],
    symbol: str,
    error: str | None,
) -> tuple[ast.ClassDef | None, str, str | None]:
    if not (isinstance(assignment, (ast.Assign, ast.AnnAssign)) and assignment.value is node):
        return None, symbol, error
    targets = assignment.targets if isinstance(assignment, ast.Assign) else (assignment.target,)
    candidate = parents.get(assignment)
    if not (
        isinstance(candidate, ast.ClassDef)
        and len(targets) == 1
        and isinstance(targets[0], ast.Name)
        and targets[0].id == "setUpClass"
    ):
        return None, symbol, error
    owner: ast.ClassDef | None = candidate
    names: list[str] = []
    scope: ast.AST | None = candidate
    while scope is not None:
        if isinstance(scope, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            names.append(scope.name)
        scope = scopes[scope]
    resolved_symbol = ".".join((*reversed(names), "setUpClass"))
    if (candidate, "setUpClass") in directives:
        owner = None
        error = "native fixture setUpClass is not assigned in the class namespace"
    elif len(writes[candidate].get("setUpClass", ())) != 1:
        error = "ambiguous native fixture setUpClass assignment"
    return owner, resolved_symbol, error


def _native_setup_inventory(
    tree: ast.Module, *, syntax: SyntaxSnapshot,
    functions: tuple[tuple[int, int, str], ...],
) -> tuple[_NativeSetupUse, ...]:
    """Recognize this fixture API by lexical imports, without executing helpers."""
    if not _has_native_setup_import(syntax):
        return ()

    parents = syntax.parents
    scopes, locations, bindings, writes, directives = _index_native_setup_scopes(tree, syntax)
    unknown_imports, redirects = _collect_native_setup_bindings(
        tree,
        syntax,
        scopes=scopes,
        locations=locations,
        bindings=bindings,
        writes=writes,
        directives=directives,
    )

    def outer(scope: ast.AST | None) -> ast.AST | None:
        if scope is None:
            return None
        scope = scopes[scope]
        while isinstance(scope, ast.ClassDef):
            scope = scopes[scope]
        return scope

    def lookup(name: str, scope: ast.AST | None) -> set[str]:
        while scope is not None:
            if (scope, name) in redirects:
                scope = redirects[(scope, name)]
                if scope is None:
                    break
            if name in bindings[scope]:
                kinds = bindings[scope][name]
                if isinstance(scope, ast.ClassDef):
                    # Class bodies have sequential namespace lookup. Rather
                    # than infer control flow, reject a class-local shadow of
                    # the imported API as ambiguous at its call site.
                    enclosing = lookup(name, outer(scope))
                    if enclosing.intersection({"factory", "finisher", "module", "package"}):
                        return kinds | enclosing
                return kinds
            scope = outer(scope)
        return {"other"}

    def identity(node: ast.AST) -> set[str]:
        if isinstance(node, ast.Name):
            return lookup(node.id, locations[node])
        if isinstance(node, ast.Attribute):
            return {
                "factory" if kind == "module" and node.attr in _NATIVE_FACTORY_NAMES
                else "finisher" if kind == "module" and node.attr in _NATIVE_FINISHER_NAMES
                else "module" if kind == "package" and node.attr == "native_database_fixture"
                else "other"
                for kind in identity(node.value)
            }
        return {"other"}

    rebound_attribute = any(
        isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del))
        and identity(node).intersection({"factory", "finisher", "module"})
        for node in syntax.walk()
    )
    uses = [
        _NativeSetupUse(node, None, _source_symbol(node, functions), "unresolved native fixture star import")
        for node in unknown_imports
    ]
    for node in syntax.walk():
        if isinstance(node, ast.Call) and identity(node.func).intersection({"factory", "finisher"}):
            symbol = _source_symbol(node, functions)
            kind = "finisher" if "finisher" in identity(node.func) else "factory"
            api = "finish_native_database" if kind == "finisher" else "native_database_setup"
            error = (
                "ambiguous native fixture factory binding"
                if identity(node.func) != {kind} or rebound_attribute
                else None
            )
            assignment = parents.get(node)
            if kind == "finisher":
                owner, error = _classify_native_setup_finisher(
                    node,
                    assignment=assignment,
                    locations=locations,
                    parents=parents,
                    writes=writes,
                    directives=directives,
                    error=error,
                )
            else:
                owner, symbol, error = _classify_native_setup_factory(
                    node,
                    assignment=assignment,
                    parents=parents,
                    scopes=scopes,
                    writes=writes,
                    directives=directives,
                    symbol=symbol,
                    error=error,
                )
            uses.append(_NativeSetupUse(node, owner, symbol, error, api))
        elif isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Load):
            kinds = identity(node)
            parent = parents.get(node)
            if kinds.intersection({"factory", "finisher"}) and not (isinstance(parent, ast.Call) and parent.func is node):
                uses.append(_NativeSetupUse(node, None, _source_symbol(node, functions), "unresolved native fixture factory alias"))
            elif "module" in kinds and isinstance(parent, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and parent.value is node:
                uses.append(_NativeSetupUse(node, None, _source_symbol(node, functions), "unresolved native fixture module alias"))
    return tuple(uses)


def _static_builder_inputs(
    call: ast.Call,
    *,
    call_name: str,
    environment: Mapping[str, tuple[str, ...]],
    root: Path,
    sources: DependencySourceScope,
) -> tuple[tuple[str, str], ...]:
    if call_name == "DeckEntry":
        name = call.args[0] if call.args else next(
            (item.value for item in call.keywords if item.arg == "name"), None,
        )
        return tuple(("card_name", value) for value in _expression_values(name, environment) or ())
    if call_name == "native_database_setup":
        arguments = [item.value for item in call.keywords if item.arg == "sources"]
        if (call.args or any(item.arg is None for item in call.keywords) or len(arguments) != 1
                or not isinstance(arguments[0], (ast.Tuple, ast.List))
                or any(not isinstance(item, ast.Constant) or not isinstance(item.value, str)
                       for item in arguments[0].elts)):
            raise CompactCIDependencyError("native fixture sources must be an explicit literal string tuple or list")
        values = tuple((root / "tests/fixtures" / item.value).as_posix() for item in arguments[0].elts)
    elif call_name == "build_fixture_database" and call.args:
        values = _fixture_argument_values(call.args[0], environment)
    else:
        return ()
    requirements = []
    for value in values:
        name = _relative_requirement_path(value, root=root, sources=sources)
        if (name is not None and name.startswith("tests/fixtures/") and name.endswith(".json")
                and sources.is_file(root / name)):
            requirements.append(("local_fixture_file", name))
    return tuple(requirements)


def _combine_local_builders(
    parsed: Mapping[Path, _ParsedSource],
    sources: DependencySourceScope,
) -> frozenset[str]:
    return frozenset().union(*(
        {
            node.name,
            *(
                (f"self.{node.name}", f"cls.{node.name}", f"{cls_name}.{node.name}")
                for cls_name in (_class_for_symbol(_source_symbol(node, sources.functions(value.tree))),)
                if cls_name
            ),
        }
        for value in parsed.values()
        for node in sources.builder_functions(value.tree, syntax=value.syntax)
    ))


def _propagate_inherited_class_modes(
    parsed: Mapping[Path, _ParsedSource],
    sources: DependencySourceScope,
    modes_by_path: Mapping[Path, tuple[dict[str, str], Mapping[tuple[str, str], str]]],
) -> dict[str, str]:
    combined_class_modes = {
        name: mode
        for class_modes, _ in modes_by_path.values()
        for name, mode in class_modes.items()
    }
    changed = True
    while changed:
        changed = False
        for value in parsed.values():
            for node in sources.class_nodes(value.tree, syntax=value.syntax):
                inherited = next(
                    (
                        combined_class_modes[_call_name(base)]
                        for base in node.bases
                        if _call_name(base) in combined_class_modes
                    ),
                    None,
                )
                if inherited is not None and node.name not in combined_class_modes:
                    combined_class_modes[node.name] = inherited
                    changed = True
                if node.name in combined_class_modes:
                    continue
                for stmt in node.body:
                    if (
                        isinstance(stmt, (ast.Assign, ast.AnnAssign))
                        and isinstance(stmt.value, ast.Attribute)
                        and stmt.value.attr in {"setUp", "setUpClass"}
                    ):
                        owner = _call_name(stmt.value.value)
                        if owner in combined_class_modes:
                            combined_class_modes[node.name] = combined_class_modes[owner]
                            changed = True
                            break
                    elif (
                        isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and stmt.name in {"setUp", "setUpClass"}
                    ):
                        for child in value.syntax.walk(stmt):
                            if (
                                isinstance(child, ast.Call)
                                and isinstance(child.func, ast.Attribute)
                                and child.func.attr in {"setUp", "setUpClass"}
                            ):
                                owner = _call_name(child.func.value)
                                if owner in combined_class_modes:
                                    combined_class_modes[node.name] = combined_class_modes[owner]
                                    changed = True
                                    break
                            elif (
                                isinstance(child, ast.Assign)
                                and isinstance(child.value, ast.Call)
                                and any(
                                    isinstance(t, ast.Attribute)
                                    and isinstance(t.value, ast.Name)
                                    and t.value.id in {"self", "cls"}
                                    and t.attr in {"db", "database"}
                                    for t in child.targets
                                )
                            ):
                                owner = _call_name(child.value.func)
                                if owner in combined_class_modes:
                                    combined_class_modes[node.name] = combined_class_modes[owner]
                                    changed = True
                                    break
                        if node.name in combined_class_modes:
                            break
    return combined_class_modes


def _collect_local_methods_by_class(
    parsed: Mapping[Path, _ParsedSource],
    sources: DependencySourceScope,
    combined_class_modes: Mapping[str, str],
) -> dict[str, set[str]]:
    local_methods_by_class: dict[str, set[str]] = {}
    for value in parsed.values():
        functions_here = sources.functions(value.tree)
        for node in value.syntax.walk(value.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                class_name = _class_for_symbol(_source_symbol(node, functions_here))
                if class_name and combined_class_modes.get(class_name) == "local":
                    local_methods_by_class.setdefault(class_name, set()).add(node.name)
    return local_methods_by_class


def _propagate_file_database_modes(
    tree: ast.AST,
    *,
    walk: Callable[[ast.AST], Iterable[ast.AST]],
    functions: tuple[tuple[int, int, str], ...],
    class_modes: dict[str, str],
    name_modes: dict[tuple[str, str], str],
    local_builders: frozenset[str],
) -> None:
    """Propagate local-DB modes through aliases, attribute hops, and loops."""
    for _ in range(3):
        progressed = False
        for assign in walk(tree):
            if isinstance(assign, (ast.ListComp, ast.GeneratorExp, ast.SetComp)):
                sym = _source_symbol(assign, functions)
                for gen in assign.generators:
                    if isinstance(gen.target, ast.Name) and isinstance(gen.iter, (ast.Tuple, ast.List)) and gen.iter.elts:
                        modes_here = {
                            _receiver_mode(elt, symbol=sym, class_modes=class_modes, name_modes=name_modes, local_builders=local_builders)
                            for elt in gen.iter.elts
                        }
                        if modes_here == {"local"} and name_modes.get((sym, gen.target.id)) != "local":
                            name_modes[(sym, gen.target.id)] = "local"
                            progressed = True
                continue
            if isinstance(assign, ast.For) and isinstance(assign.target, ast.Name) and isinstance(assign.iter, (ast.Tuple, ast.List)) and assign.iter.elts:
                sym = _source_symbol(assign, functions)
                modes_here = {
                    _receiver_mode(elt, symbol=sym, class_modes=class_modes, name_modes=name_modes, local_builders=local_builders)
                    for elt in assign.iter.elts
                }
                if modes_here == {"local"} and name_modes.get((sym, assign.target.id)) != "local":
                    name_modes[(sym, assign.target.id)] = "local"
                    progressed = True
                continue
            if not isinstance(assign, (ast.Assign, ast.AnnAssign)) or assign.value is None:
                continue
            sym = _source_symbol(assign, functions)
            targets = assign.targets if isinstance(assign, ast.Assign) else [assign.target]
            mode_val = None
            if isinstance(assign.value, ast.Call):
                cname = _call_name(assign.value.func).rsplit(".", 1)[-1]
                if cname in class_modes:
                    mode_val = class_modes[cname]
            elif isinstance(assign.value, ast.Attribute) and assign.value.attr in {"db", "database", "lookup", "by_oracle_id"}:
                mode_val = _receiver_mode(
                    assign.value.value if assign.value.attr in {"lookup", "by_oracle_id"} else assign.value,
                    symbol=sym, class_modes=class_modes,
                    name_modes=name_modes, local_builders=local_builders,
                )
            elif isinstance(assign.value, (ast.Name, ast.Attribute)):
                cname = _call_name(assign.value).rsplit(".", 1)[-1]
                if cname in class_modes:
                    mode_val = class_modes[cname]
            if mode_val is None:
                continue
            for target in targets:
                if isinstance(target, ast.Name) and name_modes.get((sym, target.id)) != mode_val:
                    name_modes[(sym, target.id)] = mode_val
                    progressed = True
                elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id in {"self", "cls"}:
                    if name_modes.get((sym, target.attr)) != mode_val:
                        name_modes[(sym, target.attr)] = mode_val
                        progressed = True
                    cname = _class_for_symbol(sym)
                    if cname and mode_val == "local" and class_modes.get(target.attr) != mode_val:
                        class_modes[target.attr] = mode_val
                        progressed = True
        if not progressed:
            break


def _discover_direct_lookup_requirements(
    call: ast.Call,
    *,
    call_name: str,
    direct_kind: str,
    module: str,
    relative: str,
    symbol: str,
    provenance: Provenance,
    environment: Mapping[str, tuple[str, ...]],
    walk: Callable[[ast.AST], Iterable[ast.AST]],
    function_nodes: Mapping[str, ast.AST],
    function_parameters: Mapping[str, set[str]],
    class_modes: Mapping[str, str],
    name_modes: Mapping[tuple[str, str], str],
    local_builders: frozenset[str],
    requirements: set[Requirement],
    dynamic: set[DynamicSite],
) -> bool:
    """Handle `lookup` / `by_oracle_id` calls; return True to skip remaining checks."""
    receiver = call.func.value if isinstance(call.func, ast.Attribute) else None
    # OracleNameChoice.lookup(database, submitted) resolves the
    # submitted name through its first argument.
    oracle_choice = (
        call_name == "lookup"
        and isinstance(receiver, ast.Name)
        and receiver.id == "OracleNameChoice"
        and len(call.args) == 2
    )
    if oracle_choice:
        receiver = call.args[0]
    if receiver is not None and _receiver_mode(
        receiver,
        symbol=symbol,
        class_modes=class_modes,
        name_modes=name_modes,
        local_builders=local_builders,
    ) == "local":
        return True
    if receiver is None and name_modes.get((symbol, call_name)) == "local":
        return True
    if (
        receiver is None
        and symbol in function_nodes
        and any(
            (
                isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                and child.name == call_name
                and child is not function_nodes[symbol]
            )
            or (
                isinstance(child, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == call_name for t in child.targets)
                and not (
                    isinstance(child.value, ast.Attribute)
                    and child.value.attr in {"lookup", "by_oracle_id"}
                )
            )
            for child in walk(function_nodes[symbol])
        )
    ):
        return True
    argument = call.args[1 if oracle_choice else 0]
    if (
        isinstance(argument, ast.Name)
        and argument.id in function_parameters.get(symbol, set())
    ):
        return True
    if isinstance(argument, ast.Attribute) and argument.attr in {
        "oracle_id",
        "printed_name",
    }:
        return True
    # A comprehension target is local to that expression.
    # Resolve only the direct one-generator lookup form.
    if isinstance(argument, ast.Name) and symbol in function_nodes:
        for comp in walk(function_nodes[symbol]):
            if (
                isinstance(comp, (ast.ListComp, ast.SetComp, ast.GeneratorExp))
                and comp.elt is call
                and len(comp.generators) == 1
            ):
                loop = comp.generators[0]
                if isinstance(loop.target, ast.Name) and loop.target.id == argument.id:
                    environment = dict(environment)
                    environment.pop(argument.id, None)
                    items = _expression_values(loop.iter, environment)
                    if items is not None:
                        environment[argument.id] = items
                break
    values = _expression_values(argument, environment)
    if values is None:
        dynamic.add(DynamicSite(module, relative, symbol, int(call.lineno), direct_kind))
    else:
        for item in values:
            requirements.add(Requirement(direct_kind, item, "static", provenance))
    return False


def _discover_deck_loader_requirements(
    call: ast.Call,
    *,
    module: str,
    relative: str,
    symbol: str,
    provenance: Provenance,
    environment: Mapping[str, tuple[str, ...]],
    root: Path,
    sources: DependencySourceScope,
    class_modes: Mapping[str, str],
    name_modes: Mapping[tuple[str, str], str],
    requirements: set[Requirement],
    dynamic: set[DynamicSite],
) -> None:
    if not (
        isinstance(call.func, ast.Attribute)
        and call.func.attr == "load"
        and _receiver_is_deck_loader(call.func.value)
        and call.args
    ):
        return
    class_name = _class_for_symbol(symbol)
    if class_modes.get(class_name) == "local" or _receiver_mode(
        call.func.value, symbol=symbol, class_modes=class_modes, name_modes=name_modes,
    ) == "local":
        return
    values = _expression_values(call.args[0], environment)
    if values is None:
        dynamic.add(DynamicSite(module, relative, symbol, int(call.lineno), "deck_file"))
        return
    for value in values:
        relative_path = _relative_requirement_path(value, root=root, sources=sources)
        if relative_path is None:
            dynamic.add(DynamicSite(module, relative, symbol, int(call.lineno), "deck_file"))
        else:
            requirements.add(Requirement("deck_file", relative_path, "static", provenance))


def _discover_wrapper_call_requirements(
    call: ast.Call,
    *,
    wrappers: Iterable[WrapperSpec],
    call_name: str,
    module: str,
    relative: str,
    symbol: str,
    provenance: Provenance,
    environment: Mapping[str, tuple[str, ...]],
    declared_sites: frozenset[tuple[str, str]],
    class_modes: Mapping[str, str],
    name_modes: Mapping[tuple[str, str], str],
    local_builders: frozenset[str],
    local_methods_by_class: Mapping[str, set[str]],
    requirements: set[Requirement],
    dynamic: set[DynamicSite],
) -> None:
    for wrapper in wrappers:
        if not wrapper.may_run(call):
            continue
        # A dynamic declaration can intentionally make a fixture-local
        # card part of the shared catalog. Preserve that checked input.
        if (relative, symbol) not in declared_sites:
            if wrapper.database_parameter is not None:
                receiver = _call_argument(call, *wrapper.database_parameter)
                if receiver is not None and _receiver_mode(
                    receiver, symbol=symbol, class_modes=class_modes,
                    name_modes=name_modes, local_builders=local_builders,
                ) == "local":
                    continue
            elif isinstance(call.func, ast.Attribute):
                target_val = call.func.value
                target_cls = (
                    _class_for_symbol(symbol)
                    if isinstance(target_val, ast.Name) and target_val.id in {"self", "cls"}
                    else None
                )
                if target_cls and call_name in local_methods_by_class.get(target_cls, ()):
                    continue
                if isinstance(target_val, ast.Name) and name_modes.get((symbol, target_val.id)) == "local":
                    continue
        argument = _call_argument(call, wrapper.parameter, wrapper.position)
        values = (
            wrapper.default_values
            if argument is None and wrapper.default_values
            else _expression_values(argument, environment)
        )
        if argument is None and values is None:
            continue
        if values is None:
            dynamic.add(DynamicSite(module, relative, symbol, int(call.lineno), wrapper.kind))
        else:
            for value in values:
                requirements.add(Requirement(wrapper.kind, value, "static", provenance))


def _discover_builder_call_requirements(
    call: ast.Call,
    *,
    native_setup: _NativeSetupUse | None,
    call_name: str,
    symbol: str,
    relative: str,
    provenance: Provenance,
    tree: ast.AST,
    walk: Callable[[ast.AST], Iterable[ast.AST]],
    environment: Mapping[str, tuple[str, ...]],
    module_environment: Mapping[str, tuple[str, ...]],
    function_nodes: Mapping[str, ast.AST],
    function_parameters: Mapping[str, set[str]],
    builder_literals: Mapping[str, tuple[str, ...]] | None,
    builder_environments: dict[str, Mapping[str, tuple[str, ...]]],
    root: Path,
    sources: DependencySourceScope,
    requirements: set[Requirement],
    discovery_errors: set[str],
) -> Mapping[str, tuple[str, ...]]:
    if builder_literals is None:
        builder_literals = _builder_module_literals(tree, module_environment)
    if symbol not in builder_environments:
        function = function_nodes.get(symbol)
        local_names = set(function_parameters.get(symbol, ()))
        if function is not None:
            local_names.update(
                node.id for node in walk(function)
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
            )
        builder_environments[symbol] = {
            **{name: values for name, values in builder_literals.items() if name not in local_names},
            **environment,
        }
    try:
        inputs = _static_builder_inputs(
            call,
            call_name=native_setup.api if native_setup is not None else call_name,
            environment=builder_environments[symbol],
            root=root,
            sources=sources,
        )
    except CompactCIDependencyError as exc:
        discovery_errors.add(f"{relative}::{symbol}:{call.lineno}: {exc}")
    else:
        for kind, requirement in inputs:
            requirements.add(Requirement(kind, requirement, "static", provenance))
    return builder_literals


def _index_function_signatures(
    tree: ast.AST,
    *,
    walk: Callable[[ast.AST], Iterable[ast.AST]],
    functions: tuple[tuple[int, int, str], ...],
) -> tuple[dict[str, ast.AST], dict[str, set[str]]]:
    function_parameters: dict[str, set[str]] = {}
    function_nodes: dict[str, ast.AST] = {}
    for node in walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbol = _source_symbol(node, functions)
            function_nodes[symbol] = node
            function_parameters[symbol] = {
                argument.arg
                for argument in (
                    *node.args.posonlyargs,
                    *node.args.args,
                    *node.args.kwonlyargs,
                )
            }
    return function_nodes, function_parameters


def _discover_file_requirements(
    *,
    module: str,
    path: Path,
    value: _ParsedSource,
    root: Path,
    sources: DependencySourceScope,
    native_setups: tuple[_NativeSetupUse, ...],
    local_class_modes: Mapping[str, str],
    raw_name_modes: Mapping[tuple[str, str], str],
    combined_class_modes: Mapping[str, str],
    combined_local_builders: frozenset[str],
    local_methods_by_class: Mapping[str, set[str]],
    wrappers_by_name: Mapping[str, list[WrapperSpec]],
    declared_sites: frozenset[tuple[str, str]],
    requirements: set[Requirement],
    dynamic: set[DynamicSite],
    discovery_errors: set[str],
) -> None:
    tree = value.tree
    walk = value.syntax.walk
    relative = path.relative_to(root).as_posix()
    functions = sources.functions(tree)
    native_calls: dict[ast.AST, _NativeSetupUse] = {}
    for use in native_setups:
        if use.error is not None:
            discovery_errors.add(f"{relative}::{use.symbol}:{use.node.lineno}: {use.error}")
        else:
            native_calls[use.node] = use
    environments = sources.environments(value, root=root)
    class_modes = {**combined_class_modes, **local_class_modes}
    name_modes = dict(raw_name_modes)
    _propagate_file_database_modes(
        tree,
        walk=walk,
        functions=functions,
        class_modes=class_modes,
        name_modes=name_modes,
        local_builders=combined_local_builders,
    )
    function_nodes, function_parameters = _index_function_signatures(
        tree, walk=walk, functions=functions
    )
    builder_literals: Mapping[str, tuple[str, ...]] | None = None
    builder_environments: dict[str, Mapping[str, tuple[str, ...]]] = {}
    for call in (node for node in walk(tree) if isinstance(node, ast.Call)):
        native_setup = native_calls.get(call)
        symbol = native_setup.symbol if native_setup is not None else _source_symbol(call, functions)
        environment = environments.get(symbol, environments["<module>"])
        provenance = Provenance(module, relative, symbol, int(call.lineno))
        call_name = _call_name(call.func)
        if native_setup is not None or call_name == "build_fixture_database" or (
            call_name == "DeckEntry" and class_modes.get(_class_for_symbol(symbol)) == "compact"
        ):
            builder_literals = _discover_builder_call_requirements(
                call,
                native_setup=native_setup,
                call_name=call_name,
                symbol=symbol,
                relative=relative,
                provenance=provenance,
                tree=tree,
                walk=walk,
                environment=environment,
                module_environment=environments["<module>"],
                function_nodes=function_nodes,
                function_parameters=function_parameters,
                builder_literals=builder_literals,
                builder_environments=builder_environments,
                root=root,
                sources=sources,
                requirements=requirements,
                discovery_errors=discovery_errors,
            )
        direct_kind = {"lookup": "card_name", "by_oracle_id": "oracle_id"}.get(call_name)
        if direct_kind is not None and call.args and _discover_direct_lookup_requirements(
            call,
            call_name=call_name,
            direct_kind=direct_kind,
            module=module,
            relative=relative,
            symbol=symbol,
            provenance=provenance,
            environment=environment,
            walk=walk,
            function_nodes=function_nodes,
            function_parameters=function_parameters,
            class_modes=class_modes,
            name_modes=name_modes,
            local_builders=combined_local_builders,
            requirements=requirements,
            dynamic=dynamic,
        ):
            continue
        _discover_deck_loader_requirements(
            call,
            module=module,
            relative=relative,
            symbol=symbol,
            provenance=provenance,
            environment=environment,
            root=root,
            sources=sources,
            class_modes=class_modes,
            name_modes=name_modes,
            requirements=requirements,
            dynamic=dynamic,
        )
        _discover_wrapper_call_requirements(
            call,
            wrappers=wrappers_by_name.get(call_name, ()),
            call_name=call_name,
            module=module,
            relative=relative,
            symbol=symbol,
            provenance=provenance,
            environment=environment,
            declared_sites=declared_sites,
            class_modes=class_modes,
            name_modes=name_modes,
            local_builders=combined_local_builders,
            local_methods_by_class=local_methods_by_class,
            requirements=requirements,
            dynamic=dynamic,
        )


def discover_module_requirements(
    module: str,
    *,
    root: Path,
    sources: DependencySourceScope | None = None,
    declared_sites: frozenset[tuple[str, str]] = frozenset(),
) -> tuple[tuple[Requirement, ...], tuple[DynamicSite, ...], tuple[str, ...]]:
    root = root.resolve()
    test_path = root / "tests" / f"{module}.py"
    if not test_path.is_file():
        return (), (), (f"Missing test source: tests/{module}.py",)
    try:
        sources = DependencySourceScope() if sources is None else sources
        paths = _local_support_paths(test_path, root=root, sources=sources)
        parsed = {path: sources.files.read(path) for path in paths}
    except (OSError, SyntaxError, UnicodeDecodeError) as exc:
        return (), (), (f"Cannot parse {test_path.relative_to(root)}: {exc}",)
    native_setups_by_path = {path: sources.native_setups(value) for path, value in parsed.items()}
    modes_by_path = {}
    for path, value in parsed.items():
        class_modes, name_modes = sources.database_modes(value)
        modes_by_path[path] = ({
            **{use.owner.name: "local" for use in native_setups_by_path[path]
               if use.owner is not None and use.error is None},
            **class_modes,
        }, name_modes)
    combined_local_builders = _combine_local_builders(parsed, sources)
    combined_class_modes = _propagate_inherited_class_modes(parsed, sources, modes_by_path)
    local_methods_by_class = _collect_local_methods_by_class(parsed, sources, combined_class_modes)
    wrappers_by_name: dict[str, list[WrapperSpec]] = {}
    for path, value in parsed.items():
        for wrapper in sources.wrappers(
            value, class_modes={**combined_class_modes, **modes_by_path[path][0]},
        ):
            wrappers_by_name.setdefault(wrapper.name, []).append(wrapper)

    requirements: set[Requirement] = set()
    dynamic: set[DynamicSite] = set()
    discovery_errors: set[str] = set()
    for path, value in parsed.items():
        local_class_modes, raw_name_modes = modes_by_path[path]
        _discover_file_requirements(
            module=module,
            path=path,
            value=value,
            root=root,
            sources=sources,
            native_setups=native_setups_by_path[path],
            local_class_modes=local_class_modes,
            raw_name_modes=raw_name_modes,
            combined_class_modes=combined_class_modes,
            combined_local_builders=combined_local_builders,
            local_methods_by_class=local_methods_by_class,
            wrappers_by_name=wrappers_by_name,
            declared_sites=declared_sites,
            requirements=requirements,
            dynamic=dynamic,
            discovery_errors=discovery_errors,
        )
    return tuple(sorted(requirements)), tuple(sorted(dynamic)), tuple(sorted(discovery_errors))


__all__ = [
    "CompactCIDependencyError",
    "DynamicSite",
    "Provenance",
    "Requirement",
    "discover_module_requirements",
    "fixture_paths",
    "index_fixture_ownership",
    "load_dependency_manifest",
]

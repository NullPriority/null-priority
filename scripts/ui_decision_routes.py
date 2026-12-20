"""Inventory issued decisions independently of the common completion router."""
import ast
from collections import defaultdict
from pathlib import Path


def _literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _dispatch(fn):
    for branch in ast.walk(fn):
        if not isinstance(branch, ast.If) or not isinstance(branch.test, ast.Compare):
            continue
        test = branch.test
        if ast.unparse(test.left) not in {"kind", "decision.kind"}:
            continue
        for value in ast.walk(test.comparators[0]):
            if kind := _literal(value):
                yield kind, branch.lineno


def _issuer(fn, call, tree, constants):
    args = {kw.arg: kw.value for kw in call.keywords}
    kind = args["kind"]
    if value := _literal(kind):
        return [value]
    if isinstance(kind, ast.Name) and kind.id in constants:
        return [constants[kind.id]]
    if ast.unparse(kind) == "decision.kind":
        # Only infer a reissued kind from the enclosing positive guard.
        for branch in ast.walk(fn):
            if (isinstance(branch, ast.If) and isinstance(branch.test, ast.Compare)
                    and ast.unparse(branch.test.left) == "decision.kind"
                    and isinstance(branch.test.ops[0], ast.Eq)
                    and any(call in ast.walk(stmt) for stmt in branch.body)
                    and (value := _literal(branch.test.comparators[0]))):
                return [value]
    if isinstance(kind, ast.Name) and kind.id == "kind" and fn.name == "_issue_battle_protector_choice":
        return [_literal(kw.value) for site in ast.walk(tree) if isinstance(site, ast.Call)
                and isinstance(site.func, ast.Attribute) and site.func.attr == fn.name
                for kw in site.keywords if kw.arg == "kind"]
    return []


def inventory(root: Path):
    routes = defaultdict(lambda: {"issuers": [], "completions": []})
    unresolved = []
    trees = {}
    constants = {}

    def literals(tree):
        return {target.id: _literal(node.value) for node in tree.body
                if isinstance(node, ast.Assign) and _literal(node.value)
                for target in node.targets if isinstance(target, ast.Name)}

    for file in sorted((root / "quorune").rglob("*.py")):
        source = file.read_text(encoding="utf-8-sig")
        if ".issue(" not in source and "dispatch_completed_decision" not in source:
            continue
        tree = ast.parse(source)
        trees[file.relative_to(root).as_posix()] = tree
        constants[file] = literals(tree)
    for path, tree in trees.items():
        file = root / path
        bindings = constants[file].copy()
        for node in tree.body:
            if not isinstance(node, ast.ImportFrom) or not node.module:
                continue
            base = file.parents[node.level - 1] if node.level else root
            module = base.joinpath(*node.module.split(".")).with_suffix(".py")
            if not module.is_file() or not any(alias.name.isupper() for alias in node.names):
                continue
            if module not in constants:
                constants[module] = literals(ast.parse(module.read_text(encoding="utf-8-sig")))
            for alias in node.names:
                if alias.name in constants[module]:
                    bindings[alias.asname or alias.name] = constants[module][alias.name]
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            owner = f"{path}#{fn.name}"
            if fn.name in {"dispatch_completed_decision", "_dispatch_completed_decision"}:
                for key, line in _dispatch(fn):
                    routes[key]["completions"].append({"owner": owner, "line": line})
            for call in ast.walk(fn):
                if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute)
                        or call.func.attr != "issue" or not any(k.arg == "kind" for k in call.keywords)):
                    continue
                row = {"owner": owner, "line": call.lineno, **{
                    k.arg: ast.unparse(k.value) for k in call.keywords
                    if k.arg in {"role", "actors", "allowed_actions", "simultaneous"}
                }}
                keys = _issuer(fn, call, tree, bindings)
                if not keys or None in keys:
                    unresolved.append(row)
                for key in filter(None, keys):
                    routes[key]["issuers"].append(row)
    return {"routes": dict(sorted(routes.items())), "unresolved": unresolved}

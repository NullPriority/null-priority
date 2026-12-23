"""Source evidence for the first argument of registered semantic completion.

Both legacy and v2 registry decoders produce SemanticChoiceContinuation. The
ordinary dispatcher passes that object, the answer and a snapshot query. No
handler is invoked and no source expressions or response data are serialized.
Call binding and whether a program can ever reach this branch are separate checks.
"""
from __future__ import annotations

import ast
from functools import lru_cache
import inspect
from pathlib import Path
import textwrap

ROOT = Path(__file__).resolve().parents[1]
MAPPING_METHODS = {"get", "items", "values", "keys", "pop", "setdefault", "update"}

# These are limits on the static finding. A direct read in complete says
# nothing about a different path which never calls that method.
ROUTES = {
    "automatic": "preparation_coordination._finish_preparation resumes without an issued request",
    "concession": "engine_coordination._complete_registered_semantic_choice can delegate a concession",
    "contribution": "mana_contribution_steps.complete_contribution_mana_choice can finish a mana substep",
    "departed_payer": "opponent_event_mana_payment.departed_payment_effects can substitute unpaid effects",
    "controlled_search": "controlled_search.resolve_controlled_finds can cause a second typed completion",
    "resumed_intent": "counter_coordination.resume_semantic_intent_completion can use a saved completion",
    "isolated": "vote.VOTE_REGISTRY is separate from the default registry",
}


@lru_cache(maxsize=2048)
def _source(fn):
    if not inspect.isfunction(fn):
        return None
    try:
        path = Path(inspect.getfile(fn)).resolve().relative_to(ROOT)
        lines, start = inspect.getsourcelines(fn)
        node = ast.parse(textwrap.dedent("".join(lines))).body[0]
    except (OSError, ValueError, TypeError, SyntaxError):
        return None
    if isinstance(node, ast.FunctionDef):
        return node, f"{path.as_posix()}#{fn.__qualname__}", start - 1
    return None


def _method(handler, name):
    method = inspect.getattr_static(type(handler), name, None)
    if isinstance(method, (staticmethod, classmethod)):
        return method.__func__, int(isinstance(method, classmethod))
    return method, 1


def _automatic_only(handler):
    """Only direct preparations with no request. A forwarded return stays unknown."""
    from scripts.ui_choice_discovery import bind_preparation, preparation_factory

    fn, _ = _method(handler, "prepare")
    source = _source(fn)
    if source is None:
        return False
    returns = [node.value for node in ast.walk(source[0]) if isinstance(node, ast.Return)]
    if not returns:
        return False
    for expr in returns:
        if not isinstance(expr, ast.Call):
            return False
        factory = preparation_factory(expr, source[0], fn)
        if factory is not None:
            if factory.__name__ != "automatic_preparation":
                return False
            try:
                bind_preparation(expr, factory)
            except TypeError:
                return False
            continue
        if not isinstance(expr.func, ast.Name):
            return False
        if expr.func.id != "SemanticChoicePreparation":
            return False
        kwargs = {kw.arg: kw.value for kw in expr.keywords}
        request = expr.args[0] if expr.args else kwargs.get("request")
        if not isinstance(request, ast.Constant) or request.value is not None:
            return False
        if not isinstance(kwargs.get("auto_continue"), ast.Call):
            return False
    return True


def _nodes(node, guarded=False):
    """Walk one scope, separating reads subject to branching or exception recovery."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
        return
    if isinstance(node, (ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp)):
        # Only the first iterable is evaluated eagerly outside the nested scope.
        yield from _nodes(node.generators[0].iter, guarded)
        return
    yield node, guarded
    for child in ast.iter_child_nodes(node):
        conditional = (
            isinstance(node, (ast.If, ast.IfExp, ast.While)) and child is not node.test
            or isinstance(node, ast.BoolOp) and child is not node.values[0]
            or isinstance(node, ast.Compare) and child in node.comparators[1:]
            or isinstance(node, (ast.Try, ast.TryStar, ast.For, ast.Match, ast.With))
        )
        yield from _nodes(child, guarded or conditional)


def _reads(fn, position, *, helpers=True):
    """Report mapping operations only on the argument itself, never on .effect."""
    source = _source(fn)
    if not source:
        return [], False
    method, owner, offset = source
    args = method.args.posonlyargs + method.args.args
    if len(args) <= position:
        return [], False
    name = args[position].arg
    guarded = False
    typed = False
    reads = []
    for statement in method.body:
        nodes = list(_nodes(statement, guarded))
        if any(isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, (ast.Store, ast.Del))
               for node, _ in nodes):
            # Never attribute reads of a rebound local to the original argument.
            break
        for node, conditional in nodes:
            if isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(node.value, ast.Name):
                if node.value.id != name or not isinstance(node.ctx, ast.Load):
                    continue
                access = "subscript" if isinstance(node, ast.Subscript) else node.attr
                if access in {"effect", "semantic_frame", "handler_id", "stack_ref"}:
                    typed = True
                if access in MAPPING_METHODS or access == "subscript":
                    reads.append({"source": owner, "line": node.lineno + offset, "access": access,
                                  "conditional": conditional})
            elif helpers and isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                # Follow one direct, module-level Python helper with the same argument.
                child = fn.__globals__.get(node.func.id)
                if not inspect.isfunction(child) or child.__module__ is None:
                    continue
                if child.__module__ != fn.__module__ and not child.__module__.startswith("quorune.semantic_choices."):
                    continue
                for i, arg in enumerate(node.args):
                    if isinstance(arg, ast.Starred):
                        break
                    if isinstance(arg, ast.Name) and arg.id == name:
                        nested, _ = _reads(child, i, helpers=False)
                        for hit in nested:
                            reads.append({**hit, "via_line": node.lineno + offset,
                                          "conditional": hit["conditional"] or conditional})
        if isinstance(statement, (ast.Return, ast.Raise)):
            break
        if isinstance(statement, (ast.If, ast.Try, ast.TryStar, ast.Match, ast.For, ast.While)):
            guarded = True
    return reads, typed


def review(handler):
    """Describe ordinary typed dispatch only. Never infer authority from a parameter name."""
    fn, position = _method(handler, "complete")
    source = _source(fn)
    if not source:
        return {"status": "uncertain", "source": None, "reads": [], "route_exceptions": []}
    reads, typed = _reads(fn, position)
    module = fn.__module__
    routes = ["concession", "departed_payer", "resumed_intent"]
    if module == "quorune.semantic_choices.mana_contribution_draw":
        routes.append("contribution")
    if module == "quorune.semantic_choices.vote":
        routes.append("isolated")
    if _automatic_only(handler):
        routes.append("automatic")
        status = "skipped_no_input"
    elif any(not r["conditional"] and "via_line" not in r for r in reads):
        status = "direct_mapping_read"
    elif any(not r["conditional"] for r in reads):
        status = "helper_mapping_read"
    elif reads:
        status = "conditional_mapping_read"
    elif typed:
        status = "typed_access"
    else:
        status = "uncertain"
    return {"status": status, "source": source[1], "reads": reads, "route_exceptions": routes}

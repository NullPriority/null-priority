"""Infer guarded scalar specializations for otherwise untyped Python functions."""
import ast
from collections import defaultdict
from copy import deepcopy


class UnrepresentedInference(ValueError):
    pass


def python_name(value):
    return {str: "str", int: "int", bool: "bool"}.get(type(value))


def inferred_parameters(function):
    options = defaultdict(set)
    all_parameters = (*function.args.posonlyargs, *function.args.args, *function.args.kwonlyargs)
    untyped = {parameter.arg for parameter in all_parameters if parameter.annotation is None}

    def suggest(owner, value):
        name = python_name(value.value) if isinstance(value, ast.Constant) else None
        if name and isinstance(owner, ast.Name) and owner.id in untyped:
            options[owner.id].add(name)

    positional = (*function.args.posonlyargs, *function.args.args)
    for parameter, fallback in zip(positional[len(positional) - len(function.args.defaults):], function.args.defaults):
        suggest(ast.Name(id=parameter.arg), fallback)
    for parameter, fallback in zip(function.args.kwonlyargs, function.args.kw_defaults):
        suggest(ast.Name(id=parameter.arg), fallback)

    for node in ast.walk(function):
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(
            node.ops[0], (ast.Eq, ast.NotEq, ast.Gt, ast.GtE, ast.Lt, ast.LtE),
        ):
            suggest(node.left, node.comparators[0])
            suggest(node.comparators[0], node.left)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Sub, ast.Mult, ast.Add, ast.FloorDiv, ast.Mod)):
            suggest(node.left, node.right)
            suggest(node.right, node.left)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
            if node.func.value.id in untyped and node.func.attr in {
                "startswith", "endswith", "replace", "lower", "upper", "casefold",
            }:
                options[node.func.value.id].add("str")
    result = {name: next(iter(found)) for name, found in options.items() if len(found) == 1}
    if untyped - result.keys():
        raise UnrepresentedInference("parameters have insufficient or conflicting scalar evidence")
    return result


def inferred_result(function, parameter_kind, expression, optional, none):
    kinds = set()

    def scan(nodes, locals_):
        for node in nodes:
            if isinstance(node, ast.Return):
                kinds.add(expression(node.value, locals_).kind)
            elif isinstance(node, ast.If):
                scan(node.body, dict(locals_))
                scan(node.orelse, dict(locals_))
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
                if name in locals_:
                    raise UnrepresentedInference("return inference would cross mutable assignment")
                locals_[name] = expression(node.value, locals_).kind
            else:
                raise UnrepresentedInference("return inference encountered a non-scalar statement")

    statements = function.body[1:] if ast.get_docstring(function, clean=False) is not None else function.body
    scan(statements, dict(parameter_kind))
    if len(kinds) == 1 and none not in kinds:
        return next(iter(kinds))
    if len(kinds) == 2 and none in kinds:
        return optional(next(kind for kind in kinds if kind != none))
    raise UnrepresentedInference("return values do not form a closed scalar type")


def infer(function, annotation, expression, optional, none):
    updated = deepcopy(function)
    names = inferred_parameters(updated)
    args = (*updated.args.posonlyargs, *updated.args.args, *updated.args.kwonlyargs)
    for arg in args:
        if arg.annotation is None:
            arg.annotation = ast.Name(id=names[arg.arg], ctx=ast.Load())

    def python_annotation(kind):
        if kind.name == "optional":
            return ast.BinOp(left=python_annotation(kind.item), op=ast.BitOr(), right=ast.Constant(None))
        if kind.name in {"bool", "int", "str"}:
            return ast.Name(id=kind.name, ctx=ast.Load())
        raise UnrepresentedInference("inferred return is a compound type")

    new_result = None
    if updated.returns is None:
        result = inferred_result(updated, {arg.arg: annotation(arg.annotation) for arg in args},
                                 expression, optional, none)
        updated.returns = python_annotation(result)
        new_result = ast.unparse(updated.returns)
    if not names and not new_result:
        raise UnrepresentedInference("no scalar annotations were inferred")
    return ast.fix_missing_locations(updated), {"parameters": names, "return": new_result}

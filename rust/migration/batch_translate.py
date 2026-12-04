"""Batch-generate checked Rust for the statically represented Python subset."""
import argparse
import ast
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
import subprocess

from migration_inventory import read_blob
from infer_primitives import UnrepresentedInference, infer


class Unsupported(ValueError):
    """A construct requires another lowering rule before it can be emitted."""


@dataclass(frozen=True, slots=True)
class Kind:
    name: str
    item: "Kind | None" = None

    def rust(self):
        primitive = {"int": "i64", "bool": "bool", "str": "String", "character": "char"}
        if self.name == "optional":
            return f"Option<{self.item.rust()}>"
        if self.name in {"list", "tuple"}:
            return f"Vec<{self.item.rust()}>"
        if self.name == "map":
            return f"Vec<(String, {self.item.rust()})>"
        return primitive[self.name]


INT, BOOL, STR, NONE = map(Kind, ("int", "bool", "str", "none"))
CHAR = Kind("character")
SCALARS = {"int": INT, "bool": BOOL, "str": STR}
REFERENCE_BUILTINS = {
    tool.__name__: tool for tool in (len, min, max, abs, str, bool, int, tuple, list, sum, all, any, sorted)
}


def annotation(node):
    if isinstance(node, ast.Constant) and type(node.value) is str:
        return annotation(ast.parse(node.value, mode="eval").body)
    if isinstance(node, ast.Name) and node.id in SCALARS:
        return SCALARS[node.id]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        if isinstance(node.right, ast.Constant) and node.right.value is None:
            return Kind("optional", annotation(node.left))
        if isinstance(node.left, ast.Constant) and node.left.value is None:
            return Kind("optional", annotation(node.right))
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
        if node.value.id in {"list", "Optional"}:
            return Kind("list" if node.value.id == "list" else "optional", annotation(node.slice))
        if node.value.id == "tuple" and isinstance(node.slice, ast.Tuple) and len(node.slice.elts) == 2:
            first, second = node.slice.elts
            if isinstance(second, ast.Constant) and second.value is Ellipsis:
                return Kind("tuple", annotation(first))
        if node.value.id in {"dict", "Mapping"} and isinstance(node.slice, ast.Tuple) and len(node.slice.elts) == 2:
            key, value = map(annotation, node.slice.elts)
            if key == STR and value in (INT, BOOL, STR):
                return Kind("map", value)
    raise Unsupported("annotation")


def rust_string(value):
    escaped = []
    for char in value:
        point = ord(char)
        if 0xD800 <= point <= 0xDFFF:
            raise Unsupported("unpaired surrogate")
        if char in ('"', "\\"):
            escaped.append("\\" + char)
        elif point < 32 or point == 127:
            escaped.append(f"\\u{{{point:x}}}")
        else:
            escaped.append(char)
    return '"' + "".join(escaped) + '"'


def literal(value, kind):
    if kind == STR and type(value) is str:
        return f"String::from({rust_string(value)})"
    if kind == BOOL and type(value) is bool:
        return "true" if value else "false"
    if kind == INT and type(value) is int and -(2**63) <= value < 2**63:
        return f"{value}i64"
    if kind.name == "optional":
        return "None" if value is None else f"Some({literal(value, kind.item)})"
    if kind.name in {"list", "tuple"} and type(value) is (list if kind.name == "list" else tuple):
        return "vec![" + ", ".join(literal(item, kind.item) for item in value) + "]"
    if kind.name == "map" and type(value) is dict:
        return "vec![" + ", ".join(f"({literal(key, STR)}, {literal(item, kind.item)})"
                                   for key, item in value.items()) + "]"
    raise Unsupported("literal representation")


def name_of(identifier):
    return "py_" + identifier.encode("ascii").decode("ascii")


@dataclass(frozen=True, slots=True)
class Expression:
    kind: Kind
    rust: str


def cast(expression, expected):
    if expression.kind == expected:
        return expression.rust
    if expected.name == "optional":
        if expression.kind == NONE:
            return "None"
        if expression.kind == expected.item:
            return f"Some({expression.rust})"
    if expected == STR and expression.kind == CHAR:
        return f"String::from({expression.rust})"
    raise Unsupported("inconsistent expression types")


def truthy(value):
    if value.kind == BOOL:
        return value.rust
    if value.kind == INT:
        return f"({value.rust} != 0)"
    if value.kind == CHAR:
        return f"{{ let _ = {value.rust}; true }}"
    if value.kind == STR or value.kind.name in {"list", "tuple", "map"}:
        return f"!({value.rust}).is_empty()"
    if value.kind.name == "optional":
        return f"({value.rust}).is_some_and(|value| {truthy(Expression(value.kind.item, 'value'))})"
    if value.kind == NONE:
        return "false"
    raise Unsupported("truthiness of an unrepresented value")


def predicate(node, bindings):
    if isinstance(node, ast.BoolOp):
        operator = " && " if isinstance(node.op, ast.And) else " || "
        return "(" + operator.join(predicate(value, bindings) for value in node.values) + ")"
    return truthy(expression(node, bindings))


def iteration(source):
    if source.kind == STR:
        return CHAR, f"({source.rust}).chars()"
    if source.kind.name in {"list", "tuple"}:
        return source.kind.item, f"({source.rust}).into_iter()"
    if source.kind.name == "map":
        return STR, f"({source.rust}).into_iter().map(|(key, _)| key)"
    raise Unsupported("iteration over an unrepresented value")


def comprehension(node, bindings, result):
    if len(node.generators) != 1:
        raise Unsupported("nested comprehension")
    rule = node.generators[0]
    if rule.is_async or not isinstance(rule.target, ast.Name):
        raise Unsupported("comprehension target")
    item_kind, values = iteration(expression(rule.iter, bindings))
    local = {**bindings, rule.target.id: item_kind}
    target = name_of(rule.target.id)
    condition = " && ".join(predicate(test, local) for test in rule.ifs) or "true"
    emitted = cast(expression(node.elt, local, result.item), result.item)
    return Expression(result,
                      f"{{ let mut collected = Vec::new(); for {target} in {values} "
                      f"{{ if {condition} {{ collected.push({emitted}); }} }} collected }}")


def expression(node, bindings, expected=None):
    lower = lambda item, kind=None: expression(item, bindings, kind)
    if isinstance(node, ast.Name):
        if hasattr(node, "_linked_constant"):
            value = node._linked_constant
            kind = SCALARS[type(value).__name__]
            return Expression(kind, literal(value, kind))
        if node.id not in bindings:
            raise Unsupported("external or untyped name")
        kind = bindings[node.id]
        name = name_of(node.id)
        return Expression(kind, name if kind in (INT, BOOL, CHAR) else f"{name}.clone()")
    if isinstance(node, ast.Constant):
        if node.value is None:
            return Expression(NONE, "None")
        kind = SCALARS.get(type(node.value).__name__)
        if kind is not None:
            return Expression(kind, literal(node.value, kind))
    if isinstance(node, (ast.List, ast.Tuple)):
        family = "list" if type(node) is ast.List else "tuple"
        if expected is None or expected.name != family:
            raise Unsupported("collection without a declared element type")
        data = ", ".join(cast(lower(item, expected.item), expected.item) for item in node.elts)
        return Expression(expected, f"vec![{data}]")
    if isinstance(node, ast.ListComp) and expected is not None and expected.name == "list":
        return comprehension(node, bindings, expected)
    if isinstance(node, ast.IfExp):
        yes = lower(node.body, expected)
        no = lower(node.orelse, expected or yes.kind)
        result = expected or yes.kind
        test = predicate(node.test, bindings)
        return Expression(result, f"(if {test} {{ {cast(yes, result)} }} else {{ {cast(no, result)} }})")
    if isinstance(node, ast.BoolOp):
        operator = " && " if isinstance(node.op, ast.And) else " || "
        return Expression(BOOL, "(" + operator.join(cast(lower(value), BOOL) for value in node.values) + ")")
    if isinstance(node, ast.UnaryOp):
        if isinstance(node.op, ast.Not):
            return Expression(BOOL, f"!({predicate(node.operand, bindings)})")
        operand = lower(node.operand)
        if isinstance(node.op, ast.USub):
            return Expression(INT, f"({cast(operand, INT)}).checked_neg()?")
        if isinstance(node.op, ast.UAdd):
            return Expression(INT, cast(operand, INT))
    if isinstance(node, ast.BinOp):
        left, right = lower(node.left), lower(node.right)
        arithmetic = {ast.Add: "checked_add", ast.Sub: "checked_sub", ast.Mult: "checked_mul"}
        if type(node.op) in arithmetic and left.kind == right.kind == INT:
            return Expression(INT, f"({left.rust}).{arithmetic[type(node.op)]}({right.rust})?")
        if left.kind == right.kind == INT and isinstance(node.op, (ast.FloorDiv, ast.Mod)):
            method = "floor_div" if isinstance(node.op, ast.FloorDiv) else "python_mod"
            return Expression(INT, f"{method}({left.rust}, {right.rust})?")
        if isinstance(node.op, ast.Add) and left.kind == right.kind == STR:
            return Expression(STR, f"({left.rust} + &({right.rust}))")
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        left, right_node = lower(node.left), node.comparators[0]
        op = node.ops[0]
        if isinstance(op, (ast.In, ast.NotIn)) and isinstance(right_node, (ast.List, ast.Tuple, ast.Set)):
            if contains_ordered_map(left.kind):
                raise Unsupported("mapping equality")
            values = [cast(lower(item), left.kind) for item in right_node.elts]
            if not values:
                return Expression(BOOL, "true" if isinstance(op, ast.NotIn) else "false")
            negate = "!" if isinstance(op, ast.NotIn) else ""
            return Expression(BOOL, f"{negate}[{', '.join(values)}].contains(&({left.rust}))")
        right = lower(right_node)
        if isinstance(op, (ast.Eq, ast.NotEq)) and {left.kind, right.kind} == {STR, CHAR}:
            character, string = (left, right) if left.kind == CHAR else (right, left)
            if isinstance(node.left, ast.Constant) or isinstance(right_node, ast.Constant):
                literal_node = right_node if left.kind == CHAR else node.left
                if isinstance(literal_node, ast.Constant) and type(literal_node.value) is str:
                    text = literal_node.value
                    if len(text) != 1:
                        constant = "true" if isinstance(op, ast.NotEq) else "false"
                        return Expression(BOOL, f"{{ let _ = {character.rust}; {constant} }}")
                    operator = "!=" if isinstance(op, ast.NotEq) else "=="
                    return Expression(BOOL, f"({character.rust} {operator} '\\u{{{ord(text):x}}}')")
            negate = "!" if isinstance(op, ast.NotEq) else ""
            return Expression(BOOL, f"{negate}same_character({character.rust}, &({string.rust}))")
        if isinstance(op, (ast.Is, ast.IsNot)) and right.kind == NONE and left.kind.name == "optional":
            method = "is_none" if isinstance(op, ast.Is) else "is_some"
            return Expression(BOOL, f"({left.rust}).{method}()")
        if isinstance(op, (ast.In, ast.NotIn)):
            negate = "!" if isinstance(op, ast.NotIn) else ""
            if right.kind == STR and left.kind == STR:
                return Expression(BOOL, f"{negate}({right.rust}).contains(&*({left.rust}))")
            if (right.kind.name in {"list", "tuple"} and left.kind == right.kind.item
                    and not contains_ordered_map(left.kind)):
                return Expression(BOOL, f"{negate}({right.rust}).contains(&({left.rust}))")
            if right.kind.name == "map" and left.kind == STR:
                return Expression(BOOL, f"{{ let key = {left.rust}; {negate}({right.rust}).iter().any(|(item, _)| *item == key) }}")
        operators = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.Gt: ">", ast.LtE: "<=", ast.GtE: ">="}
        if type(op) in (ast.Eq, ast.NotEq):
            if left.kind.name == "optional" and left.kind.item == right.kind:
                right = Expression(left.kind, cast(right, left.kind))
            elif right.kind.name == "optional" and right.kind.item == left.kind:
                left = Expression(right.kind, cast(left, right.kind))
        if (type(op) in operators and left.kind == right.kind and left.kind != NONE
                and not contains_ordered_map(left.kind)):
            if type(op) in (ast.Eq, ast.NotEq) or left.kind in (INT, BOOL, STR):
                return Expression(BOOL, f"({left.rust} {operators[type(op)]} {right.rust})")
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id in bindings:
            raise Unsupported("lexically shadowed builtin")
        if hasattr(node, "_linked_signature"):
            symbol, arguments, result = node._linked_signature
            values = ", ".join(cast(lower(arg, kind), kind) for arg, (_, kind) in zip(node.args, arguments, strict=True))
            return Expression(result, f"{symbol}({values})?")
        if (isinstance(node.func, ast.Name) and node.func.id in {"tuple", "list"}
                and len(node.args) == 1 and not node.keywords and isinstance(node.args[0], ast.GeneratorExp)
                and expected is not None and expected.name == node.func.id):
            return comprehension(node.args[0], bindings, expected)
        return call(node, lower)
    if isinstance(node, ast.Subscript) and not isinstance(node.slice, ast.Slice):
        value, index = lower(node.value), lower(node.slice)
        if value.kind.name in {"tuple", "list"} and index.kind == INT:
            return Expression(value.kind.item, f"sequence_at(&({value.rust}), {index.rust})?")
        if value.kind.name == "map" and index.kind == STR:
            return Expression(value.kind.item, f"{{ let items = {value.rust}; let key = {index.rust}; "
                              "items.into_iter().find(|(item, _)| *item == key).map(|(_, value)| value)? }")
        if value.kind == STR and index.kind == INT:
            return Expression(CHAR, f"python_character_at(&({value.rust}), {index.rust})?")
    raise Unsupported("expression:" + type(node).__name__)


def call(node, lower):
    if node.keywords or any(isinstance(arg, ast.Starred) for arg in node.args):
        raise Unsupported("keyword or unpacked call")
    args = [lower(arg) for arg in node.args]
    if isinstance(node.func, ast.Name):
        name = node.func.id
        if name == "len" and len(args) == 1:
            value = args[0]
            if value.kind == STR:
                return Expression(INT, f"i64::try_from(({value.rust}).chars().count()).ok()?")
            if value.kind.name in {"list", "tuple", "map"}:
                return Expression(INT, f"i64::try_from(({value.rust}).len()).ok()?")
        if name in {"min", "max"} and len(args) == 2 and all(arg.kind == INT for arg in args):
            return Expression(INT, f"std::cmp::{name}({args[0].rust}, {args[1].rust})")
        if args and args[0].kind.name in {"list", "tuple"}:
            sequence = args[0]
            element = sequence.kind.item
            if name == "sum" and element == INT and (len(args) == 1 or len(args) == 2 and args[1].kind == INT):
                initial = args[1].rust if len(args) == 2 else "0_i64"
                return Expression(INT, f"({sequence.rust}).into_iter().try_fold({initial}, i64::checked_add)?")
            if name in {"min", "max"} and len(args) == 1 and element in (INT, BOOL, STR):
                return Expression(element, f"({sequence.rust}).into_iter().{name}()?")
            if name in {"all", "any"} and len(args) == 1 and element in (INT, BOOL, STR):
                item = truthy(Expression(element, "item"))
                return Expression(BOOL, f"({sequence.rust}).into_iter().{name}(|item| {item})")
            if name == "sorted" and len(args) == 1 and element in (INT, BOOL, STR):
                return Expression(Kind("list", element),
                                  f"{{ let mut items = {sequence.rust}; items.sort(); items }}")
        if name == "abs" and len(args) == 1 and args[0].kind == INT:
            return Expression(INT, f"({args[0].rust}).checked_abs()?")
        if name == "str" and len(args) == 1:
            value = args[0]
            if value.kind == STR:
                return value
            if value.kind == INT:
                return Expression(STR, f"({value.rust}).to_string()")
            if value.kind == BOOL:
                return Expression(STR, f"String::from(if {value.rust} {{ \"True\" }} else {{ \"False\" }})")
        if name == "bool" and len(args) == 1:
            return Expression(BOOL, truthy(args[0]))
        if name == "int" and len(args) == 1:
            if args[0].kind == INT:
                return args[0]
            if args[0].kind == BOOL:
                return Expression(INT, f"i64::from({args[0].rust})")
        raise Unsupported("call:" + name)
    if isinstance(node.func, ast.Attribute):
        value = lower(node.func.value)
        if (value.kind.name == "map" and node.func.attr == "get" and len(args) in (1, 2)
                and args[0].kind == STR):
            kind = value.kind.item
            if len(args) == 1 or args[1].kind == NONE:
                return Expression(Kind("optional", kind),
                                  f"{{ let items = {value.rust}; let key = {args[0].rust}; "
                                  "items.into_iter().find(|(item, _)| *item == key).map(|(_, value)| value) }")
            if args[1].kind == kind:
                return Expression(kind, f"{{ let items = {value.rust}; let key = {args[0].rust}; "
                                  f"let default = {args[1].rust}; "
                                  "items.into_iter().find(|(item, _)| *item == key).map_or(default, |(_, value)| value) }")
        if (node.func.attr == "count" and len(args) == 1
                and value.kind.name in {"list", "tuple"} and args[0].kind == value.kind.item
                and not contains_ordered_map(value.kind.item)):
            return Expression(INT, f"{{ let needle = {args[0].rust}; "
                              f"i64::try_from(({value.rust}).iter().filter(|item| **item == needle).count()).ok()? }}")
        if node.func.attr == "isspace" and not args:
            if value.kind == CHAR:
                return Expression(BOOL, f"python_whitespace({value.rust})")
            if value.kind == STR:
                return Expression(BOOL, f"python_string_is_space(&({value.rust}))")
        if value.kind == STR:
            attr = node.func.attr
            if attr in {"lower", "upper", "casefold"} and not args:
                op = "upper" if attr == "upper" else "lower"
                return Expression(STR, f"ascii_{op}({value.rust})?")
            if attr in {"startswith", "endswith"} and len(args) == 1 and args[0].kind == STR:
                method = "starts_with" if attr == "startswith" else "ends_with"
                return Expression(BOOL, f"({value.rust}).{method}(&*({args[0].rust}))")
            if attr == "replace" and len(args) == 2 and all(arg.kind == STR for arg in args):
                return Expression(STR, f"({value.rust}).replace(&*({args[0].rust}), &*({args[1].rust}))")
            if attr == "strip" and not args:
                return Expression(STR, f"({value.rust}).trim_matches(python_whitespace).to_owned()")
            if attr == "split" and len(args) == 1 and args[0].kind == STR:
                return Expression(Kind("list", STR), f"python_split(&({value.rust}), &({args[0].rust}))?")
            if attr == "join" and len(args) == 1 and args[0].kind.name in {"list", "tuple"} and args[0].kind.item == STR:
                return Expression(STR, f"({args[0].rust}).join(&({value.rust}))")
            if attr == "count" and len(args) == 1 and args[0].kind == STR:
                return Expression(INT, f"i64::try_from(({value.rust}).matches(&*({args[0].rust})).count()).ok()?")
    raise Unsupported("dynamic call")


def append_owners(function):
    parents = {id(child): node for node in ast.walk(function) for child in ast.iter_child_nodes(node)}
    appended = {node.value.id for node in ast.walk(function)
                if isinstance(node, ast.Attribute) and node.attr == "append" and isinstance(node.value, ast.Name)}
    for owner in appended:
        uses = [node for node in ast.walk(function) if isinstance(node, ast.Name) and node.id == owner]
        stores = [parents[id(node)] for node in uses if isinstance(node.ctx, ast.Store)]
        if (len(stores) != 1 or not isinstance(stores[0], ast.AnnAssign)
                or not isinstance(stores[0].value, ast.List) or stores[0].value.elts
                or annotation(stores[0].annotation).name != "list"):
            raise Unsupported("append would cross a mutable list alias")
        for node in uses:
            if not isinstance(node.ctx, ast.Load):
                continue
            parent = parents[id(node)]
            if isinstance(parent, ast.Return):
                continue
            if isinstance(parent, ast.Attribute) and parent.attr == "append":
                continue
            if isinstance(parent, ast.Call) and isinstance(parent.func, ast.Attribute) and parent.func.attr == "join":
                continue
            raise Unsupported("append would cross a mutable list alias")
    return appended


def block(statements, bindings, result, appended, mutable, indentation=4, in_loop=False):
    contents = []
    returns = False
    space = " " * indentation
    for node in statements:
        if returns:
            raise Unsupported("unreachable Python statement")
        if isinstance(node, ast.Return):
            contents.append(f"{space}return Some({cast(expression(node.value, bindings, result), result)});")
            returns = True
        elif isinstance(node, ast.If):
            test = predicate(node.test, bindings)
            yes, yes_returns = block(node.body, dict(bindings), result, appended, mutable, indentation + 4, in_loop)
            no, no_returns = block(node.orelse, dict(bindings), result, appended, mutable, indentation + 4, in_loop)
            contents.extend((f"{space}if {test} {{", *yes, f"{space}}}"))
            if no:
                contents.extend((f"{space}else {{", *no, f"{space}}}"))
            returns = yes_returns and no_returns
        elif isinstance(node, ast.For):
            if node.orelse or not isinstance(node.target, ast.Name) or node.target.id in bindings:
                raise Unsupported("loop target or else")
            kind, source = iteration(expression(node.iter, bindings))
            locals_ = {**bindings, node.target.id: kind}
            body, _ = block(node.body, locals_, result, appended, mutable, indentation + 4, True)
            qualifier = "mut " if node.target.id in mutable else ""
            contents.extend((f"{space}for {qualifier}{name_of(node.target.id)} in {source} {{", *body, f"{space}}}"))
        elif isinstance(node, ast.Continue) and in_loop:
            contents.append(f"{space}continue;")
            returns = True
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
            target = node.target.id
            if bindings.get(target) != INT or type(node.op) not in {ast.Add, ast.Sub, ast.Mult}:
                raise Unsupported("augmented assignment")
            combined = ast.BinOp(left=ast.Name(id=target), op=node.op, right=node.value)
            contents.append(f"{space}{name_of(target)} = {cast(expression(combined, bindings), INT)};")
        elif (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
              and isinstance(node.value.func, ast.Attribute) and node.value.func.attr == "append"):
            call_node = node.value
            owner = call_node.func.value
            if (not isinstance(owner, ast.Name) or owner.id not in appended or call_node.keywords
                    or len(call_node.args) != 1 or owner.id not in bindings):
                raise Unsupported("append receiver")
            item_kind = bindings[owner.id].item
            item = cast(expression(call_node.args[0], bindings, item_kind), item_kind)
            contents.append(f"{space}{name_of(owner.id)}.push({item});")
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if len(targets) != 1 or not isinstance(targets[0], ast.Name):
                raise Unsupported("unpacked assignment")
            target = targets[0].id
            if target in bindings:
                kind = bindings[target]
                if kind not in (BOOL, INT, STR) or isinstance(node, ast.AnnAssign):
                    raise Unsupported("assignment crosses an unrepresented value")
                emitted = cast(expression(node.value, bindings, kind), kind)
                contents.append(f"{space}{name_of(target)} = {emitted};")
                continue
            expected = annotation(node.annotation) if isinstance(node, ast.AnnAssign) else None
            value = expression(node.value, bindings, expected)
            kind = expected or value.kind
            if kind == NONE:
                raise Unsupported("undeclared nullable variable")
            bindings[target] = kind
            qualifier = "mut " if target in mutable else ""
            contents.append(f"{space}let {qualifier}{name_of(target)} = {cast(value, kind)};")
        else:
            raise Unsupported("statement:" + type(node).__name__)
    return contents, returns


@dataclass(frozen=True, slots=True)
class Unit:
    path: str
    function: ast.FunctionDef
    arguments: tuple[tuple[str, Kind], ...]
    result: Kind
    symbol: str
    source_sha256: str
    lines: int
    rust: str
    dependencies: tuple["Unit", ...] = ()
    constants: tuple[tuple[str, str | int | bool], ...] = ()


def compile_function(path, node, lines, local_units=None, module_constants=None):
    args = node.args
    if node.decorator_list or args.vararg or args.kwarg:
        raise Unsupported("signature")
    arguments = tuple((item.arg, annotation(item.annotation))
                      for item in (*args.posonlyargs, *args.args, *args.kwonlyargs))
    if len(arguments) > 10:
        raise Unsupported("argument count")
    result = annotation(node.returns)
    body = node.body
    if ast.get_docstring(node, clean=False) is not None:
        body = body[1:]
    stores = Counter(child.id for child in ast.walk(node) if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store))
    stores.update(name for name, _ in arguments)
    dependencies = {}
    constants = {}
    if local_units or module_constants:
        node = deepcopy(node)
        body = node.body[1:] if ast.get_docstring(node, clean=False) is not None else node.body
        for child in ast.walk(node):
            if (module_constants and isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load)
                    and child.id not in stores and child.id in module_constants):
                child._linked_constant = constants[child.id] = module_constants[child.id]
            if (not isinstance(child, ast.Call) or not isinstance(child.func, ast.Name)
                    or child.func.id in stores or child.keywords
                    or any(isinstance(arg, ast.Starred) for arg in child.args)):
                continue
            callee = local_units.get(child.func.id) if local_units else None
            if (callee is None or callee.function.args.kwonlyargs
                    or len(child.args) != len(callee.arguments)):
                continue
            child._linked_signature = callee.symbol, callee.arguments, callee.result
            dependencies[child.func.id] = callee
    appended = append_owners(node)
    mutable = appended | {name for name, occurrences in stores.items() if occurrences > 1}
    statements, returns = block(body, dict(arguments), result, appended, mutable)
    if not returns:
        raise Unsupported("implicit return")
    identity = getattr(node, "_migration_identity", node.name)
    symbol = "rule_" + sha256(f"{path}:{identity}".encode()).hexdigest()[:20]
    params = ", ".join(f"{'mut ' if name in mutable else ''}{name_of(name)}: {kind.rust()}" for name, kind in arguments)
    rust = "\n".join((f"pub fn {symbol}({params}) -> Option<{result.rust()}> {{", *statements, "}"))
    source = "\n".join(lines[node.lineno - 1:node.end_lineno])
    return Unit(path, node, arguments, result, symbol, sha256(source.encode()).hexdigest(),
                sum(bool(line.strip()) for line in source.splitlines()), rust,
                tuple(dependencies.values()), tuple(constants.items()))


def linked_units(unit):
    dependencies = {}

    def collect(current):
        for dependency in current.dependencies:
            if dependency.symbol not in dependencies:
                dependencies[dependency.symbol] = dependency
                collect(dependency)

    collect(unit)
    return tuple(dependencies.values())


def module_link_candidates(tree):
    """Require a uniquely bound direct module definition for each linked target."""
    names = Counter()
    pending = list(tree.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names[node.name] += 1
            for field, value in ast.iter_fields(node):
                if field != "body":
                    if isinstance(value, ast.AST):
                        pending.append(value)
                    elif isinstance(value, list):
                        pending.extend(item for item in value if isinstance(item, ast.AST))
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if alias.name == "*":
                    return (), {}
                names[alias.asname or alias.name.split(".")[0]] += 1
            continue
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names[node.id] += 1
        if isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and node.name:
            names[node.name] += 1
        if isinstance(node, ast.MatchMapping) and node.rest:
            names[node.rest] += 1
        pending.extend(ast.iter_child_nodes(node))
    global_writes = set()
    for child in ast.walk(tree):
        if isinstance(child, ast.Global):
            global_writes.update(child.names)
        elif isinstance(child, ast.Call) and isinstance(child.func, ast.Name) and child.func.id in {"exec", "globals"}:
            return (), {}
    if REFERENCE_BUILTINS.keys() & (names.keys() | global_writes):
        return (), {}
    def unique(name):
        return names[name] == 1 and name not in global_writes

    functions = tuple(node for node in tree.body
                      if isinstance(node, ast.FunctionDef) and not node.type_params and unique(node.name))
    constants = {}
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id.isupper() and unique(node.targets[0].id)
                and isinstance(node.value, ast.Constant) and type(node.value.value).__name__ in SCALARS):
            constants[node.targets[0].id] = node.value.value
    return functions, constants


def compile_module_links(path, tree, lines):
    candidates, constants = module_link_candidates(tree)
    names = {node.name for node in candidates}
    if not any((isinstance(child, ast.Call) and isinstance(child.func, ast.Name) and child.func.id in names)
               or (isinstance(child, ast.Name) and child.id in constants)
               for node in candidates for child in ast.walk(node)):
        return {}
    compiled = {}
    proofs = {}
    while True:
        before = len(compiled)
        for node in candidates:
            if node.name in compiled:
                continue
            try:
                unit = compile_function(path, node, lines, compiled, constants)
                proof = differential_tests(unit)
            except (Unsupported, SyntaxError, UnicodeError):
                continue
            compiled[node.name] = unit
            proofs[node.lineno] = unit, proof
        if len(compiled) == before:
            return proofs


def sampled(kind):
    if kind == INT:
        return (0, 1, -1, 2, -3, 17, 2**63 - 1, -(2**63))
    if kind == BOOL:
        return (False, True)
    if kind == STR:
        return ("", "A", "ABC", "A-3", "abc", "Åßé", "a\nb", "snake_case")
    if kind.name == "optional":
        return (None, *sampled(kind.item)[:4])
    pool = sampled(kind.item)
    if kind.name == "map":
        values = pool[:3]
        names = ("z", "A", "abc")[:len(values)]
        return ({}, {"A": pool[0]}, dict(zip(names, values, strict=True)))
    if kind.name == "list":
        return ([], [pool[0]], [*pool[:3]])
    return ((), (pool[0],), tuple(pool[:3]))


def ordinary(value):
    if type(value) is int:
        return abs(value) < 1000
    if type(value) is str:
        return value.isascii()
    if type(value) in (list, tuple):
        return all(ordinary(item) for item in value)
    if type(value) is dict:
        return all(ordinary(key) and ordinary(item) for key, item in value.items())
    return True


def differential_tests(unit):
    from random import Random

    # The emitter admits only closed expressions, local values, and these
    # builtins. Import permissions and application objects never enter this scope.
    closure = (*linked_units(unit), unit)
    reference_name = "_migration_reference"
    names = {current.function.name for current in closure}
    while reference_name in names:
        reference_name = "_" + reference_name
    nodes = [
        ast.FunctionDef(
            name=reference_name if current is unit else current.function.name,
            args=ast.arguments(posonlyargs=[], args=[ast.arg(arg=name) for name, _ in current.arguments],
                               kwonlyargs=[], kw_defaults=[], defaults=[]),
            body=current.function.body,
            decorator_list=[],
            type_params=[],
        )
        for current in closure
    ]
    namespace = {name: value for current in closure for name, value in current.constants}
    namespace["__builtins__"] = REFERENCE_BUILTINS
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), unit.path, "exec"), namespace)
    reference = namespace[reference_name]
    language = tuple(dict.fromkeys(
        node.value for current in closure for node in ast.walk(current.function)
        if isinstance(node, ast.Constant) and type(node.value) is str and 0 < len(node.value) <= 128
    ))
    domains = []
    for _, kind in unit.arguments:
        domain = sampled(kind)
        if kind == STR:
            domain = tuple(dict.fromkeys((*domain, "~", "/", "~0~1", "nested/a~b", "a(b(c)d)e", "(a) (b)", " (a", *language,
                                          *(f"example {word} ending" for word in language))))
        domains.append(domain)
    if len(domains) <= 2:
        cases = tuple(product(*domains))
    else:
        rng = Random(unit.source_sha256)
        cases = tuple(dict.fromkeys(tuple(map(repr, row)) for row in (
            tuple(rng.choice(domain) for domain in domains) for _ in range(64)
        )))
        cases = tuple(tuple(ast.literal_eval(value) for value in row) for row in cases)
    tests = [f"    #[test]\n    fn check_{unit.symbol}() {{", "        let mut native_executions = 0;"]
    fallback = 0
    successful = 0
    has_large_literals = any(isinstance(node, ast.Constant) and type(node.value) is int and abs(node.value) >= 1000
                             for current in closure for node in ast.walk(current.function))
    for values in cases:
        params = ", ".join(literal(value, kind) for value, (_, kind) in zip(values, unit.arguments))
        call_site = f"{unit.symbol}({params})"
        try:
            expected = literal(reference(*values), unit.result)
        except (ArithmeticError, LookupError, ValueError):
            tests.append(f"        assert_eq!({call_site}, None);")
            fallback += 1
        else:
            successful += 1
            # Intermediates may be outside i64 even if the final value fits.
            # Require ordinary inputs to run natively and allow checked
            # fallback on wide integers and unresolved Unicode operations.
            if not has_large_literals and all(ordinary(value) for value in values):
                tests.append(f"        assert_eq!({call_site}, Some({expected})); native_executions += 1;")
            else:
                tests.append(f"        if let Some(actual) = {call_site} {{ assert_eq!(actual, {expected}); native_executions += 1; }}")
    if not successful:
        raise Unsupported("no representable differential examples")
    tests.append("        assert!(native_executions > 0, \"all inputs incorrectly used fallback\");")
    tests.append("    }")
    return "\n".join(tests), len(cases), fallback


RUST_RUNTIME = r"""
use std::convert::TryFrom;

fn ascii_lower(input: String) -> Option<String> {
    input.is_ascii().then(|| input.to_ascii_lowercase())
}
fn ascii_upper(input: String) -> Option<String> {
    input.is_ascii().then(|| input.to_ascii_uppercase())
}
fn python_whitespace(ch: char) -> bool {
    matches!(ch, '\u{9}'..='\u{d}' | '\u{1c}'..='\u{20}' | '\u{85}' | '\u{a0}' | '\u{1680}'
        | '\u{2000}'..='\u{200a}' | '\u{2028}' | '\u{2029}' | '\u{202f}' | '\u{205f}' | '\u{3000}')
}
fn python_string_is_space(input: &str) -> bool {
    !input.is_empty() && input.chars().all(python_whitespace)
}
fn same_character(left: char, right: &str) -> bool {
    let mut points = right.chars();
    points.next() == Some(left) && points.next().is_none()
}
fn python_character_at(input: &str, index: i64) -> Option<char> {
    if index < 0 {
        input.chars().rev().nth(usize::try_from(-index.checked_add(1)?).ok()?)
    } else {
        input.chars().nth(usize::try_from(index).ok()?)
    }
}
fn python_split(input: &str, delimiter: &str) -> Option<Vec<String>> {
    (!delimiter.is_empty()).then(|| input.split(delimiter).map(String::from).collect())
}
fn sequence_at<T: Clone>(input: &[T], index: i64) -> Option<T> {
    let offset = if index < 0 { i64::try_from(input.len()).ok()?.checked_add(index)? } else { index };
    input.get(usize::try_from(offset).ok()?).cloned()
}
fn floor_div(left: i64, right: i64) -> Option<i64> {
    let quotient = left.checked_div(right)?;
    let remainder = left.checked_rem(right)?;
    if remainder != 0 && remainder.is_negative() != right.is_negative() {
        quotient.checked_sub(1)
    } else {
        Some(quotient)
    }
}
fn python_mod(left: i64, right: i64) -> Option<i64> {
    let remainder = left.checked_rem(right)?;
    if remainder != 0 && remainder.is_negative() != right.is_negative() {
        remainder.checked_add(right)
    } else {
        Some(remainder)
    }
}
"""


def emit_bindings(units, selection, output, source_files):
    chosen = {f"{unit.path}:{unit.function.name}": unit for unit in units}
    missing = set(selection) - chosen.keys()
    if missing:
        raise ValueError(f"Unrepresented selected functions {sorted(missing)}")
    names = [chosen[key].function.name.removeprefix("_") for key in selection]
    if len(set(names)) != len(selection):
        raise ValueError("Native exports require unique function names")
    if any(not re.fullmatch(r"[a-z][a-z0-9_]*", name) for name in names):
        raise ValueError("Native exports require ordinary lowercase function names")
    bodies = ["// Generated by batch_translate.py from the source regions listed below."]
    wrappers, registrations = [], []
    maps = set()
    linked_batch = any(chosen[key].dependencies or chosen[key].constants for key in selection)
    included = set()
    linked_exports = []
    for key, name in zip(selection, names):
        unit = chosen[key]
        if contains_ordered_map(unit.result) or any(
            contains_ordered_map(kind) and kind.name != "map" for _, kind in unit.arguments
        ):
            raise ValueError(f"{key} needs a nested or result mapping adapter before binding")
        if linked_batch:
            dependencies = linked_units(unit)
            for current in (*dependencies, unit):
                if current.symbol in included:
                    continue
                included.add(current.symbol)
                bodies.extend((f"// {current.path}:{current.function.name} source SHA-256 {current.source_sha256}",
                               current.rust, ""))
            bodies.extend((f"pub use self::{unit.symbol} as {name};", ""))
            if dependencies or unit.constants:
                sources = ", ".join(
                    f"({rust_string(current.path)}, {rust_string(current.function.name)}, "
                    f"{rust_string(current.source_sha256)})"
                    for current in (unit, *dependencies)
                )
                linked_exports.append(
                    f"({rust_string(name)}, {rust_string(unit.path)}, "
                    f"{rust_string(source_files[unit.path])}, vec![{sources}])"
                )
        else:
            bodies.extend((
                f"// {key} source SHA-256 {unit.source_sha256}",
                unit.rust.replace(unit.symbol, name, 1),
                "",
            ))
        params, normalization = [], []
        for arg, kind in unit.arguments:
            variable = name_of(arg)
            if kind.name == "map":
                maps.add(kind.item.name)
                params.append(f"{variable}: &Bound<'_, PyAny>")
                normalization.append(f"        let {variable} = read_{kind.item.name}_map({variable})?;")
            else:
                params.append(f"{variable}: {kind.rust()}")
        values = ", ".join(name_of(arg) for arg, _ in unit.arguments)
        wrappers.extend((
            f'    #[pyfunction(name = "{name}")]',
            f"    fn export_{name}({', '.join(params)}) -> Option<{unit.result.rust()}> {{",
            *normalization,
            f"        super::{name}({values})",
            "    }",
        ))
        registrations.append(f"        module.add_function(wrap_pyfunction!(export_{name}, module)?)?;")
    if linked_exports:
        exports = ", ".join(linked_exports)
        registrations.append(f'        module.add("LINKED_SOURCE_CLOSURES", vec![{exports}])?;')
    generated = "\n".join(bodies)
    for helper in ("ascii_lower", "ascii_upper", "sequence_at", "floor_div", "python_mod",
                   "python_character_at", "python_split", "python_string_is_space", "same_character",
                   "python_whitespace"):
        if re.search(r"\b" + helper + r"\b", generated):
            match = re.search(r"^fn " + helper + r"(?:<[^\n]+>)?\(.*?^}", RUST_RUNTIME, re.MULTILINE | re.DOTALL)
            generated += "\n" + match.group() + "\n"
    generated += "\n".join((
        "", '#[cfg(feature = "python")]', "pub mod python {", "    use pyo3::prelude::*;", "",
        *emit_map_input_helpers(maps),
        *wrappers, "",
        "    pub fn install(module: &Bound<'_, PyModule>) -> PyResult<()> {",
        *registrations, "        Ok(())", "    }", "}", "",
    ))
    output.write_text(generated, encoding="utf-8", newline="\n")


def contains_ordered_map(kind):
    return kind.name == "map" or (kind.item is not None and contains_ordered_map(kind.item))


def emit_map_input_helpers(kinds):
    if not kinds:
        return []
    imports = ["PyDict", "PyString"]
    if "bool" in kinds:
        imports.append("PyBool")
    if "int" in kinds:
        imports.append("PyInt")
    lines = ["    use pyo3::types::{" + ", ".join(imports) + "};", ""]
    readers = {
        "bool": "item.cast_exact::<PyBool>().ok()?.is_true()",
        "int": "item.cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?",
        "str": "item.cast_exact::<PyString>().ok()?.to_str().ok()?.to_owned()",
    }
    for kind in sorted(kinds):
        lines += [
            f"    fn read_{kind}_map(value: &Bound<'_, PyAny>) -> Option<Vec<(String, {SCALARS[kind].rust()})>> {{",
            "        let value = value.cast_exact::<PyDict>().ok()?;",
            "        value.iter().map(|(name, item)| {",
            "            let name = name.cast_exact::<PyString>().ok()?.to_str().ok()?.to_owned();",
            f"            Some((name, {readers[kind]}))",
            "        }).collect()",
            "    }",
            "",
        ]
    return lines


def compile_supported(path, node, lines, registry, infer_types):
    try:
        return compile_function(path, node, lines), None, None
    except Unsupported as original:
        if node.decorator_list or node.args.vararg or node.args.kwarg:
            raise
        candidates = [(node, None)]
        if registry is not None:
            from lower_readers import UnrepresentedReader, lower_reader
            try:
                candidates.append(lower_reader(path, node, registry))
            except UnrepresentedReader:
                pass
        for candidate, projected in candidates:
            if projected is not None:
                try:
                    return compile_function(path, candidate, lines), projected, None
                except Unsupported:
                    pass
            if infer_types:
                try:
                    typed, inference = infer(candidate, annotation, expression, lambda kind: Kind("optional", kind), NONE)
                    return compile_function(path, typed, lines), projected, inference
                except (Unsupported, UnrepresentedInference):
                    pass
        raise original from None


def unspecified_annotation(node):
    if node is None:
        return True
    value = node.value if isinstance(node, ast.Constant) else ast.unparse(node)
    return value in ("Any", "typing.Any")


def compile_observed_signature(path, node, lines, witness):
    source = "\n".join(lines[node.lineno - 1:node.end_lineno])
    if sha256(source.encode()).hexdigest() != witness["source_sha256"]:
        raise ValueError(f"Observed types use a different source region at {path}:{node.name}")
    for evidence in witness["primitive_signatures"]:
        typed = deepcopy(node)
        arguments = (*typed.args.posonlyargs, *typed.args.args, *typed.args.kwonlyargs)
        if set(evidence["arguments"]) != {argument.arg for argument in arguments}:
            continue
        try:
            for argument in arguments:
                observed = ast.parse(evidence["arguments"][argument.arg], mode="eval").body
                actual = annotation(observed)
                if unspecified_annotation(argument.annotation):
                    argument.annotation = observed
                elif annotation(argument.annotation) != actual:
                    raise Unsupported("observed argument differs from its declared type")
            observed = ast.parse(evidence["result"], mode="eval").body
            actual = annotation(observed)
            if unspecified_annotation(typed.returns):
                typed.returns = observed
            elif annotation(typed.returns) != actual:
                raise Unsupported("observed result differs from its declared type")
            unit = compile_function(path, typed, lines)
        except (Unsupported, SyntaxError):
            continue
        return unit, None, {"normal_path_signature": evidence}
    raise Unsupported("observed signatures need further lowering")


def source_functions(tree, include_static_methods):
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node, node.name, None
        elif include_static_methods and isinstance(node, ast.ClassDef):
            for method in node.body:
                if not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                qualified = f"{node.name}.{method.name}"
                if len(method.decorator_list) != 1 or ast.unparse(method.decorator_list[0]) != "staticmethod":
                    yield method, qualified, "class or instance dispatch"
                    continue
                candidate = deepcopy(method)
                candidate._migration_identity = qualified
                candidate.decorator_list = []
                yield candidate, qualified, None


def translate(repo, revision, output, selections=(), binding=None, project_readers=False, infer_types=False,
              profile_types=None, link_local=False, include_static_methods=False):
    repo = repo.resolve()
    git = lambda *args: subprocess.check_output(("git", "-C", str(repo), *args))
    commit = git("rev-parse", "--verify", revision + "^{commit}").decode().strip()
    observed = {}
    if profile_types is not None:
        receipt = json.loads(profile_types.read_bytes())
        if receipt.get("source_commit") != commit or not receipt.get("tests_passed"):
            raise ValueError("Observed signatures require a passing control at the exact source commit")
        observed = {row["function"]: row for row in receipt["witnesses"] if row.get("primitive_signatures")}
    entries = git("ls-tree", "-r", "-z", commit, "quorune", "server", "simctl.py").split(b"\0")
    registry = None
    if project_readers:
        from lower_readers import build_registry
        registry = build_registry(repo, commit)
    rejected = Counter()
    emitted, tests, manifest, reports, units = [], [], [], [], []
    bound_paths = {key.split(":", 1)[0] for key in selections}
    source_files = {}
    with subprocess.Popen(("git", "-C", str(repo), "cat-file", "--batch"),
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as stream:
        for entry in entries:
            if not entry:
                continue
            detail, name = entry.split(b"\t", 1)
            mode, kind, oid = detail.split()
            path = name.decode("utf-8")
            if not path.endswith(".py") or kind != b"blob" or mode == b"120000":
                continue
            source = read_blob(stream, oid).decode("utf-8")
            if path in bound_paths:
                source_files[path] = sha256(source.encode()).hexdigest()
            lines = source.splitlines()
            parsed = ast.parse(source, filename=path)
            linked = compile_module_links(path, parsed, lines) if link_local else {}
            for node, identity, owner_blocker in source_functions(parsed, include_static_methods):
                try:
                    if owner_blocker is not None:
                        raise Unsupported(owner_blocker)
                    if isinstance(node, ast.AsyncFunctionDef):
                        raise Unsupported("async orchestration")
                    if node.lineno in linked:
                        unit, (proof, examples, required_fallbacks) = linked[node.lineno]
                        projected = inference = None
                    else:
                        try:
                            unit, projected, inference = compile_supported(path, node, lines, registry, infer_types)
                        except Unsupported:
                            witness = observed.get(f"{path}:{identity}")
                            if witness is None:
                                raise
                            unit, projected, inference = compile_observed_signature(path, node, lines, witness)
                        proof, examples, required_fallbacks = differential_tests(unit)
                except (Unsupported, SyntaxError, UnicodeError) as exc:
                    reason = str(exc)
                    rejected[reason] += 1
                    reports.append({"path": path, "line": node.lineno, "function": identity, "reason": reason})
                    continue
                emitted.append(f"/// {path}:{node.lineno} {identity}\n{unit.rust}")
                tests.append(proof)
                if projected is None and inference is None:
                    units.append(unit)
                manifest.append({"path": path, "function": identity, "begin": node.lineno, "end": node.end_lineno,
                                 "baseline_lines": unit.lines, "source_sha256": unit.source_sha256,
                                 "candidate_symbol": unit.symbol, "examples": examples, "required_fallbacks": required_fallbacks,
                                 "projection": projected, "inference": inference,
                                 "module_constants": dict(unit.constants),
                                 "direct_rust_calls": [{"function": other.function.name, "source_sha256": other.source_sha256}
                                                       for other in unit.dependencies]})
        stream.stdin.close()
        if stream.wait() != 0:
            raise ValueError("Git failed while reading the exact source")
    output.mkdir(parents=True, exist_ok=True)
    (output / "Cargo.toml").write_text(
        '[package]\nname = "quorune-automatic-rules-audit"\nversion = "0.1.0"\nedition = "2024"\npublish = false\n',
        encoding="ascii",
    )
    (output / "src").mkdir(exist_ok=True)
    result = "\n\n".join((RUST_RUNTIME, *emitted, "#[cfg(test)]\nmod checks {\n    use super::*;\n" + "\n".join(tests), "}"))
    result = "#![allow(dead_code, unused_variables, unused_parens, unused_mut)]\n" + result + "\n"
    (output / "src/lib.rs").write_text(result, encoding="utf-8")
    scope = ("top-level functions and class methods in tracked backend Python"
             if include_static_methods else "top-level Python functions in tracked engine and server paths")
    report = {"source_commit": commit, "scan": scope,
              "output_sha256": sha256(result.encode()).hexdigest(),
              "emitted_functions": manifest, "unsupported_reasons": dict(rejected), "unsupported_functions": reports}
    (output / "translation-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if binding is not None:
        emit_bindings(units, selections, binding, source_files)
    print(f"{len(manifest)} generated functions, {sum(row['examples'] for row in manifest)} differential inputs, "
          f"{sum(rejected.values())} functions require further lowering")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--binding", type=Path, help="Emit Rust/Python bindings for selected functions")
    parser.add_argument("--select", action="append", default=[], help="Select a path:function native export")
    parser.add_argument("--project-readers", action="store_true", help="Lower direct typed model reads into Rust input fields")
    parser.add_argument("--infer-primitives", action="store_true", help="Compile conservative untyped scalar specializations")
    parser.add_argument("--observed-types", type=Path, help="Candidate specialization from a passing exact-source type trace")
    parser.add_argument("--link-local", action="store_true", help="Link exact typed module siblings directly in Rust")
    parser.add_argument("--include-static-methods", action="store_true",
                        help="Lower closed static methods and report remaining class dispatch")
    args = parser.parse_args()
    if bool(args.binding) != bool(args.select):
        parser.error("--binding and --select are used together")
    if args.binding and args.include_static_methods:
        parser.error("Static methods are emitted for the standalone sweep, without Python adapters")
    translate(args.repo, args.revision, args.output, args.select, args.binding, args.project_readers, args.infer_primitives,
              args.observed_types, args.link_local, args.include_static_methods)

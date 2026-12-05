"""Lower the closed, read-only subset of Python model validation."""
import ast
from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace

from batch_translate import rust_string


class UnsupportedValidation(ValueError):
    pass


VALIDATION_SUPPORT = """
#[derive(Debug, PartialEq, Eq)]
pub struct ValidationError {
    pub kind: &'static str,
    pub message: &'static str,
}
"""


def own_field(node, fields):
    if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id == "self" and node.attr in fields):
        return f"self.r#{node.attr}", fields[node.attr]
    raise UnsupportedValidation("validation reads a computed or external value")


def scalar(node, fields):
    if isinstance(node, ast.Constant):
        value = node.value
        if type(value) is bool:
            return str(value).lower(), "bool"
        if type(value) is int and -(2**63) <= value < 2**63:
            return f"{value}i64", "i64"
        if type(value) is str:
            return rust_string(value), "str"
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        target, kind = scalar(node.operand, fields)
        if kind == "i64":
            return f"-({target})", kind
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "len" and len(node.args) == 1 and not node.keywords:
        if isinstance(node.args[0], ast.Call):
            value, kind = scalar(node.args[0], fields)
            if kind == "str":
                return f"({value}.chars().count() as i64)", "i64"
        source, kind = own_field(node.args[0], fields)
        if kind.name == "String":
            return f"({source}.chars().count() as i64)", "i64"
        if kind.name in {"Vec", "FrozenMap", "std::collections::BTreeSet", "std::collections::BTreeMap"}:
            return f"({source}.len() as i64)", "i64"
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "strip" and not node.args and not node.keywords):
        source, kind = own_field(node.func.value, fields)
        if kind.name == "String":
            return f"super::python_strip({source}.as_str())", "str"
    expr, kind = own_field(node, fields)
    if kind.name == "String":
        return f"{expr}.as_str()", "str"
    if kind.name in {"bool", "i64", "f64"}:
        return expr, kind.name
    raise UnsupportedValidation("validation compares a non-scalar field")


def compared(node, fields):
    op, right = node.ops[0], node.comparators[0]
    if isinstance(op, (ast.Is, ast.IsNot)):
        source, kind = own_field(node.left, fields)
        if isinstance(right, ast.Constant) and right.value is None:
            if kind.name != "Option":
                raise UnsupportedValidation("null check on a non-optional field")
            return f"{source}.{'is_some' if isinstance(op, ast.IsNot) else 'is_none'}()"
        if isinstance(right, ast.Constant) and type(right.value) is bool and kind.name == "bool":
            return f"({'!' if isinstance(op, ast.IsNot) else ''}({source} == {str(right.value).lower()}))"
        raise UnsupportedValidation("unrepresented identity comparison")
    left, left_type = scalar(node.left, fields)
    if isinstance(op, (ast.In, ast.NotIn)) and isinstance(right, (ast.Set, ast.Tuple, ast.List)):
        values = [scalar(item, fields) for item in right.elts]
        if any(kind != left_type for _, kind in values):
            raise UnsupportedValidation("mixed membership types")
        entries = ", ".join(value for value, _ in values)
        return f"{'!' if isinstance(op, ast.NotIn) else ''}[{entries}].contains(&{left})"
    value, kind = scalar(right, fields)
    operators = {ast.Eq: "==", ast.NotEq: "!=", ast.Gt: ">", ast.GtE: ">=", ast.Lt: "<", ast.LtE: "<="}
    if type(op) not in operators or kind != left_type:
        raise UnsupportedValidation("mixed scalar comparison")
    return f"{left} {operators[type(op)]} {value}"


def typed_guard(node, fields):
    if (not isinstance(node, ast.Compare) or len(node.ops) != 1
            or not isinstance(node.ops[0], (ast.Is, ast.IsNot))
            or not isinstance(node.left, ast.Call) or not isinstance(node.left.func, ast.Name)
            or node.left.func.id != "type" or len(node.left.args) != 1 or node.left.keywords
            or not isinstance(node.comparators[0], ast.Name)):
        return None
    _, field = own_field(node.left.args[0], fields)
    primitive = {"int": "i64", "str": "String", "bool": "bool", "float": "f64"}
    name = node.comparators[0].id
    if name not in primitive or field.name not in primitive.values():
        raise UnsupportedValidation("runtime type guard needs a represented primitive field")
    match = field.name == primitive[name]
    return str(match != isinstance(node.ops[0], ast.IsNot)).lower()


def condition(node, fields):
    guard = typed_guard(node, fields)
    if guard is not None:
        return guard
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        return compared(node, fields)
    if isinstance(node, ast.Call) and not node.keywords:
        if isinstance(node.func, ast.Name) and node.func.id == "bool" and len(node.args) == 1:
            return condition(node.args[0], fields)
        value, kind = scalar(node, fields)
        if kind == "str":
            return f"!{value}.is_empty()"
        if kind == "i64":
            return f"{value} != 0"
    if isinstance(node, ast.BoolOp):
        conjunction = isinstance(node.op, ast.And)
        neutral, decisive = ("true", "false") if conjunction else ("false", "true")
        terms = [condition(term, fields) for term in node.values]
        if decisive in terms:
            return decisive
        live = [term for term in terms if term != neutral]
        if len(live) <= 1:
            return live[0] if live else neutral
        operator = " && " if conjunction else " || "
        return "(" + operator.join(live) + ")"
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        if isinstance(node.operand, ast.Attribute):
            value, kind = own_field(node.operand, fields)
            if kind.name in {"String", "Vec", "FrozenMap", "std::collections::BTreeSet", "std::collections::BTreeMap"}:
                return f"{value}.is_empty()"
        return f"!({condition(node.operand, fields)})"
    if isinstance(node, ast.Attribute):
        value, kind = own_field(node, fields)
        if kind.name == "bool":
            return value
        if kind.name in {"String", "Vec", "FrozenMap", "std::collections::BTreeSet", "std::collections::BTreeMap"}:
            return f"!{value}.is_empty()"
    raise UnsupportedValidation("validation condition:" + type(node).__name__)


def rule(node, fields):
    if not isinstance(node, ast.If) or node.orelse or len(node.body) != 1:
        raise UnsupportedValidation("validation body contains preparation or mutation")
    failure = node.body[0]
    if (not isinstance(failure, ast.Raise) or failure.cause is not None or not isinstance(failure.exc, ast.Call)
            or not isinstance(failure.exc.func, ast.Name) or failure.exc.keywords or len(failure.exc.args) != 1
            or not failure.exc.func.id.endswith("Error")
            or not isinstance(failure.exc.args[0], ast.Constant) or type(failure.exc.args[0].value) is not str):
        raise UnsupportedValidation("validation raises a dynamic error")
    return condition(node.test, fields), failure.exc.func.id, failure.exc.args[0].value


def compile_validation(model):
    method = next((node for node in model.node.body if isinstance(node, ast.FunctionDef)
                   and node.name == "__post_init__"), None)
    if method is None:
        raise UnsupportedValidation("no local field validator")
    if (method.decorator_list or method.args.vararg or method.args.kwarg or method.args.kwonlyargs
            or method.args.defaults or method.args.posonlyargs
            or [arg.arg for arg in method.args.args] != ["self"]):
        raise UnsupportedValidation("validator signature")
    method = inline_local_guards(model.module.tree, method)
    statements = method.body[1:] if ast.get_docstring(method, clean=False) is not None else method.body
    checks = [rule(node, dict(model.fields)) for node in statements]
    output = [f"    impl {model.node.name} {{",
              "        #[allow(unused_parens)]",
              "        pub fn validate(&self) -> Result<(), super::ValidationError> {"]
    closed = False
    for predicate, error, message in checks:
        if predicate == "false":
            continue
        failure = f"return Err(super::ValidationError {{ kind: {rust_string(error)}, message: {rust_string(message)} }});"
        if predicate == "true":
            output.append(f"            {failure}")
            closed = True
            break
        output.extend((
            f"            if {predicate} {{",
            f"                {failure}",
            "            }",
        ))
    if not closed:
        output.append("            Ok(())")
    output.extend(("        }", "    }"))
    return output, method, tuple(error for _, error, _ in checks)


class InlineGuards(ast.NodeTransformer):
    def __init__(self, guards):
        self.guards = guards

    def visit_Call(self, node):
        self.generic_visit(node)
        if (not isinstance(node.func, ast.Name) or node.func.id not in self.guards
                or node.keywords or len(node.args) != 1
                or not isinstance(node.args[0], ast.Attribute)):
            return node
        parameter, template = self.guards[node.func.id]
        value = node.args[0]

        class Bind(ast.NodeTransformer):
            def visit_Name(self, name):
                return deepcopy(value) if name.id == parameter else name

        return ast.copy_location(Bind().visit(deepcopy(template)), node)


def inline_local_guards(tree, method):
    types = ("str", "int", "bool", "float")
    guards = {}
    for node in tree.body:
        if (not isinstance(node, ast.FunctionDef) or node.decorator_list or node.args.vararg
                or node.args.kwarg or node.args.kwonlyargs or node.args.defaults
                or node.args.posonlyargs or len(node.args.args) != 1):
            continue
        body = node.body[1:] if ast.get_docstring(node, clean=False) is not None else node.body
        if len(body) != 1 or not isinstance(body[0], ast.Return):
            continue
        name = node.args.args[0].arg
        known = {f"type({name}) is {kind} and bool({name})" for kind in types}
        if ast.unparse(body[0].value) in known:
            guards[node.name] = (name, body[0].value)
    return ast.fix_missing_locations(InlineGuards(guards).visit(deepcopy(method)))


def whitespace_support():
    """Emit the whitespace set of the CPython generation interpreter."""
    points = [codepoint for codepoint in range(0x110000) if chr(codepoint).isspace()]
    fragments = " | ".join(f"'\\u{{{point:x}}}'" for point in points)
    return (
        "pub fn python_strip(value: &str) -> &str {\n"
        f"    value.trim_matches(|point: char| matches!(point, {fragments}))\n"
        "}"
    )


def verification_cases(model, module, compiled, sample_for):
    _, method, kinds = compiled
    fields = {name: sample_for(kind) for name, kind in model.fields}
    reference = ast.FunctionDef(
        name="reference",
        args=ast.arguments(posonlyargs=[], args=[ast.arg(arg="self")], kwonlyargs=[], kw_defaults=[], defaults=[]),
        body=method.body,
        decorator_list=[],
        type_params=[],
    )
    namespace = {"__builtins__": {"len": len, "type": type, "int": int, "str": str, "bool": bool, "float": float}}
    namespace.update({name: type(name, (ValueError,), {}) for name in kinds})
    exec(compile(ast.fix_missing_locations(ast.Module(body=[reference], type_ignores=[])), model.module.path, "exec"), namespace)
    cases = []
    for index in range(3):
        sample = {name: variants[index % len(variants)] for name, variants in fields.items()}
        target = f"{module}::{model.node.name} {{"
        target += ", ".join(f"r#{name}: {code}" for name, (_, code) in sample.items()) + "}"
        try:
            namespace["reference"](SimpleNamespace(**{name: value for name, (value, _) in sample.items()}))
        except ValueError as exc:
            expected = f"Err(ValidationError {{ kind: {rust_string(type(exc).__name__)}, message: {rust_string(str(exc))} }})"
        else:
            expected = "Ok(())"
        cases.append(f"        assert_eq!({target}.validate(), {expected});")
    name = sha256(":".join(model.key).encode()).hexdigest()[:20]
    return [f"    #[test]\n    fn check_validation_{name}() {{", *cases, "    }"]

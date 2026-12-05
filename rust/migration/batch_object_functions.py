"""Emit Rust control flow for Python functions that use ordinary object protocols."""
import argparse
import ast
from collections import Counter, defaultdict
from contextlib import contextmanager
from copy import copy
import dis
from functools import cache
from hashlib import sha256
from importlib.util import resolve_name
import json
from pathlib import Path
import re
from struct import pack
import subprocess
import symtable
from types import CodeType

from batch_translate import Unsupported, name_of, rust_string
from migration_inventory import read_blob


OPS = {ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul", ast.Div: "div",
       ast.FloorDiv: "floor_div", ast.Mod: "rem", ast.BitAnd: "bitand", ast.BitOr: "bitor",
       ast.BitXor: "bitxor", ast.LShift: "lshift", ast.RShift: "rshift", ast.MatMult: "matmul",
       ast.Pow: "pow"}
COMPARE = {ast.Eq: "Eq", ast.NotEq: "Ne", ast.Lt: "Lt", ast.LtE: "Le", ast.Gt: "Gt", ast.GtE: "Ge"}
DESCRIPTORS = {"classmethod", "staticmethod", "property"}
NESTED_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda,
                 ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
EAGER_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp)
LITERAL_METHODS = {
    ast.List: {"extend"}, ast.ListComp: {"extend"},
    ast.Dict: {"update"}, ast.DictComp: {"update"},
    ast.Set: {"update", "intersection", "union"}, ast.SetComp: {"update", "intersection", "union"},
}


def inline_generator_consumer(node):
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id in {"all", "any", "list", "tuple", "next"}
            and not node.keywords and node.args and isinstance(node.args[0], ast.GeneratorExp)
            and not any(isinstance(argument, ast.Starred) for argument in node.args)
            and (len(node.args) == 1 or node.func.id == "next" and len(node.args) == 2)):
        return node.func.id
    return None


def own_scope(node):
    """Visit local binding sites without borrowing another Python scope."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, NESTED_SCOPES):
            continue
        yield child
        yield from own_scope(child)


def immediate_scope(node):
    """Visit evaluation in the enclosing frame, including a comprehension's first iterable."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            iterable = child.generators[0].iter
            yield iterable
            yield from immediate_scope(iterable)
        elif not isinstance(child, NESTED_SCOPES):
            yield child
            yield from immediate_scope(child)


@cache
def dictionary_schedule(layout):
    """Ask the pinned compiler where a dictionary display inserts or merges."""
    keys = []
    values = []
    for index, kind in enumerate(layout):
        if kind == "unpacked":
            keys.append(None)
        elif kind == "constant":
            keys.append(ast.Constant(index))
        else:
            keys.append(ast.Name(id=f"k{index}", ctx=ast.Load()))
        values.append(ast.Name(id=f"m{index}" if kind == "unpacked" else f"v{index}", ctx=ast.Load()))
    probe = ast.fix_missing_locations(ast.Expression(body=ast.Dict(keys=keys, values=values)))
    return tuple((instruction.opname, instruction.argval) for instruction in
                 dis.get_instructions(compile(probe, "<dictionary layout>", "eval")))


def is_generator(node):
    return any(isinstance(child, (ast.Yield, ast.YieldFrom)) for child in own_scope(node))


def literal_collection_methods(node, scope):
    """Prove method owners from every local binding, excluding parameters and imports."""
    syntax = tuple(ast.walk(node))
    excluded = {child.arg for child in syntax if isinstance(child, ast.arg)}
    literal_targets = {}
    for node in scope:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            excluded.update(alias.asname or alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            excluded.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)) and type(node.value) in LITERAL_METHODS:
            targets = node.targets if isinstance(node, ast.Assign) else (node.target,)
            literal_targets.update((target, type(node.value)) for target in targets if isinstance(target, ast.Name))
    types_by_name = defaultdict(set)
    # A comprehension can shadow a proven outer name with its own target.
    # Reject that name unless every store is one of the original bindings.
    for child in syntax:
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
            types_by_name[child.id].add(literal_targets.get(child))
    return {
        name: LITERAL_METHODS[next(iter(types))]
        for name, types in types_by_name.items() if name not in excluded and len(types) == 1 and None not in types
    }


def protected_sections(statement):
    """List the Python statements sharing each emitted Rust closure."""
    if isinstance(statement, ast.With):
        # Multi-item with statements emit nested closures. Keep a separate
        # boundary for each manager's target and the body.
        targets = [item.optional_vars for item in statement.items if item.optional_vars is not None]
        if len(statement.items) > 1:
            return [statement.body, *([target] for target in targets)]
        return [[*targets, *statement.body]]
    return [statement.body, statement.orelse, statement.finalbody, *(handler.body for handler in statement.handlers)]


def local_slots(node, cells=()):
    body = node.body if isinstance(node.body, list) else (node.body,)
    children = [child for statement in body for child in ast.walk(statement)]
    def own_effects(statement):
        yield statement
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            outer = list(statement.args.defaults)
            outer.extend(default for default in statement.args.kw_defaults if default is not None)
            outer.extend(getattr(statement, "decorator_list", ()))
        elif isinstance(statement, ast.ClassDef):
            outer = [*statement.bases, *statement.decorator_list, *(item.value for item in statement.keywords)]
        else:
            outer = ast.iter_child_nodes(statement)
        for child in outer:
            yield from own_effects(child)

    effects = (child for statement in body for child in own_effects(statement))
    slots = set()
    for child in effects:
        if isinstance(child, ast.NamedExpr):
            slots.add(child.target.id)
        elif isinstance(child, ast.Name) and isinstance(child.ctx, ast.Del):
            slots.add(child.id)
    # Share storage when a binding crosses an emitted closure boundary.
    # A name confined to one protected block can keep its ordinary Rust local.
    protected = [statement for statement in own_scope(node) if isinstance(statement, (ast.Try, ast.With))]
    if protected:
        occurrences = Counter(child.id for child in children if isinstance(child, ast.Name))
        for statement in protected:
            if isinstance(statement, ast.Try):
                slots.update(handler.name for handler in statement.handlers if handler.name)
            for section in protected_sections(statement):
                scoped = Counter(child.id for part in section for child in ast.walk(part) if isinstance(child, ast.Name))
                for part in section:
                    for child in (part, *own_scope(part)):
                        if (isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store)
                                and occurrences[child.id] > scoped[child.id]):
                            slots.add(child.id)
                        elif isinstance(child, ast.ImportFrom):
                            slots.update(alias.asname or alias.name for alias in child.names if alias.name != "*"
                                         and occurrences[alias.asname or alias.name] > scoped[alias.asname or alias.name])
    slots.difference_update(cells)
    if not slots:
        return slots
    inline_generators = {child.args[0] for child in children if inline_generator_consumer(child)}
    for child in children:
        # These comprehensions run inside the emitted function, so free
        # reads and assignment expressions can use its live slots.
        if isinstance(child, EAGER_COMPREHENSIONS) or child in inline_generators:
            continue
        if isinstance(child, NESTED_SCOPES) and any(
            isinstance(inner, ast.Name) and inner.id in slots for inner in ast.walk(child)
        ):
            raise Unsupported("dynamic local with a nested scope dependency")
    return slots


class Lower:
    """Preserve evaluation order and leave dynamic object operations to CPython."""

    def __init__(self, node, arguments, captures=(), cells=(), definition=None, scopes=None, postponed_annotations=False,
                 callback=False, frame_names=None, local_links=None):
        self.temporary = 0
        self.in_generator_frame = False
        self.comprehension_names = frozenset()
        self.comprehension_cells = {}
        self.captures = frozenset(captures)
        self.cells = frozenset(cells)
        self.definition = definition
        self.scopes = scopes or {}
        self.postponed_annotations = postponed_annotations
        self.lifetime = "'_" if callback else "'py"
        self.frame_names = frame_names
        self.uses_frame_locals = False
        self.local_links = local_links or {}
        args = getattr(node, "args", None)
        self.first_argument = next(iter((*args.posonlyargs, *args.args)), None) if args is not None else None
        scope = tuple(own_scope(node))
        self.globals = frozenset(name for child in scope if isinstance(child, ast.Global) for name in child.names)
        self.nonlocals = frozenset(name for child in scope if isinstance(child, ast.Nonlocal) for name in child.names)
        if self.nonlocals - self.captures:
            raise Unsupported("nonlocal declaration requires unavailable cells")
        self.slots = local_slots(node, self.cells | self.globals | self.nonlocals)
        self.literal_collection_methods = literal_collection_methods(node, scope)
        self.locals = {child.id for child in scope
                       if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store)}
        self.locals.update(alias.asname or alias.name.split(".")[0] for child in scope
                           if isinstance(child, (ast.Import, ast.ImportFrom)) for alias in child.names)
        self.locals.update(child.name for child in ast.walk(node)
                           if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                           and child is not node)
        self.locals.update(child.name for child in scope
                           if isinstance(child, ast.ExceptHandler) and child.name)
        self.locals.update(arguments)

    @contextmanager
    def generator_frame(self, enabled, bindings=(), cells=None):
        previous = self.in_generator_frame
        outer_names = self.comprehension_names
        outer_cells = self.comprehension_cells
        self.in_generator_frame = enabled or previous
        self.comprehension_names = outer_names.union(bindings)
        self.comprehension_cells = {name: variable for name, variable in outer_cells.items() if name not in bindings}
        if cells:
            self.comprehension_cells.update(cells)
        try:
            yield
        finally:
            self.in_generator_frame = previous
            self.comprehension_names = outer_names
            self.comprehension_cells = outer_cells

    def captured_variable(self, name):
        return self.comprehension_cells.get(name, name_of(name))

    def expression(self, node, bound):
        lower = lambda child: self.expression(child, bound)
        if compiled := getattr(node, "_suspension_expression", None):
            return compiled
        if isinstance(node, ast.Name):
            if node.id in self.comprehension_names and node.id in bound:
                if node.id in self.comprehension_cells:
                    return f"read_own_cell(&{self.comprehension_cells[node.id]}, {rust_string(node.id)})?"
                return f"{name_of(node.id)}.clone()"
            if node.id in self.globals:
                return f"lookup(globals, builtins, {rust_string(node.id)})?"
            if node.id in self.captures:
                return f"read_captured_cell(&{name_of(node.id)}, {rust_string(node.id)})?"
            if node.id in self.cells:
                read = "read_captured_cell" if self.in_generator_frame else "read_own_cell"
                return f"{read}(&{name_of(node.id)}, {rust_string(node.id)})?"
            if node.id in self.slots:
                read = "read_free_slot" if self.in_generator_frame else "read_local_slot"
                return f"{read}(&slot_{name_of(node.id)}, {rust_string(node.id)})?"
            if node.id in bound:
                return f"{name_of(node.id)}.clone()"
            if node.id in self.locals:
                raise Unsupported("local read is not dominated by assignment")
            return f"lookup(globals, builtins, {rust_string(node.id)})?"
        if isinstance(node, ast.NamedExpr) and node.target.id in self.slots:
            value = lower(node.value)
            return f"{{ let assigned = {value}; slot_{name_of(node.target.id)} = Some(assigned.clone()); assigned }}"
        if isinstance(node, ast.NamedExpr) and node.target.id in self.globals:
            value = lower(node.value)
            return (f"{{ let assigned = {value}; globals.set_item({rust_string(node.target.id)}, "
                    "&assigned)?; assigned }")
        if isinstance(node, ast.NamedExpr) and node.target.id in self.cells | self.nonlocals:
            value = lower(node.value)
            return f'{{ let assigned = {value}; {name_of(node.target.id)}.setattr("cell_contents", &assigned)?; assigned }}'
        if isinstance(node, ast.GeneratorExp) and self.definition is not None:
            name = rust_string(f"{self.definition}.<locals>.<genexpr>")
            return f"python_generator({self.lazy_generator_value(node, bound)}, {name})?"
        if isinstance(node, ast.Lambda) and self.definition is not None:
            return self.generated_callable(node, bound)
        if isinstance(node, ast.Constant):
            value = node.value
            if value is None:
                return "py.None().into_bound(py)"
            if type(value) is bool:
                return f"boolean(py, {str(value).lower()})"
            if type(value) is int and -(2**63) <= value < 2**63:
                return f"({value}i64).into_pyobject(py)?.into_any()"
            if type(value) is str:
                return f"PyString::new(py, {rust_string(value)}).into_any()"
            if type(value) is float:
                bits = int.from_bytes(pack(">d", value), "big")
                return f"PyFloat::new(py, f64::from_bits({bits}u64)).into_any()"
            if type(value) is bytes:
                return f"PyBytes::new(py, &[{', '.join(map(str, value))}]).into_any()"
            if value is Ellipsis:
                return "py.Ellipsis().into_bound(py)"
        if isinstance(node, ast.Attribute):
            return f"({lower(node.value)}).getattr({rust_string(node.attr)})?"
        if isinstance(node, ast.Subscript):
            return f"({lower(node.value)}).get_item({lower(node.slice)})?"
        if isinstance(node, ast.Slice):
            operands = [lower(item) if item is not None else "py.None().into_bound(py)"
                        for item in (node.lower, node.upper, node.step)]
            return f"slice_object({', '.join(operands)})?"
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            extra = ", py.None()" if isinstance(node.op, ast.Pow) else ""
            return f"({lower(node.left)}).{OPS[type(node.op)]}({lower(node.right)}{extra})?"
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return f"boolean(py, !({lower(node.operand)}).is_truthy()?)"
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            method = "pos" if isinstance(node.op, ast.UAdd) else "neg"
            return f"({lower(node.operand)}).{method}()?"
        if isinstance(node, ast.Compare):
            left = lower(node.left)
            # Bind the middle value exactly once. Only a true earlier
            # comparison evaluates the next operand.
            def chained(index):
                right = lower(node.comparators[index])
                current = self.compare("left_value", "right_value", type(node.ops[index]))
                if index + 1 == len(node.ops):
                    return f"{{ let right_value = {right}; {current} }}"
                return (f"{{ let right_value = {right}; let compared = {current}; "
                        f"if compared.is_truthy()? {{ let left_value = right_value; {chained(index + 1)} }} "
                        "else { compared } }")

            return f"{{ let left_value = {left}; {chained(0)} }}"
        if isinstance(node, ast.BoolOp):
            result = lower(node.values[-1])
            invert = "!" if isinstance(node.op, ast.And) else ""
            for child in reversed(node.values[:-1]):
                result = (f"{{ let first = {lower(child)}; "
                          f"if {invert}first.is_truthy()? {{ first }} else {{ {result} }} }}")
            return result
        if isinstance(node, ast.IfExp):
            return f"(if ({lower(node.test)}).is_truthy()? {{ {lower(node.body)} }} else {{ {lower(node.orelse)} }})"
        if isinstance(node, ast.JoinedStr):
            pieces = ", ".join(lower(part) for part in node.values)
            return (f"PyString::new(py, \"\").call_method1(\"join\", "
                    f"(Vec::<Bound<'_, PyAny>>::from([{pieces}]),))?")
        if isinstance(node, ast.FormattedValue):
            specification = lower(node.format_spec) if node.format_spec else 'PyString::new(py, "").into_any()'
            return f"format_object({lower(node.value)}, {specification}, {node.conversion})?"
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp)):
            kind = {ast.ListComp: "PyList", ast.SetComp: "PySet", ast.DictComp: "PyDict"}[type(node)]
            cells = self.eager_comprehension_cells(node)
            setup = " ".join(f"let {variable} = create_cell(py, None)?;" for variable in cells.values())
            steps = self.comprehension(node, iter(node.generators), bound, lexical_cells=cells)
            init = {"PyDict": "PyDict::new(py)", "PyList": "PyList::empty(py)", "PySet": "PySet::empty(py)?"}[kind]
            return f"{{ {setup} let collected = {init}; {steps} collected.into_any() }}"
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            kind = {ast.Tuple: "PyTuple", ast.List: "PyList", ast.Set: "PySet"}[type(node)]
            if any(isinstance(item, ast.Starred) for item in node.elts):
                initial = "PySet::empty(py)?" if kind == "PySet" else "PyList::empty(py)"
                one, multiple = ("add", "update") if kind == "PySet" else ("append", "extend")
                items = []
                for item in node.elts:
                    if isinstance(item, ast.Starred):
                        value = (self.lazy_generator_value(item.value, bound) if isinstance(item.value, ast.GeneratorExp)
                                 else lower(item.value))
                        if kind == "PySet":
                            items.append(f'array.call_method1("{multiple}", ({value},))?;')
                        else:
                            items.append(f"extend_display(&array, {value})?;")
                    else:
                        items.append(f"array.{one}({lower(item)})?;")
                result = "array.to_tuple()" if kind == "PyTuple" else "array"
                return f"{{ let array = {initial}; {' '.join(items)} {result}.into_any() }}"
            values = ", ".join(lower(item) for item in node.elts)
            return f"{kind}::new(py, Vec::<Bound<'_, PyAny>>::from([{values}]))?.into_any()"
        if isinstance(node, ast.Dict):
            if len(node.keys) > 15 or any(key is None for key in node.keys):
                return self.dictionary_display(node, bound)
            entries = []
            pending = []

            def insert_pending():
                if pending:
                    entries.append(f"for (key, value) in [{', '.join(pending)}] {{ result.set_item(key, value)?; }}")
                    pending.clear()

            for key, value in zip(node.keys, node.values):
                if key is None:
                    insert_pending()
                    entries.append(f"merge_display(&result, {lower(value)})?;")
                elif len(node.keys) <= 16 or isinstance(key, ast.Constant):
                    pending.append(f"({lower(key)}, {lower(value)})")
                else:
                    raise Unsupported("large dictionary literal with dynamic keys")
            insert_pending()
            return f"{{ let result = PyDict::new(py); {' '.join(entries)} result.into_any() }}"
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                name = node.func.id
                frame_builtin = name in {"dir", "globals", "locals", "super", "vars"} and not node.args and not node.keywords
                if frame_builtin and self.definition is not None and name == "globals":
                    target = lower(node.func)
                    return (f'{{ let target = {target}; if standard_frame_builtin(&target, "globals")? '
                            '{ globals.clone().into_any() } else { target.call0()? } }')
                if frame_builtin and self.definition is not None and name in {"locals", "vars", "dir"}:
                    return self.frame_builtin_call(name, lower(node.func), bound)
                if frame_builtin and self.definition is not None and name == "super":
                    target = lower(node.func)
                    if self.first_argument is None:
                        action = 'return Err(PyRuntimeError::new_err("super(): no arguments"))'
                    elif "__class__" not in self.captures:
                        action = 'return Err(PyRuntimeError::new_err("super(): __class__ cell not found"))'
                    else:
                        first = self.expression(ast.Name(id=self.first_argument.arg), bound)
                        action = f"target.call1((read_captured_cell(&{name_of('__class__')}, \"__class__\")?, {first}))?"
                    return f"{{ let target = {target}; if target.is(&PySuper::type_object(py)) {{ {action} }} else {{ target.call0()? }} }}"
                if frame_builtin or name in {"eval", "exec"}:
                    raise Unsupported("frame-dependent builtin")
            if any(isinstance(arg, ast.Starred) for arg in node.args) or any(not kw.arg for kw in node.keywords):
                return self.expanded_call(node, bound)
            target = lower(node.func)
            consumer = inline_generator_consumer(node)
            if consumer is not None:
                generator = node.args[0]
                guard = f'require_generator_builtin(&({target}), "{consumer}")?;'
                if consumer == "next":
                    iterable = lower(generator.generators[0].iter)
                    body = self.comprehension(generator, iter(generator.generators), bound, consumer,
                                              first_iterator="primary_iterator")
                    offered = (f"let default_value = {lower(node.args[1])};" if len(node.args) == 2 else "")
                    exhausted = ("default_value" if offered else "return Err(PyStopIteration::new_err(()))")
                    return (f"{{ {guard} let primary_iterator = ({iterable}).try_iter()?; {offered} "
                            f"let found = 'reduce: {{ {body} break 'reduce None; }}; "
                            f"match found {{ Some(value) => value, None => {exhausted} }} }}")
                body = self.comprehension(generator, iter(generator.generators), bound, consumer)
                if consumer in {"all", "any"}:
                    result = str(consumer == "all").lower()
                    return f"{{ {guard} let value = 'reduce: {{ {body} break 'reduce {result}; }}; boolean(py, value) }}"
                final = "collected.to_tuple()" if consumer == "tuple" else "collected"
                return f"{{ {guard} let collected = PyList::empty(py); {body} {final}.into_any() }}"
            if (isinstance(node.func, ast.Name) and node.func.id in {"sum", "sorted", "min", "max", "dict", "set", "frozenset"}
                    and node.args and isinstance(node.args[0], ast.GeneratorExp)):
                return self.lazy_generator_call(node, target, bound)
            if isinstance(node.func, ast.Attribute) and node.args and isinstance(node.args[0], ast.GeneratorExp) and not node.keywords:
                generated = self.collection_generator_call(node, target, bound)
                if generated is not None:
                    return generated
            if (isinstance(node.func, ast.Attribute) and node.func.attr == "join"
                    and isinstance(node.func.value, ast.Constant) and type(node.func.value.value) is str
                    and len(node.args) == 1 and isinstance(node.args[0], ast.GeneratorExp) and not node.keywords):
                return f"({target}).call1(({self.lazy_generator_value(node.args[0], bound)},))?"
            values = ", ".join(lower(arg) for arg in node.args)
            args = f"PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([{values}]))?"
            if not node.keywords:
                route = python_name_path(node.func) if self.local_links and not self.in_generator_frame else None
                root = route.partition(".")[0] if route is not None else None
                if (route is not None and root not in bound and root not in self.locals
                        and root not in self.captures and root not in self.comprehension_names):
                    link = self.local_links.get(route)
                    if link is not None and link[1] == len(node.args):
                        return f"linked_call!({link[0]}, {target}, {args}, links)?"
                return f"({target}).call1({args})?"
            assignments = " ".join(self.keyword_setup(node, bound))
            return (f"{{ let target = {target}; let args = {args}; let keywords = PyDict::new(py); "
                    f"{assignments} target.call(args, Some(&keywords))? }}")
        raise Unsupported(f"expression:{type(node).__name__}")

    def frame_builtin_call(self, builtin, target, bound):
        if self.frame_names is None:
            raise Unsupported("frame locals require exact compiler slot order")
        self.uses_frame_locals = True
        sync = []
        for name in self.frame_names:
            variable = name_of(name)
            if name in self.cells | self.captures:
                current = f"optional_cell(&{variable})?"
            elif name in self.slots:
                current = f"slot_{variable}.clone()"
            elif name in bound:
                current = f"Some({variable}.clone())"
            else:
                current = "None"
            sync.append(f"update_frame_local(&frame_locals, {rust_string(name)}, {current})?;")
        value = "frame_locals.as_any().clone()"
        if builtin == "dir":
            value = '{ let names = frame_locals.keys(); names.call_method0("sort")?; names.into_any() }'
        return (f"{{ let target = {target}; if standard_frame_builtin(&target, {rust_string(builtin)})? "
                f"{{ {' '.join(sync)} {value} }} else {{ target.call0()? }} }}")

    def eager_comprehension_cells(self, node):
        if self.definition is None:
            return {}
        targets = {part.id for clause in node.generators for part in ast.walk(clause.target)
                   if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store)}
        captured = set()
        for child in ast.walk(node):
            if isinstance(child, ast.Lambda):
                facts = self.scopes.get(("lambda", child.lineno))
                if facts:
                    captured.update(facts[0])
        cells = {}
        for name in sorted(targets & captured):
            cells[name] = f"comprehension_cell_{self.temporary}"
            self.temporary += 1
        return cells

    def dictionary_display(self, node, bound):
        layout = tuple("unpacked" if key is None else "constant" if isinstance(key, ast.Constant) else "dynamic"
                       for key in node.keys)
        operations = dictionary_schedule(layout)
        code, stack = [], []

        def temporary(expression):
            name = f"dictionary_operand_{self.temporary}"
            self.temporary += 1
            code.append(f"let {name} = {expression};")
            return name

        def take(count):
            if count == 0:
                return []
            values = stack[-count:]
            del stack[-count:]
            return values

        for op, arg in operations:
            if op == "LOAD_NAME":
                index = int(arg[1:])
                part = node.keys[index] if arg.startswith("k") else node.values[index]
                stack.append(temporary(self.expression(part, bound)))
            elif op == "LOAD_CONST" and isinstance(arg, tuple):
                stack.append(arg)
            elif op == "LOAD_CONST" and type(arg) is int:
                stack.append(temporary(self.expression(node.keys[arg], bound)))
            elif op in {"BUILD_MAP", "BUILD_CONST_KEY_MAP"}:
                if op == "BUILD_MAP":
                    entries = take(arg * 2)
                    pairs = zip(entries[::2], entries[1::2], strict=True)
                else:
                    keys = stack.pop()
                    pairs = zip((self.expression(node.keys[index], bound) for index in keys), take(arg), strict=True)
                mapping = temporary("PyDict::new(py)")
                code.extend(f"{mapping}.set_item({key}, {value})?;" for key, value in pairs)
                stack.append(mapping)
            elif op == "MAP_ADD":
                key, value = take(2)
                code.append(f"{stack[-arg]}.set_item({key}, {value})?;")
            elif op == "DICT_UPDATE":
                other = stack.pop()
                code.append(f"merge_display(&{stack[-arg]}, {other}.into_any())?;")
            elif op == "RETURN_VALUE":
                return f"{{ {' '.join(code)} {stack[0]}.into_any() }}"
            elif op not in {"RESUME", "EXTENDED_ARG"}:
                raise Unsupported(f"dictionary display opcode {op}")
        raise Unsupported("dictionary display did not produce a result")

    def collection_generator_call(self, node, target, bound):
        method = node.func.attr
        owner = node.func.value
        if not isinstance(owner, ast.Name):
            return None
        if (len(node.args) == 1 and owner.id not in self.globals | self.nonlocals
                and method in self.literal_collection_methods.get(owner.id, ())):
            return f"({target}).call1(({self.lazy_generator_value(node.args[0], bound)},))?"
        if (method == "fromkeys" and owner.id == "dict" and owner.id not in self.locals
                and owner.id not in bound and len(node.args) <= 2):
            values = [self.lazy_generator_value(node.args[0], bound)]
            values.extend(self.expression(arg, bound) for arg in node.args[1:])
            args = ", ".join(values)
            return (f'{{ let owner = {self.expression(owner, bound)}; require_generator_builtin(&owner, "dict")?; '
                    f'let target = owner.getattr("fromkeys")?; target.call1(({args},))? }}')
        return None

    def expanded_call(self, node, bound):
        lower = lambda item: self.expression(item, bound)
        star = any(isinstance(arg, ast.Starred) for arg in node.args)
        unpacked = [keyword for keyword in node.keywords if keyword.arg is None]
        interleaved = len(unpacked) > 1 or (unpacked and unpacked[0] is not node.keywords[-1])
        if interleaved and self.definition is None:
            raise Unsupported("interleaved expanded keyword binding")
        if unpacked and self.definition is None and any(isinstance(keyword.value, ast.Lambda) for keyword in node.keywords):
            raise Unsupported("expanded keywords with a native key")

        def iterable(expression):
            if isinstance(expression, ast.GeneratorExp):
                return self.lazy_generator_value(expression, bound)
            return lower(expression)

        setup = [f"let target = {lower(node.func)};"]
        deferred_star = star and len(node.args) == 1
        if deferred_star:
            setup.append(f"let args = {iterable(node.args[0].value)};")
        elif star:
            setup.append("let positions = PyList::empty(py);")
            for arg in node.args:
                if isinstance(arg, ast.Starred):
                    setup.append(f"extend_display(&positions, {iterable(arg.value)})?;")
                else:
                    setup.append(f"positions.append({lower(arg)})?;")
            setup.append("let args = positions.to_tuple();")
        else:
            entries = ", ".join(lower(arg) for arg in node.args)
            setup.append(f"let args = PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([{entries}]))?;")
        positional = "args" if deferred_star else "args.into_any()"
        if interleaved:
            return self.interleaved_keywords(node.keywords, bound, setup, positional)
        if node.keywords:
            setup.append("let keywords = PyDict::new(py);")
            setup.extend(self.keyword_setup(node, bound))
        if unpacked:
            setup.append(f"let mapping = {lower(unpacked[0].value)};")
            call = f"call_expanded(&target, {positional}, Some(keywords), Some(mapping))?"
        elif deferred_star:
            explicit = "Some(keywords)" if node.keywords else "None"
            call = f"call_expanded(&target, {positional}, {explicit}, None)?"
        elif node.keywords:
            call = "target.call(args, Some(&keywords))?"
        else:
            call = "target.call1(args)?"
        return f"{{ {' '.join(setup)} {call} }}"

    def interleaved_keywords(self, keywords, bound, setup, positional):
        used = self.generator_dependencies(keyword.value for keyword in keywords)
        observes_frame = any(
            isinstance(part, ast.Call) and isinstance(part.func, ast.Name)
            and part.func.id in {"locals", "vars", "dir"} and not part.args and not part.keywords
            for keyword in keywords for part in (keyword.value, *immediate_scope(keyword.value))
        )
        if observes_frame:
            if self.frame_names is None:
                raise Unsupported("expanded keyword operands require exact compiler slot order")
            used.update(self.frame_names)
        if used & self.slots:
            raise Unsupported("expanded keyword operands require owned lexical bindings")
        captures = sorted(used & (bound | self.cells | self.captures))
        setup.extend(("let operand_globals = globals.clone().unbind();", "let operand_builtins = builtins.clone().unbind();"))
        if observes_frame:
            setup.append("let operand_frame_locals = frame_locals.clone().unbind();")
        setup.extend(f"let held_{name_of(name)} = {self.captured_variable(name)}.clone().unbind();" for name in captures)
        groups = []
        explicit = []
        for keyword in keywords:
            if keyword.arg is None:
                if explicit:
                    groups.append(explicit)
                    explicit = []
                groups.append(keyword.value)
            else:
                explicit.append(keyword)
        if explicit:
            groups.append(explicit)
        branches = []
        for index, group in enumerate(groups):
            if isinstance(group, list):
                entries = " ".join(f"mapping.set_item({rust_string(keyword.arg)}, {self.expression(keyword.value, bound)})?;"
                                   for keyword in group)
                value = f"{{ let mapping = PyDict::new(py); {entries} mapping.into_any() }}"
            else:
                value = self.expression(group, bound)
            branches.append(f"{index} => Ok(({value}).unbind()),")
        setup.extend((
            "let operands = PyCFunction::new_closure(py, None, None, move |call, _keywords| {",
            "let py = call.py(); let globals = operand_globals.bind(py); let builtins = operand_builtins.bind(py);",
            *(["let frame_locals = operand_frame_locals.bind(py);"] if observes_frame else []),
            *(f"let {self.captured_variable(name)} = held_{name_of(name)}.bind(py).clone();" for name in captures),
            "match call.get_item(0)?.extract::<usize>()? {",
            *branches,
            '_ => Err(PyRuntimeError::new_err("invalid expanded keyword operand")),',
            "} })?;",
        ))
        # The wrapper contains no source operand expressions. CPython evaluates
        # each Rust thunk in order and enforces its call-site mapping rules.
        parts = ", ".join(f"**operands({index})" for index in range(len(groups)))
        wrapper = f"def invoke(target, arguments, operands):\n    return target(*arguments, {parts})\n"
        return (f"{{ {' '.join(setup)} static CALL: PyOnceLock<Py<PyAny>> = PyOnceLock::new(); "
                f"call_keyword_operands(&target, {positional}, operands.into_any(), c{rust_string(wrapper)}, &CALL)? }}")

    def lazy_generator_call(self, node, target, bound):
        generated = self.lazy_generator_value(node.args[0], bound)
        setup = [f"let target = {target};", f'require_generator_builtin(&target, "{node.func.id}")?;',
                 f"let generated = {generated};"]
        values = ", ".join(["generated", *(self.expression(arg, bound) for arg in node.args[1:])])
        setup.append(f"let args = PyTuple::new(py, [{values}])?;")
        if not node.keywords:
            return f"{{ {' '.join(setup)} target.call1(args)? }}"
        setup.append("let keywords = PyDict::new(py);")
        setup.extend(self.keyword_setup(node, bound))
        return f"{{ {' '.join(setup)} target.call(args, Some(&keywords))? }}"

    def keyword_setup(self, node, bound):
        assignments = []
        has_native_key = False
        for keyword in node.keywords:
            if keyword.arg is None:
                continue
            value = keyword.value
            if (keyword.arg == "key" and isinstance(value, ast.Lambda) and isinstance(node.func, ast.Name)
                    and node.func.id in {"sorted", "min", "max"}):
                translated = self.key_lambda(value, bound)
                has_native_key = True
            else:
                translated = self.expression(value, bound)
            assignments.append(f"keywords.set_item({rust_string(keyword.arg)}, {translated})?;")
        if has_native_key:
            assignments.append(f'require_generator_builtin(&target, "{node.func.id}")?;')
        return assignments

    def key_lambda(self, node, bound):
        args = node.args
        positions = (*args.posonlyargs, *args.args)
        if len(positions) != 1 or args.defaults or args.kwonlyargs or args.vararg or args.kwarg:
            raise Unsupported("key lambda requires one required positional argument")
        argument = positions[0].arg
        inner = bound | {argument}
        referenced = {child.id for child in ast.walk(node.body) if isinstance(child, ast.Name)
                      and isinstance(child.ctx, ast.Load)}
        captured = sorted(((bound | self.cells | self.captures) & referenced) - {argument})
        setup = ["let key_globals = globals.clone().unbind();", "let key_builtins = builtins.clone().unbind();"]
        setup.extend(f"let capture_{name_of(name)} = {self.captured_variable(name)}.clone().unbind();" for name in captured)
        body = ["let py = arguments.py();", "let globals = key_globals.bind(py);", "let builtins = key_builtins.bind(py);"]
        body.extend(f"let {self.captured_variable(name)} = capture_{name_of(name)}.bind(py).clone();" for name in captured)
        body.append(f"let {name_of(argument)} = arguments.get_item(0)?;")
        with self.generator_frame(True, (argument,)):
            body.append(f"Ok::<_, PyErr>(({self.expression(node.body, inner)}).unbind())")
        setup.append(f"PyCFunction::new_closure(py, None, None, move |arguments, _keywords| {{ {' '.join(body)} }})?.into_any()")
        return f"{{ {' '.join(setup)} }}"

    def generated_callable(self, node, bound, qualified=None):
        is_lambda = isinstance(node, ast.Lambda)
        is_async = isinstance(node, ast.AsyncFunctionDef)
        is_suspending_generator = not is_lambda and is_generator(node)
        source_name = "lambda" if is_lambda else node.name
        display_name = "<lambda>" if is_lambda else node.name
        facts = self.scopes.get((source_name, node.lineno))
        if facts is None:
            raise Unsupported("ambiguous nested callable scope")
        captures, _, cells, frame_names = facts
        if (self.comprehension_names - self.comprehension_cells.keys()).intersection(captures):
            raise Unsupported("nested callable captures a comprehension target")
        if set(captures) - self.cells - self.captures - self.comprehension_cells.keys():
            raise Unsupported("nested callable requires unavailable cells")
        if not is_lambda and node.type_params:
            raise Unsupported("generic nested callable")
        args = node.args
        named = (*args.posonlyargs, *args.args, *args.kwonlyargs)
        all_args = (*named, *(extra for extra in (args.vararg, args.kwarg) if extra))
        parameters = tuple(argument.arg for argument in all_args)
        qualified = qualified or f"{self.definition}.<locals>.{display_name}"
        nested = Lower(node, parameters, captures, cells, qualified, self.scopes, self.postponed_annotations,
                       callback=True, frame_names=frame_names)
        local_bound = set(parameters) - nested.slots - nested.cells
        if is_lambda:
            body = [f"    Ok({nested.expression(node.body, local_bound)})"]
        elif is_async or is_suspending_generator:
            body = nested.suspending_body(node, local_bound, is_async, is_async and is_suspending_generator)
        else:
            suite = node.body[1:] if ast.get_docstring(node, clean=False) is not None else node.body
            body, terminates = nested.block(suite, local_bound)
            if not terminates:
                body.append("    Ok(py.None().into_bound(py))")

        name_prefix = "__quorune_binding_"
        while any(name.startswith(name_prefix) for name in parameters):
            name_prefix += "_"
        callback_name = f"{name_prefix}native"
        default_values = []

        def parameter(argument, default=None):
            if default is None:
                return argument.arg
            key = f"{name_prefix}default_{len(default_values)}"
            default_values.append((key, self.expression(default, bound)))
            return f"{argument.arg}={key}"

        positional = (*args.posonlyargs, *args.args)
        defaults = (None,) * (len(positional) - len(args.defaults)) + tuple(args.defaults)
        signature = []
        for index, (argument, default) in enumerate(zip(positional, defaults, strict=True), 1):
            signature.append(parameter(argument, default))
            if index == len(args.posonlyargs):
                signature.append("/")
        if args.vararg:
            signature.append(f"*{args.vararg.arg}")
        elif args.kwonlyargs:
            signature.append("*")
        signature.extend(parameter(arg, default) for arg, default in zip(args.kwonlyargs, args.kw_defaults, strict=True))
        if args.kwarg:
            signature.append(f"**{args.kwarg.arg}")
        arguments = "".join(f"{part}," for part in parameters)
        native_call = f"{callback_name}(({arguments}))"
        header = f"{'async ' if is_async else ''}def build({', '.join(signature)}):\n"
        if is_async and is_suspending_generator:
            iterator = f"{name_prefix}iterator"
            value = f"{name_prefix}value"
            received = f"{name_prefix}received"
            error = f"{name_prefix}error"
            delegation = [
                f"{iterator} = {native_call}", "try:", f"    {value} = await {iterator}.__anext__()",
                "    while True:", "        try:", f"            {received} = yield {value}",
                "        except GeneratorExit:", f"            await {iterator}.aclose()", "            raise",
                f"        except BaseException as {error}:", f"            {value} = await {iterator}.athrow({error})",
                "        else:", f"            {value} = await {iterator}.asend({received})",
                "except StopAsyncIteration:", "    return",
            ]
            declaration = header + "".join(f"    {line}\n" for line in delegation)
        else:
            result = (f"await {native_call}" if is_async else f"(yield from {native_call})"
                      if is_suspending_generator else native_call)
            declaration = header + f"    return {result}\n"

        decorate = [] if is_lambda else [self.expression(decorator, bound) for decorator in node.decorator_list]
        setup = [f"let decorator_{index} = {compiled};" for index, compiled in enumerate(decorate)]
        setup.append("let frame = PyDict::new(py);")
        setup.extend(f"frame.set_item({rust_string(key)}, {compiled})?;" for key, compiled in default_values)
        annotations = [(arg.arg, arg.annotation) for arg in (*positional, args.vararg, *args.kwonlyargs, args.kwarg)
                       if arg is not None and arg.annotation is not None]
        if not is_lambda and node.returns is not None:
            annotations.append(("return", node.returns))
        setup.append("let annotations = PyDict::new(py);")
        for key, annotation in annotations:
            value = (f"PyString::new(py, {rust_string(ast.unparse(annotation))})" if self.postponed_annotations
                     else self.expression(annotation, bound))
            setup.append(f"annotations.set_item({rust_string(key)}, {value})?;")
        setup.extend(("let callback_globals = globals.clone().unbind();", "let callback_builtins = builtins.clone().unbind();"))
        setup.extend(f"let held_{name_of(name)} = {self.captured_variable(name)}.clone().unbind();" for name in captures)
        unpack = binding_arguments(nested, parameters)
        restore = [f"let {name_of(name)} = held_{name_of(name)}.bind(py).clone();" for name in captures]
        setup.append(
            "let native = PyCFunction::new_closure(py, None, None, move |call, _keywords| { "
            "let py = call.py(); let arguments = call.get_item(0)?.cast_into::<PyTuple>()?; "
            "let globals = callback_globals.bind(py); let builtins = callback_builtins.bind(py); "
            + " ".join((*restore, *unpack)) + " (|| -> PyResult<Bound<'_, PyAny>> { "
            + " ".join(body) + " })().map(Bound::unbind) })?;"
        )
        setup.append(f"frame.set_item({rust_string(callback_name)}, native)?;")
        setup.append(f"let mut callback = bind_generated_callable(py, &frame, c{rust_string(declaration)})?;")
        setup.append(f'callback.setattr("__name__", {rust_string(display_name)})?;')
        setup.append(f'callback.setattr("__qualname__", {rust_string(qualified)})?;')
        setup.append('callback.setattr("__module__", globals.get_item("__name__")?.unwrap_or_else(|| py.None().into_bound(py)))?;')
        setup.append('callback.setattr("__annotations__", annotations)?;')
        doc = None if is_lambda else ast.get_docstring(node, clean=False)
        if doc is not None:
            setup.append(f'if docstrings_enabled() {{ callback.setattr("__doc__", {rust_string(doc)})?; }}')
        setup.extend(f"callback = decorator_{i}.call1((callback,))?;" for i in reversed(range(len(decorate))))
        return "{ " + " ".join(setup) + " callback }"

    def local_type(self, node, bound):
        if node.type_params or node.bases or node.keywords or node.decorator_list:
            raise Unsupported("local class with bases, type parameters, metaclass or decorators")
        doc = ast.get_docstring(node, clean=False)
        methods = node.body[1:] if doc is not None else node.body
        qualified = f"{self.definition}.<locals>.{node.name}"
        entries = []
        for method in methods:
            if isinstance(method, ast.Pass):
                continue
            if not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)) or method.decorator_list:
                raise Unsupported("local class initializer")
            args = method.args
            annotations = (*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg)
            if (args.defaults or any(value is not None for value in args.kw_defaults)
                    or (not self.postponed_annotations and (method.returns is not None or any(
                        item is not None and item.annotation is not None for item in annotations)))):
                raise Unsupported("local class method definition depends on the class namespace")
            compiled = self.generated_callable(method, bound, f"{qualified}.{method.name}")
            entries.append(f"namespace.set_item({rust_string(method.name)}, {compiled})?;")
        if doc is not None:
            entries.insert(0, f'if docstrings_enabled() {{ namespace.set_item("__doc__", {rust_string(doc)})?; }}')
        return (f'{{ let namespace = PyDict::new(py); namespace.set_item("__qualname__", {rust_string(qualified)})?; '
                'namespace.set_item("__module__", lookup(globals, builtins, "__name__")?)?; '
                f"{' '.join(entries)} py.get_type::<PyType>().call1(({rust_string(node.name)}, PyTuple::empty(py), namespace))? }}")

    def suspending_body(self, node, bound, asynchronous, async_generator=False):
        """Emit a resumable Rust control-flow graph with owned lexical state."""
        suite = node.body[1:] if ast.get_docstring(node, clean=False) is not None else node.body
        states = [(["return Ok(Some((1, py.None())));"], None)]
        iterators, handlers = [], []
        suspension = ((ast.Await, ast.Yield) if async_generator else (ast.Await,)
                      if asynchronous else (ast.Yield, ast.YieldFrom))

        def state(lines, handler):
            states.append((lines, handler))
            return len(states) - 1

        def jump(target):
            return f"stage = {target}; return Ok(None);"

        def contains_suspension(statement):
            kinds = (*suspension, ast.AsyncFor, ast.AsyncWith) if asynchronous else suspension
            if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
                args = statement.args
                defaults = (*args.defaults, *(value for value in args.kw_defaults if value is not None))
                annotations = ()
                if not self.postponed_annotations:
                    parameters = (*args.posonlyargs, *args.args, args.vararg, *args.kwonlyargs, args.kwarg)
                    annotations = tuple(arg.annotation for arg in parameters if arg is not None and arg.annotation is not None)
                    if statement.returns is not None:
                        annotations = (*annotations, statement.returns)
                return any(contains_suspension(part) for part in (*statement.decorator_list, *defaults, *annotations))
            if isinstance(statement, ast.ClassDef):
                return any(contains_suspension(part) for part in (*statement.bases, *statement.decorator_list,
                                                                  *(item.value for item in statement.keywords)))
            return isinstance(statement, kinds) or any(isinstance(part, kinds) for part in immediate_scope(statement))

        def sequence(statements, following, exits, handler):
            for statement in reversed(statements):
                following = statement_state(statement, following, exits, handler)
            return following

        def statement_state(statement, following, exits, handler):
            operand = getattr(statement, "value", None)
            if isinstance(operand, ast.Await) and contains_suspension(operand.value):
                steps, result = self.resumable_expression(operand)
                lowered = copy(statement)
                lowered.value = result
                return sequence([*steps, lowered], following, exits, handler)
            if isinstance(operand, suspension) and isinstance(statement, (ast.Expr, ast.Assign, ast.AnnAssign, ast.Return)):
                if isinstance(statement, ast.Return):
                    resume = state(["return Ok(Some((1, received.clone_ref(py))));"], handler)
                elif isinstance(statement, (ast.Assign, ast.AnnAssign)):
                    targets = statement.targets if isinstance(statement, ast.Assign) else (statement.target,)
                    store = ["let result = received.bind(py);"]
                    for target in targets:
                        store.extend(self.bind(target, "result.clone()", bound.copy(), ""))
                    resume = state([*store, jump(following)], handler)
                else:
                    resume = state([jump(following)], handler)
                if async_generator and isinstance(operand, ast.Yield) and isinstance(operand.value, ast.Await):
                    awaited = state([f"stage = {resume}; return Ok(Some((3, received.clone_ref(py))));"], handler)
                    value = self.expression(operand.value.value, bound)
                    return state([f"stage = {awaited}; return Ok(Some((0, ({value}).unbind())));"], handler)
                value = self.expression(operand.value, bound) if operand.value is not None else "py.None().into_bound(py)"
                status = 2 if isinstance(operand, ast.YieldFrom) else 3 if async_generator and isinstance(operand, ast.Yield) else 0
                return state([f"stage = {resume}; return Ok(Some(({status}, ({value}).unbind())));"], handler)
            if asynchronous and isinstance(statement, (ast.Expr, ast.Assign, ast.AnnAssign, ast.Return)):
                if operand is not None and contains_suspension(operand):
                    steps, result = self.resumable_expression(operand)
                    lowered = copy(statement)
                    lowered.value = result
                    return sequence([*steps, lowered], following, exits, handler)
            if contains_suspension(statement):
                if isinstance(statement, ast.If):
                    yes = sequence(statement.body, following, exits, handler)
                    no = sequence(statement.orelse, following, exits, handler)
                    steps, test = self.resumable_expression(statement.test)
                    decision = state([f"stage = if ({self.expression(test, bound)}).is_truthy()? "
                                      f"{{ {yes} }} else {{ {no} }}; return Ok(None);"], handler)
                    return sequence(steps, decision, exits, handler)
                if isinstance(statement, ast.While):
                    test = state([], handler)
                    body = sequence(statement.body, test, (following, test), handler)
                    otherwise = sequence(statement.orelse, following, exits, handler)
                    steps, condition = self.resumable_expression(statement.test)
                    decision = state([f"if ({self.expression(condition, bound)}).is_truthy()? "
                                      f"{{ py.check_signals()?; stage = {body}; }} else {{ stage = {otherwise}; }} return Ok(None);"], handler)
                    states[test][0].append(jump(sequence(steps, decision, exits, handler)))
                    return test
                if isinstance(statement, ast.For):
                    iterator = f"iterator_{len(iterators)}"
                    iterators.append((iterator, "PyIterator"))
                    test = state([], handler)
                    stop = state([f"{iterator} = None;", jump(following)], handler)
                    body = sequence(statement.body, test, (stop, test), handler)
                    otherwise = sequence(statement.orelse, following, exits, handler)
                    states[test][0].extend((
                        f'let mut current = {iterator}.as_ref().expect("active loop iterator").bind(py).clone();',
                        f"let Some(item) = current.next() else {{ {iterator} = None; {jump(otherwise)} }};",
                        *self.bind(statement.target, "item?", bound.copy(), ""),
                        jump(body),
                    ))
                    steps, value = self.resumable_expression(statement.iter)
                    lowered = copy(statement)
                    lowered.iter = value
                    iterable = self.for_iterable(lowered, bound)
                    acquire = state([f"stage = {test}; {iterator} = Some(({iterable}).try_iter()?.unbind()); return Ok(None);"], handler)
                    return sequence(steps, acquire, exits, handler)
                if isinstance(statement, ast.AsyncFor):
                    iterator = f"iterator_{len(iterators)}"
                    iterators.append((iterator, "PyAny"))
                    test = state([], handler)
                    stop = state([f"{iterator} = None;", jump(following)], handler)
                    body = sequence(statement.body, test, (stop, test), handler)
                    otherwise = sequence(statement.orelse, following, exits, handler)
                    resumed = state([
                        "let entry = received.bind(py).cast::<PyTuple>()?;",
                        f"if !entry.get_item(0)?.is_truthy()? {{ {iterator} = None; {jump(otherwise)} }}",
                        *self.bind(statement.target, "entry.get_item(1)?", bound.copy(), ""),
                        jump(body),
                    ], handler)
                    states[test][0].extend((
                        f'let current = {iterator}.as_ref().expect("active async loop iterator").bind(py);',
                        f"stage = {resumed}; return Ok(Some((0, async_loop_next(current)?.unbind())));",
                    ))
                    steps, value = self.resumable_expression(statement.iter)
                    iterable = self.expression(value, bound)
                    acquire = state([f"stage = {test}; {iterator} = Some(async_loop_iterator({iterable})?.unbind()); return Ok(None);"], handler)
                    return sequence(steps, acquire, exits, handler)
                if isinstance(statement, (ast.With, ast.AsyncWith)):
                    expanded = self.resumable_context(statement)
                    return sequence(expanded, following, exits, handler)
                if isinstance(statement, ast.Try):
                    enclosing = handler
                    if statement.finalbody:
                        enclosing = len(handlers)
                        if any(contains_suspension(part) for part in statement.finalbody):
                            active = enclosing + 1
                            handlers.extend(((handler, "deferred finally", None, following, exits),
                                             (handler, "active finally", enclosing, following, exits)))
                            restore = state([
                                f'let (completion, destination) = pending_{enclosing}.take().expect("active finalizer");',
                                "stage = destination; return completion;",
                            ], active)
                            entry = sequence(statement.finalbody, restore, exits, active)
                            handlers[enclosing] = (handler, "deferred finally", entry, following, exits)
                        else:
                            handlers.append((handler, "finally", statement.finalbody, following, exits))
                    otherwise = sequence(statement.orelse, following, exits, enclosing)
                    protected = enclosing
                    if statement.handlers:
                        protected = len(handlers)
                        if any(contains_suspension(clause) for clause in statement.handlers):
                            handlers.append((enclosing, "deferred except", None, following, exits))
                            branches = []
                            for clause in statement.handlers:
                                active = len(handlers)
                                handlers.append((enclosing, "active except", clause.name, following, exits))
                                entry = sequence(clause.body, following, exits, active)
                                if clause.name:
                                    value = f'caught_{active}.as_ref().expect("active handler").value(py).clone().into_any()'
                                    bind_alias = self.bind(ast.Name(id=clause.name), value, bound.copy(), "")
                                    entry = state([*bind_alias, jump(entry)], active)
                                branches.append((clause.type, active, entry))
                            handlers[protected] = (enclosing, "deferred except", branches, following, exits)
                        else:
                            handlers.append((enclosing, "except", statement.handlers, following, exits))
                    return sequence(statement.body, otherwise, exits, protected)
                raise Unsupported(f"suspension inside {type(statement).__name__}")
            sync, ended = self.block((statement,), bound.copy(), inside_loop=exits is not None, flow=True, owns_loop=False)
            if not ended:
                sync.append("    Ok(StatementFlow::Next)")
            jumps = [jump(target) for target in exits] if exits else [
                'return Err(PyRuntimeError::new_err("break outside a resumable loop"));',
                'return Err(PyRuntimeError::new_err("continue outside a resumable loop"));',
            ]
            return state([
                f"let control = (|| -> PyResult<StatementFlow<{self.lifetime}>> {{", *sync, "})();",
                "match control? {",
                f"StatementFlow::Next => {{ {jump(following)} }}",
                f"StatementFlow::Break => {{ {jumps[0]} }}",
                f"StatementFlow::Continue => {{ {jumps[1]} }}",
                "StatementFlow::Return(value) => return Ok(Some((1, value.unbind()))),",
                "}",
            ], handler)

        start = sequence(suite, 0, None, None)
        names = sorted(self.cells | self.captures)
        routes = (self.suspension_exception_routes(handlers, bound) if handlers else
                  ["if let Some((mode, value)) = outcome? { return Ok((mode, value, None)); }"])
        setup = ["let awaited_globals = globals.clone().unbind();", "let awaited_builtins = builtins.clone().unbind();"]
        if self.uses_frame_locals:
            setup.append("let owned_frame_locals = frame_locals.unbind();")
        setup.extend(f"let coroutine_{name_of(name)} = {name_of(name)}.clone().unbind();" for name in names)
        setup.extend(f"let mut {iterator}: Option<Py<{kind}>> = None;" for iterator, kind in iterators)
        setup.extend(f"let mut pending_{index}: Option<(SuspensionOutcome, usize)> = None;"
                     for index, (_, kind, _, _, _) in enumerate(handlers) if kind == "deferred finally")
        setup.extend(f"let mut caught_{index}: Option<PyErr> = None;"
                     for index, (_, kind, _, _, _) in enumerate(handlers) if kind == "active except")
        setup.extend((f"let mut stage = {start}usize;", "let cursor = suspension_cursor(py, move |py, received, raised| {",
                      "let globals = awaited_globals.bind(py); let builtins = awaited_builtins.bind(py);"))
        if self.uses_frame_locals:
            setup.append("let frame_locals = owned_frame_locals.bind(py);")
        setup.extend(f"let {name_of(name)} = coroutine_{name_of(name)}.bind(py).clone();" for name in names)
        setup.append("let mut raised = raised; 'driver: loop { let failed_stage = stage;")
        setup.extend(self.suspension_region_functions(states, handlers))
        setup.append("let mut step = || -> SuspensionOutcome { match stage {")
        for index, (body, _) in enumerate(states):
            setup.extend((f"{index} => {{", *body, "},"))
        setup.extend(('_ => Err(PyRuntimeError::new_err("invalid continuation state")),', "} };",
                      "let outcome = match raised.take() { Some(error) => Err(error),",
                      "None => match &active_error { Some(error) => with_exception_context(py, error.clone_ref(py), |_| step()),",
                      "None => step(), }, };"))
        setup.extend(routes)
        bridge = ("python_async_generator" if async_generator else "python_coroutine" if asynchronous
                  else "python_generator_function")
        setup.extend(("} })?;", f"Ok({bridge}(cursor, {rust_string(self.definition)})?)"))
        return setup

    def resumable_expression(self, node):
        """Store values that Python evaluates before an await in owned cells."""
        def awaits(part):
            return part is not None and (isinstance(part, ast.Await) or any(isinstance(child, ast.Await) for child in immediate_scope(part)))

        def reserve():
            occupied = self.locals | self.cells | self.captures | self.globals
            name = f"quorune_await_value_{self.temporary}"
            self.temporary += 1
            while name in occupied:
                name += "_"
            self.cells |= {name}
            return name

        def store(name, value):
            return ast.Assign(targets=[ast.Name(id=name)], value=value)

        def read(name):
            return ast.Name(id=name, ctx=ast.Load())

        def ordered(parts):
            steps = []
            values = []
            for index, part in enumerate(parts):
                before, value = self.resumable_expression(part)
                steps.extend(before)
                if value is not None and any(awaits(later) for later in parts[index + 1:]):
                    name = reserve()
                    steps.append(store(name, value))
                    value = read(name)
                values.append(value)
            return steps, values

        if not awaits(node):
            return [], node
        result = copy(node)
        if isinstance(node, ast.Await):
            steps, value = self.resumable_expression(node.value)
            name = reserve()
            return [*steps, store(name, ast.Await(value=value))], read(name)
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            first = copy(node.generators[0])
            steps, first.iter = self.resumable_expression(first.iter)
            if not steps:
                raise Unsupported("await inside a comprehension body")
            result.generators = [first, *node.generators[1:]]
            return steps, result
        if isinstance(node, ast.IfExp):
            test_steps, test = self.resumable_expression(node.test)
            yes_steps, yes = self.resumable_expression(node.body)
            no_steps, no = self.resumable_expression(node.orelse)
            name = reserve()
            conditional = ast.If(test=test, body=[*yes_steps, store(name, yes)], orelse=[*no_steps, store(name, no)])
            return [*test_steps, conditional], read(name)
        if isinstance(node, ast.BoolOp):
            steps, first = self.resumable_expression(node.values[0])
            name = reserve()
            steps.append(store(name, first))
            continuation = []
            for part in reversed(node.values[1:]):
                before, value = self.resumable_expression(part)
                test = read(name) if isinstance(node.op, ast.And) else ast.UnaryOp(op=ast.Not(), operand=read(name))
                continuation = [ast.If(test=test, body=[*before, store(name, value), *continuation], orelse=[])]
            return [*steps, *continuation], read(name)
        if isinstance(node, (ast.Attribute, ast.UnaryOp, ast.BinOp, ast.Subscript, ast.Slice, ast.NamedExpr)):
            attributes = {
                ast.Attribute: ("value",), ast.UnaryOp: ("operand",), ast.BinOp: ("left", "right"),
                ast.Subscript: ("value", "slice"), ast.Slice: ("lower", "upper", "step"), ast.NamedExpr: ("value",),
            }[type(node)]
            steps, values = ordered([getattr(node, attr) for attr in attributes])
            for attr, value in zip(attributes, values, strict=True):
                setattr(result, attr, value)
            return steps, result
        if isinstance(node, ast.Compare) and len(node.comparators) == 1:
            steps, (result.left, right) = ordered([node.left, node.comparators[0]])
            result.comparators = [right]
            return steps, result
        if isinstance(node, ast.Call) and all(not isinstance(arg, ast.Starred) for arg in node.args) and all(
            keyword.arg is not None for keyword in node.keywords
        ):
            steps, values = ordered([node.func, *node.args, *(entry.value for entry in node.keywords)])
            result.func, *operands = values
            result.args = operands[:len(node.args)]
            result.keywords = [ast.keyword(arg=entry.arg, value=value)
                               for entry, value in zip(node.keywords, operands[len(node.args):], strict=True)]
            return steps, result
        if isinstance(node, (ast.List, ast.Tuple)) and all(not isinstance(part, ast.Starred) for part in node.elts):
            steps, result.elts = ordered(node.elts)
            return steps, result
        if isinstance(node, ast.Dict):
            return self.resumable_dictionary(node, reserve, store, read)
        raise Unsupported(f"await inside {type(node).__name__} expression")

    def resumable_dictionary(self, node, reserve, store, read):
        layout = tuple("unpacked" if key is None else "constant" if isinstance(key, ast.Constant) else "dynamic"
                       for key in node.keys)
        steps, stack = [], []

        def hold(expression):
            before, value = self.resumable_expression(expression)
            name = reserve()
            steps.extend((*before, store(name, value)))
            return name

        def take(count):
            if count == 0:
                return []
            values = stack[-count:]
            del stack[-count:]
            return values

        def release(names):
            steps.extend(ast.Delete(targets=[ast.Name(id=name)]) for name in names)

        for op, arg in dictionary_schedule(layout):
            if op == "LOAD_NAME":
                slot = int(arg[1:])
                stack.append(hold(node.keys[slot] if arg.startswith("k") else node.values[slot]))
            elif op == "LOAD_CONST" and isinstance(arg, tuple):
                stack.append(arg)
            elif op == "LOAD_CONST" and type(arg) is int:
                stack.append(hold(node.keys[arg]))
            elif op == "BUILD_MAP":
                entries = take(arg * 2)
                stack.append(hold(ast.Dict(keys=[read(name) for name in entries[::2]],
                                           values=[read(name) for name in entries[1::2]])))
                release(entries)
            elif op == "BUILD_CONST_KEY_MAP":
                keys = stack.pop()
                values = take(arg)
                stack.append(hold(ast.Dict(keys=[node.keys[index] for index in keys],
                                           values=[read(name) for name in values])))
                release(values)
            elif op == "MAP_ADD":
                key, value = take(2)
                target = ast.Subscript(value=read(stack[-arg]), slice=read(key))
                steps.append(ast.Assign(targets=[target], value=read(value)))
                release((key, value))
            elif op == "DICT_UPDATE":
                other = stack.pop()
                target = self.expression(read(stack[-arg]), set())
                value = self.expression(read(other), set())
                merge = ast.Constant(value=None)
                merge._suspension_expression = f"{{ merge_display(&({target}).cast_into::<PyDict>()?, {value})?; py.None().into_bound(py) }}"
                steps.append(ast.Expr(value=merge))
                release((other,))
            elif op == "RETURN_VALUE":
                return steps, read(stack[0])
            elif op not in {"RESUME", "EXTENDED_ARG"}:
                raise Unsupported(f"resumable dictionary display opcode {op}")
        raise Unsupported("resumable dictionary display did not produce a result")

    def resumable_context(self, statement):
        """Expand a context boundary into constructor, protected body and cleanup states."""
        item = statement.items[0]
        asynchronous = isinstance(statement, ast.AsyncWith)
        flag = str(asynchronous).lower()
        occupied = self.locals | self.cells | self.captures | self.globals
        prefix = f"quorune_suspend_context_{self.temporary}_"
        self.temporary += 1
        while any(name.startswith(prefix) for name in occupied):
            prefix += "_"
        manager, guard, entered, clean, failure, exited = (prefix + suffix for suffix in
            ("manager", "guard", "entered", "clean", "failure", "exited"))
        self.cells |= {manager, guard, entered, clean, failure, exited}

        def native(expression):
            ast_value = ast.Constant(value=None)
            ast_value._suspension_expression = expression
            return ast_value

        def assignment(name, value):
            return ast.Assign(targets=[ast.Name(id=name)], value=value)

        def read(name):
            return f"read_own_cell(&{name_of(name)}, {rust_string(name)})?"

        def leave(exception):
            value = native(f"context_suspend_exit({read(guard)}, {exception}, {flag})?")
            if asynchronous:
                return [assignment(exited, ast.Await(value=value)), ast.Expr(value=native(f"context_event({read(exited)})?"))]
            return [ast.Expr(value=value)]

        enter = "__anext__" if asynchronous else "__next__"
        acquired = native(f'({read(guard)}).call_method0("{enter}")?')
        if asynchronous:
            acquired = ast.Await(value=acquired)
        before = [
            assignment(manager, item.context_expr),
            assignment(guard, native(f"suspension_context({read(manager)}, {flag})?")),
            assignment(entered, acquired),
            assignment(entered, native(f"context_event({read(entered)})?")),
            assignment(clean, ast.Constant(value=True)),
        ]
        body = [ast.Assign(targets=[item.optional_vars], value=ast.Name(id=entered, ctx=ast.Load()))] if item.optional_vars else []
        body.extend([type(statement)(items=statement.items[1:], body=statement.body)] if len(statement.items) > 1 else statement.body)
        caught = ast.ExceptHandler(type=native("py.get_type::<PyBaseException>().into_any()"), name=failure,
                                  body=[assignment(clean, ast.Constant(value=False)), *leave(f"Some({read(failure)})")])
        cleanup = ast.If(test=ast.Name(id=clean, ctx=ast.Load()), body=leave("None"), orelse=[])
        return [*before, ast.Try(body=body, handlers=[caught], orelse=[], finalbody=[cleanup])]

    @staticmethod
    def suspension_region_functions(states, handlers):
        if not handlers:
            return ["let active_error: Option<PyErr> = None;"]
        regions = defaultdict(list)
        for index, (_, handler) in enumerate(states):
            if handler is not None:
                regions[handler].append(str(index))
        code = ["let route = |position: usize| match position {"]
        code.extend(f"{' | '.join(indices)} => Some({handler})," for handler, indices in regions.items())
        code.extend(("_ => None,", "};", "let enclosing = |handler: usize| match handler {"))
        for index, (parent, _, _, _, _) in enumerate(handlers):
            if parent is not None:
                code.append(f"{index} => Some({parent}),")
        code.extend(("_ => None,", "};", "let active_error: Option<PyErr> = {",
                     "let mut position = route(failed_stage); let mut active = None;",
                     "while let Some(region) = position { match region {"))
        for index, (_, kind, owner, _, _) in enumerate(handlers):
            if kind == "active finally":
                code.append(f"{index} => if let Some((Err(error), _)) = &pending_{owner} {{ active = Some(error.clone_ref(py)); break; }},")
            if kind == "active except":
                code.append(f"{index} => if let Some(error) = &caught_{index} {{ active = Some(error.clone_ref(py)); break; }},")
        code.extend(("_ => {},", "} position = enclosing(region); } active };"))
        return code

    def suspension_exception_routes(self, handlers, bound):
        code = [
            "let mut outcome = outcome;",
            "if matches!(&outcome, Ok(Some((0 | 2 | 3, _)))) {",
            "let (mode, value) = outcome?.expect(\"suspension\");",
            "return Ok((mode, value, active_error.map(|error| error.into_value(py).into_any())));",
            "}",
            "let mut handler = route(failed_stage);",
            "while let Some(current) = handler {",
            "if matches!(&outcome, Ok(None)) {",
            "let mut destination = route(stage);",
            "while let Some(next) = destination {",
            "if next == current { break; } destination = enclosing(next);",
            "}",
            "if destination == Some(current) { break; }",
            "}",
            "match current {",
        ]
        for index, (_, kind, content, following, exits) in enumerate(handlers):
            if kind == "deferred finally":
                code.append(f"{index} => {{ pending_{index} = Some((outcome, stage)); stage = {content}; continue 'driver; }},")
                continue
            if kind == "active finally":
                code.append(f"{index} => {{ pending_{content} = None; }},")
                continue
            if kind == "deferred except":
                code.extend((f"{index} => {{", "if let Err(ref failure) = outcome {",
                             "let selected = with_exception_context(py, failure.clone_ref(py), |error| {"))
                for condition, active, entry in content:
                    success = f"return Ok(Some(({active}, {entry})));"
                    if condition is None:
                        code.append(success)
                    else:
                        check = self.expression(condition, bound)
                        code.append(f"if exception_matches(error, &({check}))? {{ {success} }}")
                code.extend(("Ok(None)", "});", "match selected {", "Ok(Some((active, entry))) => {",
                             "match active {"))
                code.extend(f"{active} => caught_{active} = Some(failure.clone_ref(py)),"
                            for _, active, _ in content)
                code.extend(('_ => return Err(PyRuntimeError::new_err("invalid deferred handler")),',
                             "}", "outcome = Ok(None); stage = entry;", "},",
                             "Ok(None) => {},", "Err(error) => outcome = Err(error),", "}", "}", "},"))
                continue
            if kind == "active except":
                clear = self.exception_alias_clear(content)
                code.append(f"{index} => {{ caught_{index} = None; {clear} }},")
                continue
            if kind == "except":
                code.extend((f"{index} => {{", "if let Err(ref failure) = outcome {",
                             "let handled = match Err::<StatementFlow<'_>, PyErr>(failure.clone_ref(py)) {",
                             *self.try_handlers(content, bound, 1, exits is not None), "other => other, };",
                             f"if matches!(&handled, Ok(StatementFlow::Next)) {{ stage = {following}; outcome = Ok(None); }}"))
            else:
                suite = self.protected_body(content, bound.copy(), 1, exits is not None)
                code.extend((f"{index} => {{", f"let mut cleanup = || -> PyResult<StatementFlow<{self.lifetime}>> {{",
                             *suite, "};", "let handled = match &outcome {",
                             "Err(error) => with_exception_context(py, error.clone_ref(py), |_| cleanup()),",
                             "_ => cleanup(),", "};"))
            code.extend(("match handled {", "Ok(StatementFlow::Next) => {},",
                         "Ok(StatementFlow::Return(value)) => outcome = Ok(Some((1, value.unbind()))),"))
            for control, target in zip(("Break", "Continue"), exits or (None, None), strict=True):
                transition = (f"stage = {target}; outcome = Ok(None);" if target is not None else
                              'return Err(PyRuntimeError::new_err("loop exit outside a resumable loop"));')
                code.append(f"Ok(StatementFlow::{control}) => {{ {transition} }}")
            code.extend(("Err(error) => outcome = Err(error),", "}"))
            if kind == "except":
                code.append("}")
            code.append("},")
        code.extend((
            '_ => return Err(PyRuntimeError::new_err("invalid protected continuation region")),',
            "}", "handler = enclosing(current);", "}",
            "if let Some((mode, value)) = outcome? { return Ok((mode, value, None)); }",
        ))
        return code

    def exception_alias_clear(self, name):
        if name is None:
            return ""
        if name in self.globals:
            return f"clear_global(globals, {rust_string(name)})?;"
        if name in self.cells | self.nonlocals:
            return f"clear_cell(&{name_of(name)})?;"
        return f"slot_{name_of(name)} = None;"

    def lazy_generator_value(self, generator, bound):
        if any(clause.is_async for clause in generator.generators):
            raise Unsupported("asynchronous lazy generator")
        if len(generator.generators) > 1:
            return self.nested_generator_value(generator, bound)
        clause = generator.generators[0]
        if any(isinstance(part, (ast.Subscript, ast.Attribute)) for part in ast.walk(clause.target)):
            raise Unsupported("generator assigns through a dynamic target")

        declared = {part.id for part in ast.walk(clause.target)
                    if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store)}
        inner = bound - declared
        used = self.generator_dependencies([generator.elt, *clause.ifs])
        captured = sorted(((inner | self.cells | self.captures) & used) - declared)
        setup = [f"let seed = ({self.expression(clause.iter, bound)}).try_iter()?.unbind();",
                 "let iteration_globals = globals.clone().unbind();", "let iteration_builtins = builtins.clone().unbind();"]
        setup.extend(f"let captured_{name_of(name)} = {self.captured_variable(name)}.clone().unbind();" for name in captured)
        body = ["let globals = iteration_globals.bind(py);", "let builtins = iteration_builtins.bind(py);"]
        body.extend(f"let {self.captured_variable(name)} = captured_{name_of(name)}.bind(py).clone();" for name in captured)
        body.append("for item in seed.bind(py).clone() {")
        body.extend(self.bind(clause.target, "item?", inner, "", inside_generator=True, lexical=True))
        with self.generator_frame(True, declared):
            checks = [f"generator_step(py, || ({self.expression(check, inner)}).is_truthy())?" for check in clause.ifs]
            value = f"return Ok(Some(generator_step(py, || Ok({self.expression(generator.elt, inner)}))?.unbind()));"
        body.append(f"if {' && '.join(checks)} {{ {value} }}" if checks else value)
        body.extend(("}", "Ok(None)"))
        return f"{{ {' '.join(setup)} emitted_generator(py, move |py| {{ {' '.join(body)} }})?.into_any() }}"

    def nested_generator_value(self, generator, bound):
        clauses = generator.generators
        groups = []
        declared = set()
        for clause in clauses:
            if any(isinstance(part, (ast.Subscript, ast.Attribute)) for part in ast.walk(clause.target)):
                raise Unsupported("generator assigns through a dynamic target")
            current = {part.id for part in ast.walk(clause.target)
                       if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store)}
            if declared & current:
                raise Unsupported("nested generator reuses a target name")
            groups.append(current)
            declared.update(current)

        def loads(expressions):
            return {part.id for expression in expressions for part in ast.walk(expression)
                    if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Load)}

        used = self.generator_dependencies([generator.elt, *(condition for clause in clauses for condition in clause.ifs),
                                            *(clause.iter for clause in clauses[1:])])
        captured = sorted(((bound | self.cells | self.captures) & used) - declared)
        slots = sorted(declared)
        setup = [f"let seed = ({self.expression(clauses[0].iter, bound)}).try_iter()?.unbind();",
                 "let iteration_globals = globals.clone().unbind();", "let iteration_builtins = builtins.clone().unbind();"]
        setup.extend(f"let captured_{name_of(name)} = {self.captured_variable(name)}.clone().unbind();" for name in captured)
        setup.append("let mut iterators = vec![Some(seed)" + ", None" * (len(clauses) - 1) + "];")
        setup.extend(f"let mut generator_slot_{name_of(name)}: Option<Py<PyAny>> = None;" for name in slots)
        setup.append("let mut depth = 0;")
        body = ["let globals = iteration_globals.bind(py);", "let builtins = iteration_builtins.bind(py);"]
        body.extend(f"let {self.captured_variable(name)} = captured_{name_of(name)}.bind(py).clone();" for name in captured)
        body.append("loop { match depth {")
        parents = set()
        for depth, clause in enumerate(clauses):
            inner = (bound - declared) | parents
            body.extend((f"{depth} => {{",
                         f'let mut current = iterators[{depth}].as_ref().expect("active generator iterator").bind(py).clone();'))
            exhausted = "return Ok(None);" if depth == 0 else f"iterators[{depth}] = None; depth -= 1; continue;"
            body.append(f"let Some(item) = current.next() else {{ {exhausted} }};")
            body.extend(f'let {name_of(name)} = generator_slot_{name_of(name)}.as_ref().expect("active generator local").bind(py).clone();'
                        for name in sorted(parents))
            body.extend(self.bind(clause.target, "item?", inner, "", inside_generator=True, retain=True, lexical=True))
            parents.update(groups[depth])
            if loads(clause.ifs) & (declared - parents):
                raise Unsupported("nested generator reads a later local in a filter")
            with self.generator_frame(True, parents):
                for check in clause.ifs:
                    body.append(f"if !generator_step(py, || ({self.expression(check, inner)}).is_truthy())? {{ continue; }}")
                if depth + 1 == len(clauses):
                    body.append(f"return Ok(Some(generator_step(py, || Ok({self.expression(generator.elt, inner)}))?.unbind()));")
                else:
                    next_iter = clauses[depth + 1].iter
                    if loads([next_iter]) & (declared - parents):
                        raise Unsupported("nested generator reads a later local in an iterable")
                    iterator = self.expression(next_iter, inner)
                    body.append(f"iterators[{depth + 1}] = Some(generator_step(py, || ({iterator}).try_iter())?.unbind());")
                    body.append("depth += 1;")
            body.append("}")
        body.append('_ => unreachable!("generator depth outside its clauses"), } }')
        return f"{{ {' '.join(setup)} emitted_generator(py, move |py| {{ {' '.join(body)} }})?.into_any() }}"

    def generator_dependencies(self, expressions):
        lexical = self.cells | self.captures | self.slots
        return {part.id for expression in expressions for part in ast.walk(expression)
                if isinstance(part, ast.Name) and (isinstance(part.ctx, ast.Load) or part.id in lexical)}

    def compare(self, left, right, operation):
        if operation in COMPARE:
            return f"{left}.rich_compare(&{right}, CompareOp::{COMPARE[operation]})?"
        if operation in {ast.Is, ast.IsNot}:
            negate = "!" if operation is ast.IsNot else ""
            return f"boolean(py, {negate}{left}.is(&{right}))"
        if operation in {ast.In, ast.NotIn}:
            negate = "!" if operation is ast.NotIn else ""
            return f"boolean(py, {negate}{right}.contains(&{left})?)"
        raise Unsupported("comparison operator")

    def comprehension(self, node, pending, bound, consumer=None, nested=False, first_iterator=None, lexical_cells=None):
        step = next(pending, None)
        lower = lambda child: self.expression(child, bound)
        def guarded(code):
            return f"generator_step(py, || Ok({code}))?" if consumer else code

        if step is None:
            if isinstance(node, ast.DictComp):
                return f"collected.set_item({lower(node.key)}, {lower(node.value)})?;"
            if consumer == "next":
                return f"break 'reduce Some({guarded(lower(node.elt))});"
            if consumer in {"all", "any"}:
                invert = "!" if consumer == "all" else ""
                result = str(consumer == "any").lower()
                item = guarded(lower(node.elt))
                return f"if {invert}({item}).is_truthy()? {{ break 'reduce {result}; }}"
            method = "append" if consumer in {"list", "tuple"} or isinstance(node, ast.ListComp) else "add"
            return f"collected.{method}({guarded(lower(node.elt))})?;"
        if step.is_async:
            raise Unsupported("comprehension binding")
        if consumer and any(isinstance(part, (ast.Subscript, ast.Attribute)) for part in ast.walk(step.target)):
            raise Unsupported("generator assigns through a dynamic target")
        declared = {part.id for part in ast.walk(step.target)
                    if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store)}
        inner = bound - declared
        iterator = first_iterator or f"({lower(step.iter)}).try_iter()?"
        if nested:
            iterator = guarded(iterator)
        cells = {name: lexical_cells[name] for name in declared if lexical_cells and name in lexical_cells}
        with self.generator_frame(bool(consumer), declared, cells):
            bindings = " ".join(self.bind(step.target, "item?", inner, "", bool(consumer), lexical=True))
            checks = " && ".join(guarded(f"({self.expression(test, inner)}).is_truthy()?") for test in step.ifs)
            body = self.comprehension(node, pending, inner, consumer, True, lexical_cells=lexical_cells)
        if checks:
            body = f"if {checks} {{ {body} }}"
        return f"for item in {iterator} {{ {bindings} {body} }}"

    def bind(self, target, value, bound, pad, inside_generator=False, retain=False, lexical=False):
        if isinstance(target, ast.Name):
            if lexical and target.id in self.comprehension_cells:
                bound.add(target.id)
                variable = self.comprehension_cells[target.id]
                return [f'{pad}{variable}.setattr("cell_contents", {value})?;']
            if not lexical and target.id in self.globals:
                return [f"{pad}globals.set_item({rust_string(target.id)}, {value})?;"]
            if not lexical and target.id in self.cells | self.nonlocals:
                return [f'{pad}{name_of(target.id)}.setattr("cell_contents", {value})?;']
            if not lexical and target.id in self.slots:
                return [f"{pad}slot_{name_of(target.id)} = Some({value});"]
            declaration = "" if target.id in bound else "let mut "
            bound.add(target.id)
            name = name_of(target.id)
            statements = [f"{pad}{declaration}{name} = {value};"]
            if retain:
                statements.append(f"{pad}generator_slot_{name} = Some({name}.clone().unbind());")
            return statements
        if isinstance(target, (ast.Tuple, ast.List)):
            temporary = f"unpacked_{self.temporary}"
            self.temporary += 1
            starred = next((index for index, part in enumerate(target.elts) if isinstance(part, ast.Starred)), None)
            unpack = (f"unpack_fixed({value}, {len(target.elts)})" if starred is None else
                      f"unpack_extended({value}, {starred}, {len(target.elts) - starred - 1})")
            if inside_generator:
                unpack = f"generator_step(py, || {unpack})"
            lines = [f"{pad}let {temporary} = {unpack}?;"]
            for index, part in enumerate(target.elts):
                if isinstance(part, ast.Starred):
                    part = part.value
                lines.extend(self.bind(part, f"{temporary}[{index}].clone()", bound, pad, inside_generator, retain, lexical))
            return lines
        if isinstance(target, ast.Attribute):
            container = self.expression(target.value, bound)
            return [f"{pad}{{ let assigned = {value}; ({container}).setattr({rust_string(target.attr)}, assigned)?; }}"]
        if isinstance(target, ast.Subscript):
            container = self.expression(target.value, bound)
            index = self.expression(target.slice, bound)
            return [f"{pad}{{ let assigned = {value}; ({container}).set_item({index}, assigned)?; }}"]
        raise Unsupported("assignment target")

    def block(self, statements, bound, level=1, inside_loop=False, flow=False, owns_loop=True, loop_else=False):
        code = []
        pad = "    " * level
        term = False
        for node in statements:
            if term:
                break
            lower = lambda child: self.expression(child, bound)
            if isinstance(node, ast.Return):
                value = lower(node.value) if node.value is not None else "py.None().into_bound(py)"
                if flow:
                    value = f"StatementFlow::Return({value})"
                code.append(f"{pad}return Ok({value});")
                term = True
            elif isinstance(node, ast.Raise):
                if node.exc is None:
                    code.append(f"{pad}return Err(reraise_active_exception(py));")
                elif node.cause is None:
                    code.append(f"{pad}return Err(PyErr::from_value({lower(node.exc)}));")
                else:
                    code.append(f"{pad}return Err(explicit_cause({lower(node.exc)}, {lower(node.cause)})?);")
                term = True
            elif isinstance(node, ast.Try):
                code.extend(self.try_block(node, bound, level, inside_loop, flow, owns_loop, loop_else))
            elif isinstance(node, ast.With):
                code.extend(self.context_block(node, bound, level, inside_loop, flow, owns_loop, loop_else))
            elif isinstance(node, ast.Assert):
                args = f"(({lower(node.msg)}).unbind(),)" if node.msg is not None else "()"
                code.extend((f"{pad}if assertions_enabled() && !({lower(node.test)}).is_truthy()? {{",
                             f"{pad}    return Err(PyAssertionError::new_err({args}));", f"{pad}}}"))
            elif isinstance(node, (ast.ImportFrom, ast.Import)) and all(alias.name != "*" for alias in node.names):
                source = rust_string(ast.unparse(node))
                known = ", ".join(f"({rust_string(name)}, &{name_of(name)})" for name in sorted(bound))
                prepare = ""
                if self.slots or self.cells:
                    slots = " ".join(f"if let Some(value) = slot_{name_of(name)}.as_ref() "
                                     f"{{ locals.push(({rust_string(name)}, value)); }}" for name in sorted(self.slots))
                    prepare = f"let mut locals = vec![{known}]; {slots} "
                    if self.cells:
                        cells = " ".join(f"if let Some(value) = optional_cell(&{name_of(name)})? "
                                         f"{{ cell_locals.push(({rust_string(name)}, value)); }}" for name in sorted(self.cells))
                        prepare += f"let mut cell_locals = Vec::new(); {cells} "
                        prepare += "locals.extend(cell_locals.iter().map(|(name, value)| (*name, value))); "
                locals_arg = "&locals" if self.slots or self.cells else f"&[{known}]"
                code.append(f"{pad}let imported = {{ static CODE: PyOnceLock<Py<PyAny>> = PyOnceLock::new(); "
                            f"{prepare}from_import(globals, c{source}, {locals_arg}, &CODE)? }};")
                for alias in node.names:
                    target = alias.asname or alias.name.split(".")[0]
                    value = f"lookup_local(&imported, {rust_string(target)})?"
                    code.extend(self.bind(ast.Name(id=target), value, bound, pad))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and self.definition is not None:
                value = self.generated_callable(node, bound)
                code.extend(self.bind(ast.Name(id=node.name), value, bound, pad))
            elif isinstance(node, ast.ClassDef) and self.definition is not None:
                value = self.local_type(node, bound)
                code.extend(self.bind(ast.Name(id=node.name), value, bound, pad))
            elif isinstance(node, (ast.Global, ast.Nonlocal)) and self.definition is not None:
                continue
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                if node.value is None:
                    target = node.target
                    if isinstance(target, (ast.Attribute, ast.Subscript)):
                        code.append(f"{pad}let _ = {lower(target.value)};")
                    if isinstance(target, ast.Subscript):
                        code.append(f"{pad}let _ = {lower(target.slice)};")
                    continue
                if (isinstance(node.value, ast.GeneratorExp) and len(targets) == 1
                        and isinstance(targets[0], (ast.Tuple, ast.List))):
                    value = self.lazy_generator_value(node.value, bound)
                else:
                    value = lower(node.value)
                if len(targets) == 1:
                    code.extend(self.bind(targets[0], value, bound, pad))
                else:
                    code.append(f"{pad}let assigned = {value};")
                    for target in targets:
                        code.extend(self.bind(target, "assigned.clone()", bound, pad))
            elif isinstance(node, ast.AugAssign) and type(node.op) in OPS:
                code.extend(self.augmented_assignment(node, bound, pad))
            elif isinstance(node, ast.Delete):
                for target in node.targets:
                    code.extend(self.delete_target(target, bound, pad))
            elif isinstance(node, ast.If):
                condition = lower(node.test)
                yes_bound, no_bound = bound.copy(), bound.copy()
                yes, yes_term = self.block(node.body, yes_bound, level + 1, inside_loop, flow, owns_loop, loop_else)
                no, no_term = self.block(node.orelse, no_bound, level + 1, inside_loop, flow, owns_loop, loop_else)
                fallthrough = [names for names, terminal in ((yes_bound, yes_term), (no_bound, no_term)) if not terminal]
                new = sorted(set.intersection(*fallthrough) - bound) if fallthrough else []
                declaration = ""
                if new:
                    declaration = "let (" + "".join(f"mut {name_of(name)}," for name in new) + ") = "
                    values = f"{pad}    (" + "".join(f"{name_of(name)}," for name in new) + ")"
                    if not yes_term:
                        yes.append(values)
                    if not no_term:
                        no.append(values)
                    bound.update(new)
                code.extend((f"{pad}{declaration}if ({condition}).is_truthy()? {{", *yes, f"{pad}}}"))
                if no:
                    code.extend((f"{pad}else {{", *no, f"{pad}}}" + (";" if new else "")))
                term = yes_term and no_term
            elif isinstance(node, ast.For):
                assigned = {part.id for part in ast.walk(node.target)
                            if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store)}
                if (node.orelse and self.definition is None) or assigned & bound:
                    raise Unsupported("loop target or else")
                inner = bound.copy()
                bindings = self.bind(node.target, "value?", inner, pad + "    ")
                body, _ = self.block(node.body, inner, level + 1, True, flow, loop_else=bool(node.orelse))
                iterable = self.for_iterable(node, bound)
                if node.orelse:
                    code.append(f"{pad}let mut values = ({iterable}).try_iter()?;")
                    guard = f"{pad}    let Some(value) = values.next() else {{ break true; }};"
                    code.extend(self.loop_with_else(node, (guard, *bindings, *body), bound, level, inside_loop,
                                                    flow, owns_loop, loop_else))
                else:
                    code.extend((f"{pad}for value in ({iterable}).try_iter()? {{", *bindings, *body, f"{pad}}}"))
            elif isinstance(node, ast.While) and (not node.orelse or self.definition is not None):
                body, _ = self.block(node.body, bound.copy(), level + 1, True, flow, loop_else=bool(node.orelse))
                condition = f"({lower(node.test)}).is_truthy()?"
                if node.orelse:
                    guard = f"{pad}    if !{condition} {{ break true; }}"
                    code.extend(self.loop_with_else(node, (guard, f"{pad}    py.check_signals()?;", *body), bound,
                                                    level, inside_loop, flow, owns_loop, loop_else))
                else:
                    code.extend((f"{pad}while {condition} {{", f"{pad}    py.check_signals()?;", *body, f"{pad}}}"))
            elif isinstance(node, (ast.Continue, ast.Break)) and inside_loop:
                control = type(node).__name__
                jump = "break false" if loop_else and control == "Break" else control.lower()
                code.append(f"{pad}{jump};" if owns_loop else f"{pad}return Ok(StatementFlow::{control});")
                term = True
            elif isinstance(node, ast.Expr):
                code.append(f"{pad}let _ = {lower(node.value)};")
            elif not isinstance(node, ast.Pass):
                raise Unsupported(f"statement:{type(node).__name__}")
        return code, term

    def loop_with_else(self, node, body, bound, level, inside_loop, flow, owns_loop, loop_else):
        pad = "    " * level
        otherwise, _ = self.block(node.orelse, bound.copy(), level + 1, inside_loop, flow, owns_loop, loop_else)
        return [f"{pad}if loop {{", *body, f"{pad}}} {{", *otherwise, f"{pad}}}"]

    def for_iterable(self, loop, bound):
        if not isinstance(loop.iter, ast.GeneratorExp):
            return self.expression(loop.iter, bound)
        # The native iterator holds references to the captured outer values.
        # Preserve a Python cell when the loop could rebind any of its names.
        assigned = set()
        for statement in (loop.target, *loop.body):
            for child in ast.walk(statement):
                if isinstance(child, ast.Name) and isinstance(child.ctx, (ast.Store, ast.Del)):
                    assigned.add(child.id)
                elif isinstance(child, (ast.Import, ast.ImportFrom)):
                    assigned.update(alias.asname or alias.name.split(".")[0] for alias in child.names)
                elif isinstance(child, ast.ExceptHandler) and child.name:
                    assigned.add(child.name)
        read = {child.id for child in ast.walk(loop.iter)
                if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load)}
        if assigned & read & (self.locals - self.cells - self.nonlocals - self.globals):
            raise Unsupported("loop can rebind a generator capture")
        return self.lazy_generator_value(loop.iter, bound)

    def augmented_assignment(self, node, bound, pad):
        target = node.target
        right = self.expression(node.value, bound)
        op = rust_string(OPS[type(node.op)])
        if isinstance(target, ast.Name):
            if target.id not in bound and target.id not in (self.slots | self.cells | self.nonlocals | self.globals):
                raise Unsupported("augmented assignment has no bound local")
            left = self.expression(target, bound)
            return self.bind(target, f"inplace_binary({left}, {right}, {op})?", bound, pad)
        if isinstance(target, ast.Attribute):
            accessor = rust_string(target.attr)
            setup = [f"let owner = {self.expression(target.value, bound)};"]
            read = f"owner.getattr({accessor})?"
            write = f"owner.setattr({accessor}, assigned)?;"
        elif isinstance(target, ast.Subscript):
            setup = [f"let owner = {self.expression(target.value, bound)};",
                     f"let index = {self.expression(target.slice, bound)};"]
            read = "owner.get_item(&index)?"
            write = "owner.set_item(index, assigned)?;"
        else:
            raise Unsupported("augmented assignment target")
        # Carry the same evaluated owner and index through the get and set.
        setup.extend((f"let left = {read};", f"let assigned = inplace_binary(left, {right}, {op})?;", write))
        return [f"{pad}{{ {' '.join(setup)} }}"]

    def delete_target(self, target, bound, pad):
        lower = lambda value: self.expression(value, bound)
        if isinstance(target, ast.Name) and target.id in self.globals:
            return [f"{pad}delete_global(globals, {rust_string(target.id)})?;"]
        if isinstance(target, ast.Name) and target.id in self.cells | self.nonlocals:
            return [f"{pad}let _ = {lower(target)};", f'{pad}{name_of(target.id)}.delattr("cell_contents")?;']
        if isinstance(target, ast.Name) and target.id in self.slots:
            return [f"{pad}let _ = {lower(target)};", f"{pad}slot_{name_of(target.id)} = None;"]
        if isinstance(target, ast.Attribute):
            return [f"{pad}({lower(target.value)}).delattr({rust_string(target.attr)})?;"]
        if isinstance(target, ast.Subscript):
            return [f"{pad}({lower(target.value)}).del_item({lower(target.slice)})?;"]
        if isinstance(target, (ast.Tuple, ast.List)):
            return [line for item in target.elts for line in self.delete_target(item, bound, pad)]
        raise Unsupported("deletion target")

    def context_block(self, node, bound, level, inside_loop, flow, owns_loop, loop_else):
        if len(node.items) > 1:
            inner_context = ast.With(items=node.items[1:], body=node.body)
            node = ast.With(items=node.items[:1], body=[inner_context])
        item = node.items[0]
        manager = self.expression(item.context_expr, bound)
        inner = bound.copy()
        pad = "    " * level
        argument = "entered_context" if item.optional_vars is not None else "_entered_context"
        binding = self.bind(item.optional_vars, argument, inner, pad + "    ") if item.optional_vars is not None else []
        body = self.protected_body(node.body, inner, level + 1, inside_loop)
        code = [f"{pad}let outcome = with_context({manager}, |{argument}| -> PyResult<StatementFlow<{self.lifetime}>> {{",
                *binding, *body, f"{pad}}})?.unwrap_or(StatementFlow::Next);"]
        code.extend(self.resume_flow("outcome", level, inside_loop, flow, owns_loop, loop_else))
        return code

    def protected_body(self, statements, bound, level, inside_loop):
        body, terminated = self.block(statements, bound, level, inside_loop, flow=True, owns_loop=False)
        if not terminated:
            body.append("    " * level + "Ok(StatementFlow::Next)")
        return body

    def resume_flow(self, expression, level, inside_loop, flow, owns_loop, loop_else):
        pad = "    " * level
        returned = "StatementFlow::Return(value)" if flow else "value"
        code = [f"{pad}match {expression} {{", f"{pad}    StatementFlow::Next => (),",
                f"{pad}    StatementFlow::Return(value) => return Ok({returned}),"]
        for control in ("Break", "Continue"):
            if not inside_loop:
                action = f'return Err(PyRuntimeError::new_err("generated {control.lower()} outside its loop"))'
            elif owns_loop:
                action = "break false" if loop_else and control == "Break" else control.lower()
            else:
                action = f"return Ok(StatementFlow::{control})"
            code.append(f"{pad}    StatementFlow::{control} => {action},")
        return [*code, f"{pad}}}"]

    def try_block(self, node, bound, level, inside_loop, flow, owns_loop, loop_else):
        pad = "    " * level
        guarded = self.protected_body(node.body, bound.copy(), level + 1, inside_loop)
        code = [f"{pad}let outcome = (|| -> PyResult<StatementFlow<{self.lifetime}>> {{", *guarded, f"{pad}}})();"]
        if node.handlers or node.orelse:
            code.append(f"{pad}let outcome = match outcome {{")
            if node.orelse:
                body = self.protected_body(node.orelse, bound.copy(), level + 2, inside_loop)
                code.extend((f"{pad}    Ok(StatementFlow::Next) => (|| -> PyResult<StatementFlow<{self.lifetime}>> {{",
                             *body, f"{pad}    }})(),"))
            if node.handlers:
                code.extend(self.try_handlers(node.handlers, bound, level + 1, inside_loop))
            code.extend((f"{pad}    other => other,", f"{pad}}};"))
        if node.finalbody:
            finalize = self.protected_body(node.finalbody, bound.copy(), level + 1, inside_loop)
            code.extend((f"{pad}let outcome = finish_try(py, outcome, || -> PyResult<StatementFlow<{self.lifetime}>> {{",
                         *finalize, f"{pad}}});"))
        code.extend(self.resume_flow("outcome?", level, inside_loop, flow, owns_loop, loop_else))
        return code

    def try_handlers(self, handlers, bound, level, inside_loop):
        pad = "    " * level
        code = [f"{pad}Err(error) => with_exception_context(py, error, |error| {{"]
        branch_pad = pad + "    "
        for handler in handlers:
            if handler.type is not None:
                type_expression = self.expression(handler.type, bound)
                code.append(f"{branch_pad}if exception_matches(error, &({type_expression}))? {{")
            else:
                code.append(f"{branch_pad}{{")
            if handler.name:
                target = name_of(handler.name)
                if handler.name in self.globals:
                    key = rust_string(handler.name)
                    code.append(f"{branch_pad}    globals.set_item({key}, error.value(py))?;")
                    clear = f"clear_global(globals, {key})?;"
                elif handler.name in self.cells | self.nonlocals:
                    code.append(f'{branch_pad}    {target}.setattr("cell_contents", error.value(py))?;')
                    clear = f'clear_cell(&{target})?;'
                else:
                    code.append(f"{branch_pad}    slot_{target} = Some(error.value(py).clone().into_any());")
                    clear = f"slot_{target} = None;"
                body = self.protected_body(handler.body, bound.copy(), level + 3, inside_loop)
                code.extend((f"{branch_pad}    let handled = (|| -> PyResult<StatementFlow<{self.lifetime}>> {{", *body,
                             f"{branch_pad}    }})();", f"{branch_pad}    {clear}", f"{branch_pad}    return handled;"))
            else:
                body = self.protected_body(handler.body, bound.copy(), level + 3, inside_loop)
                code.extend((f"{branch_pad}    return (|| -> PyResult<StatementFlow<{self.lifetime}>> {{", *body, f"{branch_pad}    }})();"))
            code.append(f"{branch_pad}}}")
        if handlers[-1].type is not None:
            code.append(f"{branch_pad}Err(error.clone_ref(py))")
        code.append(f"{pad}}}),")
        return code


SUPPORT = """#![allow(dead_code, non_snake_case, unused_imports, unused_mut, unused_variables, unused_parens)]
use std::ffi::CStr;
use pyo3::basic::CompareOp;
use pyo3::exceptions::{PyAssertionError, PyAttributeError, PyBaseException, PyNameError, PyRuntimeError, PyStopIteration, PyTypeError,
    PyUnboundLocalError, PyValueError};
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::{PyTypeInfo, types::{PyAny, PyBool, PyBytes, PyCFunction, PyDict, PyFloat, PyFrozenSet, PyIterator, PyList, PySet,
    PyString, PySuper, PyTuple, PyType}};

fn boolean(py: Python<'_>, value: bool) -> Bound<'_, PyAny> {
    PyBool::new(py, value).to_owned().into_any()
}
fn assertions_enabled() -> bool {
    // The supported CPython process sets this flag at interpreter startup.
    unsafe { pyo3::ffi::Py_OptimizeFlag == 0 }
}
fn docstrings_enabled() -> bool {
    // Compiled functions use the same CPython optimization setting as their caller.
    unsafe { pyo3::ffi::Py_OptimizeFlag < 2 }
}
fn lookup<'py>(
    globals: &Bound<'py, PyDict>, builtins: &Bound<'py, PyDict>, name: &str,
) -> PyResult<Bound<'py, PyAny>> {
    if let Some(value) = globals.get_item(name)? {
        return Ok(value);
    }
    builtins.get_item(name)?.ok_or_else(|| PyNameError::new_err(format!("name '{name}' is not defined")))
}
fn from_import<'py>(
    globals: &Bound<'py, PyDict>, statement: &CStr, locals: &[(&str, &Bound<'py, PyAny>)],
    code: &PyOnceLock<Py<PyAny>>,
) -> PyResult<Bound<'py, PyDict>> {
    let py = globals.py();
    let scope = PyDict::new(py);
    for (name, value) in locals {
        scope.set_item(name, *value)?;
    }
    // Compile the one generated import statement once. Execution still uses
    // the caller's globals, locals, relative imports, and import-hook policy.
    let code = code.get_or_try_init(py, || {
        // Both NUL-terminated strings remain alive across the compiler call.
        // CPython returns an owned code object or sets an exception.
        unsafe { Bound::from_owned_ptr_or_err(py, pyo3::ffi::Py_CompileString(
            statement.as_ptr(), c"<generated rules import>".as_ptr(), pyo3::ffi::Py_file_input,
        )) }.map(Bound::unbind)
    })?;
    // The compiled code and both scope mappings are alive throughout eval.
    // Its return is an owned Python reference and is discarded.
    unsafe { Bound::from_owned_ptr_or_err(py, pyo3::ffi::PyEval_EvalCode(
        code.as_ptr(), globals.as_ptr(), scope.as_ptr(),
    )) }?;
    Ok(scope)
}
fn lookup_local<'py>(scope: &Bound<'py, PyDict>, name: &str) -> PyResult<Bound<'py, PyAny>> {
    scope.get_item(name)?.ok_or_else(|| PyUnboundLocalError::new_err(name.to_owned()))
}
fn delete_global(globals: &Bound<'_, PyDict>, name: &str) -> PyResult<()> {
    globals.del_item(name).map_err(|error| {
        if error.is_instance_of::<pyo3::exceptions::PyKeyError>(globals.py()) {
            PyNameError::new_err(format!("name '{name}' is not defined"))
        } else {
            error
        }
    })
}
fn clear_global(globals: &Bound<'_, PyDict>, name: &str) -> PyResult<()> {
    match globals.del_item(name) {
        Err(error) if error.is_instance_of::<pyo3::exceptions::PyKeyError>(globals.py()) => Ok(()),
        result => result,
    }
}
fn update_frame_local(
    locals: &Bound<'_, PyDict>, name: &str, value: Option<Bound<'_, PyAny>>,
) -> PyResult<()> {
    match value {
        Some(value) => locals.set_item(name, value),
        None => clear_global(locals, name),
    }
}
fn read_local_slot<'py>(slot: &Option<Bound<'py, PyAny>>, name: &str) -> PyResult<Bound<'py, PyAny>> {
    slot.as_ref().cloned().ok_or_else(|| PyUnboundLocalError::new_err(format!(
        "cannot access local variable '{name}' where it is not associated with a value"
    )))
}
fn read_free_slot<'py>(slot: &Option<Bound<'py, PyAny>>, name: &str) -> PyResult<Bound<'py, PyAny>> {
    slot.as_ref().cloned().ok_or_else(|| PyNameError::new_err(format!(
        "cannot access free variable '{name}' where it is not associated with a value in enclosing scope"
    )))
}
fn read_captured_cell<'py>(cell: &Bound<'py, PyAny>, name: &str) -> PyResult<Bound<'py, PyAny>> {
    match cell.getattr("cell_contents") {
        Err(error) if error.is_instance_of::<PyValueError>(cell.py()) => read_free_slot(&None, name),
        result => result,
    }
}
fn optional_cell<'py>(cell: &Bound<'py, PyAny>) -> PyResult<Option<Bound<'py, PyAny>>> {
    match cell.getattr("cell_contents") {
        Ok(value) => Ok(Some(value)),
        Err(error) if error.is_instance_of::<PyValueError>(cell.py()) => Ok(None),
        Err(error) => Err(error),
    }
}
fn read_own_cell<'py>(cell: &Bound<'py, PyAny>, name: &str) -> PyResult<Bound<'py, PyAny>> {
    read_local_slot(&optional_cell(cell)?, name)
}
fn clear_cell(cell: &Bound<'_, PyAny>) -> PyResult<()> {
    if optional_cell(cell)?.is_some() {
        cell.delattr("cell_contents")?;
    }
    Ok(())
}
fn create_cell<'py>(py: Python<'py>, value: Option<Bound<'py, PyAny>>) -> PyResult<Bound<'py, PyAny>> {
    static CELL_TYPE: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let cls = CELL_TYPE.get_or_try_init(py, || py.import("types")?.getattr("CellType").map(Bound::unbind))?.bind(py);
    match value {
        Some(value) => cls.call1((value,)),
        None => cls.call0(),
    }
}
fn bind_generated_callable<'py>(
    py: Python<'py>, frame: &Bound<'py, PyDict>, declaration: &CStr,
) -> PyResult<Bound<'py, PyAny>> {
    // Only the Python calling convention is declared here. The callable body
    // and its actual globals and cells are carried by the Rust callback.
    py.run(declaration, Some(frame), None)?;
    lookup_local(frame, "build")
}
fn context_event(event: Bound<'_, PyAny>) -> PyResult<Bound<'_, PyAny>> {
    let tuple = event.cast_exact::<PyTuple>()?;
    let value = tuple.get_item(1)?;
    if tuple.get_item(0)?.is_truthy()? { Ok(value) } else { Err(PyErr::from_value(value)) }
}
fn async_loop_iterator(value: Bound<'_, PyAny>) -> PyResult<Bound<'_, PyAny>> {
    unsafe extern "C" {
        fn PyObject_GetAIter(value: *mut pyo3::ffi::PyObject) -> *mut pyo3::ffi::PyObject;
    }
    // The value and Python attachment remain alive across the CPython API call.
    unsafe { Bound::from_owned_ptr_or_err(value.py(), PyObject_GetAIter(value.as_ptr())) }
}
fn async_loop_next<'py>(iterator: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    static STEP: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let py = iterator.py();
    let next = STEP.get_or_try_init(py, || {
        let scope = PyDict::new(py);
        // Use Python's async-for protocol on an adapter that returns the already
        // acquired iterator. This preserves special lookup and stop handling.
        py.run(c"class Once:\n    def __init__(self, iterator): self.iterator = iterator\n    def __aiter__(self): return self.iterator\n\nasync def step(iterator):\n    async for value in Once(iterator):\n        return True, value\n    return False, None\n", Some(&scope), None)?;
        lookup_local(&scope, "step").map(Bound::unbind)
    })?;
    next.bind(py).call1((iterator,))
}
fn suspension_context<'py>(manager: Bound<'py, PyAny>, asynchronous: bool) -> PyResult<Bound<'py, PyAny>> {
    static WITH: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    static ASYNC_WITH: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let py = manager.py();
    let cache = if asynchronous { &ASYNC_WITH } else { &WITH };
    let shim = cache.get_or_try_init(py, || {
        let scope = PyDict::new(py);
        scope.set_item("BaseException", py.get_type::<PyBaseException>())?;
        // CPython performs special method lookup and exception suppression.
        // Rust owns the paused body and decides when the guard advances.
        let source = if asynchronous {
            c"async def stage(manager):\n    try:\n        async with manager as value:\n            yield (True, value)\n    except BaseException as error:\n        yield (False, error)\n"
        } else {
            c"def stage(manager):\n    try:\n        with manager as value:\n            yield (True, value)\n    except BaseException as error:\n        yield (False, error)\n"
        };
        py.run(source, Some(&scope), None)?;
        lookup_local(&scope, "stage").map(Bound::unbind)
    })?;
    shim.bind(py).call1((manager,))
}
fn context_suspend_exit<'py>(
    guard: Bound<'py, PyAny>, failure: Option<Bound<'py, PyAny>>, asynchronous: bool,
) -> PyResult<Bound<'py, PyAny>> {
    static SETTLE: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let py = guard.py();
    let step = match (asynchronous, failure) {
        (false, None) => guard.call_method1("send", (py.None(),)),
        (false, Some(error)) => guard.call_method1("throw", (error,)),
        (true, None) => guard.call_method1("asend", (py.None(),)),
        (true, Some(error)) => guard.call_method1("athrow", (error,)),
    };
    if asynchronous {
        let settle = SETTLE.get_or_try_init(py, || {
            let scope = PyDict::new(py);
            py.run(c"async def settle(step):\n    try:\n        return await step\n    except StopAsyncIteration:\n        return True, None\n",
                   Some(&scope), None)?;
            lookup_local(&scope, "settle").map(Bound::unbind)
        })?;
        return settle.bind(py).call1((step?,));
    }
    match step {
        Ok(event) => context_event(event),
        Err(error) if error.is_instance_of::<PyStopIteration>(py) => Ok(py.None().into_bound(py)),
        Err(error) => Err(error),
    }
}
fn with_context<'py, T>(
    manager: Bound<'py, PyAny>, body: impl FnOnce(Bound<'py, PyAny>) -> PyResult<T>,
) -> PyResult<Option<T>> {
    static WITH: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let py = manager.py();
    let shim = WITH.get_or_try_init(py, || {
        let scope = PyDict::new(py);
        scope.set_item("BaseException", py.get_type::<PyBaseException>())?;
        // CPython performs special method lookup and decides whether __exit__
        // suppresses the exception. Only the paused body is executed in Rust.
        py.run(c"def stage(manager):\\n    try:\\n        with manager as value:\\n            yield (True, value)\\n    except BaseException as error:\\n        yield (False, error)\\n", Some(&scope), None)?;
        Ok::<_, PyErr>(lookup_local(&scope, "stage")?.unbind())
    })?;
    let guard = shim.bind(py).call1((manager,))?;
    let entered = context_event(guard.call_method0("__next__")?)?;
    let (closed, returned) = match body(entered) {
        Ok(value) => (guard.call_method1("send", (py.None(),)), Some(value)),
        Err(error) => (guard.call_method1("throw", (error.value(py),)), None),
    };
    match closed {
        Err(error) if error.is_instance_of::<PyStopIteration>(py) => Ok(returned),
        Err(error) => Err(error),
        Ok(event) => context_event(event).map(|_| returned),
    }
}
fn cannot_iterate(value: &Bound<'_, PyAny>) -> bool {
    // The borrowed object and its class stay alive during both slot checks.
    unsafe {
        (*pyo3::ffi::Py_TYPE(value.as_ptr())).tp_iter.is_none()
            && pyo3::ffi::PySequence_Check(value.as_ptr()) == 0
    }
}
fn call_expanded<'py>(
    target: &Bound<'py, PyAny>, arguments: Bound<'py, PyAny>, keywords: Option<Bound<'py, PyDict>>,
    mapping: Option<Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    static SHIMS: PyOnceLock<Py<PyDict>> = PyOnceLock::new();
    let py = target.py();
    let shims = SHIMS.get_or_try_init(py, || {
        let scope = PyDict::new(py);
        // Let CALL_FUNCTION_EX validate expanded operands and format errors
        // against the real callable. The Rust caller sequences the operands.
        py.run(c"def positional(target, arguments):\\n    return target(*arguments)\\ndef keyword(target, arguments, keywords):\\n    return target(*arguments, **keywords)\\ndef with_mapping(target, arguments, keywords, mapping):\\n    return target(*arguments, **keywords, **mapping)\\n", Some(&scope), None)?;
        Ok::<_, PyErr>(scope.unbind())
    })?.bind(py);
    match (keywords, mapping) {
        (None, None) => lookup_local(shims, "positional")?.call1((target, arguments)),
        (Some(explicit), None) => lookup_local(shims, "keyword")?.call1((target, arguments, explicit)),
        (Some(explicit), Some(rest)) => lookup_local(shims, "with_mapping")?.call1((target, arguments, explicit, rest)),
        (None, Some(rest)) => lookup_local(shims, "keyword")?.call1((target, arguments, rest)),
    }
}
fn call_keyword_operands<'py>(
    target: &Bound<'py, PyAny>, positions: Bound<'py, PyAny>, operands: Bound<'py, PyAny>,
    declaration: &CStr, cached: &PyOnceLock<Py<PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = target.py();
    let invoke = cached.get_or_try_init(py, || {
        let frame = PyDict::new(py);
        py.run(declaration, Some(&frame), None)?;
        lookup_local(&frame, "invoke").map(Bound::unbind)
    })?.bind(py);
    invoke.call1((target, positions, operands))
}
fn extend_display<'py>(list: &Bound<'py, PyList>, value: Bound<'py, PyAny>) -> PyResult<()> {
    match list.call_method1("extend", (&value,)) {
        Ok(_) => Ok(()),
        Err(error) if error.is_instance_of::<PyTypeError>(value.py()) && cannot_iterate(&value) => {
            let kind = value.get_type().name()?;
            Err(PyTypeError::new_err(format!("Value after * must be an iterable, not {}", kind)))
        }
        Err(error) => Err(error),
    }
}
fn merge_display<'py>(result: &Bound<'py, PyDict>, value: Bound<'py, PyAny>) -> PyResult<()> {
    // Both operands stay alive, and context is the normal Python mapping protocol.
    let status = unsafe { pyo3::ffi::PyDict_Merge(result.as_ptr(), value.as_ptr(), 1) };
    if status == 0 {
        return Ok(());
    }
    let error = PyErr::fetch(value.py());
    if error.is_instance_of::<PyAttributeError>(value.py()) {
        let kind = value.get_type().name()?;
        Err(PyTypeError::new_err(format!("'{}' object is not a mapping", kind)))
    } else {
        Err(error)
    }
}
fn inplace_binary<'py>(
    left: Bound<'py, PyAny>, right: Bound<'py, PyAny>, operation: &str,
) -> PyResult<Bound<'py, PyAny>> {
    use pyo3::ffi::*;
    if operation == "pow" {
        let py = left.py();
        // The two operands and the None modulus remain attached through the call.
        return unsafe {
            Bound::from_owned_ptr_or_err(py, PyNumber_InPlacePower(left.as_ptr(), right.as_ptr(), Py_None()))
        };
    }
    let apply: unsafe extern "C" fn(*mut PyObject, *mut PyObject) -> *mut PyObject = match operation {
        "add" => PyNumber_InPlaceAdd,
        "sub" => PyNumber_InPlaceSubtract,
        "mul" => PyNumber_InPlaceMultiply,
        "div" => PyNumber_InPlaceTrueDivide,
        "floor_div" => PyNumber_InPlaceFloorDivide,
        "rem" => PyNumber_InPlaceRemainder,
        "bitand" => PyNumber_InPlaceAnd,
        "bitor" => PyNumber_InPlaceOr,
        "bitxor" => PyNumber_InPlaceXor,
        "lshift" => PyNumber_InPlaceLshift,
        "rshift" => PyNumber_InPlaceRshift,
        "matmul" => PyNumber_InPlaceMatrixMultiply,
        _ => return Err(PyTypeError::new_err("unsupported generated in-place operation")),
    };
    // The Python operands remain alive. Each numeric slot returns an owned
    // reference or sets the current exception.
    unsafe { Bound::from_owned_ptr_or_err(left.py(), apply(left.as_ptr(), right.as_ptr())) }
}
fn slice_object<'py>(
    start: Bound<'py, PyAny>, stop: Bound<'py, PyAny>, step: Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    // CPython borrows these operands and returns an owned slice object.
    unsafe { Bound::from_owned_ptr_or_err(
        start.py(), pyo3::ffi::PySlice_New(start.as_ptr(), stop.as_ptr(), step.as_ptr()),
    ) }
}
fn unpack_iterator<'py>(value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyIterator>> {
    match value.try_iter() {
        Ok(iterator) => Ok(iterator),
        Err(error) => {
            if cannot_iterate(value) && error.is_instance_of::<PyTypeError>(value.py()) {
                let kind = value.get_type().name()?;
                Err(PyTypeError::new_err(format!("cannot unpack non-iterable {} object", kind)))
            } else {
                Err(error)
            }
        }
    }
}
fn unpack_fixed<'py>(value: Bound<'py, PyAny>, count: usize) -> PyResult<Vec<Bound<'py, PyAny>>> {
    let mut iterator = unpack_iterator(&value)?;
    let mut values = Vec::with_capacity(count);
    for index in 0..count {
        let item = iterator.next().ok_or_else(|| PyValueError::new_err(format!(
            "not enough values to unpack (expected {count}, got {index})",
        )))??;
        values.push(item);
    }
    if let Some(item) = iterator.next() {
        item?;
        return Err(PyValueError::new_err(format!("too many values to unpack (expected {count})")));
    }
    Ok(values)
}
fn unpack_extended<'py>(value: Bound<'py, PyAny>, before: usize, after: usize) -> PyResult<Vec<Bound<'py, PyAny>>> {
    let minimum = before + after;
    let short = |seen| PyValueError::new_err(format!(
        "not enough values to unpack (expected at least {minimum}, got {seen})",
    ));
    let mut iterator = unpack_iterator(&value)?;
    let mut values = Vec::with_capacity(minimum + 1);
    for index in 0..before {
        values.push(iterator.next().ok_or_else(|| short(index))??);
    }
    let rest = value.py().get_type::<PyList>().call1((iterator,))?.cast_into::<PyList>()?;
    let tail_start = rest.len().checked_sub(after).ok_or_else(|| short(before + rest.len()))?;
    let tail: PyResult<Vec<_>> = (tail_start..rest.len()).map(|index| rest.get_item(index)).collect();
    rest.del_slice(tail_start, rest.len())?;
    values.push(rest.into_any());
    values.extend(tail?);
    Ok(values)
}
fn require_generator_builtin(target: &Bound<'_, PyAny>, name: &str) -> PyResult<()> {
    let py = target.py();
    let matches = match name {
        "list" => target.is(&PyList::type_object(py)),
        "tuple" => target.is(&PyTuple::type_object(py)),
        "dict" => target.is(&PyDict::type_object(py)),
        "set" => target.is(&PySet::type_object(py)),
        "frozenset" => target.is(&PyFrozenSet::type_object(py)),
        "all" | "any" | "next" | "sum" | "sorted" | "min" | "max" => target.is_exact_instance_of::<PyCFunction>()
            && target.getattr("__name__")?.extract::<&str>()? == name
            && target.getattr("__module__")?.extract::<&str>()? == "builtins",
        _ => false,
    };
    if matches { Ok(()) } else {
        Err(PyTypeError::new_err(format!("generated iterator requires the standard {name} builtin")))
    }
}
fn standard_frame_builtin(target: &Bound<'_, PyAny>, name: &str) -> PyResult<bool> {
    Ok(target.is_exact_instance_of::<PyCFunction>()
        && target.getattr("__name__")?.extract::<&str>()? == name
        && target.getattr("__module__")?.extract::<&str>()? == "builtins")
}
fn generator_step<T>(py: Python<'_>, evaluate: impl FnOnce() -> PyResult<T>) -> PyResult<T> {
    evaluate().map_err(|error| {
        if error.is_instance_of::<PyStopIteration>(py) {
            let wrapped = PyRuntimeError::new_err("generator raised StopIteration");
            // SetContext receives its own owned reference to the caught error.
            unsafe { pyo3::ffi::PyException_SetContext(wrapped.value(py).as_ptr(), error.value(py).clone().into_ptr()) };
            wrapped.set_cause(py, Some(error));
            wrapped
        } else {
            error
        }
    })
}
type GeneratorStep = Box<dyn for<'a> FnMut(Python<'a>) -> PyResult<Option<Py<PyAny>>> + Send + Sync>;

#[pyclass]
struct EmittedGenerator {
    step: Option<GeneratorStep>,
}

#[pymethods]
impl EmittedGenerator {
    fn __iter__(this: PyRef<'_, Self>) -> PyRef<'_, Self> {
        this
    }

    fn __next__(&mut self, py: Python<'_>) -> PyResult<Option<Py<PyAny>>> {
        let value = match self.step.as_mut() {
            Some(step) => step(py),
            None => return Ok(None),
        };
        if !matches!(&value, Ok(Some(_))) {
            self.step = None;
        }
        value
    }
}

fn emitted_generator(
    py: Python<'_>, step: impl for<'a> FnMut(Python<'a>) -> PyResult<Option<Py<PyAny>>> + Send + Sync + 'static,
) -> PyResult<Bound<'_, EmittedGenerator>> {
    // The verified consuming builtins exhaust or discard the generator during
    // this call. Its owned Python references survive each resumed Rust step.
    Bound::new(py, EmittedGenerator { step: Some(Box::new(step)) })
}
fn python_generator<'py>(source: Bound<'py, PyAny>, qualname: &str) -> PyResult<Bound<'py, PyAny>> {
    static FACTORY: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let py = source.py();
    let factory = FACTORY.get_or_try_init(py, || {
        let globals = PyDict::new(py);
        // Python owns the public generator protocol. The cursor, filters,
        // payload and captured live cells belong to the generated Rust.
        py.run(c"def expose(source):\n    for item in source:\n        yield item\n", Some(&globals), None)?;
        lookup_local(&globals, "expose").map(Bound::unbind)
    })?.bind(py);
    let generator = factory.call1((source,))?;
    generator.setattr("__name__", "<genexpr>")?;
    generator.setattr("__qualname__", qualname)?;
    Ok(generator)
}

type SuspensionOutcome = PyResult<Option<(u8, Py<PyAny>)>>;
type SuspensionResult = PyResult<(u8, Py<PyAny>, Option<Py<PyAny>>)>;
type SuspensionStep = Box<dyn for<'a> FnMut(Python<'a>, Py<PyAny>, Option<PyErr>) -> SuspensionResult + Send + Sync>;

#[pyclass]
struct SuspensionCursor {
    step: Option<SuspensionStep>,
}

#[pymethods]
impl SuspensionCursor {
    fn resume(&mut self, py: Python<'_>, value: Py<PyAny>) -> SuspensionResult {
        self.advance(py, value, None)
    }

    fn fail(&mut self, py: Python<'_>, error: Bound<'_, PyAny>) -> SuspensionResult {
        self.advance(py, py.None(), Some(PyErr::from_value(error)))
    }
}

impl SuspensionCursor {
    fn advance(&mut self, py: Python<'_>, value: Py<PyAny>, raised: Option<PyErr>) -> SuspensionResult {
        let step = self.step.as_mut().ok_or_else(|| PyRuntimeError::new_err("continuation is already complete"))?;
        let outcome = step(py, value, raised);
        if !matches!(&outcome, Ok((0 | 2 | 3, _, _))) {
            self.step = None;
        }
        outcome
    }
}

fn suspension_cursor(
    py: Python<'_>,
    step: impl for<'a> FnMut(Python<'a>, Py<PyAny>, Option<PyErr>) -> SuspensionResult + Send + Sync + 'static,
) -> PyResult<Bound<'_, SuspensionCursor>> {
    Bound::new(py, SuspensionCursor { step: Some(Box::new(step)) })
}

fn python_coroutine<'py>(cursor: Bound<'py, SuspensionCursor>, name: &str) -> PyResult<Bound<'py, PyAny>> {
    static FACTORY: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let py = cursor.py();
    let factory = FACTORY.get_or_try_init(py, || {
        let frame = PyDict::new(py);
        // Provide Python's transport for arbitrary awaitables while Rust
        // selects the await operands, continuation and returned value.
        py.run(c"async def await_active(item, active):\n    if active is None:\n        return await item\n    fields = (BaseException.__traceback__, BaseException.__context__, BaseException.__cause__, BaseException.__suppress_context__)\n    saved = [field.__get__(active) for field in fields]\n    try:\n        raise active\n    except BaseException:\n        for field, value in zip(fields, saved):\n            field.__set__(active, value)\n        return await item\n\nasync def expose(cursor):\n    mode, item, active = cursor.resume(None)\n    while mode != 1:\n        try:\n            received = await await_active(item, active)\n        except BaseException as failure:\n            mode, item, active = cursor.fail(failure)\n        else:\n            mode, item, active = cursor.resume(received)\n    return item\n",
               Some(&frame), None)?;
        lookup_local(&frame, "expose").map(Bound::unbind)
    })?.bind(py);
    let coroutine = factory.call1((cursor,))?;
    coroutine.setattr("__qualname__", name)?;
    coroutine.setattr("__name__", name.rsplit('.').next().unwrap_or(name))?;
    Ok(coroutine)
}
fn python_async_generator<'py>(cursor: Bound<'py, SuspensionCursor>, name: &str) -> PyResult<Bound<'py, PyAny>> {
    static FACTORY: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let py = cursor.py();
    let factory = FACTORY.get_or_try_init(py, || {
        let frame = PyDict::new(py);
        py.run(c"async def expose(cursor):\n    mode, item, active = cursor.resume(None)\n    while mode != 1:\n        if active is None:\n            try:\n                if mode == 3:\n                    sent = yield item\n                else:\n                    sent = await item\n            except BaseException as failure:\n                mode, item, active = cursor.fail(failure)\n            else:\n                mode, item, active = cursor.resume(sent)\n        else:\n            fields = (BaseException.__traceback__, BaseException.__context__, BaseException.__cause__, BaseException.__suppress_context__)\n            saved = [field.__get__(active) for field in fields]\n            try:\n                raise active\n            except BaseException:\n                for field, value in zip(fields, saved):\n                    field.__set__(active, value)\n                try:\n                    if mode == 3:\n                        sent = yield item\n                    else:\n                        sent = await item\n                except BaseException as failure:\n                    mode, item, active = cursor.fail(failure)\n                else:\n                    mode, item, active = cursor.resume(sent)\n",
               Some(&frame), None)?;
        lookup_local(&frame, "expose").map(Bound::unbind)
    })?.bind(py);
    let generator = factory.call1((cursor,))?;
    generator.setattr("__qualname__", name)?;
    generator.setattr("__name__", name.rsplit('.').next().unwrap_or(name))?;
    Ok(generator)
}
fn python_generator_function<'py>(cursor: Bound<'py, SuspensionCursor>, name: &str) -> PyResult<Bound<'py, PyAny>> {
    static FACTORY: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let py = cursor.py();
    let factory = FACTORY.get_or_try_init(py, || {
        let frame = PyDict::new(py);
        py.run(c"def transfer(mode, item):\n    if mode == 2:\n        return (yield from item)\n    return (yield item)\n\ndef transfer_active(mode, item, active):\n    if active is None:\n        return (yield from transfer(mode, item))\n    fields = (BaseException.__traceback__, BaseException.__context__, BaseException.__cause__, BaseException.__suppress_context__)\n    saved = [field.__get__(active) for field in fields]\n    try:\n        raise active\n    except BaseException:\n        for field, value in zip(fields, saved):\n            field.__set__(active, value)\n        return (yield from transfer(mode, item))\n\ndef expose(cursor):\n    mode, item, active = cursor.resume(None)\n    while mode != 1:\n        try:\n            sent = yield from transfer_active(mode, item, active)\n        except BaseException as failure:\n            mode, item, active = cursor.fail(failure)\n        else:\n            mode, item, active = cursor.resume(sent)\n    return item\n", Some(&frame), None)?;
        lookup_local(&frame, "expose").map(Bound::unbind)
    })?.bind(py);
    let generator = factory.call1((cursor,))?;
    generator.setattr("__qualname__", name)?;
    generator.setattr("__name__", name.rsplit('.').next().unwrap_or(name))?;
    Ok(generator)
}
fn exception_matches(error: &PyErr, caught: &Bound<'_, PyAny>) -> PyResult<bool> {
    fn valid(candidate: &Bound<'_, PyAny>) -> PyResult<bool> {
        Ok(candidate.cast::<PyType>().ok().map(|kind| kind.is_subclass_of::<PyBaseException>()).transpose()?.unwrap_or(false))
    }
    let py = caught.py();
    if let Ok(sequence) = caught.cast::<PyTuple>() {
        for candidate in sequence.iter() {
            if !valid(&candidate)? {
                return Err(PyTypeError::new_err("catching classes that do not inherit from BaseException is not allowed"));
            }
        }
    } else if !valid(caught)? {
        return Err(PyTypeError::new_err("catching classes that do not inherit from BaseException is not allowed"));
    }
    Ok(error.matches(py, caught)?)
}
fn explicit_cause<'py>(error: Bound<'py, PyAny>, cause: Bound<'py, PyAny>) -> PyResult<PyErr> {
    let py = error.py();
    let error = PyErr::from_value(error);
    if cause.is_none() {
        error.set_cause(py, None);
    } else if cause.is_instance_of::<PyBaseException>()
        || cause.cast::<PyType>().is_ok_and(|kind| kind.is_subclass_of::<PyBaseException>().unwrap_or(false))
    {
        error.set_cause(py, Some(PyErr::from_value(cause)));
    } else {
        return Err(PyTypeError::new_err("exception causes must derive from BaseException"));
    }
    Ok(error)
}
struct HandledException(
    *mut pyo3::ffi::PyObject,
    *mut pyo3::ffi::PyObject,
    *mut pyo3::ffi::PyObject,
);

impl Drop for HandledException {
    fn drop(&mut self) {
        // SetExcInfo takes ownership of the references acquired by GetExcInfo.
        unsafe { pyo3::ffi::PyErr_SetExcInfo(self.0, self.1, self.2) };
    }
}

fn with_exception_context<T>(py: Python<'_>, original: PyErr, run: impl FnOnce(&PyErr) -> PyResult<T>) -> PyResult<T> {
    let original_value = original.value(py);
    let null = std::ptr::null_mut();
    let mut previous = HandledException(null, null, null);
    // CPython 3.11 and newer derive the type and traceback from the exception.
    // Save its owned references and restore them even if the callback unwinds.
    unsafe {
        pyo3::ffi::PyErr_GetExcInfo(&mut previous.0, &mut previous.1, &mut previous.2);
        pyo3::ffi::PyErr_SetExcInfo(null, original_value.clone().into_ptr(), null);
    }
    let result = run(&original);
    drop(previous);
    result.map_err(|error| {
        if !error.value(py).is(original_value) {
            // The new error may already carry a context from a Python callback.
            let error_value = error.value(py);
            if let None = unsafe { Bound::from_owned_ptr_or_opt(py, pyo3::ffi::PyException_GetContext(error_value.as_ptr())) } {
                let mut prior = original_value.clone().into_any();
                let mut seen = std::collections::HashSet::new();
                while prior.as_ptr() != error_value.as_ptr() && seen.insert(prior.as_ptr()) {
                    if let Some(context) = unsafe { Bound::from_owned_ptr_or_opt(
                        py, pyo3::ffi::PyException_GetContext(prior.as_ptr()),
                    ) } {
                        prior = context;
                    } else {
                        unsafe { pyo3::ffi::PyException_SetContext(error_value.as_ptr(), original_value.clone().into_ptr()) };
                        break;
                    }
                }
            }
        }
        error
    })
}
enum StatementFlow<'py> {
    Next,
    Return(Bound<'py, PyAny>),
    Break,
    Continue,
}

fn finish_try<'py>(
    py: Python<'py>, outcome: PyResult<StatementFlow<'py>>,
    finalize: impl FnOnce() -> PyResult<StatementFlow<'py>>,
) -> PyResult<StatementFlow<'py>> {
    match outcome {
        Ok(pending) => match finalize()? {
            StatementFlow::Next => Ok(pending),
            replacement => Ok(replacement),
        },
        Err(error) => with_exception_context(py, error, |active| match finalize()? {
            StatementFlow::Next => Err(active.clone_ref(py)),
            replacement => Ok(replacement),
        }),
    }
}

fn reraise_active_exception(py: Python<'_>) -> PyErr {
    let mut kind = std::ptr::null_mut();
    let mut value = std::ptr::null_mut();
    let mut traceback = std::ptr::null_mut();
    // CPython supplies owned references to the handled exception and its metadata.
    let value = unsafe {
        pyo3::ffi::PyErr_GetExcInfo(&mut kind, &mut value, &mut traceback);
        drop(Bound::from_owned_ptr_or_opt(py, kind));
        drop(Bound::from_owned_ptr_or_opt(py, traceback));
        Bound::from_owned_ptr_or_opt(py, value)
    };
    match value {
        Some(value) if !value.is_none() => PyErr::from_value(value),
        _ => PyRuntimeError::new_err("No active exception to reraise"),
    }
}
fn format_object<'py>(
    value: Bound<'py, PyAny>, specification: Bound<'py, PyAny>, conversion: i32,
) -> PyResult<Bound<'py, PyAny>> {
    let py = value.py();
    let converted = match conversion {
        -1 => value,
        115 => value.str()?.into_any(),
        114 => value.repr()?.into_any(),
        // CPython returns an owned reference or sets the current exception.
        97 => unsafe { Bound::from_owned_ptr_or_err(py, pyo3::ffi::PyObject_ASCII(value.as_ptr()))? },
        _ => return Err(PyTypeError::new_err("unknown f-string conversion")),
    };
    // The parser supplies a string format specification. Both borrowed
    // arguments remain alive, and CPython transfers ownership of the result.
    unsafe { Bound::from_owned_ptr_or_err(
        py, pyo3::ffi::PyObject_Format(converted.as_ptr(), specification.as_ptr()),
    ) }
}
"""


def selector_path(value):
    if isinstance(value, ast.Name):
        return value.id
    if isinstance(value, ast.Attribute):
        return f"{selector_path(value.value)}.{value.attr}"
    raise Unsupported("dispatch type must be a named class or class group")


def case_selectors(case, owner):
    if not isinstance(case, ast.If) or case.orelse or not isinstance(case.test, ast.Call):
        raise Unsupported("dispatch requires exclusive top-level cases")
    test = case.test
    if (not isinstance(test.func, ast.Name) or test.func.id != "isinstance"
            or len(test.args) != 2 or test.keywords or not isinstance(test.args[0], ast.Name)
            or test.args[0].id != owner):
        raise Unsupported("dispatch case does not use the selected owner")
    classes = test.args[1]
    values = classes.elts if isinstance(classes, ast.Tuple) else [classes]
    if not values:
        raise Unsupported("empty dispatch selector")
    return [selector_path(value) for value in values]


def delegated_dispatch(case, parameters, helpers):
    if len(case.body) != 1 or not isinstance(case.body[0], ast.Return):
        return None
    call = case.body[0].value
    if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.keywords:
        return None
    callee = helpers.get(call.func.id)
    if callee is None or [arg.id for arg in call.args if isinstance(arg, ast.Name)] != parameters:
        return None
    if len(call.args) != len(parameters):
        return None
    args = callee.args
    if ([arg.arg for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs)] != parameters
            or args.vararg or args.kwarg or callee.decorator_list):
        return None
    return callee


def inline_dispatch_cases(parent_case, owner, parameters, callee, emit_case):
    selectors, lowered = [], []
    statements = callee.body[1:] if ast.get_docstring(callee, clean=False) is not None else callee.body
    for child in statements:
        try:
            matchers = case_selectors(child, owner)
        except Unsupported:
            break
        route = None
        try:
            body, terminates = Lower(callee, parameters).block(child.body, set(parameters), level=3)
            if terminates:
                route = emit_case(body)
        except Unsupported:
            pass
        selectors.append(matchers)
        lowered.append(route)
    if not any(route is not None for route in lowered):
        return None
    return {"callee": callee.name, "parent_case": parent_case, "selectors": selectors, "routes": lowered,
            "line": callee.lineno, "end": callee.end_lineno}


def ordered_class_dispatch(statements, lower, parameters, owner, partial, helpers):
    if owner not in parameters:
        raise Unsupported("dispatch owner is not a function parameter")
    selectors, cases, fused, body = [], [], [], ["    match route {"]

    def emit_inline(branch):
        # Keep the original parent route numbers stable. Fused cases follow all
        # top-level statements and are reachable only through a prepared tag.
        route = len(statements) + len(fused_arms)
        fused_arms.append((route, branch))
        return route

    fused_arms = []
    count = 0
    for index, case in enumerate(statements):
        try:
            matchers = case_selectors(case, owner)
        except Unsupported:
            break
        count += 1
        selectors.append(matchers)
        try:
            branches, terminates = lower.block(case.body, set(parameters), level=3)
            if not terminates:
                raise Unsupported("dispatch case can fall through")
        except Unsupported as error:
            if not partial:
                raise
            cases.append({"index": index, "begin": case.lineno, "end": case.end_lineno,
                          "eligible": False, "reason": str(error)})
            continue
        cases.append({"index": index, "begin": case.lineno, "end": case.end_lineno, "eligible": True})
        body += [f"        {index} => {{", *branches, "        }"]
        callee = delegated_dispatch(case, parameters, helpers)
        if callee is not None:
            inlined = inline_dispatch_cases(index, owner, parameters, callee, emit_inline)
            if inlined is not None:
                fused.append(inlined)
    for route, branch in fused_arms:
        body += [f"        {route} => {{", *branch, "        }"]
    if not any(case["eligible"] for case in cases):
        raise Unsupported("dispatch has no represented cases")
    if partial:
        fallback = ['            Err(PyTypeError::new_err("dispatch route requires the owning fallback"))']
    else:
        fallback, terminates = lower.block(statements[count:], set(parameters), level=3)
        if not terminates:
            raise Unsupported("dispatch must end with a closed fallback")
    if not selectors:
        raise Unsupported("dispatch must end with a closed fallback")
    body += ["        _ => {", *fallback, "        }", "    }"]
    return body, {"owner": owner, "selectors": selectors, "cases": cases, "partial": partial, "fused": fused}


def tagged_case(statement, owner, key):
    if not isinstance(statement, ast.If) or statement.orelse or not isinstance(statement.test, ast.Compare):
        return None
    test = statement.test
    if len(test.ops) != 1 or not isinstance(test.left, ast.Subscript):
        return None
    field = test.left
    if not (isinstance(field.value, ast.Name) and field.value.id == owner
            and isinstance(field.slice, ast.Constant) and field.slice.value == key):
        return None
    right = test.comparators[0]
    if isinstance(test.ops[0], ast.In) and isinstance(right, (ast.Tuple, ast.Set, ast.List)):
        values = right.elts
    elif isinstance(test.ops[0], ast.Eq):
        values = [right]
    else:
        return None
    tags = []
    for value in values:
        if isinstance(value, ast.Constant) and type(value.value) is str:
            tags.append({"literal": value.value})
        elif isinstance(value, ast.Name):
            tags.append({"global": value.id})
        else:
            return None
    return tags or None


def ordered_tag_dispatch(statements, lower, parameters, key):
    if len(parameters) != 1:
        raise Unsupported("normalized tag dispatch requires one input")
    owner = parameters[0]
    body, cases = ["    match route {"], []
    for index, statement in enumerate(statements):
        tags = tagged_case(statement, owner, key)
        if tags is None:
            if cases:
                break
            continue
        branch, terminates = lower.block(statement.body, set(parameters), level=3)
        if not terminates:
            break
        body += [f"        {index} => {{", *branch, "        }"]
        cases.append({"index": index, "tags": tags, "begin": statement.lineno, "end": statement.end_lineno})
    if not cases:
        raise Unsupported("no closed tag dispatch cases")
    body += ['        _ => Err(PyTypeError::new_err("tag route requires the owning fallback")),', "    }"]
    return body, {"normalized_input": owner, "key": key, "cases": cases}


def descriptor_for(qualified_name, node):
    if ("." in qualified_name and len(node.decorator_list) == 1
            and isinstance(node.decorator_list[0], ast.Name) and node.decorator_list[0].id in DESCRIPTORS):
        return node.decorator_list[0].id
    return None


def binding_arguments(lower, parameters):
    unpack = []
    for index, argument in enumerate(parameters):
        name = name_of(argument)
        value = f"arguments.get_item({index})?"
        if argument in lower.cells:
            unpack.append(f"    let {name} = create_cell(py, Some({value}))?;")
        elif argument in lower.slots:
            unpack.append(f"    let mut slot_{name} = Some({value});")
        else:
            unpack.append(f"    let mut {name} = {value};")
    unpack.extend(f"    let {name_of(name)} = create_cell(py, None)?;" for name in sorted(lower.cells - set(parameters)))
    unpack.extend(f"    let mut slot_{name_of(name)}: Option<Bound<{lower.lifetime}, PyAny>> = None;"
                  for name in sorted(lower.slots - set(parameters)))
    if lower.uses_frame_locals:
        unpack.append("    let frame_locals = PyDict::new(py);")
    return unpack


def object_symbol(path, qualified_name, line):
    return "object_" + sha256(f"{path}:{qualified_name}:{line}".encode()).hexdigest()[:20]


def python_name_path(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    return ".".join(reversed((*parts, node.id)))


def module_link_targets(path, module):
    routines = list(source_functions(module, False))
    definitions = Counter(name for name, _ in routines)
    targets = {}
    for name, node in routines:
        if not isinstance(node, ast.FunctionDef) or definitions[name] != 1 or node.decorator_list or node.type_params:
            continue
        args = node.args
        if args.defaults or args.kwonlyargs or args.vararg is not None or args.kwarg is not None:
            continue
        targets[name] = object_symbol(path, name, node.lineno), len(args.posonlyargs) + len(args.args)
    return targets


def module_name(path):
    return path.removesuffix(".py").removesuffix("/__init__").replace("/", ".")


def first_party_import_links(path, module, known_modules):
    linked = {}
    name = module_name(path)
    package = name if path.endswith("/__init__.py") else name.rpartition(".")[0]
    for directive in module.body:
        if isinstance(directive, ast.Import):
            for alias in directive.names:
                target = known_modules.get(alias.name, {})
                scope = alias.asname or alias.name
                linked.update((f"{scope}.{operation}", signature) for operation, signature in target.items())
        elif isinstance(directive, ast.ImportFrom):
            reference = "." * directive.level + (directive.module or "")
            try:
                origin = resolve_name(reference, package)
            except ImportError:
                continue
            for alias in directive.names:
                visible = alias.asname or alias.name
                target = known_modules.get(origin, {}).get(alias.name)
                if target is not None:
                    linked[visible] = target
                nested = known_modules.get(f"{origin}.{alias.name}", {})
                linked.update((f"{visible}.{operation}", signature) for operation, signature in nested.items())
    return linked


def tracked_python_sources(entries, stream):
    for entry in filter(None, entries):
        detail, filename = entry.split(b"\t", 1)
        mode, kind, oid = detail.split()
        path = filename.decode("utf-8")
        if mode != b"120000" and kind == b"blob" and path.endswith(".py"):
            yield path, read_blob(stream, oid).decode("utf-8")


def index_link_modules(entries, stream):
    modules = {}
    for path, source in tracked_python_sources(entries, stream):
        name = module_name(path)
        modules[name] = {} if name in modules else module_link_targets(path, ast.parse(source, filename=path))
    return modules


def emit(path, qualified_name, node, dispatch_owner, partial, helpers, tag, *, generation_bodies=False,
         captures=(), cells=(), generation_bindings=False, scopes=None, postponed_annotations=False, frame_names=None,
         local_links=None):
    if not generation_bodies and (not isinstance(node, ast.FunctionDef) or node.type_params):
        raise Unsupported("generic or asynchronous function")
    if node.decorator_list and descriptor_for(qualified_name, node) is None and not generation_bodies:
        raise Unsupported("unrepresented function decorator")
    suite = own_scope(node) if generation_bindings else ast.walk(node)
    if any(not generation_bindings and isinstance(child, (ast.Yield, ast.YieldFrom, ast.Global, ast.Nonlocal))
           or isinstance(child, ast.Name) and child.id == "__class__" and "__class__" not in captures for child in suite):
        raise Unsupported("scope directive or generator")
    nonlocals = {name for child in own_scope(node) if isinstance(child, ast.Nonlocal) for name in child.names}
    if captures and any(isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store)
                        and child.id in captures and child.id not in nonlocals for child in own_scope(node)):
        raise Unsupported("local binding shadows a lexical input")
    cell_names = frozenset(cells)
    args = node.args
    parameters = [arg.arg for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs)]
    parameters.extend(arg.arg for arg in (args.vararg, args.kwarg) if arg is not None)
    parameters.extend(captures)
    definition = qualified_name if generation_bindings else None
    asynchronous = generation_bindings and isinstance(node, ast.AsyncFunctionDef)
    yields = generation_bindings and is_generator(node)
    ast_local = Lower(node, parameters, captures, cell_names, definition, scopes, postponed_annotations,
                      callback=asynchronous or yields, frame_names=frame_names,
                      local_links=local_links if not generation_bindings else None)
    if ast_local.slots and (dispatch_owner or tag):
        raise Unsupported("assignment expression in a specialized dispatcher")
    statements = node.body[1:] if ast.get_docstring(node, clean=False) is not None else node.body
    dispatch = None
    tagged = None
    if dispatch_owner:
        body, dispatch = ordered_class_dispatch(statements, ast_local, parameters, dispatch_owner, partial, helpers)
    elif tag:
        body, tagged = ordered_tag_dispatch(statements, ast_local, parameters, tag)
    elif asynchronous or yields:
        body = ast_local.suspending_body(node, set(parameters) - ast_local.slots - cell_names, asynchronous,
                                         asynchronous and yields)
    else:
        body, terminates = ast_local.block(statements, set(parameters) - ast_local.slots - cell_names)
        if not terminates:
            body.append("    Ok(py.None().into_bound(py))")
    symbol = object_symbol(path, qualified_name, node.lineno)
    unpack = binding_arguments(ast_local, parameters)
    linked_signature = local_links is not None and not (dispatch or tagged)
    attributes = ["#[pyfunction]"]
    if linked_signature:
        attributes.append("#[pyo3(signature = (arguments, globals, builtins, links=None))]")
    extra = ", route: usize" if dispatch or tagged else ", links: Option<&Bound<'py, PyTuple>>" if linked_signature else ""
    rust = "\n".join((
        *attributes,
        f"fn {symbol}<'py>(arguments: &Bound<'py, PyTuple>, globals: &Bound<'py, PyDict>,",
        f"    builtins: &Bound<'py, PyDict>{extra}) -> PyResult<Bound<'py, PyAny>> {{",
        "    let py = arguments.py();",
        f'    if arguments.len() != {len(parameters)} {{ return Err(PyTypeError::new_err("expected bound arguments")); }}',
        *unpack, *body, "}",
    ))
    return symbol, rust, parameters, dispatch, tagged


def source_functions(module, methods):
    for node in module.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node.name, node
        elif methods and isinstance(node, ast.ClassDef):
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    yield f"{node.name}.{child.name}", child


def scoped_source_functions(tree):
    """Find body candidates and their lexical names through statement suites."""
    def walk(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = prefix + child.name
                yield name, child
                yield from walk(child, name + ".<locals>.")
            elif isinstance(child, ast.ClassDef):
                yield from walk(child, prefix + child.name + ".")
            else:
                yield from walk(child, prefix)
    return walk(tree, "")


def compiled_frame_names(tree, path):
    if not any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
               and node.func.id in {"locals", "vars", "dir"} and not node.args and not node.keywords
               for node in ast.walk(tree)):
        return {}
    def walk(code):
        yield (code.co_name, code.co_firstlineno), tuple(dict.fromkeys(
            (*code.co_varnames, *code.co_cellvars, *code.co_freevars)))
        for child in code.co_consts:
            if isinstance(child, CodeType):
                yield from walk(child)
    frames = dict(walk(compile(tree, path, "exec", dont_inherit=True)))
    names = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            first = min((part.lineno for part in node.decorator_list), default=node.lineno)
            names[(node.name, node.lineno)] = frames.get((node.name, first))
        elif isinstance(node, ast.Lambda):
            names[("lambda", node.lineno)] = frames.get(("<lambda>", node.lineno))
    return names


def function_scopes(source, path, tree):
    frames = compiled_frame_names(tree, path)
    def walk(scope):
        for child in scope.get_children():
            if isinstance(child, symtable.Function):
                key = child.get_name(), child.get_lineno()
                children_free = {item.get_name() for nested in child.get_children()
                                 for item in nested.get_symbols() if item.is_free()}
                cells = tuple(sorted(set(child.get_locals()) & children_free))
                yield key, (tuple(sorted(child.get_frees())), cells, tuple(sorted(child.get_locals())), frames.get(key))
            yield from walk(child)
    scopes = {}
    for key, facts in walk(symtable.symtable(source, path, "exec")):
        if key not in scopes:
            scopes[key] = facts
        elif scopes[key] != facts:
            scopes[key] = None
    return scopes


def write_crate(path, name, assembly, *, library=False, dependencies=(), library_name="_quorune_object_functions",
                link_dependency=None):
    sources = path / "src"
    sources.mkdir(parents=True, exist_ok=True)
    (sources / "lib.rs").write_text(assembly, encoding="utf-8", newline="\n")
    manifest = [
        "[package]", f'name = "{name}"', 'version = "0.1.0"', 'edition = "2024"', "publish = false", "",
    ]
    if library:
        manifest += ["[lib]", f'name = "{library_name}"', 'crate-type = ["cdylib"]', ""]
    manifest += ["[dependencies]", 'pyo3 = { version = "=0.27.2", features = ["extension-module"] }']
    manifest += [f'{dependency} = {{ path = "shards/{dependency}" }}' for dependency in dependencies]
    if link_dependency is not None:
        manifest.append(f'quorune-object-links = {{ path = "{link_dependency}" }}')
    (path / "Cargo.toml").write_text("\n".join((*manifest, "")), encoding="ascii", newline="\n")


def registration(rows):
    return [f"    module.add_function(wrap_pyfunction!({row['symbol']}, module)?)?;" for row in rows]


LINK_RUNTIME = r"""
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyTuple};
use std::collections::HashMap;

type NativeBody = for<'py> fn(
    &Bound<'py, PyTuple>,
    &Bound<'py, PyDict>,
    &Bound<'py, PyDict>,
    Option<&Bound<'py, PyTuple>>,
) -> PyResult<Bound<'py, PyAny>>;

#[pyclass(frozen)]
#[derive(Default)]
pub struct NativeLinks(HashMap<&'static str, NativeBody>);

impl NativeLinks {
    pub fn register(&mut self, symbol: &'static str, body: NativeBody) {
        self.0.insert(symbol, body);
    }
}

struct LinkedCallDepth;

impl Drop for LinkedCallDepth {
    fn drop(&mut self) {
        // The guard only exists after a successful recursion entry on this thread.
        unsafe { pyo3::ffi::Py_LeaveRecursiveCall() }
    }
}

pub fn call_linked<'py>(
    target: Bound<'py, PyAny>,
    arguments: Bound<'py, PyTuple>,
    links: Option<&Bound<'py, PyTuple>>,
    symbol: &str,
) -> PyResult<Bound<'py, PyAny>> {
    if let Some(links) = links {
        let bindings = links.get_item(0)?.cast_into_exact::<PyDict>()?;
        if let Some(binding) = bindings.get_item(symbol)? {
            let binding = binding.cast_exact::<PyTuple>()?;
            if target.is(&binding.get_item(0)?)
                && target.getattr(pyo3::intern!(target.py(), "__code__"))?.is(&binding.get_item(1)?)
            {
                let globals = binding.get_item(2)?.cast_into_exact::<PyDict>()?;
                let builtins = binding.get_item(3)?.cast_into_exact::<PyDict>()?;
                let bodies = links.get_item(1)?.cast_into_exact::<NativeLinks>()?;
                let Some(invoke) = bodies.get().0.get(symbol).copied() else {
                    return target.call1(arguments);
                };
                // Direct calls still consume CPython's recursion allowance.
                let status = unsafe {
                    pyo3::ffi::Py_EnterRecursiveCall(c" while calling a linked rule".as_ptr())
                };
                if status != 0 {
                    return Err(PyErr::fetch(target.py()));
                }
                let _depth = LinkedCallDepth;
                return invoke(&arguments, &globals, &builtins, Some(links));
            }
        }
    }
    target.call1(arguments)
}
"""


def linked_symbols(rows):
    return {row["symbol"]: row["function"].split(":", 1)[0] for row in rows if row["link_target"]}


def linked_registration(rows):
    return [f'    links.register("{row["symbol"]}", {row["symbol"]});' for row in rows if row["link_target"]]


def linked_call_support(rows, bodies, symbols):
    active = set()
    local = {row["symbol"] for row in rows}
    for row, body in zip(rows, bodies, strict=True):
        sites = re.findall(r"\blinked_call!\((object_[0-9a-f]{20}),", body)
        if sites:
            linked = [symbol for symbol in sites if symbol in symbols]
            row["native_call_sites"] = len(linked)
            path = row["function"].split(":", 1)[0]
            row["native_import_call_sites"] = sum(symbols[symbol] != path for symbol in linked)
            row["native_cross_shard_call_sites"] = sum(symbol not in local for symbol in linked)
            row["python_call_sites_without_native_callee"] = len(sites) - len(linked)
            active.update(linked)
    rules = [
        f"    ({symbol}, $target:expr, $args:expr, $links:expr) => {{ "
        f'quorune_object_links::call_linked($target, $args, $links, "{symbol}") }};'
        for symbol in sorted(active)
    ]
    rules.append("    ($symbol:ident, $target:expr, $args:expr, $links:expr) => { ($target).call1($args) };")
    return "\n".join(("macro_rules! linked_call {", *rules, "}", ""))


def write_link_runtime(output):
    write_crate(output / "link_runtime", "quorune-object-links", LINK_RUNTIME)
    return {"link_runtime/src/lib.rs": sha256(LINK_RUNTIME.encode()).hexdigest()}


def write_sharded_crate(output, rows, bodies, shard_lines, shard_prefix, *, support=SUPPORT,
                        library_name="_quorune_object_functions", package_name="quorune-object-functions",
                        link_local=False):
    dependencies = []
    checksums = write_link_runtime(output) if link_local else {}
    symbols = linked_symbols(rows) if link_local else None
    start, weight = 0, 0

    def write_shard(end):
        name = f"{shard_prefix}_{len(dependencies):03d}"
        directory = output / "shards" / name
        linked_parameter = ", links: &mut quorune_object_links::NativeLinks" if link_local else ""
        install = "\n".join((
            f"pub fn install(module: &Bound<'_, PyModule>{linked_parameter}) -> PyResult<()> {{",
            *registration(rows[start:end]),
            *(linked_registration(rows[start:end]) if link_local else []),
            "    Ok(())", "}", "",
        ))
        shard_support = linked_call_support(rows[start:end], bodies[start:end], symbols) if link_local else ""
        assembly = "\n\n".join(part for part in (support, shard_support, *bodies[start:end], install) if part)
        write_crate(directory, name, assembly, link_dependency="../../link_runtime" if link_local else None)
        checksums[f"shards/{name}/src/lib.rs"] = sha256(assembly.encode()).hexdigest()
        dependencies.append(name)

    for index, row in enumerate(rows):
        if weight and weight + row["baseline_lines"] > shard_lines:
            write_shard(index)
            start, weight = index, 0
        weight += row["baseline_lines"]
    if start < len(rows):
        write_shard(len(rows))
    registry_arg = ", &mut links" if link_local else ""
    entry = "\n".join((
        "use pyo3::prelude::*;", "",
        "#[pymodule]",
        f"fn {library_name}(module: &Bound<'_, PyModule>) -> PyResult<()> {{",
        *(["    let mut links = quorune_object_links::NativeLinks::default();"] if link_local else []),
        *(f"    {name}::install(module{registry_arg})?;" for name in dependencies),
        *(['    module.add("__quorune_native_symbols__", Py::new(module.py(), links)?)?;'] if link_local else []),
        "    Ok(())", "}", "",
    ))
    write_crate(output, package_name, entry, library=True, dependencies=dependencies, library_name=library_name,
                link_dependency="link_runtime" if link_local else None)
    checksums["src/lib.rs"] = sha256(entry.encode()).hexdigest()
    digest = sha256(json.dumps(checksums, sort_keys=True).encode()).hexdigest()
    return digest, checksums


def translate(repo, revision, output, prefixes, selections, dispatch_owner=None, runtime_module=None,
              methods=False, partial=False, inline=(), tag=None, shard_lines=0, retry_regions=None, shard_prefix="object_shard",
              generation_bodies=False, link_local=False):
    git = lambda *args: subprocess.check_output(("git", "-C", str(repo), *args))
    head = git("rev-parse", "--verify", f"{revision}^{{commit}}").decode().strip()
    entries = git("ls-tree", "-r", "-z", head, *prefixes).split(b"\0")
    emitted, rejected, rust = [], [], []
    with subprocess.Popen(("git", "-C", str(repo), "cat-file", "--batch"),
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as stream:
        known_modules = index_link_modules(entries, stream) if link_local else {}
        for path, source in tracked_python_sources(entries, stream):
            parsed = ast.parse(source, filename=path)
            local_targets = module_link_targets(path, parsed) if link_local else None
            links = {**first_party_import_links(path, parsed, known_modules), **local_targets} if link_local else None
            postponed = any(isinstance(node, ast.ImportFrom) and node.module == "__future__"
                            and any(alias.name == "annotations" for alias in node.names) for node in parsed.body)
            helpers = {fn.name: fn for fn in parsed.body if isinstance(fn, ast.FunctionDef) and fn.name in inline}
            routines = list(source_functions(parsed, methods))
            routine_nodes = {node for _, node in routines}
            nested = ([(name, node) for name, node in scoped_source_functions(parsed) if node not in routine_nodes]
                      if generation_bodies else [])
            scopes = function_scopes(source, path, parsed) if generation_bodies else {}
            nested_nodes = {node for _, node in nested}
            for qualified_name, node in (*routines, *nested):
                key = f"{path}:{qualified_name}"
                if (selections and key not in selections) or (retry_regions is not None and (key, node.lineno) not in retry_regions):
                    continue
                metadata = scopes.get((node.name, node.lineno))
                captures = metadata[0] if node in nested_nodes and metadata else None if node in nested_nodes else ()
                descriptor = descriptor_for(qualified_name, node)
                body_only = node in nested_nodes or isinstance(node, ast.AsyncFunctionDef) or bool(node.type_params)
                body_only = body_only or bool(node.decorator_list and descriptor is None)
                try:
                    if captures is None:
                        raise Unsupported("missing lexical capture metadata")
                    try:
                        symbol, body, parameters, dispatch, tagged = emit(
                            path, qualified_name, node, dispatch_owner, partial, helpers, tag,
                            generation_bodies=generation_bodies, captures=captures, local_links=links)
                    except Unsupported:
                        if not generation_bodies or not metadata:
                            raise
                        captures = metadata[0]
                        preferred_cells = metadata[2] if isinstance(node, ast.AsyncFunctionDef) or is_generator(node) else metadata[1]
                        try:
                            symbol, body, parameters, dispatch, tagged = emit(
                                path, qualified_name, node, dispatch_owner, partial, helpers, tag, generation_bodies=True,
                                captures=captures, cells=preferred_cells, generation_bindings=True, scopes=scopes,
                                postponed_annotations=postponed, frame_names=metadata[3], local_links=links)
                        except Unsupported:
                            if preferred_cells == metadata[2]:
                                raise
                            symbol, body, parameters, dispatch, tagged = emit(
                                path, qualified_name, node, dispatch_owner, partial, helpers, tag, generation_bodies=True,
                                captures=captures, cells=metadata[2], generation_bindings=True, scopes=scopes,
                                postponed_annotations=postponed, frame_names=metadata[3], local_links=links)
                        body_only = True
                except (Unsupported, UnicodeError) as error:
                    rejected.append({"function": key, "line": node.lineno, "end": node.end_lineno,
                                     "reason": str(error)})
                    continue
                region = "\n".join(source.splitlines()[node.lineno - 1:node.end_lineno])
                if dispatch:
                    for callee in dispatch["fused"]:
                        helper_region = "\n".join(source.splitlines()[callee["line"] - 1:callee["end"]])
                        callee["source_sha256"] = sha256(helper_region.encode()).hexdigest()
                emitted.append({"function": key, "line": node.lineno, "end": node.end_lineno,
                                "symbol": symbol, "parameters": parameters,
                                "descriptor": descriptor,
                                "generation_only_body": body_only,
                                "lexical_inputs": list(captures),
                                "ordered_dispatch": dispatch,
                                "ordered_tag_dispatch": tagged,
                                "source_sha256": sha256(region.encode()).hexdigest(),
                                "baseline_lines": sum(bool(line.strip()) for line in region.splitlines())})
                if link_local:
                    emitted[-1]["link_target"] = not body_only and qualified_name in local_targets
                rust.append(body)
        stream.stdin.close()
        if stream.wait():
            raise RuntimeError("Git could not read the requested source")
    if selections and retry_regions is None and selections - {row["function"] for row in emitted}:
        raise ValueError(f"Unrepresented selection: {rejected}")
    if shard_lines:
        digest, checksums = write_sharded_crate(output, emitted, rust, shard_lines, shard_prefix, link_local=link_local)
    else:
        tail = ["#[pymodule]", "fn _quorune_object_functions(module: &Bound<'_, PyModule>) -> PyResult<()> {"]
        tail += registration(emitted)
        if link_local:
            tail += ["    let mut links = quorune_object_links::NativeLinks::default();", *linked_registration(emitted),
                     '    module.add("__quorune_native_symbols__", Py::new(module.py(), links)?)?;']
        tail += ["    Ok(())", "}", ""]
        link_support = linked_call_support(emitted, rust, linked_symbols(emitted)) if link_local else ""
        assembly = "\n\n".join(part for part in (SUPPORT, link_support, *rust, "\n".join(tail)) if part)
        write_crate(output, "quorune-object-functions", assembly, library=True,
                    link_dependency="link_runtime" if link_local else None)
        if link_local:
            checksums = {**write_link_runtime(output), "src/lib.rs": sha256(assembly.encode()).hexdigest()}
            digest = sha256(json.dumps(checksums, sort_keys=True).encode()).hexdigest()
        else:
            digest, checksums = sha256(assembly.encode()).hexdigest(), None
    report = {"source_commit": head, "generated_sha256": digest, "emitted": emitted, "unrepresented": rejected}
    if checksums is not None:
        report["generated_file_sha256"] = checksums
    if link_local:
        report["native_call_sites"] = sum(row.get("native_call_sites", 0) for row in emitted)
        report["native_import_call_sites"] = sum(row.get("native_import_call_sites", 0) for row in emitted)
        report["native_cross_shard_call_sites"] = sum(row.get("native_cross_shard_call_sites", 0) for row in emitted)
        report["python_call_sites_without_native_callee"] = sum(
            row.get("python_call_sites_without_native_callee", 0) for row in emitted
        )
    (output / "object-function-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if runtime_module is not None:
        row = emitted[0]
        selectors = [
            "vec![" + ", ".join(rust_string(name) for name in group) + "]"
            for group in row["ordered_dispatch"]["selectors"]
        ]
        body = rust[0].replace(row["symbol"], "dispatch_semantic_intent", 1)
        runtime_registration = "\n".join((
            "pub fn install(module: &Bound<'_, PyModule>) -> PyResult<()> {",
            f'    module.add("SEMANTIC_INTENT_SOURCE_SHA256", "{row["source_sha256"]}")?;',
            '    module.add("SEMANTIC_INTENT_ABI", 1)?;',
            '    module.add("SEMANTIC_INTENT_SELECTORS", vec![' + ", ".join(selectors) + "])?;",
            "    module.add_function(wrap_pyfunction!(dispatch_semantic_intent, module)?)",
            "}", "",
        ))
        provenance = f"// Generated from {head} {row['function']} by batch_object_functions.py."
        runtime_module.write_text("\n\n".join((provenance, SUPPORT, body, runtime_registration)),
                                  encoding="utf-8", newline="\n")
    print(f"{len(emitted)} emitted functions, {len(rejected)} require further lowering")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prefix", action="append", required=True)
    parser.add_argument("--select", action="append", default=[])
    parser.add_argument("--select-from", type=Path, help="Select witnessed functions from a normal Python test run")
    parser.add_argument("--retry-unrepresented-from", type=Path, help="Generate a supplemental crate from a previous scan")
    parser.add_argument("--select-limit", type=int, default=20, help="Limit functions selected from a reachability report")
    parser.add_argument("--select-offset", type=int, default=0, help="Skip this many ranked witnessed functions")
    parser.add_argument("--ordered-dispatch", metavar="PARAMETER")
    parser.add_argument("--runtime-module", type=Path, help="Emit the selected ordered dispatcher for the rules extension")
    parser.add_argument("--methods", action="store_true", help="Include plain methods on top-level classes")
    parser.add_argument("--generation-bodies", action="store_true",
                        help="Generate additional bodies with lexical inputs or an outstanding runtime binding")
    parser.add_argument("--link-local-calls", action="store_true",
                        help="Generate guarded direct Rust calls to compatible local and imported owners across shards")
    parser.add_argument("--shard-lines", type=int, default=0,
                        help="Target maximum baseline source lines per generated Cargo dependency")
    parser.add_argument("--shard-prefix", help="Disjoint Cargo package prefix for independently generated shards")
    parser.add_argument("--partial-dispatch", action="store_true", help="Emit only represented, terminal dispatch cases")
    parser.add_argument("--inline-dispatch", action="append", default=[],
                        help="Fuse a same-module delegated intent dispatcher's represented cases")
    parser.add_argument("--closed-tag", help="Emit an experimental dispatch for a normalized discriminator")
    args = parser.parse_args()
    retry_regions = None
    if args.select_limit < 1 or args.select_offset < 0:
        parser.error("use a positive selection limit and a nonnegative offset")
    if args.shard_prefix and not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", args.shard_prefix):
        parser.error("--shard-prefix must be a Rust package identifier")
    if args.retry_unrepresented_from:
        if args.select or args.select_from or args.ordered_dispatch or args.closed_tag:
            parser.error("a supplemental crate uses the previous scan to select all unrepresented functions")
        previous = json.loads(args.retry_unrepresented_from.read_bytes())
        head = subprocess.check_output((
            "git", "-C", str(args.repo), "rev-parse", "--verify", f"{args.revision}^{{commit}}",
        )).decode().strip()
        if previous["source_commit"] != head or not previous["unrepresented"]:
            parser.error("the previous scan must list unrepresented owners from the requested commit")
        args.select.extend(row["function"] for row in previous["unrepresented"])
        retry_regions = {(row["function"], row["line"]) for row in previous["unrepresented"]}
        if args.shard_prefix is None:
            args.shard_prefix = f"retry_{previous['generated_sha256'][:10]}_shard"
    if args.select_from:
        report = json.loads(args.select_from.read_bytes())
        head = subprocess.check_output((
            "git", "-C", str(args.repo), "rev-parse", "--verify", f"{args.revision}^{{commit}}",
        )).decode().strip()
        if report.get("source_commit") != head or not report.get("tests_passed") or not report.get("witnesses"):
            parser.error("the selection report needs witnessed functions and passing tests at the requested commit")
        selected = report["witnesses"][args.select_offset:args.select_offset + args.select_limit]
        if not selected:
            parser.error("the selected reachability interval is empty")
        args.select.extend(row["function"] for row in selected)
    if args.ordered_dispatch and not args.partial_dispatch and len(args.select) != 1:
        parser.error("--ordered-dispatch requires exactly one --select")
    if args.partial_dispatch and not args.ordered_dispatch:
        parser.error("--partial-dispatch requires --ordered-dispatch")
    if args.runtime_module and (not args.ordered_dispatch or args.partial_dispatch):
        parser.error("--runtime-module requires a complete ordered dispatcher")
    if args.generation_bodies and (args.ordered_dispatch or args.closed_tag):
        parser.error("--generation-bodies cannot be used with a dispatcher")
    if args.link_local_calls and (args.ordered_dispatch or args.closed_tag):
        parser.error("--link-local-calls cannot be used with a specialized dispatcher")
    if args.inline_dispatch and (not args.ordered_dispatch or args.runtime_module):
        parser.error("--inline-dispatch is available for experimental ordered-dispatch crates")
    if args.closed_tag and (args.ordered_dispatch or len(args.select) != 1):
        parser.error("--closed-tag requires one selected function and owns a separate candidate crate")
    if args.shard_lines < 0 or (args.shard_lines and args.runtime_module):
        parser.error("--shard-lines requires a nonnegative candidate crate target")
    translate(args.repo.resolve(), args.revision, args.output.resolve(), args.prefix, set(args.select),
              args.ordered_dispatch, args.runtime_module, args.methods, args.partial_dispatch, args.inline_dispatch,
              args.closed_tag, args.shard_lines, retry_regions, args.shard_prefix or "object_shard",
              args.generation_bodies, args.link_local_calls)

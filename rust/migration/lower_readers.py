"""Lower direct dataclass reads into typed inputs for the Rust batch compiler."""
import ast
from copy import deepcopy
from dataclasses import dataclass, field


class UnrepresentedReader(ValueError):
    pass


@dataclass(slots=True)
class Registry:
    modules: dict
    models: dict
    constant_cache: dict = field(default_factory=dict)
    field_cache: dict = field(default_factory=dict)


def build_registry(repo, revision):
    from batch_models import is_dataclass, load_modules

    modules = dict(load_modules(repo, revision))
    models = {(name, node.name): node
              for name, module in modules.items() for node in module.tree.body if is_dataclass(node)}
    return Registry(modules, models)


def annotated_name(annotation):
    if isinstance(annotation, ast.Name):
        return annotation.id
    if isinstance(annotation, ast.Constant) and type(annotation.value) is str and annotation.value.isidentifier():
        return annotation.value
    return None


def declared_fields(model):
    if model.bases or any(isinstance(node, ast.FunctionDef) and node.name in {"__getattr__", "__getattribute__"}
                          for node in model.body):
        raise UnrepresentedReader("record has inherited or dynamic attribute reads")
    return {node.target.id: node.annotation for node in model.body
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)}


def static_constants(module):
    assignments = {}
    shadowed = set()
    for node in module.tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            owner, value = node.targets[0].id, node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            owner, value = node.target.id, node.value
        else:
            continue
        if owner in assignments:
            shadowed.add(owner)
        assignments[owner] = value
    for node in ast.walk(module.tree):
        if isinstance(node, ast.Global):
            shadowed.update(node.names)
    safe = {}
    for owner, value in assignments.items():
        if owner in shadowed or not owner.isupper():
            continue
        if isinstance(value, ast.Constant) and type(value.value) in {bool, int, str}:
            safe[owner] = value
        elif isinstance(value, (ast.Tuple, ast.Set)) and all(
            isinstance(item, ast.Constant) and type(item.value) in {bool, int, str} for item in value.elts
        ):
            safe[owner] = value
    return safe


class ReaderInputs(ast.NodeTransformer):
    def __init__(self, records, constants, known_names):
        self.records = records
        self.constants = constants
        self.known_names = known_names
        self.reads = {}
        self.constants_read = set()

    def visit_Attribute(self, node):
        if not isinstance(node.value, ast.Name) or node.value.id not in self.records:
            return self.generic_visit(node)
        owner = node.value.id
        identity, fields = self.records[owner]
        if node.attr not in fields or not isinstance(node.ctx, ast.Load):
            raise UnrepresentedReader("reader uses an unrepresented field")
        native = f"projected_{owner}_{node.attr}"
        if native in self.known_names:
            raise UnrepresentedReader("projected field would shadow an existing binding")
        self.reads[native] = (owner, node.attr, identity, fields[node.attr])
        return ast.copy_location(ast.Name(id=native, ctx=ast.Load()), node)

    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Load) and node.id not in self.known_names and node.id in self.constants:
            self.constants_read.add(node.id)
            return ast.copy_location(deepcopy(self.constants[node.id]), node)
        return node


def lower_reader(path, original, registry):
    from batch_models import module_path

    owner = module_path(path)
    module = registry.modules[owner]
    args = original.args
    records = {}
    for parameter in (*args.posonlyargs, *args.args, *args.kwonlyargs):
        name = annotated_name(parameter.annotation)
        key = module.imports.get(name, (owner, name))
        if key in registry.models:
            if key not in registry.field_cache:
                registry.field_cache[key] = declared_fields(registry.models[key])
            records[parameter.arg] = (key, registry.field_cache[key])
    if owner not in registry.constant_cache:
        registry.constant_cache[owner] = static_constants(module)
    constants = registry.constant_cache[owner]
    if not records and not any(isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load)
                               and child.id in constants for child in ast.walk(original)):
        raise UnrepresentedReader("no additional static reader inputs")
    node = deepcopy(original)
    names = {child.id for child in ast.walk(original) if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store)}
    names.update(arg.arg for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs))
    lower = ReaderInputs(records, constants, names)
    node.body = [lower.visit(item) for item in node.body]
    if not lower.reads and not lower.constants_read:
        raise UnrepresentedReader("no additional static reader inputs")
    remaining = [arg for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs) if arg.arg not in records]
    remaining.extend(ast.arg(arg=name, annotation=declared)
                     for name, (_, _, _, declared) in sorted(lower.reads.items()))
    node.args = ast.arguments(posonlyargs=[], args=remaining, kwonlyargs=[], kw_defaults=[], defaults=[])
    manifest = {
        "read_fields": [
            {"parameter": owner, "field": field, "source_model": ".".join(identity), "rust_argument": rust}
            for rust, (owner, field, identity, _) in sorted(lower.reads.items())
        ],
        "pinned_scalar_constants": sorted(lower.constants_read),
    }
    return ast.fix_missing_locations(node), manifest

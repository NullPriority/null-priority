"""Prepare the benchmarked continuous-effect kernel for the portable Rust crate."""
import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"The reviewed layer source changed near {old.splitlines()[0]}")
    return source.replace(old, new, 1)


def predicates(experiment):
    original = (experiment / "src/lib.rs").read_text(encoding="utf-8")
    if original.count("fn all(") != 1 or original.count("#[pyfunction]") < 2:
        raise ValueError("The original battlefield predicates changed")
    body = original[original.index("fn all("):original.index("#[pyfunction]")]
    shape = (experiment / "generated/schema.rs").read_text(encoding="utf-8")
    shape = shape.replace("const SCHEMA", "pub const SCHEMA").replace("type Row", "pub type Row").replace("type Plan", "pub type Plan")
    return shape + "\n" + replace_once(body, "fn matches(", "pub fn matches(")


def dependencies(experiment):
    original = (experiment / "src/order.rs").read_text(encoding="utf-8")
    original = replace_once(original, "use pyo3::prelude::*;\n", "")
    if original.count("#[pyfunction]") != 1:
        raise ValueError("The original order binding changed")
    return original[:original.index("#[pyfunction]")].rstrip() + "\n"


def layers(experiment):
    source = (experiment / "src/layers.rs").read_text(encoding="utf-8")
    replacements = {
        "use crate::{matches, order, Plan, Row};\nuse pyo3::prelude::*;":
            'use crate::battlefield::{matches, Plan, Row};\nuse crate::{layer_order as order, stat_operations};\n'
            '#[cfg(feature = "python")]\nuse pyo3::prelude::*;',
        'include!(concat!(env!("CARGO_MANIFEST_DIR"), "/generated/layer_schema.rs"));\n'
        'include!(concat!(env!("CARGO_MANIFEST_DIR"), "/generated/stat_operations.rs"));':
            'include!("generated_layer_schema.rs");',
        "#[derive(Clone, Eq, FromPyObject, Hash, PartialEq)]\n#[pyo3(from_item_all)]":
            '#[derive(Clone, Eq, Hash, PartialEq)]\n'
            '#[cfg_attr(feature = "python", derive(pyo3::FromPyObject), pyo3(from_item_all))]',
        "#[pymethods]\nimpl Vocabulary {\n    #[new]\n    fn new":
            "impl Vocabulary {\n    pub fn new",
        "#[pymethods]\nimpl LayerProgram {\n    #[new]\n    #[pyo3(signature = (effects, presorted=false))]\n    fn new":
            "impl LayerProgram {\n    pub fn new",
        "fn cached(base:": "pub fn cached(base:",
        "fn evaluate(base:": "pub fn evaluate(base:",
        "type ResultRow = (": "pub type ResultRow = (",
        "type FragmentResult =": '#[cfg(feature = "python")]\ntype FragmentResult =',
        "stat(*op, pt, *p, *t, &row.1, base.mana_value)?":
            "apply_stat(*op, pt, *p, *t, &row.1, base.mana_value)?",
        "stat(*op, value, *p, *t, &row.1, base.mana_value)?":
            "apply_stat(*op, value, *p, *t, &row.1, base.mana_value)?",
    }
    for old, new in replacements.items():
        source = replace_once(source, old, new)
    source = source.replace(
        "#[derive(FromPyObject)]\n#[pyo3(from_item_all)]",
        '#[cfg_attr(feature = "python", derive(pyo3::FromPyObject), pyo3(from_item_all))]',
    )
    source = source.replace("#[pyclass(frozen)]", '#[cfg_attr(feature = "python", pyclass(frozen))]')
    source = source.replace("#[pyfunction]", '#[cfg(feature = "python")]\n#[pyfunction]')
    for structure in ("VocabularyWire", "Base", "Effect"):
        start = source.index(f"pub struct {structure} {{")
        head, tail = source[:start], source[start:]
        definition, rest = tail.split("\n}", 1)
        definition = "\n".join(
            "    pub " + line[4:] if line.startswith("    ") else line for line in definition.splitlines()
        )
        source = head + definition + "\n}" + rest
    source += '''
#[cfg(feature = "python")]
#[pymethods]
impl Vocabulary {
    #[new]
    fn from_python(wire: VocabularyWire) -> Self {
        Self::new(wire)
    }
}

#[cfg(feature = "python")]
#[pymethods]
impl LayerProgram {
    #[new]
    #[pyo3(signature = (effects, presorted=false))]
    fn from_python(effects: Vec<Effect>, presorted: bool) -> Self {
        Self::new(effects, presorted)
    }
}

fn apply_stat(
    operation: u8, value: Stats, power: i64, toughness: i64, types: &[String],
    mana_value: Option<i64>,
) -> Option<Stats> {
    let name = match operation {
        SET_POWER => "set_power",
        SET_TOUGHNESS => "set_toughness",
        SET_PT => "set_power_toughness",
        SET_MANA_VALUE_PT => "set_power_toughness_to_mana_value",
        DELTA_PT => "modify_power_toughness",
        SWITCH_PT => "switch_power_toughness",
        DEFAULT_PT => "default_creature_stats",
        _ => return None,
    };
    stat_operations::stat(
        stat_operations::operation_code(name)?, value, power, toughness,
        types.iter().any(|value| value == "creature"), mana_value,
    )
}
'''
    return source


def layer_schema(experiment):
    layout = ast.parse((experiment / "contract.py").read_text(encoding="utf-8"))
    assignment, = [
        node for node in layout.body if isinstance(node, ast.Assign) and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "LAYER_OPS"
    ]
    operations = ast.literal_eval(assignment.value)
    source = (experiment / "generated/layer_schema.rs").read_text(encoding="ascii").replace("\nconst ", "\npub const ")
    return source + "\npub const LAYER_OPERATIONS: &[(&str, u8)] = &[\n" + "".join(
        f'    ("{operation}", {constant}),\n' for operation, constant in operations.items()
    ) + "];\n"


def import_kernel(experiment, destination):
    outputs = {
        "battlefield.rs": predicates(experiment),
        "layer_order.rs": dependencies(experiment),
        "continuous_layers.rs": layers(experiment),
        "generated_layer_schema.rs": layer_schema(experiment),
        "python_read_copy.rs": (experiment / "src/read_copy.rs").read_text(encoding="utf-8"),
    }
    destination.mkdir(parents=True, exist_ok=True)
    for name, value in outputs.items():
        (destination / name).write_text(value, encoding="utf-8", newline="\n")
    return {name: sha256(value.encode()).hexdigest() for name, value in outputs.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(import_kernel(args.experiment, args.destination), indent=2))

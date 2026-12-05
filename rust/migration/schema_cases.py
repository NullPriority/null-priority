"""Lower closed required-discriminator schema conditionals to explicit variants."""
from copy import deepcopy
from itertools import product


class UnsupportedCases(ValueError):
    pass


def _guard(clause):
    if type(clause) is not dict or set(clause) - {"if", "then", "else"} or not {"if", "then"} <= set(clause):
        raise UnsupportedCases("unsupported conditional form")
    condition = clause["if"]
    if set(condition) != {"properties"} or len(condition["properties"]) != 1:
        raise UnsupportedCases("condition is not a single discriminator")
    field, constraint = next(iter(condition["properties"].items()))
    if set(constraint) == {"const"}:
        return field, (constraint["const"],)
    if set(constraint) == {"enum"}:
        return field, tuple(constraint["enum"])
    raise UnsupportedCases("discriminator needs a literal value")


def _apply(schema, directive):
    if set(directive) - {"required", "properties"}:
        raise UnsupportedCases("branch adds a non-field schema constraint")
    schema["required"] = list(dict.fromkeys((*schema["required"], *directive.get("required", ()))))
    for name, narrow in directive.get("properties", {}).items():
        if name not in schema["properties"] or set(narrow) != {"type"} or type(narrow["type"]) is not str:
            raise UnsupportedCases("branch does not simply narrow an existing field type")
        shape = schema["properties"][name]
        original = shape.get("type")
        choices = original if type(original) is list else [original]
        if narrow["type"] not in choices:
            raise UnsupportedCases("branch type conflicts with the original schema")
        shape["type"] = narrow["type"]


def explicit_variants(schema):
    clauses = schema.get("allOf")
    if not clauses or not any("if" in rule for rule in clauses) or schema.get("type") != "object":
        return None
    fields = [(item, _guard(item)) for item in clauses]
    discriminator, = {item[1][0] for item in fields}
    if discriminator not in schema.get("required", ()):
        raise UnsupportedCases("discriminator is optional")
    variants = schema["properties"][discriminator].get("enum")
    if not variants or any(type(value) is not str for value in variants) or len(set(variants)) != len(variants):
        raise UnsupportedCases("discriminator lacks a closed, unique string vocabulary")
    if set(schema) - {
        "$schema", "$id", "title", "description", "type", "required", "properties",
        "additionalProperties", "allOf", "$defs", "definitions",
    }:
        raise UnsupportedCases("root contains additional semantics that need preservation")
    common = {key: deepcopy(schema[key]) for key in ("type", "required", "properties", "additionalProperties") if key in schema}
    output = {key: deepcopy(schema[key]) for key in ("$schema", "$id", "title", "description", "$defs", "definitions") if key in schema}
    output["oneOf"] = []
    for value in variants:
        branch = deepcopy(common)
        branch["title"] = value.replace("_", " ").title()
        original = branch["properties"][discriminator]
        original.pop("enum")
        original["const"] = value
        for clause, (_, match) in fields:
            _apply(branch, clause["then"] if value in match else clause.get("else", {}))
        output["oneOf"].append(branch)
    return output, discriminator, tuple(variants)


def _example(shape):
    if "const" in shape:
        return shape["const"]
    if "enum" in shape:
        return shape["enum"][0]
    if "oneOf" in shape:
        return _example(shape["oneOf"][0])
    kind = shape.get("type")
    if type(kind) is list:
        kind = "null" if "null" in kind else kind[0]
    if kind == "object":
        return {name: _example(shape["properties"][name]) for name in shape.get("required", ())}
    if kind == "array":
        return []
    if kind == "boolean":
        return True
    if kind in {"number", "integer"}:
        return shape.get("minimum", 0)
    if kind == "null":
        return None
    if kind == "string":
        if shape.get("pattern") == "^[0-9a-f]{20}$":
            return "0" * 20
        return "x" * max(1, shape.get("minLength", 1))
    raise UnsupportedCases(f"cannot generate a fixture for {kind!r}")


def compare_variants(original, expanded, discriminator, modes):
    from jsonschema import Draft202012Validator

    prior, candidate = (Draft202012Validator(schema) for schema in (original, expanded))
    cases = []
    for mode, branch in zip(modes, expanded["oneOf"]):
        base = _example(branch)
        if not prior.is_valid(base):
            raise UnsupportedCases(f"could not independently construct a valid {mode} fixture")
        changed = set(branch["required"]).difference(original["required"])
        changed.update(name for name, value in branch["properties"].items()
                       if value != original["properties"][name])
        alternatives = (None, "", 2, {}, [], False)
        names = sorted(changed | {discriminator})
        for name, alternative in product(names, alternatives):
            cases.append({**base, name: alternative})
        for name in names:
            cases.append({key: value for key, value in base.items() if key != name})
        cases.extend((base, {**base, "unknown_field": True}))
    for value in cases:
        if prior.is_valid(value) != candidate.is_valid(value):
            raise UnsupportedCases("the expanded schema changed a differential validation outcome")
    return len(cases)

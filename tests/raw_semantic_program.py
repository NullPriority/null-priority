from dataclasses import MISSING, fields
from types import SimpleNamespace

from quorune.semantics import SemanticProgram


def raw_semantic_program(**overrides) -> SimpleNamespace:
    """Supply program defaults without validating the descriptor under test."""
    values = {}
    for field in fields(SemanticProgram):
        if field.name in overrides:
            continue
        if field.default_factory is not MISSING:
            values[field.name] = field.default_factory()
        elif field.default is not MISSING:
            values[field.name] = field.default
    return SimpleNamespace(**values, **overrides)

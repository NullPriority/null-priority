"""Exercise reviewed request boundaries without simulating a game or admitting a card."""

from __future__ import annotations

import json
from pathlib import Path
import sys

if __package__:
    from .tooling_io import read_json
else:
    _SCRIPTS_DIR = str(Path(__file__).resolve().parent)
    if _SCRIPTS_DIR not in sys.path:
        sys.path.insert(0, _SCRIPTS_DIR)
    from tooling_io import read_json

from quorune.choice_forms import build_action_form
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.context import ChoiceObjectView, SemanticChoiceContext, SnapshotSemanticChoiceQuery
from quorune.semantic_choices.model import SemanticChoiceError

ROOT = Path(__file__).resolve().parents[1]


def sample_context():
    # Real query interface with synthetic facts. No backing GameState, like the production snapshot.
    objects = (
        ChoiceObjectView("land", "A1", "Sample", "A", "A", "library", types=("Land",), supertypes=("Basic",)),
        ChoiceObjectView("walker", "A2", "Sample", "A", "A", "battlefield", types=("Planeswalker",)),
        ChoiceObjectView("attacker", "A3", "Sample", "A", "A", "battlefield", types=("Creature",), attacking=True),
        ChoiceObjectView("other", "B1", "Sample", "B", "B", "graveyard", types=("Creature",)),
        ChoiceObjectView("discard", "A4", "Sample", "A", "A", "hand", types=("Land",)),
    )
    query = SnapshotSemanticChoiceQuery(("A", "B"), ("A", "B"), object_rows=objects)
    return SemanticChoiceContext("A", "S1", "A", "Sample", "A3", "A3", "sample", 1, query)


def attempt(operation, effect):
    """Probe preparation through payload serialization. No completion, mutation sink or client."""
    handler = default_semantic_choice_registry().handler_for_operation(operation)
    phase = "prepare"
    try:
        prepared = handler.prepare(effect, sample_context())
        phase = "payload"
        if prepared.auto_continue:
            return {"phase": phase, "status": "automatic"}
        payload = prepared.request.payload()
        phase = "form"
        form = build_action_form(payload["legal_actions"][0], decision_kind="semantic.choice", context=payload)
        return {"phase": phase, "status": "candidate" if form else "missing_form",
                "controls": [field["control"] for field in form["fields"]] if form else []}
    except (SemanticChoiceError, TypeError, AttributeError, KeyError, ValueError) as exc:
        return {"phase": phase, "status": "blocked", "exception": type(exc).__name__, "detail": str(exc)}


def probe(operation, review):
    path = ROOT / "quorune/compiler/p2_wire_specs" / review["wire"]
    wire = read_json(path)
    entry = review.get("parent", operation)
    effect, = [effect for handler in wire["handlers"] for node in handler["nodes"]
               if node["lowerable"] for effect in node.get("effects", ()) if effect["op"] == entry]
    effect = {key: "A" if value == "$controller" else value for key, value in effect.items()}
    if "parent" in review:
        effect = {**effect, "op": operation, **review["continuation"]}
    results = {"snapshot": attempt(operation, effect)}
    if "bound_fields" in review:
        results["with_synthetic_bindings"] = attempt(operation, {**effect, **review["bound_fields"]})
    return results

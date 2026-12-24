from __future__ import annotations

"""Lower a complete fixed graveyard exile, copy and resolving-cast result."""

import json
from pathlib import Path

from . import regex_working_set as re

from ..rules.graveyard_card_targets import graveyard_copy_scope_schema
from ..rules.graveyard_copy_cast_model import (
    GRAVEYARD_COPY_MECHANIC, GRAVEYARD_COPY_OPERATION, mill_random_graveyard_copy_effects,
)
from ..rules.source_references import matches_source_power_reference

_PATTERNS = {
    name: re.compile(pattern, re.IGNORECASE)
    for name, pattern in json.loads(
        (Path(__file__).with_name("specs") / "cdata_4.json").read_text(encoding="utf-8")
    )["graveyard_copy_cast_templates"]["patterns"].items()
}
_ONE, _PAIRED, _EACH = _PATTERNS["_ONE"], _PATTERNS["_PAIRED"], _PATTERNS["_EACH"]
_OWN_RELATIVE, _PUBLIC_RELATIVE = _PATTERNS["_OWN_RELATIVE"], _PATTERNS["_PUBLIC_RELATIVE"]
_MILL_RANDOM_COPY = _PATTERNS["_MILL_RANDOM_COPY"]


def mill_random_graveyard_copy_template(binding, body):
    if (binding.variant == "your end step" and body == binding.body
            and _MILL_RANDOM_COPY.fullmatch(" ".join(body.split()))):
        return ("controller-mill-random-graveyard-copy-v1", mill_random_graveyard_copy_effects(),
                None, ("mill", GRAVEYARD_COPY_MECHANIC))
    return None


def relative_graveyard_copy_template(text, *, card_name, event):
    if not text.casefold().startswith("exile target "):
        return None
    pattern, scope = (_OWN_RELATIVE, "own_source_power") if event == "enter" else (_PUBLIC_RELATIVE, "public_source_power")
    match = pattern.fullmatch(" ".join(text.split()))
    if match is None or not matches_source_power_reference(match["source"], card_name):
        return None
    return _copy_result(scope, 1)


def graveyard_copy_cast_template(text):
    if not text.lstrip().casefold().startswith("exile "):
        return None
    normalized = " ".join(text.split())
    copies = 1
    if (match := _ONE.fullmatch(normalized)) is not None:
        copies = 3 if match["three"] is not None else 1
        scope = "any" if match["graveyard"].casefold() == "a" else "opponent"
        if (copies == 3) != match["result"].casefold().startswith("the copies ") or copies == 3 and scope != "any":
            return None
    elif _PAIRED.fullmatch(normalized):
        scope = "paired"
    elif (match := _EACH.fullmatch(normalized)) is not None:
        scope = "own_all" if match["subject"].casefold() == "each" else "own"
    else:
        return None
    return _copy_result(scope, copies)


def _copy_result(scope, copies):
    target_schema = graveyard_copy_scope_schema(scope)
    effect = {"op": GRAVEYARD_COPY_OPERATION, "player": "$controller", "scope": scope,
              "copies": copies, "cards": "$targets" if target_schema is not None else []}
    return "graveyard-copy-resolving-cast-v1", (effect,), target_schema, (
        GRAVEYARD_COPY_MECHANIC, *(("cr-115-targets",) if target_schema is not None else ()),
    )

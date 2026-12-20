"""Reveal X creature cards (X = #opponents), enter, shuffle, permanent goad, bijective opponent control."""

from __future__ import annotations

import re

from ..replacement.immutable import FrozenMap

CAPABILITY = "library.reveal_until.opponent_count_creature_goad_control"
MECHANIC = "reveal-until-opponent-creatures-goad-control"
OPERATION = "reveal_until_opponent_creatures_goad_control"
DEPENDENCIES = (
    CAPABILITY,
    "library.select.reveal_until_controller",
    "library.select.battlefield_controller",
    "library.shuffle.fixed_controller",
    "zone.change.destination_replacement",
    "trigger.placement.apnap",
)

_PATTERN = re.compile(
    r"reveal cards from the top of your library until you reveal X creature cards, "
    r"where X is the number of opponents you have\. "
    r"Put those creature cards onto the battlefield, then shuffle\. "
    r"They['’]re goaded for the rest of the game\. "
    r"For each of those permanents, choose a different opponent\. "
    r"Each opponent gains control of the permanent for which they were chosen\.",
    re.IGNORECASE,
)


def effect() -> dict[str, object]:
    return {"op": OPERATION, "schema_version": 1, "player": "$controller"}


def template(text: str):
    if not _PATTERN.fullmatch(" ".join(str(text or "").split())):
        return None
    return "dack-fayden-helping-hand-v1", (effect(),), None, (MECHANIC,)


def node_capabilities(*, effects, target_schema, mechanic_ids):
    if (
        target_schema is None
        and MECHANIC in set(mechanic_ids or ())
        and len(effects) == 1
        and FrozenMap(effects[0]) == FrozenMap(effect())
    ):
        return DEPENDENCIES
    return ()


def runtime_dependencies(program) -> tuple[str, ...]:
    effects = getattr(program, "effects", ()) or ()
    has_op = any(isinstance(e, dict) or hasattr(e, "get") for e in effects) and any(
        e.get("op") == OPERATION for e in effects if hasattr(e, "get")
    )
    has_cap = CAPABILITY in set(getattr(program, "capability_dependencies", ()) or ())
    if not has_op and not has_cap:
        return ()
    required = node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=getattr(program, "coverage", ()),
    )
    if not required or (getattr(program, "event", None), getattr(program, "active_zone", None)) != ("permanent.enter.self", "battlefield"):
        raise ValueError("Dack Fayden reveal requires its exact untargeted self-entry trigger")
    return required

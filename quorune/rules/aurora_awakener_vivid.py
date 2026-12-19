"""Vivid — reveal until X permanent cards (X = distinct colors among permanents you control), enter any number, rest random bottom."""

from __future__ import annotations

import re

from ..replacement.immutable import FrozenMap

CAPABILITY = "library.reveal_until.vivid_permanent_entry_bottom"
MECHANIC = "vivid-reveal-until-permanents-entry-bottom"
OPERATION = "vivid_reveal_until_permanents_entry_bottom"
PERMANENT_TYPES = ("artifact", "battle", "creature", "enchantment", "land", "planeswalker")
DEPENDENCIES = (
    CAPABILITY,
    "library.select.reveal_until_controller",
    "library.select.battlefield_controller",
    "zone.change.destination_replacement",
    "trigger.placement.apnap",
)

_PATTERN = re.compile(
    r"(?:vivid\s*[—–-]\s*)?"
    r"reveal cards from the top of your library until you reveal X permanent cards, "
    r"where X is the number of colors among permanents you control\. "
    r"Put any number of those permanent cards onto the battlefield, "
    r"then put the rest of the revealed cards on the bottom of your library in a random order\.",
    re.IGNORECASE,
)


def effect() -> dict[str, object]:
    return {"op": OPERATION, "schema_version": 1, "player": "$controller"}


def template(text: str):
    if not _PATTERN.fullmatch(" ".join(str(text or "").split())):
        return None
    return "aurora-awakener-vivid-v1", (effect(),), None, (MECHANIC,)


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
    has_op = any(hasattr(e, "get") and e.get("op") == OPERATION for e in effects)
    has_cap = CAPABILITY in set(getattr(program, "capability_dependencies", ()) or ())
    if not has_op and not has_cap:
        return ()
    required = node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=getattr(program, "coverage", ()),
    )
    if not required or (getattr(program, "event", None), getattr(program, "active_zone", None)) != ("permanent.enter.self", "battlefield"):
        raise ValueError("Aurora Awakener vivid reveal requires its exact untargeted self-entry trigger")
    return required

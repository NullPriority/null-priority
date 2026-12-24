"""Vivid — reveal until X permanent cards (X = distinct colors among permanents you control), enter any number, rest random bottom."""

from __future__ import annotations

import re

from .self_entry_reveal_contract import (
    reveal_effect, reveal_node_capabilities, reveal_runtime_dependencies, reveal_template,
)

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
    return reveal_effect(OPERATION)


def template(text: str):
    return reveal_template(
        text, pattern=_PATTERN, template_id="aurora-awakener-vivid-v1",
        operation=OPERATION, mechanic=MECHANIC,
    )


def node_capabilities(*, effects, target_schema, mechanic_ids):
    return reveal_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        operation=OPERATION, mechanic=MECHANIC, dependencies=DEPENDENCIES,
    )


def runtime_dependencies(program) -> tuple[str, ...]:
    return reveal_runtime_dependencies(
        program, capability=CAPABILITY, operation=OPERATION, mechanic=MECHANIC,
        dependencies=DEPENDENCIES,
        error_message="Aurora Awakener vivid reveal requires its exact untargeted self-entry trigger",
    )

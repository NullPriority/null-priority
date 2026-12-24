"""Reveal X creature cards (X = #opponents), enter, shuffle, permanent goad, bijective opponent control."""

from __future__ import annotations

import re

from .self_entry_reveal_contract import (
    reveal_effect, reveal_node_capabilities, reveal_runtime_dependencies, reveal_template,
)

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
    return reveal_effect(OPERATION)


def template(text: str):
    return reveal_template(
        text, pattern=_PATTERN, template_id="dack-fayden-helping-hand-v1",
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
        error_message="Dack Fayden reveal requires its exact untargeted self-entry trigger",
    )

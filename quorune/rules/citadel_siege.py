"""Closed typed owner for Citadel Siege's Khans and Dragons combat triggers.

Oracle text:
    As this enchantment enters, choose Khans or Dragons.
    • Khans — At the beginning of combat on your turn, put two +1/+1 counters
      on target creature you control.
    • Dragons — At the beginning of combat on each opponent's turn, tap target
      creature that player controls.

Both branches share the intrinsic Tarkir Siege battlefield-entry designation
(`EntryDesignationKind.KHANS_DRAGONS_FACTION`, stored under
`source_annotation.chosen_faction`).  The dedicated capability
`trigger.siege.citadel_khans_dragons_combat` gates both branches so the card
remains fail-closed against registries that have not promoted the fragment.
"""

from __future__ import annotations

from ..entry_designations import (
    ENTRY_DESIGNATION_CAPABILITY,
    ENTRY_FACTION_CAPABILITY,
)
from .faction_trigger_model import FACTION_CONDITION_FIELD


CITADEL_SIEGE_CAPABILITY = "trigger.siege.citadel_khans_dragons_combat"
CITADEL_SIEGE_KHANS_LINE = (
    "• khans — at the beginning of combat on your turn, "
    "put two +1/+1 counters on target creature you control."
)
CITADEL_SIEGE_DRAGONS_LINE = (
    "• dragons — at the beginning of combat on each opponent's turn, "
    "tap target creature that player controls."
)
CITADEL_SIEGE_ORACLE_PAIR = (CITADEL_SIEGE_KHANS_LINE, CITADEL_SIEGE_DRAGONS_LINE)

_COMMON = (
    ENTRY_DESIGNATION_CAPABILITY,
    ENTRY_FACTION_CAPABILITY,
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)


def citadel_siege_branch(faction: str):
    """Return the exact closed trigger tuple for Citadel Siege's Khans or Dragons branch."""
    chosen = {"field": FACTION_CONDITION_FIELD, "op": "eq", "value": faction}
    if faction == "Khans":
        condition = {
            "all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "step", "op": "eq", "value": "beginning_combat"},
                chosen,
            ]
        }
        effects = (
            {
                "op": "place_counters",
                "card": "$target.0",
                "counter": "+1/+1",
                "amount": 2,
                "source": "$source",
            },
        )
        target = {
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "count": 1,
            "types_any": ["creature"],
            "controller_relation": "you",
        }
        return (
            "step.begin",
            "fixed-typed-effect-step-trigger-v1",
            condition,
            effects,
            target,
            ("cr-122-counters", "cr-115-targets"),
            (
                *_COMMON,
                "counter.producer.fixed_effect",
                "target.revalidate_resolution",
                CITADEL_SIEGE_CAPABILITY,
            ),
        )
    if faction == "Dragons":
        condition = {
            "all": [
                {"field": "player", "op": "ne", "value": "$source.controller"},
                {"field": "step", "op": "eq", "value": "beginning_combat"},
                chosen,
            ]
        }
        effects = ({"op": "tap", "card": "$target.0"},)
        target = {
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "count": 1,
            "types_any": ["creature"],
            "controller_relation": "active_player",
        }
        return (
            "step.begin",
            "fixed-typed-effect-step-trigger-v1",
            condition,
            effects,
            target,
            ("tap-and-untap", "cr-115-targets"),
            (
                *_COMMON,
                "permanent.tap.effect",
                "target.revalidate_resolution",
                CITADEL_SIEGE_CAPABILITY,
            ),
        )
    raise ValueError("Unknown Khans or Dragons branch")

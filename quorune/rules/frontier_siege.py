"""Typed Khans/Dragons branch specification for Frontier Siege.

Oracle text:
- As this enchantment enters, choose Khans or Dragons.
- • Khans — At the beginning of each of your main phases, add {G}{G}.
- • Dragons — Whenever a creature you control with flying enters, you may
  have it fight target creature you don't control.

Uses the existing typed entry designation (`source_annotation.chosen_faction`),
fixed resolution mana (`mana`), and occurrence-bound optional fight
(`offer_optional_effect` + `creature_power_damage` v3 `kind="fight"`).
"""

from __future__ import annotations

from ..compiler.optional_effect_templates import (
    FIXED_OPTIONAL_EFFECT_CAPABILITY,
    FIXED_OPTIONAL_EFFECT_MECHANIC,
)
from ..creature_power_damage_model import (
    CREATURE_POWER_DAMAGE_CAPABILITY,
    CREATURE_POWER_DAMAGE_MECHANIC,
    CREATURE_POWER_DAMAGE_OPERATION,
    OCCURRENCE_POWER_DAMAGE_LKI,
    OCCURRENCE_POWER_DAMAGE_SOURCE,
    OCCURRENCE_POWER_DAMAGE_VERSION,
)
from ..entry_designations import (
    ENTRY_DESIGNATION_CAPABILITY,
    ENTRY_FACTION_CAPABILITY,
)
from .faction_trigger_model import FACTION_CONDITION_FIELD

FRONTIER_SIEGE_CAPABILITY = "trigger.siege.frontier_main_mana_and_flying_fight"

FRONTIER_SIEGE_ENTRY_LINE = "as this enchantment enters, choose khans or dragons."
FRONTIER_SIEGE_KHANS_LINE = "• khans — at the beginning of each of your main phases, add {g}{g}."
FRONTIER_SIEGE_DRAGONS_LINE = (
    "• dragons — whenever a creature you control with flying enters, "
    "you may have it fight target creature you don't control."
)

_COMMON_DEPS = (
    ENTRY_DESIGNATION_CAPABILITY,
    ENTRY_FACTION_CAPABILITY,
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    FRONTIER_SIEGE_CAPABILITY,
)


def frontier_siege_branch(faction: str):
    """Return the exact closed trigger contract for Frontier Siege's chosen faction."""
    chosen = {"field": FACTION_CONDITION_FIELD, "op": "eq", "value": faction}
    controller = "$source.controller"
    if faction == "Khans":
        condition = {
            "all": [
                {"field": "player", "op": "eq", "value": controller},
                {"field": "step", "op": "eq", "value": "main"},
                {"field": "phase", "op": "in", "value": ["precombat_main", "postcombat_main"]},
                chosen,
            ]
        }
        effects = (
            {
                "op": "mana",
                "player": "$controller",
                "color": "G",
                "amount": 2,
                "source": "$source",
            },
        )
        return (
            "step.begin",
            "fixed-typed-effect-step-trigger-v1",
            condition,
            effects,
            None,
            ("fixed-resolution-mana",),
            (
                *_COMMON_DEPS,
                "mana.production.fixed_resolution",
            ),
        )
    if faction == "Dragons":
        condition = {
            "all": [
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "controller", "op": "eq", "value": controller},
                {"field": "keywords", "op": "contains_any", "value": ["flying"]},
                chosen,
            ]
        }
        effects = (
            {
                "op": "offer_optional_effect",
                "player": "$controller",
                "effects": [
                    {
                        "op": CREATURE_POWER_DAMAGE_OPERATION,
                        "schema_version": OCCURRENCE_POWER_DAMAGE_VERSION,
                        "kind": "fight",
                        "source": OCCURRENCE_POWER_DAMAGE_SOURCE,
                        "source_lki": OCCURRENCE_POWER_DAMAGE_LKI,
                        "target": "$target.0",
                        "target_must_be_creature": True,
                    }
                ],
            },
        )
        target = {
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": ["creature"],
            "controller_relation": "opponent",
            "count": 1,
        }
        return (
            "permanent.enter",
            "fixed-typed-effect-public-zone-trigger-v1",
            condition,
            effects,
            target,
            (
                "trigger-event-normalized-zone-change",
                FIXED_OPTIONAL_EFFECT_MECHANIC,
                CREATURE_POWER_DAMAGE_MECHANIC,
                "fight",
                "cr-115-targets",
                "cr-120-damage",
            ),
            (
                *_COMMON_DEPS,
                "trigger.event.normalized_zone_change",
                "trigger.event.qualified_zone_change",
                FIXED_OPTIONAL_EFFECT_CAPABILITY,
                CREATURE_POWER_DAMAGE_CAPABILITY,
                "resolution.event_object.fixed_result",
                "damage.amount.positive",
                "damage.result.multitype_permanent",
                "target.revalidate_resolution",
            ),
        )
    raise ValueError("Unknown Khans or Dragons branch")

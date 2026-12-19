from __future__ import annotations

"""Closed source-self combat growth bodies over normalized public events."""

from . import regex_working_set as re
from typing import Any, Mapping
from .effect_template_result import CompiledEffectTemplate


SOURCE_ZONE_OBJECT = "$source.zone_object"
FIXED_SOURCE_COMBAT_GROWTH_TEMPLATE_IDS = frozenset(
    {
        "fixed-source-combat-growth-counter-v1",
        "fixed-source-combat-growth-stats-v1",
        "fixed-source-current-blocker-growth-v1",
        "fixed-source-defending-land-power-pump-v1",
    }
)

_FIXED_STATS = re.compile(
    r"(?:it|this creature) gets "
    r"(?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) until end of turn\.?",
    re.IGNORECASE,
)
_FIXED_COUNTER = re.compile(
    r"put a \+1/\+1 counter on it\.?",
    re.IGNORECASE,
)
_PER_CURRENT_BLOCKER = re.compile(
    r"(?:it|this creature) gets \+(?P<amount>[12])/\+(?P=amount) until end of turn for each creature blocking it\.",
    re.IGNORECASE,
)
_DEFENDING_LAND_POWER_PUMP = re.compile(
    r"(?:it|this creature) gets \+X/\+0 until end of turn, "
    r"where X is the number of lands defending player controls\.?",
    re.IGNORECASE,
)
_ADMITTED_BINDINGS = frozenset(
    {
        ("creature.attacks", "source_attacks"),
        ("creature.blocks", "this_creature_blocks"),
        ("creature.blocks", "source_blocks_or_becomes_blocked"),
        ("creature.blocks", "this_creature_blocks_flying"),
        ("creature.becomes_blocked", "this_creature_becomes_blocked"),
        ("damage.dealt.self", "source_combat_damage_player"),
        ("permanent.tap", "source_public_tap_state_transition"),
        ("permanent.untap", "source_public_tap_state_transition"),
    }
)



def fixed_source_combat_growth_effect_template(
    text: str,
    *,
    event: str,
    variant: str,
) -> CompiledEffectTemplate:
    """Lower one mandatory fixed self-growth body for an admitted event."""

    if (event, variant) not in _ADMITTED_BINDINGS:
        return None, (), None, ()
    normalized = text.strip()
    if (event, variant) == ("creature.becomes_blocked", "this_creature_becomes_blocked"):
        if match := _PER_CURRENT_BLOCKER.fullmatch(normalized):
            from ..rules.current_combat_blocker_count import current_blocker_bonus_instruction

            return ("fixed-source-current-blocker-growth-v1",
                    (current_blocker_bonus_instruction(int(match["amount"])),),
                    None, ("cr-611-continuous-effects",))
    if (event, variant) == ("creature.attacks", "source_attacks"):
        if _DEFENDING_LAND_POWER_PUMP.fullmatch(normalized) is not None:
            from ..rules.defending_land_power_pump import TEMPLATE, defending_land_power_pump_instruction

            return (TEMPLATE, (defending_land_power_pump_instruction(),), None, ("cr-611-continuous-effects",))
    stats = _FIXED_STATS.fullmatch(normalized)
    if stats is not None:
        power = int(stats.group("power"))
        toughness = int(stats.group("toughness"))
        if power == 0 and toughness == 0:
            return None, (), None, ()
        return (
            "fixed-source-combat-growth-stats-v1",
            (
                {
                    "op": "modify_stats_until_end_of_turn",
                    "card": SOURCE_ZONE_OBJECT,
                    "power": power,
                    "toughness": toughness,
                },
            ),
            None,
            ("cr-611-continuous-effects",),
        )
    if _FIXED_COUNTER.fullmatch(normalized) is not None:
        return (
            "fixed-source-combat-growth-counter-v1",
            (
                {
                    "op": "place_counters",
                    "card": SOURCE_ZONE_OBJECT,
                    "counter": "+1/+1",
                    "amount": 1,
                    "source": "$source",
                },
            ),
            None,
            ("cr-122-counters",),
        )
    return None, (), None, ()


__all__ = [
    "FIXED_SOURCE_COMBAT_GROWTH_TEMPLATE_IDS",
    "SOURCE_ZONE_OBJECT",
    "fixed_source_combat_growth_effect_template",
]

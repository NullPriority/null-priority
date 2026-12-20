"""Source-death intervening-if on LKI -1/-1 counters: owner draws N, each other player loses N."""
from __future__ import annotations

import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap
from ..counter_snapshot import permanent_counter_snapshot
from .effect_shape_walkers import contains_nested_key

TEMPLATE = "source-death-minus-counter-owner-draw-drain-v1"
FIELD = "source_death_minus_counter_result"
COUNT_FIELD = "source_death_minus_counters"
CAPABILITY = "trigger.death.minus_counter_owner_draw_drain"
DEPENDENCIES = (
    CAPABILITY,
    "life.change.effect",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
)
CONDITION = {"field": COUNT_FIELD, "op": "gte", "value": 1}

_BODY_RE = re.compile(
    r"When (?P<subject>.+?) dies, if it had one or more -1/-1 counters on it, "
    r"its owner draws that many cards and each other player loses that much life\.?",
    re.I,
)


def effects() -> tuple[dict, ...]:
    return (
        {"op": "draw", "player": "$context.owner", "count": 1, "private": True, FIELD: 1},
        {"op": "lose_life", "players": "$each_other_player", "amount": 1, FIELD: 1},
    )


def matches_line(material: str, *, card_name: str) -> bool:
    from .source_references import SourceReferenceSpec

    match = _BODY_RE.fullmatch(" ".join(material.split()))
    if match is None:
        return False
    subject = match["subject"].casefold()
    return subject == "this creature" or bool(card_name and SourceReferenceSpec(card_name).matches(match["subject"]))


def capture_death_context(context, occurrence):
    if occurrence.previous_counters is None:
        return context
    count = permanent_counter_snapshot(occurrence.previous_counters).get("-1/-1", 0)
    return {**context, COUNT_FIELD: count, "owner": occurrence.owner}


def runtime_dependencies(program) -> tuple[str, ...]:
    if (
        CAPABILITY not in program.capability_dependencies
        and program.provenance.get("template_id") != TEMPLATE
        and not contains_nested_key((program.effects, program.handlers), FIELD)
    ):
        return ()
    if (
        (program.event, program.active_zone) != ("creature.dies.self", "battlefield")
        or not program.ability_id.startswith("trigger:")
        or program.target_schema is not None
        or FrozenMap(program.event_condition or {}) != FrozenMap(CONDITION)
        or program.cost_schema is not None
        or program.handlers
        or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or tuple(FrozenMap(e) for e in program.effects) != tuple(FrozenMap(e) for e in effects())
    ):
        raise ValueError("Minus-counter death trigger requires its exact LKI condition and owner/other-player effects")
    return DEPENDENCIES


def bind(host, item, raw):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (
        program is None
        or item.kind not in {"triggered_ability", "triggered_ability_copy"}
        or item.context.get("currently_resolving") is not True
        or item.targets
        or not host.semantic_program_is_current_trusted(program)
        or not runtime_dependencies(program)
    ):
        raise ValueError("Minus-counter death trigger lost its original dying creature")
    count = item.context.get(COUNT_FIELD)
    owner = item.context.get("owner")
    if type(count) is not int or count < 1 or type(owner) is not str or not owner:
        return None
    if raw.get("op") == "draw":
        if FrozenMap(raw) != FrozenMap(effects()[0]):
            raise ValueError("Minus-counter death draw payload drifted")
        if owner not in host.active_seats:
            return None
        return {"op": "draw", "player": owner, "count": count, "private": True}
    if raw.get("op") == "lose_life":
        if FrozenMap(raw) != FrozenMap(effects()[1]):
            raise ValueError("Minus-counter death drain payload drifted")
        others = [seat for seat in host.apnap_order() if seat != owner]
        if not others:
            return None
        return {"op": "lose_life", "players": others, "amount": count}
    raise ValueError("Unexpected minus-counter death effect operation")

"""Runtime handler for Overseer of Vault 76's beginning-of-combat reflexive ability.

Oracle text:
"At the beginning of combat on your turn, you may remove three quest counters
from among permanents you control. When you do, put a +1/+1 counter on each
creature you control and they gain vigilance until end of turn."

Rules (CR 122.1, 603.12, 702.20, Scryfall ruling 2024-03-08):
- Optional payment: decline removes 0 counters and does NOT trigger the reflexive ability.
- Must remove EXACTLY 3 quest counters from among battlefield permanents controlled by
  the controller (cannot remove fewer, cannot remove more to multiply the effect,
  cannot remove from opponents' permanents or non-battlefield objects).
- Counter removal executes atomically via ``plan_counter_changes`` + ``commit_counter_changes``.
- Only when exactly 3 quest counters are committed does the reflexive triggered ability
  go onto the stack via ``_place_reflexive_trigger`` (CR 603.12).
- When the reflexive trigger resolves, each creature currently controlled by the
  controller receives one ``+1/+1`` counter (via ``place_counters_on_refs``) and
  gains Vigilance until end of turn (Layer 6 ``create_resolution_continuous_effect``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..continuous_effect_state import (
    create_resolution_continuous_effect,
    resolution_effect_source,
)
from ..continuous_effects import ContinuousOperation, Layer
from ..counter_placement import place_counters_on_refs
from ..counter_state import (
    CounterChange,
    commit_counter_changes,
    plan_counter_changes,
)
from ..errors import GameRuleError
from ..object_predicate import ObjectQuerySpec
from ..reflexive_trigger_model import ReflexiveTriggerProgram
from ..replacement.immutable import FrozenMap

OVERSEER_COMBAT_FIELD = "overseer_quest_reflexive_version"
OVERSEER_COMBAT_VERSION = 1
OVERSEER_COMBAT_CAPABILITY = (
    "trigger.beginning_of_combat.remove_three_quest_counters_reflexive_team_buff"
)
OVERSEER_REFLEXIVE_EFFECT_FIELD = "overseer_team_buff_reflexive_version"
OVERSEER_REFLEXIVE_EFFECT_VERSION = 1
OVERSEER_QUEST_COUNTER = "quest"
OVERSEER_QUEST_COST = 3
OVERSEER_COMBAT_EVENT = "step.begin"
OVERSEER_COMBAT_EVENT_CONDITION: dict[str, Any] = {
    "all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "beginning_combat"},
    ]
}


def overseer_combat_effect(
    *,
    removals: Mapping[str, int] | None = None,
    decline: bool = False,
) -> dict[str, Any]:
    """Build the canonical Overseer beginning-of-combat effect descriptor."""
    eff: dict[str, Any] = {
        "op": "counter",
        "card": "$source.zone_object",
        "counter": OVERSEER_QUEST_COUNTER,
        "delta": -OVERSEER_QUEST_COST,
        "source": "$source",
        OVERSEER_COMBAT_FIELD: OVERSEER_COMBAT_VERSION,
    }
    if decline:
        eff["decline"] = True
    elif removals is not None:
        eff["removals"] = dict(removals)
    return eff


def overseer_reflexive_child_program() -> ReflexiveTriggerProgram:
    """Return the canonical CR 603.12 reflexive consequence program."""
    return ReflexiveTriggerProgram(
        effects=(
            FrozenMap(
                {
                    "op": "counter",
                    "card": "$source.zone_object",
                    "counter": "+1/+1",
                    "delta": 1,
                    "source": "$source",
                    OVERSEER_REFLEXIVE_EFFECT_FIELD: OVERSEER_REFLEXIVE_EFFECT_VERSION,
                }
            ),
        ),
        target_schema=None,
        mechanic_ids=(
            "cr-122-counters",
            "cr-603-12-reflexive-triggered-ability",
            "cr-702-20-vigilance",
        ),
    )


@dataclass(frozen=True, slots=True)
class OverseerQuestRemovalIntent:
    actor: str
    source_ref: str
    reason: str
    removals: tuple[tuple[str, int], ...] | None  # None => decline


@dataclass(frozen=True, slots=True)
class OverseerTeamBuffIntent:
    actor: str
    source_ref: str
    reason: str


def _validate_removals_param(value: Any) -> tuple[tuple[str, int], ...] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError("Overseer quest counter removals must be a mapping of ref -> count")
    cleaned: list[tuple[str, int]] = []
    for ref, qty in value.items():
        if type(ref) is not str or not ref.strip():
            raise ValueError("Overseer removal target ref must be a non-empty string")
        if type(qty) is not int or qty < 0:
            raise ValueError(f"Overseer removal count for {ref!r} must be a non-negative integer")
        if qty > 0:
            cleaned.append((ref, qty))
    return tuple(sorted(cleaned))


def apply_overseer_effect(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> dict[str, Any]:
    """Dispatch Overseer parent payment or reflexive team-buff through DomainEffectIntent."""
    del operation
    if OVERSEER_REFLEXIVE_EFFECT_FIELD in effect:
        version = effect.get(OVERSEER_REFLEXIVE_EFFECT_FIELD)
        if type(version) is not int or version != OVERSEER_REFLEXIVE_EFFECT_VERSION:
            raise GameRuleError("Unsupported Overseer reflexive buff version")
        allowed = {"op", "card", "counter", "delta", "source", OVERSEER_REFLEXIVE_EFFECT_FIELD, "reason", "_runtime_source"}
        if set(effect) - allowed:
            raise GameRuleError("Overseer reflexive buff has unexpected fields")
        if (
            effect.get("op") != "counter"
            or effect.get("counter") != "+1/+1"
            or type(effect.get("delta")) is not int
            or effect.get("delta") != 1
        ):
            raise GameRuleError("Overseer reflexive buff descriptor is malformed")
        intent = OverseerTeamBuffIntent(
            actor=actor,
            source_ref=str(effect.get("source") or ""),
            reason=reason,
        )
        return commit_overseer_team_buff(host, intent)

    version = effect.get(OVERSEER_COMBAT_FIELD)
    if type(version) is not int or version != OVERSEER_COMBAT_VERSION:
        raise GameRuleError("Unsupported Overseer beginning-of-combat version")
    allowed = {
        "op",
        "card",
        "counter",
        "delta",
        "source",
        OVERSEER_COMBAT_FIELD,
        "removals",
        "decline",
        "reason",
        "_runtime_source",
    }
    if set(effect) - allowed:
        raise GameRuleError("Overseer beginning-of-combat effect has unexpected fields")
    if (
        effect.get("op") != "counter"
        or effect.get("counter") != OVERSEER_QUEST_COUNTER
        or type(effect.get("delta")) is not int
        or effect.get("delta") != -OVERSEER_QUEST_COST
    ):
        raise GameRuleError("Overseer beginning-of-combat requires removing exactly 3 quest counters")
    decline = effect.get("decline", False)
    if type(decline) is not bool:
        raise GameRuleError("Overseer decline flag must be a bool")
    if decline and effect.get("removals") is not None:
        raise GameRuleError("Overseer effect cannot specify both decline=True and removals")
    try:
        removals = None if decline else _validate_removals_param(effect.get("removals"))
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    intent = OverseerQuestRemovalIntent(
        actor=actor,
        source_ref=str(effect.get("source") or ""),
        reason=reason,
        removals=removals,
    )
    return commit_overseer_quest_removal(host, intent)


def lower_overseer_effect(effect: Mapping[str, Any], context: Any) -> OverseerQuestRemovalIntent | OverseerTeamBuffIntent:
    """Validate and lower either the parent payment effect or reflexive team-buff effect."""
    if OVERSEER_REFLEXIVE_EFFECT_FIELD in effect:
        version = effect.get(OVERSEER_REFLEXIVE_EFFECT_FIELD)
        if type(version) is not int or version != OVERSEER_REFLEXIVE_EFFECT_VERSION:
            raise ValueError("Unsupported Overseer reflexive buff version")
        allowed = {"op", "card", "counter", "amount", "source", OVERSEER_REFLEXIVE_EFFECT_FIELD, "reason", "_runtime_source"}
        if set(effect) - allowed:
            raise ValueError("Overseer reflexive buff has unexpected fields")
        if (
            effect.get("op") != "remove_counters"
            or effect.get("counter") != "+1/+1"
            or type(effect.get("amount")) is not int
            or effect.get("amount") != 1
        ):
            raise ValueError("Overseer reflexive buff descriptor is malformed")
        source_ref = str(effect.get("source") or "")
        return OverseerTeamBuffIntent(
            actor=context.actor,
            source_ref=source_ref,
            reason=context.default_reason,
        )

    version = effect.get(OVERSEER_COMBAT_FIELD)
    if type(version) is not int or version != OVERSEER_COMBAT_VERSION:
        raise ValueError("Unsupported Overseer beginning-of-combat version")
    allowed = {
        "op",
        "card",
        "counter",
        "amount",
        "source",
        OVERSEER_COMBAT_FIELD,
        "removals",
        "decline",
        "reason",
        "_runtime_source",
    }
    if set(effect) - allowed:
        raise ValueError("Overseer beginning-of-combat effect has unexpected fields")
    if (
        effect.get("op") != "remove_counters"
        or effect.get("counter") != OVERSEER_QUEST_COUNTER
        or type(effect.get("amount")) is not int
        or effect.get("amount") != OVERSEER_QUEST_COST
    ):
        raise ValueError("Overseer beginning-of-combat requires removing exactly 3 quest counters")
    decline = effect.get("decline", False)
    if type(decline) is not bool:
        raise ValueError("Overseer decline flag must be a bool")
    if decline and effect.get("removals") is not None:
        raise ValueError("Overseer effect cannot specify both decline=True and removals")
    removals = None if decline else _validate_removals_param(effect.get("removals"))
    source_ref = str(effect.get("source") or "")
    return OverseerQuestRemovalIntent(
        actor=context.actor,
        source_ref=source_ref,
        reason=context.default_reason,
        removals=removals,
    )


def _controlled_quest_permanents(host: Any, actor: str) -> list[tuple[Any, int]]:
    results: list[tuple[Any, int]] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != actor:
            continue
        qty = int((card.counters or {}).get(OVERSEER_QUEST_COUNTER, 0))
        if qty > 0:
            results.append((card, qty))
    results.sort(key=lambda pair: pair[0].object_id)
    return results


def _resolve_battlefield_ref(host: Any, ref: str) -> Any | None:
    for card in host.state.cards.values():
        if card.ref == ref and card.zone == "battlefield" and not card.phased_out:
            return card
    return None


def commit_overseer_quest_removal(host: Any, intent: OverseerQuestRemovalIntent) -> dict[str, Any]:
    """Validate optional 3-quest-counter removal and enqueue reflexive trigger (CR 603.12)."""
    from .reflexive_triggers import _place_reflexive_trigger

    actor = intent.actor
    if actor not in host.active_seats:
        raise GameRuleError("Overseer of Vault 76 requires an active controller")
    stack = host.state.stack
    parent = stack[-1] if stack else None
    if (
        parent is None
        or parent.controller != actor
        or parent.kind != "triggered_ability"
        or parent.context.get("currently_resolving") is not True
    ):
        raise GameRuleError("Overseer of Vault 76 requires its resolving beginning-of-combat trigger")
    if parent.context.get("event") != OVERSEER_COMBAT_EVENT:
        raise GameRuleError("Overseer of Vault 76 triggers only at beginning of combat")
    if parent.context.get("step") != "beginning_combat" or parent.context.get("player") != actor:
        raise GameRuleError("Overseer of Vault 76 triggers only at beginning of combat on your turn")

    # Optional decline: no counters removed, no reflexive trigger placed.
    if intent.removals is None:
        return {"paid": False, "removed": {}, "reflexive_ref": None}

    if not intent.removals:
        return {"paid": False, "removed": {}, "reflexive_ref": None}

    changes: list[CounterChange] = []
    removed_by_ref: dict[str, int] = {}
    total = 0
    seen_ids: set[str] = set()
    for ref, qty in intent.removals:
        card = _resolve_battlefield_ref(host, ref)
        if card is None:
            raise GameRuleError(f"Permanent {ref!r} is not on the battlefield")
        if card.object_id in seen_ids:
            raise GameRuleError(f"Duplicate permanent {ref!r} in quest counter removal")
        seen_ids.add(card.object_id)
        if card.controller != actor:
            raise GameRuleError(f"Cannot remove quest counters from opponent's permanent {ref!r}")
        available = int((card.counters or {}).get(OVERSEER_QUEST_COUNTER, 0))
        if qty > available:
            raise GameRuleError(
                f"Permanent {ref!r} only has {available} quest counter(s), cannot remove {qty}"
            )
        changes.append(CounterChange("permanent", card.object_id, OVERSEER_QUEST_COUNTER, -qty))
        removed_by_ref[ref] = qty
        total += qty

    if total != OVERSEER_QUEST_COST:
        raise GameRuleError(
            f"Overseer of Vault 76 requires removing exactly {OVERSEER_QUEST_COST} quest counters (not {total})"
        )

    plan = plan_counter_changes(host, tuple(changes))
    transitions = commit_counter_changes(host, plan)
    for transition in transitions:
        card = host.state.cards[transition.subject_id]
        host._log(
            actor,
            "permanent.counter",
            f"{card.ref} removed {-transition.applied_delta} quest counter(s).",
            {
                "object": card.ref,
                "counter": OVERSEER_QUEST_COUNTER,
                "delta": transition.applied_delta,
                "before": transition.before,
                "after": transition.after,
                "reason": intent.reason,
            },
            importance=1,
            changed_objects=[card.object_id],
        )

    reflexive_ref = _place_reflexive_trigger(
        host,
        parent,
        overseer_reflexive_child_program(),
    )
    return {
        "paid": True,
        "removed": removed_by_ref,
        "reflexive_ref": reflexive_ref,
    }


def _controlled_creatures(host: Any, actor: str) -> list[Any]:
    creatures: list[Any] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != actor:
            continue
        data = host._effective_card_data(card)
        types, _subtypes, _supertypes = host._type_parts(str(data.get("type_line") or ""))
        if "creature" in types:
            creatures.append(card)
    creatures.sort(key=lambda c: c.object_id)
    return creatures


def commit_overseer_team_buff(host: Any, intent: OverseerTeamBuffIntent) -> dict[str, Any]:
    """Resolve Overseer's reflexive trigger: +1/+1 counter and vigilance EOT to each controlled creature."""
    actor = intent.actor
    if actor not in host.active_seats:
        raise GameRuleError("Overseer reflexive buff requires an active controller")
    stack = host.state.stack
    item = stack[-1] if stack else None
    if (
        item is None
        or item.controller != actor
        or item.kind != "triggered_ability"
        or item.context.get("event") != "trigger.reflexive"
        or not item.context.get("reflexive_parent")
        or item.context.get("currently_resolving") is not True
    ):
        raise GameRuleError("Overseer reflexive buff requires its original resolving reflexive trigger")

    creatures = _controlled_creatures(host, actor)
    if not creatures:
        return {"buffed_refs": (), "vigilance_refs": ()}

    refs = tuple(card.ref for card in creatures)
    place_counters_on_refs(
        host,
        actor=actor,
        object_refs=refs,
        counter_name="+1/+1",
        amount=1,
        reason=intent.reason or "Overseer of Vault 76",
        source_ref=intent.source_ref or None,
        effect_generated=True,
    )

    source_card = host.state.cards.get(item.source_object_id) if item.source_object_id else None
    effect_source = resolution_effect_source(
        host,
        {},
        fallback_card=source_card or creatures[0],
    )
    create_resolution_continuous_effect(
        host,
        source=effect_source,
        targets=tuple(creatures),
        layer=Layer.ABILITY,
        sublayer="6",
        operations=(ContinuousOperation("add_ability", "Vigilance"),),
    )
    for card in creatures:
        host._log(
            actor,
            "permanent.keyword",
            f"{card.ref} gained Vigilance until end of turn.",
            {"object": card.ref, "keyword": "Vigilance", "reason": intent.reason},
            importance=1,
            changed_objects=[card.object_id],
        )
    return {"buffed_refs": refs, "vigilance_refs": refs}

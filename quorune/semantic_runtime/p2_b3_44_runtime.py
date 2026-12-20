"""Stage B runtime handlers, binders, and intents for P2 Batch ``p2-b3-44`` (``p2-sb-104``).

Covers 2 single-card bundles:
1. Crystalline Giant (``49a46cfa-f2e9-4718-a6cb-47dbb0792b56``, ``{3}`` Artifact Creature — Giant 3/3)
   - At the beginning of combat on your turn, choose a kind of counter at random
     that this creature doesn't have on it from among flying, first strike,
     deathtouch, hexproof, lifelink, menace, reach, trample, vigilance, and +1/+1.
     Put a counter of that kind on this creature.
2. Declaration in Stone (``49554441-bb48-4829-b8d6-55e687a6c2e2``, ``{1}{W}`` Sorcery)
   - Exile target creature and all other creatures its controller controls with
     the same name as that creature. That player investigates for each nontoken
     creature exiled this way.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from random import Random
from typing import Any

from ..characteristic_evaluation import type_parts
from ..model import CardInstance, Event, StackItem
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

CRYSTALLINE_GIANT_NAME = "Crystalline Giant"
CRYSTALLINE_GIANT_ORACLE_ID = "49a46cfa-f2e9-4718-a6cb-47dbb0792b56"
CRYSTALLINE_GIANT_OP = "p2_b3_44_crystalline_giant_combat_counter"
CRYSTALLINE_GIANT_TEMPLATE_ID = "p2-b3-44-crystalline-giant-combat-counter-v1"
CRYSTALLINE_GIANT_CAPABILITY = "trigger.beginning_of_combat.crystalline_giant_random_counter"
CRYSTALLINE_GIANT_DEPS: tuple[str, ...] = (
    "trigger.placement.apnap",
)
CRYSTALLINE_GIANT_COUNTER_POOL: tuple[str, ...] = (
    "flying",
    "first strike",
    "deathtouch",
    "hexproof",
    "lifelink",
    "menace",
    "reach",
    "trample",
    "vigilance",
    "+1/+1",
)

DECLARATION_IN_STONE_NAME = "Declaration in Stone"
DECLARATION_IN_STONE_ORACLE_ID = "49554441-bb48-4829-b8d6-55e687a6c2e2"
DECLARATION_IN_STONE_OP = "p2_b3_44_declaration_in_stone_resolve"
DECLARATION_IN_STONE_TEMPLATE_ID = "p2-b3-44-declaration-in-stone-resolve-v1"
DECLARATION_IN_STONE_CAPABILITY = "spell.declaration_in_stone.exile_same_name_and_investigate"
DECLARATION_IN_STONE_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
)
DECLARATION_IN_STONE_TARGET_HANDLER_ID = "choice.p2-b3-44.declaration-in-stone-target.v1"

P2_B3_44_OPS = frozenset({
    CRYSTALLINE_GIANT_OP,
    DECLARATION_IN_STONE_OP,
})

P2_B3_44_CAPABILITIES: tuple[str, ...] = (
    CRYSTALLINE_GIANT_CAPABILITY,
    DECLARATION_IN_STONE_CAPABILITY,
)

P2_B3_44_ORACLE_IDS: dict[str, str] = {
    CRYSTALLINE_GIANT_NAME: CRYSTALLINE_GIANT_ORACLE_ID,
    DECLARATION_IN_STONE_NAME: DECLARATION_IN_STONE_ORACLE_ID,
}

_REMINDER_RE = re.compile(r"\([^)]*\)")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _strip_reminder_text(text: str) -> str:
    return _REMINDER_RE.sub("", text or "").strip()


def _emit_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, details)
        return
    state = sink.state
    seq = int(getattr(state, "event_sequence", 0)) + 1
    if hasattr(state, "event_sequence"):
        state.event_sequence = seq
    event = Event(
        code=code,
        summary=summary,
        details=details,
        turn_sequence=int(getattr(state, "turn_sequence", 1)),
    )
    if hasattr(state, "events") and isinstance(state.events, list):
        state.events.append(event)


def _find_card_by_object_id(sink: Any, object_id: str | None) -> CardInstance | None:
    if not object_id:
        return None
    card = sink.state.cards.get(str(object_id))
    return card if card is not None else None


def _find_card_by_ref(sink: Any, ref: str | None) -> CardInstance | None:
    if not ref:
        return None
    target = str(ref)
    for card in sink.state.cards.values():
        if card.ref == target:
            return card
    return None


def _is_creature_p2_b3_44(host: Any, card: CardInstance) -> bool:
    if card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    type_line = ""
    if hasattr(host, "effective_type_line"):
        try:
            type_line = str(host.effective_type_line(card) or "")
        except Exception:
            type_line = ""
    if not type_line and hasattr(host, "card_db"):
        try:
            rec = host.card_db.lookup(card.printed_name)
            type_line = str(getattr(rec, "type_line", "") or "")
        except Exception:
            type_line = ""
    if not type_line:
        type_line = str(getattr(card, "type_line", "") or "")
    types, _, _ = type_parts(type_line)
    return "creature" in types


def _effective_name_p2_b3_44(host: Any, card: CardInstance) -> str:
    """Return the creature's current name, or ``""`` for face-down/nameless objects (CR 201.2a)."""
    if getattr(card, "face_down", False):
        return ""
    if hasattr(host, "effective_name"):
        try:
            name = host.effective_name(card)
            if name is not None:
                return str(name)
        except Exception:
            pass
    return str(getattr(card, "printed_name", "") or "")


def missing_crystalline_giant_counters(card: CardInstance) -> tuple[str, ...]:
    """Return the ordered tuple of counter kinds from Crystalline Giant's pool not yet on ``card``."""
    counters = getattr(card, "counters", None) or {}
    return tuple(
        kind
        for kind in CRYSTALLINE_GIANT_COUNTER_POOL
        if int(counters.get(kind, 0)) <= 0
    )


def eligible_declaration_in_stone_targets(host: Any) -> tuple[CardInstance, ...]:
    """Return all non-phased-out creatures on the battlefield eligible for Declaration in Stone."""
    out: list[CardInstance] = []
    for card in host.state.cards.values():
        if _is_creature_p2_b3_44(host, card):
            out.append(card)
    out.sort(key=lambda c: (str(c.controller), str(c.object_id)))
    return tuple(out)


def matching_declaration_in_stone_creatures(
    host: Any,
    target: CardInstance,
) -> tuple[CardInstance, ...]:
    """Return ``target`` and every other creature its controller controls with the same name.

    Under CR 201.2a, a nameless (face-down) creature has no same name as any other
    creature, so only ``target`` itself is returned in that case.
    """
    target_controller = str(target.controller)
    target_name = _effective_name_p2_b3_44(host, target)
    matched: list[CardInstance] = []
    for card in host.state.cards.values():
        if card.object_id == target.object_id:
            if _is_creature_p2_b3_44(host, card):
                matched.append(card)
            continue
        if not target_name:
            continue
        if str(card.controller) != target_controller:
            continue
        if not _is_creature_p2_b3_44(host, card):
            continue
        if _effective_name_p2_b3_44(host, card) == target_name:
            matched.append(card)
    matched.sort(key=lambda c: (0 if c.object_id == target.object_id else 1, str(c.object_id)))
    return tuple(matched)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CrystallineGiantCombatCounterIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None = None
    source_ref: str | None = None
    reason: str = f"{CRYSTALLINE_GIANT_NAME} beginning of combat counter"


@dataclass(frozen=True, slots=True)
class DeclarationInStoneResolveIntent:
    actor: str
    stack_ref: str
    target_object_id: str | None = None
    target_ref: str | None = None
    reason: str = f"{DECLARATION_IN_STONE_NAME} resolve"


P2_B3_44_INTENT_TYPES = (
    CrystallineGiantCombatCounterIntent,
    DeclarationInStoneResolveIntent,
)


# ---------------------------------------------------------------------------
# Trigger queueing helper
# ---------------------------------------------------------------------------

def queue_crystalline_giant_combat_trigger(
    sink: Any,
    source_card: CardInstance,
    *,
    active_seat: str | None = None,
) -> StackItem | None:
    """Queue Crystalline Giant's beginning-of-combat trigger on its controller's turn."""
    state = sink.state
    if source_card.zone != "battlefield" or getattr(source_card, "phased_out", False):
        return None
    controller = str(source_card.controller)
    turn_player = active_seat
    if turn_player is None and hasattr(state, "active_player"):
        turn_player = str(state.active_player)
    elif turn_player is None and hasattr(state, "turn_order") and hasattr(state, "active_player_idx"):
        turn_player = str(state.turn_order[state.active_player_idx])
    if turn_player is not None and turn_player != controller:
        return None
    seq = len(state.stack) + len(state.events) + 1
    item = StackItem(
        stack_id=f"stk:{seq}",
        ref=f"s:{seq}",
        kind="trigger",
        controller=controller,
        card_object_id=None,
        label=f"{CRYSTALLINE_GIANT_NAME} — Beginning of combat counter",
        source_object_id=source_card.object_id,
        context={
            "op": CRYSTALLINE_GIANT_OP,
            "p2_b3_44_version": 1,
            "controller": controller,
            "source_object_id": source_card.object_id,
            "source_ref": source_card.ref,
            "template_id": CRYSTALLINE_GIANT_TEMPLATE_ID,
        },
    )
    state.stack.append(item)
    return item


# ---------------------------------------------------------------------------
# Binding
# ---------------------------------------------------------------------------

def bind_p2_b3_44_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_44_OPS:
        return None
    if raw_effect.get("p2_b3_44_version") != 1:
        raise ValueError(f"{op} requires p2_b3_44_version == 1")
    if item.controller not in host.state.players or not host.state.players[item.controller].in_game:
        raise ValueError(f"{op} requires an active controller")

    context = getattr(item, "context", None) or {}

    if op == CRYSTALLINE_GIANT_OP:
        source_oid = (
            raw_effect.get("source_object_id")
            or context.get("source_object_id")
            or getattr(item, "source_object_id", None)
        )
        source_ref = raw_effect.get("source_ref") or context.get("source_ref")
        return {
            "op": CRYSTALLINE_GIANT_OP,
            "p2_b3_44_version": 1,
            "player": item.controller,
            "controller": item.controller,
            "stack_ref": item.ref,
            "source_object_id": str(source_oid) if source_oid else None,
            "source_ref": str(source_ref) if source_ref else None,
        }

    if op == DECLARATION_IN_STONE_OP:
        target_oid = raw_effect.get("target_object_id") or context.get("target_object_id")
        target_ref = raw_effect.get("target_ref") or context.get("target_ref")
        if not target_oid and not target_ref:
            targets = getattr(item, "targets", None) or ()
            if targets:
                first_target = targets[0]
                if isinstance(first_target, str):
                    target_ref = first_target
                elif isinstance(first_target, Mapping):
                    target_oid = first_target.get("object_id") or target_oid
                    target_ref = first_target.get("ref") or target_ref
        eligible = eligible_declaration_in_stone_targets(host)
        return {
            "op": DECLARATION_IN_STONE_OP,
            "p2_b3_44_version": 1,
            "player": item.controller,
            "controller": item.controller,
            "stack_ref": item.ref,
            "target_object_id": str(target_oid) if target_oid else None,
            "target_ref": str(target_ref) if target_ref else None,
            "eligible_refs": tuple(c.ref for c in eligible),
            "eligible_object_ids": tuple(c.object_id for c in eligible),
        }

    return None


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def execute_p2_b3_44_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, CrystallineGiantCombatCounterIntent):
        return intent.actor, _execute_crystalline_giant_intent(sink, intent)
    if isinstance(intent, DeclarationInStoneResolveIntent):
        return intent.actor, _execute_declaration_in_stone_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b3_44 intent {type(intent).__name__}")


def _execute_crystalline_giant_intent(
    sink: Any,
    intent: CrystallineGiantCombatCounterIntent,
) -> dict[str, Any]:
    card = _find_card_by_object_id(sink, intent.source_object_id) or _find_card_by_ref(
        sink, intent.source_ref
    )
    if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
        _emit_event(
            sink,
            intent.actor,
            "p2_b3_44.crystalline_giant.no_source",
            f"{CRYSTALLINE_GIANT_NAME} is no longer on the battlefield; no counter placed.",
            {
                "player": intent.actor,
                "stack_ref": intent.stack_ref,
                "source_object_id": intent.source_object_id,
                "source_ref": intent.source_ref,
                "chosen_counter": None,
                "reason": intent.reason,
            },
        )
        return {
            "source_absent": True,
            "chosen_counter": None,
            "remaining_pool_before": (),
            "remaining_pool_after": (),
        }

    missing = missing_crystalline_giant_counters(card)
    if not missing:
        _emit_event(
            sink,
            intent.actor,
            "p2_b3_44.crystalline_giant.pool_exhausted",
            f"{card.printed_name} already has all 10 counter kinds; no counter placed.",
            {
                "player": intent.actor,
                "stack_ref": intent.stack_ref,
                "source_object_id": card.object_id,
                "source_ref": card.ref,
                "chosen_counter": None,
                "reason": intent.reason,
            },
        )
        return {
            "source_absent": False,
            "chosen_counter": None,
            "remaining_pool_before": (),
            "remaining_pool_after": (),
        }

    state = sink.state
    seed = getattr(getattr(state, "config", None), "seed", 0)
    revision = int(getattr(state, "revision", 0))
    event_seq = int(getattr(state, "event_sequence", 0))
    rng = Random(
        f"{seed}|p2_b3_44:crystalline_giant:v1|"
        f"{revision}|{event_seq}|{intent.actor}|{intent.stack_ref}|{card.object_id}|{missing}"
    )
    chosen = rng.choice(missing)
    prev = int(card.counters.get(chosen, 0))
    card.counters[chosen] = prev + 1
    remaining_after = tuple(k for k in missing if k != chosen)

    _emit_event(
        sink,
        intent.actor,
        "p2_b3_44.crystalline_giant.counter_added",
        f"{card.printed_name} gains a {chosen} counter.",
        {
            "player": intent.actor,
            "stack_ref": intent.stack_ref,
            "source_object_id": card.object_id,
            "source_ref": card.ref,
            "chosen_counter": chosen,
            "counter_count": prev + 1,
            "remaining_pool_before": missing,
            "remaining_pool_after": remaining_after,
            "reason": intent.reason,
        },
    )
    return {
        "source_absent": False,
        "chosen_counter": chosen,
        "counter_count": prev + 1,
        "remaining_pool_before": missing,
        "remaining_pool_after": remaining_after,
    }


def _execute_declaration_in_stone_intent(
    sink: Any,
    intent: DeclarationInStoneResolveIntent,
) -> dict[str, Any]:
    target = _find_card_by_object_id(sink, intent.target_object_id) or _find_card_by_ref(
        sink, intent.target_ref
    )
    if target is None or not _is_creature_p2_b3_44(sink, target):
        _emit_event(
            sink,
            intent.actor,
            "p2_b3_44.declaration_in_stone.fizzled",
            f"{DECLARATION_IN_STONE_NAME} fizzles (target is no longer a creature on the battlefield).",
            {
                "player": intent.actor,
                "stack_ref": intent.stack_ref,
                "target_object_id": intent.target_object_id,
                "target_ref": intent.target_ref,
                "exiled_refs": (),
                "nontoken_exiled_count": 0,
                "clues_created": (),
                "reason": intent.reason,
            },
        )
        return {
            "fizzled": True,
            "target_controller": None,
            "target_name": None,
            "exiled_object_ids": (),
            "exiled_refs": (),
            "nontoken_exiled_count": 0,
            "clues_created": (),
        }

    target_controller = str(target.controller)
    target_name = _effective_name_p2_b3_44(sink, target)
    to_exile = matching_declaration_in_stone_creatures(sink, target)

    exiled_object_ids: list[str] = []
    exiled_refs: list[str] = []
    nontoken_exiled_count = 0

    from ..effect_runtime.objects_stack_and_tokens import _record_and_dispatch_investigate
    from ..fixed_token_production import clue_token_effect
    from ..token_creation import create_tokens
    from ..zone_transitions import ZoneTransitionOwner

    zone_owner = ZoneTransitionOwner(sink)
    for creature in to_exile:
        is_token = bool(getattr(creature, "is_token", False))
        oid = creature.object_id
        ref = creature.ref
        owner = creature.owner
        moved = zone_owner.move_card(
            oid,
            "exile",
            controller=owner,
            exiling_controller=intent.actor,
            reason=intent.reason,
        )
        if getattr(moved, "zone", None) == "exile":
            exiled_object_ids.append(oid)
            exiled_refs.append(ref)
            if not is_token:
                nontoken_exiled_count += 1

    clues_created: tuple[str, ...] = ()
    if nontoken_exiled_count > 0:
        clue = clue_token_effect(nontoken_exiled_count)
        clues_created = tuple(
            create_tokens(
                sink,
                target_controller,
                name=str(clue["name"]),
                quantity=nontoken_exiled_count,
                tapped=False,
                characteristics=dict(clue["characteristics"]),
                reason=f"{intent.reason} (investigate)",
            )
        )
        _record_and_dispatch_investigate(
            sink,
            controller=target_controller,
            count=nontoken_exiled_count,
            reason=f"{intent.reason} (investigate)",
        )

    _emit_event(
        sink,
        intent.actor,
        "p2_b3_44.declaration_in_stone.resolved",
        f"{DECLARATION_IN_STONE_NAME} exiled {len(exiled_object_ids)} creature(s); {target_controller} investigates {nontoken_exiled_count} time(s).",
        {
            "player": intent.actor,
            "stack_ref": intent.stack_ref,
            "target_controller": target_controller,
            "target_name": target_name,
            "exiled_object_ids": tuple(exiled_object_ids),
            "exiled_refs": tuple(exiled_refs),
            "nontoken_exiled_count": nontoken_exiled_count,
            "clues_created": clues_created,
            "reason": intent.reason,
        },
    )
    return {
        "fizzled": False,
        "target_controller": target_controller,
        "target_name": target_name,
        "exiled_object_ids": tuple(exiled_object_ids),
        "exiled_refs": tuple(exiled_refs),
        "nontoken_exiled_count": nontoken_exiled_count,
        "clues_created": clues_created,
    }


__all__ = [
    "CRYSTALLINE_GIANT_CAPABILITY",
    "CRYSTALLINE_GIANT_COUNTER_POOL",
    "CRYSTALLINE_GIANT_DEPS",
    "CRYSTALLINE_GIANT_NAME",
    "CRYSTALLINE_GIANT_OP",
    "CRYSTALLINE_GIANT_ORACLE_ID",
    "CRYSTALLINE_GIANT_TEMPLATE_ID",
    "CrystallineGiantCombatCounterIntent",
    "DECLARATION_IN_STONE_CAPABILITY",
    "DECLARATION_IN_STONE_DEPS",
    "DECLARATION_IN_STONE_NAME",
    "DECLARATION_IN_STONE_OP",
    "DECLARATION_IN_STONE_ORACLE_ID",
    "DECLARATION_IN_STONE_TARGET_HANDLER_ID",
    "DECLARATION_IN_STONE_TEMPLATE_ID",
    "DeclarationInStoneResolveIntent",
    "P2_B3_44_CAPABILITIES",
    "P2_B3_44_INTENT_TYPES",
    "P2_B3_44_OPS",
    "P2_B3_44_ORACLE_IDS",
    "bind_p2_b3_44_effect",
    "eligible_declaration_in_stone_targets",
    "execute_p2_b3_44_intent",
    "matching_declaration_in_stone_creatures",
    "missing_crystalline_giant_counters",
    "queue_crystalline_giant_combat_trigger",
]

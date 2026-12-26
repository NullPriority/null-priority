"""Consolidated P2 Stage B runtime module: static_control_03_runtime.

Bundles: p2_b3_29_runtime, p2_b3_40_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
import re

from ..characteristic_evaluation import card_type_parts as _card_type_parts, type_parts
from ..rules.p2_host_helpers import lookup_card_by_ref


def _find_card(host: Any, ref: str | None) -> Any | None:
    return lookup_card_by_ref(host, ref, unwrap_state=True, direct_lookup=True)
from .context import card_has_semantic_capability, SemanticNodeError


# === p2_b3_29_runtime ===
# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

UNBREATHING_HORDE_ORACLE_ID = "e6cd9203-e4d3-4d9f-b59f-4e454fc5a477"
UNBREATHING_HORDE_NAME = "Unbreathing Horde"
UNBREATHING_HORDE_ETB_TEMPLATE_ID = "p2-b3-29-unbreathing-horde-etb-counters-v1"
UNBREATHING_HORDE_PREVENT_TEMPLATE_ID = "p2-b3-29-unbreathing-horde-damage-prevention-v1"
UNBREATHING_HORDE_ETB_CAPABILITY = "replacement.entry.unbreathing_horde_zombie_counters"
UNBREATHING_HORDE_PREVENT_CAPABILITY = "replacement.damage.unbreathing_horde_prevent_and_remove_counter"
UNBREATHING_HORDE_ETB_OP = "p2_b3_29_unbreathing_horde_entry_counters"
UNBREATHING_HORDE_PREVENT_OP = "p2_b3_29_unbreathing_horde_prevent_damage"

UNLICENSED_DISINTEGRATION_ORACLE_ID = "eaa2ff39-c3cf-428b-a2f1-a6a99a2c806b"
UNLICENSED_DISINTEGRATION_NAME = "Unlicensed Disintegration"
UNLICENSED_DISINTEGRATION_TEMPLATE_ID = "p2-b3-29-unlicensed-disintegration-v1"
UNLICENSED_DISINTEGRATION_CAPABILITY = "spell.unlicensed_disintegration.destroy_and_conditional_damage"
UNLICENSED_DISINTEGRATION_OP = "p2_b3_29_unlicensed_disintegration"
UNLICENSED_DISINTEGRATION_DAMAGE = 3

P2_B3_29_OPS: frozenset[str] = frozenset({
    UNBREATHING_HORDE_ETB_OP,
    UNBREATHING_HORDE_PREVENT_OP,
    UNLICENSED_DISINTEGRATION_OP,
})

# ---------------------------------------------------------------------------
# Characteristic helpers
# ---------------------------------------------------------------------------




def _is_zombie(host: Any, card: Any) -> bool:
    _, subtypes, _ = _card_type_parts(host, card)
    return "zombie" in subtypes


def _is_creature(host: Any, card: Any) -> bool:
    types, _, _ = _card_type_parts(host, card)
    return "creature" in types


def _is_artifact(host: Any, card: Any) -> bool:
    types, _, _ = _card_type_parts(host, card)
    return "artifact" in types


def _is_card_object(card: Any) -> bool:
    return getattr(card, "object_kind", "card") == "card" and not getattr(card, "is_token", False)


def controller_controls_artifact(host: Any, controller: str) -> bool:
    """Return True if ``controller`` controls any non-phased-out Artifact permanent."""
    for card in host.state.cards.values():
        if card.zone != "battlefield" or getattr(card, "phased_out", False):
            continue
        if card.controller != controller:
            continue
        if _is_artifact(host, card):
            return True
    return False


# ---------------------------------------------------------------------------
# Unbreathing Horde helpers
# ---------------------------------------------------------------------------


def compute_unbreathing_horde_entry_counters(
    host: Any,
    entering_card: Any,
    controller: str,
) -> int:
    """Count other Zombies ``controller`` controls plus Zombie cards in their graveyard."""
    entering_oid = getattr(entering_card, "object_id", None)
    count = 0

    for card in host.state.cards.values():
        if card.zone == "battlefield":
            if getattr(card, "phased_out", False):
                continue
            if card.controller != controller:
                continue
            if entering_oid is not None and card.object_id == entering_oid:
                continue
            if _is_zombie(host, card):
                count += 1
        elif card.zone == "graveyard":
            if card.owner != controller:
                continue
            if not _is_card_object(card):
                continue
            if _is_zombie(host, card):
                count += 1

    return count


def apply_unbreathing_horde_entry_counters(
    sink: Any,
    entering_card: Any,
    controller: str,
) -> int:
    """Place +1/+1 counters on Unbreathing Horde as it enters the battlefield."""
    count = compute_unbreathing_horde_entry_counters(sink, entering_card, controller)
    if count <= 0:
        return 0
    existing = int(entering_card.counters.get("+1/+1", 0))
    entering_card.counters["+1/+1"] = existing + count
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            controller,
            "counter.add",
            f"{UNBREATHING_HORDE_NAME} enters with {count} +1/+1 counter(s).",
            {
                "object": entering_card.ref,
                "counter": "+1/+1",
                "amount": count,
                "total": entering_card.counters["+1/+1"],
                "reason": UNBREATHING_HORDE_NAME,
            },
            importance=1,
            changed_objects=[entering_card.object_id],
        )
    return count


def resolve_unbreathing_horde_damage_prevention(
    sink: Any,
    card: Any,
    damage_amount: int,
    *,
    preventable: bool = True,
) -> dict[str, Any]:
    """Apply Unbreathing Horde's damage replacement effect.

    CR 615.1 / Gatherer rulings:
    - If ``damage_amount <= 0`` or ``card`` is not on the battlefield (or phased out),
      nothing is prevented and no counter is removed.
    - When damage is preventable, ALL of it is prevented even if zero ``+1/+1``
      counters remain on ``card``.
    - At most one ``+1/+1`` counter is removed per damage event regardless of
      ``damage_amount``.
    - When ``preventable`` is False, damage is not prevented, but one ``+1/+1``
      counter is still removed if available.
    """
    if damage_amount <= 0:
        return {
            "damage_prevented": 0,
            "damage_remaining": 0,
            "counter_removed": False,
            "counters_remaining": int(card.counters.get("+1/+1", 0)),
        }
    if card.zone != "battlefield" or getattr(card, "phased_out", False):
        return {
            "damage_prevented": 0,
            "damage_remaining": damage_amount,
            "counter_removed": False,
            "counters_remaining": int(card.counters.get("+1/+1", 0)),
        }

    prevented = damage_amount if preventable else 0
    remaining = 0 if preventable else damage_amount

    current = int(card.counters.get("+1/+1", 0))
    counter_removed = False
    if current > 0:
        new_count = current - 1
        if new_count == 0:
            card.counters.pop("+1/+1", None)
        else:
            card.counters["+1/+1"] = new_count
        counter_removed = True
        counters_remaining = new_count
    else:
        counters_remaining = 0

    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            card.controller,
            "damage.prevented",
            (
                f"{UNBREATHING_HORDE_NAME} prevented {prevented} damage"
                + (" and removed a +1/+1 counter." if counter_removed else " (no +1/+1 counters to remove).")
            ),
            {
                "object": card.ref,
                "damage_amount": damage_amount,
                "damage_prevented": prevented,
                "damage_remaining": remaining,
                "counter_removed": counter_removed,
                "counters_remaining": counters_remaining,
                "reason": UNBREATHING_HORDE_NAME,
            },
            importance=1,
            changed_objects=[card.object_id],
        )

    return {
        "damage_prevented": prevented,
        "damage_remaining": remaining,
        "counter_removed": counter_removed,
        "counters_remaining": counters_remaining,
    }


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class UnbreathingHordeEntryCountersIntent:
    actor: str
    stack_ref: str
    object_ref: str | None = None
    reason: str = UNBREATHING_HORDE_NAME


@dataclass(frozen=True, slots=True)
class UnbreathingHordePreventDamageIntent:
    actor: str
    stack_ref: str
    object_ref: str
    damage_amount: int
    preventable: bool = True
    reason: str = UNBREATHING_HORDE_NAME


@dataclass(frozen=True, slots=True)
class UnlicensedDisintegrationIntent:
    actor: str
    stack_ref: str
    target_ref: str
    source_object_id: str | None = None
    expected_logical_object_id: str | None = None
    reason: str = UNLICENSED_DISINTEGRATION_NAME


P2_B3_29_INTENT_TYPES = (
    UnbreathingHordeEntryCountersIntent,
    UnbreathingHordePreventDamageIntent,
    UnlicensedDisintegrationIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def _extract_target_ref(item: Any) -> str:
    targets = tuple(getattr(item, "targets", ()) or ())
    if not targets:
        raise ValueError(f"{UNLICENSED_DISINTEGRATION_NAME} requires a target creature")
    raw = targets[0]
    if isinstance(raw, Mapping):
        val = ""
        for key in ("ref", "id", "object"):
            cand = raw.get(key)
            if cand:
                val = str(cand).strip()
                break
    else:
        val = str(raw).strip()
    if not val:
        raise ValueError(f"{UNLICENSED_DISINTEGRATION_NAME} target reference cannot be empty")
    return val


def bind_p2_b3_29_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    """Bind ``p2_b3_29_*`` raw effects from a resolving StackItem to intents."""
    op = raw_effect.get("op")
    if op == UNBREATHING_HORDE_ETB_OP:
        obj_ref = (
            raw_effect.get("object_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "card_object_id", None)
            or getattr(item, "source_ref", None)
            or getattr(item, "ref", None)
        )
        return UnbreathingHordeEntryCountersIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            object_ref=str(obj_ref) if obj_ref else None,
            reason=UNBREATHING_HORDE_NAME,
        )
    if op == UNBREATHING_HORDE_PREVENT_OP:
        obj_ref = str(
            raw_effect.get("object_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "card_object_id", None)
            or getattr(item, "source_ref", None)
            or item.ref
        )
        amount = int(raw_effect.get("damage_amount", 0))
        preventable = bool(raw_effect.get("preventable", True))
        return UnbreathingHordePreventDamageIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            object_ref=obj_ref,
            damage_amount=amount,
            preventable=preventable,
            reason=UNBREATHING_HORDE_NAME,
        )
    if op == UNLICENSED_DISINTEGRATION_OP:
        target_ref = _extract_target_ref(item)
        src_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None) or None
        expected_lid = None
        target_card = _find_card(host, target_ref)
        if target_card is not None:
            expected_lid = str(getattr(target_card, "logical_object_id", "") or "") or None
        return UnlicensedDisintegrationIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            target_ref=target_ref,
            source_object_id=str(src_oid) if src_oid else None,
            expected_logical_object_id=expected_lid,
            reason=UNLICENSED_DISINTEGRATION_NAME,
        )
    return None




# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def execute_unbreathing_horde_entry_counters_intent(
    sink: Any,
    intent: UnbreathingHordeEntryCountersIntent,
) -> dict[str, Any]:
    card = _find_card(sink, intent.object_ref)
    if card is None:
        return {"counters_added": 0, "skipped": "card_not_found"}
    added = apply_unbreathing_horde_entry_counters(sink, card, intent.actor)
    return {"counters_added": added, "total": int(card.counters.get("+1/+1", 0))}


def execute_unbreathing_horde_prevent_damage_intent(
    sink: Any,
    intent: UnbreathingHordePreventDamageIntent,
) -> dict[str, Any]:
    card = _find_card(sink, intent.object_ref)
    if card is None:
        return {
            "damage_prevented": 0,
            "damage_remaining": intent.damage_amount,
            "counter_removed": False,
            "counters_remaining": 0,
            "skipped": "card_not_found",
        }
    return resolve_unbreathing_horde_damage_prevention(
        sink,
        card,
        intent.damage_amount,
        preventable=intent.preventable,
    )


def execute_unlicensed_disintegration_intent(
    sink: Any,
    intent: UnlicensedDisintegrationIntent,
) -> dict[str, Any]:
    """Resolve Unlicensed Disintegration against ``intent.target_ref``."""
    from ..damage import DamageProposal, recipient_snapshot, resolve_damage_batch, source_snapshot
    from ..destruction import destroy_permanent_refs

    target_card = _find_card(sink, intent.target_ref)
    if (
        target_card is None
        or target_card.zone != "battlefield"
        or getattr(target_card, "phased_out", False)
        or (
            intent.expected_logical_object_id
            and target_card.logical_object_id != intent.expected_logical_object_id
        )
    ):
        return {"destroyed": False, "damage_dealt": 0, "skipped": "target_illegal"}

    if not _is_creature(sink, target_card):
        return {"destroyed": False, "damage_dealt": 0, "skipped": "target_not_creature"}

    # CR 608.2h: Snapshot target creature's controller BEFORE destruction so
    # indestructible / regenerated targets still trigger the conditional 3 damage.
    target_controller = str(target_card.controller)

    destroy_permanent_refs(
        sink,
        (target_card.ref,),
        actor=intent.actor,
        reason=intent.reason,
    )
    destroyed = target_card.zone != "battlefield"

    damage_dealt = 0
    if controller_controls_artifact(sink, intent.actor):
        target_player = sink.state.players.get(target_controller)
        if target_player is not None and target_player.in_game:
            src_card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
            src_ref = src_card.ref if src_card is not None else intent.stack_ref
            src_snap = source_snapshot(
                sink,
                src_ref,
                controller=intent.actor,
                source_card=src_card,
            )
            rec_snap = recipient_snapshot(
                sink,
                target_controller,
                actor=intent.actor,
            )
            resolve_damage_batch(
                sink,
                (
                    DamageProposal(
                        proposal_id=f"unlicensed-disintegration:{sink.state.revision}:{sink.state.event_sequence + 1}",
                        source=src_snap,
                        recipient=rec_snap,
                        amount=UNLICENSED_DISINTEGRATION_DAMAGE,
                        combat=False,
                        reason=intent.reason,
                        effect_controller=intent.actor,
                    ),
                ),
            )
            damage_dealt = UNLICENSED_DISINTEGRATION_DAMAGE

    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            intent.actor,
            "spell.unlicensed_disintegration",
            (
                f"{UNLICENSED_DISINTEGRATION_NAME} targeted {target_card.ref} "
                f"({'destroyed' if destroyed else 'survived'}); dealt {damage_dealt} damage to {target_controller}."
            ),
            {
                "target": target_card.ref,
                "target_controller": target_controller,
                "destroyed": destroyed,
                "damage_dealt": damage_dealt,
                "reason": intent.reason,
            },
            importance=1,
            changed_objects=[target_card.object_id] if destroyed else [],
            changed_players=[target_controller] if damage_dealt > 0 else [],
        )

    return {
        "destroyed": destroyed,
        "target": target_card.ref,
        "target_controller": target_controller,
        "damage_dealt": damage_dealt,
    }


def execute_p2_b3_29_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, UnbreathingHordeEntryCountersIntent):
        return execute_unbreathing_horde_entry_counters_intent(sink, intent)
    if isinstance(intent, UnbreathingHordePreventDamageIntent):
        return execute_unbreathing_horde_prevent_damage_intent(sink, intent)
    if isinstance(intent, UnlicensedDisintegrationIntent):
        return execute_unlicensed_disintegration_intent(sink, intent)
    raise TypeError(f"Unsupported p2-b3-29 intent: {type(intent).__name__}")


# No custom SemanticHandler classes needed; ops bind directly via
# bind_p2_b3_29_effect and execute via execute_p2_b3_29_intent.
P2_B3_29_HANDLERS: tuple[Any, ...] = ()


# === p2_b3_40_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GRELL_PHILOSOPHER_ORACLE_ID = "d5dc00cb-1510-4ce9-8dd9-0722f65d34b4"
GRELL_PHILOSOPHER_NAME = "Grell Philosopher"
GRELL_PHILOSOPHER_CAPABILITY = "trigger.grell_philosopher.horrors_gain_artifact_abilities"
GRELL_PHILOSOPHER_TEMPLATE_ID = "p2-b3-40-grell-philosopher-aberrant-tinkering-v1"
GRELL_PHILOSOPHER_OP = "p2_b3_40_grell_philosopher_trigger"
GRELL_PHILOSOPHER_HANDLER_ID = "choice.p2_b3_40.grell_philosopher.v1"
GRELL_PHILOSOPHER_EVENT = "p2.b3_40.grell_philosopher.abilities_granted"
GRELL_PHILOSOPHER_FIZZLE_EVENT = "p2.b3_40.grell_philosopher.fizzled"
GRELL_PHILOSOPHER_ANNOTATION_KIND = "p2_b3_40.grell_philosopher.ability_grant"
GRELL_PHILOSOPHER_CARD_ANNOTATION_KEY = "p2_b3_40_granted_activated_abilities"
GRELL_PHILOSOPHER_MANA_SPEND_RULE = "blue_as_any_color"

HAUNTED_ONE_ORACLE_ID = "689cd6a8-8be0-49a6-9758-a81cc9f55cc8"
HAUNTED_ONE_NAME = "Haunted One"
HAUNTED_ONE_CAPABILITY = "static.haunted_one.commander_tap_buff_undying"
HAUNTED_ONE_TEMPLATE_ID = "p2-b3-40-haunted-one-background-v1"
HAUNTED_ONE_STATIC_OP = "p2_b3_40_haunted_one_static"
HAUNTED_ONE_TAP_OP = "p2_b3_40_haunted_one_tap_trigger"
HAUNTED_ONE_UNDYING_OP = "p2_b3_40_haunted_one_undying"
HAUNTED_ONE_HANDLER_ID = "choice.p2_b3_40.haunted_one_tap.v1"
HAUNTED_ONE_UNDYING_HANDLER_ID = "choice.p2_b3_40.haunted_one_undying.v1"
HAUNTED_ONE_TAP_EVENT = "p2.b3_40.haunted_one.tap_buff_granted"
HAUNTED_ONE_UNDYING_EVENT = "p2.b3_40.haunted_one.undying_returned"
HAUNTED_ONE_UNDYING_SKIPPED_EVENT = "p2.b3_40.haunted_one.undying_skipped"
HAUNTED_ONE_ANNOTATION_KIND = "p2_b3_40.haunted_one.tap_buff"
HAUNTED_ONE_CARD_ANNOTATION_KEY = "p2_b3_40_haunted_one_buff"
HAUNTED_ONE_POWER_BONUS = 2
HAUNTED_ONE_TOUGHNESS_BONUS = 0

P2_B3_40_ORACLE_IDS: dict[str, str] = {
    GRELL_PHILOSOPHER_NAME: GRELL_PHILOSOPHER_ORACLE_ID,
    HAUNTED_ONE_NAME: HAUNTED_ONE_ORACLE_ID,
}

P2_B3_40_OPS: frozenset[str] = frozenset(
    {
        GRELL_PHILOSOPHER_OP,
        HAUNTED_ONE_STATIC_OP,
        HAUNTED_ONE_TAP_OP,
        HAUNTED_ONE_UNDYING_OP,
    }
)

_REMINDER_RE = re.compile(r"\s*\([^)]*\)")
_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")
_COLOR_SYMBOLS = frozenset({"W", "U", "B", "R", "G"})
_NON_CREATURE_SUBTYPES = frozenset(
    {
        "artifact",
        "aura",
        "background",
        "battle",
        "blood",
        "clue",
        "contraption",
        "curse",
        "desert",
        "equipment",
        "food",
        "forest",
        "fortification",
        "gate",
        "island",
        "lair",
        "locus",
        "mine",
        "mountain",
        "plains",
        "power-plant",
        "powerstone",
        "saga",
        "shrine",
        "siege",
        "sphere",
        "swamp",
        "tower",
        "treasure",
        "urza's",
        "vehicle",
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _strip_reminder_text(text: str) -> str:
    return _REMINDER_RE.sub("", text).strip()


def _effective_types(state_or_host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    if hasattr(state_or_host, "_effective_type_parts"):
        try:
            return state_or_host._effective_type_parts(card)
        except Exception:
            pass
    type_line = getattr(card, "type_line", None)
    if not type_line:
        ann = getattr(card, "annotations", None) or {}
        overrides = ann.get("copy_overrides") or {}
        type_line = overrides.get("type_line") or ann.get("type_line") or ""
    return type_parts(str(type_line))


def is_creature_card(card: Any, host: Any = None) -> bool:
    if card is None:
        return False
    types, _, _ = _effective_types(host, card)
    return "creature" in types


def is_artifact_card(card: Any, host: Any = None) -> bool:
    if card is None:
        return False
    types, _, _ = _effective_types(host, card)
    return "artifact" in types


def has_all_creature_types(card: Any) -> bool:
    text = str(getattr(card, "oracle_text", "") or "").casefold()
    if "changeling" in text or "every creature type" in text:
        return True
    kw = getattr(card, "keywords", ()) or ()
    return any(str(k).casefold() == "changeling" for k in kw)


def creature_subtypes(card: Any, host: Any = None) -> frozenset[str]:
    if not is_creature_card(card, host):
        return frozenset()
    _, subtypes, _ = _effective_types(host, card)
    return frozenset(
        s.casefold() for s in subtypes if s.casefold() not in _NON_CREATURE_SUBTYPES
    )


def is_horror_card(card: Any, host: Any = None) -> bool:
    if not is_creature_card(card, host):
        return False
    if has_all_creature_types(card):
        return True
    return "horror" in creature_subtypes(card, host)


def shares_creature_type(card_a: Any, card_b: Any, host: Any = None) -> bool:
    if not is_creature_card(card_a, host) or not is_creature_card(card_b, host):
        return False
    if has_all_creature_types(card_a) or has_all_creature_types(card_b):
        return True
    subs_a = creature_subtypes(card_a, host)
    subs_b = creature_subtypes(card_b, host)
    return bool(subs_a & subs_b)


def is_commander_card(card: Any, state: Any = None) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "is_commander", False)):
        return True
    annotations = getattr(card, "annotations", None) or {}
    if annotations.get("is_commander"):
        return True
    if state is not None:
        owner = getattr(card, "owner", None)
        player = state.players.get(owner) if hasattr(state, "players") else None
        if player is not None:
            cmd_ids = getattr(player, "commander_ids", None) or ()
            if getattr(card, "object_id", None) in cmd_ids or getattr(card, "ref", None) in cmd_ids:
                return True
            cmd_zone = player.zones.get("command")
            if cmd_zone is not None and getattr(card, "object_id", None) in cmd_zone:
                return True
    return False


def _card_by_ref(host_or_state: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    state = getattr(host_or_state, "state", host_or_state)
    cards = getattr(state, "cards", None)
    if not cards:
        return None
    for card in cards.values():
        if getattr(card, "ref", None) == ref:
            return card
    return None


def _card_by_object_id(host_or_state: Any, object_id: str | None) -> Any | None:
    if not object_id:
        return None
    state = getattr(host_or_state, "state", host_or_state)
    return state.cards.get(object_id)


def _is_active_opponent(state: Any, actor: str, candidate_player: str | None) -> bool:
    if not candidate_player or candidate_player == actor:
        return False
    player = state.players.get(candidate_player)
    return bool(player is not None and getattr(player, "in_game", False))


def legal_opponent_artifacts(host_or_state: Any, actor: str) -> tuple[Any, ...]:
    state = getattr(host_or_state, "state", host_or_state)
    found = [
        card
        for card in state.cards.values()
        if getattr(card, "zone", None) == "battlefield"
        and not getattr(card, "phased_out", False)
        and is_artifact_card(card, host_or_state)
        and _is_active_opponent(state, actor, getattr(card, "controller", None))
    ]
    found.sort(key=lambda c: str(getattr(c, "ref", "")))
    return tuple(found)


def horror_cards_controlled(host_or_state: Any, actor: str) -> tuple[Any, ...]:
    state = getattr(host_or_state, "state", host_or_state)
    found = [
        card
        for card in state.cards.values()
        if getattr(card, "zone", None) == "battlefield"
        and not getattr(card, "phased_out", False)
        and getattr(card, "controller", None) == actor
        and is_horror_card(card, host_or_state)
    ]
    found.sort(key=lambda c: str(getattr(c, "ref", "")))
    return tuple(found)


def extract_activated_abilities(card: Any, host: Any = None) -> tuple[dict[str, str], ...]:
    """Extract activated abilities (``cost: effect``) from a card's oracle text.

    Strips reminder text ``(...)`` and preserves both mana and non-mana
    activated abilities.
    """
    raw_text = getattr(card, "oracle_text", None)
    if not raw_text:
        ann = getattr(card, "annotations", None) or {}
        overrides = ann.get("copy_overrides") or {}
        raw_text = overrides.get("oracle_text") or ann.get("oracle_text") or ""
    if not raw_text and host is not None and hasattr(host, "db"):
        rec = getattr(host.db, "by_oracle_id", {}).get(getattr(card, "oracle_id", None))
        if rec is not None:
            raw_text = getattr(rec, "oracle_text", "") or ""
    raw_text = str(raw_text or "")
    if not raw_text:
        return ()
    abilities: list[dict[str, str]] = []
    for raw_line in raw_text.splitlines():
        line = _strip_reminder_text(raw_line)
        if not line:
            continue
        # Handle equip/keyword-like colon-separated activated abilities directly
        if ":" not in line:
            continue
        cost, effect = line.split(":", 1)
        cost = cost.strip()
        effect = effect.strip()
        if not cost or not effect:
            continue
        abilities.append({"cost": cost, "effect": effect, "text": f"{cost}: {effect}"})
    return tuple(abilities)


def can_spend_blue_as_any_color_for_grant(grant: Mapping[str, Any]) -> bool:
    return grant.get("mana_spend_rule") == GRELL_PHILOSOPHER_MANA_SPEND_RULE


def spend_blue_as_any_color(
    mana_pool: Mapping[str, int],
    cost: str,
) -> dict[str, int] | None:
    """Pay a mana ``cost`` allowing blue (``U``) to be spent as any color.

    Returns the remaining mana pool if payable, or ``None`` if insufficient.
    """
    pool = {str(k).upper(): int(v) for k, v in mana_pool.items()}
    symbols = [m.upper() for m in _MANA_SYMBOL_RE.findall(cost)]
    generic = 0
    colored_needed: list[str] = []
    for sym in symbols:
        if sym in {"T", "Q"}:
            continue
        if sym.isdigit():
            generic += int(sym)
        elif sym in _COLOR_SYMBOLS:
            colored_needed.append(sym)
        elif sym == "C":
            if pool.get("C", 0) <= 0:
                return None
            pool["C"] -= 1

    # Pay matching colored mana first
    unpaid_colors: list[str] = []
    for color in colored_needed:
        if pool.get(color, 0) > 0:
            pool[color] -= 1
        else:
            unpaid_colors.append(color)

    # Spend blue mana as though it were mana of any color for remaining colored pips
    for _ in unpaid_colors:
        if pool.get("U", 0) > 0:
            pool["U"] -= 1
        else:
            return None

    # Pay generic cost using non-U colors first, then C, then U
    for _ in range(generic):
        for key in ("C", "W", "B", "R", "G", "U"):
            if pool.get(key, 0) > 0:
                pool[key] -= 1
                break
        else:
            return None

    return pool


def haunted_one_active_for_owner(host_or_state: Any, owner: str) -> bool:
    state = getattr(host_or_state, "state", host_or_state)
    for card in state.cards.values():
        if (
            getattr(card, "zone", None) == "battlefield"
            and not getattr(card, "phased_out", False)
            and getattr(card, "controller", None) == owner
            and card_has_semantic_capability(card, HAUNTED_ONE_CAPABILITY)
        ):
            return True
    return False


def haunted_one_affected_creatures(
    host_or_state: Any,
    controller: str,
    commander_card: Any,
) -> tuple[Any, ...]:
    """Return the tapped commander (if still on battlefield under ``controller``)
    and all other creatures ``controller`` controls that share a creature type
    with it (CR 611.2c).
    """
    state = getattr(host_or_state, "state", host_or_state)
    if commander_card is None:
        return ()
    affected: list[Any] = []
    cmd_oid = getattr(commander_card, "object_id", None)
    for card in state.cards.values():
        if (
            getattr(card, "zone", None) != "battlefield"
            or getattr(card, "phased_out", False)
            or getattr(card, "controller", None) != controller
            or not is_creature_card(card, host_or_state)
        ):
            continue
        if getattr(card, "object_id", None) == cmd_oid:
            affected.append(card)
        elif shares_creature_type(card, commander_card, host_or_state):
            affected.append(card)
    affected.sort(key=lambda c: str(getattr(c, "ref", "")))
    return tuple(affected)


def cleanup_p2_b3_40_end_of_turn(state: Any) -> int:
    """Remove expired end-of-turn ``p2_b3_40`` annotation records from state and cards.

    Returns the number of annotation records removed.
    """
    removed = 0
    kept_state_annotations: list[dict[str, Any]] = []
    for entry in state.annotations:
        if isinstance(entry, Mapping) and entry.get("kind") in {
            GRELL_PHILOSOPHER_ANNOTATION_KIND,
            HAUNTED_ONE_ANNOTATION_KIND,
        } and entry.get("expires") == "end_of_turn":
            removed += 1
        else:
            kept_state_annotations.append(entry)
    state.annotations[:] = kept_state_annotations

    for card in state.cards.values():
        ann = getattr(card, "annotations", None)
        if not isinstance(ann, dict):
            continue
        for key in (GRELL_PHILOSOPHER_CARD_ANNOTATION_KEY, HAUNTED_ONE_CARD_ANNOTATION_KEY):
            if key in ann:
                val = ann[key]
                if isinstance(val, list):
                    kept = [
                        row
                        for row in val
                        if not (isinstance(row, Mapping) and row.get("expires") == "end_of_turn")
                    ]
                    removed += len(val) - len(kept)
                    if kept:
                        ann[key] = kept
                    else:
                        del ann[key]
                else:
                    removed += 1
                    del ann[key]
    return removed


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GrellPhilosopherGrantIntent:
    actor: str
    target_artifact_ref: str | None
    target_artifact_logical_id: str | None = None
    source_object_id: str | None = None
    stack_ref: str | None = None

    def validate(self) -> None:
        if not self.actor:
            raise SemanticNodeError("GrellPhilosopherGrantIntent requires an actor")


@dataclass(frozen=True, slots=True)
class HauntedOneTapBuffIntent:
    actor: str
    commander_object_id: str
    commander_logical_id: str | None = None
    source_object_id: str | None = None
    source_logical_object_id: str | None = None
    stack_ref: str | None = None

    def validate(self) -> None:
        if not self.actor or not self.commander_object_id:
            raise SemanticNodeError("HauntedOneTapBuffIntent requires actor and commander_object_id")


@dataclass(frozen=True, slots=True)
class HauntedOneUndyingReturnIntent:
    actor: str
    card_object_id: str
    card_logical_id: str | None = None
    plus_one_counters_at_death: int = 0
    stack_ref: str | None = None

    def validate(self) -> None:
        if not self.actor or not self.card_object_id:
            raise SemanticNodeError("HauntedOneUndyingReturnIntent requires actor and card_object_id")
        if self.plus_one_counters_at_death < 0:
            raise SemanticNodeError("plus_one_counters_at_death must be non-negative")


P2_B3_40_INTENT_TYPES: tuple[type[Any], ...] = (
    GrellPhilosopherGrantIntent,
    HauntedOneTapBuffIntent,
    HauntedOneUndyingReturnIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_grell_philosopher_grant(
    sink: Any,
    intent: GrellPhilosopherGrantIntent,
) -> dict[str, Any]:
    state = sink.state
    target = _card_by_ref(sink, intent.target_artifact_ref)
    if (
        target is None
        or (
            intent.target_artifact_logical_id is not None
            and getattr(target, "logical_object_id", None) != intent.target_artifact_logical_id
        )
        or getattr(target, "zone", None) != "battlefield"
        or getattr(target, "phased_out", False)
        or not is_artifact_card(target, sink)
        or not _is_active_opponent(state, intent.actor, getattr(target, "controller", None))
    ):
        sink._log(
            intent.actor,
            GRELL_PHILOSOPHER_FIZZLE_EVENT,
            f"{GRELL_PHILOSOPHER_NAME} trigger fizzled because the target artifact is no longer legal.",
            {
                "target_artifact_ref": intent.target_artifact_ref,
                "source_object_id": intent.source_object_id,
            },
        )
        return {
            "fizzled": True,
            "target_artifact_ref": intent.target_artifact_ref,
            "affected_object_ids": (),
            "granted_abilities": (),
        }

    abilities = extract_activated_abilities(target, sink)
    horrors = horror_cards_controlled(sink, intent.actor)
    affected_ids = tuple(str(h.object_id) for h in horrors)
    affected_refs = tuple(str(h.ref) for h in horrors)

    grant_record: dict[str, Any] = {
        "kind": GRELL_PHILOSOPHER_ANNOTATION_KIND,
        "controller": intent.actor,
        "source_object_id": intent.source_object_id,
        "source_artifact_ref": str(target.ref),
        "source_artifact_object_id": str(target.object_id),
        "source_artifact_name": str(getattr(target, "printed_name", "")),
        "affected_object_ids": list(affected_ids),
        "affected_refs": list(affected_refs),
        "granted_abilities": [dict(a) for a in abilities],
        "mana_spend_rule": GRELL_PHILOSOPHER_MANA_SPEND_RULE,
        "expires": "end_of_turn",
        "turn_sequence": getattr(state, "turn_sequence", 0),
    }
    state.annotations.append(grant_record)

    for horror in horrors:
        ann = horror.annotations
        existing = ann.setdefault(GRELL_PHILOSOPHER_CARD_ANNOTATION_KEY, [])
        existing.append(
            {
                "source_artifact_ref": str(target.ref),
                "source_artifact_object_id": str(target.object_id),
                "granted_abilities": [dict(a) for a in abilities],
                "mana_spend_rule": GRELL_PHILOSOPHER_MANA_SPEND_RULE,
                "expires": "end_of_turn",
            }
        )

    sink._log(
        intent.actor,
        GRELL_PHILOSOPHER_EVENT,
        (
            f"{GRELL_PHILOSOPHER_NAME} granted {len(abilities)} activated "
            f"ability(ies) from {target.printed_name} to {len(horrors)} Horror(s) "
            "until end of turn (blue mana may be spent as any color)."
        ),
        {
            "target_artifact_ref": str(target.ref),
            "target_artifact_object_id": str(target.object_id),
            "affected_object_ids": list(affected_ids),
            "affected_refs": list(affected_refs),
            "granted_abilities": [dict(a) for a in abilities],
            "mana_spend_rule": GRELL_PHILOSOPHER_MANA_SPEND_RULE,
        },
    )
    return {
        "fizzled": False,
        "target_artifact_ref": str(target.ref),
        "affected_object_ids": affected_ids,
        "granted_abilities": abilities,
        "mana_spend_rule": GRELL_PHILOSOPHER_MANA_SPEND_RULE,
    }


def _execute_haunted_one_tap_buff(
    sink: Any,
    intent: HauntedOneTapBuffIntent,
) -> dict[str, Any]:
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ResolutionContinuousComponent,
        ResolutionEffectSource,
        create_resolution_continuous_effect_components,
    )

    state = sink.state
    commander = _card_by_object_id(sink, intent.commander_object_id)
    if commander is None:
        return {"affected_object_ids": (), "power_bonus": 0, "toughness_bonus": 0}

    affected = haunted_one_affected_creatures(sink, intent.actor, commander)
    affected_ids = tuple(str(c.object_id) for c in affected)
    affected_refs = tuple(str(c.ref) for c in affected)

    if affected:
        source = ResolutionEffectSource(
            stack_ref=intent.stack_ref or f"haunted-one:{intent.commander_object_id}",
            object_id=intent.source_object_id,
            logical_object_id=intent.source_logical_object_id,
        )
        components = (
            ResolutionContinuousComponent(
                Layer.ABILITY,
                "6",
                (ContinuousOperation("add_ability", "Undying"),),
            ),
            ResolutionContinuousComponent(
                Layer.POWER_TOUGHNESS,
                "7c",
                (
                    ContinuousOperation(
                        "modify_power_toughness",
                        (HAUNTED_ONE_POWER_BONUS, HAUNTED_ONE_TOUGHNESS_BONUS),
                    ),
                ),
            ),
        )
        create_resolution_continuous_effect_components(
            sink,
            source=source,
            targets=affected,
            components=components,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )

    record: dict[str, Any] = {
        "kind": HAUNTED_ONE_ANNOTATION_KIND,
        "controller": intent.actor,
        "commander_object_id": intent.commander_object_id,
        "affected_object_ids": list(affected_ids),
        "affected_refs": list(affected_refs),
        "power_bonus": HAUNTED_ONE_POWER_BONUS,
        "toughness_bonus": HAUNTED_ONE_TOUGHNESS_BONUS,
        "granted_keyword": "undying",
        "expires": "end_of_turn",
        "turn_sequence": getattr(state, "turn_sequence", 0),
    }
    state.annotations.append(record)

    for creature in affected:
        ann = creature.annotations
        existing = ann.setdefault(HAUNTED_ONE_CARD_ANNOTATION_KEY, [])
        existing.append(
            {
                "commander_object_id": intent.commander_object_id,
                "power_bonus": HAUNTED_ONE_POWER_BONUS,
                "toughness_bonus": HAUNTED_ONE_TOUGHNESS_BONUS,
                "granted_keyword": "undying",
                "expires": "end_of_turn",
            }
        )

    sink._log(
        intent.actor,
        HAUNTED_ONE_TAP_EVENT,
        (
            f"{HAUNTED_ONE_NAME} gave {len(affected)} creature(s) +2/+0 and "
            "undying until end of turn."
        ),
        {
            "commander_object_id": intent.commander_object_id,
            "affected_object_ids": list(affected_ids),
            "affected_refs": list(affected_refs),
            "power_bonus": HAUNTED_ONE_POWER_BONUS,
            "toughness_bonus": HAUNTED_ONE_TOUGHNESS_BONUS,
            "granted_keyword": "undying",
        },
    )
    return {
        "affected_object_ids": affected_ids,
        "affected_refs": affected_refs,
        "power_bonus": HAUNTED_ONE_POWER_BONUS,
        "toughness_bonus": HAUNTED_ONE_TOUGHNESS_BONUS,
    }


def _execute_haunted_one_undying_return(
    sink: Any,
    intent: HauntedOneUndyingReturnIntent,
) -> dict[str, Any]:
    # CR 702.93a intervening-if: had no +1/+1 counters on it when it died
    if intent.plus_one_counters_at_death > 0:
        sink._log(
            intent.actor,
            HAUNTED_ONE_UNDYING_SKIPPED_EVENT,
            "Undying did not return the creature because it had a +1/+1 counter when it died.",
            {
                "card_object_id": intent.card_object_id,
                "plus_one_counters_at_death": intent.plus_one_counters_at_death,
            },
        )
        return {"returned": False, "reason": "had_plus_one_counter"}

    card = _card_by_object_id(sink, intent.card_object_id)
    if (
        card is None
        or (
            intent.card_logical_id is not None
            and getattr(card, "logical_object_id", None) != intent.card_logical_id
        )
        or getattr(card, "zone", None) != "graveyard"
    ):
        return {"returned": False, "reason": "not_in_graveyard"}

    owner = str(getattr(card, "owner", intent.actor))
    returned = sink.move_card(
        card.object_id,
        "battlefield",
        controller=owner,
    )
    target_card = returned if returned is not None else card
    target_card.counters["+1/+1"] = target_card.counters.get("+1/+1", 0) + 1

    sink._log(
        owner,
        HAUNTED_ONE_UNDYING_EVENT,
        (
            f"Undying returned {target_card.printed_name} to the battlefield "
            f"under {owner}'s control with a +1/+1 counter."
        ),
        {
            "card_object_id": str(target_card.object_id),
            "card_ref": str(target_card.ref),
            "owner": owner,
            "plus_one_counters": target_card.counters.get("+1/+1", 0),
        },
    )
    return {
        "returned": True,
        "card_object_id": str(target_card.object_id),
        "card_ref": str(target_card.ref),
        "owner": owner,
        "plus_one_counters": target_card.counters.get("+1/+1", 0),
    }


def execute_p2_b3_40_intent(sink: Any, intent: Any) -> dict[str, Any]:
    intent.validate()
    if isinstance(intent, GrellPhilosopherGrantIntent):
        return _execute_grell_philosopher_grant(sink, intent)
    if isinstance(intent, HauntedOneTapBuffIntent):
        return _execute_haunted_one_tap_buff(sink, intent)
    if isinstance(intent, HauntedOneUndyingReturnIntent):
        return _execute_haunted_one_undying_return(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_40 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_40_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == GRELL_PHILOSOPHER_OP:
        if raw_effect.get("p2_b3_40_version") != 1:
            raise ValueError("Grell Philosopher effect requires p2_b3_40_version == 1")
        targets = list(getattr(item, "targets", ()) or ())
        ctx = getattr(item, "context", None) or {}
        target_ref = str(
            raw_effect.get("_target_artifact_ref")
            or ctx.get("target_artifact_ref")
            or (targets[0] if targets else "")
        )
        target_card = _card_by_ref(host, target_ref) if target_ref else None
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_target_artifact_ref": target_ref or None,
            "_target_artifact_logical_id": (
                target_card.logical_object_id if target_card is not None else None
            ),
            "_source_object_id": getattr(item, "source_object_id", None),
        }

    if op == HAUNTED_ONE_STATIC_OP:
        if raw_effect.get("p2_b3_40_version") != 1:
            raise ValueError("Haunted One static effect requires p2_b3_40_version == 1")
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_source_object_id": getattr(item, "source_object_id", None),
        }

    if op == HAUNTED_ONE_TAP_OP:
        if raw_effect.get("p2_b3_40_version") != 1:
            raise ValueError("Haunted One tap effect requires p2_b3_40_version == 1")
        ctx = getattr(item, "context", None) or {}
        commander_oid = str(
            raw_effect.get("_commander_object_id")
            or ctx.get("commander_object_id")
            or getattr(item, "source_object_id", "")
        )
        commander_card = _card_by_object_id(host, commander_oid) if commander_oid else None
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_commander_object_id": commander_oid,
            "_commander_logical_id": (
                commander_card.logical_object_id if commander_card is not None else None
            ),
            "_source_object_id": getattr(item, "source_object_id", None),
            "_source_logical_object_id": ctx.get("source_logical_object_id"),
        }

    if op == HAUNTED_ONE_UNDYING_OP:
        if raw_effect.get("p2_b3_40_version") != 1:
            raise ValueError("Haunted One undying effect requires p2_b3_40_version == 1")
        ctx = getattr(item, "context", None) or {}
        card_oid = str(
            raw_effect.get("_card_object_id")
            or ctx.get("card_object_id")
            or getattr(item, "source_object_id", "")
        )
        card = _card_by_object_id(host, card_oid) if card_oid else None
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_card_object_id": card_oid,
            "_card_logical_id": (
                card.logical_object_id if card is not None else None
            ),
            "_plus_one_counters_at_death": int(
                raw_effect.get(
                    "_plus_one_counters_at_death",
                    ctx.get("plus_one_counters_at_death", 0),
                )
            ),
        }

    return None


__all__ = [
    "GRELL_PHILOSOPHER_ANNOTATION_KIND",
    "GRELL_PHILOSOPHER_CAPABILITY",
    "GRELL_PHILOSOPHER_CARD_ANNOTATION_KEY",
    "GRELL_PHILOSOPHER_EVENT",
    "GRELL_PHILOSOPHER_FIZZLE_EVENT",
    "GRELL_PHILOSOPHER_HANDLER_ID",
    "GRELL_PHILOSOPHER_MANA_SPEND_RULE",
    "GRELL_PHILOSOPHER_NAME",
    "GRELL_PHILOSOPHER_OP",
    "GRELL_PHILOSOPHER_ORACLE_ID",
    "GRELL_PHILOSOPHER_TEMPLATE_ID",
    "GrellPhilosopherGrantIntent",
    "HAUNTED_ONE_ANNOTATION_KIND",
    "HAUNTED_ONE_CAPABILITY",
    "HAUNTED_ONE_CARD_ANNOTATION_KEY",
    "HAUNTED_ONE_HANDLER_ID",
    "HAUNTED_ONE_NAME",
    "HAUNTED_ONE_ORACLE_ID",
    "HAUNTED_ONE_POWER_BONUS",
    "HAUNTED_ONE_STATIC_OP",
    "HAUNTED_ONE_TAP_EVENT",
    "HAUNTED_ONE_TAP_OP",
    "HAUNTED_ONE_TEMPLATE_ID",
    "HAUNTED_ONE_TOUGHNESS_BONUS",
    "HAUNTED_ONE_UNDYING_EVENT",
    "HAUNTED_ONE_UNDYING_HANDLER_ID",
    "HAUNTED_ONE_UNDYING_OP",
    "HAUNTED_ONE_UNDYING_SKIPPED_EVENT",
    "HauntedOneTapBuffIntent",
    "HauntedOneUndyingReturnIntent",
    "P2_B3_40_INTENT_TYPES",
    "P2_B3_40_OPS",
    "P2_B3_40_ORACLE_IDS",
    "bind_p2_b3_40_effect",
    "can_spend_blue_as_any_color_for_grant",
    "cleanup_p2_b3_40_end_of_turn",
    "creature_subtypes",
    "execute_p2_b3_40_intent",
    "extract_activated_abilities",
    "has_all_creature_types",
    "haunted_one_active_for_owner",
    "haunted_one_affected_creatures",
    "horror_cards_controlled",
    "is_artifact_card",
    "is_commander_card",
    "is_creature_card",
    "is_horror_card",
    "legal_opponent_artifacts",
    "shares_creature_type",
    "spend_blue_as_any_color",
]

"""Stage B semantic runtime for P2 Bundle ``p2-b3-29`` (``p2-sb-89``).

Cards wired:
1. Unbreathing Horde (``e6cd9203-e4d3-4d9f-b59f-4e454fc5a477``)
   - ``{2}{B}`` Creature — Zombie (0/0)
   - Replacement (ETB): ``This creature enters with a +1/+1 counter on it for
     each other Zombie you control and each Zombie card in your graveyard.``
   - Replacement (damage prevention): ``If this creature would be dealt damage,
     prevent that damage and remove a +1/+1 counter from it.``
     * Prevents the damage even if it has zero +1/+1 counters (CR 615.1 / ruling).
     * Removes at most one +1/+1 counter per damage event regardless of amount.
     * If damage cannot be prevented (``preventable=False``), damage is NOT
       prevented, but one +1/+1 counter is still removed if present.

2. Unlicensed Disintegration (``eaa2ff39-c3cf-428b-a2f1-a6a99a2c806b``)
   - ``{1}{B}{R}`` Instant
   - ``Destroy target creature. If you control an artifact, Unlicensed
     Disintegration deals 3 damage to that creature's controller.``
   - Revalidates target creature on resolution (battlefield, not phased out,
     currently a creature).
   - Snapshots the creature's controller before destruction (CR 608.2h): if the
     creature is indestructible or regenerated, the 3 damage is still dealt
     when the caster controls an artifact.
   - Reuses ``quorune.destruction.destroy_permanent_refs`` and
     ``quorune.damage.resolve_damage_batch``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts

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


def _card_type_parts(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    """Return casefolded ``(types, subtypes, supertypes)`` for ``card``."""
    eff_fn = getattr(host, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            eff = eff_fn(card)
            if isinstance(eff, Mapping):
                raw_tl = str(eff.get("type_line") or "")
                types, subtypes, supertypes = type_parts(raw_tl)
                t_set = {str(t).casefold() for t in types if t}
                s_set = {str(s).casefold() for s in subtypes if s}
                sup_set = {str(p).casefold() for p in supertypes if p}
                if eff.get("types"):
                    t_set |= {str(t).casefold() for t in eff["types"] if t}
                if eff.get("subtypes"):
                    s_set |= {str(s).casefold() for s in eff["subtypes"] if s}
                if eff.get("supertypes"):
                    sup_set |= {str(p).casefold() for p in eff["supertypes"] if p}
                if t_set or s_set:
                    return t_set, s_set, sup_set
        except Exception:
            pass

    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        t_set = {str(t).casefold() for t in (chars.get("types") or ()) if t}
        s_set = {str(s).casefold() for s in (chars.get("subtypes") or ()) if s}
        sup_set = {str(p).casefold() for p in (chars.get("supertypes") or ()) if p}
        tl = str(chars.get("type_line") or "")
        if tl:
            types, subtypes, supertypes = type_parts(tl)
            t_set |= {str(t).casefold() for t in types if t}
            s_set |= {str(s).casefold() for s in subtypes if s}
            sup_set |= {str(p).casefold() for p in supertypes if p}
        if t_set or s_set:
            return t_set, s_set, sup_set

    card_db = getattr(host, "card_db", None)
    if card_db is not None and not getattr(card, "is_token", False):
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name and hasattr(card_db, "lookup"):
            try:
                rec = card_db.lookup(str(name))
                if rec is not None:
                    tl = str(getattr(rec, "type_line", "") or "")
                    if tl:
                        types, subtypes, supertypes = type_parts(tl)
                        return (
                            {str(t).casefold() for t in types if t},
                            {str(s).casefold() for s in subtypes if s},
                            {str(p).casefold() for p in supertypes if p},
                        )
            except Exception:
                pass
    return set(), set(), set()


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
        ref = str(raw.get("ref") or raw.get("id") or raw.get("object") or "").strip()
    else:
        ref = str(raw).strip()
    if not ref:
        raise ValueError(f"{UNLICENSED_DISINTEGRATION_NAME} target reference cannot be empty")
    return ref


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


def _find_card(host: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    card = host.state.cards.get(ref)
    if card is not None:
        return card
    for candidate in host.state.cards.values():
        if candidate.ref == ref:
            return candidate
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

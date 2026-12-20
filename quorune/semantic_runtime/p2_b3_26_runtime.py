"""Stage B semantic runtime for P2 Bundle ``p2-b3-26`` (``p2-sb-86``).

Cards wired end-to-end:
1. Phyresis Outbreak (``47148b5d-3850-4614-822e-6ef2755996f8``)
   - ``{2}{B}`` Sorcery
   - ``Each opponent gets a poison counter. Then each creature your opponents
      control gets -1/-1 until end of turn for each poison counter its
      controller has.``
   - Uses ``CounterChange`` / ``plan_counter_changes`` / ``commit_counter_changes``
     so poison-counter replacements/prohibitions and team poison pools apply.
   - Reads each opponent's live poison count *after* the counter placement, then
     applies a Layer 7c ``UNTIL_END_OF_TURN`` ``modify_power_toughness`` effect
     to the snapshot of creatures each opponent currently controls (CR 611.2c).

2. Cruel Revival (``836d074a-8888-42a0-8dce-11ffce00d2f5``)
   - ``{4}{B}`` Instant
   - ``Destroy target non-Zombie creature. It can't be regenerated. Return up to
      one target Zombie card from your graveyard to your hand.``
   - Re-validates each target at resolution (CR 608.2b): if the creature left
     the battlefield or gained the Zombie subtype, it is not destroyed, while a
     still-legal Zombie target in the controller's graveyard still returns to
     hand; if the Zombie target left the graveyard or lost Zombie, the creature
     is still destroyed.
   - Reuses ``destroy_permanent_refs(..., regeneration_prohibited=True)`` and
     ``sink.move_card(object_id, "hand", controller=owner, reason=...)``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

PHYRESIS_OUTBREAK_ORACLE_ID = "47148b5d-3850-4614-822e-6ef2755996f8"
PHYRESIS_OUTBREAK_NAME = "Phyresis Outbreak"
PHYRESIS_OUTBREAK_TEMPLATE_ID = "p2-b3-26-phyresis-outbreak-v1"
PHYRESIS_OUTBREAK_CAPABILITY = "spell.phyresis_outbreak.poison_and_minus_pt"
PHYRESIS_OUTBREAK_OP = "p2_b3_26_phyresis_outbreak"
PHYRESIS_OUTBREAK_DEPS: tuple[str, ...] = (
    PHYRESIS_OUTBREAK_CAPABILITY,
    "counter.producer.fixed_player_effect",
)

CRUEL_REVIVAL_ORACLE_ID = "836d074a-8888-42a0-8dce-11ffce00d2f5"
CRUEL_REVIVAL_NAME = "Cruel Revival"
CRUEL_REVIVAL_TEMPLATE_ID = "p2-b3-26-cruel-revival-v1"
CRUEL_REVIVAL_CAPABILITY = "spell.cruel_revival.destroy_non_zombie_return_zombie"
CRUEL_REVIVAL_OP = "p2_b3_26_cruel_revival"
CRUEL_REVIVAL_DEPS: tuple[str, ...] = (
    CRUEL_REVIVAL_CAPABILITY,
    "card.return.own_graveyard_to_owner_hand",
)

P2_B3_26_OPS: frozenset[str] = frozenset({
    PHYRESIS_OUTBREAK_OP,
    CRUEL_REVIVAL_OP,
})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _card_type_line(host: Any, card: Any) -> str:
    """Best-effort type line lookup for a card instance."""
    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        tl = str(chars.get("type_line") or "").strip()
        if tl:
            return tl
    card_db = getattr(host, "card_db", None)
    if card_db is not None and not getattr(card, "is_token", False):
        rec = None
        oid = getattr(card, "oracle_id", "")
        if oid and hasattr(card_db, "lookup_by_oracle_id"):
            try:
                rec = card_db.lookup_by_oracle_id(str(oid))
            except Exception:
                rec = None
        if rec is None and hasattr(card_db, "lookup"):
            name = getattr(card, "printed_name", None) or getattr(card, "name", None)
            if name:
                try:
                    rec = card_db.lookup(str(name))
                except Exception:
                    rec = None
        if rec is not None:
            tl = str(getattr(rec, "type_line", "") or "").strip()
            if tl:
                return tl
    return ""


def _card_types(host: Any, card: Any) -> set[str]:
    """Return casefolded card types for a CardInstance."""
    from ..characteristic_evaluation import type_parts

    public_query = getattr(host, "_public_object_query_result", None)
    if callable(public_query):
        try:
            result = public_query(card)
            types = getattr(result, "types", None)
            if types is not None:
                return {str(t).casefold() for t in types if t}
        except Exception:
            pass
    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        raw_types = chars.get("card_types") or chars.get("types")
        if raw_types:
            return {str(t).casefold() for t in raw_types if t}
    tl = _card_type_line(host, card)
    if tl:
        types, _, _ = type_parts(tl)
        return {str(t).casefold() for t in types if t}
    return set()


def _card_subtypes(host: Any, card: Any) -> set[str]:
    """Return casefolded subtypes for a CardInstance."""
    from ..characteristic_evaluation import type_parts

    public_query = getattr(host, "_public_object_query_result", None)
    if callable(public_query):
        try:
            result = public_query(card)
            subtypes = getattr(result, "subtypes", None)
            if subtypes is not None:
                return {str(s).casefold() for s in subtypes if s}
        except Exception:
            pass
    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        raw_subtypes = chars.get("subtypes")
        if raw_subtypes:
            return {str(s).casefold() for s in raw_subtypes if s}
    tl = _card_type_line(host, card)
    if tl:
        _, subs, _ = type_parts(tl)
        return {str(s).casefold() for s in subs if s}
    return set()


def _card_is_creature(host: Any, card: Any) -> bool:
    return "creature" in _card_types(host, card)


def _card_is_zombie(host: Any, card: Any) -> bool:
    return "zombie" in _card_subtypes(host, card)


def _extract_target_ref(raw: Any) -> str:
    if isinstance(raw, Mapping):
        return str(raw.get("ref") or raw.get("id") or raw.get("object") or "").strip()
    return str(raw or "").strip()


def _find_card_by_ref(host: Any, ref: str) -> Any | None:
    if not ref:
        return None
    cards = host.state.cards
    if ref in cards:
        return cards[ref]
    for card in cards.values():
        if card.ref == ref or card.object_id == ref:
            return card
    return None


def legal_cruel_revival_zombie_refs(host: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of Zombie cards in ``controller``'s graveyard."""
    return tuple(
        sorted(
            card.ref
            for card in host.state.cards.values()
            if card.zone == "graveyard"
            and card.owner == controller
            and _card_is_zombie(host, card)
        )
    )


def _source_ids_from_item(host: Any, item: Any) -> tuple[str | None, str | None]:
    src_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None) or None
    src_lid = None
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        src_lid = ctx.get("source_logical_object_id") or None
    if src_oid and not src_lid:
        src_card = host.state.cards.get(src_oid)
        if src_card is not None:
            src_lid = str(getattr(src_card, "logical_object_id", "") or "") or None
    return (str(src_oid) if src_oid else None, str(src_lid) if src_lid else None)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PhyresisOutbreakIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None = None
    source_logical_object_id: str | None = None
    reason: str = PHYRESIS_OUTBREAK_NAME


@dataclass(frozen=True, slots=True)
class CruelRevivalIntent:
    actor: str
    stack_ref: str
    target_creature_ref: str | None = None
    target_zombie_ref: str | None = None
    reason: str = CRUEL_REVIVAL_NAME


P2_B3_26_INTENT_TYPES = (
    PhyresisOutbreakIntent,
    CruelRevivalIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_p2_b3_26_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    """Bind ``p2_b3_26_*`` raw effects from a resolving StackItem to intents."""
    op = raw_effect.get("op")
    if op == PHYRESIS_OUTBREAK_OP:
        src_oid, src_lid = _source_ids_from_item(host, item)
        return PhyresisOutbreakIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            source_object_id=src_oid,
            source_logical_object_id=src_lid,
            reason=PHYRESIS_OUTBREAK_NAME,
        )
    if op == CRUEL_REVIVAL_OP:
        targets = tuple(getattr(item, "targets", ()) or ())
        creature_ref = _extract_target_ref(targets[0]) if len(targets) >= 1 else None
        zombie_ref = _extract_target_ref(targets[1]) if len(targets) >= 2 else None
        return CruelRevivalIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            target_creature_ref=creature_ref or None,
            target_zombie_ref=zombie_ref or None,
            reason=CRUEL_REVIVAL_NAME,
        )
    return None


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def execute_phyresis_outbreak_intent(
    sink: Any,
    intent: PhyresisOutbreakIntent,
) -> dict[str, Any]:
    """Execute Phyresis Outbreak: poison each opponent, then -P/-P their creatures."""
    from ..continuous_effect_model import (
        ContinuousEffectDuration,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import (
        ResolutionEffectSource,
        create_resolution_continuous_effect,
    )
    from ..counter_state import (
        CounterChange,
        commit_counter_changes,
        plan_counter_changes,
    )
    from ..rules.p2_common import apnap_order

    actor_player = sink.state.players.get(intent.actor)
    if actor_player is None or not actor_player.in_game:
        return {"poisoned": (), "modified": (), "skipped": "actor_not_in_game"}

    all_seats = tuple(str(s) for s in sink.state.players.keys())
    active_seat = str(getattr(sink.state, "active_player", None) or intent.actor)
    if active_seat not in all_seats:
        active_seat = intent.actor
    ordered_opponents = tuple(
        seat
        for seat in apnap_order(all_seats, active_seat)
        if seat != intent.actor and sink.state.players[seat].in_game
    )

    if not ordered_opponents:
        return {"poisoned": (), "modified": ()}

    # Step 1: Each opponent gets a poison counter (respecting replacements/prohibitions).
    changes = tuple(
        CounterChange("player", opp, "poison", 1)
        for opp in ordered_opponents
    )
    plan = plan_counter_changes(sink, changes)
    commit_counter_changes(sink, plan)

    sink._log(
        intent.actor,
        "player.counter_gain",
        f"{PHYRESIS_OUTBREAK_NAME}: each opponent gets a poison counter.",
        {
            "counter": "poison",
            "amount": 1,
            "players": list(ordered_opponents),
            "source": intent.stack_ref,
            "reason": intent.reason,
        },
        importance=1,
        changed_players=list(ordered_opponents),
    )

    # Step 2: Snapshot each opponent's live poison count *after* placement.
    poison_by_opponent: dict[str, int] = {
        opp: max(0, int(getattr(sink.state.players[opp], "poison", 0)))
        for opp in ordered_opponents
    }

    source_oid = intent.source_object_id or None
    source_lid = intent.source_logical_object_id or None
    if source_oid and not source_lid:
        src_card = sink.state.cards.get(source_oid)
        if src_card is not None:
            source_lid = str(getattr(src_card, "logical_object_id", "") or "") or None
    source = ResolutionEffectSource(
        object_id=source_oid,
        logical_object_id=source_lid,
        stack_ref=intent.stack_ref,
    )

    # Snapshot affected creatures (CR 611.2c: locked at resolution).
    affected = sorted(
        (
            card
            for card in sink.state.cards.values()
            if card.zone == "battlefield"
            and not card.phased_out
            and card.controller in poison_by_opponent
            and poison_by_opponent[card.controller] > 0
            and _card_is_creature(sink, card)
        ),
        key=lambda c: c.ref,
    )

    modified_refs: list[str] = []
    for card in affected:
        penalty = poison_by_opponent[card.controller]
        create_resolution_continuous_effect(
            sink,
            source=source,
            targets=(card,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            operations=(ContinuousOperation("modify_power_toughness", (-penalty, -penalty)),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        modified_refs.append(card.ref)
        sink._log(
            intent.actor,
            "effect.modify",
            f"{card.ref} gets -{penalty}/-{penalty} until end of turn ({PHYRESIS_OUTBREAK_NAME}).",
            {
                "object": card.ref,
                "power_delta": -penalty,
                "toughness_delta": -penalty,
                "poison_count": penalty,
                "controller": card.controller,
                "duration": "until_end_of_turn",
                "reason": intent.reason,
            },
            importance=1,
            changed_objects=[card.object_id],
        )

    return {
        "poisoned": ordered_opponents,
        "poison_counts": dict(poison_by_opponent),
        "modified": tuple(modified_refs),
    }


def execute_cruel_revival_intent(
    sink: Any,
    intent: CruelRevivalIntent,
) -> dict[str, Any]:
    """Execute Cruel Revival: destroy non-Zombie creature (no regen), return up to one Zombie."""
    from ..destruction import destroy_permanent_refs

    actor_player = sink.state.players.get(intent.actor)
    if actor_player is None or not actor_player.in_game:
        return {"destroyed": (), "returned": None, "skipped": "actor_not_in_game"}

    # Re-validate target 0: non-Zombie creature on the battlefield.
    target_creature = _find_card_by_ref(sink, intent.target_creature_ref) if intent.target_creature_ref else None
    creature_legal = (
        target_creature is not None
        and target_creature.zone == "battlefield"
        and not target_creature.phased_out
        and _card_is_creature(sink, target_creature)
        and not _card_is_zombie(sink, target_creature)
    )

    # Re-validate target 1 (optional): Zombie card in controller's graveyard.
    target_zombie = _find_card_by_ref(sink, intent.target_zombie_ref) if intent.target_zombie_ref else None
    zombie_legal = (
        target_zombie is not None
        and target_zombie.zone == "graveyard"
        and target_zombie.owner == intent.actor
        and _card_is_zombie(sink, target_zombie)
    )

    # CR 608.2b: if all chosen targets are illegal, the spell doesn't resolve.
    if not creature_legal and not zombie_legal:
        return {
            "destroyed": (),
            "returned": None,
            "skipped": "all_targets_illegal",
        }

    destroyed_refs: tuple[str, ...] = ()
    if creature_legal and target_creature is not None:
        result = destroy_permanent_refs(
            sink,
            (target_creature.ref,),
            actor=intent.actor,
            reason=intent.reason,
            regeneration_prohibited=True,
        )
        destroyed_refs = tuple(
            entry.object_ref
            for entry in getattr(result, "entries", ())
            if getattr(entry, "disposition", None) is not None
            and getattr(entry.disposition, "value", str(entry.disposition)) == "destroyed"
        ) or (tuple(result.died_object_ids) if getattr(result, "died_object_ids", ()) else ())

    returned_ref: str | None = None
    if zombie_legal and target_zombie is not None:
        moved = sink.move_card(
            target_zombie.object_id,
            "hand",
            controller=target_zombie.owner,
            reason=intent.reason,
        )
        returned_ref = getattr(moved, "ref", target_zombie.ref)
        sink._log(
            intent.actor,
            "zone.change",
            f"{CRUEL_REVIVAL_NAME}: returned {returned_ref} from graveyard to {intent.actor}'s hand.",
            {
                "object": returned_ref,
                "from_zone": "graveyard",
                "to_zone": "hand",
                "owner": intent.actor,
                "reason": intent.reason,
            },
            importance=1,
            changed_objects=[getattr(moved, "object_id", target_zombie.object_id)],
            changed_players=[intent.actor],
        )

    return {
        "destroyed": destroyed_refs,
        "returned": returned_ref,
        "creature_legal": creature_legal,
        "zombie_legal": zombie_legal,
    }


def execute_p2_b3_26_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, PhyresisOutbreakIntent):
        return execute_phyresis_outbreak_intent(sink, intent)
    if isinstance(intent, CruelRevivalIntent):
        return execute_cruel_revival_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b3-26 intent: {type(intent).__name__}")


P2_B3_26_HANDLERS: tuple[Any, ...] = ()

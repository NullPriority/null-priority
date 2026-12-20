"""Stage B semantic runtime for P2 Bundle ``p2-b3-28`` (``p2-sb-88``).

Cards wired end-to-end:
1. Laboratory Drudge (``1c6a0d19-c7dd-4353-95ad-dfdef2d5d2d9``)
   - ``{3}{U}`` Creature — Zombie Horror (3/4)
   - ``At the beginning of each end step, draw a card if you've cast a spell from
     a graveyard or activated an ability of a card in a graveyard this turn.``
   - Intervening-if (CR 603.4): checks current-turn graveyard spell casts
     (via ``state.turn_history`` with ``origin == "graveyard"`` and/or
     ``state.events``) and current-turn graveyard card activations (via
     ``state.events``), then re-checks on resolution before drawing 1 card.

2. Provoke the Trolls (``ac844303-487b-49e9-9170-02892153ca6a``)
   - ``{3}{R}`` Instant
   - ``Provoke the Trolls deals 3 damage to any target. If a creature is dealt
     damage this way, it gets +5/+0 until end of turn.``
   - Reuses ``resolve_damage_batch`` / ``DamageProposal`` / ``source_snapshot``
     / ``recipient_snapshot`` and inspects the resolved ``DamageEvent`` results
     so prevention (``dealt_amount == 0``) skips the boost and redirection
     applies ``+5/+0`` until end of turn (Layer 7c ``modify_power_toughness``)
     to whichever creature was actually dealt damage.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

LABORATORY_DRUDGE_ORACLE_ID = "1c6a0d19-c7dd-4353-95ad-dfdef2d5d2d9"
LABORATORY_DRUDGE_NAME = "Laboratory Drudge"
LABORATORY_DRUDGE_TEMPLATE_ID = "p2-b3-28-laboratory-drudge-end-step-draw-v1"
LABORATORY_DRUDGE_CAPABILITY = "trigger.end_step.if_graveyard_cast_or_activate_draw"
LABORATORY_DRUDGE_OP = "p2_b3_28_laboratory_drudge_draw"
LABORATORY_DRUDGE_DEPS: tuple[str, ...] = (
    LABORATORY_DRUDGE_CAPABILITY,
    "zone.draw.library_to_hand",
    "trigger.placement.apnap",
)

PROVOKE_THE_TROLLS_ORACLE_ID = "ac844303-487b-49e9-9170-02892153ca6a"
PROVOKE_THE_TROLLS_NAME = "Provoke the Trolls"
PROVOKE_THE_TROLLS_TEMPLATE_ID = "p2-b3-28-provoke-the-trolls-v1"
PROVOKE_THE_TROLLS_CAPABILITY = "spell.provoke_the_trolls.damage_and_conditional_power_boost"
PROVOKE_THE_TROLLS_OP = "p2_b3_28_provoke_the_trolls"
PROVOKE_THE_TROLLS_DEPS: tuple[str, ...] = (
    PROVOKE_THE_TROLLS_CAPABILITY,
    "damage.amount.positive",
    "target.revalidate_resolution",
    "continuous.power_toughness.modify_until_eot",
)
PROVOKE_DAMAGE_AMOUNT = 3
PROVOKE_POWER_BONUS = 5
PROVOKE_TOUGHNESS_BONUS = 0

P2_B3_28_OPS: frozenset[str] = frozenset({
    LABORATORY_DRUDGE_OP,
    PROVOKE_THE_TROLLS_OP,
})

_CAST_EVENT_CODES = frozenset({"stack.cast", "spell.cast"})
_ACTIVATE_EVENT_CODES = frozenset({"stack.activate", "ability.activate", "ability.activated"})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _zone_value(mapping: Mapping[str, Any], *keys: str) -> str:
    for key in keys:
        val = mapping.get(key)
        if val is not None:
            text = str(val).strip().casefold()
            if text:
                return text
    return ""


def _source_card_is_in_graveyard(state: Any, details: Mapping[str, Any]) -> bool:
    cards = getattr(state, "cards", None) or {}
    source_oid = details.get("source_object_id") or details.get("object_id")
    if source_oid and source_oid in cards:
        return str(getattr(cards[source_oid], "zone", "") or "").casefold() == "graveyard"
    source_ref = details.get("source") or details.get("object")
    if source_ref:
        ref_str = str(source_ref)
        for card in cards.values():
            if getattr(card, "ref", None) == ref_str:
                return str(getattr(card, "zone", "") or "").casefold() == "graveyard"
    return False


def controller_cast_or_activated_from_graveyard_this_turn(
    state: Any,
    controller: str,
) -> bool:
    """Return True if ``controller`` cast a spell from a graveyard or activated
    an ability of a card in a graveyard during the current turn."""
    turn_seq = getattr(state, "turn_sequence", None)

    # 1. Authoritative turn_history journal (spell_cast with origin == "graveyard").
    history = getattr(state, "turn_history", None)
    if history is not None:
        hist_turn = getattr(history, "turn_sequence", None)
        if turn_seq is None or hist_turn == turn_seq:
            for fact in getattr(history, "events", ()) or ():
                if getattr(fact, "kind", None) != "spell_cast":
                    continue
                if getattr(fact, "actor", None) != controller:
                    continue
                origin = str(getattr(fact, "origin", "") or "").casefold()
                if origin == "graveyard":
                    return True

    # 2. Event log (covers both graveyard spell casts and activated abilities
    #    of cards in a graveyard).
    for ev in getattr(state, "events", ()) or ():
        if isinstance(ev, Mapping):
            code = str(ev.get("code") or ev.get("kind") or ev.get("type") or "")
            ev_turn = ev.get("turn_sequence")
            if ev_turn is None:
                ev_turn = ev.get("turn")
            if turn_seq is not None and ev_turn not in (None, turn_seq):
                continue
            details = ev.get("details")
            if not isinstance(details, Mapping):
                details = ev
            actor = details.get("controller") or ev.get("controller") or ev.get("actor")
        else:
            code = str(getattr(ev, "code", "") or "")
            ev_turn = getattr(ev, "turn_sequence", None)
            if turn_seq is not None and ev_turn not in (None, turn_seq):
                continue
            details = getattr(ev, "details", None)
            if not isinstance(details, Mapping):
                details = {}
            actor = details.get("controller") or getattr(ev, "actor", None)

        if actor != controller:
            continue

        if code in _CAST_EVENT_CODES:
            origin = _zone_value(details, "origin", "from_zone", "cast_origin", "source_zone", "from")
            if origin == "graveyard":
                return True
        elif code in _ACTIVATE_EVENT_CODES:
            source_zone = _zone_value(details, "source_zone", "from_zone", "origin", "zone", "from")
            if source_zone == "graveyard":
                return True
            if not source_zone and _source_card_is_in_graveyard(state, details):
                return True

    return False


def _extract_single_target_ref(item: Any) -> str:
    """Extract the single target ref (player seat or permanent ref) from a StackItem."""
    targets = tuple(getattr(item, "targets", ()) or ())
    if not targets:
        raise ValueError(f"{PROVOKE_THE_TROLLS_NAME} requires a target")
    raw = targets[0]
    if isinstance(raw, Mapping):
        ref = str(raw.get("id") or raw.get("ref") or raw.get("target") or raw.get("player") or "").strip()
    else:
        ref = str(raw).strip()
    if not ref:
        raise ValueError(f"{PROVOKE_THE_TROLLS_NAME} target reference is empty")
    return ref


def _draw_one_card(sink: Any, player: str, *, reason: str) -> None:
    """Draw 1 card for ``player`` using the engine's canonical draw method."""
    if hasattr(sink, "draw"):
        sink.draw(player, 1, reason=reason, private=True)
        return
    if hasattr(sink, "draw_cards"):
        try:
            sink.draw_cards(player, 1, reason=reason)
        except TypeError:
            sink.draw_cards(player, 1)
        return
    raise RuntimeError(f"{type(sink).__name__} does not provide draw or draw_cards")


def _damage_event_hit_creature(event: Any) -> bool:
    if int(getattr(event, "dealt_amount", 0) or 0) <= 0:
        return False
    if not getattr(event, "target_object_id", None):
        return False
    target_kind = str(getattr(event, "target_kind", "") or "").casefold()
    if target_kind == "creature":
        return True
    target_types = getattr(event, "target_types", ()) or ()
    return any(str(t).casefold() == "creature" for t in target_types)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LaboratoryDrudgeDrawIntent:
    actor: str
    stack_ref: str
    reason: str = LABORATORY_DRUDGE_NAME


@dataclass(frozen=True, slots=True)
class ProvokeTheTrollsIntent:
    actor: str
    stack_ref: str
    target_ref: str
    source_object_id: str | None = None
    source_logical_object_id: str | None = None
    reason: str = PROVOKE_THE_TROLLS_NAME


P2_B3_28_INTENT_TYPES = (
    LaboratoryDrudgeDrawIntent,
    ProvokeTheTrollsIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_p2_b3_28_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    """Bind ``p2_b3_28_*`` raw effects from a resolving StackItem to intents."""
    op = raw_effect.get("op")
    if op == LABORATORY_DRUDGE_OP:
        return LaboratoryDrudgeDrawIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            reason=LABORATORY_DRUDGE_NAME,
        )
    if op == PROVOKE_THE_TROLLS_OP:
        target_ref = _extract_single_target_ref(item)
        src_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None) or None
        src_lid = None
        if isinstance(getattr(item, "context", None), Mapping):
            src_lid = item.context.get("source_logical_object_id") or None
        if src_oid and not src_lid:
            src_card = host.state.cards.get(src_oid)
            if src_card is not None:
                src_lid = str(getattr(src_card, "logical_object_id", "") or "") or None
        return ProvokeTheTrollsIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            target_ref=target_ref,
            source_object_id=str(src_oid) if src_oid else None,
            source_logical_object_id=str(src_lid) if src_lid else None,
            reason=PROVOKE_THE_TROLLS_NAME,
        )
    return None


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def execute_laboratory_drudge_draw_intent(
    sink: Any,
    intent: LaboratoryDrudgeDrawIntent,
) -> dict[str, Any]:
    """CR 603.4 intervening-if: draw a card iff controller cast a spell from a
    graveyard or activated an ability of a card in a graveyard this turn."""
    player = sink.state.players.get(intent.actor)
    if player is None or not player.in_game:
        return {"drawn": False, "skipped": "player_not_in_game"}

    if not controller_cast_or_activated_from_graveyard_this_turn(sink.state, intent.actor):
        sink._log(
            intent.actor,
            "trigger.intervening_if_false",
            f"{LABORATORY_DRUDGE_NAME}: {intent.actor} has not cast a spell from a graveyard or activated an ability of a card in a graveyard this turn.",
            {"controller": intent.actor, "source": intent.stack_ref, "reason": intent.reason},
            importance=1,
            changed_players=[intent.actor],
        )
        return {"drawn": False, "skipped": "no_graveyard_cast_or_activation"}

    _draw_one_card(sink, intent.actor, reason=intent.reason)
    return {"drawn": True}


def execute_provoke_the_trolls_intent(
    sink: Any,
    intent: ProvokeTheTrollsIntent,
) -> dict[str, Any]:
    """Deal 3 damage to any target; if a creature is dealt damage this way, it
    gets +5/+0 until end of turn."""
    from ..continuous_effect_model import (
        ContinuousEffectDuration,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import (
        ResolutionEffectSource,
        create_resolution_continuous_effect,
    )
    from ..damage import DamageProposal, resolve_damage_batch
    from ..rules.damage_snapshots import recipient_snapshot, source_snapshot

    state = sink.state
    src_card = state.cards.get(intent.source_object_id) if intent.source_object_id else None
    src_ref = src_card.ref if src_card is not None else intent.stack_ref

    src_snap = source_snapshot(
        sink,
        src_ref,
        controller=intent.actor,
        source_card=src_card,
    )
    rec_snap = recipient_snapshot(
        sink,
        intent.target_ref,
        actor=intent.actor,
    )

    batch = resolve_damage_batch(
        sink,
        (
            DamageProposal(
                proposal_id=f"provoke-the-trolls:{state.revision}:{state.event_sequence + 1}",
                source=src_snap,
                recipient=rec_snap,
                amount=PROVOKE_DAMAGE_AMOUNT,
                combat=False,
                reason=intent.reason,
                effect_controller=intent.actor,
            ),
        ),
    )

    source_oid = intent.source_object_id or None
    source_lid = intent.source_logical_object_id or None
    if source_oid and not source_lid and src_card is not None:
        source_lid = str(getattr(src_card, "logical_object_id", "") or "") or None
    effect_source = ResolutionEffectSource(
        object_id=source_oid,
        logical_object_id=source_lid,
        stack_ref=intent.stack_ref,
    )

    boosted_refs: list[str] = []
    seen_oids: set[str] = set()
    total_dealt = 0

    for event in batch.events:
        dealt = int(getattr(event, "dealt_amount", 0) or 0)
        total_dealt += max(0, dealt)
        if not _damage_event_hit_creature(event):
            continue
        target_oid = str(event.target_object_id)
        if target_oid in seen_oids:
            continue
        seen_oids.add(target_oid)
        card = state.cards.get(target_oid)
        if card is None or card.zone != "battlefield" or card.phased_out:
            continue
        create_resolution_continuous_effect(
            sink,
            source=effect_source,
            targets=(card,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            operations=(
                ContinuousOperation(
                    "modify_power_toughness",
                    (PROVOKE_POWER_BONUS, PROVOKE_TOUGHNESS_BONUS),
                ),
            ),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        boosted_refs.append(card.ref)
        sink._log(
            intent.actor,
            "effect.modify",
            f"{card.ref} got +{PROVOKE_POWER_BONUS}/+{PROVOKE_TOUGHNESS_BONUS} until end of turn ({PROVOKE_THE_TROLLS_NAME}).",
            {
                "object": card.ref,
                "power_delta": PROVOKE_POWER_BONUS,
                "toughness_delta": PROVOKE_TOUGHNESS_BONUS,
                "reason": intent.reason,
            },
            importance=1,
            changed_objects=[card.object_id],
        )

    return {
        "damage_dealt": total_dealt,
        "boosted": tuple(boosted_refs),
    }


def execute_p2_b3_28_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, LaboratoryDrudgeDrawIntent):
        return execute_laboratory_drudge_draw_intent(sink, intent)
    if isinstance(intent, ProvokeTheTrollsIntent):
        return execute_provoke_the_trolls_intent(sink, intent)
    raise TypeError(f"Unsupported p2-b3-28 intent: {type(intent).__name__}")


# No custom SemanticHandler classes needed; both ops bind directly via
# bind_p2_b3_28_effect and execute via execute_p2_b3_28_intent.
P2_B3_28_HANDLERS: tuple[Any, ...] = ()

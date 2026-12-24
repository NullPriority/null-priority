"""Semantic runtime for Tahngarth, First Mate (C19).

Oracle text:
- ``Tahngarth can't be blocked by more than one creature.``
  (Compiled via intrinsic-maximum-blockers-v1 / declaration restriction owner.)
- ``Whenever an opponent attacks with one or more creatures, if Tahngarth is
  tapped, you may have that opponent gain control of Tahngarth until end of
  combat. If you do, choose a player or planeswalker that opponent is attacking.
  Tahngarth is attacking that player or planeswalker.``

Rules enforced:
- CR 508.3 / 508.4: enters combat attacking without being declared; does not
  fire attack triggers, bypasses Propaganda / defender / can't-attack / goad /
  summoning sickness.
- CR 511.2 / 613.1b: Layer 2 control change expires at end of combat via the
  canonical ``control_effects.gain_control_of_refs`` journal.
- CR 603.4: intervening "if Tahngarth is tapped" checked at both trigger time
  and resolution time.
- CR 800.4a: fails closed cleanly if the attacking opponent has left the game.
- Scryfall rulings (2019-08-23):
  1. If no creature is still attacking a player/planeswalker at resolution, that
     recipient can't be chosen; if none remain and control is given, Tahngarth
     still changes control until end of combat but isn't attacking.
  2. Effects restricting attacking (Propaganda, defender, etc.) don't stop it.
  3. Attacking a planeswalker does not allow attacking that planeswalker's
     controller unless the opponent is also attacking that player.
  4. Control change and becoming attacking happen atomically inside resolution.
  5. Commander damage stays tracked per physical commander regardless of controller.
  6. Tahngarth may end up attacking its owner.
  7. Never declared as an attacker — no attack triggers fire.
  8. Combined with menace (min 2 blockers), max 1 blocker makes it unblockable.
  9. Control change does not untap Tahngarth.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..combat_relationship_state import AttackDeclarationAssignment
from ..continuous_effect_model import ContinuousEffectDuration
from ..continuous_effect_state import ResolutionEffectSource
from ..control_effects import gain_control_of_refs
from ..entity_models import CardInstance
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import shared_card_type_line_e0a3a392 as _card_type_line

TAHNGARTH_NAME = "Tahngarth, First Mate"
TAHNGARTH_TEMPLATE_ID = "tahngarth-first-mate-attack-hand-off-v1"
TAHNGARTH_OP = "tahngarth_first_mate_attack_hand_off"
TAHNGARTH_RECIPIENT_OP = "tahngarth_first_mate_choose_recipient"
TAHNGARTH_HANDOFF_HANDLER_ID = "choice.tahngarth_first_mate.handoff.v1"
TAHNGARTH_RECIPIENT_HANDLER_ID = "choice.tahngarth_first_mate.recipient.v1"
TAHNGARTH_CAPABILITY = "trigger.combat.tapped_opponent_attack_lend_attacking_until_eoc"
TAHNGARTH_EVENT = "combat.tahngarth_first_mate.resolved"
TAHNGARTH_DECLINED_EVENT = "combat.tahngarth_first_mate.declined"
TAHNGARTH_OPTION_GIVE = "give_control"
TAHNGARTH_OPTION_DECLINE = "decline"
TAHNGARTH_HANDOFF_OPTIONS: tuple[str, ...] = (
    TAHNGARTH_OPTION_GIVE,
    TAHNGARTH_OPTION_DECLINE,
)

TAHNGARTH_FIRST_MATE_OPS: frozenset[str] = frozenset(
    {
        TAHNGARTH_OP,
        TAHNGARTH_RECIPIENT_OP,
    }
)


@dataclass(frozen=True, slots=True)
class TahngarthFirstMateIntent:
    """Atomic resolution intent for Tahngarth, First Mate's triggered ability."""

    actor: str
    source_ref: str
    source_object_id: str
    source_logical_object_id: str
    attacking_opponent: str
    stack_ref: str
    give_control: bool
    chosen_recipient: str = ""
    chosen_recipient_logical_id: str | None = None
    turn_sequence: int | None = None


TAHNGARTH_FIRST_MATE_INTENT_TYPES = (TahngarthFirstMateIntent,)


def _active_seats(host_or_query: Any, state: Any) -> set[str]:
    active = getattr(host_or_query, "active_seats", None)
    if active is not None:
        return set(active)
    eliminated = set(getattr(state, "eliminated_players", ()) or ())
    players = getattr(state, "players", {}) or {}
    return {
        seat
        for seat, pstate in players.items()
        if seat not in eliminated and getattr(pstate, "in_game", True)
    }


def _resolve_source_card(
    host_or_query: Any,
    *,
    source_object_id: str = "",
    source_ref: str = "",
) -> CardInstance | None:
    if source_ref and callable(getattr(host_or_query, "object", None)):
        row = host_or_query.object(source_ref, zones=("battlefield",))
        return row if row is not None and row.object_id == source_object_id else None
    state = _resolve_state(host_or_query)
    if state is None:
        return None
    cards = getattr(state, "cards", None) or {}
    if source_object_id and source_object_id in cards:
        return cards[source_object_id]
    if source_ref:
        for card in cards.values():
            if getattr(card, "ref", None) == source_ref:
                return card
    return None


def _is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if (
        card is None
        or getattr(card, "zone", None) != "battlefield"
        or getattr(card, "phased_out", False)
    ):
        return False
    types, _subtypes, _supertypes = type_parts(_card_type_line(host_or_query, card))
    return "creature" in types and "battle" not in types


def tahngarth_intervening_if_holds(
    host_or_query: Any,
    *,
    source_object_id: str = "",
    source_ref: str = "",
    expected_logical_object_id: str = "",
) -> bool:
    """CR 603.4: check whether the source permanent is still on the battlefield,
    phased in, matches its triggering logical incarnation, and is tapped."""
    card = _resolve_source_card(
        host_or_query,
        source_object_id=source_object_id,
        source_ref=source_ref,
    )
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "phased_out", False):
        return False
    if (
        expected_logical_object_id
        and getattr(card, "logical_object_id", None) != expected_logical_object_id
    ):
        return False
    return bool(getattr(card, "tapped", False))


def opponent_attacked_players_and_planeswalkers(
    host_or_query: Any,
    attacking_opponent: str,
) -> tuple[dict[str, Any], ...]:
    """Return distinct live players and planeswalkers currently being attacked
    by creatures controlled by ``attacking_opponent``.

    - Excludes battles (oracle text specifies player or planeswalker only).
    - Excludes players who left the game or planeswalkers that left/phased out/
      changed logical incarnation or lost the planeswalker type.
    - Excludes a planeswalker's controller unless the opponent is directly
      attacking that player.
    """
    state = _resolve_state(host_or_query)
    if state is None or not attacking_opponent:
        return ()
    combat = getattr(state, "combat", None)
    if combat is None:
        return ()
    active = _active_seats(host_or_query, state)
    if attacking_opponent not in active:
        return ()
    cards = getattr(state, "cards", None) or {}
    attackers = getattr(combat, "attackers", None) or {}
    contexts = getattr(combat, "attack_target_context", None) or {}

    seen: set[tuple[str, str | None]] = set()
    recipients: list[dict[str, Any]] = []
    for attacker_id in sorted(attackers.keys()):
        target = attackers[attacker_id]
        attacker_card = cards.get(attacker_id)
        if (
            attacker_card is None
            or getattr(attacker_card, "zone", None) != "battlefield"
            or getattr(attacker_card, "phased_out", False)
            or getattr(attacker_card, "controller", None) != attacking_opponent
            or getattr(attacker_card, "attacking", None) != target
        ):
            continue
        ctx = contexts.get(attacker_id)
        if not isinstance(ctx, Mapping):
            continue
        kind = ctx.get("kind")
        defending_player = ctx.get("defending_player")
        if kind == "player":
            if (
                type(target) is not str
                or target != defending_player
                or target not in active
                or target == attacking_opponent
            ):
                continue
            key = (target, None)
            if key not in seen:
                seen.add(key)
                recipients.append(
                    {
                        "target": target,
                        "kind": "player",
                        "defending_player": target,
                        "logical_object_id": None,
                    }
                )
        elif kind == "planeswalker":
            logical_id = ctx.get("logical_object_id")
            if type(logical_id) is not str or not logical_id:
                continue
            pw_card = next(
                (
                    c
                    for c in cards.values()
                    if getattr(c, "ref", None) == target
                    or getattr(c, "object_id", None) == target
                ),
                None,
            )
            if (
                pw_card is None
                or getattr(pw_card, "zone", None) != "battlefield"
                or getattr(pw_card, "phased_out", False)
                or getattr(pw_card, "logical_object_id", None) != logical_id
            ):
                continue
            pw_types, _sub, _sup = type_parts(_card_type_line(host_or_query, pw_card))
            if "planeswalker" not in pw_types:
                continue
            pw_controller = getattr(pw_card, "controller", None)
            if (
                type(pw_controller) is not str
                or pw_controller not in active
                or pw_controller == attacking_opponent
            ):
                continue
            pw_ref = str(getattr(pw_card, "ref", target))
            key = (pw_ref, logical_id)
            if key not in seen:
                seen.add(key)
                recipients.append(
                    {
                        "target": pw_ref,
                        "kind": "planeswalker",
                        "defending_player": pw_controller,
                        "logical_object_id": logical_id,
                    }
                )
    recipients.sort(key=lambda r: (0 if r["kind"] == "player" else 1, r["target"]))
    return tuple(recipients)


def bind_tahngarth_first_mate_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind Tahngarth's ``player.attacks`` trigger context to a closed effect mapping."""
    op = raw_effect.get("op")
    if op not in TAHNGARTH_FIRST_MATE_OPS:
        return None
    if op == TAHNGARTH_RECIPIENT_OP:
        return {**raw_effect, "recipients": opponent_attacked_players_and_planeswalkers(
            host, raw_effect["attacking_opponent"],
        )}
    ctx = getattr(item, "context", None) or {}
    actor = str(
        raw_effect.get("controller")
        or getattr(item, "controller", "")
        or ""
    )
    attacking_opponent = str(
        raw_effect.get("attacking_opponent")
        or ctx.get("player")
        or ""
    )
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ctx.get("source_object_id")
        or ""
    )
    source_card = _resolve_source_card(
        host,
        source_object_id=source_object_id,
        source_ref=str(raw_effect.get("source_ref") or ctx.get("source") or ""),
    )
    source_ref = str(
        raw_effect.get("source_ref")
        or ctx.get("source")
        or (getattr(source_card, "ref", "") if source_card is not None else "")
        or ""
    )
    logical_id = str(
        raw_effect.get("source_logical_object_id")
        or ctx.get("source_logical_object_id")
        or (getattr(source_card, "logical_object_id", "") if source_card is not None else "")
        or ""
    )
    state = _resolve_state(host)
    turn_seq = getattr(state, "turn_sequence", None) if state is not None else None
    return {
        "op": TAHNGARTH_OP,
        "version": 1,
        "controller": actor,
        "recipients": opponent_attacked_players_and_planeswalkers(host, attacking_opponent),
        "attacking_opponent": attacking_opponent,
        "source_object_id": source_object_id,
        "source_ref": source_ref,
        "source_logical_object_id": logical_id,
        "stack_ref": str(getattr(item, "ref", "") or raw_effect.get("stack_ref") or ""),
        "turn_sequence": turn_seq,
    }


def _apply_tahngarth_attacking(
    sink: Any,
    card: CardInstance,
    recipient: Mapping[str, Any],
) -> AttackDeclarationAssignment | None:
    """Place ``card`` directly into combat attacking ``recipient`` (CR 508.4).

    Never fires attack triggers and bypasses attack-declaration restrictions.
    """
    state = _resolve_state(sink)
    if state is None or not _is_creature_on_battlefield(sink, card):
        return None
    combat = getattr(state, "combat", None)
    if combat is None:
        return None
    assignment = AttackDeclarationAssignment(
        attacker_object_id=card.object_id,
        target=str(recipient["target"]),
        target_kind=str(recipient["kind"]),
        defending_player=str(recipient["defending_player"]),
        target_logical_object_id=recipient.get("logical_object_id"),
    )
    card.attacking = assignment.target
    combat.attackers[card.object_id] = assignment.target
    combat.attack_target_context[card.object_id] = assignment.target_context
    return assignment


def execute_tahngarth_first_mate_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, tuple[str, ...]]:
    if not isinstance(intent, TahngarthFirstMateIntent):
        raise SemanticNodeError(
            f"Unsupported intent type for tahngarth_first_mate: {type(intent).__name__}"
        )
    if not intent.give_control:
        _log_event(
            sink,
            intent.actor,
            TAHNGARTH_DECLINED_EVENT,
            f"Declined to give control of {TAHNGARTH_NAME} to {intent.attacking_opponent}.",
            {
                "source_ref": intent.source_ref,
                "attacking_opponent": intent.attacking_opponent,
                "stack_ref": intent.stack_ref,
                "reason": "declined",
            },
        )
        return intent.actor, ()

    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{TAHNGARTH_NAME} requires active game state")
    active = _active_seats(sink, state)
    if intent.attacking_opponent not in active:
        _log_event(
            sink,
            intent.actor,
            TAHNGARTH_DECLINED_EVENT,
            f"{intent.attacking_opponent} is no longer in the game for {TAHNGARTH_NAME}.",
            {
                "source_ref": intent.source_ref,
                "attacking_opponent": intent.attacking_opponent,
                "stack_ref": intent.stack_ref,
                "reason": "attacking_opponent_left_game",
            },
        )
        return intent.actor, ()

    if not tahngarth_intervening_if_holds(
        sink,
        source_object_id=intent.source_object_id,
        source_ref=intent.source_ref,
        expected_logical_object_id=intent.source_logical_object_id,
    ):
        _log_event(
            sink,
            intent.actor,
            TAHNGARTH_DECLINED_EVENT,
            f"{TAHNGARTH_NAME} is no longer tapped on the battlefield.",
            {
                "source_ref": intent.source_ref,
                "attacking_opponent": intent.attacking_opponent,
                "stack_ref": intent.stack_ref,
                "reason": "intervening_if_false",
            },
        )
        return intent.actor, ()

    card = _resolve_source_card(
        sink,
        source_object_id=intent.source_object_id,
        source_ref=intent.source_ref,
    )
    if card is None:
        return intent.actor, ()

    # Step 1: Canonical Layer 2 control change until end of combat (CR 511.2 / 613.1b).
    # Does NOT untap Tahngarth (2019-08-23 ruling).
    gain_control_of_refs(
        sink,
        actor=intent.actor,
        object_refs=(card.ref,),
        controller=intent.attacking_opponent,
        duration=ContinuousEffectDuration.UNTIL_END_OF_COMBAT,
        source=ResolutionEffectSource(
            stack_ref=intent.stack_ref or f"tahngarth:{card.ref}",
            object_id=card.object_id,
            logical_object_id=card.logical_object_id,
        ),
        reason=f"{TAHNGARTH_NAME} control change until end of combat",
    )

    # Step 2 (atomic, no priority window between Steps 1 and 2):
    # Enter combat attacking the chosen live player or planeswalker (CR 508.4).
    live_recipients = opponent_attacked_players_and_planeswalkers(
        sink,
        intent.attacking_opponent,
    )
    chosen: dict[str, Any] | None = None
    if intent.chosen_recipient:
        for candidate in live_recipients:
            if candidate["target"] == intent.chosen_recipient and (
                intent.chosen_recipient_logical_id is None
                or candidate["logical_object_id"] == intent.chosen_recipient_logical_id
            ):
                chosen = candidate
                break

    assignment = (
        _apply_tahngarth_attacking(sink, card, chosen)
        if chosen is not None
        else None
    )

    _log_event(
        sink,
        intent.actor,
        TAHNGARTH_EVENT,
        (
            f"{intent.attacking_opponent} gained control of {TAHNGARTH_NAME} until end of combat"
            + (
                f", attacking {assignment.target}."
                if assignment is not None
                else " (not attacking)."
            )
        ),
        {
            "source_ref": card.ref,
            "stack_ref": intent.stack_ref,
            "attacking_opponent": intent.attacking_opponent,
            "control_changed": True,
            "until_end_of_combat": True,
            "attacking_target": assignment.target if assignment is not None else None,
            "attacking_kind": assignment.target_kind if assignment is not None else None,
            "defending_player": assignment.defending_player if assignment is not None else None,
            "attack_triggers_fired": False,
        },
    )
    return intent.actor, (card.ref,)


__all__ = [
    "TAHNGARTH_CAPABILITY",
    "TAHNGARTH_DECLINED_EVENT",
    "TAHNGARTH_EVENT",
    "TAHNGARTH_FIRST_MATE_INTENT_TYPES",
    "TAHNGARTH_FIRST_MATE_OPS",
    "TAHNGARTH_HANDOFF_HANDLER_ID",
    "TAHNGARTH_HANDOFF_OPTIONS",
    "TAHNGARTH_NAME",
    "TAHNGARTH_OP",
    "TAHNGARTH_OPTION_DECLINE",
    "TAHNGARTH_OPTION_GIVE",
    "TAHNGARTH_RECIPIENT_HANDLER_ID",
    "TAHNGARTH_RECIPIENT_OP",
    "TAHNGARTH_TEMPLATE_ID",
    "TahngarthFirstMateIntent",
    "bind_tahngarth_first_mate_effect",
    "execute_tahngarth_first_mate_intent",
    "opponent_attacked_players_and_planeswalkers",
    "tahngarth_intervening_if_holds",
]

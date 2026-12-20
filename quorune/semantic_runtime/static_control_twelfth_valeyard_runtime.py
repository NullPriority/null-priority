"""Stage B runtime handlers, binders, and intents for P2 Bundle ``p2-b3-03`` (``p2-sb-63``).

Covers 2 single-card bundles:
1. The Twelfth Doctor (``9ecf19ba-754e-4bb3-b526-fe9df87a0f08``, ``{3}{U}{R}``)
   - Static ability: "The first spell you cast from anywhere other than your hand each
     turn has demonstrate." (CR 702.144, 707.10; Scryfall 2023-10-13:
     * Only the first spell cast from a zone other than hand each turn qualifies; spells
       cast from hand do not consume the slot.
     * Optional self-copy: if the controller declines, no opponent gets to copy it either.
     * If the controller copies, they immediately choose an opponent to also copy the
       original spell. Stack order from bottom to top: original spell, controller's copy,
       opponent's copy (opponent's copy resolves first, then controller's, then original).
     * Copies preserve X value, kicked/additional/alternative costs, and modes.
     * Copies of permanent spells become tokens (``is_token=True``).
     * Copies may choose new targets; opponent sees controller's copy's targets.)
   - Triggered ability: "Whenever you copy a spell, put a +1/+1 counter on The Twelfth
     Doctor." (CR 707.10, 122.1a; only triggers when *you* copy a spell — an opponent's
     copy created via demonstrate does not trigger The Twelfth Doctor's controller's
     counter trigger.)
2. The Valeyard (``ed202f1d-3511-45f4-bfbc-e6b76d4311d1``, ``{2}{U}{B}{R}``)
   - Static replacement: "If an opponent would face a villainous choice, they face that
     choice an additional time." (CR 701.55, 614; additive per opposing active Valeyard;
     never grants The Valeyard's controller an extra villainous choice.)
   - Static voting rule: "While voting, you may vote an additional time." (CR 701.38;
     additive per active Valeyard controlled by the voter; opponents are unaffected.)
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

TWELFTH_DOCTOR_NAME = "The Twelfth Doctor"
TWELFTH_DOCTOR_ORACLE_ID = "9ecf19ba-754e-4bb3-b526-fe9df87a0f08"

TWELFTH_DOCTOR_DEMONSTRATE_OP = "p2_b3_03_twelfth_doctor_grant_demonstrate"
TWELFTH_DOCTOR_DEMONSTRATE_HANDLER_ID = "choice.p2-b3-03.twelfth-doctor-demonstrate.v1"
TWELFTH_DOCTOR_DEMONSTRATE_CAPABILITY = "static.spell_grant.demonstrate_first_nonhand_spell"
TWELFTH_DOCTOR_DEMONSTRATE_TEMPLATE_ID = "p2-b3-03-twelfth-doctor-demonstrate-grant-v1"
TWELFTH_DOCTOR_DEMONSTRATE_DEPS: tuple[str, ...] = (
    "keyword.demonstrate.intrinsic",
    "stack.copy.cast_event_spell",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)

TWELFTH_DOCTOR_COPY_TRIGGER_OP = "p2_b3_03_twelfth_doctor_copy_trigger"
TWELFTH_DOCTOR_COPY_TRIGGER_CAPABILITY = "trigger.spell_copied.twelfth_doctor_counter"
TWELFTH_DOCTOR_COPY_TRIGGER_TEMPLATE_ID = "p2-b3-03-twelfth-doctor-copy-trigger-v1"
TWELFTH_DOCTOR_COPY_TRIGGER_DEPS: tuple[str, ...] = (
    "stack.copy.cast_event_spell",
    "trigger.placement.apnap",
)

VALEYARD_NAME = "The Valeyard"
VALEYARD_ORACLE_ID = "ed202f1d-3511-45f4-bfbc-e6b76d4311d1"

VALEYARD_VILLAINOUS_OP = "p2_b3_03_valeyard_extra_villainous_choice"
VALEYARD_VILLAINOUS_CAPABILITY = "replacement.villainous_choice.valeyard_opponent_extra"
VALEYARD_VILLAINOUS_TEMPLATE_ID = "p2-b3-03-the-valeyard-extra-villainous-choice-v1"
VALEYARD_VILLAINOUS_DEPS: tuple[str, ...] = (
    "choice.affected_player.fixed_sacrifice",
)

VALEYARD_VOTE_OP = "p2_b3_03_valeyard_extra_vote"
VALEYARD_VOTE_HANDLER_ID = "choice.p2-b3-03.valeyard-extra-vote.v1"
VALEYARD_VOTE_CAPABILITY = "static.voting.valeyard_extra_vote"
VALEYARD_VOTE_TEMPLATE_ID = "p2-b3-03-the-valeyard-extra-vote-v1"
VALEYARD_VOTE_DEPS: tuple[str, ...] = ()

P2_B3_03_OPS: frozenset[str] = frozenset(
    {
        TWELFTH_DOCTOR_DEMONSTRATE_OP,
        TWELFTH_DOCTOR_COPY_TRIGGER_OP,
        VALEYARD_VILLAINOUS_OP,
        VALEYARD_VOTE_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TwelfthDoctorDemonstrateIntent:
    """Commits a demonstrate resolution (CR 702.144) onto the stack.

    When ``copy_spell`` is False, nothing is copied and no opponent copies the spell.
    When ``copy_spell`` is True, the controller's copy is pushed onto the stack first,
    then ``opponent_seat``'s copy (if provided and still active) is pushed on top so it
    resolves first, followed by the controller's copy, then the original spell.
    """

    actor: str
    trigger_stack_ref: str
    original_stack_ref: str
    copy_spell: bool
    opponent_seat: str | None = None
    controller_targets: tuple[str, ...] = ()
    opponent_targets: tuple[str, ...] = ()
    source_object_id: str = ""
    source_logical_object_id: str = ""


@dataclass(frozen=True, slots=True)
class TwelfthDoctorCopyCounterIntent:
    """Puts one +1/+1 counter on The Twelfth Doctor when its controller copies a spell."""

    actor: str
    source_object_id: str
    source_logical_object_id: str
    copied_by: str
    copied_spell_ref: str = ""


@dataclass(frozen=True, slots=True)
class ValeyardVoteApplyIntent:
    """Records a Valeyard-augmented vote tally onto the state event log."""

    actor: str
    vote_label: str
    base_ballots: tuple[tuple[str, tuple[str, ...]], ...]
    extra_votes_used: tuple[str, ...] = ()


P2_B3_03_INTENT_TYPES = (
    TwelfthDoctorDemonstrateIntent,
    TwelfthDoctorCopyCounterIntent,
    ValeyardVoteApplyIntent,
)


# ---------------------------------------------------------------------------
# Pure helpers: The Twelfth Doctor
# ---------------------------------------------------------------------------


def _active_battlefield_cards(state: Any, *, oracle_id: str, controller: str | None = None) -> list[Any]:
    cards: list[Any] = []
    for card in state.cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if getattr(card, "oracle_id", None) != oracle_id:
            continue
        if controller is not None and getattr(card, "controller", None) != controller:
            continue
        cards.append(card)
    return sorted(cards, key=lambda c: str(getattr(c, "object_id", "")))


def _is_active_seat(state: Any, seat: str) -> bool:
    players = getattr(state, "players", {}) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    return not bool(getattr(pstate, "eliminated", False) or getattr(pstate, "lost", False))


def _active_opponents(state: Any, controller: str) -> tuple[str, ...]:
    order = tuple(getattr(state, "turn_order", ()) or getattr(state, "players", ()).keys())
    return tuple(s for s in order if s != controller and _is_active_seat(state, s))


def _emit_b3_03_event(
    sink: Any,
    *,
    code: str,
    actor: str | None,
    summary: str,
    details: Mapping[str, Any],
    changed_objects: tuple[str, ...] = (),
    changed_players: tuple[str, ...] = (),
) -> Any:
    from ..entity_models import Event

    state = sink.state
    state.event_sequence = int(getattr(state, "event_sequence", 0)) + 1
    vis = list(getattr(state, "turn_order", ()) or getattr(state, "players", {}).keys()) + ["spectator"]
    event = Event(
        event_id=state.event_sequence,
        revision=int(getattr(state, "revision", 0)),
        turn_sequence=int(getattr(state, "turn_sequence", 0)),
        active_player=getattr(state, "active_player", None),
        phase=str(getattr(state, "phase", "")),
        step=str(getattr(state, "step", "")),
        actor=actor,
        code=code,
        summary=summary,
        details=dict(details),
        visibility=vis,
        importance=1,
        changed_objects=list(changed_objects),
        changed_players=list(changed_players),
    )
    state.events.append(event)
    updater = getattr(sink, "_update_yield_change_epochs", None)
    if callable(updater):
        updater(event)
    return event


def _nonhand_cast_events_this_turn(state: Any, controller: str) -> list[Mapping[str, Any]]:
    turn_number = getattr(state, "turn_sequence", None)
    if turn_number is None:
        turn_number = getattr(state, "turn_number", None)
    matches: list[Mapping[str, Any]] = []
    for ev in getattr(state, "events", ()) or ():
        if isinstance(ev, Mapping):
            kind = ev.get("kind") or ev.get("type")
            if kind != "spell.cast":
                continue
            if ev.get("controller") != controller:
                continue
            if turn_number is not None and ev.get("turn") not in (None, turn_number):
                continue
            from_zone = str(ev.get("from_zone") or "").casefold()
            if not from_zone or from_zone == "hand":
                continue
            matches.append(ev)
        else:
            if getattr(ev, "code", None) != "spell.cast":
                continue
            details = getattr(ev, "details", None) or {}
            ev_ctrl = details.get("controller") or getattr(ev, "actor", None)
            if ev_ctrl != controller:
                continue
            ev_turn = getattr(ev, "turn_sequence", None)
            if turn_number is not None and ev_turn not in (None, turn_number):
                continue
            from_zone = str(details.get("from_zone") or "").casefold()
            if not from_zone or from_zone == "hand":
                continue
            matches.append(details)
    return matches


def twelfth_doctor_has_demonstrate_grant(state: Any, controller: str) -> bool:
    """True when ``controller`` controls an active The Twelfth Doctor on the battlefield."""
    return bool(_active_battlefield_cards(state, oracle_id=TWELFTH_DOCTOR_ORACLE_ID, controller=controller))


def twelfth_doctor_demonstrate_available_this_turn(state: Any, controller: str) -> bool:
    """True when ``controller`` controls The Twelfth Doctor and has not yet cast a non-hand spell this turn."""
    if not twelfth_doctor_has_demonstrate_grant(state, controller):
        return False
    return len(_nonhand_cast_events_this_turn(state, controller)) == 0


def twelfth_doctor_qualifies_for_demonstrate(
    state: Any,
    *,
    controller: str,
    from_zone: str,
    spell_stack_ref: str | None = None,
) -> bool:
    """Return True if a spell cast by ``controller`` from ``from_zone`` receives demonstrate.

    - Spells cast from ``hand`` never qualify.
    - Only the *first* non-hand spell cast by ``controller`` each turn qualifies.
    - If ``spell_stack_ref`` is already logged in ``state.events`` as the first non-hand
      spell cast this turn, it still qualifies (for resolution-time checks).
    """
    if not twelfth_doctor_has_demonstrate_grant(state, controller):
        return False
    zone_norm = str(from_zone or "").casefold()
    if not zone_norm or zone_norm == "hand":
        return False
    prior = _nonhand_cast_events_this_turn(state, controller)
    if not prior:
        return True
    first_ref = prior[0].get("stack") or prior[0].get("stack_ref")
    return spell_stack_ref is not None and first_ref == spell_stack_ref


def _is_permanent_spell(card_db: Any, item: Any, state: Any) -> bool:
    permanent_types = {"artifact", "battle", "creature", "enchantment", "planeswalker", "land"}
    raw_types = getattr(item, "types", None)
    if raw_types:
        if any(str(t).casefold() in permanent_types for t in raw_types):
            return True
    card_obj_id = getattr(item, "card_object_id", None)
    card = state.cards.get(card_obj_id) if card_obj_id else None
    oracle_id = getattr(card, "oracle_id", None) if card is not None else None
    if oracle_id and card_db is not None:
        rec = card_db.by_oracle_id(oracle_id)
        if rec is not None and rec.type_line:
            tl = rec.type_line.casefold()
            return any(t in tl for t in permanent_types)
    return False


def _next_copy_stack_id(state: Any, base_ref: str, suffix: str) -> str:
    existing = {str(getattr(si, "stack_id", "") or getattr(si, "ref", "")) for si in state.stack}
    candidate = f"{base_ref}:copy:{suffix}"
    idx = 2
    while candidate in existing:
        candidate = f"{base_ref}:copy:{suffix}:{idx}"
        idx += 1
    return candidate


def _build_spell_copy_stack_item(
    *,
    sink: Any,
    original: Any,
    controller: str,
    new_targets: tuple[str, ...],
    suffix: str,
) -> Any:
    from ..entity_models import StackItem

    base_ref = str(getattr(original, "stack_id", None) or getattr(original, "ref", "spell"))
    copy_id = _next_copy_stack_id(sink.state, base_ref, suffix)
    orig_ctx = dict(getattr(original, "context", None) or {})
    copied_targets = tuple(new_targets) if new_targets else tuple(getattr(original, "targets", ()) or ())
    becomes_token = _is_permanent_spell(getattr(sink, "card_db", None), original, sink.state)
    copy_ctx: dict[str, Any] = {
        **orig_ctx,
        "is_copy": True,
        "copy_of_stack_ref": base_ref,
        "becomes_token": becomes_token,
        "copied_by": controller,
        "demonstrate_copy": True,
    }
    # Preserve X value, modes, kicker/additional/alternative costs from original spell context.
    for key in ("x_value", "announced_x", "modes", "chosen_modes", "kicked", "additional_costs", "alternative_cost"):
        if key in orig_ctx:
            copy_ctx[key] = orig_ctx[key]

    return StackItem(
        stack_id=copy_id,
        ref=copy_id,
        kind="spell",
        controller=controller,
        label=f"{getattr(original, 'label', 'Spell')} (copy)",
        card_object_id=getattr(original, "card_object_id", None),
        targets=copied_targets,
        context=copy_ctx,
        is_copy=True,
    ) if "is_copy" in StackItem.__dataclass_fields__ else StackItem(
        stack_id=copy_id,
        ref=copy_id,
        kind="spell",
        controller=controller,
        label=f"{getattr(original, 'label', 'Spell')} (copy)",
        card_object_id=getattr(original, "card_object_id", None),
        targets=copied_targets,
        context=copy_ctx,
    )


def _trigger_twelfth_doctor_copy_counters(sink: Any, *, copier: str, copied_spell_ref: str) -> int:
    """Apply +1/+1 counters to each active The Twelfth Doctor controlled by ``copier``."""
    docs = _active_battlefield_cards(sink.state, oracle_id=TWELFTH_DOCTOR_ORACLE_ID, controller=copier)
    count = 0
    for doc in docs:
        counters = dict(getattr(doc, "counters", None) or {})
        counters["+1/+1"] = int(counters.get("+1/+1", 0)) + 1
        doc.counters = counters
        _emit_b3_03_event(
            sink,
            code="counter.added",
            actor=copier,
            summary=f"Put a +1/+1 counter on {TWELFTH_DOCTOR_NAME}.",
            details={
                "source_oracle_id": TWELFTH_DOCTOR_ORACLE_ID,
                "object_id": doc.object_id,
                "controller": copier,
                "counter_type": "+1/+1",
                "amount": 1,
                "reason": "spell.copied",
                "copied_spell_ref": copied_spell_ref,
            },
            changed_objects=(doc.object_id,),
            changed_players=(copier,),
        )
        count += 1
    return count


# ---------------------------------------------------------------------------
# Pure helpers: The Valeyard
# ---------------------------------------------------------------------------


def valeyard_additional_villainous_choices(state: Any, player: str) -> int:
    """Return the number of additional villainous choices ``player`` must face (CR 701.55).

    Each active The Valeyard controlled by an opponent of ``player`` adds ``+1``.
    The Valeyard never adds extra villainous choices for its own controller.
    """
    extra = 0
    for card in _active_battlefield_cards(state, oracle_id=VALEYARD_ORACLE_ID):
        if getattr(card, "controller", None) != player:
            extra += 1
    return extra


def valeyard_augment_villainous_effect(
    state: Any,
    effect: Mapping[str, Any],
    *,
    players: tuple[str, ...] | list[str] | None = None,
) -> dict[str, Any]:
    """Return a copy of a ``face_villainous_choice`` effect augmented by active Valeyards.

    Supports both bound effects (``counts`` mapping seat -> total choices) and unbound
    ``VillainousInstruction`` effects (``additional`` mapping seat -> extra choices).
    """
    updated = dict(effect)
    if "counts" in updated and isinstance(updated["counts"], Mapping):
        updated["counts"] = {
            seat: int(base) + valeyard_additional_villainous_choices(state, seat)
            for seat, base in updated["counts"].items()
        }
        return updated
    seat_list = tuple(players) if players is not None else tuple(getattr(state, "turn_order", ()) or ())
    additional = dict(updated.get("additional") or {})
    for seat in seat_list:
        bonus = valeyard_additional_villainous_choices(state, seat)
        if bonus > 0:
            additional[seat] = int(additional.get(seat, 0)) + bonus
    updated["additional"] = additional
    return updated


def valeyard_extra_vote_bonus(state: Any, voter: str) -> int:
    """Return the number of optional additional votes ``voter`` may cast (CR 701.38)."""
    return len(_active_battlefield_cards(state, oracle_id=VALEYARD_ORACLE_ID, controller=voter))


def valeyard_vote_counts(
    state: Any,
    seats: tuple[str, ...] | list[str],
    *,
    extra_used_by: Mapping[str, int] | None = None,
) -> dict[str, int]:
    """Build a ``vote_counts`` mapping for ``compile_vote`` reflecting active Valeyards.

    Because The Valeyard says *"While voting, you **may** vote an additional time"*,
    ``extra_used_by`` lets a caller specify how many of a voter's optional bonus votes
    they chose to exercise (clamped to ``[0, bonus]``). When omitted, every voter with
    an active Valeyard is granted their full bonus vote count.
    """
    result: dict[str, int] = {}
    for seat in seats:
        bonus = valeyard_extra_vote_bonus(state, seat)
        if extra_used_by is None:
            used = bonus
        else:
            raw_used = int(extra_used_by.get(seat, 0))
            if raw_used < 0 or raw_used > bonus:
                raise SemanticNodeError(
                    f"Seat {seat!r} requested {raw_used} extra votes, but may only use 0..{bonus}"
                )
            used = raw_used
        result[seat] = 1 + used
    return result


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_p2_b3_03_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind ``p2_b3_03`` effects at stack resolution time."""
    op = raw_effect.get("op")
    if op == TWELFTH_DOCTOR_DEMONSTRATE_OP:
        return {
            **dict(raw_effect),
            "player": item.controller,
            "trigger_stack_ref": getattr(item, "stack_id", None) or getattr(item, "ref", ""),
            "original_stack_ref": (item.context or {}).get("original_stack_ref")
            or (item.context or {}).get("stack")
            or "",
        }
    if op == TWELFTH_DOCTOR_COPY_TRIGGER_OP:
        source_oid = getattr(item, "source_object_id", None) or (item.context or {}).get("source_object_id") or ""
        source_lid = (
            getattr(item, "source_logical_object_id", None)
            or (item.context or {}).get("source_logical_object_id")
            or ""
        )
        return {
            **dict(raw_effect),
            "player": item.controller,
            "source_object_id": source_oid,
            "source_logical_object_id": source_lid,
        }
    if op == VALEYARD_VILLAINOUS_OP:
        return {
            **dict(raw_effect),
            "player": item.controller,
            "extra_by_opponent": {
                opp: valeyard_additional_villainous_choices(host.state, opp)
                for opp in _active_opponents(host.state, item.controller)
            },
        }
    if op == VALEYARD_VOTE_OP:
        return {
            **dict(raw_effect),
            "player": item.controller,
            "bonus_votes": valeyard_extra_vote_bonus(host.state, item.controller),
        }
    return None


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def execute_twelfth_doctor_demonstrate(sink: Any, intent: TwelfthDoctorDemonstrateIntent) -> tuple[str, dict[str, Any]]:
    if not intent.copy_spell:
        _emit_b3_03_event(
            sink,
            code="demonstrate.declined",
            actor=intent.actor,
            summary=f"{intent.actor} declined to copy {intent.original_stack_ref} with demonstrate.",
            details={
                "controller": intent.actor,
                "original_stack_ref": intent.original_stack_ref,
                "trigger_stack_ref": intent.trigger_stack_ref,
            },
            changed_players=(intent.actor,),
        )
        return intent.actor, {"copied": False, "controller_copy": None, "opponent_copy": None}

    original = next(
        (
            si
            for si in sink.state.stack
            if (getattr(si, "stack_id", None) or getattr(si, "ref", None)) == intent.original_stack_ref
        ),
        None,
    )
    if original is None:
        raise SemanticNodeError(f"Original spell {intent.original_stack_ref!r} is no longer on the stack")

    controller_copy = _build_spell_copy_stack_item(
        sink=sink,
        original=original,
        controller=intent.actor,
        new_targets=intent.controller_targets,
        suffix="self",
    )
    sink.state.stack.append(controller_copy)
    _emit_b3_03_event(
        sink,
        code="spell.copied",
        actor=intent.actor,
        summary=f"{intent.actor} copied {intent.original_stack_ref} with demonstrate.",
        details={
            "controller": intent.actor,
            "original_stack_ref": intent.original_stack_ref,
            "copy_stack_ref": controller_copy.stack_id,
            "becomes_token": bool(controller_copy.context.get("becomes_token")),
            "demonstrate": True,
        },
        changed_players=(intent.actor,),
    )
    counters_added = _trigger_twelfth_doctor_copy_counters(
        sink,
        copier=intent.actor,
        copied_spell_ref=controller_copy.stack_id,
    )

    opponent_copy_id: str | None = None
    if intent.opponent_seat is not None:
        active_opps = _active_opponents(sink.state, intent.actor)
        if intent.opponent_seat not in active_opps:
            raise SemanticNodeError(f"Opponent {intent.opponent_seat!r} is not an active opponent")
        opponent_copy = _build_spell_copy_stack_item(
            sink=sink,
            original=original,
            controller=intent.opponent_seat,
            new_targets=intent.opponent_targets,
            suffix="opp",
        )
        sink.state.stack.append(opponent_copy)
        opponent_copy_id = opponent_copy.stack_id
        _emit_b3_03_event(
            sink,
            code="spell.copied",
            actor=intent.opponent_seat,
            summary=f"{intent.opponent_seat} copied {intent.original_stack_ref} with demonstrate.",
            details={
                "controller": intent.opponent_seat,
                "original_stack_ref": intent.original_stack_ref,
                "copy_stack_ref": opponent_copy.stack_id,
                "becomes_token": bool(opponent_copy.context.get("becomes_token")),
                "demonstrate": True,
            },
            changed_players=(intent.opponent_seat,),
        )
        # Note: if the opponent happens to control their own Twelfth Doctor, it triggers for them.
        _trigger_twelfth_doctor_copy_counters(
            sink,
            copier=intent.opponent_seat,
            copied_spell_ref=opponent_copy.stack_id,
        )

    return intent.actor, {
        "copied": True,
        "controller_copy": controller_copy.stack_id,
        "opponent_copy": opponent_copy_id,
        "counters_added": counters_added,
    }


def execute_twelfth_doctor_copy_counter(sink: Any, intent: TwelfthDoctorCopyCounterIntent) -> tuple[str, dict[str, Any]]:
    card = sink.state.cards.get(intent.source_object_id)
    if (
        card is None
        or getattr(card, "zone", None) != "battlefield"
        or getattr(card, "phased_out", False)
        or (
            intent.source_logical_object_id
            and getattr(card, "logical_object_id", None) != intent.source_logical_object_id
        )
    ):
        return intent.actor, {"added": 0}
    if intent.copied_by != getattr(card, "controller", None):
        return intent.actor, {"added": 0}
    counters = dict(getattr(card, "counters", None) or {})
    counters["+1/+1"] = int(counters.get("+1/+1", 0)) + 1
    card.counters = counters
    _emit_b3_03_event(
        sink,
        code="counter.added",
        actor=intent.copied_by,
        summary=f"Put a +1/+1 counter on {TWELFTH_DOCTOR_NAME}.",
        details={
            "source_oracle_id": TWELFTH_DOCTOR_ORACLE_ID,
            "object_id": card.object_id,
            "controller": intent.copied_by,
            "counter_type": "+1/+1",
            "amount": 1,
            "copied_spell_ref": intent.copied_spell_ref,
        },
        changed_objects=(card.object_id,),
        changed_players=(intent.copied_by,),
    )
    return intent.actor, {"added": 1, "total": counters["+1/+1"]}


def execute_valeyard_vote_apply(sink: Any, intent: ValeyardVoteApplyIntent) -> tuple[str, dict[str, Any]]:
    tallies: dict[str, int] = {}
    for seat, picks in intent.base_ballots:
        for choice in picks:
            tallies[choice] = tallies.get(choice, 0) + 1
    _emit_b3_03_event(
        sink,
        code="vote.completed",
        actor=intent.actor,
        summary=f"Vote completed for {intent.vote_label}.",
        details={
            "source_oracle_id": VALEYARD_ORACLE_ID,
            "controller": intent.actor,
            "label": intent.vote_label,
            "tallies": tallies,
            "extra_votes_used": list(intent.extra_votes_used),
        },
        changed_players=(intent.actor,),
    )
    return intent.actor, {"tallies": tallies}


def execute_p2_b3_03_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TwelfthDoctorDemonstrateIntent):
        return execute_twelfth_doctor_demonstrate(sink, intent)
    if isinstance(intent, TwelfthDoctorCopyCounterIntent):
        return execute_twelfth_doctor_copy_counter(sink, intent)
    if isinstance(intent, ValeyardVoteApplyIntent):
        return execute_valeyard_vote_apply(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b3-03 intent: {type(intent).__name__}")

"""Shared session priority, phase-reset, and advance helpers for tests."""

from __future__ import annotations

from typing import Any, Callable


def clear_engine_priority(engine: Any, *, clear_passes: bool = False) -> None:
    """Invalidate current permissions and clear pending decision and priority."""
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    engine.state.priority_player = None
    if clear_passes:
        engine.state.priority_passes = []


def set_phase_step(
    engine: Any,
    active_player: str,
    phase: str = "precombat_main",
    step: str = "main",
) -> None:
    """Set active player, phase, and step on engine state."""
    engine.state.active_player = active_player
    engine.state.phase = phase
    engine.state.step = step


def start_precombat_main(
    engine: Any,
    active_player: str = "A",
) -> None:
    """Set active player, mark game started, and enter precombat main phase."""
    engine.state.active_player = active_player
    engine.state.started = True
    engine.state.phase = "precombat_main"
    engine.state.step = "main"


def reset_session_checkpoint_and_logs(
    session: Any,
    state: Any,
    checkpoint_fn: Callable[[Any], Any],
) -> None:
    """Re-checkpoint state on session and clear recorded commands and decisions."""
    session.initial_checkpoint = checkpoint_fn(state)
    session.commands.clear()
    session.decisions.clear()


def keep_all_and_clear_pending(
    session: Any,
    *,
    keep_all_fn: Callable[[Any], Any],
) -> Any:
    """Keep all mulligans, invalidate current permissions, and clear pending decision."""
    keep_all_fn(session)
    engine = session.engine
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    return engine


def keep_all_and_reset_priority(
    session: Any,
    *,
    keep_all_fn: Callable[[Any], Any],
    clear_passes: bool = False,
) -> Any:
    """Keep all mulligans, invalidate current permissions, and clear priority."""
    engine = keep_all_and_clear_pending(session, keep_all_fn=keep_all_fn)
    engine.state.priority_player = None
    if clear_passes:
        engine.state.priority_passes = []
    return engine


def reset_to_declare_attackers(
    session: Any,
    *,
    keep_all_fn: Callable[[Any], Any],
    combat_cls: Callable[[], Any],
) -> Any:
    """Keep all mulligans, reset priority and passes, and enter declare_attackers."""
    engine = keep_all_and_reset_priority(
        session, keep_all_fn=keep_all_fn, clear_passes=True
    )
    engine.state.phase_index = 5
    engine.state.phase = "combat"
    engine.state.step = "declare_attackers"
    engine.state.combat = combat_cls()
    return engine


def reset_to_combat_step(
    engine: Any,
    step: str,
    *,
    active_player: str = "A",
    phase_index: int | None = None,
    issue_attackers: bool = False,
) -> Any:
    """Invalidate current permissions, clear priority, and jump to a combat step."""
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    engine.state.priority_player = None
    engine.state.priority_passes = []
    engine.state.started = True
    engine.state.active_player = active_player
    engine.state.phase = "combat"
    engine.state.step = step
    if phase_index is not None:
        engine.state.phase_index = phase_index
    if issue_attackers:
        engine._issue_attackers()
    return engine


def enter_precombat_main_priority(engine: Any, seat: str = "A") -> None:
    """Set precombat main phase for seat and grant/issue priority."""
    engine.state.active_player = seat
    engine.state.phase = "precombat_main"
    engine.state.step = "main"
    engine._grant_priority(seat)
    engine._issue_priority(seat)


def grant_priority_and_reset_checkpoint(
    session: Any,
    seat: str = "A",
    *,
    checkpoint_fn: Callable[[Any], Any],
) -> None:
    """Grant/issue priority to seat, re-checkpoint state, and clear logs."""
    engine = session.engine
    engine._grant_priority(seat)
    engine._issue_priority(seat)
    session.initial_checkpoint = checkpoint_fn(engine.state)
    session.commands.clear()
    session.decisions.clear()


def enter_main_grant_and_reset_checkpoint(
    session: Any,
    seat: str = "A",
    *,
    checkpoint_fn: Callable[[Any], Any],
) -> None:
    """Enter precombat main, grant/issue priority, re-checkpoint, and clear logs."""
    state = session.engine.state
    state.active_player = seat
    state.phase = "precombat_main"
    state.step = "main"
    grant_priority_and_reset_checkpoint(session, seat, checkpoint_fn=checkpoint_fn)


def enter_main_and_find_simple_creature(engine: Any, seat: str) -> tuple[Any, Any]:
    """Enter precombat main with an empty stack and locate a non-X creature card."""
    state = engine.state
    state.active_player = seat
    state.phase = "precombat_main"
    state.step = "main"
    state.stack.clear()
    player = state.players[seat]
    chosen = None
    for oid in list(player.zones["hand"]) + list(player.zones["library"]):
        card = state.cards[oid]
        rec = engine.card_record(card)
        tline = (rec.type_line or "").casefold()
        if "land" in tline or "creature" not in tline:
            continue
        if rec.mana_cost and "{" in rec.mana_cost and "X" not in rec.mana_cost.upper():
            chosen = card
            break
    return player, chosen


def keep_all_mulligans_loop(session: Any, *, max_steps: int = 16) -> None:
    """Keep every pending mulligan.declare decision until priority or another kind."""
    for _ in range(max_steps):
        dec = session.state.pending_decision
        if dec is None or dec.kind == "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        if dec.kind == "mulligan.declare":
            res = session.act(principals[0], {"action_id": "keep"})
        else:
            break
        if not res.ok:
            break


def pass_until_seat_main_loop(
    session: Any,
    seat: str = "A",
    phase: str = "precombat_main",
    *,
    max_steps: int = 24,
    engine: Any | None = None,
) -> None:
    """Pass priority until active_player == seat and phase == phase."""
    engine = session.engine if engine is None else engine
    for _ in range(max_steps):
        if engine.state.phase == phase and engine.state.active_player == seat:
            break
        dec = session.state.pending_decision
        if dec is None or dec.kind != "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            break


def resolve_top_stack_item(engine: Any) -> None:
    """Invalidate current permissions, clear priority, and prepare top resolution."""
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    engine.state.priority_player = None
    engine._prepare_stack_resolution()


def resolve_stack_until_choice_or_empty(
    session: Any,
    max_steps: int = 40,
    *,
    clear_priority_fn: Callable[[Any], Any],
    begin_pending_trigger_batch_fn: Callable[[Any], Any],
) -> None:
    """Auto-order triggers and pass priority until a non-priority choice or empty stack."""
    engine = session.engine
    for _ in range(max_steps):
        dec = session.state.pending_decision
        if dec is not None and dec.kind == "trigger.order":
            actor = dec.actors[0]
            payload = dec.payload_by_actor.get(actor, {})
            order = [
                t["id"] if isinstance(t, dict) else t
                for t in payload.get("triggers", ())
            ]
            res = session.act(
                f"pilot:{actor}", {"action_id": "order", "order": order}
            )
            if not res.ok:
                raise AssertionError(f"trigger order failed for {actor}: {res.summary}")
            continue
        if engine.state.pending_trigger_batches and (
            dec is None or dec.kind == "priority"
        ):
            clear_priority_fn(engine)
            begin_pending_trigger_batch_fn(engine)
            dec = session.state.pending_decision
            if dec is not None and dec.kind != "priority":
                continue
            engine._grant_priority(engine.state.active_player)
            engine.pump()
            dec = session.state.pending_decision
        if dec is not None and dec.kind != "priority":
            return
        if not engine.state.stack:
            if not engine.state.pending_trigger_batches:
                return
            continue
        principals = session.pending_principals()
        if not principals:
            engine._grant_priority(engine.state.active_player)
            engine.pump()
            principals = session.pending_principals()
            if not principals:
                return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")

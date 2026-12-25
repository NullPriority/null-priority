"""Shared runtime state, session, priority, and assertion helpers for test modules."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from quorune.model import GameConfig, GameState, PlayerState, TurnHistory
from quorune.rules.action_proposals import thaw_json

if TYPE_CHECKING:
    from quorune.engine import CommanderEngine
    from quorune.session import CommanderSession


def make_basic_state(
    game_id: str,
    *,
    seats: tuple[str, ...] = ("p1", "p2"),
    active_player: str | None = "p1",
    seed: int | None = 42,
    turn_sequence: int | None = 1,
    life: int | None = None,
    lives: Mapping[str, int] | None = None,
    mana_pool: Mapping[str, int] | None = None,
    phase: str | None = None,
    step: str | None = None,
    priority_player: str | None = None,
    zones: tuple[str, ...] = (),
    cards: dict[str, Any] | None = None,
    deck_names: Mapping[str, str] | None = None,
    commander_oracle_ids: Mapping[str, Any] | None = None,
    commander_empty_tuple: bool = False,
    turn_order: tuple[str, ...] | list[str] | None = None,
    current_turn: Any = None,
    last_normal_turn_player: str | None = None,
    config: GameConfig | None = None,
) -> GameState:
    player_kwargs: dict[str, Any] = {"in_game": True}
    if life is not None:
        player_kwargs["life"] = life
    players = {seat: PlayerState(seat=seat, name=seat, **player_kwargs) for seat in seats}
    if lives:
        for seat, value in lives.items():
            if seat in players:
                players[seat].life = value
    if mana_pool is not None:
        for player in players.values():
            player.mana_pool = dict(mana_pool)
    if zones:
        for player in players.values():
            for zone in zones:
                player.zones.setdefault(zone, [])
    empty_commanders: list[Any] | tuple[Any, ...] = () if commander_empty_tuple else []
    resolved_config = config if config is not None else (GameConfig() if seed is None else GameConfig(seed=seed))
    state = GameState(
        game_id=game_id,
        config=resolved_config,
        players=players,
        turn_order=list(seats) if turn_order is None else turn_order,
        cards={} if cards is None else cards,
        deck_names=(
            {seat: f"deck-{seat}" for seat in seats}
            if deck_names is None
            else dict(deck_names)
        ),
        commander_oracle_ids=(
            {seat: empty_commanders.copy() if isinstance(empty_commanders, list) else empty_commanders for seat in seats}
            if commander_oracle_ids is None
            else dict(commander_oracle_ids)
        ),
        current_turn=current_turn,
        last_normal_turn_player=last_normal_turn_player,
    )
    if active_player is not None:
        state.active_player = active_player
    if turn_sequence is not None:
        state.turn_sequence = turn_sequence
    if phase is not None:
        state.phase = phase
    if step is not None:
        state.step = step
    if priority_player is not None:
        state.priority_player = priority_player
    return state


def make_history_state(
    game_id: str,
    *,
    seats: tuple[str, ...] = ("p1", "p2"),
    seed: int = 1,
    turn_seq: int = 1,
    life: int | None = None,
    active_player: str | None = None,
    priority_player: str | None = None,
    phase: str | None = None,
    step: str | None = None,
) -> GameState:
    player_kwargs: dict[str, Any] = {"in_game": True}
    if life is not None:
        player_kwargs["life"] = life
    players = {}
    for seat in seats:
        player = PlayerState(seat=seat, name=seat, **player_kwargs)
        player.zones = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "command": [],
        }
        players[seat] = player
    extra: dict[str, Any] = {}
    if priority_player is not None:
        extra["priority_player"] = priority_player
    if phase is not None:
        extra["phase"] = phase
    if step is not None:
        extra["step"] = step
    return GameState(
        game_id=game_id,
        config=GameConfig(seed=seed),
        players=players,
        cards={},
        deck_names={seat: f"{seat}-deck" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        turn_order=list(seats),
        current_turn=None,
        last_normal_turn_player=None,
        active_player=seats[0] if active_player is None else active_player,
        turn_sequence=turn_seq,
        stack=[],
        events=[],
        annotations=[],
        turn_history=TurnHistory(schema_version=1),
        **extra,
    )


def find_program_key(
    engine: CommanderEngine,
    oracle_id: str,
    op: str,
    *,
    error_template: str = "Missing semantic program for {oracle_id} op={op}",
) -> str:
    for prog in engine.semantics.programs_for_oracle(oracle_id):
        if any(hasattr(e, "get") and e.get("op") == op for e in (prog.effects or ())):
            return prog.key
    raise AssertionError(error_template.format(oracle_id=oracle_id, op=op))


def refresh_priority(session: CommanderSession, seat: str) -> None:
    eng = session.engine
    if eng.state.pending_decision is not None and eng.state.pending_decision.kind == "priority":
        eng.permissions.close_decision()
        eng.state.pending_decision = None
    eng.state.priority_player = seat
    eng._issue_priority(seat)


def legal_refs(session: CommanderSession, seat: str = "A") -> list[str]:
    dec = session.state.pending_decision
    payload = dec.payload_by_actor[seat]
    if "choice_schema" in payload:
        return list(payload["choice_schema"]["legal_refs"])
    if "legal_actions" in payload and payload["legal_actions"]:
        return list(payload["legal_actions"][0]["choice_schema"]["legal_refs"])
    if "choice" in payload and "legal_refs" in payload["choice"]:
        return list(payload["choice"]["legal_refs"])
    raise AssertionError(f"Unexpected semantic.choice payload keys: {sorted(payload.keys())}")


def enqueued_triggers(engine: Any, semantic_key: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for item in engine.state.stack:
        if item.semantic_key == semantic_key:
            found.append(item.to_dict())
    for batch in getattr(engine.state, "pending_trigger_batches", ()):
        for group in getattr(batch, "groups", ()):
            for row in getattr(group, "items", ()):
                tpl = thaw_json(getattr(row, "payload", None) or getattr(row, "stack_template", None) or {})
                if tpl.get("semantic_key") == semantic_key:
                    found.append(tpl)
    return found


def make_duel_session(
    db: Any,
    decks: Mapping[str, Any],
    seed: int,
    *,
    first_player: str = "A",
    profile: str | None = "commander_duel",
    auto_pass_empty_priority: bool = False,
    main_phase: bool = False,
    clear_stack: bool = False,
) -> CommanderSession:
    from quorune import CommanderSession

    try:
        from common import keep_all
    except ImportError:
        from tests.common import keep_all

    config_kwargs: dict[str, Any] = {
        "seed": seed,
        "auto_pass_empty_priority": auto_pass_empty_priority,
    }
    if profile is not None:
        config_kwargs["profile"] = profile
    session = CommanderSession.create(
        db,
        dict(decks),
        first_player=first_player,
        seed=seed,
        config=GameConfig(**config_kwargs),
    )
    keep_all(session)
    engine = session.engine
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    if main_phase:
        engine.state.active_player = first_player
        engine.state.priority_player = first_player
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
    if clear_stack:
        engine.state.stack.clear()
    return session


def advance_journey_until(
    test_case: Any,
    session: CommanderSession,
    predicate: Any,
    *,
    max_steps: int = 120,
    decision_principal: str | None = None,
    unexpected_prefix: str = "Unexpected journey decision ",
    timeout_message: str = "Journey did not reach expected state",
) -> None:
    for _ in range(max_steps):
        session.engine.pump()
        if predicate(session):
            if decision_principal is None:
                has_decision = session.state.pending_decision is not None
            else:
                has_decision = session.packet(decision_principal, full=True)["decision"] is not None
            if has_decision:
                return
        decision = session.state.pending_decision
        test_case.assertIsNotNone(decision)
        principal = session.pending_principals()[0]
        if decision.kind == "priority":
            command = {"action_id": "pass"}
        elif decision.kind == "combat.attackers":
            command = {"action_id": "attack", "attacks": {}}
        elif decision.kind == "combat.blockers":
            command = {"action_id": "block", "blocks": {}}
        elif decision.kind == "trigger.order":
            command = {"action_id": "order", "triggers": [item.ref for item in session.state.pending_trigger_batches[0].items]}
        elif decision.kind == "cleanup.discard":
            ctx = session.packet(principal, full=True)["decision"]["ctx"]
            command = {"a": "discard", "cards": [row["id"] for row in ctx["hand"][:ctx["count"]]]}
        else:
            test_case.fail(unexpected_prefix + decision.kind)
        result = session.act(principal, command)
        test_case.assertTrue(result.ok, result.summary)
    test_case.fail(timeout_message)


def make_semantic_choice_context(
    actor: str,
    query: Any,
    *,
    stack_ref: str = "S:1",
    stack_controller: str = "A",
    stack_label: str = "Test",
    source_ref: str | None = "C:src",
    card_ref: str | None = None,
    semantic_program_id: str = "prog:test",
    semantic_program_version: int = 1,
    source_logical_object_id: str | None = None,
) -> Any:
    from quorune.semantic_choices import SemanticChoiceContext

    kwargs: dict[str, Any] = {
        "actor": actor,
        "stack_ref": stack_ref,
        "stack_controller": stack_controller,
        "stack_label": stack_label,
        "source_ref": source_ref,
        "card_ref": card_ref,
        "semantic_program_id": semantic_program_id,
        "semantic_program_version": semantic_program_version,
        "query": query,
    }
    if source_logical_object_id is not None:
        kwargs["source_logical_object_id"] = source_logical_object_id
    return SemanticChoiceContext(**kwargs)


def flush_pending_triggers(
    engine: CommanderEngine,
    *,
    target_ref: str | None = None,
    max_steps: int = 20,
) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch, complete_trigger_order_decision

    guard = 0
    while (engine.state.pending_trigger_batches or engine.state.pending_decision is not None) and guard < max_steps:
        guard += 1
        if engine.state.pending_decision is not None:
            decision = engine.state.pending_decision
            if decision.kind == "trigger.order":
                actor = decision.actors[0]
                refs = [opt["id"] for opt in decision.payload_by_actor[actor]["triggers"]]
                decision.responses[actor] = {"triggers": refs}
                engine.permissions.invalidate_current()
                engine.state.pending_decision = None
                complete_trigger_order_decision(engine, decision)
                continue
            if decision.kind == "semantic.target" and target_ref is not None:
                actor = decision.actors[0]
                decision.responses[actor] = {"action": "choose", "targets": [target_ref]}
                engine.permissions.invalidate_current()
                engine.state.pending_decision = None
                engine._dispatch_completed_decision(decision)
                continue
            break
        begin_pending_trigger_batch(engine)


def pass_priority_loop(
    session: CommanderSession,
    *,
    max_steps: int = 32,
    drain_triggers: bool = False,
    close_priority_before_batch: bool = False,
    priority_method: str = "grant",
    only_issue_if_none: bool = False,
    check_trigger_batches_on_stop: bool = False,
    stop_stack_len: int = 0,
    stop_on_non_priority_only: bool = False,
    recover_principals: bool = False,
    raise_on_fail: bool = True,
    fail_mode: str = "summary",
    fail_prefix: str = "Failed to pass priority",
) -> None:
    engine = session.engine
    begin_pending_trigger_batch = None
    if drain_triggers:
        from quorune.trigger_processing import begin_pending_trigger_batch as _begin_batch

        begin_pending_trigger_batch = _begin_batch
    for _ in range(max_steps):
        if drain_triggers and engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority"
        ):
            if close_priority_before_batch and engine.state.pending_decision is not None:
                engine.permissions.close_decision()
                engine.state.pending_decision = None
            begin_pending_trigger_batch(engine)
            if engine.state.pending_decision is not None and engine.state.pending_decision.kind != "priority":
                return
            if not only_issue_if_none or engine.state.pending_decision is None:
                if priority_method == "issue":
                    engine._issue_priority(engine.state.active_player)
                else:
                    engine._grant_priority(engine.state.active_player)
        dec = session.state.pending_decision
        if stop_on_non_priority_only:
            if dec is not None and dec.kind != "priority":
                return
        elif dec is None or dec.kind != "priority":
            return
        if len(engine.state.stack) <= stop_stack_len:
            if not check_trigger_batches_on_stop or not engine.state.pending_trigger_batches:
                return
            continue
        principals = session.pending_principals()
        if not principals:
            if not recover_principals:
                return
            engine._grant_priority(engine.state.active_player)
            principals = session.pending_principals()
            if not principals:
                return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            if not raise_on_fail:
                return
            if fail_mode == "summary":
                raise AssertionError(f"{fail_prefix}: {res.summary}")
            raise AssertionError(f"{fail_prefix.format(principal=principals[0])}: {res}")


def resolve_stack_with_choices(
    session: CommanderSession,
    chooser: Any = None,
    *,
    max_steps: int = 60,
    trigger_mode: str = "begin_batch",
    schema_mode: str = "flexible",
    record_mode: str = "kind",
) -> list[dict[str, Any]]:
    """Drain pending trigger batches, pass priority, and answer semantic choices."""
    engine = session.engine
    seen_choices: list[dict[str, Any]] = []
    begin_pending_trigger_batch = None
    if trigger_mode == "begin_batch":
        from quorune.trigger_processing import begin_pending_trigger_batch as _begin_batch

        begin_pending_trigger_batch = _begin_batch
    for _ in range(max_steps):
        if engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority"
        ):
            if trigger_mode == "close_and_grant":
                if engine.state.pending_decision is not None:
                    engine.permissions.close_decision()
                    engine.state.pending_decision = None
                engine._grant_priority(engine.state.active_player)
            else:
                begin_pending_trigger_batch(engine)
                if engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority":
                    engine._grant_priority(engine.state.active_player)
            continue
        dec = session.state.pending_decision
        if dec is None:
            if not engine.state.stack and not engine.state.pending_trigger_batches:
                break
            engine._grant_priority(engine.state.active_player)
            continue
        if dec.kind == "priority" and not session.state.stack:
            if not engine.state.pending_trigger_batches:
                break
            continue
        principals = session.pending_principals()
        if not principals:
            engine._grant_priority(engine.state.active_player)
            principals = session.pending_principals()
            if not principals:
                break
        principal = principals[0]
        if dec.kind == "priority":
            res = session.act(principal, {"action_id": "pass"})
            if not res.ok:
                raise AssertionError(f"pass failed for {principal}: {res.summary}")
        else:
            seat = principal.removeprefix("pilot:")
            if schema_mode == "legal_actions_only":
                actor_payload = dec.payload_by_actor.get(seat, {})
                legal_actions = actor_payload.get("legal_actions", [])
                schema = legal_actions[0].get("choice_schema", {}) if legal_actions else {}
            else:
                actor_payload = (
                    (getattr(dec, "payload_by_actor", None) or {}).get(seat)
                    or (getattr(dec, "payload", None) or {})
                )
                schema = actor_payload.get("choice_schema") or {}
                if not schema:
                    for entry in actor_payload.get("legal_actions") or ():
                        if isinstance(entry, dict) and entry.get("choice_schema"):
                            schema = entry["choice_schema"]
                            break
            if record_mode == "prompt":
                prompt = str(actor_payload.get("prompt", ""))
                seen_choices.append({"principal": principal, "prompt": prompt, "schema": schema})
                if chooser is None:
                    raise AssertionError(f"Unexpected decision for {principal}: {prompt} / {schema}")
            else:
                seen_choices.append({"kind": dec.kind, "principal": principal, "schema": schema})
                if chooser is None:
                    raise AssertionError(f"unexpected decision {dec.kind!r}: {schema}")
            action = chooser(dec, principal, schema)
            res = session.act(principal, action)
            if not res.ok:
                raise AssertionError(f"choice {action!r} failed for {principal}: {res.summary}")
    return seen_choices

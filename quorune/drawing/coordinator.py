from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Mapping, Protocol

from ..model import GameState
from ..replacement import FrozenMap
from ..rules.faction_trigger_model import CountFactionDraw
from ..rules.opponent_draw_result import ObserveOpponentDraw
from ..rules.opponent_draw_followup import CountDistinctOpponentDraw
from ..replacement.immutable import thaw_value
from ..semantic_runtime.context import SemanticNodeError
from ..semantic_runtime.draw_reveals import (
    collect_draw_reveal_policies,
    DrawRevealPolicy,
)
from ..semantic_runtime.draw_replacements import (
    DrawReplacementHost,
    collect_draw_instruction_replacement_effects,
    collect_draw_replacement_effects,
    current_dredge_operation,
)
from ..semantic_runtime.draw_restrictions import current_draw_permission
from .restrictions import DrawPermission
from .captured_hand import CaptureDrawnHandCard
from .model import CountControllerDraw
from .continuation import (
    DrawDecisionContinuation,
    DrawResume,
    DrawRevealDecisionContinuation,
)
from .model import (
    DrawError,
    DrawEventRequest,
    DrawInstructionRequest,
    DrawnCardAction,
    PreparedDrawEvent,
    QueuedDraw,
    RevealDrawnCardBySource,
    prepare_draw_event,
    prepare_draw_instruction,
    prepare_ordinary_draw,
)
from .transaction import (
    DrawCommitHost,
    DrawCommitResult,
    commit_prepared_draw,
    commit_prepared_draw_result,
)


from .reveal_coordination import (
    _draw_reveal_policies,
    _issue_draw_reveal_choice,
    _prepare_reveal_or_issue_choice,
    _prepared_with_reveal_policies,
    _reveal_action,
    complete_draw_reveal,
)

_DREDGE_REASON_PREFIX = "Dredge "
_LIBRARY_ZONE = "library"
_PILOT_ROLE = "pilot"
_REASON_FIELD = "reason"


class DrawCoordinatorHost(
    DrawCommitHost,
    DrawReplacementHost,
    Protocol,
):
    state: GameState
    permissions: Any

    def _require_seat(self, seat: str, *, in_game: bool = False) -> Any: ...

    def _resolve_object(self, actor: str, ref: str, **kwargs: Any) -> Any: ...

    def _complete_draw_step_entry(self, active: str) -> None: ...

    def _continue_resolution(self, **kwargs: Any) -> None: ...


def draw_event_id(host: DrawCoordinatorHost, seat: str, scope: str) -> str:
    return (
        f"draw:{host.state.game_id}:{host.state.turn_sequence}:"
        f"{host.state.event_sequence + 1}:{seat}:{scope}"
    )


def commit_unreplaced_draws(
    host: DrawCoordinatorHost,
    seat: str,
    count: int,
    *,
    reason: str,
    private: bool,
) -> tuple[str, ...]:
    """Commit setup draws whose enclosing procedure is not a game draw."""

    host._require_seat(seat)
    instruction = prepare_draw_instruction(
        DrawInstructionRequest(
            event_id=draw_event_id(host, seat, "unreplaced"),
            player=seat,
            count=count,
            reason=reason,
            private=private,
        ),
        apnap_order=host.apnap_order(),
    )
    drawn: list[str] = []
    for _ in range(instruction.count or 0):
        prepared = prepare_draw_event(
            DrawEventRequest(
                event_id=draw_event_id(host, seat, "event"),
                player=seat,
                library_size=len(host.state.players[seat].zones[_LIBRARY_ZONE]),
                reason=reason,
                private=private,
            ),
            apnap_order=host.apnap_order(),
        )
        committed = commit_prepared_draw(host, prepared)
        drawn.extend(committed)
        if not committed:
            break
    return tuple(drawn)


def begin_draw_sequence(
    host: DrawCoordinatorHost,
    seat: str,
    count: int,
    *,
    reason: str,
    private: bool = False,
    continuation: Mapping[str, Any] | None = None,
    excluded_effect_ids: tuple[str, ...] = (),
    post_draw_actions: tuple[DrawnCardAction, ...] = (),
) -> None:
    """Resolve one draw instruction, then each draw independently."""

    resume = DrawResume.from_dict(dict(continuation or {"kind": "none"}))
    prepared_count = _prepare_runtime_draw_count(
        host,
        seat,
        count,
        reason=reason,
        private=private,
    )
    if prepared_count != count:
        # A historical instruction replacement creates its own draws.
        post_draw_actions = tuple(action for action in post_draw_actions if not isinstance(action, CaptureDrawnHandCard))
    _continue_draw_sequence(
        host,
        seat,
        prepared_count,
        reason=reason,
        private=private,
        resume=resume,
        excluded_effect_ids=excluded_effect_ids,
        post_draw_actions=post_draw_actions,
    )


def _prepare_runtime_draw_count(
    host: DrawCoordinatorHost,
    seat: str,
    count: int,
    *,
    reason: str,
    private: bool,
) -> int:
    """Prepare one instruction before the iterative per-draw coordinator."""

    host._require_seat(seat)
    instruction_request = DrawInstructionRequest(
        event_id=draw_event_id(host, seat, "instruction"),
        player=seat,
        count=count,
        reason=reason,
        private=private,
    )
    instruction_effects = _instruction_replacement_effects(host, seat)
    instruction = _prepare_runtime_draw_instruction(
        host,
        instruction_request,
        instruction_effects,
    )
    return instruction.count or 0


def _draw_batch_resume(
    draws: tuple[QueuedDraw, ...],
    *,
    after: DrawResume | None = None,
) -> DrawResume:
    final = after or DrawResume.none()
    if final.kind == "draw_batch":
        draws = (*draws, *final.draws)
        final = final.after or DrawResume.none()
    if not draws:
        return final
    return DrawResume(
        kind="draw_batch",
        draws=draws,
        after=None if final.kind == "none" else final,
    )


def order_turn_draws(
    host: DrawCoordinatorHost, draws: tuple[QueuedDraw, ...],
    order: tuple[str, ...] | None = None,
) -> tuple[QueuedDraw, ...]:
    """CR 805.6a. Freeze seat order once, before any replacement can suspend."""
    from ..errors import StateInvariantError
    from ..rules.team_combat import TeamCombat

    by_player = {}
    for draw in draws:
        by_player.setdefault(draw.player, []).append(draw)
    teams = {}
    for seat in host.apnap_order():
        members = TeamCombat.turn_members(host.state, seat)
        if seat not in members:
            raise StateInvariantError("Invalid turn draw team")
        teams.setdefault(members, tuple(p for p in members if p in by_player))
    default = tuple(p for group in teams.values() for p in group)
    if len(default) != len(by_player) or set(default) != set(by_player):
        raise StateInvariantError("Invalid draw participant")
    if order is None:
        order = default
    if (type(order) is not tuple or any(type(p) is not str for p in order)
            or len(order) != len(default) or set(order) != set(default)):
        raise DrawError("Expected each drawing seat exactly once")
    offset = 0
    for group in teams.values():
        if set(order[offset:offset + len(group)]) != set(group):
            raise DrawError("Draw order crosses turn teams")
        offset += len(group)
    return tuple(draw for seat in order for draw in by_player[seat])


def _team_draw_groups(host: DrawCoordinatorHost, draws: tuple[QueuedDraw, ...]):
    from ..rules.team_combat import TeamCombat

    seats = tuple(dict.fromkeys(draw.player for draw in draws))
    groups = {}
    for seat in seats:
        team = TeamCombat.turn_members(host.state, seat)
        groups.setdefault(team, [p for p in seats if p in team])
    return groups


def _choose_team_draw_batch_order(
    host: DrawCoordinatorHost,
    draws: tuple[QueuedDraw, ...],
    final: DrawResume,
    resume: Any = None,
) -> tuple[str, ...] | None:
    """CR 121.2d. Order shared-team effect draws: active team first, then nonactive teams."""
    groups = _team_draw_groups(host, draws)
    frame = {
        "kind": "draw_batch_team_order",
        "version": 1,
        "draws": [draw.to_dict() for draw in draws],
        "after": final.to_dict(),
        "teams": [list(team) for team in groups],
    }
    previous = [] if resume is None else resume.continuation.get("orders")
    if type(previous) is not list:
        raise DrawError("Invalid prior team draw orders")
    orders: list[list[str]] = []
    result: list[str] = []
    for team, group in groups.items():
        if len(group) == 1:
            result.extend(group)
            continue
        actor = team[0]
        if len(orders) < len(previous):
            order = previous[len(orders)]
        elif resume is not None:
            if (
                resume.actors != [actor]
                or set(resume.responses) != {actor}
                or resume.continuation != dict(frame, orders=orders)
            ):
                raise DrawError("Team draw order window changed")
            answer = resume.responses[actor]
            if type(answer) is not dict or answer.get("action") != "order":
                raise DrawError("Expected team draw order")
            order = answer.get("order")
            resume = None
        else:
            host.permissions.issue(
                kind="draw.team_order",
                role="pilot",
                actors=[actor],
                allowed_actions=["order"],
                payload_by_actor={actor: {"players": list(group)}},
                continuation=dict(frame, orders=orders),
            )
            return None
        if (
            type(order) is not list
            or any(type(p) is not str for p in order)
            or len(order) != len(group)
            or sorted(order) != sorted(group)
        ):
            raise DrawError("Order each drawing teammate once")
        orders.append(list(order))
        result.extend(order)
    if resume is not None:
        raise DrawError("No outstanding team draw order")
    return tuple(result)


def complete_team_draw_batch_order(host: DrawCoordinatorHost, decision: Any) -> None:
    """Resume a CR 121.2d shared-team-turns effect draw batch after a team orders its draws."""
    from ..errors import GameRuleError

    if (
        host.state.game_over
        or decision.role != "pilot"
        or decision.kind != "draw.team_order"
        or type(decision.continuation) is not dict
        or decision.continuation.get("kind") != "draw_batch_team_order"
        or decision.continuation.get("version") != 1
    ):
        raise GameRuleError("Stale team draw order")
    raw_draws = decision.continuation.get("draws")
    raw_after = decision.continuation.get("after")
    if type(raw_draws) is not list or type(raw_after) is not dict:
        raise GameRuleError("Malformed team draw order continuation")
    try:
        draws = tuple(QueuedDraw.from_dict(row) for row in raw_draws)
        final = DrawResume.from_dict(raw_after)
        groups = _team_draw_groups(host, draws)
        if decision.continuation.get("teams") != [list(team) for team in groups]:
            raise DrawError("Team draw order teams changed")
        chosen = _choose_team_draw_batch_order(host, draws, final, resume=decision)
        if chosen is None:
            return
        ordered = order_turn_draws(host, draws, chosen)
    except DrawError as exc:
        raise GameRuleError(str(exc)) from exc
    begin_draw_batch(host, ordered, continuation=final.to_dict(), _team_ordered=True)


def begin_draw_batch(
    host: DrawCoordinatorHost,
    draws: tuple[QueuedDraw, ...],
    *,
    continuation: Mapping[str, Any] | None = None,
    _team_ordered: bool = False,
) -> None:
    """Resolve queued instructions in order without bypassing replacements."""

    if any(not isinstance(draw, QueuedDraw) for draw in draws):
        raise DrawError("Draw batch requires typed queued draws")
    final = DrawResume.from_dict(dict(continuation or {"kind": "none"}))
    if final.kind == "turn_draw":
        draws = tuple(draw for draw in draws
                      if draw.player not in host.state.players or host.state.players[draw.player].in_game)
    if not draws:
        resume_after_draw(host, final)
        return
    if final.kind != "turn_draw" and not _team_ordered:
        draw_seats = {draw.player for draw in draws}
        if len(draw_seats) >= 2:
            active_apnap = host.apnap_order()
            if draw_seats <= set(active_apnap):
                from ..rules.team_combat import TeamCombat

                if any(len(TeamCombat.turn_members(host.state, seat)) > 1 for seat in active_apnap):
                    draws = order_turn_draws(host, draws)
                    groups = _team_draw_groups(host, draws)
                    if any(len(group) > 1 for group in groups.values()):
                        chosen = _choose_team_draw_batch_order(host, draws, final)
                        if chosen is None:
                            return
                        draws = order_turn_draws(host, draws, chosen)
    current, remaining = draws[0], draws[1:]
    begin_draw_sequence(
        host,
        current.player,
        current.count,
        reason=current.reason,
        private=current.private,
        continuation=_draw_batch_resume(remaining, after=final).to_dict(),
        excluded_effect_ids=current.excluded_effect_ids,
        post_draw_actions=current.post_draw_actions,
    )


def _replacement_effects(
    host: DrawCoordinatorHost,
    seat: str,
    excluded_effect_ids: tuple[str, ...] = (),
    *,
    permission: DrawPermission | None = None,
) -> tuple[Any, ...]:
    # The first proposal already queried permission for this individual draw.
    # Restored choices (including miracle, reveal and dredge mill) must query
    # again. An unchanged or empty replacement list does not prove legality.
    _require_permitted_draw(host, seat, permission)
    try:
        excluded = set(excluded_effect_ids)
        return tuple(
            effect
            for effect in collect_draw_replacement_effects(host, seat)
            if effect.effect_id not in excluded
        )
    except SemanticNodeError as exc:
        raise DrawError(str(exc)) from exc


def _instruction_replacement_effects(
    host: DrawCoordinatorHost,
    seat: str,
) -> tuple[Any, ...]:
    try:
        return collect_draw_instruction_replacement_effects(host, seat)
    except SemanticNodeError as exc:
        raise DrawError(str(exc)) from exc


def _prepare_runtime_draw_instruction(
    host: DrawCoordinatorHost,
    request: DrawInstructionRequest,
    effects: tuple[Any, ...],
) -> Any:
    """Resolve the closed commutative draw-doubling family canonically."""

    selections: list[str] = []
    while True:
        prepared = prepare_draw_instruction(
            request,
            apnap_order=host.apnap_order(),
            effects=effects,
            selections=selections,
            require_all_selections=False,
        )
        pending = prepared.pending
        if pending is None:
            return prepared
        by_id = {effect.effect_id: effect for effect in effects}
        options = tuple(pending.choice.options)
        if (
            pending.choice.optional_options
            or not options
            or any(
                effect_id not in by_id
                or len(by_id[effect_id].operations) != 1
                or by_id[effect_id].operations[0].to_dict()
                != {"op": "multiply", "field": "count", "factor": 2}
                for effect_id in options
            )
        ):
            raise DrawError(
                "A draw instruction requires an unsupported material replacement choice"
            )
        selections.append(sorted(options)[0])


def _require_permitted_draw(
    host: DrawCoordinatorHost,
    seat: str,
    permission: DrawPermission | None = None,
) -> None:
    current = _draw_permission(host, seat) if permission is None else permission
    if current.player != seat or not current.allows_individual_draw():
        raise DrawError("Draw permission changed before completion")


def _draw_permission(host: DrawCoordinatorHost, seat: str) -> DrawPermission:
    try:
        return current_draw_permission(host, seat)
    except SemanticNodeError as exc:
        raise DrawError(str(exc)) from exc


def _prepare_runtime_draw_event(
    host: DrawCoordinatorHost,
    request: DrawEventRequest,
    effects: tuple[Any, ...],
) -> tuple[PreparedDrawEvent, tuple[str, ...]]:
    """Auto-apply forced singleton replacements, preserving real choices."""

    selections: list[str] = []
    while True:
        prepared = prepare_draw_event(
            request,
            apnap_order=host.apnap_order(),
            effects=effects,
            selections=selections,
            require_all_selections=False,
        )
        pending = prepared.pending
        if pending is None:
            return prepared, tuple(selections)
        options = tuple(pending.choice.options)
        if len(options) != 1 or pending.choice.optional_options:
            return prepared, tuple(selections)
        selections.append(options[0])


def _retain_committed_draw_observers(draw, original):
    observers = tuple(
        action for action in original.post_draw_actions
        if isinstance(action, (CountControllerDraw, CountFactionDraw, ObserveOpponentDraw, CountDistinctOpponentDraw))
        and action not in draw.post_draw_actions
    )
    return replace(draw, post_draw_actions=(*draw.post_draw_actions, *observers)) if observers else draw


def _arrange_draw_result(
    host: DrawCoordinatorHost,
    result: DrawCommitResult,
    unconsumed: QueuedDraw,
    resume: DrawResume,
) -> tuple[int, DrawResume] | None:
    """Place replacement actions ahead of the rest of the current draw."""
    if result.discard_followup is not None or result.scheduled_result is not None or result.library_choice is not None:
        after = (
            DrawResume(kind="draw_remainder", draws=(unconsumed,), after=resume)
            if unconsumed.count else resume
        )
        if result.library_choice is not None:
            from .library_choice_coordination import begin_library_choice_draw

            begin_library_choice_draw(host, result.library_choice, after)
            return None
        if result.discard_followup is not None:
            from .discard_coordination import begin_discard_replacement

            followup = _retain_committed_draw_observers(result.discard_followup, unconsumed)
            if begin_discard_replacement(host, followup, after):
                return None
        else:
            from .scheduled_draw_coordination import begin_scheduled_draw_result

            if begin_scheduled_draw_result(host, result.scheduled_result, after):
                return None
    if result.result_draws:
        tail = _draw_batch_resume((unconsumed,) if unconsumed.count else (), after=resume)
        observed = tuple(_retain_committed_draw_observers(draw, unconsumed) for draw in result.result_draws)
        return 0, _draw_batch_resume(observed, after=tail)
    return unconsumed.count, resume


def _continue_draw_sequence(
    host: DrawCoordinatorHost,
    seat: str,
    remaining: int,
    *,
    reason: str,
    private: bool,
    resume: DrawResume,
    excluded_effect_ids: tuple[str, ...] = (),
    post_draw_actions: tuple[DrawnCardAction, ...] = (),
) -> None:
    """Drain draw events and queued instructions without Python recursion."""

    while True:
        while remaining > 0:
            request = DrawEventRequest(
                event_id=draw_event_id(host, seat, "event"),
                player=seat,
                library_size=len(
                    host.state.players[seat].zones[_LIBRARY_ZONE]
                ),
                reason=reason,
                private=private,
                excluded_effect_ids=excluded_effect_ids,
                post_draw_actions=post_draw_actions,
            )
            permission = _draw_permission(host, seat)
            if not permission.allows_individual_draw():
                prepared = prepare_draw_event(
                    request,
                    apnap_order=host.apnap_order(),
                    prohibition_ids=permission.restriction_ids,
                )
                commit_prepared_draw_result(host, prepared)
                remaining -= 1
                continue
            effects = _replacement_effects(
                host, seat, excluded_effect_ids, permission=permission
            )
            prepared, automatic_selections = _prepare_runtime_draw_event(
                host,
                request,
                effects,
            )
            if prepared.pending is not None:
                _issue_draw_replacement_choice(
                    host,
                    DrawDecisionContinuation(
                        event_id=request.event_id,
                        seat=seat,
                        remaining_draws=remaining,
                        library_size=request.library_size,
                        reason=reason,
                        private=private,
                        effects=effects,
                        selections=automatic_selections,
                        after=resume,
                        excluded_effect_ids=excluded_effect_ids,
                        post_draw_actions=post_draw_actions,
                    ),
                    prepared,
                )
                return
            prepared = _prepare_reveal_or_issue_choice(
                host,
                prepared,
                remaining_draws=remaining,
                resume=resume,
            )
            if prepared is None:
                return
            result = commit_prepared_draw_result(host, prepared)
            if host.state.game_over:
                return
            remaining -= 1
            if result.has_followup:
                arranged = _arrange_draw_result(
                    host, result,
                    QueuedDraw(seat, remaining, reason, private, excluded_effect_ids, post_draw_actions),
                    resume,
                )
                if arranged is None:
                    return
                remaining, resume = arranged

        if resume.kind != "draw_batch":
            resume_after_draw(host, resume)
            return

        current, queued = resume.draws[0], resume.draws[1:]
        final = resume.after or DrawResume.none()
        resume = _draw_batch_resume(queued, after=final)
        if (final.kind == "turn_draw" and current.player in host.state.players
                and not host.state.players[current.player].in_game):
            continue
        seat = current.player
        reason = current.reason
        private = current.private
        excluded_effect_ids = current.excluded_effect_ids
        post_draw_actions = current.post_draw_actions
        remaining = _prepare_runtime_draw_count(
            host,
            seat,
            current.count,
            reason=reason,
            private=private,
        )


def _choice_id(effect: Any) -> str:
    return next(
        (
            str(source_ref)
            for operation in effect.operations
            if (source_ref := getattr(operation, "source_ref", None))
        ),
        effect.effect_id,
    )


def _issue_draw_replacement_choice(
    host: DrawCoordinatorHost,
    continuation: DrawDecisionContinuation,
    prepared: PreparedDrawEvent,
) -> None:
    pending = prepared.pending
    if pending is None or pending.choice.chooser != continuation.seat:
        raise DrawError("Draw replacement choice has the wrong affected player")
    by_id = {effect.effect_id: effect for effect in continuation.effects}
    options = [
        {
            "id": _choice_id(by_id[effect_id]),
            "label": by_id[effect_id].label or effect_id,
        }
        for effect_id in pending.choice.options
    ]
    if set(pending.choice.options) == set(pending.choice.optional_options):
        options.insert(0, {"id": "draw", "label": "Draw a card"})
    legal_values = [str(option["id"]) for option in options]
    host.permissions.issue(
        kind="draw.replacement",
        role=_PILOT_ROLE,
        actors=[continuation.seat],
        allowed_actions=["choose"],
        payload_by_actor={
            continuation.seat: {
                _REASON_FIELD: continuation.reason,
                "remaining_draws": continuation.remaining_draws,
                "options": options,
                "legal_actions": [
                    {
                        "id": "choose",
                        "action": "choose",
                        "choice_schema": {
                            "field": "choice",
                            "legal_values": legal_values,
                        },
                    }
                ],
            }
        },
        continuation=continuation.to_dict(),
    )


def _selected_effect_id(
    continuation: DrawDecisionContinuation,
    pending: PreparedDrawEvent,
    choice: str,
) -> str | None:
    if pending.pending is None:
        return None
    by_id = {effect.effect_id: effect for effect in continuation.effects}
    return next(
        (
            effect_id
            for effect_id in pending.pending.choice.options
            if effect_id == choice or _choice_id(by_id[effect_id]) == choice
        ),
        None,
    )


def complete_draw_replacement(
    host: DrawCoordinatorHost,
    decision: Any,
) -> None:
    raw_continuation = decision.continuation
    if "schema_version" not in raw_continuation:
        _complete_legacy_draw_replacement(host, decision)
        return
    continuation = DrawDecisionContinuation.from_dict(raw_continuation)
    seat = decision.actors[0]
    if seat != continuation.seat:
        raise DrawError("Draw continuation seat changed")
    response = decision.responses[seat]
    choice = response.get("choice")
    if type(choice) is not str or not choice:
        raise DrawError("Draw replacement choice is required")
    current_effects = _replacement_effects(
        host,
        seat,
        continuation.excluded_effect_ids,
    )
    if current_effects != continuation.effects:
        raise DrawError("Draw replacement sources changed before completion")
    current = prepare_draw_event(
        continuation.request,
        apnap_order=host.apnap_order(),
        effects=continuation.effects,
        selections=continuation.selections,
        require_all_selections=False,
    )
    if current.pending is None:
        raise DrawError("Draw replacement continuation is already closed")
    if choice == "draw":
        prepared = prepare_ordinary_draw(
            continuation.request,
            apnap_order=host.apnap_order(),
            effects=continuation.effects,
            selections=continuation.selections,
        )
        selections = tuple(
            selection.effect_id for selection in prepared.journal
        )
    else:
        selected_effect = _selected_effect_id(continuation, current, choice)
        if selected_effect is None:
            raise DrawError("Selected draw replacement is not available")
        selections = (*continuation.selections, selected_effect)
        prepared = prepare_draw_event(
            continuation.request,
            apnap_order=host.apnap_order(),
            effects=continuation.effects,
            selections=selections,
            require_all_selections=False,
        )
    if prepared.pending is not None:
        _issue_draw_replacement_choice(
            host,
            replace(continuation, selections=tuple(selections)),
            prepared,
        )
        return
    prepared = _prepare_reveal_or_issue_choice(
        host,
        prepared,
        remaining_draws=continuation.remaining_draws,
        resume=continuation.after,
    )
    if prepared is None:
        return
    _commit_selected_draw(host, replace(continuation, selections=tuple(selections)), prepared)


def _issue_dredge_mill_choice(host, continuation, prepared, selections, required):
    from .discard_coordination import validate_draw_mill_batch
    from ..replacement.ordering import replacement_choice_payload

    resolution = prepared.resolution
    if resolution is None or resolution.kind != "dredge":
        raise required
    validate_draw_mill_batch(required.batch, actor=resolution.player, count=resolution.dredge_mill_count)
    chooser = required.pending.choice.chooser
    host.permissions.issue(
        kind="replacement.order", role="pilot", actors=[chooser], allowed_actions=["choose"],
        payload_by_actor={chooser: replacement_choice_payload(required.pending, required.effects)},
        continuation={
            "replacement_resume_kind": "draw_dredge_mill",
            "dredge_draw": continuation.to_dict(),
            "replacement_selections": list(selections),
            "replacement_batch": required.batch.to_dict(),
            "replacement_effects": [effect.to_dict() for effect in required.effects],
        },
    )


def _commit_selected_draw(host, continuation, prepared, *, selections=()):
    from ..replacement.ordering import ReplacementChoiceRequired

    seat = continuation.seat
    try:
        result = commit_prepared_draw_result(host, prepared, mill_replacement_selections=selections)
    except ReplacementChoiceRequired as required:
        from ..semantic_runtime.mill_replacements import collect_mill_amount_replacements

        if selections or collect_mill_amount_replacements(host, (seat,)):
            _issue_dredge_mill_choice(host, continuation, prepared, selections, required)
            return
        raise
    if host.state.game_over:
        return
    remaining = continuation.remaining_draws - 1
    resume = continuation.after
    if result.has_followup:
        arranged = _arrange_draw_result(
            host, result,
            QueuedDraw(
                seat, remaining, continuation.reason, continuation.private,
                continuation.excluded_effect_ids, continuation.post_draw_actions,
            ),
            resume,
        )
        if arranged is None:
            return
        remaining, resume = arranged
    _continue_draw_sequence(
        host,
        seat,
        remaining,
        reason=continuation.reason,
        private=continuation.private,
        resume=resume,
        excluded_effect_ids=continuation.excluded_effect_ids,
        post_draw_actions=continuation.post_draw_actions,
    )


def _prepared_dredge_draw(continuation, apnap_order):
    prepared = prepare_draw_event(
        continuation.request, apnap_order=apnap_order, effects=continuation.effects,
        selections=continuation.selections, require_all_selections=False,
    )
    if prepared.pending is not None or prepared.resolution is None or prepared.resolution.kind != "dredge":
        raise DrawError("Dredge Mill continuation requires the committed draw replacement")
    return prepared


def decode_dredge_mill_replacement(continuation_type, value, batch, effects):
    from ..replacement.immutable import FrozenMap
    from ..replacement.model import ReplacementEffectError
    from ..replacement.replay import _decode_combat_selections
    from .discard_coordination import validate_draw_mill_batch

    try:
        continuation = DrawDecisionContinuation.from_dict(value["dredge_draw"])
        prepared = _prepared_dredge_draw(continuation, batch.apnap_order)
        validate_draw_mill_batch(batch, actor=continuation.seat, count=prepared.resolution.dredge_mill_count)
    except (ValueError, TypeError, KeyError) as exc:
        raise ReplacementEffectError(str(exc)) from exc
    return continuation_type(
        batch=batch, effects=effects, resume_kind="draw_dredge_mill",
        effect=FrozenMap(continuation.to_dict()), replacement_selections=_decode_combat_selections(value),
    )


def resume_dredge_mill_replacement(host, restored, selection, *, error_type):
    from ..replacement.immutable import thaw_value
    from ..replacement.ordering import ReplacementChoiceRequired
    from .discard_coordination import same_draw_movement_choice

    try:
        continuation = DrawDecisionContinuation.from_dict(restored.thaw_effect())
        if _replacement_effects(host, continuation.seat, continuation.excluded_effect_ids) != continuation.effects:
            raise DrawError("Draw replacement sources changed before Dredge completes")
        prepared = _prepared_dredge_draw(continuation, host.apnap_order())
        selections = tuple(thaw_value(item) for item in restored.replacement_selections)
        with host.transaction():
            try:
                commit_prepared_draw_result(host, prepared, mill_replacement_selections=selections)
            except ReplacementChoiceRequired as required:
                if not same_draw_movement_choice(required, restored):
                    raise DrawError("The Dredge Mill replacement inputs changed") from required
            else:
                raise DrawError("The Dredge Mill no longer needs a replacement choice")
        _commit_selected_draw(host, continuation, prepared, selections=(*selections, selection))
    except (ValueError, TypeError, KeyError) as exc:
        raise error_type(str(exc)) from exc


def complete_draw_decision(
    host: DrawCoordinatorHost,
    decision: Any,
) -> None:
    """Route one draw-owned decision through the canonical coordinator."""

    if decision.kind == "draw.replacement":
        complete_draw_replacement(host, decision)
        return
    if decision.kind == "draw.discard":
        from .discard_coordination import complete_draw_discard_choice

        complete_draw_discard_choice(host, decision)
        return
    if decision.kind == "draw.reveal":
        complete_draw_reveal(host, decision)
        return
    if decision.kind == "draw.miracle_reveal":
        from .miracle_coordination import complete_miracle_reveal
        complete_miracle_reveal(host, decision)
        return
    if decision.kind in {"draw.library_kind", "draw.library_bottom"}:
        from .library_choice_coordination import complete_library_choice_draw

        complete_library_choice_draw(host, decision)
        return
    raise DrawError(f"Unsupported draw decision {decision.kind!r}")


def _complete_legacy_draw_replacement(
    host: DrawCoordinatorHost,
    decision: Any,
) -> None:
    """Explicit Game Record v3 compatibility for pre-transaction saves."""

    seat = decision.actors[0]
    response = decision.responses[seat]
    continuation = dict(decision.continuation)
    choice = response.get("choice")
    if type(choice) is not str or not choice:
        raise DrawError("Legacy draw replacement choice is required")
    _require_permitted_draw(host, seat)
    candidate_values = continuation.get("candidates")
    if not isinstance(candidate_values, list) or any(
        not isinstance(value, Mapping) for value in candidate_values
    ):
        raise DrawError("Legacy draw candidates are malformed")
    candidates = {
        value.get("id"): value
        for value in candidate_values
        if type(value.get("id")) is str
    }
    reason = continuation.get(_REASON_FIELD)
    private = continuation.get("private")
    remaining = continuation.get("remaining_draws")
    if (
        type(reason) is not str
        or not reason
        or type(private) is not bool
        or type(remaining) is not int
        or remaining < 1
    ):
        raise DrawError("Legacy draw continuation is malformed")
    if choice == "draw":
        commit_unreplaced_draws(
            host, seat, 1, reason=reason, private=private
        )
    elif choice in candidates:
        candidate = candidates[choice]
        mill_count = candidate.get("mill")
        if type(mill_count) is not int or mill_count < 1:
            raise DrawError("Legacy Dredge count is malformed")
        try:
            operation = current_dredge_operation(host, seat, choice)
        except SemanticNodeError as exc:
            raise DrawError(str(exc)) from exc
        if operation is None or operation.mill_count != mill_count:
            raise DrawError(
                "The legacy Dredge replacement is no longer available"
            )
        card = host._resolve_object(
            seat,
            choice,
            zones={"graveyard"},
            owned_only=True,
        )
        library = host.state.players[seat].zones[_LIBRARY_ZONE]
        if (
            operation.source_object_id != card.object_id
            or operation.source_zone_change_counter
            != card.zone_change_counter
            or len(library) < mill_count
        ):
            raise DrawError(
                "The legacy Dredge replacement is no longer available"
            )
        milled_ids = list(reversed(library[-mill_count:]))
        host._move_cards_simultaneously(
            [(object_id, "graveyard") for object_id in milled_ids],
            reason=f"{_DREDGE_REASON_PREFIX}{mill_count}",
            log=False,
        )
        host.move_card(
            card.object_id,
            "hand",
            reason=f"{_DREDGE_REASON_PREFIX}{mill_count}",
            semantic_events=True,
        )
        host._log(
            seat,
            "draw.replaced.dredge",
            (
                f"{seat} replaced a draw by milling {mill_count} "
                f"and returning {card.ref}."
            ),
            {
                "player": seat,
                "card": card.ref,
                "mill": mill_count,
                "objects": [
                    host.state.cards[value].ref for value in milled_ids
                ],
                _REASON_FIELD: reason,
            },
            visibility=[seat, "analyst"],
            importance=2,
            changed_objects=[card.object_id, *milled_ids],
            changed_players=[seat],
        )
    else:
        raise DrawError(
            "Choose the normal draw or an available legacy Dredge card"
        )
    resume = DrawResume.from_dict(
        dict(continuation.get("after") or {"kind": "none"})
    )
    _continue_draw_sequence(
        host,
        seat,
        remaining - 1,
        reason=reason,
        private=private,
        resume=resume,
    )


def resume_after_draw(
    host: DrawCoordinatorHost,
    continuation: DrawResume | Mapping[str, Any],
) -> None:
    resume = (
        continuation
        if isinstance(continuation, DrawResume)
        else DrawResume.from_dict(continuation)
    )
    if resume.kind == "none":
        return
    if resume.kind == "turn_draw":
        host._complete_draw_step_entry(resume.seat)
        return
    if resume.kind == "combat_damage":
        from ..rules.combat_prevention_draw import complete_combat_damage_draws

        complete_combat_damage_draws(host)
        return
    if resume.kind == "semantic_resolution":
        host._continue_resolution(
            stack_ref=resume.stack_ref,
            effects=[thaw_value(value) for value in resume.effects],
            destination=resume.destination,
            note=resume.note,
            instruction_pointer=resume.instruction_pointer,
        )
        return
    if resume.kind == "draw_remainder":
        draw, = resume.draws
        _continue_draw_sequence(
            host, draw.player, draw.count, reason=draw.reason, private=draw.private,
            resume=resume.after or DrawResume.none(),
            excluded_effect_ids=draw.excluded_effect_ids, post_draw_actions=draw.post_draw_actions,
        )
        return
    if resume.kind == "draw_batch":
        begin_draw_batch(
            host,
            resume.draws,
            continuation=(
                resume.after or DrawResume.none()
            ).to_dict(),
            _team_ordered=True,
        )
        return
    raise DrawError(f"Unsupported post-draw continuation {resume.kind!r}")


_PROCESS_DRAW_KINDS = frozenset({"cast", "activate"})
_PROCESS_DRAW_OUTCOMES = frozenset({"completed", "reversed"})


@dataclass(frozen=True, slots=True)
class PendingProcessDrawHold:
    """CR 121.8 face-down holding record for a card drawn during casting/activation.

    While ``resolved`` is False the card is kept face down, has no
    characteristics, cannot pay characteristic-requiring costs, and defers any
    reveal instruction until the enclosing spell/ability completes.  If the
    enclosing process is reversed, any deferred reveal is suppressed.
    """

    process_kind: str
    process_id: str
    player: str
    object_id: str
    logical_object_id: str
    ref: str
    reveal_requested: bool = False
    revealed: bool = False
    resolved: bool = False
    outcome: str | None = None

    def __post_init__(self) -> None:
        if self.process_kind not in _PROCESS_DRAW_KINDS:
            raise DrawError("Process draw hold requires process_kind 'cast' or 'activate'")
        for field_name in ("process_id", "player", "object_id", "logical_object_id", "ref"):
            value = getattr(self, field_name)
            if type(value) is not str or not value:
                raise DrawError(f"Process draw hold requires non-empty {field_name}")
        if type(self.reveal_requested) is not bool or type(self.revealed) is not bool or type(self.resolved) is not bool:
            raise DrawError("Process draw hold boolean fields must be exact bools")
        if not self.resolved:
            if self.outcome is not None or self.revealed:
                raise DrawError("Unresolved process draw hold cannot have an outcome or be revealed")
        else:
            if self.outcome not in _PROCESS_DRAW_OUTCOMES:
                raise DrawError("Resolved process draw hold requires outcome 'completed' or 'reversed'")
            if self.outcome == "reversed" and self.revealed:
                raise DrawError("Reversed process draw hold must not reveal deferred cards")
            if self.revealed and not self.reveal_requested:
                raise DrawError("Process draw hold cannot reveal without reveal_requested")

    def to_dict(self) -> dict[str, Any]:
        return {
            "process_kind": self.process_kind,
            "process_id": self.process_id,
            "player": self.player,
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
            "ref": self.ref,
            "reveal_requested": self.reveal_requested,
            "revealed": self.revealed,
            "resolved": self.resolved,
            "outcome": self.outcome,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> PendingProcessDrawHold:
        expected = {
            "process_kind",
            "process_id",
            "player",
            "object_id",
            "logical_object_id",
            "ref",
            "reveal_requested",
            "revealed",
            "resolved",
            "outcome",
        }
        if not isinstance(raw, Mapping) or set(raw) != expected:
            raise DrawError("Malformed process draw hold snapshot")
        return cls(
            process_kind=raw["process_kind"],
            process_id=raw["process_id"],
            player=raw["player"],
            object_id=raw["object_id"],
            logical_object_id=raw["logical_object_id"],
            ref=raw["ref"],
            reveal_requested=raw["reveal_requested"],
            revealed=raw["revealed"],
            resolved=raw["resolved"],
            outcome=raw["outcome"],
        )


def hold_draw_during_process(
    player: str,
    *,
    process_kind: str,
    process_id: str,
    object_id: str,
    logical_object_id: str,
    ref: str,
    reveal_requested: bool = False,
) -> PendingProcessDrawHold:
    """Create a CR 121.8 face-down hold for a card drawn mid-cast or mid-activation."""
    return PendingProcessDrawHold(
        process_kind=process_kind,
        process_id=process_id,
        player=player,
        object_id=object_id,
        logical_object_id=logical_object_id,
        ref=ref,
        reveal_requested=reveal_requested,
    )


def characteristics_for_held_draw(
    hold: PendingProcessDrawHold,
    underlying: Mapping[str, Any],
) -> Mapping[str, Any]:
    """Return no characteristics while held face down per CR 121.8."""
    if not isinstance(hold, PendingProcessDrawHold):
        raise DrawError("Expected a PendingProcessDrawHold")
    if not hold.resolved:
        return FrozenMap({})
    return FrozenMap(dict(underlying))


def can_pay_characteristic_cost_with_held_draw(
    hold: PendingProcessDrawHold,
    *,
    requires_characteristics: bool,
) -> bool:
    """A face-down held draw cannot pay any cost requiring specific characteristics."""
    if not isinstance(hold, PendingProcessDrawHold):
        raise DrawError("Expected a PendingProcessDrawHold")
    if type(requires_characteristics) is not bool:
        raise DrawError("requires_characteristics must be an exact bool")
    if requires_characteristics and not hold.resolved:
        return False
    return True


def resolve_held_draws_for_process(
    holds: tuple[PendingProcessDrawHold, ...],
    *,
    process_kind: str,
    process_id: str,
    outcome: str,
) -> tuple[tuple[PendingProcessDrawHold, ...], tuple[PendingProcessDrawHold, ...]]:
    """Release CR 121.8 holds on spell/ability completion or reversal.

    Returns ``(updated_holds, newly_revealed_holds)``.
    """
    if process_kind not in _PROCESS_DRAW_KINDS:
        raise DrawError("Process draw release requires process_kind 'cast' or 'activate'")
    if type(process_id) is not str or not process_id:
        raise DrawError("Process draw release requires a non-empty process_id")
    if outcome not in _PROCESS_DRAW_OUTCOMES:
        raise DrawError("Process draw release requires outcome 'completed' or 'reversed'")
    updated: list[PendingProcessDrawHold] = []
    newly_revealed: list[PendingProcessDrawHold] = []
    matched = 0
    for hold in holds:
        if not isinstance(hold, PendingProcessDrawHold):
            raise DrawError("Expected PendingProcessDrawHold entries")
        if hold.process_kind == process_kind and hold.process_id == process_id:
            if hold.resolved:
                raise DrawError("Process draw hold was already resolved")
            matched += 1
            reveal_now = outcome == "completed" and hold.reveal_requested
            resolved_hold = replace(
                hold,
                resolved=True,
                outcome=outcome,
                revealed=reveal_now,
            )
            updated.append(resolved_hold)
            if reveal_now:
                newly_revealed.append(resolved_hold)
        else:
            updated.append(hold)
    if matched == 0:
        raise DrawError("No pending process draw holds matched the specified process")
    return tuple(updated), tuple(newly_revealed)


def project_held_draw_for_viewer(
    hold: PendingProcessDrawHold,
    *,
    viewer: str,
    underlying: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Privacy-safe projection honoring CR 121.8 face-down and deferred-reveal rules."""
    if not isinstance(hold, PendingProcessDrawHold):
        raise DrawError("Expected a PendingProcessDrawHold")
    if type(viewer) is not str or not viewer:
        raise DrawError("Viewer seat must be a non-empty string")
    if not hold.resolved:
        # CR 121.8: while held face down, even a requested reveal is deferred;
        # no characteristics or public identity may leak.
        return {
            "face_down": True,
            "held_during": hold.process_kind,
            "reveal_deferred": hold.reveal_requested,
            "characteristics": {},
            "owner_visible_slot": viewer == hold.player,
        }
    if hold.revealed:
        return {
            "face_down": False,
            "revealed": True,
            "ref": hold.ref,
            "outcome": hold.outcome,
            "characteristics": dict(underlying or {}),
        }
    if viewer == hold.player:
        return {
            "face_down": False,
            "revealed": False,
            "ref": hold.ref,
            "outcome": hold.outcome,
            "characteristics": dict(underlying or {}),
        }
    return {
        "face_down": False,
        "revealed": False,
        "hidden": True,
        "outcome": hold.outcome,
    }


__all__ = [
    "begin_draw_batch",
    "begin_draw_sequence",
    "can_pay_characteristic_cost_with_held_draw",
    "characteristics_for_held_draw",
    "commit_unreplaced_draws",
    "complete_draw_decision",
    "complete_draw_reveal",
    "complete_draw_replacement",
    "DrawCoordinatorHost",
    "draw_event_id",
    "hold_draw_during_process",
    "PendingProcessDrawHold",
    "project_held_draw_for_viewer",
    "resolve_held_draws_for_process",
    "resume_after_draw",
]

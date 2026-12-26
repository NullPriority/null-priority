"""Drive room-configured Codex seats through the normal authenticated game actor."""

from __future__ import annotations

import asyncio
from collections import deque
from contextlib import suppress
from dataclasses import dataclass
from functools import partial
import json
import logging
from time import perf_counter, time_ns
from typing import Any, Awaitable, Callable, Mapping, Protocol, Sequence
from uuid import uuid4

from quorune.protocol import PROTOCOL_VERSION
from quorune.runtime import GameActor, GameActorClosed, GameActorUnavailable, GameLifecycleConflict, PilotPriorityWindow
from quorune.service import CommandEnvelope

from .codex_pilot_provider import CodexPilotProviderError, PilotConversation
from .codex_seat_config import CodexCallReservation
from .codex_seat_protocol import (
    PROMPT_VERSION,
    _DECISION_ATTEMPTS,
    _FRAME_FIELDS,
    _MAX_CHOICES_BYTES,
    _PREFERRED_PROMPT_WIRE_BYTES,
    _PROMPT,
    _RETRY_LABELS,
    _STOP_ORDER,
    _STOP_WINDOWS,
    _TRANSPORT_FIELDS,
    _Decision,
    _DecisionUnavailable,
    _PassOption,
    _PilotFrame,
    _PilotPass,
    _Retries,
    _RetryFeedback,
    _UnusableReply,
    _answer_shortcut,
    _automatic_choice,
    _available_shortcut,
    _collect_visible_cids,
    _forced_action,
    _full_decision_frame as _protocol_full_decision_frame,
    _idle_main_phase_pass,
    _matches_projected_stack,
    _open_proven_loop,
    _pass_option,
    _pilot_frame_patch,
    _prompt_value,
    _read_decision,
    _require_fields,
    _response_schema,
    _shortcut_current,
    _shortcut_decision,
    _validate_response,
)
from .store import StoreConflict, StoreForbidden


_logger = logging.getLogger(__name__)
_PROVIDER_PAUSE_REASONS = {
    "connect": "Codex could not connect",
    "input": "Codex received invalid decision text",
    "model/list": "Codex could not confirm the selected model",
    "thread/start": "Codex could not open a pilot chat",
    "thread/resume": "Codex could not resume its pilot chat",
    "turn/start": "Codex could not start a decision",
    "turn/completed": "Codex could not finish a decision",
    "response": "Codex did not return a usable choice",
}

_QUEUE_TIMEOUT = 30
_CHOOSE_TIMEOUT = 82
_QUIET_CHECK_SECONDS = 15
_SERVICE_ERRORS = (GameActorClosed, GameActorUnavailable)


def _full_decision_frame(
    seat: str,
    packet: Mapping[str, Any],
    decision: _Decision,
    instructions: str,
    definitions: dict[str, Mapping[str, Any]],
    public_activity: tuple[Mapping[str, Any], ...],
    feedback: _RetryFeedback | None,
    *,
    table_talk: Sequence[Mapping[str, str]] = (),
    priority_pass: Mapping[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    return _protocol_full_decision_frame(
        seat, packet, decision, instructions, definitions, public_activity, feedback,
        table_talk=table_talk, priority_pass=priority_pass, max_wire_bytes=_PREFERRED_PROMPT_WIRE_BYTES,
    )


def _decision_prompt(
    seat: str,
    packet: Mapping[str, Any],
    decision: _Decision,
    instructions: str,
    definitions: dict[str, Mapping[str, Any]],
    public_activity: tuple[Mapping[str, Any], ...],
    feedback: _RetryFeedback | None,
) -> str:
    return _full_decision_frame(seat, packet, decision, instructions, definitions, public_activity, feedback)[0]


class CodexSeatProfile(Protocol):
    model: str
    reasoning_effort: str
    ultrafast: bool
    instructions: str


class CodexSeatProvider(Protocol):
    def choose(
        self, *, prompt: str, schema: dict[str, Any], model: str,
        reasoning_effort: str, ultrafast: bool, thread_id: str | None,
        conversation: PilotConversation | None = None, warm_prompt: str | None = None,
    ) -> tuple[dict[str, Any], str]: ...


class _Hub(Protocol):
    def version(self, game_id: str) -> int: ...
    def notify(self, game_id: str) -> None: ...
    async def wait(self, game_id: str, after: int, timeout: float = 15) -> int: ...


class _SeatPause(RuntimeError):
    pass


class _PassExpired(Exception):
    """Return the still-issued decision to its pilot without consuming it."""


def _pass_admission(
    actor: GameActor, window: PilotPriorityWindow, previous: _PilotPass | None,
    authorize: Callable[[], None] | None, require_thread: Callable[..., None] | None,
    table_talk: Callable[[str], Sequence[Mapping[str, str]]] | None, talk: Sequence[Mapping[str, str]],
    hub: _Hub, version: int,
) -> Callable[[], None]:
    runner = asyncio.current_task()

    def admit() -> None:
        if authorize is not None:
            authorize()
        if (runner is None or runner.cancelling() or hub.version(actor.game_id) != version
                or not actor.pilot_pass_is_current(window, previous.option.window if previous else window)
                or table_talk is not None and table_talk(window.seat) != talk):
            raise _PassExpired
        if previous is not None:
            if require_thread is None:
                raise _PassExpired
            try:
                require_thread(actor.game_id, window.seat, previous.thread, previous.used, previous.generation)
            except StoreConflict:
                raise _PassExpired from None

    return admit


async def _is_current(
    actor: GameActor, hub: _Hub, version: int, principal: str, expected: _Decision,
) -> bool:
    if hub.version(actor.game_id) != version:
        return False
    current = await actor.pilot_decision_is_current(
        principal, revision=expected.revision, decision_id=expected.decision_id,
        kind=expected.kind, capability=expected.capability,
    )
    return current and hub.version(actor.game_id) == version


def _remember_definitions(packet: Mapping[str, Any], known: dict[str, Mapping[str, Any]]) -> None:
    for entry in packet.get("defs", ()):
        if isinstance(entry, Mapping) and isinstance(entry.get("cid"), str):
            known[entry["cid"]] = entry


def _release_worker(future: asyncio.Task, slots: tuple[asyncio.Semaphore, ...]) -> None:
    for slot in slots:
        slot.release()
    if not future.cancelled():
        # Consume exceptions even when a shutdown or watchdog abandoned the caller.
        future.exception()


def _thread_is_for_seat(owners: dict[str, str], thread_id: Any, seat: str) -> bool:
    return (isinstance(thread_id, str) and 0 < len(thread_id) <= 128
            and owners.setdefault(thread_id, seat) == seat)


def _start_provider_turn(
    choose, profile: CodexSeatProfile, binding: CodexCallReservation, prompt: str,
    payload: dict[str, Any], decision: _Decision, game_id: str, seat: str,
    previous_frame: _PilotFrame | None, shortcut: bool, claimed_slots: tuple[asyncio.Semaphore, ...],
) -> asyncio.Task:
    thread_id, _, ultrafast, generation = binding
    warm_prompt = previous_frame.warm_prompt(
        payload, thread_id=thread_id, generation=generation, revision=decision.revision, full_prompt=prompt,
    ) if previous_frame is not None and not shortcut else None
    transport = {"warm_prompt": warm_prompt} if warm_prompt is not None else {}
    work = asyncio.create_task(asyncio.to_thread(
        choose, prompt=prompt, schema=_response_schema(), model=profile.model,
        reasoning_effort=profile.reasoning_effort, ultrafast=ultrafast, thread_id=thread_id,
        conversation=(game_id, seat, generation), **transport,
    ))
    work.add_done_callback(lambda finished: _release_worker(finished, claimed_slots))
    return work


async def _pause_current(
    actor: GameActor, hub: _Hub, seat: str, revision: int, decision_id: str | None, cause: str,
) -> bool:
    try:
        reason = f"Codex seat {seat} paused because {cause}."
        result = await actor.pause_codex(
            reason, principal=f"pilot:{seat}", revision=revision, decision_id=decision_id,
        )
    except GameLifecycleConflict:
        return True
    if result.get("changed"):
        hub.notify(actor.game_id)
    return result["status"] != "active"


async def _reserve(
    reserve_call: Callable[[str, str], CodexCallReservation | None],
    release_call: Callable[[str, str, int, int], None] | None,
    game_id: str,
    seat: str,
) -> CodexCallReservation | None:
    pending = asyncio.create_task(asyncio.to_thread(reserve_call, game_id, seat))
    try:
        return await asyncio.shield(pending)
    except asyncio.CancelledError:
        # Let the bounded write finish before the caller can close the store.
        with suppress(Exception):
            reservation = await pending
            if release_call is not None and reservation is not None:
                await asyncio.to_thread(release_call, game_id, seat, reservation[1], reservation[3])
        raise


async def _watch_public_activity(
    actor: GameActor, hub: _Hub, history: deque[Mapping[str, Any]], ready: asyncio.Event,
) -> None:
    try:
        lifecycle = await actor.inspect()
        after = max(0, int(lifecycle.get("events", 0)) - 384)
        while True:
            version = hub.version(actor.game_id)
            for _ in range(4):
                page = await actor.public_events(after=after, limit=128)
                history.extend(event for event in page["events"] if event.get("importance") != "debug")
                after = page["next_after"]
                if not page["has_more"]:
                    break
            ready.set()
            with suppress(TimeoutError):
                await hub.wait(actor.game_id, version, timeout=_QUIET_CHECK_SECONDS)
    except _SERVICE_ERRORS:
        return
    finally:
        ready.set()


async def _failed_attempt_reason(
    failure: Exception, *, game_id: str, seat: str, decision: _Decision,
    retries: _Retries, binding: CodexCallReservation | None,
    forget_thread: Callable[[str, str, str, int, int], None] | None,
) -> str | None:
    if isinstance(failure, _SeatPause):
        return str(failure)
    if isinstance(failure, TimeoutError):
        return "waiting for Codex timed out"
    cause = "Codex did not return a usable choice"
    feedback = failure.feedback if isinstance(failure, _UnusableReply) else None
    thread_local = False
    if isinstance(failure, CodexPilotProviderError):
        _logger.warning(
            "Codex pilot decision failed (seat=%s revision=%s stage=%s kind=%s)",
            seat, decision.revision, failure.stage, failure.kind,
        )
        cause = _PROVIDER_PAUSE_REASONS.get(failure.stage, "Codex could not finish a decision")
        if failure.stage == "response" and failure.kind == "protocol":
            feedback = _RetryFeedback.RESPONSE
        thread_local = failure.renew_thread
    return await _record_failed_attempt(
        retries, cause, game_id=game_id, seat=seat, binding=binding,
        forget_thread=forget_thread, feedback=feedback, thread_local=thread_local,
    )


async def _record_failed_attempt(
    retries: _Retries, cause: str, *, game_id: str, seat: str,
    binding: CodexCallReservation | None,
    forget_thread: Callable[[str, str, str, int, int], None] | None,
    feedback: _RetryFeedback | None, thread_local: bool = False,
) -> str | None:
    reason = retries.failure(cause, feedback)
    if (
        reason is None and retries.replaced_thread is None
        and (thread_local or feedback is not None and retries.unusable_replies >= 2)
        and forget_thread is not None and binding is not None
    ):
        thread_id, used, _, generation = binding
        if thread_id is not None:
            await asyncio.to_thread(forget_thread, game_id, seat, thread_id, used, generation)
            retries.replaced_thread = thread_id
    return reason


async def _submit_current_choice(
    actor: GameActor, hub: _Hub, *, seat: str, decision: _Decision,
    action_id: str, choices: Mapping[str, Any], is_current: Callable[[], Awaitable[bool]],
    binding: CodexCallReservation | None, retries: _Retries,
    forget_thread: Callable[[str, str, str, int, int], None] | None,
    provider_timing: tuple[float, float, float] | None = None,
    pending_pass: _PilotPass | None = None,
    passes: dict[str, _PilotPass] | None = None,
    admission: dict[str, Callable[[], None]] | None = None,
) -> bool:
    if not await is_current():
        return False
    envelope = CommandEnvelope(
        protocol_version=PROTOCOL_VERSION, game_id=actor.game_id, command_id=f"codex-seat-{uuid4().hex}",
        decision_id=decision.decision_id, action_id=action_id, capability=decision.capability,
        expected_view_revision=decision.revision, choices=choices,
    )
    principal = f"pilot:{seat}"
    submitted_at = perf_counter()
    try:
        receipt = await actor.command(principal, envelope, **(admission or {}))
    except _PassExpired:
        return False
    if (pending_pass is not None and passes is not None and receipt.ok and receipt.state_changed
            and not receipt.replayed):
        passes[seat] = pending_pass
        _logger.debug("Codex scoped priority pass accepted (repeated=%s)", binding is None)
    if provider_timing is not None:
        provider_done, recheck_done, thread_store_done = provider_timing
        timing = actor.progress_snapshot(principal)["last_command"] or {}
        action = next((row["action"] for row in decision.actions if row["id"] == action_id), "")
        action_family = action if action in {
            "pass", "cast", "activate", "choose", "land", "attack", "block", "keep", "mulligan", "concede",
        } else "other"
        _logger.debug(
            "Codex submit ok=%s utc_ms=%d revision=%d action=%s recheck_ms=%.1f thread_store_ms=%.1f prepare_ms=%.1f "
            "submit_ms=%.1f actor_queue_ms=%s actor_execution_ms=%s actor_persistence_ms=%s actor_ms=%s",
            receipt.ok, time_ns() // 1_000_000, receipt.state_revision, action_family,
            (recheck_done - provider_done) * 1000, (thread_store_done - recheck_done) * 1000,
            (submitted_at - thread_store_done) * 1000, (perf_counter() - submitted_at) * 1000,
            timing.get("queue_ms"), timing.get("execution_ms"), timing.get("persistence_ms"), timing.get("actor_ms"),
        )
    if (receipt.ok and receipt.state_changed) or not await is_current():
        return False
    feedback = _RetryFeedback.REJECTED if receipt.code in {"invalid_choices", "action_rejected"} else None
    reason = await _record_failed_attempt(
        retries, "the current command was rejected", game_id=actor.game_id, seat=seat,
        binding=binding, forget_thread=forget_thread, feedback=feedback,
    )
    return reason is not None and await _pause_current(
        actor, hub, seat, decision.revision, decision.decision_id, reason,
    )


def _choose_pilot_action(provider, authorize, starting_list, **inputs):
    if authorize is not None:
        authorize()
    if starting_list and inputs["thread_id"] is None:
        deck = starting_list(*inputs["conversation"][:2])
        if deck:
            intro, body = inputs["prompt"].rsplit("\n", 1)
            inputs["prompt"] = intro + "\n" + json.dumps(
                {**json.loads(body), "starting_deck": deck}, ensure_ascii=False, separators=(",", ":"))
    return provider.choose(**inputs)

@dataclass(slots=True)
class _RunnerState:
    game_id: str
    seats: Mapping[str, CodexSeatProfile]
    actor: GameActor
    hub: _Hub
    choose: Callable[..., tuple[dict[str, Any], str]]
    reserve_call: Callable[[str, str], CodexCallReservation | None]
    remember_thread: Callable[[str, str, str, int, int], None]
    require_thread: Callable[[str, str, str, int, int], None] | None
    release_call: Callable[[str, str, int, int], None] | None
    forget_thread: Callable[[str, str, str, int, int], None] | None
    provider_slots: asyncio.Semaphore | None
    game_slot: asyncio.Semaphore | None
    authorize: Callable[[], None] | None
    table_talk: Callable[[str], Sequence[Mapping[str, str]]] | None
    admission: dict[str, Callable[[], None]]
    cursors: dict[str, str]
    definitions: dict[str, dict[str, Mapping[str, Any]]]
    thread_owners: dict[str, str]
    frames: dict[str, _PilotFrame]
    passes: dict[str, _PilotPass]
    unseen: dict[str, deque[Mapping[str, Any]]]
    public_activity: deque[Mapping[str, Any]]
    retries: _Retries


async def _wait_quiet(hub: _Hub, game_id: str, version: int) -> None:
    with suppress(TimeoutError):
        await hub.wait(game_id, version, timeout=_QUIET_CHECK_SECONDS)


async def _select_turn_target(
    state: _RunnerState, lifecycle: Mapping[str, Any], version: int,
) -> tuple[str, _Decision | None] | None:
    pending = lifecycle["pending_principals"]
    seat = next((candidate for candidate in state.cursors if f"pilot:{candidate}" in pending), None)
    loop_watch_seats = state.cursors if lifecycle.get("loop_pending") else (() if seat is None else (seat,))
    shortcut = await _available_shortcut(state.actor, loop_watch_seats)
    if shortcut is not None:
        stage = shortcut["stage"]
        state.passes.clear()
        if stage == "offer" and shortcut["proposer"] in state.cursors and shortcut.get("kind") is None:
            await _open_proven_loop(state.actor, shortcut, state.admission)
            return None
        if stage == "consent" and any(
            opponent not in state.cursors and opponent not in shortcut["responses"]
            for opponent in shortcut["opponents"]
        ):
            # Give connected people the prompt before a model can end
            # the proposal by requesting immediate interaction.
            await _wait_quiet(state.hub, state.game_id, version)
            return None
    shortcut_decision = None
    if shortcut is not None:
        for candidate_seat in state.cursors:
            shortcut_decision = _shortcut_decision(shortcut, candidate_seat)
            if shortcut_decision is not None:
                seat = candidate_seat
                break
    if seat is None or (shortcut is not None and shortcut_decision is None):
        await _wait_quiet(state.hub, state.game_id, version)
        return None
    return seat, shortcut_decision


async def _observe_turn_decision(
    state: _RunnerState, seat: str, version: int, shortcut_decision: _Decision | None,
) -> tuple[str, Any, _Decision, Callable[[], Awaitable[bool]], _PilotPass | None, Any, Sequence[Mapping[str, str]], _PassOption | None] | str | None:
    principal = f"pilot:{seat}"
    known = state.definitions[seat]
    capture = await state.actor.observe(
        principal, full=True, cursor_key=state.cursors[seat], include_lifecycle=True, include_pilot_priority=True,
    )
    life = capture["lifecycle"]
    if life["status"] != "active":
        return "stop"
    packet = capture["packet"]
    previous = state.passes.pop(seat, None)
    if packet.get("principal") == principal:
        _remember_definitions(packet, known)
        state.unseen[seat].extend(packet.get("events", ()))
        packet = {**packet, "events": list(state.unseen[seat])}
    if shortcut_decision is not None:
        decision = shortcut_decision
        is_current: Callable[[], Awaitable[bool]] = partial(_shortcut_current, state.actor, principal, decision)
        if not await is_current():
            return None
    else:
        if state.hub.version(state.game_id) != version or principal not in life["pending_principals"]:
            return None
        try:
            decision = _read_decision(packet, seat)
        except _DecisionUnavailable:
            revision = life["state_revision"]
            state.retries.select((seat, revision, None))
            reason = state.retries.failure("its current decision could not be read safely")
            if reason and await _pause_current(state.actor, state.hub, seat, revision, None, reason):
                return "stop"
            return None
        is_current = partial(_is_current, state.actor, state.hub, version, principal, decision)
    state.retries.select((seat, decision.revision, decision.decision_id))
    window = capture.get("pilot_priority") if not state.retries.failures and shortcut_decision is None else None
    talk = state.table_talk(seat) if state.table_talk is not None else ()
    option = _pass_option(window, packet, decision, known, talk) if state.require_thread is not None else None
    return principal, packet, decision, is_current, previous, window, talk, option


async def _handle_provider_failure(
    state: _RunnerState, exc: Exception, *, seat: str, principal: str, decision: _Decision,
    is_current: Callable[[], Awaitable[bool]], binding: CodexCallReservation | None,
    is_shortcut: bool,
) -> str:
    if not await is_current():
        return "continue"
    if (is_shortcut and isinstance(exc, CodexPilotProviderError)
            and exc.stage == "connect"
            and any(row["action"] == "pass" for row in decision.actions)):
        _logger.info(
            "Codex defaulted to passing the loop after a connection failure (seat=%s revision=%d)",
            seat, decision.revision,
        )
        await _answer_shortcut(state.actor, principal, decision, "pass", {}, state.admission)
        return "continue"
    reason = await _failed_attempt_reason(
        exc, game_id=state.game_id, seat=seat, decision=decision, retries=state.retries,
        binding=binding, forget_thread=state.forget_thread,
    )
    if is_shortcut:
        if reason is not None:
            _logger.info("Codex shortcut ballot unavailable (seat=%s revision=%d kind=%s)",
                         seat, decision.revision, type(exc).__name__)
            await state.actor.fail_loop_ballot(principal, decision.decision_id, **state.admission)
        return "continue"
    if reason and await _pause_current(state.actor, state.hub, seat, decision.revision, decision.decision_id, reason):
        return "stop"
    return "continue"


async def _choose_with_provider(
    state: _RunnerState, *, seat: str, principal: str, packet: Mapping[str, Any],
    decision: _Decision, is_current: Callable[[], Awaitable[bool]], talk: Sequence[Mapping[str, str]],
    option: _PassOption | None, is_shortcut: bool,
) -> tuple[str, dict[str, Any], CodexCallReservation, _PilotPass | None, tuple[float, float, float] | None] | str:
    profile = state.seats[seat]
    binding: CodexCallReservation | None = None
    claimed_slots: list[asyncio.Semaphore] = []
    unstarted_reservation: tuple[int, int] | None = None
    consent: _PilotPass | None = None
    provider_timing: tuple[float, float, float] | None = None
    try:
        prompt, payload = _full_decision_frame(
            seat, packet, decision, profile.instructions, state.definitions[seat],
            tuple(state.public_activity), state.retries.feedback,
            table_talk=talk, priority_pass=option.prompt() if option else None,
        )
        for slot in (state.game_slot, state.provider_slots):
            if slot is not None:
                await asyncio.wait_for(slot.acquire(), timeout=_QUEUE_TIMEOUT)
                claimed_slots.append(slot)
        if claimed_slots and not await is_current():
            return "continue"
        binding = await _reserve(state.reserve_call, state.release_call, state.game_id, seat)
        if binding is None:
            if state.authorize is not None:
                await asyncio.to_thread(state.authorize)
            raise _SeatPause("its current seat reservation was unavailable")
        thread_id, used, ultrafast, generation = binding
        unstarted_reservation = (used, generation)
        if not await is_current():
            return "continue"
        if thread_id is not None and not _thread_is_for_seat(state.thread_owners, thread_id, seat):
            raise _SeatPause("its Codex thread identity could not be verified")
        worker = _start_provider_turn(
            state.choose, profile, binding, prompt, payload, decision, state.game_id, seat,
            state.frames.pop(seat, None), is_shortcut, tuple(claimed_slots),
        )
        unstarted_reservation = None
        claimed_slots.clear()
        answer, returned_thread = await asyncio.wait_for(asyncio.shield(worker), timeout=_CHOOSE_TIMEOUT)
        provider_done = perf_counter() if _logger.isEnabledFor(logging.DEBUG) else None
        if state.authorize is not None:
            await asyncio.to_thread(state.authorize)
        if (returned_thread == state.retries.replaced_thread
                or thread_id is not None and returned_thread != thread_id
                or not _thread_is_for_seat(state.thread_owners, returned_thread, seat)):
            raise _SeatPause("its Codex thread identity could not be verified")
        if not await is_current():
            return "continue"
        recheck_done = perf_counter() if provider_done is not None else None
        await asyncio.to_thread(state.remember_thread, state.game_id, seat, returned_thread, used, generation)
        if provider_done is not None and recheck_done is not None:
            provider_timing = (provider_done, recheck_done, perf_counter())
        binding = (returned_thread, used, ultrafast, generation)
        stops = option.stops if option and "priority_pass" in payload else ()
        action_id, choices = _validate_response(answer, decision, stops=stops)
        state.unseen[seat].clear()
        if option and action_id == "pass" and "pass_until" in choices:
            consent = _PilotPass(option, choices.pop("pass_until"), returned_thread, used, generation)
        if not is_shortcut:
            state.frames[seat] = _PilotFrame(returned_thread, generation, decision.revision, payload)
        return action_id, choices, binding, consent, provider_timing
    except (*_SERVICE_ERRORS, StoreForbidden):
        raise
    except Exception as exc:
        return await _handle_provider_failure(
            state, exc, seat=seat, principal=principal, decision=decision,
            is_current=is_current, binding=binding, is_shortcut=is_shortcut,
        )
    finally:
        if unstarted_reservation is not None and state.release_call is not None:
            with suppress(Exception):
                await asyncio.to_thread(state.release_call, state.game_id, seat, *unstarted_reservation)
        for slot in claimed_slots:
            slot.release()


async def _run_turn(state: _RunnerState) -> bool:
    """Process one loop iteration; return True when the runner should exit."""
    version = state.hub.version(state.game_id)
    lifecycle = await state.actor.inspect()
    if lifecycle["status"] != "active":
        return True
    if state.authorize is not None:
        await asyncio.to_thread(state.authorize)
    target = await _select_turn_target(state, lifecycle, version)
    if target is None:
        return False
    seat, shortcut_decision = target
    observed = await _observe_turn_decision(state, seat, version, shortcut_decision)
    if observed is None:
        return False
    if observed == "stop":
        return True
    principal, packet, decision, is_current, previous, window, talk, option = observed
    action_id, consent = _automatic_choice(
        decision, packet, seat, window, previous, option, state.frames.get(seat),
    )
    choices: dict[str, Any] = {}
    binding: CodexCallReservation | None = None
    provider_timing: tuple[float, float, float] | None = None
    if action_id is None:
        outcome = await _choose_with_provider(
            state, seat=seat, principal=principal, packet=packet, decision=decision,
            is_current=is_current, talk=talk, option=option, is_shortcut=shortcut_decision is not None,
        )
        if outcome == "stop":
            return True
        if outcome == "continue":
            return False
        action_id, choices, binding, consent, provider_timing = outcome
    if shortcut_decision is not None:
        if await is_current():
            await _answer_shortcut(state.actor, principal, decision, action_id, choices, state.admission)
        return False
    submit_admission = state.admission
    if window is not None and (consent is not None or binding is None):
        guard = _pass_admission(
            state.actor, window, previous if binding is None else consent, state.authorize,
            state.require_thread, state.table_talk, talk, state.hub, version,
        )
        submit_admission = {"admit": guard}
    return await _submit_current_choice(
        state.actor, state.hub, seat=seat, decision=decision, action_id=action_id, choices=choices,
        is_current=is_current, binding=binding, retries=state.retries, forget_thread=state.forget_thread,
        provider_timing=provider_timing, admission=submit_admission, pending_pass=consent,
        passes=state.passes,
    )


async def run_codex_seats(
    *,
    game_id: str,
    seats: Mapping[str, CodexSeatProfile],
    actor: GameActor,
    hub: _Hub,
    provider: CodexSeatProvider,
    reserve_call: Callable[[str, str], CodexCallReservation | None],
    remember_thread: Callable[[str, str, str, int, int], None],
    require_thread: Callable[[str, str, str, int, int], None] | None = None,
    release_call: Callable[[str, str, int, int], None] | None = None,
    forget_thread: Callable[[str, str, str, int, int], None] | None = None,
    provider_slots: asyncio.Semaphore | None = None,
    game_slot: asyncio.Semaphore | None = None,
    authorize: Callable[[], None] | None = None,
    table_talk: Callable[[str], Sequence[Mapping[str, str]]] | None = None,
    starting_list: Callable[[str, str], dict | None] | None = None,
) -> None:
    """Run the server-owned task for a game until it finishes or needs a person."""
    if actor.game_id != game_id or any(
        not isinstance(seat, str) or len(seat) != 1 or not "A" <= seat <= "Z" for seat in seats
    ):
        raise ValueError("Codex seat runner requires a fixed game and configured seats.")
    cursors = {seat: f"codex-seat:{uuid4().hex}" for seat in sorted(seats)}
    if not cursors:
        return
    state = _RunnerState(
        game_id=game_id, seats=seats, actor=actor, hub=hub,
        choose=partial(_choose_pilot_action, provider, authorize, starting_list),
        reserve_call=reserve_call, remember_thread=remember_thread, require_thread=require_thread,
        release_call=release_call, forget_thread=forget_thread, provider_slots=provider_slots,
        game_slot=game_slot, authorize=authorize, table_talk=table_talk,
        admission={"admit": authorize} if authorize is not None else {},
        cursors=cursors, definitions={seat: {} for seat in cursors}, thread_owners={},
        frames={}, passes={}, unseen={seat: deque(maxlen=16) for seat in cursors},
        public_activity=deque(maxlen=48), retries=_Retries(),
    )
    watch_ready = asyncio.Event()
    watch = asyncio.create_task(_watch_public_activity(actor, hub, state.public_activity, watch_ready))
    try:
        await watch_ready.wait()
        while True:
            if await _run_turn(state):
                return
    except StoreForbidden:
        with suppress(*_SERVICE_ERRORS, GameLifecycleConflict):
            result = await actor.pause("The host’s Codex seat access was revoked.")
            if result["changed"]:
                hub.notify(game_id)
    except _SERVICE_ERRORS:
        return
    finally:
        watch.cancel()
        await asyncio.gather(watch, return_exceptions=True)
        for cursor in state.cursors.values():
            with suppress(*_SERVICE_ERRORS):
                await actor.drop_projection_cursor(cursor)

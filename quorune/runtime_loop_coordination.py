from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import replace
import logging
import time
from typing import TYPE_CHECKING, Any, Callable, Mapping

from .game_performance import GameWorkTrace
from .loop_compact_preparation import CompactLoopPreparation, planned_interval
from .loop_consent import (
    OfferPasses,
    PassRequest,
    PollPasses,
    ReplacePass,
    ReviewPasses,
    ShortcutPlan,
    VotePasses,
)
from .loop_native_forecast import NativeForecastBoundary, NativeLoopForecast
from .loop_priority_witness import loop_certification_holds
from .loop_shortcut import (
    LoopIntervention,
    _BlinkCycle,
    _BounceCycle,
    _CombatCycle,
    _CounterTokenCycle,
    _DeferredDamageCycle,
    _DrawCycle,
    _ExtraTurnCopyCycle,
    _KnownTopTurnCycle,
    _LifeCycle,
    _LinkedSpellCycle,
    _ManaCycle,
    _MillCycle,
    _Pattern,
    _Proposal,
    _RechargeCycle,
    _TokenCycle,
    _TokenSpellCopyCycle,
    _detached_session,
    _repeated_action_suffix,
)
from .record_checkpoint import approved_shortcut_checkpoint
from .runtime_types import (
    GameActorClosed,
    GameActorUnavailable,
    _ActorMessage,
    _LoopDiscovery,
    _LoopPreparation,
)
from .turn_priority_model import PriorityWindowHolds

if TYPE_CHECKING:
    from .session import CommanderSession

LOG = logging.getLogger(__name__)


class _GameActorLoopMixin:
    """Loop-shortcut, pass-review, forecast, and detached-preparation helpers for GameActor."""

    @property
    def loop_version(self) -> int:
        return self._loop_shortcut.version

    async def local_pass_review(
        self,
        principal: str,
        request: PassRequest,
        *,
        admit: Callable[[], object] | None = None,
    ) -> object:
        """Trusted local pilots only. Tickets are actor-local identities, never wire values."""
        if type(request) not in (
            PollPasses,
            OfferPasses,
            ReviewPasses,
            VotePasses,
            ReplacePass,
        ):
            raise ValueError("Invalid local pass request.")
        if type(request) is ReplacePass:
            request = replace(request, response=deepcopy(request.response))
        return await self._request(
            _ActorMessage(
                kind="loop_shortcut",
                future=asyncio.get_running_loop().create_future(),
                principal=principal,
                pass_request=request,
                admit=admit,
            )
        )

    async def _review_passes(self, message: _ActorMessage):
        session = self.service.session
        principal = message.principal
        request = message.pass_request
        proposal = self._loop_shortcut.proposal
        if proposal is not None and proposal.stage != "finished":
            raise ValueError("Another loop is under review.")
        if type(request) is OfferPasses:
            if type(request.revision) is not int or request.revision != session.state.revision:
                raise ValueError("Stale pass offer.")
            if self._pass_review is not None:
                _, incumbent, holds = self._pass_review
                if holds == self.priority_window_holds and incumbent.current(session):
                    raise ValueError("A pass review is already pending.")
                self._pass_review = None
            plan = ShortcutPlan(session, principal, request.parts)
            if message.loop_response is None:
                ticket = object()
            else:
                from secrets import token_urlsafe
                from .loop_consent import WireReview

                ticket = WireReview(token_urlsafe())
            self._pass_review = ticket, plan, self.priority_window_holds
            return ticket
        if type(request) is PollPasses:
            if self._pass_review is None:
                return None
            ticket, plan, holds = self._pass_review
            if holds != self.priority_window_holds or not plan.current(session):
                self._pass_review = None
                return None
            return plan.prompt(session, principal, ticket)
        if (
            type(request) not in (ReviewPasses, VotePasses, ReplacePass)
            or self._pass_review is None
            or self._pass_review[0] is not request.ticket
        ):
            raise ValueError("Unknown pass review.")
        _, plan, holds = self._pass_review
        if holds != self.priority_window_holds:
            self._pass_review = None
            raise ValueError("Priority holds changed.")
        if type(request) is ReviewPasses:
            return plan.ballot(session, principal)
        if type(request) is VotePasses:
            plan.vote(session, principal, request.understood, stop=request.stop)
            if request.understood is None:
                self._pass_review = None
                return "declined"
            if not plan.complete:
                return "pending"
            if plan.shortened:
                return "replacement"
            plan.commit(session)
        else:
            plan.commit(
                session, principal=principal, response=request.response, holds=holds
            )
        # Once installed, use the same durable failure and recovery policy as repeats.
        message.kind = "execute_loop_shortcut"
        self._pass_review = None
        self._observation_epoch = object()
        self._loop_shortcut.version += 1
        self._loop_forecast = None
        self._last_loop_result = None
        deferred = await self._save_loop_progress(session)
        self._notify_loop_shortcut()
        if deferred:
            self._terminal_review_task = asyncio.create_task(
                self._publish_terminal_review()
            )
        return "committed"

    async def loop_shortcut(
        self,
        principal: str,
        response: Mapping[str, Any] | None = None,
        *,
        intervention: LoopIntervention | None = None,
        admit: Callable[[], object] | None = None,
    ) -> dict[str, Any] | None:
        loop = asyncio.get_running_loop()
        value = await self._request(
            _ActorMessage(
                kind="loop_shortcut",
                future=loop.create_future(),
                principal=principal,
                loop_response=deepcopy(dict(response)) if response is not None else None,
                loop_intervention=intervention,
                admit=admit,
            )
        )
        if not isinstance(value, _LoopDiscovery):
            return value
        await asyncio.shield(value.task)
        return await self._request(
            _ActorMessage(
                kind="loop_shortcut",
                future=loop.create_future(),
                principal=principal,
                loop_discovery=value,
                admit=admit,
            )
        )

    async def cache_loop_forecast(self, forecast: NativeLoopForecast) -> bool:
        """Retain a trusted prepared execution. No transport can call this method."""
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(
                kind="cache_loop_forecast",
                future=loop.create_future(),
                loop_forecast=forecast,
            )
        )

    def _cache_loop_forecast(self, forecast: NativeLoopForecast) -> bool:
        session = self.service.session
        with loop_certification_holds(self._bind_loop_certification_holds()):
            self._loop_shortcut.refresh(session)
        proposal = self._loop_shortcut.proposal
        if (
            proposal is None
            or proposal.stage != "consent"
            or NativeForecastBoundary.capture(session, proposal) != forecast.boundary
        ):
            return False
        self._loop_forecast = forecast
        return True

    async def fail_loop_ballot(
        self,
        principal: str,
        proposal_id: str,
        *,
        admit: Callable[[], object] | None = None,
    ) -> None:
        loop = asyncio.get_running_loop()
        await self._request(
            _ActorMessage(
                kind="loop_shortcut",
                future=loop.create_future(),
                principal=principal,
                reason=proposal_id,
                admit=admit,
            )
        )

    def _notify_loop_shortcut(self) -> None:
        if self._publish_command_change is not None:
            self._publish_command_change(self.game_id)

    async def _execute_loop_shortcut(self, proposal_id: str) -> None:
        loop = asyncio.get_running_loop()
        try:
            await self._request(
                _ActorMessage(
                    kind="execute_loop_shortcut",
                    future=loop.create_future(),
                    reason=proposal_id,
                )
            )
        except (GameActorClosed, GameActorUnavailable):
            return

    def _record_token_playback(
        self, proposal: _Proposal, token_refs: tuple[str, ...]
    ) -> None:
        if isinstance(proposal.pattern, _TokenCycle) and proposal.pattern.outcome is not None:
            per_repeat = len(proposal.pattern.outcome.names)
            expected = per_repeat * proposal.completed_repeats
            if expected and len(token_refs) >= expected:
                self._last_loop_result["token_playback"] = {
                    "per_repeat": per_repeat,
                    "refs": token_refs,
                }
        if isinstance(proposal.pattern, _TokenSpellCopyCycle) and proposal.completed_repeats:
            if len(token_refs) >= proposal.completed_repeats:
                self._last_loop_result["token_playback"] = {
                    "per_repeat": 1,
                    "refs": token_refs,
                }
        if (
            isinstance(proposal.pattern, _CounterTokenCycle)
            and proposal.pattern.outcome is not None
        ):
            count = proposal.completed_repeats
            card = self.service.session.state.cards.get(proposal.pattern.object_id)
            if count and len(token_refs) >= count and card is not None:
                self._last_loop_result["token_playback"] = {
                    "per_repeat": 1,
                    "refs": token_refs,
                }
                self._last_loop_result["counter_playback"] = {
                    "target": card.printed_name,
                    "counter": proposal.pattern.outcome.counter,
                }

    def _record_life_playback(
        self, proposal: _Proposal, starting_life: Mapping[str, int]
    ) -> None:
        pattern = proposal.pattern
        if (
            isinstance(
                pattern, (_LifeCycle, _CombatCycle, _MillCycle, _RechargeCycle)
            )
            and pattern.outcome is not None
        ):
            target = (
                pattern.target
                if isinstance(pattern, _LifeCycle)
                else pattern.outcome.target
            )
            loss = (
                pattern.outcome.damage
                if isinstance(pattern, (_CombatCycle, _RechargeCycle))
                else pattern.outcome.loss
            )
            self._last_loop_result["life_playback"] = [
                {"seat": target, "starting_life": starting_life[target], "delta": -loss},
                {
                    "seat": pattern.proposer,
                    "starting_life": starting_life[pattern.proposer],
                    "delta": pattern.outcome.gain,
                },
            ]
        if isinstance(pattern, _DeferredDamageCycle):
            assert pattern.outcome is not None
            if pattern.outcome.amount:
                self._last_loop_result["life_playback"] = [
                    {
                        "seat": pattern.target,
                        "starting_life": starting_life[pattern.target],
                        "delta": -pattern.outcome.amount,
                    },
                ]
        if isinstance(pattern, _DrawCycle):
            outcome = pattern.outcome
            self._last_loop_result["life_playback"] = [
                {
                    "seat": outcome.target,
                    "starting_life": starting_life[outcome.target],
                    "delta": -outcome.damage,
                },
            ]
        if isinstance(pattern, (_BlinkCycle, _TokenCycle)):
            deltas = (
                {seat: -pattern.ping.amount for seat in pattern.ping.opponents}
                if pattern.ping
                else {}
            )
            if isinstance(pattern, _BlinkCycle) and pattern.opposing_gain:
                gain = pattern.opposing_gain
                deltas[gain.seat] = deltas.get(gain.seat, 0) + gain.amount
            if deltas:
                self._last_loop_result["life_playback"] = [
                    {"seat": seat, "starting_life": starting_life[seat], "delta": delta}
                    for seat, delta in deltas.items()
                    if delta
                ]

    def _remember_loop_result(
        self,
        proposal: _Proposal,
        starting_life: Mapping[str, int] | None = None,
        token_refs: tuple[str, ...] = (),
        *,
        starting_mill_zones: tuple[int, int] | None = None,
        event_start: int = 0,
    ) -> None:
        self._last_loop_result = {
            "id": proposal.id,
            "selected": proposal.repeat_count,
            "completed": proposal.completed_repeats,
            "reason": proposal.reason,
        }
        if starting_life is not None and proposal.completed_repeats and proposal.segments:
            remaining = proposal.completed_repeats
            segments = []
            for part in proposal.segments:
                if not remaining:
                    break
                repeats = min(part.repeats, remaining)
                segments.append(
                    {
                        "seat": part.target,
                        "starting_life": starting_life[part.target],
                        "repeats": repeats,
                    }
                )
                remaining -= repeats
            self._last_loop_result["playback"] = segments
            # Link only a verified, public damage sequence to its physical
            # sources. No private choice, deck or general event inference.
            if isinstance(proposal.pattern, _Pattern):
                cards = self.service.session.state.cards
                source = cards.get(proposal.pattern.ballista)
                feeder = cards.get(proposal.pattern.feeder)
                if all(
                    card is not None
                    and card.zone == "battlefield"
                    and not card.face_down
                    and not card.phased_out
                    for card in (source, feeder)
                ):
                    self._last_loop_result["damage_motion"] = {
                        "source": source.ref,
                        "feeder": feeder.ref,
                    }
        self._record_token_playback(proposal, token_refs)
        if starting_life and proposal.completed_repeats:
            self._record_life_playback(proposal, starting_life)
        if isinstance(proposal.pattern, _KnownTopTurnCycle) and proposal.completed_repeats:
            self._last_loop_result["turn_playback"] = {
                "seat": proposal.pattern.proposer,
                "per_repeat": 1,
                "advances": True,
            }
        if isinstance(proposal.pattern, _ExtraTurnCopyCycle) and proposal.completed_repeats:
            self._last_loop_result["turn_playback"] = {
                "seat": proposal.pattern.outcome.target,
                "per_repeat": 1,
            }
        if (
            isinstance(
                proposal.pattern,
                (_ManaCycle, _BlinkCycle, _LinkedSpellCycle, _BounceCycle),
            )
            and proposal.completed_repeats
        ):
            self._last_loop_result["mana_playback"] = {
                "seat": proposal.pattern.proposer,
                "gain": dict(proposal.pattern.gain),
            }
        if (
            isinstance(proposal.pattern, _MillCycle)
            and starting_mill_zones is not None
            and proposal.completed_repeats
        ):
            outcome = proposal.pattern.outcome
            starting_library, starting_graveyard = starting_mill_zones
            refs = [
                ref
                for event in self.service.session.state.events[event_start:]
                if event.code == "card.mill"
                and event.actor == proposal.pattern.proposer
                and event.details.get("player") == outcome.target
                and "spectator" in event.visibility
                for ref in event.details.get("objects", [])
            ]
            if (
                len(refs) >= proposal.completed_repeats * outcome.count
                and len(set(refs)) == len(refs)
            ):
                self._last_loop_result["mill_playback"] = {
                    "seat": outcome.target,
                    "per_repeat": outcome.count,
                    "starting_library": starting_library,
                    "starting_graveyard": starting_graveyard,
                    "refs": refs,
                }

    @staticmethod
    def _has_stacked_witness(session: CommanderSession) -> bool:
        state = session.state
        seat = state.priority_player
        return bool(
            seat
            and len(state.stack) > 1
            and state.pending_decision is not None
            and state.pending_decision.kind == "priority"
            and _repeated_action_suffix(session.decisions, state, seat, max_actions=12)
        )

    def _capture_loop_witness(self, session: CommanderSession) -> CommanderSession:
        detached = _detached_session(session)
        detached.engine.semantics = deepcopy(session.engine.semantics)
        detached.engine.semantics.path = None
        detached.commands = list(session.commands)
        detached.decisions = list(session.decisions)
        return detached

    async def _profile_detached_loop(
        self, kind, phase, session: CommanderSession, work, *args
    ):
        sampler, record = self._performance_sampler, self._record_performance
        trace = (
            GameWorkTrace(sampler, kind, time.perf_counter())
            if sampler and record
            else None
        )
        turn, revision = session.state.turn_sequence, session.state.revision
        try:
            if trace is None:
                return await asyncio.to_thread(work, session, *args)
            return await asyncio.to_thread(trace.run, phase, work, session, *args)
        finally:
            if trace is not None:
                try:
                    record(self.game_id, turn, revision, trace.payload())
                except Exception:
                    LOG.warning("A diagnostic game work sample could not be recorded")

    def _prepare_loop_interval(
        self, session: CommanderSession, proposal: _Proposal
    ) -> None:
        active = self._loop_preparation
        if active is not None and (
            active.proposal.id == proposal.id or not active.task.done()
        ):
            return
        planned = planned_interval(proposal)
        if planned is None:
            return
        detached = self._capture_loop_witness(session)
        detached.plans = deepcopy(session.plans)
        detached.cursors = dict(session.cursors)
        task = asyncio.create_task(
            self._profile_detached_loop(
                "loop_preparation",
                "Compact prefix proof",
                detached,
                CompactLoopPreparation.prepare,
                planned,
            )
        )
        task.add_done_callback(
            lambda done: done.exception() if not done.cancelled() else None
        )
        self._loop_preparation = _LoopPreparation(planned, task)

    async def _prepared_loop_interval(
        self, proposal: _Proposal
    ) -> CompactLoopPreparation | None:
        active = self._loop_preparation
        if (
            active is None
            or active.proposal.id != proposal.id
            or active.proposal.responses != proposal.responses
            or proposal.interval_voters != set(proposal.opponents)
        ):
            return None
        try:
            pending = asyncio.shield(active.task)
            if self._performance_trace is not None and not active.task.done():
                return await self._performance_trace.wait_for(
                    "Wait for compact prefix", pending
                )
            return await pending
        except Exception as exc:
            LOG.warning("Compact loop preparation failed: %s", type(exc).__name__)
            return None
        finally:
            self._loop_preparation = None

    def _bind_loop_certification_holds(self) -> Mapping[str, PriorityWindowHolds]:
        holds = self.priority_window_holds
        if holds != self._loop_certification_holds:
            self._loop_certification_holds = holds
            self._loop_forecast = None
            shortcut = self._loop_shortcut
            shortcut._checked_revision = None
            if shortcut.proposal is not None and shortcut.proposal.stage != "finished":
                shortcut.proposal = None
                shortcut.version += 1
                self._notify_loop_shortcut()
        return self._loop_certification_holds

    async def _save_loop_progress(self, session: CommanderSession) -> bool:
        with approved_shortcut_checkpoint():
            deferred = await self._persist(defer_terminal_review=session.state.game_over)
        self._refresh_response_windows()
        return deferred

    async def _handle_loop_shortcut(self, message: _ActorMessage) -> object:
        with loop_certification_holds(self._bind_loop_certification_holds()):
            if message.pass_request is not None:
                return await self._review_passes(message)
            data = message.loop_response
            if data is not None and "pass_review" in data:
                from .loop_consent import WireReview, read_pass_review

                ticket = self._pass_review[0] if self._pass_review else None
                request = read_pass_review(data, ticket)
                if isinstance(request, PollPasses) and type(ticket) is not WireReview:
                    return None
                message.pass_request = request
                result = await self._review_passes(message)
                if isinstance(request, PollPasses):
                    if result is None:
                        return None
                    return {
                        "review": result.ticket.key,
                        "prefix": [
                            item if type(item) is str else item.wire()
                            for item in result.prefix
                        ],
                        "replacement": result.replacement,
                    }
                return {"status": "pending" if isinstance(request, OfferPasses) else result}
            if self._pass_review is not None:
                _, plan, holds = self._pass_review
                if holds == self.priority_window_holds and plan.current(
                    self.service.session
                ):
                    if data is not None:
                        raise ValueError("A pass review is already pending.")
                    return None
                self._pass_review = None
            return await self._run_loop_shortcut(message)

    async def _execute_approved_loop_proposal(
        self, session: CommanderSession, proposal_id: str | None
    ) -> None:
        shortcut = self._loop_shortcut
        shortcut.refresh(session)
        proposal = shortcut.proposal
        if proposal is None or proposal.id != proposal_id or proposal.stage != "executing":
            return None
        self._observation_epoch = object()
        starting_revision = session.state.revision
        event_start = len(session.state.events)
        starting_life = {
            part.target: session.state.players[part.target].life
            for part in proposal.segments
        }
        starting_mill_zones = None
        if isinstance(proposal.pattern, (_LifeCycle, _DeferredDamageCycle)):
            starting_life = {
                seat: session.state.players[seat].life
                for seat in (proposal.pattern.proposer, proposal.pattern.target)
            }
        elif (
            isinstance(
                proposal.pattern,
                (_CombatCycle, _MillCycle, _RechargeCycle, _DrawCycle),
            )
            and proposal.pattern.outcome is not None
        ):
            starting_life = {
                seat: session.state.players[seat].life
                for seat in (proposal.pattern.proposer, proposal.pattern.outcome.target)
            }
        if (
            isinstance(proposal.pattern, (_BlinkCycle, _TokenCycle))
            and proposal.pattern.ping is not None
        ):
            starting_life = {
                seat: session.state.players[seat].life
                for seat in proposal.pattern.ping.opponents
            }
        if isinstance(proposal.pattern, _BlinkCycle) and proposal.pattern.opposing_gain:
            seat = proposal.pattern.opposing_gain.seat
            starting_life[seat] = session.state.players[seat].life
        if isinstance(proposal.pattern, _MillCycle):
            zones = session.state.players[proposal.pattern.outcome.target].zones
            starting_mill_zones = len(zones["library"]), len(zones["graveyard"])
        forecast, self._loop_forecast = self._loop_forecast, None
        holds = self.priority_window_holds
        if forecast is None and self._prepared_loop_source is not None:
            try:
                forecast = await asyncio.to_thread(
                    self._run_profiled,
                    "Loop forecast",
                    self._prepared_loop_source.forecast_for,
                    session,
                    proposal,
                    holds,
                )
            except (OSError, ValueError, KeyError):
                LOG.warning(
                    "The local prepared loop failed its exact-match validation."
                )
                proposal.reason = (
                    "The prepared ending could not be verified. No shortcut repeats ran."
                )
                shortcut._finish(session, proposal, 0)
                self._remember_loop_result(proposal)
                self._notify_loop_shortcut()
                return None
        compact_prepared = await self._prepared_loop_interval(proposal)
        await asyncio.to_thread(
            self._run_profiled,
            "Loop execution",
            shortcut.execute_approved,
            session,
            proposal,
            holds,
            prepared=forecast,
            compact_prepared=compact_prepared,
        )
        self._loop_hold_seats.update(proposal.held)
        deferred_review = False
        if session.state.revision != starting_revision:
            deferred_review = await self._save_loop_progress(session)
        token_refs = ()
        if isinstance(
            proposal.pattern, (_TokenCycle, _CounterTokenCycle, _TokenSpellCopyCycle)
        ):
            token_refs = tuple(
                ref
                for event in session.state.events[event_start:]
                if event.code == "token.create"
                and event.actor == proposal.pattern.proposer
                for ref in event.details.get("objects", [])
            )
        self._remember_loop_result(
            proposal,
            starting_life,
            token_refs,
            starting_mill_zones=starting_mill_zones,
            event_start=event_start,
        )
        self._notify_loop_shortcut()
        if deferred_review:
            self._terminal_review_task = asyncio.create_task(
                self._publish_terminal_review()
            )
        return None

    async def _run_loop_shortcut(
        self, message: _ActorMessage
    ) -> dict[str, Any] | _LoopDiscovery | None:
        session = self.service.session
        shortcut = self._loop_shortcut
        if message.kind == "execute_loop_shortcut":
            return await self._execute_approved_loop_proposal(session, message.reason)
        version = shortcut.version
        if message.reason is not None:
            proposal = shortcut.ballot_unavailable(
                session, str(message.principal), message.reason
            )
            if proposal is not None:
                self._loop_forecast = None
                self._loop_hold_seats.update(proposal.held)
                self._remember_loop_result(proposal)
            value = None
        elif (
            message.loop_response is not None
            and set(message.loop_response) == {"release_hold"}
            and message.loop_response["release_hold"] is True
        ):
            principal = str(message.principal)
            seat = principal.removeprefix("pilot:")
            if principal.startswith("pilot:") and seat in self._loop_hold_seats:
                self._loop_hold_seats.remove(seat)
                shortcut.version += 1
            with loop_certification_holds(self._bind_loop_certification_holds()):
                value = await asyncio.to_thread(
                    self._run_profiled,
                    "Loop projection",
                    shortcut.view,
                    session,
                    message.principal,
                )
        elif message.loop_response is not None:
            proposal = await asyncio.to_thread(
                self._run_profiled,
                "Loop analysis",
                shortcut.respond,
                session,
                str(message.principal),
                message.loop_response,
                intervention=message.loop_intervention,
                holds=self._loop_certification_holds,
                exact_ballot=True,
            )
            self._bind_loop_certification_holds()
            if proposal is not shortcut.proposal:
                proposal = None
            if proposal is None:
                self._loop_forecast = None
            elif proposal.stage == "executing":
                asyncio.create_task(self._execute_loop_shortcut(proposal.id))
            elif proposal.stage == "consent":
                self._prepare_loop_interval(session, proposal)
            value = proposal.public() if proposal is not None else None
        else:
            principal = str(message.principal)
            if (
                not principal.startswith("pilot:")
                or principal[6:] not in session.state.active_seats()
            ):
                return None
            if message.loop_discovery is not None:
                discovery = message.loop_discovery
                if discovery.holds == self._loop_certification_holds:
                    shortcut.accept_discovery(
                        session, discovery.boundary, discovery.shortcut
                    )
                if self._loop_discovery is discovery:
                    self._loop_discovery = None
            elif (boundary := shortcut.discovery_boundary(session)) is not None:
                if self._has_stacked_witness(session):
                    discovery = self._loop_discovery
                    if discovery is None or (
                        discovery.task.done()
                        and (
                            discovery.boundary != boundary
                            or discovery.holds != self._loop_certification_holds
                            or discovery.task.exception() is not None
                        )
                    ):
                        probe = shortcut.fork_discovery()
                        detached = self._run_profiled(
                            "Capture loop witness", self._capture_loop_witness, session
                        )
                        task = asyncio.create_task(
                            self._profile_detached_loop(
                                "loop_discovery",
                                "Loop certification",
                                detached,
                                probe.refresh,
                            )
                        )
                        discovery = self._loop_discovery = _LoopDiscovery(
                            boundary, probe, self._loop_certification_holds, task
                        )
                        task.add_done_callback(
                            lambda done: done.exception() if not done.cancelled() else None
                        )
                    if (
                        discovery.boundary == boundary
                        and discovery.holds == self._loop_certification_holds
                    ):
                        if shortcut.version != version:
                            self._notify_loop_shortcut()
                        return discovery
                else:
                    await asyncio.to_thread(
                        self._run_profiled,
                        "Loop projection",
                        shortcut.refresh,
                        session,
                    )
                    self._bind_loop_certification_holds()
            value = (
                shortcut.proposal.public() if shortcut.proposal is not None else None
            )
            if value is not None and self._prepared_loop_source is not None:
                preferred = self._prepared_loop_source.preferred_targets(session, value)
                if preferred:
                    value = {**value, "prepared_targets": list(preferred)}
        if shortcut.version != version:
            self._notify_loop_shortcut()
        return value

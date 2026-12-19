from __future__ import annotations

"""Closed Scry choice preparation and completion."""

from contextlib import contextmanager
from collections.abc import Callable, Mapping
from hashlib import sha256
from dataclasses import dataclass, replace
import re
from typing import Any

from ..compiler.fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from ..replacement.immutable import FrozenMap
from ..team import TeamLedger
from ..util import stable_json, stable_json_bytes
from ..rules.library_scry import ScryArrangement, ScryError, commit_scry_arrangement
from ..semantic_runtime.intents import ScryLibraryIntent
from .context import (
    PRIVATE_CHECKPOINT_VERSION, SemanticChoiceContext, SemanticChoiceQuery,
    require_private_checkpoint, round_answer,
)
from .library_and_hand import looked_library_card, prepare_private_library_partition
from .model import (
    AutoContinue,
    LibraryPartitionChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoiceFrame,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def consult_library_choice(host, error: type[Exception], message: str,
                           callback: Callable[..., Any], *args: Any) -> Any:
    """Run inside the caller's transaction. Never expose private state to the chooser."""
    def digest():
        payload = host.state.to_dict(include_ephemeral=True, copy_journal_context=False)
        return sha256(stable_json_bytes(payload)).digest()

    state = host.state
    setup = getattr(host, "main_action_setup", None)
    before = digest()
    answer = callback(*args)
    try:
        changed = (host.state is not state or getattr(host, "main_action_setup", None) is not setup
                   or digest() != before)
    except Exception:
        raise error(message) from None
    if changed:
        raise error(message)
    return answer


@dataclass(frozen=True, slots=True)
class _LookWindow:
    viewer: str
    owner: str
    refs: tuple[str, ...]
    incarnations: tuple[tuple[str, int], ...] = ()
    names: tuple[str, ...] = ()

    @classmethod
    def from_rows(cls, viewer, owner, cards, *, authoritative=False):
        refs = tuple(card.ref for card in cards)
        if (any(card.owner != owner or card.zone != "library" for card in cards)
                or any(type(ref) is not str or not ref for ref in refs)
                or len(set(refs)) != len(refs)):
            raise SemanticChoiceError("Invalid looked-at library window")
        return cls(
            viewer, owner, refs,
            tuple((c.object_id, c.zone_change_counter) for c in cards) if authoritative else (),
            tuple(c.printed_name for c in cards),
        )

    def project(self, viewer: str) -> tuple[tuple[str, str], ...]:
        if type(viewer) is not str or not viewer or viewer != self.viewer:
            return ()
        return tuple(zip(self.refs, self.names, strict=True))

    def arrange(self, response: Mapping[str, Any]) -> ScryArrangement:
        try:
            return ScryArrangement.from_response(self.refs, response)
        except ScryError as exc:
            raise SemanticChoiceError(str(exc)) from exc


def private_partition_rows(context: SemanticChoiceContext, player: str, refs: tuple[str, ...]):
    """Project the frozen prefix for its designated player before creating any reveal."""
    rows = tuple(looked_library_card(context, ref) for ref in refs)
    window = _LookWindow.from_rows(player, player, rows)
    cards = window.project(context.actor)
    if not cards or tuple(ref for ref, _ in cards) != refs:
        raise SemanticChoiceError("Invalid private library projection")
    return rows


def _choice_incarnations(rows):
    identities = tuple((row.object_id, row.logical_object_id) for row in rows)
    if any(type(value) is not str or not value for pair in identities for value in pair):
        raise SemanticChoiceError("Missing private Scry identity")
    return identities


class _StagedScryHost:
    """Delay observable consequences until every library has moved."""

    def __init__(self, host):
        self.state = host.state
        from ..zone_transitions import ZoneTransitionOwner

        self.partition_owner = ZoneTransitionOwner(host)
        self._resolve_object = host._resolve_object
        self.logs = []
        self.events = []

    def _log(self, *args, **kwargs):
        self.logs.append((args, kwargs))

    def _dispatch_semantic_event(self, event, context):
        self.events.append((event, context))


@dataclass(slots=True, repr=False)
class LibraryPartitionRound:
    """Trusted, resolution-local state. Only project() is viewer-facing."""

    _windows: tuple[_LookWindow, ...]
    _count: int
    _scope: tuple[str, int, str | None]
    _answers: tuple[ScryArrangement, ...] = ()
    _closed: bool = False
    _frame: SemanticChoiceFrame | None = None

    @classmethod
    def begin_instruction(
        cls, host, text: str, frame: SemanticChoiceFrame, *,
        resolved_opponent: str | None = None, checkpoint: dict[str, Any] | None = None,
    ) -> LibraryPartitionRound:
        """Bind a single trusted instruction. This is not a card support classifier."""
        match = re.fullmatch(
            rf"(each player scries|fateseal) ({FIXED_COUNT_PATTERN})\.?",
            " ".join(text.split()) if type(text) is str else "", re.IGNORECASE | re.ASCII,
        )
        if (match is None or not isinstance(frame, SemanticChoiceFrame)
                or frame.schema_version != 2 or frame.locals
                or type(frame.pending_choice_id) is not str or not frame.pending_choice_id):
            raise SemanticChoiceError("Expected a bound fixed library instruction")
        try:
            count = fixed_number(match[2])
        except ValueError as exc:
            raise SemanticChoiceError("Invalid library count") from exc
        if match[1].casefold() == "fateseal":
            result = cls.fateseal(host, frame.controller, resolved_opponent, count)
        else:
            if resolved_opponent is not None:
                raise SemanticChoiceError("Simultaneous Scry has no opponent binding")
            result = cls.scry(host, tuple(host.active_seats), count)
        result._frame = frame
        result._validate(host)
        if checkpoint is not None:
            result.restore(host, checkpoint)
        return result

    def resolve_authenticated(self, host, *, show, request) -> dict[str, Any]:
        """Route each private look and reply through the current controller's pilot."""
        from ..permissions import current_turn_controller

        def principal(seat):
            controller = current_turn_controller(host.state, seat) or seat
            return host.permissions.pilot_principal(controller)

        def decide(seat, payload):
            expected = principal(seat)
            reply = request(expected, seat, payload)
            if (type(reply) is not tuple or len(reply) != 2
                    or type(reply[0]) is not str or reply[0] != expected):
                raise SemanticChoiceError("Invalid private library responder")
            return reply[1]

        return self.resolve(host, show=lambda seat, rows: show(principal(seat), seat, rows),
                     decide=decide)

    def resolve(
        self, host, *,
        show: Callable[[str, tuple[tuple[str, str], ...]], None],
        decide: Callable[[str, dict[str, Any]], Mapping[str, Any]],
    ) -> dict[str, Any]:
        """Trusted callback adapter. Deliver all private looks before asking anyone."""
        if self._frame is None:
            raise SemanticChoiceError("Expected an instruction-bound library round")
        def consult(callback, *args):
            return consult_library_choice(
                host, SemanticChoiceError, "Game changed during private library choice",
                callback, *args,
            )

        staged = replace(self)
        with host.transaction():
            staged._validate(host)
            for window in staged._windows:
                cards = staged.project(host, window.viewer)
                if cards:
                    consult(show, window.viewer, cards)
            while (seat := staged.pending) is not None:
                cards = staged.project(host, seat)
                request = SemanticChoiceRequest(
                    prompt="Order the looked-at cards on top and on the bottom of that library.",
                    choice=LibraryPartitionChoice(
                        field_name="cards", legal_refs=tuple(ref for ref, _ in cards),
                        legacy_destination=None,
                    ),
                    public_context=FrozenMap({
                        "stack": self._frame.stack_object,
                        "objects": [{"id": ref, "name": name} for ref, name in cards],
                    }),
                )
                # Consume even lazy response mappings inside the mutation guard.
                def collect(viewer, payload):
                    response = decide(viewer, payload)
                    if isinstance(response, Mapping):
                        response = {key: response[key] for key in response}
                    cards = round_answer(response, request.choice)
                    staged.choose(host, viewer, {"cards": cards})

                consult(collect, seat, request.payload())
            checkpoint = staged.private_checkpoint(host)
            staged.commit(host)
        self._closed = True
        return checkpoint

    @staticmethod
    def _resolution(host) -> tuple[str, int, str | None]:
        state = host.state
        return state.game_id, state.turn_sequence, state.stack[-1].stack_id if state.stack else None

    @staticmethod
    def _capture(host, viewer, owner, count):
        if type(count) is not int or count < 0:
            raise SemanticChoiceError("Invalid library look count")
        library = host.state.players[owner].zones["library"]
        cards = tuple(host.state.cards[k] for k in reversed(library[-count:])) if count else ()
        return _LookWindow.from_rows(viewer, owner, cards, authoritative=True)

    @classmethod
    def scry(cls, host, players: tuple[str, ...], count: int):
        order = tuple(host.apnap_order())
        if (type(players) is not tuple or not players
                or any(type(seat) is not str for seat in players)
                or len(set(players)) != len(players)
                or not set(players).issubset(order)):
            raise SemanticChoiceError("Invalid simultaneous Scry participants")
        return cls(tuple(cls._capture(host, seat, seat, count)
                         for seat in order if seat in players), count, cls._resolution(host))

    @classmethod
    def fateseal(cls, host, viewer: str, opponent: str, count: int):
        # The resolved opponent comes from the effect, never a response.
        if (type(viewer) is not str or type(opponent) is not str or viewer == opponent
                or not {viewer, opponent}.issubset(host.active_seats)):
            raise SemanticChoiceError("Fateseal requires a current opponent")
        config = host.state.config
        if (type(config.format_name) is not str
                or config.format_name.strip().casefold() not in {
                    "commander", "two_headed_giant", "archenemy", "archenemy_commander",
                }):
            raise SemanticChoiceError("Fateseal requires a supported opponent relation")
        try:
            opposed = TeamLedger.read(host.state).are_opponents(viewer, opponent)
        except ValueError as exc:
            raise SemanticChoiceError("Invalid Fateseal team assignments") from exc
        if not opposed:
            raise SemanticChoiceError("Fateseal requires an opposing player")
        return cls((cls._capture(host, viewer, opponent, count),), count, cls._resolution(host))

    def _validate(self, host):
        if self._closed or not self._windows or self._scope != self._resolution(host):
            raise SemanticChoiceError("Library look is no longer pending")
        if self._frame is not None:
            decision = host.state.pending_decision
            if decision is not None and decision.decision_id != self._frame.pending_choice_id:
                raise SemanticChoiceError("Library decision changed")
            if (not host.state.stack or self._frame.controller not in host.active_seats
                    or host.state.stack[-1].context.get("currently_resolving") is not True
                    or host.state.stack[-1].controller != self._frame.controller):
                raise SemanticChoiceError("Library instruction controller changed")
            host._validate_semantic_frame(self._frame.to_dict(), host.state.stack[-1])
        first = self._windows[0]
        if first.owner == first.viewer:
            players = (tuple(host.active_seats) if self._frame is not None
                       else tuple(w.viewer for w in self._windows))
            fresh = self.scry(host, players, self._count)
        else:
            fresh = self.fateseal(host, first.viewer, first.owner, self._count)
        if fresh._windows != self._windows:
            raise SemanticChoiceError("Library look changed before completion")

    @property
    def pending(self) -> str | None:
        if self._closed:
            return None
        return next((w.viewer for w in self._windows if w.refs
                     and w.viewer not in self._answered), None)

    @property
    def _answered(self) -> tuple[str, ...]:
        return tuple(w.viewer for w in self._windows if w.refs)[:len(self._answers)]

    def project(self, host, viewer: str) -> tuple[tuple[str, str], ...]:
        if self._closed or viewer in self._answered:
            return ()
        window = next((w for w in self._windows if w.viewer == viewer), None)
        if window is None:
            return ()
        self._validate(host)
        return window.project(viewer)

    def choose(self, host, viewer: str, response: Mapping[str, Any]) -> None:
        self._validate(host)
        if (self.pending is None or viewer != self.pending
                or not isinstance(response, Mapping) or set(response) != {"cards"}
                or not isinstance(response["cards"], Mapping)):
            raise SemanticChoiceError("Expected the current viewer's ordered partition")
        window = next(w for w in self._windows if w.viewer == viewer)
        self._answers += (window.arrange(response),)

    def private_checkpoint(self, host) -> dict[str, Any]:
        """Persist only in the sealed resolution state, never in a seat packet."""
        self._validate(host)
        return {
            "_checkpoint_version": PRIVATE_CHECKPOINT_VERSION,
            "count": self._count,
            "scope": list(self._scope),
            **({"frame": self._frame.to_dict()} if self._frame is not None else {}),
            "windows": [
                [w.viewer, w.owner, list(w.refs), [list(pair) for pair in w.incarnations],
                 list(w.names)]
                for w in self._windows
            ],
            "answers": [
                {"top": list(a.top_top_first), "bottom": list(a.bottom_bottom_first)}
                for a in self._answers
            ],
        }

    def restore(self, host, checkpoint: dict[str, Any]) -> None:
        """Replay into a fresh round bound by the original effect, not the save."""
        if type(checkpoint) is dict:
            require_private_checkpoint(checkpoint)
        expected = self.private_checkpoint(host)
        if (self._answers or type(checkpoint) is not dict
                or type(checkpoint.get("count")) is not int
                or type(checkpoint.get("answers")) is not list
                or {**checkpoint, "answers": []} != expected
                or stable_json({**checkpoint, "answers": []}) != stable_json(expected)):
            raise SemanticChoiceError("Library partition checkpoint scope changed")
        if self._frame is not None:
            SemanticChoiceFrame.from_dict(checkpoint["frame"])
        candidate = replace(self)
        for cards in checkpoint["answers"]:
            actor = candidate.pending
            if actor is None:
                raise SemanticChoiceError("Unexpected additional library answer")
            candidate.choose(host, actor, {"cards": cards})
        self._answers = candidate._answers

    def commit(self, host) -> None:
        self._validate(host)
        if self.pending is not None:
            raise SemanticChoiceError("Library partition choices are incomplete")
        answers = iter(self._answers)
        with host.transaction():
            staged = _StagedScryHost(host)
            for w in self._windows:
                if not self._count:
                    continue
                arrangement = next(answers) if w.refs else ScryArrangement((), (), ())
                if w.viewer == w.owner:
                    commit_scry_arrangement(
                        staged, actor=w.viewer, player=w.owner, arrangement=arrangement,
                        requested_count=self._count, reason="Simultaneous Scry",
                    )
                else:
                    ids = dict(zip(w.refs, (key for key, _ in w.incarnations), strict=True))
                    staged.partition_owner.commit_library_partition(
                        w.owner, chooser=w.viewer,
                        top_top_first=[ids[r] for r in arrangement.top_top_first],
                        bottom_bottom_first=[ids[r] for r in arrangement.bottom_bottom_first],
                    )
            for args, kwargs in staged.logs:
                host._log(*args, **kwargs)
            for event, context in staged.events:
                host._dispatch_semantic_event(event, context)
        self._closed = True


@dataclass(frozen=True, slots=True)
class ScryChoiceHandler:
    operation: str = "scry"
    handler_id: str = "choice.library.scry.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 701.22",
        "CR 701.22a",
        "CR 701.22b",
    )
    capability_dependencies: tuple[str, ...] = (
        "library.scry.fixed_controller",
    )
    continuation_fields: tuple[str, ...] = (
        "count",
        "player",
        "_choice_actor",
        "_looked_refs",
        "_looked_incarnations",
        "_stack_label",
    )
    private_data: tuple[str, ...] = ("actor library top",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "objects",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "RevealLibraryCardsIntent",
        "ScryLibraryIntent",
    )
    replay_fixture: str = "semantic-choice-scry-partition"
    test_modules: tuple[str, ...] = ("tests.test_scry_rules",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        if set(effect) != {"op", "player", "count"} or effect["op"] != self.operation:
            raise SemanticChoiceError("Scry effects have a closed field set")
        source = context.query.resolution_source
        if (effect["player"] != context.actor or context.actor not in context.query.active_seats
                or source is None or source.stack_ref != context.stack_ref):
            raise SemanticChoiceError("Scry requires its current viewer and resolving stack")
        count = effect["count"]
        if type(count) is not int or count < 0:
            raise SemanticChoiceError(
                "Scry count must be an exact nonnegative integer"
            )
        refs = context.query.library_refs(context.actor, top_first=True)[:count]
        if count == 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(
                    reason="Scry 0 creates no Scry event"
                ),
            )
        if not refs:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="Positive Scry completes with an empty library"),
                preparation_intents=(ScryLibraryIntent(
                    actor=context.actor, player=context.actor,
                    arrangement=ScryArrangement((), (), ()),
                    requested_count=count, reason=context.stack_label,
                ),),
            )
        rows = private_partition_rows(context, effect["player"], refs)
        continuation = FrozenMap({
            **dict(effect),
            "_choice_actor": context.actor,
            "_looked_refs": refs,
            "_looked_incarnations": _choice_incarnations(rows),
            "_stack_label": context.stack_label,
        })
        return prepare_private_library_partition(
            context,
            operation=self.operation,
            prompt="Order the looked-at cards on top and on the bottom of your library.",
            choice=LibraryPartitionChoice(
                field_name="cards",
                legal_refs=refs,
                visibility="actor_private",
            ),
            rows=rows,
            continuation=continuation,
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        expected = continuation.effect.get("_looked_refs")
        actor = continuation.effect.get("_choice_actor")
        source = query.resolution_source
        if (set(continuation.effect) != {"op", *self.continuation_fields}
                or continuation.effect["op"] != self.operation
                or source is None or source.stack_ref != continuation.stack_ref
                or type(actor) is not str or actor != continuation.effect.get("player")
                or actor not in query.active_seats or type(expected) is not tuple
                or continuation.stack_ref != continuation.semantic_frame.stack_object):
            raise SemanticChoiceError("Scry viewer or stack binding changed")
        count = continuation.effect["count"]
        if (type(count) is not int or count <= 0 or not expected
                or query.library_refs(actor, top_first=True)[:count] != expected):
            raise SemanticChoiceError("The looked-at library top changed before Scry completed")
        rows = tuple(query.object(ref, zones=("library",)) for ref in expected)
        if any(row is None for row in rows):
            raise SemanticChoiceError("Scry inspection is no longer available")
        window = _LookWindow.from_rows(actor, actor, rows)
        if (_choice_incarnations(rows) != continuation.effect["_looked_incarnations"]
                or window.refs != expected):
            raise SemanticChoiceError("Scry actor query changed the inspected references")
        arrangement = window.arrange(response)
        return SemanticChoiceCompletion(
            intents=(
                ScryLibraryIntent(
                    actor=actor,
                    player=actor,
                    arrangement=arrangement,
                    requested_count=continuation.effect["count"],
                    reason=str(continuation.effect["_stack_label"]),
                ),
            )
        )


SCRY_CHOICE_HANDLERS = (ScryChoiceHandler(),)


__all__ = ["LibraryPartitionRound", "SCRY_CHOICE_HANDLERS", "ScryChoiceHandler"]


@contextmanager
def private_library_window(session):
    """Share the session packet, save and command barrier with clash."""
    session._require_live_parent()
    session._clash_active = True
    try:
        with session.engine.transaction():
            yield session.engine
    finally:
        session.projector.state = session.engine.state
        session._clash_active = False


def resolve_private_library(session, instruction, frame, *, resolved_opponent,
                            show, request, replay, finish):
    """Only the trusted resolution driver may retain the returned private receipt."""
    from ..record_checkpoint import authoritative_state_hash

    if (not callable(finish) or (replay is None and (not callable(show) or not callable(request)))
            or (replay is not None and (show is not None or request is not None))):
        raise SemanticChoiceError("Expected live private choices or one sealed replay")
    with private_library_window(session) as host:
        before = authoritative_state_hash(host.state)
        if replay is not None:
            if (type(replay) is not dict or set(replay) != {"before", "round", "after"}
                    or replay["before"] != before or type(replay["round"]) is not dict):
                raise SemanticChoiceError("Stale private library replay")
        current = LibraryPartitionRound.begin_instruction(
            host, instruction, frame, resolved_opponent=resolved_opponent,
            checkpoint=None if replay is None else replay["round"],
        )
        if replay is None:
            saved = current.resolve_authenticated(host, show=show, request=request)
        else:
            saved = current.private_checkpoint(host)
            current.commit(host)
        finish()
        receipt = {"before": before, "round": saved, "after": authoritative_state_hash(host.state)}
        if replay is not None and stable_json(receipt) != stable_json(replay):
            raise SemanticChoiceError("Private library replay diverged")
        return receipt

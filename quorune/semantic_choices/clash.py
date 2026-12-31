"""Synchronous clash resolution for an engine and its trusted decision adapter."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field, replace
from typing import Protocol

from ..compiler.clash import compile_clash
from ..errors import GameRuleError
from ..record_checkpoint import authoritative_state_hash
from ..replacement.immutable import immutable_fingerprint
from ..rules.clash import ClashInstruction, ClashOutcome, ClashReveal, ClashRound, clash_opponents
from .scry import consult_library_choice


class ClashTeams(Protocol):
    def members(self, seat: str) -> tuple[str, ...]: ...


@dataclass(frozen=True, slots=True)
class ClashPrompt:
    player: str
    revealed: tuple[ClashReveal, ...]
    earlier_choices: tuple[tuple[str, bool], ...]


SUSPEND_CLASH = object()


@dataclass(frozen=True, slots=True)
class PendingClash:
    prompt: ClashPrompt
    private_state: dict = field(repr=False)


def _choose(host, actor, opponents, choose_opponent, teams):
    # A narrower scope may remove a seat, never grant opposition.
    eligible = clash_opponents(host, actor)
    if opponents is None:
        candidates = eligible
    elif isinstance(opponents, (str, bytes)) or not isinstance(opponents, Iterable):
        raise GameRuleError("Expected an opponent collection")
    else:
        candidates = consult_library_choice(
            host, GameRuleError, "Game changed during clash scoping", tuple, opponents,
        )
    order = host.apnap_order()
    if (not candidates or any(type(s) is not str or s == actor or s not in order
                              for s in candidates)
            or len(set(candidates)) != len(candidates) or choose_opponent is None):
        raise GameRuleError("Clash requires eligible opponents and a chooser")
    allies = consult_library_choice(
        host, GameRuleError, "Game changed during clash scoping",
        lambda: tuple(teams.members(actor)),
    ) if teams is not None else (actor,)
    if actor not in allies:
        raise GameRuleError("Invalid clash team membership")
    options = tuple(s for s in eligible if s in candidates and s not in allies)
    if not options:
        raise GameRuleError("No eligible clash opponent")
    chosen = consult_library_choice(
        host, GameRuleError, "Game changed during clash opponent selection",
        choose_opponent, actor, options,
    )
    if type(chosen) is not str or chosen not in options:
        raise GameRuleError("Choose exactly one opponent for clash")
    if eligible != clash_opponents(host, actor):
        raise GameRuleError("Clash opposition changed during selection")
    return chosen


def _reveal_details(round_state):
    return {"players": list(round_state.participants),
            "cards": [asdict(row) for row in round_state.revealed]}


def _result_details(result):
    return {"players": list(result.participants), "winner": result.winner,
            "replay": result.record(),
            "bottom": [seat for seat, bottom in result.placements if bottom]}


def validate_clash_events(events):
    """Verify paired public records, without inferring a command from an event."""
    reveal = None
    for event in events:
        if event.code == "clash.reveal":
            if reveal is not None:
                raise GameRuleError("Unfinished clash reveal")
            reveal = event
        elif event.code == "clash.result":
            details = event.to_dict()["details"]
            if type(details) is not dict:
                raise GameRuleError("Malformed clash event")
            result = ClashOutcome.restore(details.get("replay"))
            if (event.actor != result.actor or details != _result_details(result)
                    or bool(result.revealed) != (reveal is not None)
                    or reveal is not None and (
                        reveal.actor != result.actor or reveal.event_id + 1 != event.event_id
                        or immutable_fingerprint(reveal.to_dict()["details"])
                        != immutable_fingerprint(_reveal_details(result)))):
                raise GameRuleError("Inconsistent clash event pair")
            reveal = None
        elif reveal is not None:
            raise GameRuleError("Interrupted clash reveal")
    if reveal is not None:
        raise GameRuleError("Unfinished clash reveal")


def resolve_clash(
    host,
    instruction: ClashInstruction | str,
    actor: str,
    *,
    defending_player: str | None = None,
    opponents: Iterable[str] | None = None,
    teams: ClashTeams | None = None,
    choose_opponent: Callable[[str, tuple[str, ...]], str] | None = None,
    choose_bottom: Callable[[ClashPrompt], object] | None = None,
    pending: dict | None = None,
    replay: ClashOutcome | dict | None = None,
) -> ClashOutcome | PendingClash:
    """Resume only from authenticated private host state after the reveal event.

    The digest detects accidental edits. Host persistence must prevent reuse.
    """
    if type(instruction) is str:
        instruction = compile_clash(instruction)
    if instruction is ClashInstruction.WITH_DEFENDER:
        if any(v is not None for v in (opponents, choose_opponent, teams)):
            raise GameRuleError("A declared defender cannot be selected")
    elif defending_player is not None:
        raise GameRuleError("Unexpected defending player")
    if pending is not None:
        if (type(pending) is not dict or replay is not None or choose_opponent is not None
                or pending.get("actor") != actor or type(pending.get("participants")) is not list):
            raise GameRuleError("Invalid clash resumption")
        digest = pending.get("_digest")
        pending = {k: v for k, v in pending.items() if k != "_digest"}
        if digest != immutable_fingerprint(pending):
            raise GameRuleError("Pending clash changed")
        if pending.pop("_state", None) != authoritative_state_hash(host.state):
            raise GameRuleError("Clash resolution state changed")
        reveal_id = pending.pop("_reveal_id", None)
        events = host.state.events
        if (type(reveal_id) is not int or not events or events[-1].event_id != reveal_id
                or events[-1].code != "clash.reveal" or events[-1].actor != actor):
            raise GameRuleError("Missing or consumed clash reveal")
        if instruction is ClashInstruction.WITH_OPPONENT:
            rivals = [s for s in pending["participants"] if s != actor]
            if len(rivals) != 1:
                raise GameRuleError("Expected one saved clash rival")
            choose_opponent = lambda _actor, _options: rivals[0]
    if type(replay) is dict:
        replay = ClashOutcome.restore(replay)
    if replay is None:
        if not callable(choose_bottom):
            raise GameRuleError("Clash requires a placement chooser")
    elif choose_bottom is not None or choose_opponent is not None:
        raise GameRuleError("Clash replay cannot mix live and recorded decisions")
    elif type(replay) is not ClashOutcome:
        raise GameRuleError("Malformed clash replay")
    else:
        replay.validate()
    with host.transaction():
        host._require_seat(actor, in_game=True)
        if instruction is ClashInstruction.WITH_OPPONENT:
            if replay is not None:
                others = tuple(s for s in replay.participants if s != actor)
                if len(others) != 1:
                    raise GameRuleError("Clash replay requires one opponent")

                def choose_opponent(_actor, _options):
                    return others[0]
            opponent = _choose(host, actor, opponents, choose_opponent, teams)
            current = ClashRound.begin(host, actor, opponent)
        elif instruction is ClashInstruction.WITH_DEFENDER:
            current = ClashRound.with_defender(host, actor, defending_player)
        elif instruction is ClashInstruction.SOLO:
            current = ClashRound.begin(host, actor)
        else:
            raise GameRuleError("Unknown clash instruction")

        if replay is not None:
            if (actor != replay.actor or replay.participants != current.participants
                    or replay.revealed != current.revealed
                    or len(replay.placements) != len(current.revealed)):
                raise GameRuleError("Clash replay differs from current round")
        if pending is not None:
            current = current.resume(pending)
            if immutable_fingerprint(events[-1].to_dict()["details"]) != immutable_fingerprint(
                    _reveal_details(current)):
                raise GameRuleError("Clash reveal differs from pending round")
        elif current.revealed:
            _log_reveal(host, current)
        while current.chooser is not None:
            # Keep the authoritative reveal independent of the callback's prompt.
            prompt = ClashPrompt(current.chooser, tuple(replace(row) for row in current.revealed),
                                 current.placements)
            if replay is None:
                answer = consult_library_choice(
                    host, GameRuleError, "Game changed during clash placement",
                    choose_bottom, prompt,
                )
            else:
                player, answer = replay.placements[len(current.placements)]
                if player != prompt.player:
                    raise GameRuleError("Clash replay decisions out of APNAP order")
            if prompt != ClashPrompt(current.chooser, current.revealed, current.placements):
                raise GameRuleError("Clash prompt changed during placement")
            current.require_current(host)
            if answer is SUSPEND_CLASH:
                saved = current.checkpoint()
                saved["_reveal_id"] = host.state.events[-1].event_id
                saved["_state"] = authoritative_state_hash(host.state)
                saved["_digest"] = immutable_fingerprint(saved)
                return PendingClash(prompt, saved)
            current = current.decide(prompt.player, answer)

        return _finish_clash(host, current)


def _log_reveal(host, current):
    summary = ", ".join(
        f"{row.player} revealed {row.name} ({row.mana_value:g})"
        for row in current.revealed
    )
    host._log(
        current.actor, "clash.reveal", summary + ".",
        _reveal_details(current),
        changed_players=current.participants,
    )


def commit_clash(host, current: ClashRound) -> ClashOutcome:
    """Commit the authenticated APNAP choices and their paired public records."""
    with host.transaction():
        if current.revealed:
            _log_reveal(host, current)
        return _finish_clash(host, current)


def _finish_clash(host, current):
    from ..rules.event_subscriptions import publish_clash_win

    result = current.commit(host)
    winner = result.winner
    outcome = f"{winner} won the clash." if winner else "No player won the clash."
    movements = [
        f"{seat} put their card on the {'bottom' if bottom else 'top'}."
        for seat, bottom in result.placements
    ]
    host._log(
        current.actor, "clash.result", " ".join([*movements, outcome]),
        _result_details(result),
        changed_players=result.participants,
        changed_objects=[identity.object_id for _, identity in current.tops],
    )
    publish_clash_win(host, result)
    return result


def resolve_private_clash(session, instruction, actor, *, request, finish, replay):
    import copy

    from ..permissions import current_turn_controller
    from .scry import private_library_window

    session._require_live_parent()
    if not callable(finish) or (replay is None and not callable(request)) or (
            replay is not None and request is not None):
        raise GameRuleError("Invalid private clash adapter")

    def ask(seat, prompt):
        controller = current_turn_controller(session.state, seat) or seat
        principal = session.engine.permissions.pilot_principal(controller)
        response = consult_library_choice(
            session.engine, GameRuleError, "Invalid private clash response",
            request, principal, copy.deepcopy(prompt),
        )
        if (type(response) is not tuple or len(response) != 2
                or type(response[0]) is not str or response[0] != principal):
            raise GameRuleError("Invalid private clash response")
        return response[1]

    with private_library_window(session):
        if replay is not None:
            result = resolve_clash(session.engine, instruction, actor, replay=replay)
        else:
            result = resolve_clash(
                session.engine, instruction, actor, choose_opponent=ask,
                choose_bottom=lambda _: SUSPEND_CLASH,
            )
            while isinstance(result, PendingClash):
                prompt = result.prompt
                bottom = ask(prompt.player, prompt)
                if type(bottom) is not bool:
                    raise GameRuleError("Expected a clash placement")
                # Consume exactly one answer. The next APNAP player gets
                # a fresh request and never receives the checkpoint.
                def consume(current):
                    return bottom if current == prompt else SUSPEND_CLASH

                result = resolve_clash(
                    session.engine, instruction, actor, pending=result.private_state,
                    choose_bottom=consume,
                )
        finish(result)
        return result

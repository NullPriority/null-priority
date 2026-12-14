"""The fixed opponent answers only its own offered practice decisions."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine, Mapping
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import uuid4

from quorune.combat_constraints import captured_allows_empty_declaration
from quorune.protocol import PROTOCOL_VERSION
from quorune.runtime import GameActor, GameActorClosed, GameActorUnavailable, GameManager
from quorune.service import CommandEnvelope

from .lesson_opponent import academy_action
from .practice import PracticeScript, hold_practice_decision, practice_script_for_game
from .store import ServerStore


_ACTIONS = {
    "mulligan.declare": "keep",
    "priority": "pass",
    "combat.attackers": "attack",
    "combat.blockers": "block",
    "cleanup.discard": "discard",
}
_POLL_SECONDS = 15


class _Hub(Protocol):
    def version(self, game_id: str) -> int: ...
    def notify(self, game_id: str) -> None: ...
    async def wait(self, game_id: str, after: int, timeout: float = _POLL_SECONDS) -> int: ...


class _Runtime(Protocol):
    store: ServerStore
    manager: GameManager
    hub: _Hub

    def spawn(self, coroutine: Coroutine[Any, Any, None], *, name: str) -> None: ...


@dataclass(frozen=True, slots=True)
class _Boundary:
    revision: int
    decision_id: str
    capability: str


def _boundary(packet: Mapping[str, Any], seat: str) -> _Boundary | None:
    decision = packet.get("decision")
    revision = packet.get("view_revision")
    if (
        packet.get("principal") != f"pilot:{seat}" or type(revision) is not int or revision < 0
        or not isinstance(decision, Mapping) or decision.get("actor") != seat
    ):
        return None
    decision_id, capability = decision.get("id"), decision.get("cap")
    if not isinstance(decision_id, str) or not decision_id or not isinstance(capability, str) or not capability:
        return None
    return _Boundary(revision, decision_id, capability)


def _script_choices(kind: str, context: Mapping[str, Any]) -> dict[str, Any] | None:
    if kind in {"mulligan.declare", "priority"}:
        return {}
    if kind in {"combat.attackers", "combat.blockers"}:
        if not captured_allows_empty_declaration(context.get("declaration_constraints")):
            return None
        return {"attackers" if kind == "combat.attackers" else "blocks": {}}
    if kind == "cleanup.discard":
        count, hand = context.get("count"), context.get("hand")
        if type(count) is not int or count < 1 or not isinstance(hand, list) or count > len(hand):
            return None
        refs = [entry.get("id") for entry in hand if isinstance(entry, Mapping)]
        if len(refs) != len(hand) or any(not isinstance(ref, str) or not ref for ref in refs):
            return None
        if len(set(refs)) != len(hand):
            return None
        return {"cards": refs[:count]}
    return None


def _script_action(packet: Mapping[str, Any]) -> tuple[str, dict[str, Any]] | None:
    decision = packet["decision"]
    kind, context = decision.get("kind"), decision.get("ctx")
    actions, allowed = decision.get("legal_actions"), decision.get("allow")
    if not isinstance(kind, str) or not isinstance(context, Mapping) or not isinstance(actions, list) or not isinstance(allowed, list):
        return None
    action = _ACTIONS.get(kind)
    if action is None or action not in allowed:
        return None
    offers = [entry for entry in actions if isinstance(entry, Mapping) and entry.get("action") == action]
    if len(offers) != 1 or offers[0].get("id") != action:
        return None
    choices = _script_choices(kind, context)
    return None if choices is None else (action, choices)


def _lesson_action(packet: Mapping[str, Any]) -> tuple[str, dict[str, Any]] | None:
    """Keep and pass as usual. Play at most the land and simple creature the engine offers."""
    decision = packet["decision"]
    normal = _script_action(packet)
    if normal is None:
        return None
    if decision["kind"] == "combat.blockers" and decision.get("actor") == "B":
        domains = (decision["ctx"].get("declaration_constraints") or {}).get("domains") or {}
        players = packet.get("state", {}).get("players", {})
        # Use the public battlefield and only the pairs offered to this seat.
        leader = next((c["id"] for c in players.get("A", {}).get("bf", ())
                       if c.get("n") == "Goreclaw, Terror of Qal Sisma"), None)
        guard = next((c["id"] for c in players.get("B", {}).get("bf", ())
                      if c.get("n") == "Hulking Bugbear"), None)
        if guard and leader and leader in domains.get(guard, ()):
            return "block", {"blocks": {guard: leader}}
    if decision["kind"] == "combat.attackers":
        context = decision["ctx"]
        constraints = context.get("declaration_constraints")
        if (not isinstance(constraints, Mapping) or constraints.get("restrictions")
                or constraints.get("requirements") or constraints.get("costed_options")
                or context.get("declaration_costs")):
            return normal
        domains = constraints.get("domains")
        if not isinstance(domains, Mapping):
            return normal
        for card, defenders in domains.items():
            if isinstance(card, str) and isinstance(defenders, list):
                order = {"B": "ADC", "C": "BAD", "D": "CBA"}.get(decision["actor"], "")
                for opponent in order:
                    if opponent in defenders and opponent in context.get("defenders", []):
                        return "attack", {"attackers": {card: opponent}}
        return normal
    if decision["kind"] != "priority":
        return normal
    for action in ("play_land", "cast"):
        for entry in decision["legal_actions"]:
            if (not isinstance(entry, Mapping) or entry.get("action") != action
                    or action not in decision["allow"] or entry.get("from") != "hand"
                    or not isinstance(entry.get("id"), str)):
                continue
            if action == "cast" and decision.get("actor") == "B":
                state = packet.get("state", {})
                hand = state.get("players", {}).get("B", {}).get("hand", ())
                name = next((c.get("n") for c in hand if c.get("id") == entry.get("card")), None)
                if name in {"Goblin Piker", "Hulking Bugbear"} and state.get("turn", {}).get("phase") != "postcombat_main":
                    continue
            form = entry.get("form")
            if not form:
                return entry["id"], {}
            if not isinstance(form, Mapping) or form.get("v") != 1 or form.get("fields") != []:
                continue
            variant = form.get("variants")
            if not variant:
                return entry["id"], {}
            if (isinstance(variant, Mapping) and variant.get("default") == "normal"
                    and variant.get("required") is False and variant.get("field") == "cost_option"
                    and any(isinstance(item, Mapping) and item.get("value") == "normal" and item.get("fields") == []
                            for item in variant.get("options", []))):
                return entry["id"], {}
    return normal


def _matches_lifecycle(life: Mapping[str, Any], boundary: _Boundary, principal: str) -> bool:
    return (
        life.get("status") == "active" and life.get("state_revision") == boundary.revision
        and principal in life.get("pending_principals", ())
    )


async def _wait(hub: _Hub, game_id: str, version: int) -> None:
    with suppress(TimeoutError):
        await hub.wait(game_id, version, timeout=_POLL_SECONDS)


async def _run_pending(
    *, actor: GameActor, hub: _Hub, seat: str, cursor: str,
    still_bound: Callable[[], bool], hold: Callable[[int, str], bool], lesson: bool = False,
    topic: str | None = None,
) -> None:
    game_id, principal = actor.game_id, f"pilot:{seat}"
    blocked: _Boundary | None = None
    while True:
        version = hub.version(game_id)
        life = await actor.inspect()
        if life["status"] in {"complete", "aborted"}:
            return
        if life["status"] != "active" or principal not in life["pending_principals"]:
            blocked = None
            await _wait(hub, game_id, version)
            continue
        # A lesson script reads the current phase and visible card identities.
        # Deltas omit unchanged permanents and cannot drive those decisions.
        capture = await actor.observe(principal, cursor_key=cursor, include_lifecycle=True,
                                      **({"full": True} if lesson or topic else {}))
        packet = capture["packet"]
        current = _boundary(packet, seat)
        if current is None or current == blocked or not _matches_lifecycle(capture["lifecycle"], current, principal):
            await _wait(hub, game_id, version)
            continue
        if not await asyncio.to_thread(still_bound):
            return
        if hub.version(game_id) != version:
            continue
        action = _lesson_action(packet) if lesson else _script_action(packet)
        if topic:
            action = academy_action(topic, packet, action)
        if action is None:
            blocked = current
            if await asyncio.to_thread(hold, current.revision, current.decision_id):
                hub.notify(game_id)
            continue
        action_id, choices = action
        receipt = await actor.command(principal, CommandEnvelope(
            protocol_version=PROTOCOL_VERSION, game_id=game_id, command_id=f"practice-seat-{uuid4().hex}",
            decision_id=current.decision_id, action_id=action_id, capability=current.capability,
            expected_view_revision=current.revision, choices=choices,
        ))
        if (not receipt.ok or not receipt.state_changed) and receipt.state_revision == current.revision and hub.version(game_id) == version:
            blocked = current
            if await asyncio.to_thread(hold, current.revision, current.decision_id):
                hub.notify(game_id)
        # Each accepted decision yields through the serialized actor. The script
        # has no total action budget and waits whenever the owner has priority.


async def run_practice_seat(
    *, actor: GameActor, hub: _Hub, binding: PracticeScript,
    still_bound: Callable[[], bool], hold: Callable[[int, str], bool],
) -> None:
    if actor.game_id != binding.game_id or binding.seat not in (("B", "C", "D") if binding.lesson else ("B",)):
        raise ValueError("Practice requires its original game and scripted seat B.")
    cursor = f"practice-seat:{uuid4().hex}"
    try:
        await _run_pending(actor=actor, hub=hub, seat=binding.seat, cursor=cursor, still_bound=still_bound, hold=hold, lesson=binding.lesson, topic=binding.topic)
    except (GameActorClosed, GameActorUnavailable):
        return
    finally:
        with suppress(GameActorClosed, GameActorUnavailable):
            await actor.drop_projection_cursor(cursor)


async def attach_practice_runner(runtime: _Runtime, actor: GameActor) -> None:
    first = await asyncio.to_thread(practice_script_for_game, runtime.store, actor.game_id)
    if first is None:
        return
    _attach(runtime, actor, first)
    if first.lesson:
        for seat in ("C", "D"):
            other = await asyncio.to_thread(practice_script_for_game, runtime.store, actor.game_id, seat)
            if other is not None:
                _attach(runtime, actor, other)


def _attach(runtime: _Runtime, actor: GameActor, binding: PracticeScript) -> None:

    def still_bound() -> bool:
        try:
            return runtime.manager.get(actor.game_id) is actor and practice_script_for_game(runtime.store, actor.game_id, binding.seat) == binding
        except KeyError:
            return False

    runtime.spawn(run_practice_seat(
        actor=actor, hub=runtime.hub, binding=binding,
        still_bound=still_bound,
        hold=lambda revision, decision: hold_practice_decision(runtime.store, binding, revision, decision),
    ), name=f"practice-seat-{actor.game_id}-{binding.seat}")

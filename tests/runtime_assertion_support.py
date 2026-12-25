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

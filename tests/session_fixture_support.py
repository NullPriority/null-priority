"""Shared test session stack-resolution, card-seeding, and pinned-DB fixture helpers."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from typing import TYPE_CHECKING, Any, Callable, Sequence

from quorune.model import CardInstance, GameState

if TYPE_CHECKING:
    from quorune.carddb import CardDatabase, CardRecord
    from quorune.deck import DeckDefinition
    from quorune.engine import CommanderEngine
    from quorune.semantics import SemanticRegistry
    from quorune.session import CommanderSession


_RECOVERY_FIXTURE_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "functional02-recovery-cards.json"
)
_RECOVERY_TMPDIR = None
_RECOVERY_DB_PATH: Path | None = None
_RECOVERY_DB_CACHE_BY_KEY: dict[tuple[Path, str], tuple[Any, Path, CardDatabase | None]] = {}


def add_state_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    if zone in state.players[owner].zones:
        state.players[owner].zones[zone].append(object_id)
    return card


_PRIVATE_OWNER_ZONES = frozenset({"library", "hand", "graveyard", "exile"})
_GY_HAND_LIB_ZONES = frozenset({"graveyard", "hand", "library"})
_KNOWN_PLAYER_ZONES = frozenset({"battlefield", "graveyard", "hand", "library", "exile"})


def place_card_instance(
    target: Any,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    marked_damage: int = 0,
    annotations: dict[str, Any] | None = None,
    counters: dict[str, int] | None = None,
    tapped: bool = False,
    phased_out: bool = False,
    is_token: bool = False,
    is_commander: bool = False,
    face_down: bool = False,
    attacking: bool = False,
    active_face: str | None = None,
    initial_identity: Any = None,
    zone_change_counter: int | None = None,
    zone_timestamp: int | None = None,
    entered_turn: int | None = None,
    known_to: Sequence[str] | None = None,
    revealed_to: Sequence[str] | None = None,
    temporary_keywords: Sequence[str] | None = None,
    zone_owner_mode: str = "bf_controller",
    zone_storage: str = "setdefault",
    dedup_zone: bool = False,
    zone_entry_key: str = "object_id",
) -> CardInstance:
    state = getattr(target, "state", target)
    ctrl = controller if controller is not None else owner
    kwargs: dict[str, Any] = {
        "object_id": object_id,
        "ref": ref,
        "oracle_id": oracle_id,
        "printed_name": printed_name,
        "owner": owner,
        "controller": ctrl,
        "zone": zone,
        "marked_damage": marked_damage,
        "annotations": dict(annotations) if annotations is not None else {},
    }
    if counters is not None:
        kwargs["counters"] = dict(counters)
    for flag, val in (("tapped", tapped), ("phased_out", phased_out), ("is_token", is_token), ("is_commander", is_commander), ("face_down", face_down), ("attacking", attacking)):
        if val:
            kwargs[flag] = True
    for key, val in (("active_face", active_face), ("initial_identity", initial_identity), ("zone_change_counter", zone_change_counter), ("zone_timestamp", zone_timestamp), ("entered_battlefield_turn_sequence", entered_turn)):
        if val is not None:
            kwargs[key] = val
    if known_to is not None:
        kwargs["known_to"] = list(known_to)
    if revealed_to is not None:
        kwargs["revealed_to"] = list(revealed_to)
    card = CardInstance(**kwargs)
    if temporary_keywords:
        card.temporary_keywords = list(temporary_keywords)
    state.cards[object_id] = card
    if zone_storage == "none" or (zone_storage == "non_stack" and zone == "stack"):
        return card
    if zone_storage == "bf_only" and zone != "battlefield":
        return card
    if zone_storage == "known_zones" and zone not in _KNOWN_PLAYER_ZONES:
        return card
    zone_seat_map = {
        "owner": owner,
        "controller": ctrl,
        "bf_controller": ctrl if zone == "battlefield" else owner,
        "private_owner": owner if zone in _PRIVATE_OWNER_ZONES else ctrl,
        "library_owner": owner if zone == "library" else ctrl,
        "gy_hand_lib_owner": owner if zone in _GY_HAND_LIB_ZONES else ctrl,
    }
    if zone_owner_mode not in zone_seat_map:
        raise ValueError(f"Unsupported zone_owner_mode: {zone_owner_mode!r}")
    entry = ref if zone_entry_key == "ref" else object_id
    zones = state.players[zone_seat_map[zone_owner_mode]].zones
    if zone_storage in ("setdefault", "known_zones"):
        bucket = zones.setdefault(zone, [])
    elif zone_storage in ("strict", "non_stack"):
        bucket = zones[zone]
    elif zone_storage == "if_present":
        if zone not in zones:
            return card
        bucket = zones[zone]
    elif zone_storage == "bf_only":
        bucket = zones.get("battlefield")
        if bucket is None:
            return card
    else:
        raise ValueError(f"Unsupported zone_storage: {zone_storage!r}")
    if not dedup_zone or entry not in bucket:
        bucket.append(entry)
    return card


def all_blockers(card_ir: object) -> set[str]:
    return {
        blocker
        for residual in card_ir.material_residuals  # type: ignore[attr-defined]
        for blocker in residual.blockers
    }


def all_face_blockers(card_ir: object) -> set[str]:
    return {
        blocker
        for face in card_ir.faces  # type: ignore[attr-defined]
        for residual in face.residuals
        for blocker in residual.blockers
    }


def fetch_rulings(
    db_path: Path | str,
    oracle_id: str,
    *,
    read_only: bool = False,
    order_by: str = "id",
) -> list[dict[str, object]]:
    if order_by not in {"id", "published_at, id"}:
        raise ValueError(f"Unsupported rulings order_by: {order_by!r}")
    if read_only:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    else:
        conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            f"SELECT id, published_at, source, comment FROM rulings WHERE oracle_id = ? ORDER BY {order_by}",
            (oracle_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def make_deck(name: str, commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    from quorune.deck import DeckDefinition, DeckEntry

    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=(commander,))


def make_filler_deck(
    name: str,
    commander_name: str,
    fill_name: str,
    quantity: int = 40,
) -> DeckDefinition:
    from quorune.deck import DeckDefinition, DeckEntry

    return DeckDefinition(
        name,
        [DeckEntry(commander_name, 1, "commander"), DeckEntry(fill_name, quantity)],
        [commander_name],
    )


def open_recovery_db(
    *,
    fixture_path: Path | None = None,
    db_name: str = "functional02-recovery.sqlite3",
    cache: bool = False,
) -> CardDatabase:
    import atexit
    from tempfile import TemporaryDirectory

    from quorune.carddb import CardDatabase
    from scripts.build_test_database import build_fixture_database

    global _RECOVERY_TMPDIR, _RECOVERY_DB_PATH
    resolved_fixture = (fixture_path or _RECOVERY_FIXTURE_PATH).resolve()
    key = (resolved_fixture, db_name)
    entry = _RECOVERY_DB_CACHE_BY_KEY.get(key)
    if entry is None:
        tmpdir = TemporaryDirectory(ignore_cleanup_errors=True)
        atexit.register(tmpdir.cleanup)
        db_path = Path(tmpdir.name) / db_name
        build_fixture_database([resolved_fixture], db_path)
        entry = (tmpdir, db_path, None)
        _RECOVERY_DB_CACHE_BY_KEY[key] = entry
        if fixture_path is None and db_name == "functional02-recovery.sqlite3":
            _RECOVERY_TMPDIR = tmpdir
            _RECOVERY_DB_PATH = db_path
    tmpdir, db_path, cached_db = entry
    if cache:
        if cached_db is None:
            cached_db = CardDatabase(db_path)
            atexit.register(cached_db.close)
            _RECOVERY_DB_CACHE_BY_KEY[key] = (tmpdir, db_path, cached_db)
        return cached_db
    db = CardDatabase(db_path)
    atexit.register(db.close)
    return db


class _FallbackCardDatabase:
    def __init__(self, primary: CardDatabase, fallback: CardDatabase) -> None:
        self._primary = primary
        self._fallback = fallback

    def __getattr__(self, name: str) -> Any:
        return getattr(self._primary, name)

    def by_oracle_id(self, oracle_id: str) -> CardRecord:
        try:
            return self._primary.by_oracle_id(oracle_id)
        except KeyError:
            return self._fallback.by_oracle_id(oracle_id)

    def require_oracle_id(self, oracle_id: str) -> None:
        try:
            self._primary.require_oracle_id(oracle_id)
        except KeyError:
            self._fallback.require_oracle_id(oracle_id)


def install_pinned_db_lookup(engine: CommanderEngine, db: CardDatabase) -> None:
    orig_db = engine.card_db
    if orig_db is db:
        return
    orig_record = engine.card_record

    def _record(card: CardInstance) -> CardRecord:
        try:
            return orig_record(card)
        except KeyError:
            return db.by_oracle_id(card.oracle_id)

    engine.card_db = _FallbackCardDatabase(orig_db, db)
    engine.card_record = _record


def load_card_fixture(db_path: Path | str, name: str) -> dict:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    row = con.execute("SELECT * FROM cards WHERE name = ? LIMIT 1", (name,)).fetchone()
    con.close()
    cols = set(row.keys())
    card = dict(json.loads(row["raw_json"]))
    for key in (
        "oracle_id",
        "name",
        "mana_cost",
        "type_line",
        "oracle_text",
        "layout",
        "mana_value",
        "cmc",
        "power",
        "toughness",
        "loyalty",
    ):
        if key in cols and row[key] is not None:
            card.setdefault(key, row[key])
    card.setdefault(
        "cmc",
        float(row["mana_value"]) if "mana_value" in cols and row["mana_value"] is not None else 0.0,
    )
    for key in ("colors", "color_identity", "keywords"):
        if key in cols and row[key] is not None:
            val = row[key]
            card.setdefault(key, json.loads(val) if isinstance(val, str) else list(val))
    card.setdefault("produced_mana", [])
    card.setdefault("legalities", {"commander": "legal"})
    return card


def pass_until_choice_or_clear(session: CommanderSession, *, max_steps: int = 40):
    for _ in range(max_steps):
        if not session.state.stack and not session.state.pending_trigger_batches:
            dec = session.state.pending_decision
            if dec is None or dec.kind != "semantic.choice":
                return None
        dec = session.state.pending_decision
        if dec is not None and dec.kind != "priority":
            return dec
        if not session.state.stack:
            return None
        principals = session.pending_principals()
        if not principals:
            return None
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")
    raise AssertionError("Exceeded max steps resolving stack")


def resolve_until_choice_or_clear(session: CommanderSession, max_steps: int = 40) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch

    engine = session.engine
    for _ in range(max_steps):
        if engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority"
        ):
            begin_pending_trigger_batch(engine)
            if engine.state.pending_decision is not None and engine.state.pending_decision.kind != "priority":
                return
            engine._grant_priority(engine.state.active_player)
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
            principals = session.pending_principals()
            if not principals:
                return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")


def build_registered_semantics(
    db: CardDatabase,
    records: Sequence[object],
    *,
    capability_registry: object | None = None,
    capability_profile: str = "commander_review",
    trust_level: str | None = None,
    promote_exact_trigger_programs: bool = False,
    promote_exact_effect_programs: bool = False,
    promote_exact_runtime_handlers: bool = False,
    promote_exact_capability_declarations: bool = False,
    promote_all_provisional: bool = False,
    promote_predicate: Callable[[object], bool] | None = None,
    promote_provenance_updater: Callable[[object, dict[str, object]], dict[str, object]] | None = None,
    promote_default_tests: list[str] | None = None,
    pre_promote: Callable[[SemanticRegistry], None] | None = None,
    preserve_none_closure: bool = False,
) -> tuple[SemanticRegistry, set[str]]:
    from dataclasses import replace

    from quorune.compiler.program_generation import register_generated_programs
    from quorune.semantics import SemanticRegistry

    sem = SemanticRegistry()
    record_list = list(records)
    if record_list:
        reg_kwargs: dict[str, object] = {
            "capability_registry": capability_registry,
            "capability_profile": capability_profile,
        }
        if trust_level is not None:
            reg_kwargs["trust_level"] = trust_level
        if promote_exact_trigger_programs:
            reg_kwargs["promote_exact_trigger_programs"] = True
        if promote_exact_effect_programs:
            reg_kwargs["promote_exact_effect_programs"] = True
        if promote_exact_runtime_handlers:
            reg_kwargs["promote_exact_runtime_handlers"] = True
        if promote_exact_capability_declarations:
            reg_kwargs["promote_exact_capability_declarations"] = True
        register_generated_programs(db, sem, record_list, **reg_kwargs)  # type: ignore[arg-type]

    if pre_promote is not None:
        pre_promote(sem)

    promoted_keys: set[str] = set()
    if record_list and (promote_all_provisional or promote_predicate is not None):
        for rec in record_list:
            oracle_id = rec.oracle_id  # type: ignore[attr-defined]
            for prog in list(sem.programs_for_oracle(oracle_id)):
                if promote_predicate is not None:
                    if not promote_predicate(prog):
                        continue
                elif prog.trust_level == "trusted":
                    continue
                upd: dict[str, object] = {
                    "trust_level": "trusted",
                    "requires_arbiter": False,
                }
                if not preserve_none_closure or prog.capability_closure is not None:
                    closure = dict(prog.capability_closure or {})
                    closure["trusted"] = True
                    closure["blockers"] = []
                    upd["capability_closure"] = closure
                else:
                    closure = {}
                if promote_provenance_updater is not None:
                    upd["provenance"] = promote_provenance_updater(prog, closure)
                if promote_default_tests is not None:
                    upd["tests"] = list(prog.tests or promote_default_tests)
                sem.put(replace(prog, **upd))
                promoted_keys.add(prog.key)
    return sem, promoted_keys


def create_seeded_engine(
    db: CardDatabase,
    decks: dict[str, DeckDefinition],
    *,
    seed: int,
    first_player: str | None = None,
    semantics: SemanticRegistry | None = None,
    capability_registry: object | None = None,
    attach_capabilities: bool = False,
    ensure_semantics: bool = False,
    game_id: str | None = None,
    starting_life: int | None = None,
    clear_hands: bool = False,
) -> CommanderEngine:
    from quorune.engine import CommanderEngine
    from quorune.model import GameConfig
    from quorune.semantics import SemanticRegistry

    first = first_player if first_player is not None else next(iter(decks))
    kwargs: dict[str, object] = {
        "first_player": first,
        "config": GameConfig(seed=seed),
    }
    if semantics is not None:
        kwargs["semantics"] = semantics
    engine = CommanderEngine.create(db, decks, **kwargs)  # type: ignore[arg-type]
    if attach_capabilities and capability_registry is not None:
        engine.capabilities = capability_registry  # type: ignore[assignment]
    if ensure_semantics and engine.semantics is None:
        engine.semantics = SemanticRegistry()
    if game_id is not None:
        engine.state.game_id = game_id
    if starting_life is not None or clear_hands:
        for seat in decks:
            player = engine.state.players[seat]
            if starting_life is not None:
                player.life = starting_life
            if clear_hands:
                player.zones["hand"].clear()
    return engine


def create_deck_spec_engine(
    db: CardDatabase,
    specs: Sequence[tuple[str, str, str | None, Sequence[tuple[str, int]]]],
    *,
    seed: int,
    first_player: str | None = None,
    commander_first: bool = True,
    semantics: SemanticRegistry | None = None,
    game_id: str | None = None,
    starting_life: int | None = None,
    clear_hands: bool = False,
) -> CommanderEngine:
    from quorune.deck import DeckDefinition, DeckEntry

    decks: dict[str, DeckDefinition] = {}
    for seat, deck_name, commander, fillers in specs:
        main = [DeckEntry(name, qty, "mainboard") for name, qty in fillers]
        if commander is not None:
            cmd_entry = DeckEntry(commander, 1, "commander")
            entries = (cmd_entry, *main) if commander_first else (*main, cmd_entry)
            commanders: tuple[str, ...] = (commander,)
        else:
            entries = tuple(main)
            commanders = ()
        decks[seat] = DeckDefinition(name=deck_name, entries=entries, commanders=commanders)
    return create_seeded_engine(
        db,
        decks,
        seed=seed,
        first_player=first_player,
        semantics=semantics,
        game_id=game_id,
        starting_life=starting_life,
        clear_hands=clear_hands,
    )


def create_uniform_commander_engine(
    db: CardDatabase,
    *,
    deck_name: str,
    commander: str = "Isamaru, Hound of Konda",
    fillers: Sequence[tuple[str, int]] = (("Plains", 40),),
    seats: Sequence[str] = ("A", "B"),
    seed: int = 1,
    per_seat_deck_name: bool = False,
    semantics: SemanticRegistry | None = None,
    capability_registry: object | None = None,
    attach_capabilities: bool = False,
    ensure_semantics: bool = False,
    game_id: str | None = None,
    starting_life: int | None = None,
    clear_hands: bool = False,
) -> CommanderEngine:
    if per_seat_deck_name:
        decks = {seat: make_deck(f"{deck_name}-{seat}", commander, list(fillers)) for seat in seats}
    else:
        deck = make_deck(deck_name, commander, list(fillers))
        decks = {seat: deck for seat in seats}
    return create_seeded_engine(
        db,
        decks,
        seed=seed,
        first_player=seats[0],
        semantics=semantics,
        capability_registry=capability_registry,
        attach_capabilities=attach_capabilities,
        ensure_semantics=ensure_semantics,
        game_id=game_id,
        starting_life=starting_life,
        clear_hands=clear_hands,
    )


def create_direct_state_engine(
    db: object,
    *,
    game_id: str,
    seed: int,
    seats: Sequence[str],
    player_name_fn: Callable[[str], str] | None = None,
    deck_name_fn: Callable[[str], str] | None = None,
    starting_life: int | None = None,
    phase: str = "precombat_main",
    step: str = "precombat_main",
    review_profile: str | None = None,
    started: bool = False,
    control_history_version: int | None = None,
    rad_trigger_version: int | None = None,
    semantics: SemanticRegistry | None = None,
) -> CommanderEngine:
    from quorune.engine import CommanderEngine
    from quorune.model import GameConfig, PlayerState, TurnEntry

    seat_list = list(seats)
    players = {}
    for seat in seat_list:
        p_name = player_name_fn(seat) if player_name_fn is not None else seat
        p_kwargs: dict[str, object] = {"seat": seat, "name": p_name}
        if starting_life is not None:
            p_kwargs["life"] = starting_life
        players[seat] = PlayerState(**p_kwargs)  # type: ignore[arg-type]

    cfg_kwargs: dict[str, object] = {"seed": seed}
    if review_profile is not None:
        cfg_kwargs["review_profile"] = review_profile

    turn_kwargs: dict[str, object] = {"turn_id": "turn-1", "player": seat_list[0]}
    if started:
        turn_kwargs["extra"] = False

    state_kwargs: dict[str, object] = {
        "game_id": game_id,
        "config": GameConfig(**cfg_kwargs),  # type: ignore[arg-type]
        "players": players,
        "cards": {},
        "deck_names": {seat: (deck_name_fn(seat) if deck_name_fn is not None else seat) for seat in seat_list},
        "commander_oracle_ids": {seat: [] for seat in seat_list},
        "turn_order": seat_list,
        "current_turn": TurnEntry(**turn_kwargs),  # type: ignore[arg-type]
        "last_normal_turn_player": seat_list[0],
        "active_player": seat_list[0],
        "priority_player": seat_list[0],
        "phase": phase,
        "step": step,
        "turn_sequence": 1,
    }
    if started:
        state_kwargs["started"] = True
    if control_history_version is not None:
        state_kwargs["control_history_version"] = control_history_version
    if rad_trigger_version is not None:
        state_kwargs["rad_trigger_version"] = rad_trigger_version

    state = GameState(**state_kwargs)  # type: ignore[arg-type]
    if semantics is not None:
        return CommanderEngine(db, state, semantics)  # type: ignore[arg-type]
    return CommanderEngine(db, state)  # type: ignore[arg-type]


def create_uniform_commander_session(
    db: CardDatabase,
    *,
    deck_name: str,
    commander: str = "Isamaru, Hound of Konda",
    fillers: Sequence[tuple[str, int]] = (("Plains", 40),),
    seats: Sequence[str] = ("A", "B", "C", "D"),
    seed: int = 1,
    first_player: str | None = None,
    semantics: SemanticRegistry | None = None,
    trust_keys: set[str] | frozenset[str] | None = None,
    opening_mode: str = "keep_mulligans",
    max_opening_steps: int = 16,
) -> CommanderSession:
    from quorune.session import CommanderSession
    from tests import p2_session_fixture as p2_session

    deck = make_deck(deck_name, commander, list(fillers))
    decks = {seat: deck for seat in seats}
    engine = create_seeded_engine(
        db,
        decks,
        seed=seed,
        first_player=first_player if first_player is not None else seats[0],
        semantics=semantics,
    )
    if trust_keys is not None:
        p2_session.trust_program_keys(engine, trust_keys)
    session = CommanderSession._from_opening(db, decks, engine)
    if opening_mode == "keep_mulligans":
        if max_opening_steps == 16:
            p2_session.finish_declared_mulligans(session)
        else:
            for _ in range(max_opening_steps):
                dec = session.state.pending_decision
                if dec is None or dec.kind == "priority":
                    break
                principals = session.pending_principals()
                if not principals or dec.kind != "mulligan.declare":
                    break
                if not session.act(principals[0], {"action_id": "keep"}).ok:
                    break
    elif opening_mode == "keep_and_advance_a_main":
        p2_session.finish_declared_mulligans(session)
        p2_session.advance_to_a_precombat_main(engine, session)
    elif opening_mode == "first_action":
        for _ in range(max_opening_steps):
            dec = session.state.pending_decision
            if dec is None or dec.kind == "priority":
                break
            principals = session.pending_principals()
            if not principals:
                break
            principal = principals[0]
            seat = principal.split(":", 1)[1] if ":" in principal else principal
            actions = dec.payload_by_actor.get(seat, {}).get("legal_actions", [])
            if not actions:
                break
            session.act(principal, {"action_id": actions[0]["action_id"]})
    elif opening_mode != "none":
        raise ValueError(f"Unsupported opening_mode: {opening_mode!r}")
    return session


def register_and_promote_records(
    db: CardDatabase,
    records: Sequence[object],
    *,
    capability_registry: object,
    promote_predicate: Callable[[object], bool],
    capability_profile: str = "commander_review",
    trust_level: str | None = "provisional",
    pre_promote: Callable[[SemanticRegistry], None] | None = None,
    promote_provenance_updater: Callable[[object, dict[str, object]], dict[str, object]] | None = None,
    promote_default_tests: list[str] | None = None,
    preserve_none_closure: bool = False,
) -> tuple[SemanticRegistry, set[str]]:
    return build_registered_semantics(
        db,
        records,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        trust_level=trust_level,
        promote_predicate=promote_predicate,
        promote_provenance_updater=promote_provenance_updater,
        promote_default_tests=promote_default_tests,
        pre_promote=pre_promote,
        preserve_none_closure=preserve_none_closure,
    )


def register_exact_semantics(
    db: CardDatabase,
    records: Sequence[object],
    *,
    capability_registry: object,
    capability_profile: str = "commander_review",
    trust_level: str | None = "provisional",
    pre_promote: Callable[[SemanticRegistry], None] | None = None,
) -> SemanticRegistry:
    sem, _ = build_registered_semantics(
        db,
        records,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        trust_level=trust_level,
        promote_exact_trigger_programs=True,
        promote_exact_effect_programs=True,
        promote_exact_runtime_handlers=True,
        promote_exact_capability_declarations=True,
        pre_promote=pre_promote,
    )
    return sem


def build_predicate_promoted_session(
    db: CardDatabase,
    records: Sequence[object],
    *,
    deck_name: str,
    seed: int = 1,
    capability_registry: object,
    promote_predicate: Callable[[object], bool],
    opening_mode: str = "keep_mulligans",
    fillers: Sequence[tuple[str, int]] = (("Plains", 40),),
    seats: Sequence[str] = ("A", "B", "C", "D"),
    pre_promote: Callable[[SemanticRegistry], None] | None = None,
    extra_trust_keys: Sequence[str] = (),
) -> CommanderSession:
    sem, target_keys = register_and_promote_records(
        db,
        records,
        capability_registry=capability_registry,
        promote_predicate=promote_predicate,
        pre_promote=pre_promote,
    )
    trust_keys = set(target_keys)
    trust_keys.update(extra_trust_keys)
    return create_uniform_commander_session(
        db,
        deck_name=deck_name,
        fillers=fillers,
        seats=seats,
        seed=seed,
        semantics=sem,
        trust_keys=trust_keys,
        opening_mode=opening_mode,
    )


def build_exact_promoted_session(
    db: CardDatabase,
    records: Sequence[object],
    *,
    deck_name: str,
    seed: int = 1,
    capability_registry: object,
    opening_mode: str = "keep_mulligans",
    fillers: Sequence[tuple[str, int]] = (("Plains", 40),),
    trust_level: str | None = "provisional",
    pre_promote: Callable[[SemanticRegistry], None] | None = None,
) -> CommanderSession:
    sem = register_exact_semantics(
        db,
        records,
        capability_registry=capability_registry,
        trust_level=trust_level,
        pre_promote=pre_promote,
    )
    return create_uniform_commander_session(
        db,
        deck_name=deck_name,
        fillers=fillers,
        seed=seed,
        semantics=sem,
        trust_keys=None,
        opening_mode=opening_mode,
    )


def build_unpromoted_uniform_session(
    db: CardDatabase,
    records: Sequence[object],
    *,
    deck_name: str,
    seed: int = 1,
    capability_registry: object,
    opening_mode: str = "none",
) -> CommanderSession:
    sem, _ = build_registered_semantics(
        db,
        records,
        capability_registry=capability_registry,
        trust_level="provisional",
    )
    return create_uniform_commander_session(
        db,
        deck_name=deck_name,
        seed=seed,
        semantics=sem,
        trust_keys=None,
        opening_mode=opening_mode,
    )


def build_registered_direct_engine(
    db: CardDatabase,
    records: Sequence[object],
    *,
    game_id: str,
    seed: int,
    seats: Sequence[str],
    capability_registry: object | None = None,
    capability_profile: str = "commander_review",
    trust_level: str | None = None,
    promote_exact_trigger_programs: bool = False,
    promote_exact_effect_programs: bool = False,
    promote_exact_runtime_handlers: bool = False,
    promote_exact_capability_declarations: bool = False,
    promote_all_provisional: bool = False,
    promote_predicate: Callable[[object], bool] | None = None,
    promote_provenance_updater: Callable[[object, dict[str, object]], dict[str, object]] | None = None,
    starting_life: int | None = None,
    phase: str = "precombat_main",
    step: str = "precombat_main",
    review_profile: str | None = "commander_review",
    rad_trigger_version: int | None = None,
) -> tuple[CommanderEngine, SemanticRegistry]:
    from quorune.rules.capabilities import load_default_capability_registry

    cap_reg = capability_registry if capability_registry is not None else load_default_capability_registry()
    sem, _ = build_registered_semantics(
        db,
        records,
        capability_registry=cap_reg,
        capability_profile=capability_profile,
        trust_level=trust_level,
        promote_exact_trigger_programs=promote_exact_trigger_programs,
        promote_exact_effect_programs=promote_exact_effect_programs,
        promote_exact_runtime_handlers=promote_exact_runtime_handlers,
        promote_exact_capability_declarations=promote_exact_capability_declarations,
        promote_all_provisional=promote_all_provisional,
        promote_predicate=promote_predicate,
        promote_provenance_updater=promote_provenance_updater,
    )
    engine = create_direct_state_engine(
        db,
        game_id=game_id,
        seed=seed,
        seats=seats,
        starting_life=starting_life,
        phase=phase,
        step=step,
        review_profile=review_profile,
        rad_trigger_version=rad_trigger_version,
        semantics=sem,
    )
    return engine, sem


def build_registered_uniform_engine(
    db: CardDatabase,
    records: Sequence[object],
    *,
    deck_name: str,
    commander: str = "Isamaru, Hound of Konda",
    fillers: Sequence[tuple[str, int]] = (("Plains", 40),),
    seats: Sequence[str] = ("A", "B"),
    seed: int = 1,
    capability_registry: object | None = None,
    capability_profile: str = "commander_review",
    trust_level: str | None = "provisional",
    promote_exact_trigger_programs: bool = False,
    promote_exact_effect_programs: bool = False,
    promote_exact_runtime_handlers: bool = False,
    promote_exact_capability_declarations: bool = False,
    promote_all_provisional: bool = False,
    promote_predicate: Callable[[object], bool] | None = None,
) -> CommanderEngine:
    from quorune.rules.capabilities import load_default_capability_registry

    cap_reg = capability_registry if capability_registry is not None else load_default_capability_registry()
    sem, _ = build_registered_semantics(
        db,
        records,
        capability_registry=cap_reg,
        capability_profile=capability_profile,
        trust_level=trust_level,
        promote_exact_trigger_programs=promote_exact_trigger_programs,
        promote_exact_effect_programs=promote_exact_effect_programs,
        promote_exact_runtime_handlers=promote_exact_runtime_handlers,
        promote_exact_capability_declarations=promote_exact_capability_declarations,
        promote_all_provisional=promote_all_provisional,
        promote_predicate=promote_predicate,
    )
    return create_uniform_commander_engine(
        db,
        deck_name=deck_name,
        commander=commander,
        fillers=fillers,
        seats=seats,
        seed=seed,
        semantics=sem,
    )


def make_kept_session_engine(
    make_session_fn: Callable[..., Any],
    keep_all_fn: Callable[[Any], Any],
    db: CardDatabase,
    deck_a: Any,
    deck_b: Any,
    *,
    seed: int,
    players: int = 2,
    auto_pass_empty: bool = False,
) -> CommanderEngine:
    session = make_session_fn(
        db,
        deck_a,
        deck_b,
        players=players,
        seed=seed,
        auto_pass_empty=auto_pass_empty,
    )
    keep_all_fn(session)
    return session.engine


def advance_session_to(
    game: Any,
    *,
    target_player: str,
    target_step: str,
    max_steps: int = 400,
) -> None:
    for _ in range(max_steps):
        if game.state.active_player == target_player and game.state.step == target_step:
            return
        decision = game.state.pending_decision
        seat = decision.actors[0]
        if decision.kind == "priority":
            result = game.act(f"pilot:{seat}", {"action_id": "pass"})
        elif decision.kind == "combat.attackers":
            result = game.act(f"pilot:{seat}", {"action_id": "attack", "attacks": {}})
        elif decision.kind == "combat.blockers":
            result = game.act(f"pilot:{seat}", {"action_id": "block", "blocks": {}})
        else:
            raise AssertionError(f"Unexpected decision: {decision.kind}")
        if not result.ok:
            raise AssertionError(result.summary)
    raise AssertionError(f"Did not reach {target_player}/{target_step}")


def pass_priority_stack(test_case: Any, game: Any, *, max_steps: int = 40) -> None:
    import scenario_protocol_fixture as scenario

    for _ in range(max_steps):
        if not game.state.stack:
            return
        decision = game.state.pending_decision
        if decision is None or decision.kind != "priority":
            return
        seat = decision.actors[0]
        scenario.accepted_action(test_case, game.act, f"pilot:{seat}", {"action_id": "pass"})
    raise AssertionError(f"Stack did not empty within {max_steps} passes")


def register_exact_card_programs(
    db: CardDatabase,
    semantics: SemanticRegistry,
    record: CardRecord,
    *,
    capability_registry: object,
    capability_profile: str = "commander_review",
):
    from quorune.compiler.program_generation import register_generated_programs

    register_generated_programs(
        db,
        semantics,
        (record,),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        promote_exact_runtime_handlers=True,
        promote_exact_trigger_programs=True,
        promote_exact_effect_programs=True,
        promote_exact_capability_declarations=True,
    )
    return record


def make_extended_session(
    session_factory: Callable[[int], Any],
    db: CardDatabase,
    record: CardRecord,
    *,
    seed: int,
    extended_registry: object,
    capability_profile: str = "commander_duel",
    trust_level: str = "trusted",
):
    from quorune.compiler.program_generation import generated_programs

    game = session_factory(seed)
    game.engine.capabilities = extended_registry
    game.state.config.semantic_policy = "trusted_only"
    for program in generated_programs(
        db,
        record,
        capability_registry=extended_registry,
        capability_profile=capability_profile,
        trust_level=trust_level,
    ):
        game.engine.semantics.put(program)
    return game


def setup_pinned_card_overlay_cls(
    cls: type,
    *,
    pinned_db_path: Path | str,
    card_name: str,
    extra_filename: str,
    db_filename: str,
    base_fixture: Path,
    deck_name: str = "Bound",
    commander: str = "Generic Bound Commander",
    fillers: Sequence[tuple[str, int]] = (
        ("Generic Bound Body", 29),
        ("Generic Bound Plains", 30),
    ),
) -> None:
    from tempfile import TemporaryDirectory

    from quorune.carddb import CardDatabase
    from quorune.deck import DeckDefinition, DeckEntry
    from quorune.rules.capabilities import load_default_capability_registry
    from scripts.build_test_database import build_fixture_database

    cls.temporary = TemporaryDirectory()
    card = load_card_fixture(pinned_db_path, card_name)
    extra = Path(cls.temporary.name) / extra_filename
    extra.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "fixture_kind": "public_exact_list_card_data",
                "source": "candidate287/catalog/cards.sqlite3",
                "cards": [card],
            }
        ),
        encoding="utf-8",
    )
    path = Path(cls.temporary.name) / db_filename
    build_fixture_database([base_fixture, extra], path)
    cls.db = CardDatabase(path)
    cls.pinned_db = cls.db
    cls.registry = load_default_capability_registry()
    entries = [DeckEntry(commander, 1), *(DeckEntry(name, qty) for name, qty in fillers)]
    cls.deck = DeckDefinition(deck_name, entries, [commander])


def setup_fixture_db_cls(
    cls: type,
    *,
    fixture_paths: Sequence[Path],
    db_filename: str,
    deck_name: str,
    fillers: Sequence[tuple[str, int]],
    commander: str = "Isamaru, Hound of Konda",
    extended_registry_fn: Callable[[object], object] | None = None,
    include_semantics: bool = False,
    register_cleanup: bool = False,
    set_base_registry: bool = False,
) -> None:
    from tempfile import TemporaryDirectory

    from quorune.carddb import CardDatabase
    from quorune.deck import DeckDefinition, DeckEntry
    from quorune.rules.capabilities import load_default_capability_registry
    from quorune.semantics import SemanticRegistry
    from scripts.build_test_database import build_fixture_database

    cls.temporary = TemporaryDirectory()
    if register_cleanup:
        cls.addClassCleanup(cls.temporary.cleanup)
    path = Path(cls.temporary.name) / db_filename
    build_fixture_database(list(fixture_paths), path)
    cls.db = CardDatabase(path)
    if register_cleanup:
        cls.addClassCleanup(cls.db.close)
    default_registry = load_default_capability_registry()
    if extended_registry_fn is not None:
        extended_registry = extended_registry_fn(default_registry)
        if set_base_registry:
            cls.base_registry = default_registry
        else:
            cls.default_registry = default_registry
            cls.extended_registry = extended_registry
        cls.registry = extended_registry
    else:
        cls.registry = default_registry
    if include_semantics:
        cls.semantics = SemanticRegistry()
    entries = [DeckEntry(commander, 1, "commander"), *(DeckEntry(name, qty) for name, qty in fillers)]
    cls.deck = DeckDefinition(deck_name, entries, [commander])


def setup_pinned_db_cls(
    cls: type,
    *,
    db_path: Path | str,
    deck_name: str,
    commander: str = "Isamaru, Hound of Konda",
    fillers: Sequence[tuple[str, int]] = (("Plains", 30),),
) -> None:
    from tempfile import TemporaryDirectory

    from quorune.carddb import CardDatabase
    from quorune.deck import DeckDefinition, DeckEntry
    from quorune.rules.capabilities import load_default_capability_registry

    cls.temporary = TemporaryDirectory()
    cls.db = CardDatabase(db_path)
    cls.registry = load_default_capability_registry()
    entries = [DeckEntry(commander, 1, "commander"), *(DeckEntry(name, qty) for name, qty in fillers)]
    cls.deck = DeckDefinition(deck_name, entries, [commander])


def setup_extra_cards_replay_cls(
    cls: type,
    *,
    base_fixture: Path,
    db_filename: str,
    extra_filename: str,
    card_names: Sequence[str],
    load_card_fixture_fn: Callable[[str], dict],
    extended_registry_fn: Callable[[], object],
    deck_name: str,
    commander: str = "Generic Bound Commander",
    fillers: Sequence[tuple[str, int]] = (("Generic Bound Plains", 30),),
) -> None:
    from tempfile import TemporaryDirectory

    from quorune.carddb import CardDatabase
    from quorune.deck import DeckDefinition, DeckEntry
    from scripts.build_test_database import build_fixture_database

    cls.temporary = TemporaryDirectory()
    path = Path(cls.temporary.name) / db_filename
    extra = Path(cls.temporary.name) / extra_filename
    cards = [load_card_fixture_fn(name) for name in card_names]
    extra.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
    build_fixture_database([base_fixture, extra], path)
    cls.db = CardDatabase(path)
    cls.registry = extended_registry_fn()
    entries = [DeckEntry(commander, 1, "commander"), *(DeckEntry(name, qty) for name, qty in fillers)]
    cls.deck = DeckDefinition(deck_name, entries, [commander])


def teardown_prepared_rules_cls(
    cls: type,
    *,
    rules_attr: str = "_prepared_rules_by_players",
    cleanup_temporary: bool = False,
) -> None:
    getattr(cls, rules_attr).clear()
    cls.db.close()
    if cleanup_temporary:
        cls.temporary.cleanup()


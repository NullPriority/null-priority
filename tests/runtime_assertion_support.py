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


def pass_all_priority(
    session: CommanderSession,
    *,
    max_steps: int = 32,
    stop_stack_len: int = 0,
    check_trigger_batches_on_stop: bool = False,
) -> None:
    engine = session.engine
    for _ in range(max_steps):
        dec = session.state.pending_decision
        if dec is None or dec.kind != "priority":
            return
        if len(engine.state.stack) <= stop_stack_len:
            if not check_trigger_batches_on_stop or not engine.state.pending_trigger_batches:
                return
            continue
        principals = session.pending_principals()
        if not principals:
            return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res}")


def pass_priority_until_decision(
    session: CommanderSession,
    *,
    max_steps: int = 32,
    priority_method: str = "grant",
    close_priority_before_batch: bool = False,
    only_issue_if_none: bool = False,
) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch

    engine = session.engine
    for _ in range(max_steps):
        if engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None
            or engine.state.pending_decision.kind == "priority"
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
        if dec is None or dec.kind != "priority":
            return
        if not engine.state.stack:
            if not engine.state.pending_trigger_batches:
                return
            continue
        principals = session.pending_principals()
        if not principals:
            return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"Failed to pass priority: {res.summary}")


def _check_missing_and_none_cap_blockers(
    test_case: Any,
    record: Any,
    cap_id: str,
    registry_path: Any,
    *,
    compile_fn: Any,
    registry_without_cap_fn: Any,
    capability_profile: str,
    assert_residuals: bool,
) -> tuple[Any, Any]:
    reg_missing = registry_without_cap_fn(registry_path, cap_id)
    ir_missing = compile_fn(
        record,
        capability_registry=reg_missing,
        capability_profile=capability_profile,
    )
    test_case.assertNotEqual(ir_missing.status, "exact")
    if assert_residuals:
        test_case.assertTrue(ir_missing.material_residuals)
    blockers_missing = {b for r in ir_missing.material_residuals for b in r.blockers}
    test_case.assertIn(f"capability:missing:{cap_id}", blockers_missing)
    return ir_missing, blockers_missing


def assert_p2_wire_fail_closed_without_caps(
    test_case: Any,
    record_cap_specs: Any,
    registry_path: Any,
    *,
    compile_fn: Any,
    registry_without_cap_fn: Any,
    capability_profile: str = "commander_review",
    assert_residuals: bool = False,
    split_mode_subtests: bool = False,
) -> None:
    """Assert each wired card fails closed when its cap is omitted or registry is None."""
    for card_name, record, cap_id in record_cap_specs:
        if split_mode_subtests:
            with test_case.subTest(card=card_name, mode="without_cap"):
                _check_missing_and_none_cap_blockers(
                    test_case,
                    record,
                    cap_id,
                    registry_path,
                    compile_fn=compile_fn,
                    registry_without_cap_fn=registry_without_cap_fn,
                    capability_profile=capability_profile,
                    assert_residuals=assert_residuals,
                )
            with test_case.subTest(card=card_name, mode="none_registry"):
                ir_none = compile_fn(
                    record,
                    capability_registry=None,
                    capability_profile=capability_profile,
                )
                test_case.assertNotEqual(ir_none.status, "exact")
                if assert_residuals:
                    test_case.assertTrue(ir_none.material_residuals)
                blockers_none = {b for r in ir_none.material_residuals for b in r.blockers}
                test_case.assertIn(f"capability:{cap_id}", blockers_none)
        else:
            with test_case.subTest(card=card_name, cap=cap_id):
                _check_missing_and_none_cap_blockers(
                    test_case,
                    record,
                    cap_id,
                    registry_path,
                    compile_fn=compile_fn,
                    registry_without_cap_fn=registry_without_cap_fn,
                    capability_profile=capability_profile,
                    assert_residuals=assert_residuals,
                )
                ir_none = compile_fn(
                    record,
                    capability_registry=None,
                    capability_profile=capability_profile,
                )
                test_case.assertNotEqual(ir_none.status, "exact")
                if assert_residuals:
                    test_case.assertTrue(ir_none.material_residuals)
                blockers_none = {b for r in ir_none.material_residuals for b in r.blockers}
                test_case.assertIn(f"capability:{cap_id}", blockers_none)


def assert_p2_wire_all_cards_exact_with_caps(
    test_case: Any,
    db: Any,
    card_records: Any,
    capability_registry: Any,
    *,
    compile_fn: Any,
    generated_programs_fn: Any,
    capability_profile: str = "commander_review",
) -> None:
    """Assert every card in a P2 wire family compiles exact and emits keyed programs."""
    for card_name, record in card_records:
        with test_case.subTest(card=card_name):
            ir = compile_fn(
                record,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            test_case.assertEqual(ir.status, "exact")
            test_case.assertEqual(ir.material_residuals, ())
            programs = generated_programs_fn(
                db,
                record,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            test_case.assertIsInstance(programs, list)
            for prog in programs:
                test_case.assertTrue(prog.key)


def setup_p2_wire_temp_registry_class(
    cls: type,
    *,
    registry_path: Any,
    load_default_fn: Any,
    read_doc_fn: Any,
    build_temp_registry_fn: Any,
    card_db_cls: Any,
    pinned_db: Any,
    include_ids: Any,
    db: Any | None = None,
) -> None:
    """Populate temp capability registry and pinned CardDatabase on a P2 wire test class."""
    import tempfile
    from pathlib import Path

    cls._tmp = tempfile.TemporaryDirectory()
    cls.addClassCleanup(cls._tmp.cleanup)
    cls._tmp_path = Path(cls._tmp.name)
    cls.base_data = read_doc_fn(Path(registry_path))
    cls._evidence_fingerprint = load_default_fn()._evidence_fingerprint
    cls.reg_with_caps = build_temp_registry_fn(
        cls.base_data,
        cls._tmp_path,
        "reg_with_caps.json",
        include_ids=include_ids,
        evidence_fingerprint=cls._evidence_fingerprint,
    )
    cls.db = db if db is not None else card_db_cls(pinned_db)
    cls.addClassCleanup(cls.db.close)


def build_p2_wire_reg_without_cap(
    test_case: Any,
    cap_id: str,
    *,
    build_temp_registry_fn: Any,
    include_ids: Any,
) -> Any:
    """Build a temp capability registry omitting a single capability id."""
    safe = cap_id.replace(".", "_")
    return build_temp_registry_fn(
        test_case.base_data,
        test_case._tmp_path,
        f"reg_without_{safe}.json",
        include_ids=include_ids,
        omit_id=cap_id,
        evidence_fingerprint=test_case._evidence_fingerprint,
    )


def assert_p2_wire_exact_and_fail_closed(
    test_case: Any,
    card_name: str,
    card: Any,
    cap_ids: tuple[str, ...],
    *,
    expected_node_count: int,
    preserved_templates: dict[int, str] | None = None,
    compile_fn: Any,
    generated_programs_fn: Any,
    registry_without_fn: Any,
    all_blockers_fn: Any,
    capability_profile: str,
) -> None:
    """Assert a card compiles exact with caps and fails closed without each cap or with None."""
    ir = compile_fn(card, capability_registry=test_case.reg_with_caps, capability_profile=capability_profile)
    test_case.assertEqual(ir.status, "exact", f"{card_name} expected exact, got {ir.status} ({ir.material_residuals})")
    test_case.assertEqual(len(ir.material_residuals), 0)
    face = ir.faces[0]
    test_case.assertTrue(face.exact)
    test_case.assertEqual(len(face.nodes), expected_node_count)
    if preserved_templates:
        for idx, tpl in preserved_templates.items():
            test_case.assertEqual(face.nodes[idx].template_id, tpl)
            test_case.assertTrue(face.nodes[idx].exact)
            test_case.assertTrue(face.nodes[idx].lowerable)
    progs = generated_programs_fn(
        test_case.db,
        card,
        capability_registry=test_case.reg_with_caps,
        capability_profile=capability_profile,
    )
    test_case.assertIsInstance(progs, list)
    for cap_id in cap_ids:
        stripped = registry_without_fn(test_case.reg_with_caps, cap_id)
        bad_ir = compile_fn(card, capability_registry=stripped, capability_profile=capability_profile)
        test_case.assertNotEqual(bad_ir.status, "exact")
        test_case.assertIn(f"capability:missing:{cap_id}", all_blockers_fn(bad_ir))
    none_ir = compile_fn(card, capability_registry=None, capability_profile=capability_profile)
    test_case.assertNotEqual(none_ir.status, "exact")
    none_blockers = all_blockers_fn(none_ir)
    for cap_id in cap_ids:
        test_case.assertIn(f"capability:{cap_id}", none_blockers)


def assert_p2_wire_handlers_discovered(
    test_case: Any,
    source: str,
    family_cards: Any,
    already_exact_cards: Any,
    *,
    discover_fn: Any,
) -> None:
    """Assert P2 face handlers discovered for source match family_cards exclusively."""
    handlers = discover_fn(refresh=True)
    claimed = {
        name
        for handler in handlers
        if handler.source == source
        for name in handler.face_names
    }
    test_case.assertEqual(claimed, set(family_cards))
    for card_name in already_exact_cards:
        test_case.assertNotIn(card_name, claimed)


def assert_p2_wire_fragment_manifest_well_formed(
    test_case: Any,
    fragment_path: Any,
    wave: str,
    wired_cap_specs: Any,
) -> None:
    """Assert a P2 wire fragment manifest JSON matches wave and cap specs."""
    import json

    fragment = json.loads(fragment_path.read_text(encoding="utf-8"))
    test_case.assertEqual(fragment["wave"], wave)
    test_case.assertEqual(fragment["status"], "ready-to-wire")
    cap_ids = {cap["id"] for cap in fragment["capabilities"]}
    expected_ids = {spec[1] for spec in wired_cap_specs}
    test_case.assertEqual(cap_ids, expected_ids)
    for cap in fragment["capabilities"]:
        test_case.assertEqual(cap["status"], "ready-to-wire")
        test_case.assertEqual(cap["blockers"], [])
        test_case.assertTrue(cap["tests"])


def assert_targeted_program_capability_closed(
    test_case: Any,
    db: Any,
    capabilities: Any,
    card_record: Any,
    expected_capabilities: set[str],
    *,
    semantic_registry_cls: Any,
    register_fn: Any,
    capability_profile: str = "commander_review",
) -> None:
    """Assert a generated targeted-effect program promotes as trusted and capability-closed."""
    registry = semantic_registry_cls(include_builtin_packs=False)
    result = register_fn(
        db,
        registry,
        (card_record,),
        capability_registry=capabilities,
        capability_profile=capability_profile,
        promote_exact_effect_programs=True,
    )
    programs = [program for program in registry.programs() if program.effects]
    test_case.assertEqual(1, result["exact_effect_programs_promoted"])
    test_case.assertEqual(1, len(programs))
    test_case.assertEqual("trusted", programs[0].trust_level)
    test_case.assertTrue(expected_capabilities.issubset(programs[0].capability_dependencies))


def assert_pilot_action_result(
    test_case: Any,
    game: Any,
    seat: str,
    command: Mapping[str, Any],
    *,
    expected_ok: bool = True,
) -> Any:
    """Assert pilot action outcome matches ``expected_ok`` and preserves hash when rejected."""
    from quorune.record import authoritative_state_hash

    before = authoritative_state_hash(game.state)
    result = game.act(f"pilot:{seat}", command)
    test_case.assertEqual(expected_ok, result.ok, result.summary)
    if not expected_ok:
        test_case.assertEqual(before, authoritative_state_hash(game.state))
    return result


def assert_rejected_action_preserves_state_hash(
    test_case: Any,
    session: Any,
    actor: str,
    command: Mapping[str, Any],
    *,
    state: Any = None,
) -> Any:
    """Assert session.act(actor, command) fails without changing authoritative_state_hash."""
    from quorune.record import authoritative_state_hash

    before_state = session.state if state is None else state
    before = authoritative_state_hash(before_state)
    result = session.act(actor, command)
    test_case.assertFalse(result.ok)
    # Re-read session.state after act(): engine.transaction() rolls back by
    # replacing engine.state with the pre-action snapshot, leaving any cached
    # reference pointing at the discarded mutated GameState.
    after_state = session.state if state is None else state
    test_case.assertEqual(before, authoritative_state_hash(after_state))
    return result


def assert_fixture_replay_matches_state_hash(
    test_case: Any,
    session: Any,
    fixture_name: str,
    *,
    state: Any = None,
) -> dict[str, Any]:
    """Assert saved fixture replay matches the current authoritative_state_hash."""
    from quorune.record import authoritative_state_hash

    try:
        from common import assert_saved_fixture_replay
    except ImportError:
        from tests.common import assert_saved_fixture_replay

    target_state = session.state if state is None else state
    expected_hash = authoritative_state_hash(target_state)
    replay = assert_saved_fixture_replay(test_case, session, fixture_name)
    test_case.assertEqual(expected_hash, replay["final_state_hash"])
    return replay


def assert_state_dict_roundtrip_hash(
    test_case: Any,
    session: Any,
) -> None:
    """Assert session.engine.state preserves authoritative_state_hash across to_dict/from_dict."""
    from quorune.record import authoritative_state_hash

    before_hash = authoritative_state_hash(session.engine.state)
    restored = GameState.from_dict(session.engine.state.to_dict())
    test_case.assertEqual(before_hash, authoritative_state_hash(restored))


def _substitute_choice_owner(owner):
    from dataclasses import fields

    substitute = type("SubstituteHandler", (type(owner),), {})
    return substitute(**{field.name: getattr(owner, field.name) for field in fields(owner) if field.init})


def assert_trigger_choice_owner(test, name, ability, operation, handler_id, capabilities):
    """Require one exact typed choice and leave other optional results alone."""
    from quorune.card_programs.runtime_requirements import exact_choice_handler_type
    from quorune.semantic_choices.registry import trigger_choice_factory

    for other in ({"op": "offer_optional_effect", "player": "$controller", "effects": []},
                  {"op": "connive", "card": "$source", "player": "$controller",
                   "spec": {"schema_version": 1, "count": 1}},
                  {"op": "offer_optional_counter_placement", "player": "$controller", "effect": {}}):
        test.assertIsNone(trigger_choice_factory(other))
        test.assertIsNone(exact_choice_handler_type(other))
    from quorune.connive import FixedConniveSpec, connive_effect

    single = connive_effect(FixedConniveSpec(), card="$target.0", player="$target.current_controller.0")
    test.assertIsNone(exact_choice_handler_type(single, instructions=(single,)))
    assert_current_choice_owner(test, name, ability, operation, handler_id, capabilities)


def assert_current_choice_owner(test, name, ability_id, operation, handler_id, capabilities):
    """Exercise dispatch and continuation ownership on cold and warm production bindings."""
    from dataclasses import replace
    from unittest.mock import patch

    from quorune.card_programs import binding
    from quorune.card_programs.runtime_requirements import deck_requirement_snapshot, needs_live_choice_binding
    from quorune.semantic_choices.defaults import default_semantic_choice_registry
    from quorune.semantic_choices.registry import SemanticChoiceRegistry
    from quorune.semantic_runtime import SemanticHandlerRegistry
    from test_controller_creature_keyword_absence import register_card

    registry = test.registry
    ready, semantics = register_card(test.db, registry, name)
    test.assertTrue(ready["strict_capability_ready"], ready["blockers"])
    record = test.db.lookup(name, fuzzy=False)
    programs = list(semantics.programs_for_oracle(record.oracle_id))
    program, = (p for p in programs if p.ability_id == ability_id)
    effect, = (e for e in program.effects if e["op"] == operation)
    test.assertTrue(needs_live_choice_binding(effect, instructions=program.effects))
    expected = {"handler_id": handler_id, "schema_version": 1, "operation": operation,
                "capability_dependencies": list(capabilities)}
    profile = "commander_review"
    lookup = "quorune.semantic_choices.defaults.default_semantic_choice_registry"
    live = default_semantic_choice_registry()
    owner = live.handler_for_operation(operation)
    siblings = tuple(live.handler_for_operation(op) for op in live.operations if op != operation)

    def bind(target):
        return binding.bind_semantic_program_runtime(target, capability_registry=registry, profile=profile)

    def provenance():
        return binding.semantic_program_execution_provenance(
            program, None, capability_registry=registry, profile=profile)

    def denied():
        result = bind(program)
        test.assertFalse(result["strict"])
        test.assertTrue(any(b.startswith("runtime_choice_owner:" + operation + ":")
                            for b in result["blockers"]), result)
        test.assertNotIn(operation, [h["operation"] for h in result["semantic_handlers"]])
        test.assertNotIn(operation, result["unregistered_legacy_operations"])
        receipt = provenance()
        test.assertEqual(result["fingerprint"], receipt["runtime_binding_fingerprint"])
        test.assertNotIn(handler_id, receipt["semantic_handler_ids"])

    with patch(lookup, return_value=SemanticChoiceRegistry().freeze()):
        denied()

    with binding.deck_component_binding_snapshot(), deck_requirement_snapshot():
        actual = bind(program)
        test.assertTrue(actual["strict"], actual["blockers"])
        test.assertEqual([expected], [h for h in actual["semantic_handlers"] if h["operation"] == operation])
        test.assertEqual([], actual["unregistered_legacy_operations"])
        test.assertEqual(set(program.capability_dependencies), set(actual["required_registered_capabilities"]))
        warm = provenance()
        test.assertIn(handler_id, warm["semantic_handler_ids"])
        test.assertEqual(actual["fingerprint"], warm["runtime_binding_fingerprint"])
        missing = capabilities[0]
        kept = tuple(dep for dep in program.capability_dependencies if dep != missing)
        closure = registry.closure(kept, profile=profile)
        test.assertTrue(closure.trusted, closure.blockers)
        stripped = replace(program, capability_dependencies=kept, capability_closure=closure.to_dict(),
                           provenance={**program.provenance, "capability_closure_fingerprint": closure.fingerprint})
        result = bind(stripped)
        test.assertFalse(result["strict"])
        test.assertIn("capability:undeclared_runtime_dependency:" + missing, result["blockers"])
        test.assertNotIn("capability:closure_binding_mismatch", result["blockers"])
        with patch(lookup, return_value=SemanticChoiceRegistry().freeze()):
            test.assertTrue(any(b.startswith("runtime_choice_owner:" + operation + ":")
                                for b in bind(stripped)["blockers"]))
        split = SemanticChoiceRegistry((*siblings, owner))
        del split._by_id[owner.handler_id]
        alternate = _substitute_choice_owner(owner)
        for variant, replacement in (
            ("absent", SemanticChoiceRegistry(siblings)),
            ("wrong_type", SemanticChoiceRegistry((*siblings, alternate,))),
            ("wrong_id", SemanticChoiceRegistry((*siblings, replace(owner, handler_id="choice.substitute.v1"),))),
            ("wrong_schema", SemanticChoiceRegistry((*siblings, replace(owner, schema_version=2),))),
            ("missing_capability", SemanticChoiceRegistry((*siblings, replace(owner, capability_dependencies=()),))),
            ("missing_continuation", split),
        ):
            with test.subTest(variant=variant), patch(lookup, return_value=replacement.freeze()):
                denied()
                for sibling in programs:
                    if sibling is not program:
                        test.assertTrue(bind(sibling)["strict"])
        real = binding.default_semantic_handler_registry()
        shadow = SemanticHandlerRegistry()
        with patch.object(shadow, "describe", side_effect=lambda op: expected if op == operation else real.describe(op)), \
                patch.object(binding, "default_semantic_handler_registry", return_value=shadow):
            denied()
        test.assertEqual(actual, bind(program))
        test.assertEqual(warm, provenance())


def assert_linked_choice_dispatch(test, game, operation, payment, decline):
    """Exercise the actual engine lookup while leaving the binding registry pristine."""
    from copy import deepcopy
    from dataclasses import replace
    from unittest.mock import patch

    from quorune.record import authoritative_state_hash
    from quorune.semantic_choices import defaults, engine_coordination
    from quorune.semantic_choices.registry import SemanticChoiceRegistry

    live = defaults.default_semantic_choice_registry()
    owner = live.handler_for_operation(operation)
    equal = replace(owner)
    test.assertEqual(owner, equal)
    test.assertIsNot(owner, equal)
    substitute = type("Substitute", (type(owner),), {})()
    stale = replace(owner, capability_dependencies=())

    def damaged(by_operation, by_id):
        result = SemanticChoiceRegistry(live.handler_for_operation(op) for op in live.operations)
        result._by_operation[operation] = by_operation
        result._by_id[owner.handler_id] = by_id
        return result.freeze()

    variants = {
        "subclass": damaged(substitute, substitute),
        "split_id": damaged(owner, equal),
        "split_operation": damaged(equal, owner),
        "stale": damaged(stale, stale),
    }
    lookup = "default_semantic_choice_registry"
    command = {"action_id": "pass"}
    # Stop at the pass that would prepare the choice, before the callback runs.
    with patch.object(engine_coordination, lookup, return_value=variants["subclass"]):
        for _ in range(12):
            test.assertEqual("priority", game.state.pending_decision.kind)
            actor, = game.pending_principals()
            before = authoritative_state_hash(game.state)
            result = game.act(actor, command)
            if not result.ok:
                test.assertIn("Choice owner differs", result.summary)
                test.assertEqual(before, authoritative_state_hash(game.state))
                break
        else:
            test.fail("Did not reach linked choice preparation")
    for name, registry in variants.items():
        with test.subTest(prepare=name), patch.object(engine_coordination, lookup, return_value=registry):
            rejected = assert_rejected_action_preserves_state_hash(test, game, actor, command)
            test.assertIn("Choice owner differs", rejected.summary)
    test.assertEqual("semantic.choice", test.resolve(game).kind)
    restored = test.replay(game, load=True)
    saved = deepcopy(restored.state.pending_decision.continuation)
    count = len(restored.commands)
    for name, registry in variants.items():
        for answer in (payment, decline):
            with test.subTest(resume=name, answer=answer), patch.object(engine_coordination, lookup, return_value=registry):
                test.assertIs(live, defaults.default_semantic_choice_registry())
                rejected = assert_rejected_action_preserves_state_hash(
                    test, restored, "pilot:A", {"action_id": "choose", **deepcopy(answer)},
                )
                test.assertIn("Choice owner differs", rejected.summary)
                test.assertEqual(count, len(restored.commands))
                test.assertEqual(saved, restored.state.pending_decision.continuation)
    with patch.object(defaults, lookup, return_value=variants["split_id"]):
        test.assertIs(live, engine_coordination.default_semantic_choice_registry())
        assert_rejected_action_preserves_state_hash(
            test, restored, "pilot:A", {"action_id": "choose", **deepcopy(decline)},
        )
        test.assertEqual(saved, restored.state.pending_decision.continuation)
    for session in (game, restored):
        accepted = session.act("pilot:A", {"action_id": "choose", **deepcopy(payment)})
        test.assertTrue(accepted.ok, accepted.summary)
    test.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
    return restored

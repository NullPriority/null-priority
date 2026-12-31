from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .architecture_cli import (
    configure_architecture_commands,
    run_architecture_command,
)
from .arena import (
    CodexThreadRegistry,
    CoordinatorTools,
    PilotInvocationIdentity,
    SeatScopedPilotTools,
    primary_session_prompt,
    run_pilot_mcp_stdio,
)
from .card_programs import CARD_PROGRAM_OPERATIONS, execute_card_operation
from .carddb import CardDatabase
from .cli_parser import (
    _CLI_DESCRIPTION,
    _configure_contributor_tooling_parsers,
    _configure_oracle_subcommands,
    build_parser,
)
from .cli_scripted import (
    _provider_from_spec,
    _scripted_cast_option,
    _scripted_cast_payment,
    _scripted_choice,
    _scripted_rules_order_choice,
)
from .codex_cli import CodexCliArenaRunner, CodexExecClient
from .model import GameConfig
from .oracle_ir import ORACLE_OPERATIONS, execute_oracle_operation
from .pilot import (
    ManualJsonPilot,
    PilotMemory,
    ScriptedPilot,
    SequentialPilotRunner,
    SubprocessJsonPilot,
)
from .preflight import semantic_preflight
from .record import (
    finalize_record,
    inspect_game,
    migrate_v2_game,
    refresh_record,
    replay_record,
    verify_record_integrity,
)
from .report import review_markdown
from .reusable_pieces import execute_reusable_piece_operation
from .review_artifacts import write_review_artifacts
from .rules_corpus import (
    CORPUS_OPERATIONS,
    RulesCorpusError,
    execute_rules_corpus_operation,
)
from .session import CommanderSession
from .util import stable_json


_ORACLE_COMMAND = "oracle"


def _seat_values(values: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for value in values:
        if "=" not in value:
            raise argparse.ArgumentTypeError(
                "Seat values use SEAT=PATH_OR_MOXFIELD_URL"
            )
        seat, source = value.split("=", 1)
        result[seat.strip()] = source.strip()
    return result


def _load(db_path: str, game_dir: str) -> tuple[CardDatabase, CommanderSession]:
    db = CardDatabase(db_path)
    session = CommanderSession.load(
        db,
        game_dir,
        semantics_path=Path(game_dir) / "semantics.json",
    )
    return db, session


def _run_oracle_command(args: argparse.Namespace) -> int:
    card = args.card
    if isinstance(card, list):
        if args.oracle_cmd not in {"parse", "explain"} and card:
            raise SystemExit(
                f"{_ORACLE_COMMAND} {args.oracle_cmd} does not accept a card name"
            )
        if len(card) > 1:
            raise SystemExit(
                f"{_ORACLE_COMMAND} parse/explain accept exactly one card name"
            )
        card = card[0] if card else None
    try:
        value = execute_oracle_operation(
            args.oracle_cmd,
            db_path=args.db,
            card=card,
            commander_legal_only=args.commander_legal_only,
            limit=args.limit,
            output=args.output,
            capability_profile=args.profile,
        )
    except (KeyError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    print(stable_json(value))
    return 0


def _run_contributor_tooling_command(args: argparse.Namespace) -> int | None:
    architecture_result = run_architecture_command(args)
    if architecture_result is not None:
        return architecture_result
    if args.cmd not in {"pieces", "card"}:
        return None
    if args.cmd == "card" and args.card_cmd != "pieces":
        return None
    operation = args.pieces_cmd if args.cmd == "pieces" else "card"
    try:
        value = execute_reusable_piece_operation(
            operation,
            root=args.root,
            piece_id=getattr(args, "piece_id", None),
            card=getattr(args, "card", None),
            against=getattr(args, "against", None),
            limit=getattr(args, "limit", 20),
        )
    except (KeyError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    print(stable_json(value))
    return 0


def _run_semantic_preflight_command(args: argparse.Namespace) -> int | None:
    if args.cmd != "semantics" or args.semantics_cmd != "preflight":
        return None
    db = CardDatabase(args.db)
    try:
        result = semantic_preflight(
            db,
            args.deck,
            cache_dir=args.cache_dir,
            force_refresh=args.refresh_decks,
        )
        if args.output:
            Path(args.output).write_text(stable_json(result), encoding="utf-8")
        print(stable_json(result))
    finally:
        db.close()
    return 0


def _build_pilot_identity(args: argparse.Namespace) -> PilotInvocationIdentity:
    return PilotInvocationIdentity(
        provider=args.provider,
        model=args.model,
        reasoning_effort=args.reasoning_effort,
        thread_id=args.thread_id,
        thread_label=args.thread_label,
        parent_session_id=args.parent_session_id,
        provider_invoked=bool(args.provider_invoked),
        provider_identity_verified=bool(args.provider_identity_verified),
        model_identity_verified=bool(args.model_identity_verified),
        model_configured=args.model_configured,
        reasoning_effort_configured=args.reasoning_effort_configured,
    )


def _handle_pilot_mcp(args: argparse.Namespace) -> int:
    if not args.game_dir:
        raise SystemExit("pilot-mcp requires --game-dir or MTG_GAME_DIR")
    tools = SeatScopedPilotTools.open(
        game_dir=args.game_dir,
        db_path=args.db,
        seat=args.seat,
        identity=_build_pilot_identity(args),
    )
    run_pilot_mcp_stdio(tools)
    return 0


def _handle_pilot_tool(args: argparse.Namespace) -> int:
    tools = SeatScopedPilotTools.open(
        game_dir=args.game_dir,
        db_path=args.db,
        seat=args.seat,
        identity=_build_pilot_identity(args),
    )
    if args.operation == "get-task":
        value = tools.get_task()
    elif args.operation == "submit-action":
        if bool(args.json) == bool(args.file):
            raise SystemExit(
                "submit-action requires exactly one of --json or --file"
            )
        response = json.loads(
            args.json
            if args.json
            else Path(args.file).read_text(encoding="utf-8")
        )
        value = tools.submit_action(response)
    elif args.operation == "get-rules":
        value = tools.get_rules(args.ref)
    elif args.operation == "get-profile":
        value = tools.get_profile()
    elif args.operation == "get-memory":
        value = tools.get_memory()
    else:
        if args.text is None:
            raise SystemExit("update-memory requires --text")
        value = tools.update_memory(args.text)
    print(stable_json(value))
    return 0


def _handle_record_lifecycle(args: argparse.Namespace) -> int:
    db = CardDatabase(args.db)
    try:
        if args.cmd == "refresh-record":
            value = refresh_record(args.record, db, verify_replay=False)
        elif args.cmd == "finalize-record":
            value = finalize_record(args.record, db)
        else:
            value = verify_record_integrity(args.record, db)
        print(stable_json(value))
        return 0 if value.get("ok", True) else 2
    finally:
        db.close()


def _handle_arena_lifecycle(args: argparse.Namespace) -> int:
    db = CardDatabase(args.db)
    try:
        if args.arena_cmd == "status":
            value = {
                **inspect_game(args.record),
                "integrity": verify_record_integrity(
                    args.record, db, replay=False
                ),
            }
        elif args.arena_cmd == "finalize":
            value = finalize_record(args.record, db)
        else:
            session = CommanderSession.load(
                db,
                args.record,
                semantics_path=Path(args.record) / "semantics.json",
            )
            if args.arena_cmd == "resume":
                session.resume()
            elif args.arena_cmd == "pause":
                pending = session.state.pending_decision
                session.pause(
                    {
                        "kind": str(args.kind)[:100],
                        "label": str(args.reason)[:500],
                        "decision_id": pending.decision_id if pending else None,
                        "decision_kind": pending.kind if pending else None,
                    }
                )
            else:
                session.abort(args.reason)
            session.save(args.record)
            value = inspect_game(args.record)
        print(stable_json(value))
    finally:
        db.close()
    return 0


def _handle_arena_create(args: argparse.Namespace) -> int:
    sources = _seat_values(args.deck)
    if set(sources) != {"A", "B", "C", "D"}:
        raise SystemExit(
            "arena-create requires exactly A, B, C, and D deck sources"
        )
    output = Path(args.output)
    db = CardDatabase(args.db)
    try:
        session = CommanderSession.from_sources(
            db,
            sources,
            first_player=args.first,
            seed=args.seed,
            cache_dir=args.cache_dir,
            force_refresh=args.refresh_decks,
            semantics_path=output / "semantics.json",
            config=GameConfig(
                seed=args.seed,
                profile="commander_multiplayer",
                auto_pass_empty_priority=True,
                semantic_policy=args.semantic_policy,
            ),
        )
        registry = CodexThreadRegistry()
        for seat in "ABCD":
            registry.register(
                seat=seat,
                thread_label=f"quorune-pilot-{seat.lower()}",
                provider="unavailable",
                model=None,
                reasoning_effort=None,
                thread_id=None,
            )
        session.arena_metadata = registry.metadata()
        session.save(output)
        prompt = primary_session_prompt(output)
        (output / "PRIMARY_CODEX_PROMPT.md").write_text(
            prompt + "\n", encoding="utf-8"
        )
        print(
            stable_json(
                {
                    "game_id": session.state.game_id,
                    "record": str(output.resolve()),
                    "profile": "commander_review",
                    "pilot_thread_count": 4,
                    "codex_subagent_run": False,
                    "primary_prompt": prompt,
                }
            )
        )
    finally:
        db.close()
    return 0


def _handle_arena_status(args: argparse.Namespace) -> int:
    db, session = _load(args.db, args.game)
    try:
        print(stable_json(CoordinatorTools(session).status()))
    finally:
        db.close()
    return 0


def _handle_arena_codex_run(args: argparse.Namespace) -> int:
    client = CodexExecClient(
        project_root=args.project_root,
        executable=args.codex_executable,
        model=args.model,
        reasoning_effort=args.reasoning_effort,
        service_tier=args.service_tier,
    )
    runner = CodexCliArenaRunner(
        game_dir=args.game,
        db_path=args.db,
        client=client,
        model=args.model,
        reasoning_effort=args.reasoning_effort,
        service_tier=args.service_tier,
        parent_session_id=args.parent_session_id,
        bootstrap_timeout=args.bootstrap_timeout,
        decision_timeout=args.decision_timeout,
        max_retries=args.max_retries,
    )
    result = runner.run(
        through_turn=args.through_turn,
        max_invocations=args.max_invocations,
        verify_replay=not args.no_replay_verify,
    )
    print(stable_json(result))
    return 0


def _handle_coordinator_tool(args: argparse.Namespace) -> int:
    db, session = _load(args.db, args.game)
    try:
        coordinator = CoordinatorTools(session)
        if args.operation == "status":
            if args.json:
                raise SystemExit("status does not accept --json")
            value = coordinator.status()
        elif args.operation == "get-arbiter-task":
            if args.json:
                raise SystemExit("get-arbiter-task does not accept --json")
            value = coordinator.get_arbiter_task()
        else:
            if not args.json:
                raise SystemExit("submit-arbiter requires --json")
            value = coordinator.submit_arbiter(json.loads(args.json))
            if value.get("accepted"):
                session.save(args.game)
        print(stable_json(value))
    finally:
        db.close()
    return 0


def _handle_card_command(args: argparse.Namespace) -> int:
    try:
        value = execute_card_operation(
            args.card_cmd,
            db_path=args.db,
            card=getattr(args, "card", None),
            profile=args.profile,
            against=getattr(args, "against", None),
            commander_legal_only=getattr(args, "commander_legal_only", False),
            limit=getattr(args, "limit", None),
            output=args.output,
        )
    except (KeyError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    print(stable_json(value))
    return 0


def _handle_inspect_decisions(args: argparse.Namespace) -> int:
    path = Path(args.record) / "decisions.jsonl"
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    print(stable_json({"record": args.record, "decisions": rows}))
    return 0


def _handle_inspect_semantics(args: argparse.Namespace) -> int:
    record = Path(args.record)
    registry_path = record / "semantics.json"
    from .semantics import SemanticRegistry

    registry = SemanticRegistry(registry_path)
    review_path = record / "review.json"
    review = (
        json.loads(review_path.read_text(encoding="utf-8"))
        if review_path.exists()
        else {}
    )
    print(
        stable_json(
            {
                "record": args.record,
                "programs": [
                    program.to_dict() for program in registry.programs()
                ],
                "coverage": review.get("semantic_coverage"),
            }
        )
    )
    return 0


def _handle_rules_corpus(args: argparse.Namespace) -> int:
    try:
        value = execute_rules_corpus_operation(
            args.cards[0],
            root=args.root,
            cache_dir=args.cache_dir,
            source_file=args.source_file,
            source_url=args.source_url,
            against=args.against,
            limit=args.limit,
            output=args.output,
            card_db_path=args.db,
        )
    except RulesCorpusError as exc:
        raise SystemExit(str(exc)) from exc
    print(value if isinstance(value, str) else stable_json(value))
    return 0 if not isinstance(value, dict) or value.get("ok", True) else 2


def _load_or_create_pilot_session(
    db: CardDatabase,
    output: Path,
    args: argparse.Namespace,
) -> CommanderSession:
    if (output / "manifest.json").exists():
        return CommanderSession.load(
            db, output, semantics_path=output / "semantics.json"
        )
    sources = _seat_values(args.deck)
    effective_profile = (
        "commander_multiplayer"
        if args.profile == "commander_review"
        else args.profile
    )
    config = GameConfig(
        seed=args.seed,
        profile=effective_profile,
        trace_level="standard",
    )
    return CommanderSession.from_sources(
        db,
        sources,
        first_player=args.first or next(iter(sources)),
        seed=args.seed,
        cache_dir=args.cache_dir,
        force_refresh=args.refresh_decks,
        semantics_path=output / "semantics.json",
        config=config,
    )


def _save_pilot_memories(
    memories_path: Path,
    memories: dict[str, PilotMemory],
) -> None:
    memories_path.write_text(
        stable_json(
            {
                principal: memory.to_dict()
                for principal, memory in memories.items()
            }
        ),
        encoding="utf-8",
    )


def _write_pilot_benchmark(
    session: CommanderSession,
    output: Path,
    runner: SequentialPilotRunner,
) -> dict[str, Any]:
    benchmark = {
        "schema_version": 1,
        "game_id": session.state.game_id,
        "through_turn_sequence": session.state.turn_sequence,
        "provider_segment": runner.metrics.to_dict(),
        "notes": {
            "observed_tokens": (
                "Provider-reported only; null when the adapter supplied no usage."
            ),
            "estimated_tokens": (
                "Compact packet/response character estimates; never labeled observed."
            ),
            "resume_scope": (
                "Provider-segment packet metrics cover this pilot-run invocation; "
                "review.json derives durable decision/provider totals across the record."
            ),
        },
    }
    (output / "call-benchmark.json").write_text(
        stable_json(benchmark), encoding="utf-8"
    )
    return benchmark


def _handle_pilot_run(args: argparse.Namespace) -> int:
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    db = CardDatabase(args.db)
    try:
        session = _load_or_create_pilot_session(db, output, args)
        specs = _seat_values(args.pilot)
        providers = {
            f"pilot:{seat}": _provider_from_spec(spec, output, seat)
            for seat, spec in specs.items()
        }
        arbiter = ScriptedPilot(
            chooser=_scripted_choice,
            implementation_id="provisional-arbiter-v1",
        )
        memories_path = output / "pilot-memory.json"
        memories = (
            {
                principal: PilotMemory.from_dict(value)
                for principal, value in json.loads(
                    memories_path.read_text(encoding="utf-8")
                ).items()
            }
            if memories_path.exists()
            else {}
        )
        runner = SequentialPilotRunner(
            session,
            providers,
            arbiter=arbiter,
            memories=memories,
        )
        invocations = 0
        while (
            not session.state.game_over
            and session.state.turn_sequence < args.through_turn
            and invocations < args.max_invocations
        ):
            if not runner.step():
                break
            invocations += 1
            _save_pilot_memories(memories_path, runner.memories)
            session.save(output)
        _save_pilot_memories(memories_path, runner.memories)
        session.save(output)
        benchmark = _write_pilot_benchmark(session, output, runner)
        # Include the benchmark file in the stable record-size review.
        session.save(output)
        print(
            stable_json(
                {
                    "game_id": session.state.game_id,
                    "record": str(output),
                    "turn_sequence": session.state.turn_sequence,
                    "game_over": session.state.game_over,
                    "pending": session.pending_principals(),
                    "metrics": benchmark["provider_segment"],
                }
            )
        )
    finally:
        db.close()
    return 0


def _handle_inspect_game(args: argparse.Namespace) -> int:
    result = inspect_game(args.path)
    print(
        stable_json(result)
        if args.pretty
        else json.dumps(result, separators=(",", ":"), ensure_ascii=False)
    )
    return 0


def _handle_migrate_record(args: argparse.Namespace) -> int:
    db = CardDatabase(args.db)
    try:
        manifest = migrate_v2_game(
            args.game_json,
            args.output,
            db,
            trace_level=args.trace_level,
            semantics_path=Path(args.output) / "semantics.json",
        )
        session = CommanderSession.load(
            db,
            args.output,
            semantics_path=Path(args.output) / "semantics.json",
        )
        write_review_artifacts(
            args.output,
            session.engine,
            decisions=session.decisions,
            manifest=manifest,
        )
        print(stable_json(inspect_game(args.output)))
    finally:
        db.close()
    return 0


def _handle_replay(args: argparse.Namespace) -> int:
    db = CardDatabase(args.db)
    try:
        if args.verify:
            refreshed = refresh_record(args.record, db, verify_replay=True)
            result = dict(refreshed["replay_result"] or {})
        else:
            result = replay_record(
                args.record,
                db,
                semantics_path=Path(args.record) / "semantics.json",
                verify=False,
            )
        print(stable_json(result))
        return 0 if result["ok"] else 2
    finally:
        db.close()


def _handle_new_or_duel(args: argparse.Namespace) -> int:
    if args.cmd == "duel":
        sources = {"A": args.deck_a, "B": args.deck_b}
        commanders: dict[str, str] = {}
    else:
        sources = _seat_values(args.seat)
        commanders = _seat_values(args.commander)
    if not 2 <= len(sources) <= 6:
        raise SystemExit(
            "Supply 2-6 --seat arguments; four is the Commander default"
        )
    db = CardDatabase(args.db)
    try:
        config = GameConfig(
            seed=args.seed,
            profile=args.profile,
            trace_level=args.trace_level,
        )
        session = CommanderSession.from_sources(
            db,
            sources,
            commanders=commanders,
            first_player=args.first or next(iter(sources)),
            seed=args.seed,
            cache_dir=args.cache_dir,
            force_refresh=args.refresh_decks,
            semantics_path=Path(args.out) / "semantics.json",
            config=config,
        )
        session.save(args.out)
        print(
            stable_json(
                {
                    "game_id": session.state.game_id,
                    "dir": args.out,
                    "decks": session.state.deck_names,
                    "pending": session.pending_principals(),
                }
            )
        )
    finally:
        db.close()
    return 0


def _handle_session_command(args: argparse.Namespace) -> int:
    if args.cmd == "rules" and (not args.db or not args.game):
        raise SystemExit(
            "Card rules lookup requires --db and --game; corpus operations "
            "use `simctl rules <operation>`"
        )
    game_path = (args.game or args.record) if args.cmd == "report" else args.game
    if not game_path:
        raise SystemExit(
            "report requires a record directory (positional or --game)"
        )
    db, session = _load(args.db, game_path)
    try:
        if args.cmd == "task":
            packet = (
                session.packet(args.principal, full=args.full)
                if args.principal
                else session.next_task(full=args.full)
            )
            session.save(game_path)
            print(
                stable_json(packet)
                if args.pretty
                else json.dumps(
                    packet, separators=(",", ":"), ensure_ascii=False
                )
            )
        elif args.cmd == "act":
            raw = (
                Path(args.file).read_text(encoding="utf-8")
                if args.file
                else args.json
            )
            response: dict[str, Any] = json.loads(raw)
            result = session.act(args.principal, response)
            session.save(game_path)
            print(
                stable_json(
                    {
                        "ok": result.ok,
                        "summary": result.summary,
                        "events": result.event_ids,
                        "pending": session.pending_principals(),
                    }
                )
            )
            return 0 if result.ok else 2
        elif args.cmd == "rules":
            print(session.rules(args.cards))
        elif args.cmd == "report":
            manifest_path = Path(game_path) / "manifest.json"
            manifest = (
                json.loads(manifest_path.read_text(encoding="utf-8"))
                if manifest_path.exists()
                else None
            )
            review = write_review_artifacts(
                game_path,
                session.engine,
                decisions=session.decisions,
                manifest=manifest,
            )
            print(review_markdown(review), end="")
    finally:
        db.close()
    return 0


def _program_name(executable: str) -> str:
    name = Path(executable).stem.lower()
    if name == "__main__":
        return "quorune"
    return name if name in {"quorune", "null-priority"} else "simctl"


_COMMAND_HANDLERS = {
    "pilot-mcp": _handle_pilot_mcp,
    "pilot-tool": _handle_pilot_tool,
    "refresh-record": _handle_record_lifecycle,
    "finalize-record": _handle_record_lifecycle,
    "verify-record": _handle_record_lifecycle,
    "arena": _handle_arena_lifecycle,
    "arena-create": _handle_arena_create,
    "arena-status": _handle_arena_status,
    "arena-codex-run": _handle_arena_codex_run,
    "coordinator-tool": _handle_coordinator_tool,
    "oracle": _run_oracle_command,
    "card": _handle_card_command,
    "inspect-decisions": _handle_inspect_decisions,
    "inspect-semantics": _handle_inspect_semantics,
    "pilot-run": _handle_pilot_run,
    "inspect-game": _handle_inspect_game,
    "migrate-record": _handle_migrate_record,
    "replay": _handle_replay,
    "new": _handle_new_or_duel,
    "duel": _handle_new_or_duel,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser(prog=_program_name(sys.argv[0])).parse_args(argv)
    semantic_preflight_result = _run_semantic_preflight_command(args)
    if semantic_preflight_result is not None:
        return semantic_preflight_result
    reusable_piece_result = _run_contributor_tooling_command(args)
    if reusable_piece_result is not None:
        return reusable_piece_result
    if (
        args.cmd == "rules"
        and len(args.cards) == 1
        and args.cards[0] in CORPUS_OPERATIONS
        and not args.game
    ):
        return _handle_rules_corpus(args)
    handler = _COMMAND_HANDLERS.get(args.cmd)
    if handler is not None:
        return handler(args)
    return _handle_session_command(args)


if __name__ == "__main__":
    raise SystemExit(main())

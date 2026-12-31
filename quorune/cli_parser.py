from __future__ import annotations

import argparse
import os
from typing import Any

from .architecture_cli import configure_architecture_commands
from .card_programs import CARD_PROGRAM_OPERATIONS
from .oracle_ir import ORACLE_OPERATIONS


_CLI_DESCRIPTION = (
    "Operate the Null Priority rules, replay, and local-match toolchain."
)
_DEFAULT_DB_PATH = "data/scryfall-20260728-compact.sqlite3"


def _add_pilot_identity_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--seat", required=True)
    parser.add_argument("--provider", default="codex_subagent")
    parser.add_argument("--model")
    parser.add_argument("--reasoning-effort")
    parser.add_argument("--thread-id")
    parser.add_argument("--thread-label")
    parser.add_argument("--parent-session-id")
    parser.add_argument("--provider-invoked", action="store_true")
    parser.add_argument(
        "--provider-identity-verified", action="store_true"
    )
    parser.add_argument(
        "--model-identity-verified", action="store_true"
    )
    parser.add_argument("--model-configured")
    parser.add_argument("--reasoning-effort-configured")


def _configure_oracle_subcommands(oracle_sub: Any) -> None:
    for operation in sorted(ORACLE_OPERATIONS):
        child = oracle_sub.add_parser(operation)
        child.add_argument(
            "card",
            nargs=("?" if operation in {"parse", "explain"} else "*"),
        )
        child.add_argument("--db", default=_DEFAULT_DB_PATH)
        child.add_argument("--commander-legal-only", action="store_true")
        child.add_argument(
            "--profile",
            choices=("traditional", "commander_duel", "commander_review"),
            default="traditional",
            help="Bind generic Oracle IR to the trusted rules capability profile",
        )
        child.add_argument("--limit", type=int)
        child.add_argument("--output")


def _configure_card_program_parser(sub: Any) -> None:
    card_program = sub.add_parser(
        "card",
        help="Compile and audit canonical CardProgram V2 artifacts",
    )
    card_program_sub = card_program.add_subparsers(
        dest="card_cmd",
        required=True,
    )
    for operation in sorted({*CARD_PROGRAM_OPERATIONS, "pieces"}):
        child = card_program_sub.add_parser(operation)
        if operation == "pieces":
            child.add_argument("card")
            child.add_argument("--root", default=".")
            continue
        if operation in {
            "compile",
            "explain",
            "audit",
            "diff",
            "trust-closure",
        }:
            child.add_argument("card")
        child.add_argument("--db", default=_DEFAULT_DB_PATH)
        child.add_argument(
            "--profile",
            choices=("traditional", "commander_duel", "commander_review"),
            default="traditional",
        )
        if operation == "diff":
            child.add_argument("--against", required=True)
        if operation == "coverage":
            child.add_argument("--commander-legal-only", action="store_true")
            child.add_argument("--limit", type=int)
        child.add_argument("--output")


def _configure_pieces_parser(sub: Any) -> None:
    pieces = sub.add_parser(
        "pieces",
        help="Inspect the pinned reusable rules-piece inventory",
    )
    pieces_sub = pieces.add_subparsers(
        dest="pieces_cmd",
        required=True,
    )
    for operation in (
        "inventory",
        "coverage",
        "show",
        "cards",
        "blockers",
        "interactions",
        "diff",
        "next",
    ):
        child = pieces_sub.add_parser(operation)
        if operation in {"show", "cards", "blockers", "interactions"}:
            child.add_argument("piece_id")
        if operation == "diff":
            child.add_argument("--against")
        child.add_argument("--root", default=".")
        child.add_argument("--limit", type=int, default=20)


def _configure_contributor_tooling_parsers(sub: Any) -> None:
    _configure_card_program_parser(sub)
    _configure_pieces_parser(sub)
    configure_architecture_commands(sub)


def _configure_match_parsers(sub: Any) -> None:
    new = sub.add_parser("new", help="Create a persistent multiplayer game")
    new.add_argument("--db", required=True)
    new.add_argument("--seat", action="append", required=True, help="SEAT=deck.txt or public Moxfield URL")
    new.add_argument("--commander", action="append", default=[], help="SEAT=Commander Name when a text list lacks a section")
    new.add_argument("--first")
    new.add_argument("--seed", type=int)
    new.add_argument("--out", required=True)
    new.add_argument("--cache-dir")
    new.add_argument("--refresh-decks", action="store_true")
    new.add_argument("--profile", choices=("commander_duel", "commander_multiplayer", "auto"), default="auto")
    new.add_argument("--trace-level", choices=("minimal", "standard", "debug"), default="standard")

    duel = sub.add_parser("duel", help="Create a two-player Commander game from two deck sources")
    duel.add_argument("--db", required=True)
    duel.add_argument("--first", choices=("A", "B"), default="A")
    duel.add_argument("--seed", type=int)
    duel.add_argument("--out", required=True)
    duel.add_argument("--cache-dir")
    duel.add_argument("--refresh-decks", action="store_true")
    duel.add_argument("--profile", choices=("commander_duel", "auto"), default="commander_duel")
    duel.add_argument("--trace-level", choices=("minimal", "standard", "debug"), default="standard")
    duel.add_argument("deck_a", help="Seat A deck file, Moxfield URL, or public deck id")
    duel.add_argument("deck_b", help="Seat B deck file, Moxfield URL, or public deck id")

    task = sub.add_parser("task", help="Emit the next compact permission-scoped packet")
    task.add_argument("--db", required=True)
    task.add_argument("--game", required=True)
    task.add_argument("--principal", help="Observe a specific principal instead of the next pending actor")
    task.add_argument("--full", action="store_true")
    task.add_argument("--pretty", action="store_true")

    act = sub.add_parser("act", help="Submit one compact JSON action")
    act.add_argument("--db", required=True)
    act.add_argument("--game", required=True)
    act.add_argument("--principal", required=True)
    action_group = act.add_mutually_exclusive_group(required=True)
    action_group.add_argument("--json")
    action_group.add_argument("--file")

    rules = sub.add_parser(
        "rules",
        help=(
            "Read seat-visible Oracle/rulings or manage the pinned "
            "Comprehensive Rules corpus"
        ),
    )
    rules.add_argument("--db")
    rules.add_argument("--game")
    rules.add_argument(
        "cards",
        nargs="+",
        help=(
            "Card names/refs, or one of: sync, inventory, diff, coverage, "
            "conformance, queue, next, verify, report"
        ),
    )
    rules.add_argument(
        "--root",
        default=".",
        help="Repository/output root containing rules/ and coverage/",
    )
    rules.add_argument("--cache-dir")
    rules.add_argument(
        "--source-file",
        help="Parse a local CR TXT fixture instead of downloading",
    )
    rules.add_argument(
        "--source-url",
        help="Explicit official Wizards HTTPS TXT URL",
    )
    rules.add_argument(
        "--against",
        help="Prior corpus root for rules diff",
    )
    rules.add_argument("--limit", type=int, default=20)
    rules.add_argument("--output")


def _configure_record_parsers(sub: Any) -> None:
    report = sub.add_parser("report", help="Produce the derived Game Record review")
    report.add_argument("--db", required=True)
    report.add_argument("--game")
    report.add_argument("record", nargs="?")

    inspect = sub.add_parser("inspect-game", help="Inspect a v2 game.json or v3 record directory")
    inspect.add_argument("path")
    inspect.add_argument("--pretty", action="store_true")

    migrate = sub.add_parser("migrate-record", help="Migrate a legacy game.json to Game Record v3")
    migrate.add_argument("game_json")
    migrate.add_argument("--output", "--out", required=True)
    migrate.add_argument("--db", required=True)
    migrate.add_argument("--trace-level", choices=("minimal", "standard", "debug"), default="standard")

    replay = sub.add_parser("replay", help="Replay and verify a Game Record v3 directory")
    replay.add_argument("record")
    replay.add_argument("--db", required=True)
    replay.add_argument("--verify", action="store_true")


def _configure_semantics_and_oracle_parsers(sub: Any) -> None:
    semantics = sub.add_parser("semantics", help="Inspect semantic coverage")
    semantics_sub = semantics.add_subparsers(dest="semantics_cmd", required=True)
    preflight = semantics_sub.add_parser(
        "preflight", help="Preflight a deck or public Moxfield URL"
    )
    preflight.add_argument("deck")
    preflight.add_argument("--db", default=_DEFAULT_DB_PATH)
    preflight.add_argument("--cache-dir")
    preflight.add_argument("--refresh-decks", action="store_true")
    preflight.add_argument(
        "--profile",
        choices=("traditional", "commander_duel", "commander_review"),
        default="commander_review",
    )
    preflight.add_argument("--output")

    oracle = sub.add_parser(
        "oracle",
        help=(
            "Compile pinned Oracle text into typed IR and inspect "
            "fail-closed residual coverage"
        ),
    )
    oracle_sub = oracle.add_subparsers(dest="oracle_cmd", required=True)
    _configure_oracle_subcommands(oracle_sub)


def _configure_pilot_parsers(sub: Any) -> None:
    pilot_run = sub.add_parser(
        "pilot-run", help="Create or resume a provider-piloted native v3 run"
    )
    pilot_run.add_argument("--db", default=_DEFAULT_DB_PATH)
    pilot_run.add_argument("--profile", choices=("commander_duel", "commander_multiplayer", "commander_review", "auto"), default="auto")
    pilot_run.add_argument("--deck", action="append", required=True)
    pilot_run.add_argument("--pilot", action="append", required=True)
    pilot_run.add_argument("--output", required=True)
    pilot_run.add_argument("--cache-dir")
    pilot_run.add_argument("--refresh-decks", action="store_true")
    pilot_run.add_argument("--first")
    pilot_run.add_argument("--seed", type=int)
    pilot_run.add_argument("--through-turn", type=int, default=8)
    pilot_run.add_argument("--max-invocations", type=int, default=200)

    inspect_decisions = sub.add_parser(
        "inspect-decisions", help="Inspect a record's durable decision audit"
    )
    inspect_decisions.add_argument("record")

    inspect_semantics = sub.add_parser(
        "inspect-semantics", help="Inspect semantic programs and review coverage"
    )
    inspect_semantics.add_argument("record")

    pilot_mcp = sub.add_parser(
        "pilot-mcp",
        help="Run a fixed-seat MCP server without exposing authoritative state",
    )
    pilot_mcp.add_argument("--db", default=_DEFAULT_DB_PATH)
    pilot_mcp.add_argument(
        "--game-dir", default=os.environ.get("MTG_GAME_DIR")
    )
    _add_pilot_identity_arguments(pilot_mcp)

    pilot_tool = sub.add_parser(
        "pilot-tool",
        help="Invoke one fixed-seat pilot tool for local Codex orchestration",
    )
    pilot_tool.add_argument("--db", default=_DEFAULT_DB_PATH)
    pilot_tool.add_argument("--game-dir", required=True)
    _add_pilot_identity_arguments(pilot_tool)
    pilot_tool.add_argument(
        "operation",
        choices=(
            "get-task",
            "submit-action",
            "get-rules",
            "get-profile",
            "get-memory",
            "update-memory",
        ),
    )
    pilot_tool.add_argument("--json")
    pilot_tool.add_argument("--file")
    pilot_tool.add_argument("--ref", action="append", default=[])
    pilot_tool.add_argument("--text")


def _configure_arena_parsers(sub: Any) -> None:
    arena_create = sub.add_parser(
        "arena-create",
        help="Create a four-seat commander_review record and primary prompt",
    )
    arena_create.add_argument("--db", default=_DEFAULT_DB_PATH)
    arena_create.add_argument("--deck", action="append", required=True)
    arena_create.add_argument("--output", required=True)
    arena_create.add_argument("--cache-dir")
    arena_create.add_argument("--refresh-decks", action="store_true")
    arena_create.add_argument("--first", default="A")
    arena_create.add_argument("--seed", type=int)
    arena_create.add_argument(
        "--semantic-policy",
        choices=("trusted_only", "arbitrate_or_pause"),
        default="trusted_only",
        help=(
            "Semantic execution policy; Commander review arenas default to "
            "trusted_only so a natural game can qualify as operation evidence"
        ),
    )

    arena_status = sub.add_parser(
        "arena-status",
        help="Inspect public coordinator progress without pilot packets",
    )
    arena_status.add_argument("--db", default=_DEFAULT_DB_PATH)
    arena_status.add_argument("--game", required=True)

    arena_codex_run = sub.add_parser(
        "arena-codex-run",
        help=(
            "Drive a fixed-seat arena with four persistent fast Codex CLI "
            "sessions"
        ),
    )
    arena_codex_run.add_argument("--db", default=_DEFAULT_DB_PATH)
    arena_codex_run.add_argument("--game", required=True)
    arena_codex_run.add_argument("--codex-executable", default="codex")
    arena_codex_run.add_argument("--project-root", default=os.getcwd())
    arena_codex_run.add_argument("--model", default="gpt-5.6-sol")
    arena_codex_run.add_argument(
        "--reasoning-effort",
        choices=("low", "medium", "high", "xhigh", "max", "ultra"),
        default="low",
    )
    arena_codex_run.add_argument("--service-tier", default="priority")
    arena_codex_run.add_argument(
        "--parent-session-id",
        default=(
            os.environ.get("CODEX_THREAD_ID")
            or os.environ.get("CODEX_SESSION_ID")
        ),
    )
    arena_codex_run.add_argument("--through-turn", type=int, default=8)
    arena_codex_run.add_argument("--max-invocations", type=int, default=200)
    arena_codex_run.add_argument(
        "--bootstrap-timeout", type=float, default=30
    )
    arena_codex_run.add_argument(
        "--decision-timeout", type=float, default=90
    )
    arena_codex_run.add_argument("--max-retries", type=int, default=2)
    arena_codex_run.add_argument("--no-replay-verify", action="store_true")

    coordinator_tool = sub.add_parser(
        "coordinator-tool",
        help="Invoke the public coordinator/arbiter surface (never a seat action)",
    )
    coordinator_tool.add_argument("--db", default=_DEFAULT_DB_PATH)
    coordinator_tool.add_argument("--game", required=True)
    coordinator_tool.add_argument(
        "operation",
        choices=("status", "get-arbiter-task", "submit-arbiter"),
    )
    coordinator_tool.add_argument("--json")


def _configure_lifecycle_parsers(sub: Any) -> None:
    for command, help_text in (
        (
            "refresh-record",
            "Rebuild manifest/review metadata from durable journals",
        ),
        (
            "finalize-record",
            "Pause or complete, replay-verify, and finalize a record",
        ),
        (
            "verify-record",
            "Check manifest/journal integrity and exact prefix replay",
        ),
    ):
        lifecycle = sub.add_parser(command, help=help_text)
        lifecycle.add_argument("record")
        lifecycle.add_argument("--db", default=_DEFAULT_DB_PATH)

    arena = sub.add_parser(
        "arena", help="Inspect or change a persistent arena lifecycle"
    )
    arena_sub = arena.add_subparsers(dest="arena_cmd", required=True)
    for operation in ("status", "resume", "finalize"):
        child = arena_sub.add_parser(operation)
        child.add_argument("record")
        child.add_argument("--db", default=_DEFAULT_DB_PATH)
    arena_pause = arena_sub.add_parser("pause")
    arena_pause.add_argument("record")
    arena_pause.add_argument("--reason", required=True)
    arena_pause.add_argument("--kind", default="fidelity_failure")
    arena_pause.add_argument("--db", default=_DEFAULT_DB_PATH)
    arena_abort = arena_sub.add_parser("abort")
    arena_abort.add_argument("record")
    arena_abort.add_argument("--reason", required=True)
    arena_abort.add_argument("--db", default=_DEFAULT_DB_PATH)


def build_parser(*, prog: str = "simctl") -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=prog, description=_CLI_DESCRIPTION)
    sub = parser.add_subparsers(dest="cmd", required=True)
    _configure_match_parsers(sub)
    _configure_record_parsers(sub)
    _configure_semantics_and_oracle_parsers(sub)
    _configure_contributor_tooling_parsers(sub)
    _configure_pilot_parsers(sub)
    _configure_arena_parsers(sub)
    _configure_lifecycle_parsers(sub)
    return parser

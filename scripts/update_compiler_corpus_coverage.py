from __future__ import annotations

import argparse
from functools import lru_cache
import json
import os
import re
from pathlib import Path
import sys
from typing import Any, Mapping


if __package__:
    from .tooling_io import read_json
else:
    import sys as _sys
    _scripts_dir = str(Path(__file__).resolve().parent)
    if _scripts_dir not in _sys.path:
        _sys.path.insert(0, _scripts_dir)
    from tooling_io import read_json

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quorune.carddb import CardDatabase
from quorune.card_programs.adapters import _compile_best_available_card_program_from_ir
from quorune.card_programs.commands import _CardProgramCoverageCollector
from quorune.compiler.corpus_reporting import _OracleCoverageCollector
from quorune.compiler.target_effect_corpus_assurance import (
    _paired_target_contracts,
    TargetEffectAssuranceError,
    validate_target_effect_assurance,
)
from quorune.compiler.unlock_frontier import CardUnlockFrontierCollector
from quorune.oracle_ir import ORACLE_COMPILER_VERSION, compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.util import stable_json
from scripts.validate_python_runtime import require_supported_python


OUTPUTS = {
    "oracle_full": ROOT / "coverage" / "oracle-coverage.json",
    "oracle_commander": ROOT / "coverage" / "oracle-coverage-commander.json",
    "program_full": ROOT / "coverage" / "card-program-coverage.json",
    "program_commander": (
        ROOT / "coverage" / "card-program-coverage-commander.json"
    ),
}


class CompilerCorpusCoverageError(ValueError):
    """The tracked compiler corpus census is malformed or stale."""


_CONTROLLER_DAMAGE = re.compile(r"(?:when|whenever) you(?:'re| are) dealt (combat )?damage,")
_DEALER_DAMAGE = re.compile(
    r"whenever a source (?:an opponent controls |you control )?deals (?:noncombat |combat )?damage to you,"
)
_PLAYER_COMBAT = re.compile(r"(?:when|whenever) ([^,]+) deals combat damage to (a player|an opponent),")
_OPTIONAL_COUNTERS = re.compile(
    r"whenever you(?:'re| are) dealt damage, you may put that many "
    r"(\+1/\+1 counters on this creature|charge counters on this artifact)\."
)


def _requires(condition, field, value, op="eq"):
    """A condition on just one branch of a disjunction is insufficient."""
    if not isinstance(condition, Mapping):
        return False
    if "all" in condition:
        return any(_requires(child, field, value, op) for child in condition["all"])
    if "any" in condition:
        return bool(condition["any"]) and all(_requires(child, field, value, op) for child in condition["any"])
    if condition.get("field") != field:
        return False
    if value is True and op == "eq":
        return condition.get("op") in {"truthy", "eq"} and condition.get("value") is True
    return condition.get("op") == op and condition.get("value") == value


def _trigger_contract_error(node, text):
    condition = node.event_condition
    if "this ability triggers only once each turn." in text:
        if (node.trigger_limit or {}).get("kind") != "once_per_turn":
            return "lost its once-per-turn limit"
    if re.search(r"(?:^|[—|] )whenever you attack,", text):
        # CR 508.3c. The declaration producer dispatches once for a nonempty
        # set of assignments. Per-creature subscriptions must explicitly batch.
        from quorune.rules.attack_declaration_mana import EVENT as declaration

        by_player = node.event == declaration and _requires(condition, "player", "$source.controller")
        by_creature = (node.event == "creature.attacks" and "one_or_more_event_batch" in node.runtime_coverage
                       and _requires(condition, "controller", "$source.controller"))
        if not (by_player or by_creature):
            return "must trigger once for the controller's attack declaration"
    received = _CONTROLLER_DAMAGE.match(text)
    if received or _DEALER_DAMAGE.match(text):
        event = "damage.dealt"
        if received:
            event = "combat.damage.received" if received[1] else "damage.received"
        if (node.event != event or not _requires(condition, "target_kind", "player")
                or not _requires(condition, "target", "$source.controller")):
            return f"must observe {event} on the controller"
    combat = _PLAYER_COMBAT.match(text)
    if combat and " or " not in combat[1]:
        # Entry-or-damage abilities can list the entry subscription first.
        subscriptions = (condition or {}).get("event_subscriptions", ({"event": node.event, "condition": condition},))
        damage = [s.get("condition") for s in subscriptions if s["event"] in {"damage.dealt", "damage.dealt.self"}]
        if not damage or not all(_requires(c, "combat", True) and _requires(c, "target_kind", "player") for c in damage):
            return "must require combat damage to a player"
        if combat[2] == "an opponent" and not all(_requires(c, "target", "$source.controller", "ne") for c in damage):
            return "must exclude damage to the controller"
    return None


def validate_trigger_contracts(ir):
    """Check printed trigger scopes once per card, before splitting census views."""
    for face in ir.faces:
        triggers = {}
        for node in face.nodes:
            if node.kind != "triggered_ability" or not node.exact:
                continue
            text = " ".join(node.text.casefold().replace("’", "'").split())
            error = _trigger_contract_error(node, text)
            if error:
                raise CompilerCorpusCoverageError(f"{ir.oracle_id} {face.face_id} {node.node_id} {error}")
            triggers[text] = node
        # A missing or newly residual ability cannot pass just by leaving the exact set.
        for line in face.oracle_text.splitlines():
            text = " ".join(line.casefold().replace("’", "'").split())
            match = _OPTIONAL_COUNTERS.fullmatch(text)
            if not match:
                continue
            node = triggers.get(text)
            wrapper = node.effects[0] if node and len(node.effects) == 1 else {}
            child = wrapper.get("effect", {})
            amount = child.get("amount", {})
            if (wrapper.get("op") != "offer_optional_counter_placement" or wrapper.get("player") != "$controller"
                    or child.get("op") != "place_counters" or child.get("card") != "$source.zone_object"
                    or child.get("counter") != match[1].split()[0] or not isinstance(amount, Mapping)
                    or amount.get("origin") != "committed_event_amount"
                    or type(amount.get("coefficient")) is not int or amount["coefficient"] != 1):
                raise CompilerCorpusCoverageError(f"{ir.oracle_id} {face.face_id} lost optional damage counters")


def _compile_one(record, capabilities):
    try:
        return compile_oracle_card(
            record, capability_registry=capabilities, capability_profile="commander_review",
        )
    except Exception as error:
        error.add_note(f"Compiler corpus Oracle ID: {record.oracle_id}")
        raise


@lru_cache(maxsize=1)
def _worker_registry(identity):
    # Scoped to a fresh worker process for this census only.
    capabilities = load_default_capability_registry()
    actual = (ORACLE_COMPILER_VERSION, capabilities.fingerprint, capabilities.evidence_fingerprint)
    if actual != identity:
        raise CompilerCorpusCoverageError("Compiler worker authority differs from the parent")
    return capabilities


def _compile_group(records, identity):
    capabilities = _worker_registry(identity)
    return tuple((record.oracle_id, _compile_one(record, capabilities)) for record in records)


def _ordered_irs(records, capabilities, workers):
    """Bound outstanding work and reduce strictly in database order."""
    if type(workers) is not int or not 1 <= workers <= 8:
        raise ValueError("Census workers must be in 1..8")
    if workers == 1:
        for record in records:
            yield record, _compile_one(record, capabilities)
        return

    from collections import deque
    from concurrent.futures import ProcessPoolExecutor
    from itertools import batched
    from multiprocessing import get_context

    identity = (ORACLE_COMPILER_VERSION, capabilities.fingerprint, capabilities.evidence_fingerprint)
    chunks = iter(batched(records, 16))
    pending = deque()
    with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
        def submit():
            if chunk := next(chunks, ()):
                pending.append((chunk, pool.submit(_compile_group, chunk, identity)))

        for _ in range(2 * workers):
            submit()
        while pending:
            batch, future = pending.popleft()
            result = future.result()
            if len(result) != len(batch):
                raise CompilerCorpusCoverageError("Incomplete compiler batch")
            for record, (oracle_id, ir) in zip(batch, result, strict=True):
                if record.oracle_id != oracle_id or ir.oracle_id != oracle_id:
                    raise CompilerCorpusCoverageError("Reordered compiler result")
                yield record, ir
            submit()


def _generate(database: Path, *, frontier_dir: Path | None = None, workers: int = 1) -> dict[str, dict[str, Any]]:
    capabilities = load_default_capability_registry()
    semantics = SemanticRegistry()
    oracle = {scope: _OracleCoverageCollector(capability_registry=capabilities,
        capability_profile="commander_review", residual_limit=20) for scope in (False, True)}
    programs = {scope: _CardProgramCoverageCollector(capabilities, "commander_review")
                for scope in (False, True)}
    frontier = (
        CardUnlockFrontierCollector(capabilities, "commander_review")
        if frontier_dir is not None else None
    )
    with CardDatabase(database) as db:
        for record, ir in _ordered_irs(db.iter_cards(), capabilities, workers):
            scopes = (False, True) if record.legalities.get("commander") == "legal" else (False,)
            validate_trigger_contracts(ir)
            oracle[False].observe(record, ir, also=oracle[True] if True in scopes else None)
            program = None
            program_error = None
            try:
                program = _compile_best_available_card_program_from_ir(db, record, ir,
                    semantic_registry=semantics, capability_registry=capabilities,
                    capability_profile="commander_review")
            except (KeyError, ValueError) as exc:
                program_error = str(exc)
                for scope in scopes:
                    programs[scope].observe(record, error=exc)
            else:
                for scope in scopes:
                    programs[scope].observe(record, program)
            if frontier is not None and True in scopes:
                frontier.observe(record, ir, program, program_error)
        with _paired_target_contracts():
            reports = {
                "oracle_full": oracle[False].report(db, commander_legal_only=False),
                "oracle_commander": oracle[True].report(db, commander_legal_only=True),
                "program_full": programs[False].report(db, commander_legal_only=False, limit=None),
                "program_commander": programs[True].report(db, commander_legal_only=True, limit=None),
            }
        if frontier is not None and frontier_dir is not None:
            from scripts import update_card_unlock_frontier as owner

            validate_reports(reports)
            report = frontier.report(db, semantics, owner._contracts())
            owner.validate_card_unlock_frontier(report)
            owner.validate_frontier_census(
                report, reports["oracle_commander"], reports["program_commander"],
            )
            owner.write_frontier(
                report, frontier_dir / owner.JSON_GZIP_OUTPUT.name, frontier_dir / owner.MARKDOWN_OUTPUT.name,
            )
        return reports


def _load() -> dict[str, dict[str, Any]]:
    reports: dict[str, dict[str, Any]] = {}
    for name, path in OUTPUTS.items():
        if not path.is_file():
            raise CompilerCorpusCoverageError(
                f"Missing compiler corpus coverage output: {path}"
            )
        try:
            value = read_json(path)
        except json.JSONDecodeError as exc:
            raise CompilerCorpusCoverageError(
                f"Invalid compiler corpus coverage output: {path}"
            ) from exc
        if not isinstance(value, dict):
            raise CompilerCorpusCoverageError(
                f"Compiler corpus coverage output must be an object: {path}"
            )
        reports[name] = value
    return reports


def _status_total(report: Mapping[str, Any]) -> int:
    statuses = report.get("status_counts")
    if not isinstance(statuses, Mapping) or any(
        type(value) is not int or value < 0 for value in statuses.values()
    ):
        raise CompilerCorpusCoverageError(
            "Compiler corpus coverage status_counts are malformed"
        )
    return sum(statuses.values())


@_paired_target_contracts()
def validate_reports(reports: Mapping[str, Mapping[str, Any]]) -> None:
    if set(reports) != set(OUTPUTS):
        raise CompilerCorpusCoverageError(
            "Compiler corpus coverage report set is incomplete"
        )
    capabilities = load_default_capability_registry()
    expected_registry = capabilities.fingerprint
    expected_evidence = capabilities.evidence_fingerprint
    pairs = (
        ("oracle_full", "program_full", False),
        ("oracle_commander", "program_commander", True),
    )
    snapshots: list[Mapping[str, Any]] = []
    for oracle_name, program_name, commander_only in pairs:
        oracle = reports[oracle_name]
        program = reports[program_name]
        if (
            oracle.get("compiler_version") != ORACLE_COMPILER_VERSION
            or program.get("compiler_version") != ORACLE_COMPILER_VERSION
        ):
            raise CompilerCorpusCoverageError(
                "Compiler corpus coverage compiler version is stale"
            )
        for report in (oracle, program):
            if report.get("capability_registry_fingerprint") != expected_registry:
                raise CompilerCorpusCoverageError(
                    "Compiler corpus coverage capability registry is stale"
                )
            if report.get("capability_evidence_fingerprint") != expected_evidence:
                raise CompilerCorpusCoverageError(
                    "Compiler corpus coverage capability evidence is stale"
                )
            if report.get("commander_legal_only") is not commander_only:
                raise CompilerCorpusCoverageError(
                    "Compiler corpus coverage profile scope is malformed"
                )
        if oracle.get("capability_profile") != "commander_review" or (
            program.get("profile") != "commander_review"
        ):
            raise CompilerCorpusCoverageError(
                "Compiler corpus coverage capability profile is stale"
            )
        oracle_count = oracle.get("total_oracle_ids")
        program_count = program.get("cards_considered")
        if (
            type(oracle_count) is not int
            or oracle_count < 1
            or program_count != oracle_count
            or _status_total(oracle) != oracle_count
            or _status_total(program) != program_count
        ):
            raise CompilerCorpusCoverageError(
                "Compiler corpus coverage card counts are inconsistent"
            )
        if program.get("card_data_snapshot") != oracle.get(
            "card_data_snapshot"
        ):
            raise CompilerCorpusCoverageError(
                "Compiler corpus coverage card snapshots disagree"
            )
        assurance = oracle.get("target_effect_corpus_assurance")
        if not isinstance(assurance, Mapping):
            raise CompilerCorpusCoverageError(
                "Compiler corpus target-effect assurance is missing"
            )
        try:
            validate_target_effect_assurance(
                assurance,
                compiler_version=ORACLE_COMPILER_VERSION,
                capability_registry=capabilities,
                capability_profile="commander_review",
                card_data_snapshot=oracle["card_data_snapshot"],
                commander_legal_only=commander_only,
            )
        except TargetEffectAssuranceError as exc:
            raise CompilerCorpusCoverageError(str(exc)) from exc
        snapshots.append(oracle["card_data_snapshot"])
    if snapshots[0] != snapshots[1]:
        raise CompilerCorpusCoverageError(
            "Full and Commander compiler corpus snapshots disagree"
        )
    if reports["oracle_commander"]["total_oracle_ids"] > reports[
        "oracle_full"
    ]["total_oracle_ids"]:
        raise CompilerCorpusCoverageError(
            "Commander corpus cannot exceed the full corpus"
        )


def validate_commander_zero_failures(
    program_commander: Mapping[str, Any],
) -> None:
    """Reject any Commander CardProgram compilation failure in a census report."""
    status_counts = program_commander.get("status_counts")
    commander_failed = (
        status_counts.get("failed", 0)
        if isinstance(status_counts, Mapping)
        else 0
    )
    commander_failures = program_commander.get("failures")
    if commander_failed or commander_failures:
        failed_ids = (
            [
                f"{row.get('card_name')} ({row.get('oracle_id')})"
                for row in commander_failures
                if isinstance(row, Mapping)
            ]
            if isinstance(commander_failures, list)
            else []
        )
        detail = f": {', '.join(failed_ids)}" if failed_ids else ""
        raise CompilerCorpusCoverageError(
            f"Commander CardProgram compilation failed for {commander_failed or len(failed_ids)} card(s){detail}"
        )


def _canonical_text(value: Mapping[str, Any]) -> str:
    return stable_json(value)


def main() -> int:
    require_supported_python()
    parser = argparse.ArgumentParser(
        description=(
            "Write or verify the four pinned Oracle/CardProgram corpus "
            "coverage reports"
        )
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--db", type=Path)
    args = parser.parse_args()

    if args.write:
        if args.db is None:
            parser.error("--write requires --db")
        shared = os.environ.get("QUORUNE_SHARED_FRONTIER_PATH")
        workers = os.environ.get("QUORUNE_CENSUS_WORKERS", "1")
        if workers not in {str(n) for n in range(1, 9)}:
            parser.error("QUORUNE_CENSUS_WORKERS must be a number in 1..8")
        reports = _generate(args.db, frontier_dir=Path(shared) if shared else None, workers=int(workers))
        validate_reports(reports)
        for name, path in OUTPUTS.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                _canonical_text(reports[name]),
                encoding="utf-8",
                newline="\n",
            )
    else:
        reports = _load()
        validate_reports(reports)
        for name, path in OUTPUTS.items():
            if path.read_text(encoding="utf-8") != _canonical_text(
                reports[name]
            ):
                raise CompilerCorpusCoverageError(
                    f"Compiler corpus coverage output is not canonical: {path}"
                )
    print(
        stable_json(
            {
                "ok": True,
                "compiler_version": ORACLE_COMPILER_VERSION,
                "full_cards": reports["oracle_full"]["total_oracle_ids"],
                "commander_cards": reports["oracle_commander"][
                    "total_oracle_ids"
                ],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

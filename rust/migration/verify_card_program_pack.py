"""Compare the card compiler and deck preflight with and without a Rust pack."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from pack_application_routes import file_sha, read_json
from verify_application_routes import execution_summary
from verify_native_game import (
    assert_no_python_fallback,
    metric_buckets,
    run_admit_deck,
    run_np_project,
)


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def result_digest(kind, evaluate):
    try:
        return {"kind": kind, "digest": digest(evaluate())}
    except Exception as error:
        return {"kind": "exception", "type": type(error).__qualname__, "digest": digest(str(error))}


def deck_preflight_rows(db, records, offset, deck_size):
    from quorune.deck import DeckDefinition, DeckEntry
    from quorune.preflight import semantic_preflight

    rows = []
    for start in range(0, len(records), deck_size):
        members = records[start:start + deck_size]
        commander = next((record for record in members if "Legendary Creature" in record.type_line), None)
        entries = [DeckEntry(record.name, board="commander" if record is commander else "mainboard") for record in members]
        name = f"Pinned fixture {offset + start}"
        deck = DeckDefinition(name, entries, [commander.name] if commander is not None else [])

        def evaluate():
            programs = {}
            report = semantic_preflight(db, deck, collect_source_diagnostics=True, checked_card_programs=programs)
            return {"preflight": report, "programs": {key: value.to_dict() for key, value in programs.items()}}

        rows.append({"record": name, **result_digest("deck", evaluate)})
        print(f"Checked {min(start + deck_size, len(records))}/{len(records)} deck entries", flush=True)
    return rows


def compile_cohort(settings_path):
    settings = read_json(settings_path)
    sys.path.insert(0, settings["reader"])
    for variable in ("QUORUNE_RUST_MIGRATION_PACK", "QUORUNE_RUST_MIGRATION_TRACE", "QUORUNE_RUST_MIGRATION_TRACE_MODE"):
        os.environ.pop(variable, None)
    if settings["manifest"]:
        os.environ.update(QUORUNE_RUST_MIGRATION_PACK=settings["manifest"],
                          QUORUNE_RUST_MIGRATION_TRACE=settings["trace"], QUORUNE_RUST_MIGRATION_TRACE_MODE="hits")

    from quorune.card_programs import compile_card_program
    from quorune.carddb import CardDatabase
    from quorune.rules.capabilities import load_default_capability_registry

    with CardDatabase(Path(settings["catalog"])) as db:
        # Stable digest ordering spreads each independent range across the catalog.
        records = sorted(db.iter_cards(commander_legal_only=True), key=lambda card: digest(card.oracle_id))
        selected = records[settings["offset"]:settings["offset"] + settings["count"]]
        if settings.get("deck_size"):
            rows = deck_preflight_rows(db, selected, settings["offset"], settings["deck_size"])
        else:
            capabilities = load_default_capability_registry()
            rows = []
            for index, card in enumerate(selected, 1):
                result = result_digest("program", lambda: compile_card_program(
                    db, card, capability_registry=capabilities, capability_profile="commander_review",
                    trust_level="provisional").to_dict())
                rows.append({"record": card.oracle_id, **result})
                if index % 32 == 0:
                    print(f"Checked {index}/{len(selected)} records", flush=True)
    write_json(Path(settings["outcomes"]), {"available": len(records), "rows": rows})


def verify(reader, manifest, catalog, output, offset, count, deck_size=None):
    output.mkdir(parents=True, exist_ok=True)
    catalog_sha256 = file_sha(catalog)
    trace = output / "rust-execution.json"
    trace.unlink(missing_ok=True)
    worker = Path(__file__).resolve()
    environment = {**os.environ, "PYTHONHASHSEED": "0"}
    stages = {}
    for mode in ("reference", "candidate"):
        outcomes = output / f"{mode}.json"
        log = output / f"{mode}.log"
        settings = output / f"{mode}-inputs.json"
        outcomes.unlink(missing_ok=True)
        write_json(settings, {"reader": str(reader), "catalog": str(catalog), "offset": offset, "count": count,
                              "deck_size": deck_size,
                              "manifest": str(manifest) if mode == "candidate" else None,
                              "trace": str(trace), "outcomes": str(outcomes)})
        with log.open("wb") as stream:
            result = subprocess.run([sys.executable, "-B", str(worker), "--worker", str(settings)],
                                    cwd=reader, env=environment, stdout=stream, stderr=subprocess.STDOUT)
        stages[mode] = {"exit_code": result.returncode, "inputs_sha256": file_sha(settings), "log_sha256": file_sha(log)}
        if result.returncode != 0:
            break
        stages[mode]["outcomes_sha256"] = file_sha(outcomes)

    compared = compiled = decks = 0
    mismatches = []
    if len(stages) == 2 and all(stage["exit_code"] == 0 for stage in stages.values()):
        baseline = read_json(output / "reference.json")
        candidate = read_json(output / "candidate.json")
        if baseline["available"] != candidate["available"] or len(baseline["rows"]) != len(candidate["rows"]):
            raise ValueError("The two compiler arms selected different record counts")
        for first, second in zip(baseline["rows"], candidate["rows"], strict=True):
            compared += 1
            compiled += first["kind"] == "program"
            decks += first["kind"] == "deck"
            if first != second:
                mismatches.append({"reference": first, "candidate": second})
    if file_sha(catalog) != catalog_sha256:
        raise ValueError("The test catalog changed during compiler verification")
    report = {"reader": str(reader), "manifest": str(manifest), "catalog_sha256": catalog_sha256,
              "offset": offset, "requested": count, "compared": compared, "compiled": compiled, "decks": decks,
              "mismatches": mismatches, "stages": stages}
    if trace.is_file():
        trace_payload = read_json(trace)
        assert_no_python_fallback(trace_payload, "rust-execution.json")
        report.update(execution_summary(manifest, trace))
        report["trace_sha256"] = file_sha(trace)
    report["python_fallback_detected"] = False
    report["metrics"] = metric_buckets(
        reference={"stage": stages.get("reference"), "compared": compared, "compiled": compiled, "decks": decks},
        translation={
            "stage": stages.get("candidate"),
            "reached": report.get("reached"),
            "selected": report.get("selected"),
            "mismatches": len(mismatches),
        },
        admission=None,
        live_play=None,
    )
    passed = compared > 0 and compiled + decks > 0 and not mismatches and bool(report.get("reached"))
    log = output / "tests.log"
    log.write_text(f"Compared {compared} outcomes, {compiled} programs, {decks} deck reports, {len(mismatches)} mismatches. Passed: {passed}\n",
                   encoding="utf-8")
    report.update(tests_passed=passed, test_exit_code=0 if passed else 1, log_sha256=file_sha(log))
    write_json(output / "receipt.json", report)
    return report


def verify_standalone_pipeline(
    np_project: Path,
    inputs: list[Path],
    output: Path,
    *,
    schema_version: int = 6,
    profile: str = "commander_review",
    threads: int | None = None,
    output_format: str = "json",
    diff_baseline: Path | None = None,
    fail_on_regression: bool = False,
    np_native: Path | None = None,
    pack: Path | None = None,
    decks: list[str] = (),
):
    """Run CPython-free np_project (--check-groups, optional --diff-baseline) and optional np_native admit-deck."""
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="np-card-program-pack-") as scratch_dir:
        scratch = Path(scratch_dir)
        translation = run_np_project(
            np_project,
            inputs,
            output / "projection",
            schema_version=schema_version,
            profile=profile,
            threads=threads,
            output_format=output_format,
            diff_baseline=diff_baseline,
            check_groups=True,
            scratch=scratch,
        )
        admission = None
        if np_native is not None:
            if pack is None or not decks:
                raise ValueError("--np-native requires --pack and at least one --deck")
            admission = run_admit_deck(
                np_native,
                pack,
                list(decks),
                review_profile=profile,
                scratch=scratch,
            )

    regressed = bool(translation["diff"] and translation["diff"]["regressed_count"] > 0)
    passed = (
        translation["check_groups_passed"]
        and translation["strict_validation_failed"] == 0
        and (not fail_on_regression or not regressed)
        and (admission is None or admission["admitted"])
    )
    report = {
        "mode": "standalone_rust_pipeline",
        "np_project": str(np_project),
        "np_native": str(np_native) if np_native else None,
        "schema_version": schema_version,
        "profile": profile,
        "output_format": output_format,
        "diff_baseline": str(diff_baseline) if diff_baseline else None,
        "python_fallback_detected": False,
        "metrics": metric_buckets(
            reference=None,
            translation=translation,
            admission=admission,
            live_play=None,
        ),
        "tests_passed": passed,
        "test_exit_code": 0 if passed else 1,
    }
    write_json(output / "receipt.json", report)
    return report


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        compile_cohort(Path(sys.argv[2]))
        raise SystemExit(0)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reader", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--count", type=int)
    parser.add_argument("--deck-size", type=int, help="Group the selected catalog records into normal deck preflight fixtures")
    parser.add_argument("--np-project", type=Path, help="Standalone CPython-free np_project binary")
    parser.add_argument("--input", action="append", type=Path, default=[], help="Capture .json/.jsonl file or directory for np_project")
    parser.add_argument("--diff-baseline", type=Path, help="Prior summary.json/results.jsonl/dir for np_project --diff-baseline")
    parser.add_argument("--schema-version", type=int, choices=range(1, 7), default=6)
    parser.add_argument("--profile", choices=("commander_review", "commander_duel", "traditional"), default="commander_review")
    parser.add_argument("--threads", type=int)
    parser.add_argument("--output-format", choices=("json", "jsonl"), default="json")
    parser.add_argument("--fail-on-regression", action="store_true")
    parser.add_argument("--np-native", type=Path, help="Optional standalone CPython-free np_native binary for admit-deck")
    parser.add_argument("--pack", type=Path, help="Compiled card pack artifact for np_native admit-deck")
    parser.add_argument("--deck", action="append", default=[], help="Deck name to verify via np_native admit-deck")
    args = parser.parse_args()
    if args.np_project:
        if not args.input:
            parser.error("--np-project requires at least one --input path")
        if args.np_native and (not args.pack or not args.deck):
            parser.error("--np-native requires --pack and at least one --deck")
        report = verify_standalone_pipeline(
            args.np_project.resolve(strict=True),
            [path.resolve(strict=True) for path in args.input],
            args.output.resolve(),
            schema_version=args.schema_version,
            profile=args.profile,
            threads=args.threads,
            output_format=args.output_format,
            diff_baseline=args.diff_baseline.resolve(strict=True) if args.diff_baseline else None,
            fail_on_regression=args.fail_on_regression,
            np_native=args.np_native.resolve(strict=True) if args.np_native else None,
            pack=args.pack.resolve(strict=True) if args.pack else None,
            decks=args.deck,
        )
        print(json.dumps(report, indent=2))
        if not report["tests_passed"]:
            raise SystemExit("The standalone np_project/np_native card-program verification did not pass")
    else:
        if not all((args.reader, args.manifest, args.catalog, args.count is not None)):
            parser.error("supply either --np-project --input ... or legacy --reader --manifest --catalog --count")
        if args.offset < 0 or args.count < 1:
            parser.error("use a nonnegative offset and a positive count")
        if args.deck_size is not None and not 1 <= args.deck_size <= args.count:
            parser.error("deck size must be between one and the selected record count")
        report = verify(args.reader.resolve(), args.manifest.resolve(), args.catalog.resolve(), args.output.resolve(),
                        args.offset, args.count, args.deck_size)
        print(json.dumps({key: value for key, value in report.items() if key not in {"reached_weights", "mismatches"}}, indent=2))
        if not report["tests_passed"]:
            raise SystemExit("The paired card-program verification did not pass")

"""Compare the card compiler and deck preflight with and without a Rust pack."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

from pack_application_routes import file_sha, read_json
from verify_application_routes import execution_summary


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
        report.update(execution_summary(manifest, trace))
        report["trace_sha256"] = file_sha(trace)
    passed = compared > 0 and compiled + decks > 0 and not mismatches and bool(report.get("reached"))
    log = output / "tests.log"
    log.write_text(f"Compared {compared} outcomes, {compiled} programs, {decks} deck reports, {len(mismatches)} mismatches. Passed: {passed}\n",
                   encoding="utf-8")
    report.update(tests_passed=passed, test_exit_code=0 if passed else 1, log_sha256=file_sha(log))
    write_json(output / "receipt.json", report)
    return report


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        compile_cohort(Path(sys.argv[2]))
        raise SystemExit(0)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reader", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--catalog", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--count", required=True, type=int)
    parser.add_argument("--deck-size", type=int, help="Group the selected catalog records into normal deck preflight fixtures")
    args = parser.parse_args()
    if args.offset < 0 or args.count < 1:
        parser.error("use a nonnegative offset and a positive count")
    if args.deck_size is not None and not 1 <= args.deck_size <= args.count:
        parser.error("deck size must be between one and the selected record count")
    report = verify(args.reader.resolve(), args.manifest.resolve(), args.catalog.resolve(), args.output.resolve(),
                    args.offset, args.count, args.deck_size)
    print(json.dumps({key: value for key, value in report.items() if key not in {"reached_weights", "mismatches"}}, indent=2))
    if not report["tests_passed"]:
        raise SystemExit("The paired card-program verification did not pass")

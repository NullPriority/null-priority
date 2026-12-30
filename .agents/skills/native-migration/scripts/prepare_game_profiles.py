"""Prepare immutable offline native catalogs and run the paired Cargo gates."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys


SKILL = Path(".agents/skills/native-migration")
ASSETS = SKILL / "assets"
EXPORTER = Path("scripts/native_game_pack.py")
LEGACY = SKILL / "scripts/legacy_fixture.py"
RULES = Path("rust/rules-runtime")
RECORD = Path("rust/game-api")
RECEIPT_KIND = "null-priority-game-profiles"

BASE_ROSTERS = ("interaction-roster.json", "mechanic-roster.json", "stateful-roster.json")
PROFILE_NAMES = ("traditional", "commander_duel", "commander_review")
PACKS = (
    ("pack-v1", 1, None, BASE_ROSTERS[:1]),
    ("pack-v2", 2, None, BASE_ROSTERS[:2]),
    ("development-v2", 2, None, ("development-decks.json",)),
    ("stateful-v3", 3, "commander_review", BASE_ROSTERS),
    *((f"{profile}-v3", 3, profile, ("profile-roster.json",)) for profile in PROFILE_NAMES),
)
PACK_ENV = {
    "NP_NATIVE_GAME_PACK": "pack-v1",
    "NP_NATIVE_CERT_PACK": "pack-v1",
    "NP_NATIVE_GAME_PACK_V2": "pack-v2",
    "NP_NATIVE_DEVELOPMENT_PACK_V2": "development-v2",
    "NP_NATIVE_GAME_PACK_V3": "stateful-v3",
    "NP_NATIVE_TRADITIONAL_PACK_V3": "traditional-v3",
    "NP_NATIVE_COMMANDER_DUEL_PACK_V3": "commander_duel-v3",
    "NP_NATIVE_COMMANDER_REVIEW_PACK_V3": "commander_review-v3",
}
RECORD_ENV = {
    "NP_NATIVE_LEGACY_RECORD_FIXTURE": "legacy",
    "NP_NATIVE_LEGACY_STACK_FIXTURE": "legacy-stack",
    "NP_NATIVE_LEGACY_RESOLUTION_FIXTURE": "legacy-resolution",
}
TRANSCRIPT_ENV = {
    "NP_NATIVE_CERT_RECEIPT_DIR": "v1-transcripts",
    "NP_NATIVE_M2_CERT_RECEIPT_DIR": "v2-transcripts",
    "NP_NATIVE_M2_1_CERT_RECEIPT_DIR": "v3-transcripts",
    "NP_NATIVE_M2_2_CERT_RECEIPT_DIR": "v4-transcripts",
}
ADAPTER_TESTS = (
    "tests.test_native_game_app.NativeApplicationTests",
    "tests.test_native_game_history.NativeCheckpointHistoryTests",
    "tests.test_native_game_history.NativePrivateApplicationTests."
    "test_native_rewind_reopens_a_paired_boundary_with_two_humans_and_two_local_ai",
)
V4_ADAPTER_TESTS = (
    "tests.test_native_game_history.NativePrivateApplicationTests."
    "test_paid_opt_private_scry_reconnects_and_draws_the_selected_top",
    "tests.test_native_game_history.NativePrivateApplicationTests."
    "test_private_basic_land_search_can_commit_a_tapped_land_or_fail_to_find",
)
ADAPTER_WORKER = """
from importlib.machinery import ExtensionFileLoader
import json
import os
from pathlib import Path
import sys
import unittest

repo = Path(sys.argv[1]).resolve(strict=True)
expected = Path(sys.argv[2]).resolve(strict=True)
sys.path[:0] = [str(expected.parent), str(repo)]
import _quorune_rules_native as native

if (not isinstance(native.__loader__, ExtensionFileLoader)
        or Path(native.__file__).resolve(strict=True) != expected
        or not hasattr(native, "NativeGameCatalog")):
    raise SystemExit("Unexpected native gameplay adapter import")
print(f"Verified native gameplay adapter {expected}", flush=True)
passed = True
for pack_key, selectors in json.loads(sys.argv[3]):
    os.environ["NP_NATIVE_CERT_PACK"] = os.environ[pack_key]
    print(f"Adapter tests with {pack_key}", flush=True)
    suite = unittest.defaultTestLoader.loadTestsFromNames(selectors)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    passed = bool(result.wasSuccessful() and result.testsRun and not result.skipped) and passed
raise SystemExit(0 if passed else 1)
"""


def file_sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def seal(path: Path) -> dict[str, str | int]:
    return {"path": str(path), "size": path.stat().st_size, "sha256": file_sha(path)}


def checked_path(entry: dict) -> Path:
    path = Path(entry["path"]).resolve(strict=True)
    if seal(path) != entry:
        raise ValueError(f"Prepared input changed: {path}")
    return path


def write_json(path: Path, data: dict) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(data, indent=2, sort_keys=True) + "\n")


def current_head(repo: Path) -> str:
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()


def check_head(repo: Path, commit: str) -> None:
    if current_head(repo) != commit:
        raise ValueError("Checkout HEAD differs from the specified source commit")


def producer_sources(repo: Path, plans: list) -> list[Path]:
    inputs = {repo / EXPORTER, repo / LEGACY, Path(__file__).resolve()}
    inputs.update((repo / "scripts/native_pack").glob("*.py"))
    for _, _, _, rosters in plans:
        inputs.update(rosters)
    return sorted(path.resolve(strict=True) for path in inputs)


def cargo_sources(repo: Path) -> list[Path]:
    inputs = []
    for crate in (repo / RULES, repo / RECORD):
        inputs.extend((crate / "Cargo.toml", crate / "Cargo.lock"))
        for directory in (crate / "src", crate / "tests"):
            inputs.extend(path for path in directory.rglob("*") if path.is_file())
    return sorted(inputs)


def run_stage(repo: Path, out: Path, label: str, command: list[str], env: dict[str, str]) -> int:
    log = out / f"{label}.log"
    print(f"Running {label}", flush=True)
    with log.open("xb") as output:
        result = subprocess.run(command, cwd=repo, env=env, stdout=output, stderr=subprocess.STDOUT)
    print(f"{label} exited {result.returncode}. {log}", flush=True)
    if result.returncode:
        print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]), flush=True)
    return result.returncode


def freeze_plan(args: argparse.Namespace, repo: Path) -> list:
    plans = [(label, version, profile, tuple(repo / ASSETS / name for name in rosters))
             for label, version, profile, rosters in PACKS]
    if args.review_schema is not None or args.review_roster is not None or args.review_supplement is not None:
        if args.review_schema is None or args.review_schema < 4 or args.review_roster is None:
            raise ValueError("A next review schema (4 or higher) requires an explicit additional roster")
        extra = args.review_roster if args.review_roster.is_absolute() else repo / args.review_roster
        rosters = (*(repo / ASSETS / name for name in BASE_ROSTERS), extra)
        plans.append((f"stateful-v{args.review_schema}", args.review_schema, "commander_review", rosters))
        if args.review_supplement is not None:
            supplement = args.review_supplement if args.review_supplement.is_absolute() else repo / args.review_supplement
            plans.append((f"stateful-v{args.review_schema}-witnesses", args.review_schema,
                          "commander_review", (*rosters, supplement)))
    return plans


def verify_review_subset(primary: Path, witnesses: Path) -> None:
    original = json.loads(primary.read_bytes())
    expanded = json.loads(witnesses.read_bytes())
    if (original["schema_version"] != expanded["schema_version"]
            or original["provenance"]["profile"] != expanded["provenance"]["profile"]
            or original["decks"] != expanded["decks"]):
        raise ValueError("Review witness catalog changes the primary schema, profile, or deck lists")
    reference_cards = {card["id"]: card for card in expanded["cards"]}
    for card in original["cards"]:
        if reference_cards.get(card["id"]) != card:
            raise ValueError(f"Review witness catalog changes primary card {card['id']}")
    for derivative in original["token_definitions"]:
        if derivative not in expanded["token_definitions"]:
            raise ValueError("Review witness catalog changes a primary derivative")


def prepare(args: argparse.Namespace) -> int:
    repo = args.repo.resolve(strict=True)
    output = args.output.resolve()
    db = args.db.resolve(strict=True)
    stock = args.stock_extension.resolve(strict=True)
    check_head(repo, args.source_commit)
    db_input, stock_input = seal(db), seal(stock)
    if stock_input["sha256"] != args.stock_extension_sha256.casefold():
        raise ValueError("Stock extension does not match the provided SHA-256")
    if args.db_sha256 and db_input["sha256"] != args.db_sha256.casefold():
        raise ValueError("Database does not match the provided SHA-256")
    plans = freeze_plan(args, repo)
    producer_inputs = [seal(path) for path in producer_sources(repo, plans)]
    output.mkdir(parents=True)
    command_env = os.environ.copy()
    command_env["PYTHONPATH"] = os.pathsep.join((str(stock.parent), str(repo)))
    py = [sys.executable, "-B"]
    packs = {}
    for label, version, profile, rosters in plans:
        pack = output / f"{label}.json"
        published = output / f"{label}-receipt.json"
        command = [*py, str(repo / EXPORTER), "--pack-version", str(version), "--db", str(db),
                   "--input", str(rosters[0]), "--output", str(pack), "--receipt", str(published)]
        for roster in rosters[1:]:
            command.extend(("--include-input", str(roster)))
        if profile:
            command.extend(("--profile", profile))
        if status := run_stage(repo, output, label, command, command_env):
            return status
        metadata = json.loads(published.read_bytes())
        pack_input = seal(pack)
        if metadata["extension_sha256"] != stock_input["sha256"] or metadata["output_sha256"] != pack_input["sha256"]:
            raise ValueError(f"Published evidence does not match the requested extension and output for {label}")
        packs[label] = {"artifact": pack_input, "producer": seal(published),
                        "fingerprint": metadata["fingerprint"]}

    if args.review_supplement is not None:
        name = f"stateful-v{args.review_schema}"
        verify_review_subset(output / f"{name}.json", output / f"{name}-witnesses.json")

    fixtures = {}
    for name, case in (("legacy", "pass"), ("legacy-stack", "cast-response"),
                       ("legacy-resolution", "cast-resolution")):
        directory = output / name
        command = [*py, str(repo / LEGACY), "--repo", str(repo), "--pack", str(output / "pack-v1.json"),
                   "--db", str(db), "--output", str(directory), "--stock-extension", str(stock),
                   "--stock-extension-sha256", args.stock_extension_sha256, "--case", case]
        if status := run_stage(repo, output, name, command, command_env):
            return status
        fixtures[name] = seal(directory / "reference-fixture.json")

    check_head(repo, args.source_commit)
    for entry in [db_input, stock_input, *producer_inputs]:
        checked_path(entry)
    receipt = output / "game-profiles.json"
    write_json(receipt, {"schema_version": 1, "kind": RECEIPT_KIND, "source_commit": args.source_commit,
                         "source_inputs": producer_inputs, "card_database": db_input,
                         "stock_extension": stock_input, "packs": packs, "fixtures": fixtures,
                         "additional_schema": args.review_schema})
    print(receipt)
    return 0


def verified_test_env(repo: Path, prepared: dict) -> dict[str, str]:
    check_head(repo, prepared["source_commit"])
    for entry in [prepared["stock_extension"], *prepared["source_inputs"]]:
        checked_path(entry)
    paths = {}
    for name, entry in prepared["packs"].items():
        paths[name] = checked_path(entry["artifact"])
        checked_path(entry["producer"])
    paths.update({name: checked_path(prepared["fixtures"][name]) for name in RECORD_ENV.values()})
    paths["card-database"] = checked_path(prepared["card_database"])
    return game_env(paths, prepared["additional_schema"])


def game_env(paths: dict[str, Path], schema: int | None = None) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if not key.startswith("NP_NATIVE_")}
    for roles in (PACK_ENV, RECORD_ENV):
        env.update({key: str(paths[name]) for key, name in roles.items() if name in paths})
    if schema is None and "stateful-v4" in paths:
        schema = 4
    if schema is not None:
        if type(schema) is not int or schema < 4:
            raise ValueError("Invalid additional pack schema")
        label = f"stateful-v{schema}"
        primary = paths[label]
        witnesses = paths.get(f"{label}-witnesses", primary)
        if witnesses != primary:
            verify_review_subset(primary, witnesses)
        env[f"NP_NATIVE_GAME_PACK_V{schema}_PRIMARY"] = str(primary)
        env[f"NP_NATIVE_GAME_PACK_V{schema}"] = str(witnesses)
    env["MTG_CARD_DB"] = str(paths["card-database"])
    return env


def existing_inputs(pairs: list[str], repo: Path, suite: str) -> dict[str, dict]:
    names = {*PACK_ENV.values(), *RECORD_ENV.values(), "card-database", "stateful-v4", "stateful-v4-witnesses"}
    inputs = {}
    for pair in pairs:
        name, separator, location = pair.partition("=")
        if not separator or not location or name not in names or name in inputs:
            raise ValueError(f"Invalid or repeated input name: {name}")
        inputs[name] = seal((repo / location).resolve(strict=True))
    if not {"pack-v1", "card-database"}.issubset(inputs):
        raise ValueError("Explicit inputs require pack-v1 and card-database")
    if suite in ("record", "both") and "legacy" not in inputs:
        raise ValueError("The ordinary native-record fixture is required for this suite")
    return inputs


def run_adapter(repo: Path, output: Path, env: dict[str, str], receipt: Path, prepared: dict) -> dict:
    receipt_input = seal(receipt)
    build = json.loads(receipt.read_bytes())
    if build["source_commit"] != prepared["source_commit"] or build["features"] != ["python", "native-game"]:
        raise ValueError("Adapter differs from the expected source or feature selection")
    library = Path(build["library"]).resolve(strict=True)
    module_directory = Path(build["module_directory"]).resolve(strict=True)
    stock = Path(prepared["stock_extension"]["path"])
    library_input = seal(library)
    if (library.parent != module_directory or library == stock
            or library.name not in ("_quorune_rules_native.pyd", "_quorune_rules_native.so")
            or library_input["sha256"] != build["binary_sha256"]):
        raise ValueError("Adapter does not match the separate verified binary")
    source_digests = runpy.run_path(str(repo / "rust/migration/build_native.py"))["source_digests"]
    if source_digests(repo, repo / RULES) != build["source_sha256"]:
        raise ValueError("Adapter build inputs differ from the checkout")
    cases = [("NP_NATIVE_GAME_PACK_V3", ADAPTER_TESTS)]
    if "NP_NATIVE_GAME_PACK_V4" in env:
        cases.append(("NP_NATIVE_GAME_PACK_V4", V4_ADAPTER_TESTS))
    command = [sys.executable, "-I", "-B", "-c", ADAPTER_WORKER, str(repo), str(library), json.dumps(cases)]
    status = run_stage(repo, output, "native-adapter", command, env)
    checked_path(receipt_input)
    checked_path(library_input)
    return {"returncode": status, "log": seal(output / "native-adapter.log"),
            "build_receipt": receipt_input, "library": library_input}


def test(args: argparse.Namespace) -> int:
    repo = args.repo.resolve(strict=True)
    commit = current_head(repo)
    if args.profiles:
        receipt = args.profiles.resolve(strict=True)
        receipt_input = seal(receipt)
        prepared = json.loads(receipt.read_bytes())
        if prepared["schema_version"] != 1 or prepared["kind"] != RECEIPT_KIND:
            raise ValueError("Unexpected game profiles receipt format")
        env = verified_test_env(repo, prepared)
        input_record = {"prepared_profiles": receipt_input}
    else:
        direct_inputs = existing_inputs(args.input, repo, args.suite)
        env = game_env({name: Path(entry["path"]) for name, entry in direct_inputs.items()})
        input_record = {"explicit_inputs": direct_inputs}
    output = args.evidence.resolve()
    output.mkdir(parents=True)
    for key, name in TRANSCRIPT_ENV.items():
        directory = output / name
        directory.mkdir()
        env[key] = str(directory)
    env["CARGO_TARGET_DIR"] = str(args.cargo_target_dir.resolve())
    env["CARGO_BUILD_JOBS"] = str(args.jobs)
    env["PYO3_PYTHON"] = sys.executable
    common = ["cargo", "test", "--locked"]
    if args.offline:
        common.append("--offline")
    sources = [seal(path) for path in cargo_sources(repo)]
    result = {}
    commands = (("strict", RULES, "strict-suite", ["--no-fail-fast"]),
                ("record", RECORD, "native-record", ["--test", "native_record"]))
    for name, crate, label, options in commands:
        if args.suite not in ("both", name):
            continue
        argv = [*common, "--manifest-path", str(crate / "Cargo.toml"),
                "--no-default-features", "--features", "native-game", *options, "--", "--include-ignored"]
        status = run_stage(repo, output, label, argv, env)
        result[name] = {"returncode": status, "log": seal(output / f"{label}.log")}
    if args.suite == "adapter":
        result["adapter"] = run_adapter(repo, output, env, args.adapter_receipt.resolve(strict=True), prepared)
    check_head(repo, commit)
    if args.profiles:
        checked_path(receipt_input)
        verified_test_env(repo, prepared)
    else:
        for entry in direct_inputs.values():
            checked_path(entry)
    for entry in sources:
        checked_path(entry)
    write_json(output / "verification.json", {"schema_version": 1, "source_commit": commit,
                                             **input_record, "cargo_inputs": sources, "results": result})
    return 0 if all(run["returncode"] == 0 for run in result.values()) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    first = commands.add_parser("prepare", help="Emit pinned profile packs and paired stock fixtures")
    for name in ("repo", "db", "output", "stock-extension"):
        first.add_argument(f"--{name}", type=Path, required=True)
    first.add_argument("--source-commit", required=True)
    first.add_argument("--stock-extension-sha256", required=True)
    first.add_argument("--db-sha256")
    first.add_argument("--review-schema", type=int)
    first.add_argument("--review-roster", type=Path)
    first.add_argument("--review-supplement", type=Path)
    first.set_defaults(run=prepare)
    second = commands.add_parser("test", help="Verify prepared inputs and run selected native gates")
    for name in ("repo", "evidence", "cargo-target-dir"):
        second.add_argument(f"--{name}", type=Path, required=True)
    source = second.add_mutually_exclusive_group(required=True)
    source.add_argument("--profiles", type=Path)
    source.add_argument("--input", action="append", metavar="ROLE=FILE")
    second.add_argument("--jobs", type=int, default=4)
    second.add_argument("--offline", action="store_true")
    second.add_argument("--suite", choices=("strict", "record", "both", "adapter"), default="both")
    second.add_argument("--adapter-receipt", type=Path)
    second.set_defaults(run=test)
    args = parser.parse_args()
    if args.command == "test" and args.jobs < 1:
        parser.error("--jobs must be at least one")
    if args.command == "test":
        if args.suite == "adapter" and not (args.profiles and args.adapter_receipt):
            parser.error("The adapter suite requires --profiles and --adapter-receipt")
        if args.adapter_receipt and args.suite != "adapter":
            parser.error("--adapter-receipt applies to --suite adapter")
    try:
        return args.run(args)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())

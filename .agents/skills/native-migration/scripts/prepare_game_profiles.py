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
STARTERS = SKILL / "scripts/coverage_report.py"
STARTER_INPUTS = (
    STARTERS,
    Path("server/duel_decks.py"),
    Path("server/campaign_data/starter_decks.json"),
    Path("server/campaign_data/starter_cards.json"),
)
REGISTRATION_INPUTS = (Path("quorune/deck.py"), Path("quorune/carddb.py"))
RULES = Path("rust/rules-runtime")
RUNNER = Path("rust/native-cli")
POLICY = Path("rust/ai")
RECORD = Path("rust/game-api")
ADAPTER = Path("rust/python")
RECEIPT_KIND = "null-priority-game-profiles"

BASE_ROSTERS = ("interaction-roster.json", "mechanic-roster.json", "stateful-roster.json")
V4_ROSTERS = ("continuation-roster.json", "continuation-controls.json")
V5_ROSTER = "registered-roster.json"
POWDER_CREW = "The Powder Crew"
SCRY_DECKS = ASSETS / "interaction-decks.json"
SCRY_REFERENCE_DECK = "Jedit Board Control"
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
    "NP_NATIVE_SCRY_FORK_PACK": "scry-fork-v4",
}
RECORD_ENV = {
    "NP_NATIVE_LEGACY_RECORD_FIXTURE": "legacy",
    "NP_NATIVE_LEGACY_STACK_FIXTURE": "legacy-stack",
    "NP_NATIVE_LEGACY_RESOLUTION_FIXTURE": "legacy-resolution",
    "NP_NATIVE_LEGACY_SCRY_FORK_FIXTURE": "legacy-scry-fork",
}
TRANSCRIPT_ENV = {
    "NP_NATIVE_CERT_RECEIPT_DIR": "v1-transcripts",
    "NP_NATIVE_M2_CERT_RECEIPT_DIR": "v2-transcripts",
    "NP_NATIVE_M2_1_CERT_RECEIPT_DIR": "v3-transcripts",
    "NP_NATIVE_M2_2_CERT_RECEIPT_DIR": "v4-transcripts",
    "NP_NATIVE_M2_3_CERT_RECEIPT_DIR": "v5-transcripts",
    "NP_NATIVE_M2_4_CERT_RECEIPT_DIR": "v6-transcripts",
    "NP_NATIVE_COST_POWER_RECEIPT_DIR": "cost-power-transcripts",
    "NP_NATIVE_FIELD_EVIDENCE_DIR": "state-field-transcripts",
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
V5_ADAPTER_TESTS = (
    "tests.test_native_game_history.NativePrivateApplicationTests."
    "test_native_rewind_reopens_a_paired_boundary_with_two_humans_and_two_local_ai",
    "tests.test_native_game_history.NativePrivateApplicationTests."
    "test_real_ponder_private_order_reopens_then_offers_separate_shuffle_consent",
    "tests.test_native_game_history.NativePrivateApplicationTests."
    "test_breeding_pool_entry_choice_pauses_before_public_arrival",
    *V4_ADAPTER_TESTS,
)
CONSTRUCTED_ADAPTER_TESTS = (
    "tests.test_native_game_history.NativePrivateApplicationTests."
    "test_private_registered_city_local_adapter_preserves_held_ordinary_choice",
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
import _np_rules_native as native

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
    source_paths = runpy.run_path(str(repo / "rust/migration/build_native.py"))["source_paths"]
    inputs = set()
    for crate in (repo / RULES, repo / RECORD, repo / RUNNER, repo / POLICY):
        inputs.update(source_paths(repo, crate, include_tests=True))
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


def freeze_plan(
    args: argparse.Namespace,
    repo: Path,
    supplement: Path | None,
    registrations: Path | None,
    prior_powder: Path | None,
) -> list:
    plans = [(label, version, profile, tuple(repo / ASSETS / name for name in rosters))
             for label, version, profile, rosters in PACKS]
    if args.review_schema is not None or args.review_roster is not None or supplement is not None:
        if args.review_schema is None or args.review_schema < 4 or args.review_roster is None:
            raise ValueError("A next review schema (4 or higher) requires an explicit additional roster")
        extra = args.review_roster if args.review_roster.is_absolute() else repo / args.review_roster
        baseline = tuple(repo / ASSETS / name for name in BASE_ROSTERS)
        if args.review_schema >= 5:
            prior_roster, prior_supplement = (repo / ASSETS / name for name in V4_ROSTERS)
            plans.extend((
                ("stateful-v4", 4, "commander_review", (*baseline, prior_roster)),
                ("stateful-v4-witnesses", 4, "commander_review", (*baseline, prior_roster, prior_supplement)),
            ))
            baseline = (*baseline, prior_roster, prior_supplement)
        if args.review_schema >= 6:
            retained_v5 = (*baseline, repo / ASSETS / V5_ROSTER)
            if prior_powder is None:
                raise ValueError("V6 testing requires the retained V5 Powder Crew witness")
            plans.extend((
                ("stateful-v5", 5, "commander_review", retained_v5),
                ("stateful-v5-witnesses", 5, "commander_review", (*retained_v5, prior_powder)),
            ))
            rosters = (*retained_v5, prior_powder, extra)
            if registrations is not None:
                rosters = (*rosters, registrations)
        else:
            rosters = (*baseline, extra)
        plans.append((f"stateful-v{args.review_schema}", args.review_schema, "commander_review", rosters))
        if supplement is not None and supplement not in rosters:
            supplement = supplement if supplement.is_absolute() else repo / supplement
            plans.append((f"stateful-v{args.review_schema}-witnesses", args.review_schema,
                          "commander_review", (*rosters, supplement)))
    if args.constructed_roster is not None:
        plans.append(("constructed-v5", 5, "commander_review", (repo / args.constructed_roster,)))
    if args.snow_roster is not None:
        plans.append(("snow-v5", 5, "commander_review", (repo / args.snow_roster,)))
    if args.cost_power_roster is not None:
        plans.append(("cost-power-v5", 5, "commander_review", (repo / args.cost_power_roster,)))
    return plans


def roster_selection(
    repo: Path, output: Path, env: dict, mode: str, names: list[str], label: str, path: Path,
    *, db: Path | None = None,
) -> int:
    command = [sys.executable, "-B", str(repo / STARTERS), mode, "--output", str(path)]
    if db is not None:
        command.extend(("--db", str(db)))
    for name in names:
        command.extend(("--deck", name))
    return run_stage(repo, output, label, command, env)


def emit_pack(repo: Path, output: Path, env: dict, db: Path, stock: dict, plan: tuple) -> tuple[int, dict | None]:
    label, version, profile, rosters = plan
    pack = output / f"{label}.json"
    published = output / f"{label}-receipt.json"
    command = [sys.executable, "-B", str(repo / EXPORTER), "--pack-version", str(version), "--db", str(db),
               "--input", str(rosters[0]), "--output", str(pack), "--receipt", str(published)]
    for roster in rosters[1:]:
        command.extend(("--include-input", str(roster)))
    if profile:
        command.extend(("--profile", profile))
    if status := run_stage(repo, output, label, command, env):
        return status, None
    metadata = json.loads(published.read_bytes())
    pack_input = seal(pack)
    if metadata["extension_sha256"] != stock["sha256"] or metadata["output_sha256"] != pack_input["sha256"]:
        raise ValueError(f"Published evidence does not match the requested extension and output for {label}")
    return 0, {"artifact": pack_input, "producer": seal(published), "fingerprint": metadata["fingerprint"]}


def verify_registered_roster(pack: Path, rows: list[dict]) -> None:
    payload = json.loads(pack.read_bytes())
    if payload["schema_version"] != 6 or payload["provenance"]["profile"] != "commander_review":
        raise ValueError("Registered review requires the selected V6 Commander Review profile")
    ids = {card["name"]: card["id"] for card in payload["cards"]}
    expected = [
        {"name": row["name"], "scope": row["scope"], "entries": [
            {**entry, "card": ids[entry["card"]], "slot": position}
            for position, entry in enumerate(row["entries"])
        ]} for row in rows
    ]
    registrations = payload["registered_decks"]
    actual = [{key: value for key, value in row.items() if key != "id"} for row in registrations]
    if actual != expected or len({row["id"] for row in registrations}) != len(rows):
        raise ValueError("Issued pack changed an ordered registration or its physical entries")


def prepare_registration_checks(
    repo: Path, output: Path, env: dict, db: Path, stock: dict, registrations: Path,
    names: list[str], source_inputs: list[dict], source_commit: str,
) -> int:
    selected = json.loads(registrations.read_bytes())
    rows = selected["registrations"]
    if (selected["cards"] or selected["decks"] or [row["name"] for row in rows] != names
            or any(row["scope"] != "commander" for row in rows)):
        raise ValueError("Registration selector changed the requested ordered Commander scope")
    checks = []
    for index, row in enumerate(rows, 1):
        label = f"registration-{index}"
        roster = output / f"{label}-scope.json"
        write_json(roster, {"cards": [], "decks": [], "registrations": [row]})
        scope = seal(roster)
        plan = (label, 6, "commander_review", (roster,))
        code, pack = emit_pack(repo, output, env, db, stock, plan)
        checked_path(scope)
        if pack is not None:
            verify_registered_roster(Path(pack["artifact"]["path"]), [row])
        checks.append({"registration": row["name"], "scope": scope, "returncode": code,
                       "pack": pack, "log": seal(output / f"{label}.log")})
    check_head(repo, source_commit)
    for entry in source_inputs:
        checked_path(entry)
    write_json(output / "registration-checks.json", {
        "schema_version": 1, "source_commit": source_commit,
        "source_inputs": source_inputs, "checks": checks,
    })
    return int(any(check["returncode"] for check in checks))


def scry_reference_roster(repo: Path, path: Path) -> dict:
    source = seal(repo / SCRY_DECKS)
    original = json.loads(Path(source["path"]).read_bytes())
    matches = [deck for deck in original["decks"] if deck["name"] == SCRY_REFERENCE_DECK]
    if len(matches) != 1:
        raise ValueError("Expected the exact original registered Jedit Scry fixture deck")
    write_json(path, {"cards": [], "decks": matches})
    checked_path(source)
    return source


def verify_review_subset(primary: Path, witnesses: Path, *, expected_schema: int | None = None) -> None:
    original = json.loads(primary.read_bytes())
    expanded = original if witnesses == primary else json.loads(witnesses.read_bytes())
    if expected_schema is not None and (original["schema_version"] != expected_schema
                                        or original["provenance"]["profile"] != "commander_review"):
        raise ValueError(f"Review input is not a Commander Review schema {expected_schema} pack: {primary}")
    if (original["schema_version"] != expanded["schema_version"]
            or original["provenance"]["profile"] != expanded["provenance"]["profile"]):
        raise ValueError("Review witness catalog changes the primary schema or profile")
    old_provenance = dict(original["provenance"])
    new_provenance = dict(expanded["provenance"])
    if old_provenance.pop("profile_receipt", None) is None or new_provenance.pop("profile_receipt", None) is None:
        raise ValueError("Review input lacks its versioned profile receipt")
    for pack in (original, expanded):
        # The attestation over the whole program inventory changes with the scope.
        stamp = pack["provenance"]["profile_receipt"]
        expected = {key: value for key, value in stamp.items() if key != "card_programs_sha256"}
        if expected != {"profile": pack["provenance"]["profile"]}:
            raise ValueError("Review input has a different profile attestation")
    if old_provenance != new_provenance:
        raise ValueError("Review witness catalog changes primary source provenance")
    if original["schema_version"] < 5 and original["decks"] != expanded["decks"]:
        raise ValueError("Review witness catalog changes the older primary deck lists")
    for key in ("decks", "registered_decks"):
        if any(deck not in expanded.get(key, ()) for deck in original.get(key, ())):
            raise ValueError(f"Review witness catalog changes a primary {key} row")
    reference_cards = {card["id"]: card for card in expanded["cards"]}
    for card in original["cards"]:
        if reference_cards.get(card["id"]) != card:
            raise ValueError(f"Review witness catalog changes primary card {card['id']}")
    for derivative in original["token_definitions"]:
        if derivative not in expanded["token_definitions"]:
            raise ValueError("Review witness catalog changes a primary derivative")
    if "source_slots" in original or "source_slots" in expanded:
        left = original["source_slots"]
        right = expanded["source_slots"]
        fixed = lambda slots: {key: value for key, value in slots.items()
                               if key not in ("cards", "receipt_sha256")}
        if fixed(left) != fixed(right):
            raise ValueError("Review witness catalog changes the primary source-slot scope")
        indexed = {card["oracle_id"]: card for card in right["cards"]}
        for card in left["cards"]:
            if indexed.get(card["oracle_id"]) != card:
                raise ValueError(f"Review witness catalog changes source annotations for {card['oracle_id']}")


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
    output.mkdir(parents=True)
    command_env = os.environ.copy()
    command_env["PYTHONPATH"] = os.pathsep.join((str(stock.parent), str(repo)))
    py = [sys.executable, "-B"]
    supplement = args.review_supplement
    source_selections = []
    registrations = None
    prior_powder = None
    retain_v5_powder = args.review_schema is not None and args.review_schema >= 6 and not args.registration_checks_only
    if args.starter_deck or args.registration_deck or retain_v5_powder:
        source_selections = [seal(repo / path) for path in STARTER_INPUTS]
    if args.registration_deck:
        source_selections.extend(seal(repo / path) for path in REGISTRATION_INPUTS)
    if args.starter_deck:
        supplement = output / "selected-starter.json"
        status = roster_selection(repo, output, command_env, "starters", [args.starter_deck], "starter-selector", supplement)
        if status:
            return status
    if retain_v5_powder:
        if args.starter_deck == POWDER_CREW:
            prior_powder = supplement
        else:
            prior_powder = output / "prior-v5-powder.json"
            status = roster_selection(repo, output, command_env, "starters", [POWDER_CREW], "prior-v5-powder", prior_powder)
            if status:
                return status
    if args.registration_deck:
        registrations = output / "selected-registrations.json"
        status = roster_selection(repo, output, command_env, "registrations", args.registration_deck,
                                  "registration-selector", registrations, db=db)
        if status:
            return status
    for entry in source_selections:
        checked_path(entry)
    if args.registration_checks_only:
        source_inputs = [db_input, stock_input, *source_selections,
                         *(seal(path) for path in producer_sources(repo, [])), seal(registrations)]
        return prepare_registration_checks(repo, output, command_env, db, stock_input, registrations,
                                           args.registration_deck, source_inputs, args.source_commit)
    plans = freeze_plan(args, repo, supplement, registrations, prior_powder)
    if args.review_schema is not None and args.review_schema >= 5:
        original_roster = output / "scry-reference-deck.json"
        source_selections.append(scry_reference_roster(repo, original_roster))
        plans.append(("scry-fork-v4", 4, "commander_review", (original_roster,)))
    producer_inputs = [*source_selections, *(seal(path) for path in producer_sources(repo, plans))]
    packs = {}
    for plan in plans:
        status, pack = emit_pack(repo, output, command_env, db, stock_input, plan)
        if status:
            return status
        packs[plan[0]] = pack

    if registrations is not None:
        selected = json.loads(registrations.read_bytes())["registrations"]
        verify_registered_roster(output / "stateful-v6.json", selected)

    for label in packs:
        if label.endswith("-witnesses"):
            primary = label.removesuffix("-witnesses")
            verify_review_subset(output / f"{primary}.json", output / f"{label}.json")

    fixtures = {}
    legacy_cases = [("legacy", "pass", "pack-v1"), ("legacy-stack", "cast-response", "pack-v1"),
                    ("legacy-resolution", "cast-resolution", "pack-v1")]
    if "scry-fork-v4" in packs:
        legacy_cases.append(("legacy-scry-fork", "scry-fork", "scry-fork-v4"))
    for name, case, pack_name in legacy_cases:
        directory = output / name
        command = [*py, str(repo / LEGACY), "--repo", str(repo), "--pack", str(output / f"{pack_name}.json"),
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
    paths.update({name: checked_path(entry) for name, entry in prepared["fixtures"].items()})
    paths["card-database"] = checked_path(prepared["card_database"])
    return game_env(paths, prepared["additional_schema"])


def game_env(paths: dict[str, Path], schema: int | None = None) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if not key.startswith("NP_NATIVE_")}
    for roles in (PACK_ENV, RECORD_ENV):
        env.update({key: str(paths[name]) for key, name in roles.items() if name in paths})
    if schema is not None and (type(schema) is not int or schema < 4):
        raise ValueError("Invalid additional pack schema")
    if schema is not None and f"stateful-v{schema}" not in paths:
        raise ValueError(f"Prepared inputs are missing requested review schema {schema}")
    if (schema is not None and schema >= 5
            and not {"scry-fork-v4", "legacy-scry-fork"}.issubset(paths)):
        raise ValueError("Prepared V5 inputs require the exact paired older held-Scry reference")
    for version in sorted({4, 5, 6} | ({schema} if schema is not None else set())):
        label = f"stateful-v{version}"
        if label not in paths:
            if f"{label}-witnesses" in paths:
                raise ValueError(f"Witness pack requires the exact primary {label} input")
            continue
        primary = paths[label]
        witnesses = paths.get(f"{label}-witnesses", primary)
        verify_review_subset(primary, witnesses, expected_schema=version)
        env[f"NP_NATIVE_GAME_PACK_V{version}_PRIMARY"] = str(primary)
        env[f"NP_NATIVE_GAME_PACK_V{version}"] = str(witnesses)
    for label, variable in (("constructed-v5", "NP_NATIVE_CONSTRUCTED_PACK_V5"),
                            ("snow-v5", "NP_NATIVE_SNOW_PACK_V5"),
                            ("cost-power-v5", "NP_NATIVE_COST_POWER_PACK")):
        if (control := paths.get(label)) is not None:
            verify_review_subset(control, control, expected_schema=5)
            env[variable] = str(control)
    env["MTG_CARD_DB"] = str(paths["card-database"])
    return env


def existing_inputs(pairs: list[str], repo: Path, suite: str) -> dict[str, dict]:
    names = {*PACK_ENV.values(), *RECORD_ENV.values(), "card-database", "stateful-v4", "stateful-v4-witnesses",
             "stateful-v5", "stateful-v5-witnesses", "stateful-v6", "stateful-v6-witnesses",
             "constructed-v5", "snow-v5", "cost-power-v5"}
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
    if "legacy-scry-fork" in inputs and "scry-fork-v4" not in inputs:
        raise ValueError("The held Scry fork fixture requires its exact source Catalog")
    return inputs


def run_adapter(repo: Path, output: Path, env: dict[str, str], receipt: Path, prepared: dict) -> dict:
    receipt_input = seal(receipt)
    build = json.loads(receipt.read_bytes())
    if build["source_commit"] != prepared["source_commit"] or build["features"] != ["native-game"]:
        raise ValueError("Adapter differs from the expected source or feature selection")
    library = Path(build["library"]).resolve(strict=True)
    module_directory = Path(build["module_directory"]).resolve(strict=True)
    stock = Path(prepared["stock_extension"]["path"])
    library_input = seal(library)
    if (library.parent != module_directory or library == stock
            or library.name not in ("_np_rules_native.pyd", "_np_rules_native.so")
            or library_input["sha256"] != build["binary_sha256"]):
        raise ValueError("Adapter does not match the separate verified binary")
    source_digests = runpy.run_path(str(repo / "rust/migration/build_native.py"))["source_digests"]
    if source_digests(repo, repo / ADAPTER) != build["source_sha256"]:
        raise ValueError("Adapter build inputs differ from the checkout")
    cases = [("NP_NATIVE_GAME_PACK_V3", ADAPTER_TESTS)]
    if "NP_NATIVE_GAME_PACK_V4" in env:
        cases.append(("NP_NATIVE_GAME_PACK_V4", V4_ADAPTER_TESTS))
    if "NP_NATIVE_GAME_PACK_V5" in env:
        env = {**env, "NP_NATIVE_NEXT_CERT_PACK": env["NP_NATIVE_GAME_PACK_V5"]}
        cases.append(("NP_NATIVE_GAME_PACK_V5", V5_ADAPTER_TESTS))
        cases.append(("NP_NATIVE_GAME_PACK_V3", ("tests.test_native_catalog_reopen.NativeCatalogReopenTests",)))
    if "NP_NATIVE_CONSTRUCTED_PACK_V5" in env:
        cases.append(("NP_NATIVE_CONSTRUCTED_PACK_V5", CONSTRUCTED_ADAPTER_TESTS))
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
    env["NP_NATIVE_STATE_EVIDENCE_DIR"] = env["NP_NATIVE_FIELD_EVIDENCE_DIR"]
    env["CARGO_TARGET_DIR"] = str(args.cargo_target_dir.resolve())
    env["CARGO_BUILD_JOBS"] = str(args.jobs)
    env["PYO3_PYTHON"] = sys.executable
    common = ["cargo", "test", "--locked"]
    if args.offline:
        common.append("--offline")
    sources = [seal(path) for path in cargo_sources(repo)]
    result = {}
    commands = (("strict", RULES, "strict-suite", ["-p", "np-rules-native", "-p", "np-native-cli", "-p", "np-ai", "-p", "np-rule-kernel", "--no-fail-fast"]),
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
    supplemental = first.add_mutually_exclusive_group()
    supplemental.add_argument("--review-supplement", type=Path)
    supplemental.add_argument("--starter-deck", help="Exact original published list for the wider review pack")
    first.add_argument("--registration-deck", action="append", default=[], help="Exact published Commander deck in role order")
    first.add_argument("--registration-checks-only", action="store_true", help="Issue each selected registration independently")
    first.add_argument("--constructed-roster", type=Path, help="Exact private registered Constructed control")
    first.add_argument("--snow-roster", type=Path, help="Exact Snow mana and source controls")
    first.add_argument("--cost-power-roster", type=Path, help="Exact V5 live power and cast-price controls")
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
    if args.command == "prepare":
        if args.starter_deck and not (args.review_schema and args.review_roster):
            parser.error("--starter-deck requires --review-schema and --review-roster")
        if args.registration_deck and args.review_schema != 6:
            parser.error("--registration-deck requires --review-schema 6")
        if args.registration_checks_only and not args.registration_deck:
            parser.error("--registration-checks-only requires at least one --registration-deck")
        if args.registration_deck and not args.registration_checks_only and not args.review_roster:
            parser.error("The combined registered review requires an explicit --review-roster")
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

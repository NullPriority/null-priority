"""Export a source-pinned native-game catalog using the offline V2 compiler."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.card_programs.model import CARD_PROGRAM_SCHEMA_VERSION
from quorune.card_programs.validation import card_source_hashes
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry, DeckLoader
from quorune.oracle_ir import ORACLE_COMPILER_VERSION
from quorune.preflight import PREFLIGHT_SCHEMA_VERSION, semantic_preflight
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.native_pack.lowering import PackError, inspect_abilities, lower_card
from scripts.native_pack.context import LoweringContext, canonical_json, is_int_in_range


PACK_SCHEMA_VERSION = 1
PACK_SCHEMA_VERSIONS = (1, 2, 3, 4, 5, 6)
PROFILE = "commander_review"
AUTHORING_PROFILES = ("traditional", "commander_duel", PROFILE)
AUTHORING_INPUTS = ("quorune", "rules", "mechanics", "schemas", "pyproject.toml")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PackError(f"duplicate input field {key!r}")
        result[key] = value
    return result


def _listed_names(names, description):
    if not isinstance(names, list) or any(type(name) is not str or not name.strip() for name in names):
        raise PackError(f"{description} must be an array of nonempty exact card names")
    if len(set(names)) != len(names):
        raise PackError(f"{description} has a repeated name")
    return names


def _parse_input(config):
    if (not isinstance(config, dict) or not {"cards", "decks"} <= config.keys()
            or config.keys() - {"cards", "decks", "registrations"} or not isinstance(config["decks"], list)):
        raise PackError("input requires cards and decks arrays with optional registrations")
    names = set(_listed_names(config["cards"], "cards"))
    deck_names = set()
    for deck in config["decks"]:
        if (not isinstance(deck, dict) or set(deck) != {"name", "commander", "main"}
                or type(deck["name"]) is not str or not deck["name"].strip()
                or type(deck["commander"]) is not str or not deck["commander"].strip()
                or not isinstance(deck["main"], list)):
            raise PackError("each deck requires name, one commander name and a main array")
        if deck["name"] in deck_names:
            raise PackError(f"duplicate deck name {deck['name']!r}")
        deck_names.add(deck["name"])
        names.add(deck["commander"])
        main_names = []
        for entry in deck["main"]:
            if (not isinstance(entry, dict) or set(entry) != {"card", "quantity"}
                    or not is_int_in_range(entry["quantity"], 1, 99)):
                raise PackError(f"{deck['name']}: each deck entry requires card name and quantity from 1 to 99")
            main_names.append(entry["card"])
        names.update(_listed_names(main_names, f"{deck['name']} main"))
        if deck["commander"] in main_names:
            raise PackError(f"{deck['name']}: commander must be outside main")
        if sum(entry["quantity"] for entry in deck["main"]) != 99:
            raise PackError(f"{deck['name']}: a Commander deck needs 99 main cards and one commander")
    if "registrations" in config:
        from scripts.native_pack.registration import source_names

        names.update(source_names(config["registrations"]))
    if not names:
        raise PackError("input is empty")
    return sorted(names), config["decks"]


def merge_inputs(primary, additional):
    _parse_input(primary)
    _parse_input(additional)
    merged = {"cards": sorted(set(primary["cards"]).union(additional["cards"])),
              "decks": [*primary["decks"], *additional["decks"]]}
    if "registrations" in primary or "registrations" in additional:
        merged["registrations"] = [*primary.get("registrations", ()), *additional.get("registrations", ())]
    _parse_input(merged)
    return merged


def _source_revision():
    revision = subprocess.check_output(("git", "rev-parse", "HEAD"), cwd=ROOT, encoding="utf-8").strip()
    changed = subprocess.check_output(("git", "status", "--porcelain", "--", *AUTHORING_INPUTS), cwd=ROOT, encoding="utf-8")
    if changed:
        raise PackError("compiler, rules or source schema has working edits and cannot be pinned to HEAD")
    return revision


def _check_database(db, snapshot):
    pinned = snapshot["card_data_snapshot"]
    metadata = db.metadata()
    fields = {
        "schema_version": pinned["database_schema_version"],
        "oracle_source_sha256": pinned["oracle_bulk"]["sha256"],
        "rulings_source_sha256": pinned["rulings_bulk"]["sha256"],
        "card_count": str(pinned["oracle_bulk"]["oracle_id_count"]),
        "ruling_count": str(pinned["rulings_bulk"]["ruling_count"]),
    }
    if any(metadata.get(key) != expected for key, expected in fields.items()):
        raise PackError("card database provenance differs from the tracked pinned Oracle and rulings snapshot")
    return metadata


def _lookup_records(db, names):
    records = {}
    for name in names:
        try:
            record = db.lookup(name, fuzzy=False)
        except KeyError as error:
            raise PackError(f"card {name!r} is absent from the pinned catalog") from error
        if record.name != name:
            raise PackError(f"card {name!r} must use the exact pinned name {record.name!r}")
        records[name] = record
    return records


def _check_decks(db, decks, records, *, inventory=False):
    packed = []
    issues_by_deck = {}
    loader = DeckLoader(db)
    for deck in decks:
        commander_name = deck["commander"]
        commander = records[commander_name]
        main = deck["main"]
        deck_definition = DeckDefinition(
            deck["name"],
            [DeckEntry(commander_name, 1, "commander"), *(DeckEntry(entry["card"], entry["quantity"]) for entry in main)],
            [commander_name],
        )
        issues = loader.validate_commander_deck(deck_definition)
        if issues and not inventory:
            raise PackError(f"{deck['name']}: {' | '.join(issues)}")
        issues_by_deck[deck["name"]] = issues
        packed.append({"name": deck["name"], "commander": commander.oracle_id,
                       "main": [{"card": records[entry["card"]].oracle_id, "quantity": entry["quantity"]} for entry in main]})
    return packed, issues_by_deck


def _trusted_card(db, record, row, program, capabilities, profile):
    if (program is None or row["status"] != "fully_playable" or not row["card_program_strict_capability_ready"]
            or row.get("source_hash_match") is not True or row["unresolved"] or program.residuals):
        binding = row.get("card_program_runtime_binding") or {}
        raise PackError(f"incomplete CardProgram V2 admission: status={row['status']}, "
                        f"unresolved={row['unresolved']}, blockers={binding.get('blockers', [])}")
    runtime_binding = bind_card_program_runtime(program, capability_registry=capabilities, profile=profile)
    if not runtime_binding["strict_capability_ready"]:
        raise PackError(f"direct CardProgram binding denied: {runtime_binding['blockers']}")
    if (program.oracle_id != record.oracle_id or program.schema_version != CARD_PROGRAM_SCHEMA_VERSION
            or program.compiler_version != ORACLE_COMPILER_VERSION
            or card_source_hashes(db, record) != (program.oracle_source_hash, program.rulings_source_hash)
            or program.faces[0].type_line != record.type_line):
        raise PackError("compiled program identity, source/rulings hashes or printed types do not match the pinned card")


def _checked_source_slots(record, program, assessed, checked, card, findings):
    if (checked is None or checked.fingerprint != assessed["card_program_fingerprint"]
            or checked.oracle_id != program.oracle_id
            or checked.oracle_source_hash != program.oracle_source_hash
            or checked.rulings_source_hash != program.rulings_source_hash
            or tuple(face.face_id for face in checked.faces) != tuple(face.face_id for face in program.faces)):
        raise PackError("assessed stock-source program does not bind the same original Oracle card and face scope")
    direct_body, stock_body = program.to_dict(), checked.to_dict()
    if direct_body["abilities"] != stock_body["abilities"] or direct_body["residuals"] != stock_body["residuals"]:
        raise PackError("assessed stock-source and direct printed programs differ in bound ability slots or residuals")
    by_key = {ability["semantic_key"]: ability for ability in direct_body["abilities"]}
    native = {ability["id"]: ability for ability in card["abilities"]}
    slots = []
    for finding in findings:
        slot = finding["source_slot"]
        slot["face_id"] = by_key[slot["key"]]["face_id"]
        if slot["representation"]["kind"] == "ability":
            slot["representation"]["wire_sha256"] = hashlib.sha256(canonical_json(native[slot["key"]])).hexdigest()
        slots.append(slot)
    native_keys = {slot["key"] for slot in slots if slot["representation"]["kind"] == "ability"}
    implicit = any(ability["kind"]["kind"] == "spell" and ability["id"] not in native_keys
                   for ability in card["abilities"])
    return {
        "oracle_id": record.oracle_id,
        "card_program_fingerprint": program.fingerprint,
        "stock_preflight_program_fingerprint": checked.fingerprint,
        "implicit_permanent_spell": implicit,
        "slots": slots,
    }


def _provenance(source_revision, snapshot, metadata, capabilities, *, pack_version=1, profile=PROFILE):
    if not capabilities.evidence_fingerprint:
        raise PackError("verified capability evidence is required for a native pack")
    pins = {
        "source_revision": source_revision, "compiler_version": ORACLE_COMPILER_VERSION,
        "card_program_schema_version": CARD_PROGRAM_SCHEMA_VERSION, "profile": profile,
        "rules_source_sha256": snapshot["source_sha256"], "oracle_source_sha256": metadata["oracle_source_sha256"],
        "rulings_source_sha256": metadata["rulings_source_sha256"], "capability_registry_fingerprint": capabilities.fingerprint,
        "capability_evidence_fingerprint": capabilities.evidence_fingerprint,
    }
    if pack_version >= 2:
        from quorune.native_rules import native

        authoring = subprocess.check_output(("git", "ls-tree", "-r", "-z", source_revision, "--", *AUTHORING_INPUTS), cwd=ROOT)
        pins["authoring_inputs_sha256"] = hashlib.sha256(authoring).hexdigest()
        with Path(native.__file__).open("rb") as extension:
            pins["producer_extension_sha256"] = hashlib.file_digest(extension, "sha256").hexdigest()
    return pins


def _profile_scope(profile, pack_version, decks):
    if profile not in AUTHORING_PROFILES or (pack_version < 3 and profile != PROFILE):
        raise PackError("An explicit non-review capability profile requires schema-v3 authoring")
    if decks and profile != PROFILE:
        raise PackError("Only configured commander_review decks can be packaged; other profiles currently have a card-proof roster only")


def _profile_receipt(profile, cards):
    source_programs = [[card["id"], card["source"]["card_program_fingerprint"]] for card in cards]
    proof = {"profile": profile, "programs": source_programs}
    return {"profile": profile, "card_programs_sha256": hashlib.sha256(canonical_json(proof)).hexdigest()}


def export_pack(db_path, config, *, source_revision, pack_version=PACK_SCHEMA_VERSION, profile=PROFILE):
    names, decks = _parse_input(config)
    _profile_scope(profile, pack_version, decks)
    snapshot = json.loads((ROOT / "rules/manifest.json").read_bytes())
    with CardDatabase(db_path) as db:
        metadata = _check_database(db, snapshot)
        records = _lookup_records(db, names)
        packed_decks, _ = _check_decks(db, decks, records)
        if "registrations" in config and pack_version < 5:
            raise PackError("registered deck input requires schema-v5")
        checked_programs = {} if pack_version >= 4 else None
        report = semantic_preflight(
            db, DeckDefinition("Native pack roster", [DeckEntry(name) for name in names], []),
            capability_profile=profile, collect_source_diagnostics=True, checked_card_programs=checked_programs,
        )
        rows = {row["oracle_id"]: row for row in report["cards"]}
        packed_cards, witness, errors, tokens = [], [], [], []
        source_slots = []
        capabilities = load_default_capability_registry()
        registry = SemanticRegistry()
        for record in records.values():
            row = rows[record.oracle_id]
            try:
                program = compile_best_available_card_program(
                    db, record, semantic_registry=registry, capability_registry=capabilities, capability_profile=profile,
                )
                _trusted_card(db, record, row, program, capabilities, profile)
                context = LoweringContext(record, program, capabilities, pack_version)
                if checked_programs is None:
                    card = lower_card(record, program, context=context)
                else:
                    inspected = inspect_abilities(record, program, context=context)
                    card = lower_card(record, program, context=context, inspected=inspected)
                    source_slots.append(_checked_source_slots(
                        record, program, row, checked_programs.get(record.oracle_id), card, inspected[3],
                    ))
            except ValueError as error:
                errors.append(f"{record.name} ({record.oracle_id}): {error}")
                continue
            packed_cards.append(card)
            tokens.extend(context.token_definitions.values())
            witness.append({
                "name": record.name, "oracle_id": record.oracle_id, "source": card["source"],
                "trust": program.trust_closure["trust_basis"], "strict_capability_ready": True,
                "preflight_card_program_fingerprint": row["card_program_fingerprint"],
                "source_abilities": [{"key": ability.key, "event": ability.event,
                                      "template": ability.provenance.get("template_id"),
                                      "capabilities": ability.capability_dependencies} for ability in program.abilities],
                "native_abilities": [ability["id"] for ability in card["abilities"]],
                "derived_tokens": [definition["id"] for definition in context.token_definitions.values()],
            })
        if errors:
            raise PackError("native admission failed for required card definitions:\n" + "\n".join(errors))
        from scripts.native_pack.registration import lower as lower_registrations

        registered = lower_registrations(db, records, config.get("registrations", []),
                                         version=pack_version, profile=profile, registry=registry)
    payload = {
        "schema_version": pack_version, "cards": packed_cards, "decks": packed_decks,
        "provenance": _provenance(source_revision, snapshot, metadata, capabilities, pack_version=pack_version, profile=profile),
    }
    if pack_version >= 2:
        payload["token_definitions"] = tokens
    if pack_version >= 3:
        payload["provenance"]["profile_receipt"] = _profile_receipt(profile, packed_cards)
    if pack_version >= 4:
        source_receipt = {
            "schema_version": 1, "stock_preflight_schema_version": PREFLIGHT_SCHEMA_VERSION,
            "profile": profile, "cards": source_slots,
        }
        source_receipt["receipt_sha256"] = hashlib.sha256(canonical_json(source_receipt)).hexdigest()
        payload["source_slots"] = source_receipt
    if registered:
        payload["registered_decks"] = registered
    payload["fingerprint"] = hashlib.sha256(canonical_json(payload)).hexdigest()
    return payload, witness


def _write(path, data):
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _inventory(args, config, revision):
    from scripts.native_pack.inventory import analyze, capture, from_verified_corpus, validate_snapshot

    names, decks = _parse_input(config)
    _profile_scope(args.profile, args.pack_version, decks)
    snapshot = json.loads((ROOT / "rules/manifest.json").read_bytes())
    capabilities = load_default_capability_registry()
    input_sha256 = hashlib.sha256(canonical_json(config)).hexdigest()
    with CardDatabase(args.db) as db:
        metadata = _check_database(db, snapshot)
        records = _lookup_records(db, names)
        packed_decks, deck_issues = _check_decks(db, decks, records, inventory=True)
        provenance = _provenance(revision, snapshot, metadata, capabilities, profile=args.profile)
        if args.read_corpus:
            if args.profile != PROFILE:
                raise PackError("The original pinned corpus was compiled for commander_review")
            envelope = from_verified_corpus(
                db, args.db, args.read_corpus, args.census_dir, records, capabilities, provenance, input_sha256,
                ROOT / ".agents/skills/native-migration/scripts/capture_programs.py",
            )
            programs = None
        elif args.read_intermediate:
            envelope = json.loads(args.read_intermediate.read_bytes(), object_pairs_hook=_unique_object)
            validate_snapshot(envelope, records, provenance, input_sha256)
            programs = None
        else:
            envelope, programs = capture(db, records, capabilities, provenance, input_sha256)
            if args.write_intermediate:
                _write(args.write_intermediate, canonical_json(envelope) + b"\n")
        report = analyze(db, envelope, records, decks, packed_decks, deck_issues, programs=programs,
                         capabilities=capabilities, schema_version=args.pack_version)
    _write(args.output, canonical_json(report) + b"\n")
    print(f"Native inventory {report['distinct_cards']} Oracle IDs: {report['card_status_counts']}")
    return 0


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", type=Path, required=True)
    cli.add_argument("--input", type=Path, required=True, help="JSON object containing cards and decks arrays")
    cli.add_argument("--include-input", type=Path, action="append", default=[], help="Merge an exact additional cards/decks input (repeatable)")
    cli.add_argument("--pack-version", type=int, choices=PACK_SCHEMA_VERSIONS, default=PACK_SCHEMA_VERSION)
    cli.add_argument("--profile", choices=AUTHORING_PROFILES, default=PROFILE, help="Exact stock capability profile for compilation and binding")
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--receipt", type=Path, help="Write the source/V2/ability coverage evidence separately")
    cli.add_argument("--inventory", action="store_true", help="Report coverage and native gaps without exporting a game pack")
    intermediate = cli.add_mutually_exclusive_group()
    intermediate.add_argument("--write-intermediate", type=Path, help="Write private versioned compiler output for re-lowering")
    intermediate.add_argument("--read-intermediate", type=Path, help="Analyze a same-source private intermediate without recompiling")
    intermediate.add_argument("--read-corpus", type=Path, help="Analyze a roster from a completed verified private corpus")
    cli.add_argument("--census-dir", type=Path, help="Pinned four-report census receipt used to verify --read-corpus")
    args = cli.parse_args()
    if (args.write_intermediate or args.read_intermediate or args.read_corpus) and not args.inventory:
        cli.error("intermediate files are available only with --inventory")
    if bool(args.read_corpus) != bool(args.census_dir):
        cli.error("--read-corpus and --census-dir are required together")
    if args.inventory and args.receipt is not None:
        cli.error("--receipt is only available for a game pack export")
    paths = [path.resolve() for path in (args.db, args.input, *args.include_input, args.output, args.receipt,
                                        args.read_intermediate, args.write_intermediate) if path is not None]
    if len(paths) != len(set(paths)):
        cli.error("database, input, output, receipt and intermediate must use distinct paths")
    try:
        primary = args.input.read_bytes()
        config = json.loads(primary, object_pairs_hook=_unique_object)
        source_digests = [hashlib.sha256(primary).hexdigest()]
        for included in args.include_input:
            additional = included.read_bytes()
            config = merge_inputs(config, json.loads(additional, object_pairs_hook=_unique_object))
            source_digests.append(hashlib.sha256(additional).hexdigest())
        revision = _source_revision()
        if args.inventory:
            return _inventory(args, config, revision)
        artifact, witness = export_pack(args.db, config, source_revision=revision, pack_version=args.pack_version, profile=args.profile)
        encoded = canonical_json(artifact) + b"\n"
        _write(args.output, encoded)
        if args.receipt:
            from quorune.native_rules import native

            receipt = {
                "fingerprint": artifact["fingerprint"], "output_sha256": hashlib.sha256(encoded).hexdigest(),
                "input_sha256": source_digests[0], "included_input_sha256": source_digests[1:],
                "merged_input_sha256": hashlib.sha256(canonical_json(config)).hexdigest(), "provenance": artifact["provenance"],
                "extension_sha256": hashlib.sha256(Path(native.__file__).read_bytes()).hexdigest(),
                "exporter_sha256": {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                                   for path in (Path(__file__).resolve(), *sorted((ROOT / "scripts/native_pack").glob("*.py")))},
                "cards": witness, "decks": [{"name": deck["name"], "quantity": 100} for deck in artifact["decks"]],
            }
            _write(args.receipt, canonical_json(receipt) + b"\n")
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError) as error:
        cli.exit(1, f"Native card pack: {error}\n")
    print(f"Exported {len(artifact['cards'])} native card definitions and {len(artifact['decks'])} decks ({artifact['fingerprint']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Private, versioned analysis of native lowering without producing a game pack."""

from collections import Counter, defaultdict
import gzip
from itertools import combinations
import json
import runpy
from time import monotonic

from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime, deck_component_binding_snapshot
from quorune.card_programs.model import CardProgram
from quorune.card_programs.runtime_requirements import deck_requirement_snapshot
from quorune.card_programs.validation import card_source_hashes
from quorune.semantics import SemanticRegistry

from scripts.native_pack.lowering import PackError, inspect_abilities, lower_card
from scripts.native_pack.context import LoweringContext


FORMAT = "null-priority-private-v2-inventory"
SCHEMA_VERSION = 1


def capture(db, records, capabilities, provenance, input_sha256):
    registry = SemanticRegistry()
    rows, programs = {}, {}
    started = monotonic()
    profile = provenance["profile"]
    with deck_component_binding_snapshot(), deck_requirement_snapshot():
        for number, record in enumerate(records.values(), start=1):
            row = {}
            try:
                program = compile_best_available_card_program(
                    db, record, semantic_registry=registry, capability_registry=capabilities,
                    capability_profile=profile,
                )
                binding = bind_card_program_runtime(program, capability_registry=capabilities, profile=profile)
            except (KeyError, ValueError) as error:
                row["compile_error_type"] = type(error).__name__
            else:
                programs[record.oracle_id] = program
                row["program"] = program.to_dict()
                row["strict_capability_ready"] = binding["strict_capability_ready"]
                # Keep whatever details are needed to diagnose source mismatches private.
                row["blockers"] = binding["blockers"]
            rows[record.oracle_id] = row
            if number % 50 == 0:
                print(f"V2 inventory checked {number}/{len(records)} records in {monotonic() - started:.1f}s", flush=True)
    return {
        "format": FORMAT, "schema_version": SCHEMA_VERSION, "provenance": provenance,
        "input_sha256": input_sha256, "cards": rows,
    }, programs


def validate_snapshot(snapshot, records, provenance, input_sha256):
    if (not isinstance(snapshot, dict) or snapshot.get("format") != FORMAT
            or snapshot.get("schema_version") != SCHEMA_VERSION or snapshot.get("provenance") != provenance
            or snapshot.get("input_sha256") != input_sha256 or not isinstance(snapshot.get("cards"), dict)
            or set(snapshot["cards"]) != {record.oracle_id for record in records.values()}):
        raise PackError("private V2 inventory format, profile, input or source provenance differs")


def from_verified_corpus(db, db_path, directory, census_directory, records, capabilities, provenance, input_sha256, capture_script):
    """Recover a selected roster from the completed, independently pinned offline capture."""
    capture = runpy.run_path(str(capture_script))
    index_path = directory / "index.json"
    if not index_path.is_file():
        raise PackError("private corpus index is unavailable")
    index = json.loads(index_path.read_bytes())
    if index.get("status") != "complete" or index.get("differences") != []:
        raise PackError("private corpus must reconcile the complete pinned census before reuse")
    census, expected = capture["census_inputs"](census_directory)
    head, authoring_pins = capture["producer_pins"](db_path, capabilities, census, expected)
    roster = capture["corpus_roster"](db, expected)
    _, checked_index = capture["open_index"](directory, head, authoring_pins, roster, index["block_size"])
    selected = {record.oracle_id for record in records.values()}
    totals = {scope: capture["counters"]() for scope in capture["CENSUS_NAMES"]}
    rows = {}
    offset = 0
    for number, receipt in enumerate(checked_index["blocks"]):
        membership = roster[offset:offset + checked_index["block_size"]]
        verified = capture["check_block"](checked_index, directory, receipt, number, membership)
        capture["merge"](totals, verified)
        if any(oracle_id in selected for oracle_id, _ in membership):
            compressed = (directory / receipt["name"]).read_bytes()
            if capture["sha256"](compressed) != receipt["sha256"]:
                raise PackError("private corpus changed during extraction")
            block = json.loads(gzip.decompress(compressed))
            for row in block["cards"]:
                oracle_id = row["oracle_id"]
                if oracle_id not in selected:
                    continue
                if "program" not in row:
                    rows[oracle_id] = {"compile_error_type": "CorpusConstructionError"}
                else:
                    binding = row.get("runtime_binding", {})
                    rows[oracle_id] = {"program": row["program"],
                                       "strict_capability_ready": binding.get("strict_capability_ready", False),
                                       "blockers": binding.get("blockers", [])}
        offset += len(membership)
    if offset != len(roster) or set(rows) != selected or capture["reconcile"](totals, expected):
        raise PackError("private corpus roster or pinned coverage totals disagree")
    return {
        "format": FORMAT, "schema_version": SCHEMA_VERSION, "provenance": provenance,
        "input_sha256": input_sha256, "cards": rows,
        "source_capture": {"input_key": checked_index["input_key"], "producer_revision": checked_index["producer_revision"]},
    }


def _upstream_residuals(program):
    return [{"kind": value.get("kind"), "face_id": value.get("face_id"), "residual_id": value.get("residual_id"),
             "line": (value.get("span") or {}).get("line")} for value in program.residuals if value.get("material")]


def _shape_classification(ability):
    """Publish stable owner IDs and shapes, excluding literal instruction text."""
    if ability["handler_ids"]:
        return [f"handler:{name}" for name in ability["handler_ids"] if name]
    if ability["effect_ops"]:
        return [f"effect:{name}" for name in ability["effect_ops"] if name]
    return [f"template:{ability['template']}" if ability["template"] else f"event:{ability['event']}"]


def analyze(db, snapshots, records, decks, packed_decks, deck_issues, *, programs=None, capabilities=None, schema_version=1):
    records_by_id = {record.oracle_id: record for record in records.values()}
    inventory = {}
    mechanics = defaultdict(lambda: {"cards": set(), "source_paths": set(), "templates": set(), "capabilities": set()})
    upstream_cards = defaultdict(set)
    for oracle_id, captured in snapshots["cards"].items():
        record = records_by_id[oracle_id]
        row = {"name": record.name, "oracle_id": oracle_id, "abilities": [], "residuals": []}
        inventory[oracle_id] = row
        if "program" not in captured:
            row.update(status="blocked_upstream", issue="CardProgram construction failed",
                       error_type=captured.get("compile_error_type"))
            upstream_cards["card_program_construction"].add(oracle_id)
            continue
        program = programs[oracle_id] if programs is not None else CardProgram.from_dict(captured["program"])
        if (program.oracle_id != oracle_id or program.compiler_version != snapshots["provenance"]["compiler_version"]
                or card_source_hashes(db, record) != (program.oracle_source_hash, program.rulings_source_hash)):
            row.update(status="blocked_upstream", issue="CardProgram identity or source/rulings binding differs")
            upstream_cards["source_binding"].add(oracle_id)
            continue
        row["card_program_fingerprint"] = program.fingerprint
        row["trust_basis"] = program.trust_closure["trust_basis"]
        row["residuals"] = _upstream_residuals(program)
        context = LoweringContext(record, program, capabilities, schema_version)
        inspected = inspect_abilities(record, program, context=context)
        row["abilities"] = inspected[3]
        for ability in row["abilities"]:
            if ability["status"] != "blocked_native":
                continue
            for key in _shape_classification(ability):
                evidence = mechanics[key]
                evidence["cards"].add(oracle_id)
                evidence["source_paths"].add(ability["key"])
                if ability["template"]:
                    evidence["templates"].add(ability["template"])
                evidence["capabilities"].update(ability["capabilities"])
        if row["residuals"] or not captured["strict_capability_ready"]:
            row.update(status="blocked_upstream", issue="material residual or incomplete Python runtime binding",
                       binding_blocker_count=len(captured["blockers"]))
            for residual in row["residuals"]:
                upstream_cards[f"residual:{residual['kind']}"].add(oracle_id)
            if not captured["strict_capability_ready"]:
                upstream_cards["runtime_binding"].add(oracle_id)
            continue
        try:
            projected = lower_card(record, program, inspected=inspected, context=context)
        except ValueError as error:
            row.update(status="blocked_native", issue=str(error))
            if not any(ability["status"] != "lowered" for ability in row["abilities"]):
                category = str(error).split(": ", 1)[0].split(" '", 1)[0]
                mechanics[f"card_form:{category}"]["cards"].add(oracle_id)
        else:
            row.update(status="lowered", native_ability_ids=[ability["id"] for ability in projected["abilities"]],
                       native_token_ids=list(context.token_definitions))

    deck_rows = []
    memberships = defaultdict(list)
    for deck, packed in zip(decks, packed_decks, strict=True):
        identities = {packed["commander"]: 1, **{entry["card"]: entry["quantity"] for entry in packed["main"]}}
        for oracle_id in identities:
            memberships[oracle_id].append(deck["name"])
        by_status = Counter(inventory[oracle_id]["status"] for oracle_id in identities)
        by_quantity = Counter()
        for oracle_id, quantity in identities.items():
            by_quantity[inventory[oracle_id]["status"]] += quantity
        deck_rows.append({
            "name": deck["name"], "commander_oracle_id": packed["commander"],
            "card_ids": sorted(identities), "distinct_cards": len(identities),
            "status_counts": dict(by_status), "physical_status_counts": dict(by_quantity),
            "deck_validation_issues": deck_issues[deck["name"]],
        })
    for oracle_id, row in inventory.items():
        row["decks"] = memberships[oracle_id]
    intersections = [
        {"decks": [left["name"], right["name"]], "distinct_cards": len(set(left["card_ids"]) & set(right["card_ids"]))}
        for left, right in combinations(deck_rows, 2)
    ]
    ranked = [{
        "shape": shape, "card_ids": sorted(evidence["cards"]), "cards": len(evidence["cards"]),
        "source_paths": len(evidence["source_paths"]), "templates": sorted(evidence["templates"]),
        "capabilities": sorted(evidence["capabilities"]),
        "decks": sorted({deck for oracle_id in evidence["cards"] for deck in memberships[oracle_id]}),
    } for shape, evidence in mechanics.items()]
    ranked.sort(key=lambda row: (-row["cards"], -row["source_paths"], row["shape"]))
    upstream = [{"shape": shape, "cards": len(cards)} for shape, cards in upstream_cards.items()]
    upstream.sort(key=lambda item: (-item["cards"], item["shape"]))
    return {
        "format": "null-priority-native-game-lowering-inventory", "schema_version": SCHEMA_VERSION,
        "pack_schema_version": schema_version,
        "provenance": snapshots["provenance"], "input_sha256": snapshots["input_sha256"],
        "card_status_counts": dict(Counter(row["status"] for row in inventory.values())),
        "ability_status_counts": dict(Counter(ability["status"] for row in inventory.values() for ability in row["abilities"])),
        "distinct_cards": len(inventory), "cross_deck_cards": sum(len(names) > 1 for names in memberships.values()),
        "decks": deck_rows, "deck_intersections": intersections,
        "native_gaps": ranked, "upstream_gaps": upstream, "cards": inventory,
        "source_capture": snapshots.get("source_capture"),
    }

"""Project verified private compiler blocks without admitting or executing a game."""

import argparse
from collections import Counter, defaultdict
import gzip
from importlib import import_module, machinery
import json
from pathlib import Path
import runpy
import sys
from types import ModuleType


FORMAT = "null-priority-native-corpus-projection"
VERSION = 1
CAPTURE_SCRIPT = Path(".agents/skills/native-migration/scripts/capture_programs.py")


def _owner_terms(capabilities, ability, cache):
    for dependency in ability["capabilities"]:
        if dependency not in cache:
            record = capabilities.capability(dependency) or {}
            cache[dependency] = tuple(record.get("implementation_components", ()))
        yield from cache[dependency]


def _project_rows(block, db, index, capabilities, cache, analyze, *, pack_schema_version):
    records = {row["oracle_id"]: db.by_oracle_id(row["oracle_id"]) for row in block}
    # The analyzer expects an authoring snapshot row but does not require the
    # producer to run: verify exact Oracle ID/pins and decode the existing V2.
    # Original printings with repeated display names never share this mapping.
    captured = {}
    source_rows = {row["oracle_id"]: row for row in block}
    for oracle_id, row in source_rows.items():
        if "program" not in row:
            captured[oracle_id] = {"compile_error_type": "CapturedConstructionError"}
        else:
            binding = row.get("runtime_binding") or {}
            captured[oracle_id] = {"program": row["program"],
                                   "strict_capability_ready": binding.get("strict_capability_ready", False),
                                   "blockers": binding.get("blockers", [])}
    report = analyze(db, {"cards": captured, "provenance": index["provenance"], "input_sha256": index["input_key"]},
                     records, [], [], {}, capabilities=capabilities, schema_version=pack_schema_version)
    domains = defaultdict(Counter)
    totals = {scope: defaultdict(Counter) for scope in ("all", "commander")}
    issues = []
    for oracle_id, result in report["cards"].items():
        source = source_rows[oracle_id]
        scopes = ("all", "commander") if source["commander_legal"] else ("all",)
        strict = bool(source.get("runtime_binding", {}).get("strict_capability_ready"))
        binding_status = "strict" if strict else "blocked" if "runtime_binding" in source else "unavailable"
        source_abilities = {
            ability["semantic_key"]: ability.get("runtime", {})
            for ability in source.get("program", {}).get("abilities", ())
        }
        projected_keys = {ability["key"] for ability in result["abilities"]}
        if projected_keys != set(source_abilities):
            # A well-formed but unimplemented shape belongs in the normal
            # PackError diagnostic path. Losing a source row is a defect.
            missing = sorted(set(source_abilities).difference(projected_keys))
            extra = sorted(projected_keys.difference(source_abilities))
            raise ValueError(f"{oracle_id}: projection dropped or invented ability evidence (missing={missing}, extra={extra})")
        blocked_abilities = []
        partial_exact_nodes = []
        incomplete = source["program_status"] != "trusted" or not strict or result["status"] != "lowered"
        for ability in result["abilities"]:
            source_ability = source_abilities[ability["key"]]
            exact = source_ability.get("trust_level") == "trusted" and source_ability.get("requires_arbiter") is False
            for scope in scopes:
                totals[scope]["ability_projection"][ability["status"]] += 1
                if incomplete and exact:
                    totals[scope]["incomplete_card_exact_ability_projection"][ability["status"]] += 1
            if ability["status"] == "lowered":
                if incomplete and exact:
                    partial_exact_nodes.append({
                        "key": ability["key"], "event": ability["event"], "template": ability["template"],
                        "native_kind": ability.get("native_kind"), "native_ops": ability.get("native_ops", []),
                        "capabilities": ability["capabilities"],
                    })
                continue
            blocked_abilities.append(ability)
            for component in set(_owner_terms(capabilities, ability, cache)):
                domains[component]["blocked_ability_paths"] += 1
        for scope in scopes:
            totals[scope]["ir"][source["oracle_status"]] += 1
            totals[scope]["compiled_program"][source["program_status"]] += 1
            totals[scope]["strict_binding"][binding_status] += 1
            totals[scope]["compiled_program_and_binding"][f"{source['program_status']}:{binding_status}"] += 1
            totals[scope]["card_projection"][result["status"]] += 1
        if result["status"] != "lowered" or not strict or blocked_abilities:
            issues.append({
                "oracle_id": oracle_id, "commander_legal": source["commander_legal"],
                "compiler_status": source["program_status"], "strict_binding": binding_status,
                "projection": result["status"], "residuals": result["residuals"],
                "projection_issue": result.get("issue"), "ability_issues": blocked_abilities,
                "exact_lowerable_nodes_on_incomplete_card": partial_exact_nodes,
            })
    gaps = [{key: value for key, value in row.items() if key not in ("card_ids", "decks")}
            for row in report["native_gaps"]]
    return {
        "rows": len(source_rows), "scopes": totals, "implementation_components": domains,
        "material_gaps": gaps, "upstream_gaps": report["upstream_gaps"], "issues": issues,
    }


def _merge(accumulator, row):
    for scope, fields in row["scopes"].items():
        scope_totals = accumulator["scopes"][scope]
        for field, values in fields.items():
            scope_totals[field].update(values)
    for name, fields in row["implementation_components"].items():
        accumulator["implementation_components"][name].update(fields)
    for gap in row["material_gaps"]:
        accumulator["material_gap_cards"][gap["shape"]] += gap["cards"]
        accumulator["material_gap_ability_paths"][gap["shape"]] += gap["source_paths"]
    for gap in row["upstream_gaps"]:
        accumulator["upstream_gap_cards"][gap["shape"]] += gap["cards"]
    accumulator["rows"] += row["rows"]


def _checked_projection(path, receipt, source_digest, projection_key, membership, capture):
    stored = path.read_bytes()
    if capture["sha256"](stored) != receipt["sha256"]:
        raise ValueError(f"Projection output digest differs for {path.name}")
    raw = gzip.decompress(stored)
    if capture["sha256"](raw) != receipt["raw_sha256"]:
        raise ValueError(f"Projection canonical payload differs for {path.name}")
    row = json.loads(raw)
    if (row.get("format") != FORMAT or row.get("schema_version") != VERSION
            or row.get("source_block_sha256") != source_digest or row.get("projection_key") != projection_key
            or row.get("rows") != len(membership)
            or row.get("oracle_membership_sha256") != capture["sha256"](capture["canonical_json"](membership))):
        raise ValueError(f"Projection block inputs changed for {path.name}")
    return row


def _projection_files(repo, capture):
    producer_paths = (repo / "scripts/native_game_pack.py", *sorted((repo / "scripts/native_pack").glob("*.py")))
    return {path.relative_to(repo).as_posix(): capture["file_sha256"](path) for path in producer_paths}


def _isolate_producer(producer_root):
    directory = (producer_root / "scripts/native_pack").resolve(strict=True)
    parent = import_module("scripts")
    package_name = "scripts.native_pack"
    if any(name == package_name or name.startswith(package_name + ".") for name in sys.modules):
        raise ValueError("The native pack producer must not be imported before frozen isolation")
    package = ModuleType(package_name)
    package.__spec__ = machinery.ModuleSpec(package_name, loader=None, is_package=True)
    package.__spec__.submodule_search_locations = [str(directory)]
    package.__path__ = package.__spec__.submodule_search_locations
    package.__package__ = package_name
    sys.modules[package_name] = package
    parent.native_pack = package
    return directory


def _check_producer_origins(directory):
    package_name = "scripts.native_pack"
    if list(sys.modules[package_name].__path__) != [str(directory)]:
        raise ValueError("Frozen producer package search path was replaced")
    for name, module in sys.modules.copy().items():
        if name.startswith(package_name + "."):
            origin = getattr(module, "__file__", None)
            if not origin or not Path(origin).resolve().is_relative_to(directory):
                raise ValueError(f"Unexpected producer import outside the frozen copy: {name}")


def _descriptor(repo, source, pack_schema_version, capture, producer_pin):
    files = _projection_files(repo, capture)
    if (producer_pin["schema_version"] != VERSION or producer_pin["capture_input_key"] != source["input_key"]
            or producer_pin["producer_extension_sha256"] != source["provenance"]["producer_extension_sha256"]
            or producer_pin["pack_schema_version"] != pack_schema_version or producer_pin["projection_files"] != files):
        raise ValueError("Original M2 projection source or captured authoring proof differs from the explicit pin")
    return {
        "format": FORMAT, "schema_version": VERSION, "capture_input_key": source["input_key"],
        "capture_producer_revision": source["producer_revision"], "pack_schema_version": pack_schema_version,
        "projection_files": files, "projection_source_commit": producer_pin["source_commit"],
        "projection_script_sha256": capture["file_sha256"](Path(__file__)),
        "runtime_admission": "not_run",
    }


def _run(args):
    repo = args.repo.resolve()
    sys.path.insert(0, str(repo))
    producer_root = args.producer_root.resolve(strict=True)
    directory = _isolate_producer(producer_root)
    from quorune.card_programs.descriptor_requirements import descriptor_requirement_snapshot
    from quorune.card_programs.runtime_requirements import deck_requirement_snapshot
    from quorune.carddb import CardDatabase
    from quorune.rules.capabilities import load_default_capability_registry
    from scripts.native_pack.inventory import analyze

    capture = runpy.run_path(str(repo / CAPTURE_SCRIPT))
    source = json.loads((args.capture / "index.json").read_bytes())
    if source.get("status") != "complete" or source.get("differences") != []:
        raise ValueError("Projection requires a complete capture verified against both pinned census scopes")
    capabilities = load_default_capability_registry()
    census, expected = capture["census_inputs"](args.census_dir)
    head, pins = capture["producer_pins"](args.db, capabilities, census, expected)
    producer_pin = json.loads(args.producer_pin.read_bytes())
    descriptor = _descriptor(producer_root, source, args.pack_schema_version, capture, producer_pin)
    _check_producer_origins(directory)
    projection_key = capture["sha256"](capture["canonical_json"](descriptor))
    args.out.mkdir(parents=True, exist_ok=True)
    index_path = args.out / "index.json"
    index = {**descriptor, "projection_key": projection_key, "blocks": []}
    if index_path.exists():
        index = json.loads(index_path.read_bytes())
        if index.get("projection_key") != projection_key:
            raise ValueError("Projection inputs changed; create a new output directory")
    capabilities_cache = {}
    verified_source_totals = {scope: capture["counters"]() for scope in capture["CENSUS_NAMES"]}
    aggregate = {"rows": 0, "scopes": {scope: defaultdict(Counter) for scope in ("all", "commander")},
                 "implementation_components": defaultdict(Counter), "material_gap_cards": Counter(),
                 "material_gap_ability_paths": Counter(), "upstream_gap_cards": Counter()}

    with capture["capture_lock"](args.out), CardDatabase(args.db) as db:
        roster = capture["corpus_roster"](db, expected)
        if len({oracle_id for oracle_id, _ in roster}) != len(roster):
            raise ValueError("Captured Oracle population contains duplicate canonical Oracle IDs")
        _, source = capture["open_index"](args.capture, head, pins, roster, source["block_size"])
        if len(index["blocks"]) > len(source["blocks"]):
            raise ValueError("Projection has more blocks than its source capture")
        started = 0
        for number, source_receipt in enumerate(source["blocks"]):
            offset = number * source["block_size"]
            membership = roster[offset:offset + source["block_size"]]
            capture["merge"](verified_source_totals, capture["check_block"](source, args.capture, source_receipt, number, membership))
            name = f"projection-{number:05d}.json.gz"
            if number < len(index["blocks"]):
                row = _checked_projection(args.out / name, index["blocks"][number], source_receipt["raw_sha256"],
                                          projection_key, membership, capture)
            else:
                if started == args.max_new_blocks or (args.out / "PAUSE").exists():
                    break
                if _projection_files(producer_root, capture) != descriptor["projection_files"]:
                    raise ValueError("M2 projection exporter files changed between blocks")
                compressed = (args.capture / source_receipt["name"]).read_bytes()
                if capture["sha256"](compressed) != source_receipt["sha256"]:
                    raise ValueError("Capture modified during projection")
                block = json.loads(gzip.decompress(compressed))
                with descriptor_requirement_snapshot(), deck_requirement_snapshot():
                    row = _project_rows(block["cards"], db, source, capabilities, capabilities_cache, analyze,
                                        pack_schema_version=args.pack_schema_version)
                _check_producer_origins(directory)
                if _projection_files(producer_root, capture) != descriptor["projection_files"]:
                    raise ValueError("M2 projection exporter files changed during this block; commit refused")
                row.update(format=FORMAT, schema_version=VERSION, projection_key=projection_key,
                           source_block_sha256=source_receipt["raw_sha256"],
                           oracle_membership_sha256=capture["sha256"](capture["canonical_json"](membership)))
                raw = capture["canonical_json"](row) + b"\n"
                compressed = gzip.compress(raw, compresslevel=6, mtime=0)
                capture["atomic_write"](args.out / name, compressed)
                index["blocks"].append({"name": name, "rows": row["rows"], "sha256": capture["sha256"](compressed),
                                        "raw_sha256": capture["sha256"](raw)})
                capture["write_index"](index_path, index)
                started += 1
                print(f"Projected source block {number + 1}/{len(source['blocks'])}", flush=True)
            _merge(aggregate, row)
        if aggregate["rows"] == len(roster) and capture["reconcile"](verified_source_totals, expected):
            raise ValueError("Verified full source blocks no longer reconcile the census")
    for field in ("material_gap_cards", "material_gap_ability_paths", "upstream_gap_cards"):
        aggregate[field] = sorted(aggregate[field].items(), key=lambda row: (-row[1], row[0]))
    aggregate.update(projection_key=projection_key, runtime_admission="not_run",
                     status="complete" if aggregate["rows"] == len(roster) else "partial")
    capture["write_index"](args.out / "summary.json", aggregate)
    print(f"Projection {aggregate['status']}: {aggregate['rows']}/{len(roster)} Oracle IDs; runtime admission not run")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--census-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--producer-pin", type=Path, required=True)
    parser.add_argument("--producer-root", type=Path, required=True)
    parser.add_argument("--pack-schema-version", type=int, default=2)
    parser.add_argument("--max-new-blocks", type=int)
    args = parser.parse_args()
    if args.max_new_blocks is not None and args.max_new_blocks < 0:
        parser.error("max-new-blocks must be nonnegative")
    _run(args)


if __name__ == "__main__":
    main()

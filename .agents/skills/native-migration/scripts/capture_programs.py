"""Capture the pinned Oracle compiler's V2 and binding results as private gzip blocks."""

import argparse
from collections import Counter
from contextlib import contextmanager
import gzip
import hashlib
import io
from itertools import islice
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import NamedTemporaryFile
from time import monotonic


ROOT = Path(__file__).resolve().parents[4]
FORMAT = "null-priority-private-card-program-corpus"
VERSION = 1
PROFILE = "commander_review"
SOURCE_PATHS = (
    "quorune", "rules", "mechanics", "schemas", "scripts/update_compiler_corpus_coverage.py",
    "platform/generated-artifacts.json", "platform/rules-subsystems.json", "pyproject.toml",
)
CENSUS_NAMES = {
    "all": ("oracle-coverage.json", "card-program-coverage.json"),
    "commander": ("oracle-coverage-commander.json", "card-program-coverage-commander.json"),
}
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class CaptureError(RuntimeError):
    """An input, committed block, or source census disagrees with the capture."""


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha256(payload):
    return hashlib.sha256(payload).hexdigest()


def file_sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def git(*command):
    return subprocess.check_output(("git", *command), cwd=ROOT)


def atomic_write(path, content):
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as file:
            temporary = Path(file.name)
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_index(path, index):
    atomic_write(path, canonical_json(index) + b"\n")


@contextmanager
def capture_lock(directory):
    with (directory / "capture.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise CaptureError("A process already owns this corpus capture directory") from error
        yield


def census_inputs(directory):
    receipt = json.loads((directory / "owner-source.json").read_bytes())
    head, tree = receipt["head"], receipt["tree"]
    if git("rev-parse", head).decode().strip() != head or git("rev-parse", f"{head}^{{tree}}").decode().strip() != tree:
        raise CaptureError("Census receipt Git source/tree identity differs")
    expected = {}
    digests = {}
    for scope, (oracle_name, program_name) in CENSUS_NAMES.items():
        reports = []
        for name in (oracle_name, program_name):
            payload = (directory / name).read_bytes()
            digests[name] = sha256(payload)
            if digests[name] != receipt["files"][name]:
                raise CaptureError(f"Pinned census digest differs for {name}")
            reports.append(json.loads(payload))
        expected[scope] = reports
    return {"head": head, "tree": tree, "files": digests}, expected


def producer_pins(database, capabilities, census, expected):
    from quorune.card_programs.model import CARD_PROGRAM_SCHEMA_VERSION
    from quorune.native_rules import native
    from quorune.oracle_ir import ORACLE_COMPILER_VERSION, ORACLE_IR_SCHEMA_VERSION
    from quorune.semantics import SEMANTIC_SCHEMA_VERSION
    from scripts.generated_cache_identity import pinned_database_identity

    head = git("rev-parse", "HEAD").decode().strip()
    if git("status", "--porcelain", "--", *SOURCE_PATHS):
        raise CaptureError("Compiler, rules or binding source paths have working edits")
    source = git("ls-tree", "-r", "-z", head, "--", *SOURCE_PATHS)
    if source != git("ls-tree", "-r", "-z", census["head"], "--", *SOURCE_PATHS):
        raise CaptureError("Current pinned compiler, rules or binding inputs differ from the census revision")
    for oracle, program in expected.values():
        for report in (oracle, program):
            if (report["compiler_version"] != ORACLE_COMPILER_VERSION
                    or report["capability_registry_fingerprint"] != capabilities.fingerprint
                    or report["capability_evidence_fingerprint"] != capabilities.evidence_fingerprint):
                raise CaptureError("Current compiler, registry or verified evidence differs from the census")
        if oracle["capability_profile"] != PROFILE or program["profile"] != PROFILE:
            raise CaptureError("Census profile differs from the capture profile")
    if not capabilities.evidence_fingerprint:
        raise CaptureError("Verified rule evidence is required")
    return head, {
        "source_inputs_git_clean_sha256": sha256(source),
        "database_fingerprint": pinned_database_identity(database, root=ROOT),
        "database_bytes_sha256": file_sha256(database),
        "compiler_version": ORACLE_COMPILER_VERSION,
        "oracle_ir_schema_version": ORACLE_IR_SCHEMA_VERSION,
        "card_program_schema_version": CARD_PROGRAM_SCHEMA_VERSION,
        "semantic_schema_version": SEMANTIC_SCHEMA_VERSION,
        "profile": PROFILE,
        "capability_registry_fingerprint": capabilities.fingerprint,
        "capability_evidence_fingerprint": capabilities.evidence_fingerprint,
        "python_version": platform.python_version(),
        "producer_extension_sha256": file_sha256(Path(native.__file__)),
        "capture_protocol_sha256": file_sha256(Path(__file__)),
        "census": census,
    }


def corpus_roster(db, expected):
    values = list(db.connection.execute(
        "SELECT oracle_id, json_extract(legalities_json, '$.commander') = 'legal' "
        "FROM cards ORDER BY oracle_id"
    ))
    roster = [(row[0], bool(row[1])) for row in values]
    if (len(roster) != expected["all"][0]["total_oracle_ids"]
            or sum(legal for _, legal in roster) != expected["commander"][0]["total_oracle_ids"]):
        raise CaptureError("Database Oracle and Commander populations differ from pinned census")
    return roster


def printed(record):
    return {
        "layout": record.layout, "type_line": record.type_line, "mana_cost": record.mana_cost,
        "mana_value": record.mana_value, "power": record.power, "toughness": record.toughness,
        "loyalty": record.loyalty, "defense": record.defense, "colors": record.colors,
        "color_identity": record.color_identity, "keywords": record.keywords,
        "produced_mana": record.produced_mana, "faces": record.faces,
    }


def capture_row(db, record, registry, capabilities):
    from quorune.card_programs.adapters import _compile_best_available_card_program_from_ir
    from quorune.card_programs.binding import bind_card_program_runtime
    from scripts.update_compiler_corpus_coverage import _compile_one, validate_trigger_contracts

    ir = _compile_one(record, capabilities)
    validate_trigger_contracts(ir)
    row = {
        "oracle_id": record.oracle_id, "name": record.name,
        "commander_legal": record.legalities.get("commander") == "legal", "printed": printed(record),
        "oracle_status": ir.status, "oracle_face_count": len(ir.faces),
        "oracle_material_residual_count": len(ir.material_residuals), "oracle_semantic_hash": ir.semantic_hash,
    }
    try:
        program = _compile_best_available_card_program_from_ir(
            db, record, ir, semantic_registry=registry,
            capability_registry=capabilities, capability_profile=PROFILE,
        )
    except (KeyError, ValueError) as error:
        # The source census counts these as construction failures. Retain the IR
        # and the exact private error so unsupported catalog inputs stay visible.
        row.update(program_status="failed", construction_error=str(error), oracle_ir=ir.to_dict())
        return row
    status = "trusted" if program.trust_closure["trusted"] else "residual" if program.residuals else "untrusted"
    row.update(program_status=status, program=program.to_dict())
    try:
        binding = bind_card_program_runtime(program, capability_registry=capabilities, profile=PROFILE)
    except (KeyError, ValueError) as error:
        row["runtime_binding_error"] = str(error)
    else:
        row["runtime_binding"] = {
            "strict_capability_ready": binding["strict_capability_ready"],
            "compatible_ready": binding["compatible_ready"],
            "blockers": binding["blockers"],
        }
    return row


def counters():
    return {"oracle_status_counts": Counter(), "program_status_counts": Counter(),
            "trust_basis_counts": Counter(), "runtime_binding_counts": Counter(), "rows": 0,
            "oracle_faces": 0, "oracle_material_residuals": 0, "program_abilities": 0, "program_residuals": 0}


def summarize(rows):
    scopes = {scope: counters() for scope in CENSUS_NAMES}
    for row in rows:
        accepted = ("all", "commander") if row["commander_legal"] else ("all",)
        for scope in accepted:
            totals = scopes[scope]
            totals["rows"] += 1
            totals["oracle_faces"] += row["oracle_face_count"]
            totals["oracle_material_residuals"] += row["oracle_material_residual_count"]
            totals["oracle_status_counts"][row["oracle_status"]] += 1
            totals["program_status_counts"][row["program_status"]] += 1
            program = row.get("program")
            if program is not None:
                totals["trust_basis_counts"][program["trust_closure"]["trust_basis"]] += 1
                totals["program_abilities"] += len(program["abilities"])
                totals["program_residuals"] += len(program["residuals"])
                binding = row.get("runtime_binding")
                binding_status = "strict" if binding and binding["strict_capability_ready"] else "blocked" if binding else "error"
                totals["runtime_binding_counts"][binding_status] += 1
    return scopes


def merge(totals, block):
    for scope, summary in block.items():
        for key, value in summary.items():
            if isinstance(value, dict):
                totals[scope][key].update(value)
            else:
                totals[scope][key] += value


def reconcile(totals, expected):
    differences = []
    for scope, (oracle, program) in expected.items():
        expected_counts = {
            "rows": program["cards_considered"], "oracle_faces": oracle["total_faces"],
            "oracle_status_counts": oracle["status_counts"], "program_status_counts": program["status_counts"],
            "oracle_material_residuals": oracle["material_residuals"], "program_residuals": program["material_residuals"],
            "trust_basis_counts": program["trust_basis_counts"], "program_abilities": program["ability_programs"],
        }
        for field, count in expected_counts.items():
            if totals[scope][field] != count:
                differences.append({"scope": scope, "field": field, "expected": count, "observed": totals[scope][field]})
    return differences


def encode_block(number, input_key, rows):
    body = canonical_json({
        "format": FORMAT, "schema_version": VERSION, "input_key": input_key,
        "block": number, "cards": rows,
    }) + b"\n"
    stream = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=stream, compresslevel=6, mtime=0) as compressed:
        compressed.write(body)
    payload = stream.getvalue()
    receipt = {
        "name": f"block-{number:05d}.json.gz", "number": number, "rows": len(rows),
        "first_oracle_id": rows[0]["oracle_id"], "last_oracle_id": rows[-1]["oracle_id"],
        "size": len(payload), "raw_size": len(body), "sha256": sha256(payload), "raw_sha256": sha256(body),
    }
    return payload, receipt


def check_block(index, directory, receipt, index_number, roster):
    name = f"block-{index_number:05d}.json.gz"
    if receipt["name"] != name or receipt["number"] != index_number:
        raise CaptureError("Non-canonical capture block ordering")
    payload = (directory / name).read_bytes()
    if len(payload) != receipt["size"] or sha256(payload) != receipt["sha256"]:
        raise CaptureError(f"Committed block failed compressed digest validation: {name}")
    body = gzip.decompress(payload)
    if len(body) != receipt["raw_size"] or sha256(body) != receipt["raw_sha256"]:
        raise CaptureError(f"Committed block failed payload digest validation: {name}")
    decoded = json.loads(body)
    rows = decoded["cards"]
    observed = [(row["oracle_id"], row["commander_legal"]) for row in rows]
    if (decoded["format"] != FORMAT or decoded["schema_version"] != VERSION
            or decoded["input_key"] != index["input_key"] or decoded["block"] != index_number
            or observed != roster or len(rows) != receipt["rows"]
            or rows[0]["oracle_id"] != receipt["first_oracle_id"] or rows[-1]["oracle_id"] != receipt["last_oracle_id"]):
        raise CaptureError(f"Committed block identity or pinned Oracle membership differs: {name}")
    return summarize(rows)


def open_index(directory, head, provenance, roster, block_size):
    descriptor = {
        "format": FORMAT, "schema_version": VERSION, "provenance": provenance, "block_size": block_size,
        "roster": {"rows": len(roster), "commander_legal_rows": sum(legal for _, legal in roster),
                   "sha256": sha256(canonical_json(roster))},
    }
    input_key = sha256(canonical_json(descriptor))
    path = directory / "index.json"
    if path.exists():
        index = json.loads(path.read_bytes())
        if index.get("input_key") != input_key or any(index.get(key) != value for key, value in descriptor.items()):
            raise CaptureError("Capture input fingerprint differs; use a separate directory for this source or block size")
        return path, index
    index = {**descriptor, "input_key": input_key, "producer_revision": head, "blocks": [], "status": "capturing"}
    write_index(path, index)
    return path, index


def capture_prefix(args, db, capabilities, index, path, roster):
    from quorune.card_programs.binding import deck_component_binding_snapshot
    from quorune.card_programs.runtime_requirements import deck_requirement_snapshot
    from quorune.semantics import SemanticRegistry

    totals = {scope: counters() for scope in CENSUS_NAMES}
    offset = 0
    for number, receipt in enumerate(index["blocks"]):
        expected_membership = roster[offset:offset + args.block_size]
        if not expected_membership:
            raise CaptureError("Capture index exceeds the pinned Oracle population")
        merge(totals, check_block(index, args.out, receipt, number, expected_membership))
        offset += len(expected_membership)
    print(f"Verified committed capture prefix {offset}/{len(roster)} ({len(index['blocks'])} blocks)", flush=True)
    if args.verify_only or offset == len(roster):
        return offset, totals

    records = islice(db.iter_cards(), offset, None)
    registry = SemanticRegistry()
    newly_written = 0
    started = monotonic()
    while offset < len(roster):
        if args.pause_file.exists() or args.max_new_blocks == newly_written:
            print(f"Paused at {offset}/{len(roster)}; restart the same command to resume", flush=True)
            break
        expected_membership = roster[offset:offset + args.block_size]
        batch = list(islice(records, len(expected_membership)))
        membership = [(record.oracle_id, record.legalities.get("commander") == "legal") for record in batch]
        if membership != expected_membership:
            raise CaptureError("Ordered catalog records differ from the pinned roster")
        with deck_component_binding_snapshot(), deck_requirement_snapshot():
            rows = [capture_row(db, record, registry, capabilities) for record in batch]
        payload, receipt = encode_block(len(index["blocks"]), index["input_key"], rows)
        block_path = args.out / receipt["name"]
        if block_path.exists():
            # A crash may have published a block before recording it in the index.
            if file_sha256(block_path) != receipt["sha256"]:
                raise CaptureError(f"Unindexed block differs from deterministic recompilation: {block_path.name}")
        else:
            atomic_write(block_path, payload)
        index["blocks"].append(receipt)
        merge(totals, summarize(rows))
        index.update(status="capturing", totals=totals)
        write_index(path, index)
        offset += len(rows)
        newly_written += 1
        print(f"Captured {offset}/{len(roster)} Oracle IDs ({len(index['blocks'])} blocks) in {monotonic() - started:.1f}s", flush=True)
    return offset, totals


def main():
    from quorune.carddb import CardDatabase
    from quorune.rules.capabilities import load_default_capability_registry

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--census-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--block-size", type=int, default=512)
    parser.add_argument("--max-new-blocks", type=int)
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--pause-file", type=Path, help="A sentinel checked before every block")
    args = parser.parse_args()
    if args.block_size < 1 or args.max_new_blocks is not None and args.max_new_blocks < 0:
        parser.error("block size must be positive and max-new-blocks cannot be negative")
    args.out = args.out.resolve()
    args.pause_file = args.pause_file or args.out / "PAUSE"
    args.out.mkdir(parents=True, exist_ok=True)
    try:
        with capture_lock(args.out):
            census, expected = census_inputs(args.census_dir)
            capabilities = load_default_capability_registry()
            head, provenance = producer_pins(args.db, capabilities, census, expected)
            with CardDatabase(args.db) as db:
                roster = corpus_roster(db, expected)
                path, index = open_index(args.out, head, provenance, roster, args.block_size)
                offset, totals = capture_prefix(args, db, capabilities, index, path, roster)
            if offset == len(roster):
                if file_sha256(args.db) != provenance["database_bytes_sha256"]:
                    raise CaptureError("Pinned database modified during capture")
                differences = reconcile(totals, expected)
                index.update(status="mismatch" if differences else "complete", totals=totals, differences=differences)
                write_index(path, index)
                if differences:
                    raise CaptureError(f"Capture totals differ from pinned census: {differences}")
                print(f"Complete: {offset} Oracle IDs, {totals['commander']['rows']} Commander legal; pinned census reconciled")
    except (CaptureError, KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Capture: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

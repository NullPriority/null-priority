"""Join semantic-choice operation IDs to declarations and selected real CardPrograms.

A wire node is a candidate, even when marked lowerable. An instantiated effect
is a stronger observation. Neither is proof that a real command reached a UI.
No corpus scan, card text parsing, test execution or support policy lives here.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROFILE = "commander_review"

if __package__:
    from .tooling_io import read_json
else:
    import sys as _sys
    _scripts_dir = str(Path(__file__).resolve().parent)
    if _scripts_dir not in _sys.path:
        _sys.path.insert(0, _scripts_dir)
    from tooling_io import read_json


def operations_in(effects, registered, target_schema=None):
    """Keep mode-specific operations separate from unconditional effect positions."""
    def visit(value, path, direct):
        if isinstance(value, Mapping):
            op = value.get("op")
            if isinstance(op, str) and op in registered:
                yield op, path, direct
            for key, item in value.items():
                if isinstance(item, (Mapping, list, tuple)):
                    yield from visit(item, f"{path}.{key}", False)
        elif isinstance(value, (list, tuple)):
            for index, item in enumerate(value):
                yield from visit(item, f"{path}[{index}]", False)

    for index, effect in enumerate(effects):
        yield from visit(effect, f"effects[{index}]", True)
    modes = target_schema.get("modes") if isinstance(target_schema, Mapping) else None
    if isinstance(modes, Mapping):
        for name, mode in modes.items():
            if isinstance(mode, Mapping):
                yield from visit(mode.get("effects"), f"target_schema.modes.{name}.effects", False)


def wire_index(registered, directory):
    """Join by exact instruction ID. Preserve node position, face and handler."""
    result = {op: [] for op in registered}
    for path in sorted(directory.glob("*.json")):
        wire = read_json(path)
        if wire["schema_version"] != 1:
            raise ValueError(f"Review wire schema in {path.name}")
        for handler in wire["handlers"]:
            for index, node in enumerate(handler["nodes"]):
                for op, position, direct in operations_in(node["effects"], result, node.get("target_schema")):
                    result[op].append({
                        "file": path.name, "handler_id": handler["handler_id"],
                        "card": handler["card_name"], "face": handler["face_name"],
                        "node": index, "template": node["template_id"], "position": position,
                        "direct": direct, "declared_lowerable": node.get("lowerable", False) is True,
                        "capability_deps": sorted(node["capability_deps"]),
                    })
    return result


def capability_gate(registry, dependencies):
    if dependencies is None:
        return {"status": "metadata_absent"}
    if not dependencies:
        return {"status": "no_declared_dependencies"}
    closure = registry.closure(dependencies, profile=PROFILE)
    return {
        "status": "trusted" if closure.trusted else "blocked",
        "requested": list(closure.requested), "blockers": list(closure.blockers),
        "fingerprint": closure.fingerprint,
    }


def program_summary(record, program, registered):
    closure = program.trust_closure
    references = []
    abilities = []
    for ability in program.abilities:
        abilities.append({
            "id": ability.ability_id, "event": ability.event, "zone": ability.active_zone,
            "effect_ids": [e["op"] for e in ability.effects if isinstance(e.get("op"), str)],
            "trust_level": ability.trust_level, "requires_arbiter": ability.requires_arbiter,
            "handlers": sorted({item["handler_id"] for item in ability.handlers}),
        })
        for op, position, direct in operations_in(ability.effects, registered, ability.target_schema):
            references.append({"operation": op, "ability_id": ability.ability_id,
                               "position": position, "direct": direct})
    return {
        "name": record.name, "oracle_id": record.oracle_id,
        "commander_legality": record.legalities.get("commander", "unknown"),
        "status": "compiled", "abilities": abilities, "operations": references,
        "semantic_hash": program.semantic_hash, "trust_fingerprint": closure["fingerprint"],
        "trusted": closure["trusted"], "trust_basis": closure["trust_basis"],
        "strict_capability_ready": closure["strict_capability_ready"],
        "residual_count": len(program.residuals), "blockers": list(closure["blockers"]),
    }


def _compile(db_path, cards, registry, registered):
    from quorune.card_programs.adapters import compile_best_available_card_program
    from quorune.carddb import CardDatabase
    from quorune.semantics import SemanticRegistry

    semantics = SemanticRegistry()
    with CardDatabase(db_path) as db:
        for name in sorted(set(cards)):
            try:
                record = db.lookup(name, fuzzy=False)
            except KeyError:
                yield {"name": name, "status": "lookup_failed"}
                continue
            try:
                program = compile_best_available_card_program(
                    db, record, semantic_registry=semantics, capability_registry=registry, capability_profile=PROFILE,
                )
            except (KeyError, ValueError) as error:
                unsupported = re.fullmatch("Unsupported semantic effect operation '([a-zA-Z0-9_.-]+)'", str(error))
                yield {"name": record.name, "oracle_id": record.oracle_id, "status": "compile_failed",
                       "exception": type(error).__name__,
                       "unsupported_operation": unsupported.group(1) if unsupported else None}
                continue
            yield program_summary(record, program, registered)


def inspect_snapshot(db_path):
    """Use repository readiness checks. Never promote an outdated snapshot to current."""
    from scripts.worktree_bootstrap import inspect_database

    pinned = read_json(ROOT / "rules/manifest.json")["card_data_snapshot"]
    identity = {"authority": "rules/manifest.json", "oracle_sha256": pinned["oracle_bulk"]["sha256"],
                "rulings_sha256": pinned["rulings_bulk"]["sha256"]}
    if not db_path:
        return {**identity, "status": "not_checked", "mismatches": []}
    inspection = inspect_database(ROOT, argument=str(db_path), environment={})
    return {**identity, "status": inspection.status, "mismatches": list(inspection.mismatches)}


def report(rows, *, db_path=None, cards=()):
    """Return source declarations by default. Only compile cards explicitly named by the caller."""
    from quorune.rules.capabilities import load_default_capability_registry
    from quorune.compiler.p2_wire_specs import DEFAULT_SPECS_DIR
    from quorune.oracle_ir import ORACLE_COMPILER_VERSION

    if isinstance(cards, str) or (cards and not db_path):
        raise ValueError("Selected cards require an iterable of names and an explicit database path")
    registry = load_default_capability_registry()
    snapshot = inspect_snapshot(db_path)
    wire = wire_index(rows, DEFAULT_SPECS_DIR)
    gates = {}

    def gate(deps):
        key = None if deps is None else tuple(sorted(set(deps)))
        if key not in gates:
            gates[key] = capability_gate(registry, key)
        return gates[key]

    operations = {}
    for op, row in sorted(rows.items()):
        for declaration in wire[op]:
            declaration["dependency_status"] = gate(declaration["capability_deps"])["status"]
        operations[op] = {
            "wire": wire[op], "capability": gate(row.get("capability_dependencies")),
            "programs": [], "command_reach": "unverified",
        }

    summaries = []
    if cards:
        if snapshot["status"] not in {"current", "stale"}:
            raise ValueError(f"Cannot inspect card database: {snapshot['status']}")
        for summary in _compile(db_path, cards, registry, operations):
            summaries.append(summary)
            for site in summary.get("operations", ()):
                operations[site["operation"]]["programs"].append({
                    "oracle_id": summary["oracle_id"], "ability_id": site["ability_id"],
                    "position": site["position"], "direct": site["direct"],
                    "whole_program_trusted": summary["trusted"],
                })

    return {
        "operations": operations, "cards": summaries, "snapshot": snapshot,
        "profile": PROFILE, "compiler_version": ORACLE_COMPILER_VERSION,
        "registry_fingerprint": registry.fingerprint, "evidence_fingerprint": registry.evidence_fingerprint,
        "counts": {
            "registered": len(rows),
            "direct_wire": sum(any(d["direct"] for d in sites) for sites in wire.values()),
            "lowerable_direct_wire": sum(any(d["direct"] and d["declared_lowerable"] for d in sites)
                                         for sites in wire.values()),
            "selected_direct_effect": sum(any(s["direct"] for s in row["programs"]) for row in operations.values()),
            "handler_gates": dict(Counter(row["capability"]["status"] for row in operations.values())),
            "selected_cards": dict(Counter(card["status"] for card in summaries)),
        },
        "notes": [
            "Direct wire declarations are named node effects. Conditional matching and preservation may change them.",
            "Mode effects and nested operation names are review candidates only. Runtime helpers and follow-ups can be absent here.",
            "Capability gates use declared dependencies in commander_review. Handler and wire dependencies can differ.",
            "Only explicitly selected compiled cards are included. Stale snapshots remain exploratory.",
            "Whole-program trust is independent of game state, issued choices, command acceptance and UI evidence.",
        ],
    }

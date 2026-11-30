from __future__ import annotations

from copy import deepcopy

import copy
import hashlib
import json
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Iterable, Mapping

from .card_programs import semantic_program_execution_provenance
from .rules.capabilities import load_default_capability_registry
from .semantic_runtime import (
    default_semantic_handler_registry,
    runtime_component_inventory,
    runtime_component_registry_fingerprint,
)
from .semantics import SemanticRegistry
from .stack_resolution import trusted_generic_empty_resolution, physical_stack_record
from .stack_resolution_inputs import StackResolutionInputs, capture_stack_resolutions


class RecordRulesMismatch(ValueError):
    """A record pins an engine or rules authority this runtime does not match."""


def verify_record_build(
    manifest: Any, *, record_schema: int, engine_version: str,
    current_runtime_trust: Mapping[str, Any] | None = None,
) -> None:
    """Check the saved manifest against the current engine and runtime trust."""
    if not isinstance(manifest, dict) or int(manifest.get("schema_version", 0)) != record_schema:
        raise ValueError("Replay requires a Game Record v3 directory")
    if manifest.get("engine_version") != engine_version:
        raise RecordRulesMismatch(
            f"Engine version mismatch: record={manifest.get('engine_version')} runtime={engine_version}"
        )
    _validate_runtime_trust_provenance(
        manifest.get("runtime_trust"), context="record manifest", current_runtime_trust=current_runtime_trust,
    )


def verified_replay_inputs(
    directory: Path, *, semantics_path: str | Path | None, record_schema: int,
    engine_version: str, fingerprint_semantics: Callable[[SemanticRegistry], str],
) -> tuple[dict[str, Any], SemanticRegistry]:
    """Validate one record's immutable manifest and semantic trust inputs."""
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    verify_record_build(manifest, record_schema=record_schema, engine_version=engine_version)
    semantics = SemanticRegistry(semantics_path or directory / "semantics.json")
    if manifest.get("semantics_fingerprint") != fingerprint_semantics(semantics):
        raise ValueError("Semantic registry fingerprint does not match the record")
    _validate_manifest_card_programs(manifest, semantics)
    return manifest, semantics


def capture_stack_resolution_inputs(state: Any) -> StackResolutionInputs:
    """Retain actual command-local sources without eager binding or DB queries."""
    items={item.ref:item for item in state.stack}
    cards={ref:state.cards.get(item.card_object_id) for ref,item in items.items()}
    return StackResolutionInputs(MappingProxyType(items),MappingProxyType(cards))


def submit_with_resolution_capture(engine, initial, *, token, principal, action, payload, priority_window_holds=None):
    """Submit through the authoritative port while observing actual resolutions."""
    owner = engine.turn_priority
    previous_holds = owner.window_holds
    owner.window_holds = priority_window_holds or {}
    try:
        with capture_stack_resolutions(engine, initial) as capture:
            result = engine.try_submit(token=token, principal=principal, action=action, payload=payload)
    finally:
        owner.window_holds = previous_holds
    return result, capture.snapshot()


def submit_recorded_command(engine, command, principal, token):
    from .turn_priority_model import PRIORITY_WINDOW_HOLDS_FIELD, priority_window_holds_from_record

    holds = priority_window_holds_from_record(command.get(PRIORITY_WINDOW_HOLDS_FIELD, {}), engine.state.turn_order)
    return submit_with_resolution_capture(engine, capture_stack_resolution_inputs(engine.state), token=token,
        principal=principal, action=str(command["action"]), payload=deepcopy(dict(command.get("payload") or {})),
        priority_window_holds=holds,
    )


def command_card_program_fingerprints(
    semantics: SemanticRegistry, semantic_keys: Iterable[str],
) -> dict[str, str]:
    """Bind fingerprints for programs exercised by a single command."""
    keys = tuple(semantic_keys)
    if not keys:
        return {}
    return semantics.card_program_fingerprints_for_keys(keys)


def validate_command_card_programs_used(command_semantics, semantics, *, sequence):
    recorded = command_semantics.get('card_programs_used')
    if recorded is None:return
    if not isinstance(recorded, Mapping):
        raise ValueError(f'Malformed CardProgram provenance at command {sequence}')
    keys = [str(value.get('key')) for value in command_semantics.get('programs_used', [])
        if isinstance(value, Mapping) and value.get('key')]
    current = command_card_program_fingerprints(semantics, keys)
    if {str(key):str(value) for key, value in recorded.items()} != current:
        raise ValueError(f'CardProgram fingerprint mismatch at command {sequence}')


def resolved_semantic_execution_provenance_rows(
    engine: Any, *, events: Iterable[Any], before_event_sequence: int,
    before_stack_items: Mapping[str, Any] | StackResolutionInputs, capability_profile: str,
) -> list[dict[str, Any]]:
    """Bind actual resolution rows with fresh inputs only when they are needed."""
    rows = []
    capabilities = None
    for item, physical_card in _resolved_stack_inputs(events, before_event_sequence, before_stack_items):
        if capabilities is None:
            capabilities = load_default_capability_registry()
        rows.append(semantic_execution_provenance_row(
            engine, item.semantic_key, capability_registry=capabilities,
            profile=capability_profile, stack_item=item, physical_card=physical_card,
        ))
    return rows


def _resolved_stack_inputs(events, before_event_sequence, captured, *, require_capture=False):
    items = captured.stack_items if isinstance(captured, StackResolutionInputs) else captured
    for event in events:
        if event.event_id <= before_event_sequence or event.code != "stack.resolve":
            continue
        stack_ref = str(event.details.get("stack") or "")
        item = items.get(stack_ref)
        if item is None:
            if require_capture:raise ValueError('A resolved stack object has no command-local observation')
            continue
        if not item.semantic_key:
            continue
        yield item, captured.physical_cards.get(stack_ref) if isinstance(captured, StackResolutionInputs) else None


def _canonical_hash(value: Any) -> str:
    compact = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(compact.encode("utf-8")).hexdigest()


def semantics_fingerprint(registry: SemanticRegistry) -> str:
    programs = {
        key: registry.get(key).to_dict()
        for key in registry.keys()
        if registry.get(key) is not None
    }
    return _canonical_hash({"schema_version": 1, "programs": programs})


def card_program_trust_provenance(
    semantics: SemanticRegistry,
    *,
    saved_programs: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    if saved_programs is None:
        programs = (
            (program.oracle_id, program.fingerprint, program.trust_closure)
            for program in semantics.card_programs()
        )
    else:
        programs = (
            (oracle_id, program["fingerprint"], program["trust_closure"])
            for oracle_id, program in saved_programs.items()
        )
    return {
        oracle_id: {
            "fingerprint": fingerprint,
            "trust_basis": trust["trust_basis"],
            "trust_closure_fingerprint": trust["fingerprint"],
            "strict_capability_ready": trust["strict_capability_ready"],
        }
        for oracle_id, fingerprint, trust in programs
    }


def record_semantics_provenance(
    semantics: SemanticRegistry, saved_semantics: Mapping[str, Any] | None
) -> tuple[str, dict[str, dict[str, Any]]]:
    if saved_semantics is None:
        return semantics_fingerprint(semantics), card_program_trust_provenance(semantics)
    registry_hash = _canonical_hash(
        {"schema_version": 1, "programs": saved_semantics["programs"]}
    )
    return registry_hash, card_program_trust_provenance(
        semantics, saved_programs=saved_semantics["card_programs"]
    )


def runtime_trust_provenance() -> dict[str, Any]:
    capabilities = load_default_capability_registry()
    semantic_handlers = default_semantic_handler_registry()
    return {
        "schema_version": 2,
        "capability_registry_fingerprint": capabilities.fingerprint,
        "capability_evidence_fingerprint": capabilities.evidence_fingerprint,
        "semantic_handler_registry_fingerprint": semantic_handlers.fingerprint,
        "semantic_handler_inventory": semantic_handlers.inventory(),
        "runtime_component_registry_fingerprint": (
            runtime_component_registry_fingerprint()
        ),
        "runtime_component_inventory": runtime_component_inventory(),
    }


def implicit_semantic_execution_provenance(
    engine: Any,
    semantic_key: str,
    *,
    stack_item: Any | None = None,
    include_spell_copies: bool = False,
    physical_card: Any = None,
) -> dict[str, Any] | None:
    """Describe a core generic spell fallback without inventing a program."""

    candidates = (
        (stack_item,)
        if stack_item is not None
        else tuple(reversed(engine.state.stack))
    )
    for item in candidates:
        if item is None or item.semantic_key != semantic_key:
            continue
        if (item.kind != 'spell' and not (include_spell_copies and item.kind == 'spell_copy')) or not item.card_object_id:
            continue
        record = physical_stack_record(engine, item, physical_card=physical_card)
        if record is None:
            continue
        face=next((f for f in record.faces if f.get('name')==item.chosen_face),None) if record.faces else None
        if record.faces and face is None:continue
        expected_key = f"{record.oracle_id}:spell:{face['name'] if face else 'front'}"
        if semantic_key != expected_key:
            continue
        resolution = trusted_generic_empty_resolution(engine, item, None, physical_card=physical_card)
        if resolution is None:
            continue
        return {
            "oracle_id": record.oracle_id,
            "version": 1,
            "builtin": False,
            "implicit_fallback": resolution.provenance,
        }
    return None


def semantic_execution_provenance_row(
    engine: Any,
    semantic_key: str,
    *,
    capability_registry: Any,
    profile: str,
    stack_item: Any | None = None,
    physical_card: Any = None,
) -> dict[str, Any]:
    """Record one resolved registered program or trusted core fallback."""

    program = engine.semantics.get(semantic_key)
    if program is not None:
        card_program = (
            engine.semantics.card_program_for_oracle(program.oracle_id)
            if program.oracle_id
            else None
        )
        return {
            "key": semantic_key,
            "oracle_id": program.oracle_id,
            "version": program.version,
            "builtin": False,
            **semantic_program_execution_provenance(
                program,
                card_program,
                capability_registry=capability_registry,
                profile=profile,
            ),
        }
    implicit = implicit_semantic_execution_provenance(
        engine,
        semantic_key,
        stack_item=stack_item,
        include_spell_copies=True,
        physical_card=physical_card,
    )
    if implicit is not None:
        return {"key": semantic_key, **implicit}
    return {
        "key": semantic_key,
        "oracle_id": None,
        "version": 1 if semantic_key.startswith("builtin:") else None,
        "builtin": semantic_key.startswith("builtin:"),
    }


def _validate_card_program_fingerprints(
    recorded: Any,
    semantics: SemanticRegistry,
    *,
    context: str,
) -> None:
    if recorded is None:
        return
    if not isinstance(recorded, Mapping):
        raise ValueError(f"{context} CardProgram fingerprints are malformed")
    normalized = {str(key): str(value) for key, value in recorded.items()}
    if normalized != semantics.card_program_fingerprints():
        raise ValueError(f"CardProgram fingerprint mismatch in {context}")


def _validate_card_program_trust(
    recorded: Any,
    semantics: SemanticRegistry,
    *,
    context: str,
) -> None:
    # Game Record v3 predates additive CardProgram trust provenance. Preserve
    # replay compatibility for records written before the field existed.
    if recorded is None:
        return
    if not isinstance(recorded, Mapping):
        raise ValueError(f"{context} CardProgram trust provenance is malformed")
    normalized = {
        str(key): copy.deepcopy(dict(value))
        for key, value in recorded.items()
        if isinstance(value, Mapping)
    }
    if len(normalized) != len(recorded):
        raise ValueError(f"{context} CardProgram trust provenance is malformed")
    if normalized != card_program_trust_provenance(semantics):
        raise ValueError(f"CardProgram trust provenance mismatch in {context}")


def _validate_runtime_trust_provenance(
    recorded: Any,
    *,
    context: str,
    current_runtime_trust: Mapping[str, Any] | None = None,
) -> None:
    # This is additive within Game Record v3; historic records remain replayable
    # while any record that declares the field is bound exactly to this runtime.
    if recorded is None:
        return
    if not isinstance(recorded, Mapping):
        raise ValueError(f"{context} runtime trust provenance is malformed")
    if type(recorded.get('schema_version')) is not int:
        raise RecordRulesMismatch(f"Runtime trust provenance mismatch in {context}")
    expected = runtime_trust_provenance() if current_runtime_trust is None else current_runtime_trust
    if copy.deepcopy(dict(recorded)) != expected:
        raise RecordRulesMismatch(f"Runtime trust provenance mismatch in {context}")


def validate_resolution_provenance(recorded, semantics, *, engine, events, before_event_sequence,
        captured, profile, sequence):
    """Verify every observed resolution, including repeated implicit spell keys."""
    from collections import defaultdict, deque
    resolved = tuple(_resolved_stack_inputs(events, before_event_sequence, captured, require_capture=True))
    if (not isinstance(recorded, list) or any(not isinstance(row, Mapping) for row in recorded)
            or [row.get('key') for row in recorded] != [item.semantic_key for item, _card in resolved]):
        raise ValueError(f"Resolved semantic provenance is incomplete or spurious at command {sequence}")
    if any(type(row.get('version')) is not int or type(row.get('builtin')) is not bool for row in recorded):
        raise ValueError(f'Malformed resolved semantic provenance at command {sequence}')
    pending = defaultdict(deque)
    for item, card in resolved:
        pending[item.semantic_key].append((item, card))

    def implicit(key):
        if not pending[key]:return None
        item, card = pending[key].popleft()
        return implicit_semantic_execution_provenance(engine, key,
            stack_item=item, physical_card=card, include_spell_copies=True)

    validate_programs_used_provenance(recorded, semantics, profile=profile,
        require_runtime_provenance=True, sequence=sequence, implicit_provenance=implicit)


def _validate_manifest_card_programs(
    manifest: Mapping[str, Any],
    semantics: SemanticRegistry,
) -> None:
    section = manifest.get("card_programs")
    if section is not None and not isinstance(section, Mapping):
        raise ValueError("Record manifest CardProgram section is malformed")
    _validate_card_program_fingerprints(
        section.get("fingerprints") if isinstance(section, Mapping) else None,
        semantics,
        context="record manifest",
    )
    _validate_card_program_trust(
        section.get("trust") if isinstance(section, Mapping) else None,
        semantics,
        context="record manifest",
    )


def validate_manifest_runtime_provenance(
    manifest: Mapping[str, Any],
    semantics: SemanticRegistry,
) -> None:
    _validate_manifest_card_programs(manifest, semantics)
    _validate_runtime_trust_provenance(
        manifest.get("runtime_trust"),
        context="record manifest",
    )


def validate_programs_used_provenance(
    recorded: Any,
    semantics: SemanticRegistry,
    *,
    profile: str,
    require_runtime_provenance: bool,
    sequence: Any,
    implicit_provenance: (
        Callable[[str], Mapping[str, Any] | None] | None
    ) = None,
) -> None:
    if not isinstance(recorded, list):
        raise ValueError(f"Malformed semantic provenance at command {sequence}")
    runtime_fields = {
        "card_program_fingerprint",
        "card_program_trust_basis",
        "card_program_trust_closure_fingerprint",
        "legacy_compatibility",
        "runtime_binding_fingerprint",
        "semantic_handler_ids",
        "runtime_component_ids",
        "runtime_capability_closure_fingerprint",
    }
    capabilities = load_default_capability_registry()
    for raw in recorded:
        if not isinstance(raw, Mapping) or not raw.get("key"):
            raise ValueError(
                f"Malformed semantic program provenance at command {sequence}"
            )
        row = dict(raw)
        key = str(row["key"])
        program = semantics.get(key)
        if program is None:
            if key.startswith("builtin:"):
                expected_base = {
                    "oracle_id": None,
                    "version": 1,
                    "builtin": True,
                }
            else:
                implicit = (
                    implicit_provenance(key)
                    if implicit_provenance is not None
                    else None
                )
                if implicit is None:
                    if require_runtime_provenance:
                        raise ValueError(
                            "Unknown semantic program "
                            f"{key!r} at command {sequence}"
                        )
                    # Historic Game Record v3 rows predate explicit generic
                    # fallback provenance. Preserve their prior behavior when
                    # the additive runtime-trust section is absent.
                    continue
                expected_base = dict(implicit)
            expected_runtime: dict[str, Any] = {}
        else:
            card_program = (
                semantics.card_program_for_oracle(program.oracle_id)
                if program.oracle_id
                else None
            )
            expected_base = {
                "oracle_id": program.oracle_id,
                "version": program.version,
                "builtin": False,
            }
            expected_runtime = semantic_program_execution_provenance(
                program,
                card_program,
                capability_registry=capabilities,
                profile=profile,
            )
        for field, expected in expected_base.items():
            if row.get(field) != expected:
                raise ValueError(
                    f"Semantic program provenance mismatch for {field} at "
                    f"command {sequence}"
                )
        if require_runtime_provenance and program is not None:
            missing = sorted(runtime_fields - set(row))
            if missing:
                raise ValueError(
                    "Runtime binding provenance is incomplete at command "
                    f"{sequence}: {', '.join(missing)}"
                )
        for field, expected in expected_runtime.items():
            if field in row and row[field] != expected:
                raise ValueError(
                    f"Runtime binding provenance mismatch for {field} at "
                    f"command {sequence}"
                )


def rebase_command_semantics_provenance(
    rows: Iterable[Mapping[str, Any]],
    registry: SemanticRegistry,
    *,
    registry_fingerprint: str,
    capability_profile: str,
) -> list[dict[str, Any]]:
    capabilities = load_default_capability_registry()
    result: list[dict[str, Any]] = []
    for raw_row in rows:
        row = copy.deepcopy(dict(raw_row))
        row["semantics_fingerprint"] = registry_fingerprint
        semantics = dict(row.get("semantics") or {})
        semantics["registry_hash"] = registry_fingerprint
        programs_used: list[dict[str, Any]] = []
        for raw in semantics.get("programs_used", []):
            if not isinstance(raw, Mapping) or not raw.get("key"):
                continue
            program_row = dict(raw)
            semantic_key = str(program_row["key"])
            program = registry.get(semantic_key)
            if program is not None:
                card_program = (
                    registry.card_program_for_oracle(program.oracle_id)
                    if program.oracle_id
                    else None
                )
                program_row.update(
                    {
                        "oracle_id": program.oracle_id,
                        "version": program.version,
                        "builtin": False,
                        **semantic_program_execution_provenance(
                            program,
                            card_program,
                            capability_registry=capabilities,
                            profile=capability_profile,
                        ),
                    }
                )
            elif semantic_key.startswith("builtin:"):
                program_row.update(
                    {"oracle_id": None, "version": 1, "builtin": True}
                )
            programs_used.append(program_row)
        semantics["programs_used"] = programs_used
        semantics["card_program_schema_version"] = 2
        semantics["card_programs_used"] = command_card_program_fingerprints(
            registry, (str(value["key"]) for value in programs_used),
        )
        row["semantics"] = semantics
        result.append(row)
    return result

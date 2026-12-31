"""Semantic preflight facade re-exporting text and coverage helpers."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from .card_programs.adapters import (
    card_program_source_diagnostics,
    deferred_effect_residuals,
    with_checked_source_residuals,
)
from .card_programs.binding import bind_card_program_runtime, deck_component_binding_snapshot
from .card_programs.runtime_requirements import deck_requirement_snapshot
from .card_programs.trust import compute_match_trust_closure
from .carddb import CardDatabase, CardRecord
from .compiler.ir_model import OracleCardIR
from .deck import DeckDefinition, DeckLoader
from .mana import ManaPlanError, parsed_cost
from .oracle_ir import (
    ORACLE_COMPILER_VERSION,
    compile_oracle_card,
    register_generated_programs,
)
from .preflight_coverage import (
    _face_activation_coverage,
    _generated_trigger_mismatches,
    _has_bound_day_night_pair,
    _has_intrinsic_siege_creature_cast,
    _material_trigger_residuals,
    _oracle_ir_report,
    _trusted_activated_ability_is_covered,
    _trusted_generated_source_coverage,
    _unique_bound_activation_lines,
    _unresolved_printed_activations,
    _unresolved_source_materials,
)
from .preflight_text import (
    _BUILTIN_MATERIAL_KEYWORDS,
    _BUILTIN_STATIC_KEYWORDS,
    _MATERIAL_KEYWORDS,
    _card_source_hashes,
    _generic_land_status,
    _kernel_compiles_cast_cost,
    _mana_ability_requires_semantics,
    _material_effect_categories,
    _material_oracle_text,
    _printed_activated_abilities,
    _printed_static_lines,
    _printed_trigger_lines,
    _static_lines_needing_program,
    _without_parenthetical_reminder,
    _without_quoted_granted_text,
)
from .profiles import (
    deck_list_fingerprint,
    deck_source_fingerprint,
)
from .rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from .rules.evidence import _capability_validation_snapshot
from .semantics import SemanticRegistry


PREFLIGHT_SCHEMA_VERSION = 3


def _status_oracle_ir(
    record: CardRecord,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
):
    return compile_oracle_card(
        record,
        capability_registry=(
            capability_registry or load_default_capability_registry()
        ),
        capability_profile=capability_profile,
    )


def _status_source_hashes(
    db: CardDatabase | None,
    record: CardRecord,
) -> tuple[str | None, str | None]:
    return _card_source_hashes(db, record) if db is not None else (None, None)


def _evaluate_program_rows(
    programs: list[Any],
    *,
    db: CardDatabase | None,
    oracle_hash: str | None,
    rulings_hash: str | None,
) -> tuple[list[dict[str, Any]], list[Any], list[Any]]:
    program_rows: list[dict[str, Any]] = []
    trusted_programs = []
    drifted_programs = []
    for program in programs:
        source_oracle_hash = program.provenance.get("source_oracle_hash")
        source_rulings_hash = program.provenance.get("source_rulings_hash")
        hash_match = (
            True
            if db is None
            else source_oracle_hash == oracle_hash
            and source_rulings_hash == rulings_hash
        )
        if program.trust_level == "trusted" and hash_match:
            trusted_programs.append(program)
        if program.trust_level == "trusted" and not hash_match:
            drifted_programs.append(program)
        program_rows.append(
            {
                "key": program.key,
                "version": program.version,
                "ability_id": program.ability_id,
                "active_zone": program.active_zone,
                "semantic_family": sorted(set(program.coverage)),
                "trust_level": program.trust_level,
                "source_hash_match": hash_match,
                "scenario_tests": list(program.tests),
            }
        )
    return program_rows, trusted_programs, drifted_programs


def _resolve_card_unresolved(
    record: CardRecord,
    oracle_ir: OracleCardIR,
    trusted_programs: list[Any],
    drifted_programs: list[Any],
    abilities: tuple[Any, ...],
    *,
    db: CardDatabase | None,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
) -> tuple[list[str], str]:
    unresolved: list[str] = []
    try:
        parsed_cost(record.mana_cost)
    except ManaPlanError:
        if not _kernel_compiles_cast_cost(record):
            unresolved.append("cast_cost")
    trigger_lines = _printed_trigger_lines(record)
    trusted_event_programs = [
        program
        for program in trusted_programs
        if program.event not in {"resolve", "cast"}
    ]
    if trigger_lines and len(trusted_event_programs) < len(trigger_lines):
        unresolved.append("triggered_ability")
    trusted_coverage = {
        value
        for program in trusted_programs
        for value in program.coverage
    }
    material_unresolved, legacy_coverage, source_lines, activation_lines, native_activation_slots, land = (
        _unresolved_source_materials(
            record,
            oracle_ir,
            trusted_programs,
            capability_registry,
            capability_profile,
            db=db,
            abilities=abilities,
            default_capability_registry_fn=load_default_capability_registry,
            has_intrinsic_siege_fn=_has_intrinsic_siege_creature_cast,
        )
    )
    unresolved.extend(material_unresolved)
    generic_status = "none"
    if record.is_land:
        generic_status, generic_unresolved = _generic_land_status(
            record, trusted_programs, source_lines, abilities=abilities, bound_composition=land,
        )
        unresolved.extend(generic_unresolved)
    unresolved.extend(_unresolved_printed_activations(
        record, abilities, trusted_programs, trusted_coverage, activation_lines,
        native_activation_slots, verified_sources=db is not None,
    ))
    trusted_spell_program = any(
        program.ability_id.startswith("spell:")
        and "spell_resolution" in program.coverage
        for program in trusted_programs
    )
    if (
        "triggered_ability" in trusted_coverage
        or "delayed_trigger" in trusted_coverage
        or "storm" in trusted_coverage
        or (trusted_spell_program and (record.is_instant or record.is_sorcery))
    ):
        unresolved = [value for value in unresolved if value != "triggered_ability"]
    # The legacy heuristic can explain a textual hint. An explicit source
    # gap requires coverage of that trigger itself.
    mismatches = list(_generated_trigger_mismatches(oracle_ir, trusted_programs))
    unresolved.extend(mismatches)
    if mismatches or next(_material_trigger_residuals(oracle_ir), None) is not None:
        unresolved.append("triggered_ability")
    if (
        "replacement_effect" in legacy_coverage
        or "replacement_destination" in legacy_coverage
        or (trusted_spell_program and (record.is_instant or record.is_sorcery))
    ):
        unresolved = [value for value in unresolved if value != "replacement_effect"]
    if any(program.cost_schema for program in trusted_programs):
        unresolved = [value for value in unresolved if value != "cast_cost"]
    if drifted_programs:
        unresolved.append("semantic_source_hash_drift")
    return sorted(set(unresolved)), generic_status


def _resolve_card_trust_and_status(
    record: CardRecord,
    trust: str,
    unresolved: list[str],
    generic_status: str,
    oracle: str,
    trusted_programs: list[Any],
) -> tuple[str, str, str]:
    if trust == "trusted" and not unresolved:
        status = "fully_playable"
    elif record.is_land and generic_status == "trusted_builtin" and not unresolved:
        status = "fully_playable"
        trust = "trusted"
    elif not record.oracle_text.strip() and not unresolved:
        status = "fully_playable"
        trust = "trusted"
    elif (
        record.produced_mana
        and not unresolved
        and not any(
            marker in oracle
            for marker in ("when ", "whenever ", "instead", "sacrifice another")
        )
    ):
        status = "fully_playable"
        trust = "trusted"
    elif trust == "trusted":
        status = "partial" if unresolved else "fully_playable"
    elif trust == "provisional":
        status = "partial"
    else:
        status = "unresolved"
    if status == "fully_playable":
        support_kind = "trusted_card" if trusted_programs else "trusted_generic"
    else:
        support_kind = trust
    return status, trust, support_kind


def card_semantic_status(
    record: CardRecord,
    registry: SemanticRegistry,
    *,
    db: CardDatabase | None = None,
    capability_registry: CapabilityRegistry | None = None,
    capability_profile: str = "commander_review",
    _compiled_oracle_ir: tuple[CardRecord, OracleCardIR] | None = None,
) -> dict[str, Any]:
    oracle_ir = (
        _compiled_oracle_ir[1]
        if _compiled_oracle_ir is not None and _compiled_oracle_ir[0] == record
        else _status_oracle_ir(record, capability_registry, capability_profile)
    )
    programs = registry.programs_for_oracle(record.oracle_id)
    oracle_hash, rulings_hash = _status_source_hashes(db, record)
    program_rows, trusted_programs, drifted_programs = _evaluate_program_rows(
        programs,
        db=db,
        oracle_hash=oracle_hash,
        rulings_hash=rulings_hash,
    )
    trust = "unresolved" if drifted_programs else registry.trust_for_oracle(record.oracle_id)
    abilities = _printed_activated_abilities(record)
    oracle = _material_oracle_text(record).casefold()
    unresolved, generic_status = _resolve_card_unresolved(
        record,
        oracle_ir,
        trusted_programs,
        drifted_programs,
        abilities,
        db=db,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    status, trust, support_kind = _resolve_card_trust_and_status(
        record, trust, unresolved, generic_status, oracle, trusted_programs,
    )
    scenario_tests = sorted({test for program in programs for test in program.tests})
    ignored_reasons = sorted(
        {
            str(program.provenance.get("intentionally_ignored_reason") or program.notes)
            for program in programs
            if program.trust_level == "intentionally_ignored"
            and (program.provenance.get("intentionally_ignored_reason") or program.notes)
        }
    )
    return {
        "name": record.name,
        "oracle_id": record.oracle_id,
        "active_face": "front",
        "zones": sorted(
            {program.active_zone for program in programs}
            or (
                {"stack"}
                if record.is_instant or record.is_sorcery
                else {"battlefield", "stack"}
            )
        ),
        "semantic_family": sorted({coverage for program in programs for coverage in program.coverage}),
        "material_effect_categories": _material_effect_categories(record, abilities=abilities),
        "status": status,
        "trust_level": trust,
        "support_kind": support_kind,
        "oracle_hash": oracle_hash,
        "rulings_hash": rulings_hash,
        "source_hash_match": not drifted_programs,
        "scenario_tests": scenario_tests,
        "intentionally_ignored_reasons": ignored_reasons,
        "unresolved": unresolved,
        "programs": program_rows,
        "oracle_ir": _oracle_ir_report(oracle_ir, status, trusted_programs),
    }


def _register_deck_programs(
    db: CardDatabase,
    deck: DeckDefinition,
    registry: SemanticRegistry,
    capability_registry: CapabilityRegistry,
    capability_profile: str,
    compiled_oracle_irs: dict[str, tuple[CardRecord, OracleCardIR]],
) -> dict[str, Any]:
    return register_generated_programs(
        db,
        registry,
        (
            db.lookup(entry.name)
            for entry in deck.entries
            if entry.board in {"mainboard", "commander", "companion"}
        ),
        trust_level="provisional",
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        promote_exact_runtime_handlers=True,
        promote_exact_trigger_programs=True,
        promote_exact_effect_programs=True,
        promote_exact_capability_declarations=True,
        compiled_oracle_irs=compiled_oracle_irs,
    )


def _deck_preflight_rows(
    db: CardDatabase,
    deck: DeckDefinition,
    registry: SemanticRegistry,
    capability_registry: CapabilityRegistry,
    capability_profile: str,
    source_diagnostics: dict[str, dict[str, Any]] | None,
    compiled_oracle_irs: dict[str, tuple[CardRecord, OracleCardIR]],
    runtime_card_programs: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    card_programs: dict[str, Any] = {}
    for entry in deck.entries:
        if entry.board not in {"mainboard", "commander", "companion"}:
            continue
        record = db.lookup(entry.name)
        compiled = compiled_oracle_irs.get(record.oracle_id)
        if compiled is None or compiled[0] != record:
            compiled = (record, _status_oracle_ir(record, capability_registry, capability_profile))
        row = card_semantic_status(
            record,
            registry,
            db=db,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            _compiled_oracle_ir=compiled,
        )
        if source_diagnostics is not None:
            diagnostics = card_program_source_diagnostics(
                record, registry.programs_for_oracle(record.oracle_id),
                oracle_hash=row["oracle_hash"], rulings_hash=row["rulings_hash"],
            )
            for diagnostic in diagnostics:
                source_diagnostics[diagnostic["diagnostic_id"]] = diagnostic
            if diagnostics:
                row["source_hash_match"] = False
        program = (
            registry.card_program_for_oracle(record.oracle_id)
            if (source_diagnostics is None or row["source_hash_match"])
            and not any(reason.startswith("triggered_ability:") for reason in row["unresolved"])
            else None
        )
        if program is not None:
            program = with_checked_source_residuals(program, deferred_effect_residuals(compiled[1]))
            if runtime_card_programs is not None:
                runtime_card_programs[record.oracle_id] = program
            program = with_checked_source_residuals(program, _material_trigger_residuals(compiled[1]))
            card_programs[record.oracle_id] = program
            binding = bind_card_program_runtime(
                program,
                capability_registry=capability_registry,
                profile=capability_profile,
            )
            row["card_program_fingerprint"] = program.fingerprint
            row["card_program_trust_basis"] = program.trust_closure["trust_basis"]
            row["card_program_strict_capability_ready"] = binding["strict_capability_ready"]
            row["card_program_runtime_binding"] = binding
        else:
            row["card_program_fingerprint"] = None
            row["card_program_trust_basis"] = "unresolved"
            row["card_program_strict_capability_ready"] = False
            row["card_program_runtime_binding"] = None
        row["quantity"] = entry.quantity
        cards.append(row)
    return cards, card_programs


def _deck_strict_binding_blockers(
    cards: list[dict[str, Any]], match_blockers: list[str]
) -> list[str]:
    blockers = set(match_blockers)
    for row in cards:
        name = row["name"]
        if row["card_program_fingerprint"] is None:
            blockers.add(f"card_program:missing:{name}")
        binding = row["card_program_runtime_binding"]
        if binding is not None:
            blockers.update(f"card:{name}:{blocker}" for blocker in binding["blockers"])
    return sorted(blockers)


def _build_deck_preflight_report(
    db: CardDatabase,
    deck: DeckDefinition,
    registry: SemanticRegistry,
    capability_registry: CapabilityRegistry,
    capability_profile: str,
    cards: list[dict[str, Any]],
    card_programs: dict[str, Any],
    generation: dict[str, Any],
    source_diagnostics: dict[str, dict[str, Any]] | None,
) -> dict[str, Any]:
    quantities = Counter()
    for row in cards:
        quantities[row["status"]] += int(row["quantity"])
    unresolved_costs = [row["name"] for row in cards if "cast_cost" in row["unresolved"]]
    unresolved_abilities = [row["name"] for row in cards if "activated_ability" in row["unresolved"]]
    unresolved_triggers = [row["name"] for row in cards if "triggered_ability" in row["unresolved"]]
    unresolved_replacements = [row["name"] for row in cards if "replacement_effect" in row["unresolved"]]
    unresolved_cards = [row for row in cards if row["status"] == "unresolved"]
    partial_cards = [row for row in cards if row["status"] == "partial"]
    drifted_cards = [row["name"] for row in cards if not row["source_hash_match"]]
    ignored_without_reason = [
        row["name"]
        for row in cards
        if row["trust_level"] == "intentionally_ignored"
        and not row["intentionally_ignored_reasons"]
    ]
    oracle_ir_statuses = Counter(row["oracle_ir"]["status"] for row in cards)
    uncovered_oracle_residual_cards = [
        row["name"]
        for row in cards
        if row["oracle_ir"]["material_residual_count"]
        and not row["oracle_ir"]["covered_by_existing_trusted_runtime"]
    ]
    match_trust_closure = compute_match_trust_closure(
        card_programs.values(),
        registry=capability_registry,
        profile=capability_profile,
    )
    strict_binding_blockers = _deck_strict_binding_blockers(
        cards, match_trust_closure["blockers"]
    )
    deck_review_eligible = not (
        unresolved_cards or partial_cards or drifted_cards or ignored_without_reason
    )
    total_cards = deck.total_cards()
    card_rules_ready = (
        0 < total_cards == quantities["fully_playable"]
        and deck_review_eligible
        and not uncovered_oracle_residual_cards
        and all(row["card_program_strict_capability_ready"] for row in cards)
    )
    compatibility_ready = (
        deck_review_eligible
        and match_trust_closure["compatible_ready"]
        and all(
            row["card_program_runtime_binding"]["compatible_ready"]
            for row in cards
            if row["card_program_runtime_binding"] is not None
        )
    )
    return {
        "schema_version": PREFLIGHT_SCHEMA_VERSION,
        "deck": deck.name,
        "source": deck.source,
        "commander": list(deck.commanders),
        "deck_fingerprint": deck_list_fingerprint(deck),
        "deck_list_fingerprint": deck_list_fingerprint(deck),
        "deck_source_fingerprint": deck_source_fingerprint(deck),
        "capability_profile": capability_profile,
        "capability_registry_fingerprint": capability_registry.fingerprint,
        "capability_evidence_fingerprint": capability_registry.evidence_fingerprint,
        "card_data_metadata": db.metadata(),
        "total_cards": total_cards,
        "fully_playable_cards": quantities["fully_playable"],
        "partial_cards": quantities["partial"],
        "unresolved_cards": quantities["unresolved"],
        "unresolved_cast_costs": sorted(set(unresolved_costs)),
        "unresolved_activated_abilities": sorted(set(unresolved_abilities)),
        "unresolved_triggered_abilities": sorted(set(unresolved_triggers)),
        "unresolved_replacement_effects": sorted(set(unresolved_replacements)),
        "expected_arbiter_calls": sum(
            int(row["quantity"]) for row in unresolved_cards + partial_cards
        ),
        "deck_review_eligible_possible": deck_review_eligible,
        "card_rules_ready": card_rules_ready,
        "trusted_only_ready": (
            deck_review_eligible
            and not strict_binding_blockers
            and match_trust_closure["strict_capability_ready"]
        ),
        "compatibility_ready": compatibility_ready,
        "strict_binding_blockers": strict_binding_blockers,
        "match_trust_closure": match_trust_closure,
        "source_hash_drift_cards": sorted(set(drifted_cards)),
        **({"data_integrity_blockers": sorted(
            source_diagnostics.values(), key=lambda issue: (issue["card"].casefold(), issue["kind"]),
        )} if source_diagnostics is not None else {}),
        "intentionally_ignored_without_reason": sorted(set(ignored_without_reason)),
        "cards": cards,
        "semantic_packs": list(registry.loaded_packs),
        "oracle_compiler_version": ORACLE_COMPILER_VERSION,
        "oracle_ir_status_counts": dict(sorted(oracle_ir_statuses.items())),
        "oracle_ir_uncovered_residual_cards": sorted(set(uncovered_oracle_residual_cards)),
        "generated_semantics": generation,
        "generic_oracle_compiler_ready": all(
            row["oracle_ir"]["status"] == "exact"
            for row in cards
        ),
        "oracle_residual_gate_pass": not uncovered_oracle_residual_cards,
    }


@_capability_validation_snapshot()
@deck_requirement_snapshot()
@deck_component_binding_snapshot()
def semantic_preflight(
    db: CardDatabase,
    deck_or_source: DeckDefinition | str | Path,
    *,
    registry: SemanticRegistry | None = None,
    cache_dir: str | Path | None = None,
    force_refresh: bool = False,
    capability_profile: str = "commander_review",
    collect_source_diagnostics: bool = False,
    checked_card_programs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    registry = registry or SemanticRegistry()
    capability_registry = load_default_capability_registry()
    deck = (
        deck_or_source
        if isinstance(deck_or_source, DeckDefinition)
        else DeckLoader(db, cache_dir=cache_dir).load(
            deck_or_source, force_refresh=force_refresh
        )
    )
    compiled_oracle_irs: dict[str, tuple[CardRecord, OracleCardIR]] = {}
    generation = _register_deck_programs(
        db, deck, registry, capability_registry, capability_profile, compiled_oracle_irs,
    )
    source_diagnostics: dict[str, dict[str, Any]] | None = {} if collect_source_diagnostics else None
    # Prepared room rules reuse the registered runtime descriptors. Source
    # gaps apply to the assessment so a warm start matches a cold compile.
    runtime_card_programs = {} if checked_card_programs is not None else None
    cards, card_programs = _deck_preflight_rows(
        db, deck, registry, capability_registry, capability_profile, source_diagnostics,
        compiled_oracle_irs, runtime_card_programs,
    )
    report = _build_deck_preflight_report(
        db,
        deck,
        registry,
        capability_registry,
        capability_profile,
        cards,
        card_programs,
        generation,
        source_diagnostics,
    )
    if checked_card_programs is not None and runtime_card_programs is not None:
        checked_card_programs.update(runtime_card_programs)
    return report

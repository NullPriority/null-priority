"""Source-span, activation, keyword, and residual coverage helpers for preflight."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import asdict
import re
from typing import Any

from .card_programs.adapters import deferred_effect_residuals
from .compiler.ir_model import OracleCardIR, OracleResidual
from .compiler.preflight_keyword_coverage import static_lines_without_keyword_owners
from .cycling_abilities import PRINTED_CYCLING_KEYWORD_PATTERN
from .day_night_model import DAYBOUND_TEMPLATE_ID, DAY_NIGHT_CAPABILITY_ID, NIGHTBOUND_TEMPLATE_ID
from .preflight_text import (
    _BUILTIN_MATERIAL_KEYWORDS,
    _BUILTIN_STATIC_KEYWORDS,
    _MATERIAL_KEYWORDS,
    _mana_ability_requires_semantics,
    _material_effect_categories,
    _material_oracle_text,
    _static_lines_needing_program,
    _without_parenthetical_reminder,
    _without_quoted_granted_text,
)
from .rules.capabilities import CapabilityRegistry, load_default_capability_registry


def _trusted_activated_ability_is_covered(
    ability: Any,
    trusted_programs: list[Any],
    trusted_ids: set[str],
    bound_activation_lines: set[str],
) -> bool:
    if f"ability:{ability.ability_id}" in trusted_ids or ability.oracle_line in bound_activation_lines:
        return True
    from .rules.equip_preflight_coverage import trusted_equip_keyword_covers
    if trusted_equip_keyword_covers(ability, trusted_programs):
        return True
    if ability.crew_threshold is None:
        return False
    source_line = ability.line_index + 1
    return any(
        "activation.crew.fixed_power" in program.capability_dependencies
        and int(
            dict(program.provenance.get("source_span") or {}).get("line", -1)
        )
        == source_line
        for program in trusted_programs
    )


def _unique_bound_activation_lines(abilities, activation_lines):
    # Legacy activation IDs use flattened line numbers across faces. A unique
    # printed activation can instead be matched to its strictly bound native span.
    printed_lines = Counter(ability.oracle_line for ability in abilities)
    # The legacy parser excludes separately compiled quoted granted abilities.
    activation_lines = {_without_quoted_granted_text(line).strip() for line in activation_lines}
    return {
        ability.oracle_line for ability in abilities
        if printed_lines[ability.oracle_line] == 1
        and ability.oracle_line in activation_lines
    }


def _face_activation_coverage(record, abilities, native_slots):
    """Translate an exact face-local compiled activation back to its deck-report ID."""
    if len(record.faces) < 2:
        return set(), set()
    repeated = Counter(ability.oracle_line for ability in abilities)
    if not any(a.mana_ability or repeated[a.oracle_line] > 1 for a in abilities):
        return set(), set()

    # Preserve the legacy flattened IDs in reports. If reminder or grant
    # removal can alter line indices, do not infer a source slot.
    face_lines = {}
    offset = 0
    face_material = []
    seen_faces = set()
    for face in record.faces:
        face_id = str(face.get("name") or "")
        raw = str(face.get("oracle_text") or "")
        material = _without_quoted_granted_text(_without_parenthetical_reminder(raw))
        if (not face_id or face_id in seen_faces or not material.strip()
                or material.count("\n") != raw.count("\n")):
            return set(), set()
        seen_faces.add(face_id)
        face_material.append(material)
        lines = material.split("\n")
        for index, line in enumerate(lines):
            face_lines[offset + index] = (face_id, index + 1, line.strip())
        offset += len(lines) + 1  # Include the separator between faces.
    flattened = "\n//\n".join(face_material)
    if (flattened != _without_quoted_granted_text(_material_oracle_text(record))
            or len(flattened.splitlines()) != len(flattened.rstrip("\n").split("\n"))):
        return set(), set()

    exact_ids = set()
    bound_ids = set()
    for ability in abilities:
        slot = face_lines.get(ability.line_index)
        # Even unique mana lines have face-local IDs. A front-face transformation
        # and a back-face mana activation can occupy the very same local line.
        if ((ability.mana_ability or repeated[ability.oracle_line] > 1)
                and ability.ability_id == f"ab{ability.line_index + 1}"
                and slot is not None and slot[2] == ability.oracle_line):
            exact_ids.add(ability.ability_id)
            if native_slots[(*slot, ability.mana_ability)] == 1:
                bound_ids.add(ability.ability_id)
    return exact_ids, bound_ids


def _unresolved_printed_activations(
    record, abilities, trusted_programs, trusted_coverage, activation_lines,
    native_activation_slots, *, verified_sources,
):
    unresolved: list[str] = []
    trusted_ids = {
        program.ability_id
        for program in trusted_programs
        if program.ability_id.startswith("ability:")
    }
    bound_activation_lines = _unique_bound_activation_lines(abilities, activation_lines)
    face_activation_ids, bound_face_activations = (
        _face_activation_coverage(record, abilities, native_activation_slots)
        if verified_sources else (set(), set())
    )
    reviewed_activation_ids = {
        program.ability_id for program in trusted_programs
        if program.ability_id in trusted_ids
        and not str(program.provenance.get("authored_by", "")).startswith("oracle-ir-v")
    } if face_activation_ids else set()
    unresolved.extend(
        "activated_ability"
        for ability in abilities
        if not ability.compiled_cost and not ability.mana_ability
        and ability.oracle_line not in bound_activation_lines
        and ability.ability_id not in bound_face_activations
    )

    for ability in abilities:
        if ability.mana_ability:
            if (
                _mana_ability_requires_semantics(
                    record,
                    effect_text=ability.effect_text,
                )
                and ability.ability_id not in bound_face_activations
                and f"ability:{ability.ability_id}" not in (
                    reviewed_activation_ids if ability.ability_id in face_activation_ids else trusted_ids
                )
                and "restricted_mana" not in trusted_coverage
                and "mana_side_effect" not in trusted_coverage
            ):
                unresolved.append("mana_ability")
            continue
        builtin_fetch = bool(
            re.search(
                r"search your library for (?:an?|up to one) "
                r"(?:basic land|plains|island|swamp|mountain|forest)"
                r"(?: or (?:plains|island|swamp|mountain|forest))* card, "
                r"put (?:it|that card) onto the battlefield",
                ability.effect_text,
                re.IGNORECASE,
            )
        )
        # Generated abilities on split faces use face-local line indices.
        ids = reviewed_activation_ids if ability.ability_id in face_activation_ids else trusted_ids
        if (not builtin_fetch and ability.ability_id not in bound_face_activations
                and not _trusted_activated_ability_is_covered(
                    ability, trusted_programs, ids, bound_activation_lines,
                )):
            unresolved.append(f"activated_ability:{ability.ability_id}")
    return unresolved


def _has_bound_day_night_pair(record, bound_modes):
    if record.layout != "transform" or len(record.faces) != 2 or len(bound_modes) != 2:
        return False
    front, back = (str(face.get("name") or "") for face in record.faces)
    return bool(front and back and front != back and set(bound_modes) == {
        (front, DAYBOUND_TEMPLATE_ID), (back, NIGHTBOUND_TEMPLATE_ID),
    })


def _has_intrinsic_siege_creature_cast(record):
    """Check the intrinsic Siege cast handled by the native battle owner."""
    if record.layout != "transform" or len(record.faces) != 2:
        return False
    from .cast_timing import type_line_has_card_type

    front, back = record.faces
    return (
        bool(front.get("name") and back.get("name") and front["name"] != back["name"])
        and re.fullmatch(r"Battle\s+[—–-]\s+Siege", str(front.get("type_line") or ""), re.I) is not None
        and (type_line_has_card_type(str(back.get("type_line") or ""), "creature")
             or str(back.get("type_line") or "").casefold() == "enchantment")
        and not str(back.get("mana_cost") or "")
    )


def _bound_land_composition(record, ir, bound, db, registry, profile):
    """Only a complete, current lowering can explain a compound land hint."""
    if db is None or not record.is_land or len(ir.faces) != 1 or ir.status != "exact":
        return False, ()
    face, = ir.faces
    if not bound or len(bound) != len(face.nodes):
        return False, ()
    templates = {node.template_id for node in face.nodes}
    chosen = "activated-mana-source-chosen-color-v1" in templates and (
        "intrinsic-tapped-entry-color-composition-v1" in templates
        or {"intrinsic-entry-reveal-hand-or-tapped-v1", "intrinsic-entry-designation-v1"} <= templates
    ) and any(handler.get("designation") == "color" for node in face.nodes for handler in node.handlers)
    grants = tuple(
        face.oracle_text[node.span.start:node.span.end].strip()
        for node in face.nodes if node.template_id == "retaining-land-attack-grant-v1"
        and any(child.kind == "granted_triggered_ability"
                and child.node_id == node.node_id + ":granted"
                and child.span.line == node.span.line
                and node.span.start < child.span.start < child.span.end < node.span.end
                for child in face.nodes)
    )
    if not chosen and not grants:
        return False, ()

    # A trusted key or span alone does not prove the cost, catalog, operations,
    # granted-only identity, or all handlers of a compound replacement.
    from .compiler.program_generation import _generated_programs_from_ir

    expected = _generated_programs_from_ir(
        db, record, ir, trust_level="trusted", capability_registry=registry,
        capability_profile=profile, has_rules_derived_trust_carrier=False,
    )
    current = {program.key: program for program in bound.values()}
    if len(current) != len(expected) or any(current.get(program.key) != program for program in expected):
        return False, ()
    return chosen, grants


def _trusted_generated_source_coverage(
    record,
    oracle_ir,
    programs,
    capability_registry,
    profile,
    *,
    verified_sources,
    has_intrinsic_siege_fn: Callable[[Any], bool] | None = None,
):
    """Recognize only exact current source spans with bound native execution."""
    from .card_programs.binding import bind_semantic_program_runtime
    from .card_programs.model import _ability_face_id
    from .compiler.preflight_keyword_coverage import bound_mixed_keyword_lines

    siege_check = has_intrinsic_siege_fn or _has_intrinsic_siege_creature_cast
    ranges = {face.face_id: [] for face in oracle_ir.faces}
    bound_land_nodes = {}
    covered_occurrences = set()
    all_occurrences = set()
    activation_lines = set()
    native_activation_slots = Counter()
    bound_day_night = []
    verify_face_coverage = verified_sources and len(record.faces) >= 2
    for face in oracle_ir.faces:
        bound_clauses = {}
        all_occurrences.update(
            (face.face_id, line.strip())
            for line in _without_parenthetical_reminder(face.oracle_text).splitlines()
            if line.strip()
        )
        for program in programs:
            if (program.provenance.get("authored_by") != oracle_ir.compiler_version
                    or _ability_face_id(program) != face.face_id):
                continue
            node = next((
                node for node in face.nodes
                if node.exact and node.lowerable
                and not node.residual_ids
                and asdict(node.span) == program.provenance.get("source_span")
                and node.template_id == program.provenance.get("template_id")
            ), None)
            if node is None or not bind_semantic_program_runtime(
                program,
                capability_registry=capability_registry,
                profile=profile,
            )["strict"]:
                continue
            if record.is_land and verified_sources:
                bound_land_nodes[node.node_id] = program
            ranges[face.face_id].append((node.span.start, node.span.end))
            if ":sibling:" in node.node_id or ":numeric-instance:" in node.node_id:
                bound_clauses[node.node_id] = program.key
            text = face.oracle_text[node.span.start:node.span.end]
            source_lines = {
                line.strip()
                for line in _without_parenthetical_reminder(text).splitlines()
                if line.strip()
            }
            covered_occurrences.update((face.face_id, line) for line in source_lines)
            if node.kind in {"activated_ability", "mana_ability"}:
                if node.kind == "activated_ability":
                    activation_lines.update(source_lines)
                if verify_face_coverage and program.event == "activate" and len(source_lines) == 1:
                    ability_id = f"ability:ab{node.span.line}"
                    if program.ability_id in {ability_id, f"{ability_id}:face:{face.face_id}"}:
                        line = _without_quoted_granted_text(next(iter(source_lines))).strip()
                        native_activation_slots[face.face_id, node.span.line, line, node.kind == "mana_ability"] += 1
            elif (verify_face_coverage and node.kind == "keyword_ability"
                    and node.template_id in {DAYBOUND_TEMPLATE_ID, NIGHTBOUND_TEMPLATE_ID}
                    and program.event == "continuous" and program.active_zone == "battlefield"
                    and DAY_NIGHT_CAPABILITY_ID in program.capability_dependencies):
                bound_day_night.append((face.face_id, node.template_id))
        if bound_clauses:
            covered_occurrences.update(
                (face.face_id, line) for line in bound_mixed_keyword_lines(face, record.keywords, bound_clauses)
            )
    lines = {
        line for _, line in all_occurrences
        if all((face, line) in covered_occurrences for face, value in all_occurrences if value == line)
    }
    keywords = set()
    material_text = {
        face.face_id: _without_parenthetical_reminder(face.oracle_text, preserve_offsets=True)
        for face in oracle_ir.faces
    }
    for keyword in record.keywords:
        if keyword.casefold() == "cycling":
            pattern = PRINTED_CYCLING_KEYWORD_PATTERN
        elif keyword.casefold() == "transform":
            pattern = re.compile(r"\btransform(?:s|ed)?\b", re.I)
        else:
            pattern = re.compile(r"\b" + re.escape(keyword) + r"s?\b", re.I)
        # An Evoke reminder can mention the price outside the bound material span.
        matches = [
            (face.face_id, match) for face in oracle_ir.faces
            for match in pattern.finditer(
                material_text[face.face_id] if keyword.casefold() == "evoke" else face.oracle_text
            )
        ]
        if keyword.casefold() == "transform":
            material_matches = [
                (face.face_id, match) for face in oracle_ir.faces
                for match in pattern.finditer(material_text[face.face_id])
            ]
            if (verify_face_coverage and not material_matches
                    and all(face_id == oracle_ir.faces[0].face_id for face_id, _ in matches)
                    and siege_check(record)):
                keywords.add("transform")
                continue
            # A bound Disturb instruction can describe its back-face cast in reminder text.
            matches = material_matches or matches
            if not matches and _has_bound_day_night_pair(record, bound_day_night):
                keywords.add("transform")
        if matches and all(
            any(start <= match.start() and match.end() <= end for start, end in ranges[face_id])
            for face_id, match in matches
        ):
            keywords.add(keyword.casefold())
    return lines, keywords, lines & activation_lines, native_activation_slots, bound_land_nodes


def _unresolved_source_materials(
    record,
    oracle_ir,
    trusted_programs,
    capability_registry,
    capability_profile,
    *,
    db,
    abilities,
    default_capability_registry_fn: Callable[[], CapabilityRegistry] | None = None,
    has_intrinsic_siege_fn: Callable[[Any], bool] | None = None,
):
    """Keep source-bound native and reviewed material coverage together."""
    unresolved = []
    if next(deferred_effect_residuals(oracle_ir), None) is not None:
        unresolved.append("program_lowering")
    legacy_coverage = {
        value for program in trusted_programs
        if not str(program.provenance.get("authored_by", "")).startswith("oracle-ir-v")
        for value in program.coverage
    }
    registry_loader = default_capability_registry_fn or load_default_capability_registry
    registry = capability_registry or registry_loader()
    source_lines, source_keywords, activation_lines, native_activation_slots, bound = _trusted_generated_source_coverage(
        record,
        oracle_ir,
        trusted_programs,
        registry,
        capability_profile,
        verified_sources=db is not None,
        has_intrinsic_siege_fn=has_intrinsic_siege_fn,
    )
    replacement_lines = {
        line.strip() for line in _material_oracle_text(record).splitlines()
        if "instead" in line.casefold()
    }
    if replacement_lines - source_lines and "replacement_effect" not in legacy_coverage:
        unresolved.append("replacement_effect")
    if (
        static_lines_without_keyword_owners(
            [line for line in _static_lines_needing_program(record, abilities=abilities)
             if line.strip() not in source_lines],
            record=record,
            trusted_programs=trusted_programs,
        )
        and not legacy_coverage.intersection({
            "static_ability", "continuous_effect", "runtime_static_handler", "cost_reduction",
        })
    ):
        unresolved.append("static_ability")
    unsupported_keywords = sorted(
        {
            keyword.casefold()
            for keyword in record.keywords
            if keyword.casefold() in _MATERIAL_KEYWORDS
            and keyword.casefold() not in _BUILTIN_STATIC_KEYWORDS
            and keyword.casefold() not in _BUILTIN_MATERIAL_KEYWORDS
            and keyword.casefold() not in legacy_coverage
            and keyword.casefold() not in source_keywords
        }
    )
    if (
        unsupported_keywords
        and "keyword_ability" not in legacy_coverage
        and "combat_keyword" not in legacy_coverage
        and "protection_keyword" not in legacy_coverage
    ):
        unresolved.extend(
            f"keyword:{keyword}" for keyword in unsupported_keywords
        )
    if (
        "zone_permission" in _material_effect_categories(record, abilities=abilities)
        and not legacy_coverage.intersection(
            {
                "zone_permission",
                "graveyard_cast_permission",
                "graveyard_land_permission",
                "play_without_mana_cost",
            }
        )
        and any(
            line.strip() not in source_lines
            for line in _material_oracle_text(record).splitlines()
            if any(
                marker in line.casefold()
                for marker in (
                    "you may cast this card from",
                    "you may cast that card",
                    "you may play lands from",
                    "you may play it this turn",
                )
            )
        )
    ):
        unresolved.append("zone_permission")
    land = _bound_land_composition(record, oracle_ir, bound, db, registry, capability_profile)
    if len(bound) != len(trusted_programs):
        land = False, ()
    return tuple(unresolved), frozenset(legacy_coverage), source_lines, activation_lines, native_activation_slots, land


def _trigger_subscription_json(condition, limit) -> str:
    """Compare the same typed data across frozen IR and ordinary program containers."""
    from .replacement.immutable import freeze_value, thaw_value
    from .util import stable_json

    # Thawing a plain dict alone leaves any frozen descendants untouched.
    return stable_json(thaw_value(freeze_value((condition, limit))))


def _generated_trigger_mismatches(oracle_ir: OracleCardIR, programs) -> Iterator[str]:
    """A retained same-key trigger must still be discoverable in its compiled role."""
    from .ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .compiler.generated_program_identity import generated_ability_id
    from .compiler.program_composition import _resolution_destination

    current = {
        program.key: program for program in programs
        if program.provenance.get("authored_by") == oracle_ir.compiler_version
    }
    if not current:
        return
    for face in oracle_ir.faces:
        for node in face.nodes:
            if node.kind not in {"triggered_ability", "granted_triggered_ability"}:
                continue
            if not node.exact or not node.lowerable:
                continue
            ability_id = generated_ability_id(
                kind=node.kind, face_id=face.face_id, line=node.span.line,
                static_declaration=False, node_id=node.node_id,
            )
            key = f"{oracle_ir.oracle_id}:{ability_id}"
            program = current.get(key)
            if program is None:
                continue  # A reviewed overlay may own the event under a different key.
            granted = node.kind == "granted_triggered_ability"
            coverage = {"generated_oracle_ir", node.kind, *node.runtime_coverage, *node.mechanics}
            if not granted and node.active_zone == "battlefield":
                coverage.add(CURRENT_ABILITY_FRAGMENT_COVERAGE)
            if (
                program.ability_id != ability_id
                or program.event != node.event or program.active_zone != node.active_zone
                or program.provenance.get("face_id") != face.face_id
                or program.provenance.get("source_span") != asdict(node.span)
                or program.provenance.get("template_id") != node.template_id
                or program.provenance.get("granted_only", False) is not granted
                or set(program.coverage) != coverage
                or program.destination != _resolution_destination(node, node.mechanics)
                or _trigger_subscription_json(program.event_condition, program.trigger_limit)
                != _trigger_subscription_json(node.event_condition, node.trigger_limit)
            ):
                yield f"triggered_ability:{ability_id}:source_mismatch"


def _material_trigger_residuals(oracle_ir: OracleCardIR) -> Iterator[tuple[str, OracleResidual]]:
    """Find printed trigger gaps by face and source residual, including dependencies."""
    for face in oracle_ir.faces:
        if not face.residuals:
            continue
        trigger_ids = {
            residual_id
            for node in face.nodes
            if node.kind in {"triggered_ability", "granted_triggered_ability"}
            for residual_id in node.residual_ids
        }
        for residual in face.residuals:
            if residual.material and (
                residual.residual_id in trigger_ids
                or residual.kind in {"trigger", "trigger_effect", "trigger_linked_ability", "saga_chapter"}
            ):
                yield face.face_id, residual


def _oracle_ir_report(oracle_ir, status: str, trusted_programs) -> dict[str, Any]:
    return {
        "schema_version": oracle_ir.schema_version,
        "compiler_version": oracle_ir.compiler_version,
        "semantic_hash": oracle_ir.semantic_hash,
        "status": oracle_ir.status,
        "material_residual_count": len(
            oracle_ir.material_residuals
        ),
        "material_residuals": [
            {
                "kind": residual.kind,
                "reason": residual.reason,
                "source_line": residual.span.line,
                "blockers": list(residual.blockers),
            }
            for residual in oracle_ir.material_residuals
        ],
        "covered_by_trusted_card_semantics": (
            status == "fully_playable"
            and bool(trusted_programs)
        ),
        "covered_by_existing_trusted_runtime": (
            status == "fully_playable"
        ),
    }

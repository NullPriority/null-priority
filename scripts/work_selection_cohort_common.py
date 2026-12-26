from __future__ import annotations

"""Shared cohort accounting helpers, damage-prevention spec lookup, and call-time facade hooks."""

import sys
from quorune.rules.capabilities import (
    load_default_capability_registry as _default_load_default_capability_registry,
)
from scripts.cohort_compilation import (
    compile_cohort_card as _default_compile_oracle_card,
)
from functools import lru_cache
from typing import (
    Any,
    Mapping,
)

from quorune.abilities import parse_activated_abilities
from quorune.compiler.fixed_all_damage_prevention import (
    fixed_all_damage_prevention_specs,
)
from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
from quorune.oracle_ir import (
    _face_type_context,
    _without_parenthetical_reminder,
)
from quorune.work_selection_evidence import WorkSelectionCohortMeasurementError


def _facade_attr(name: str, fallback: Any) -> Any:
    facade = sys.modules.get("scripts.work_selection_cohort_measurements")
    if facade is not None and hasattr(facade, name):
        return getattr(facade, name)
    return fallback


def _load_default_capability_registry() -> Any:
    return _facade_attr(
        "load_default_capability_registry",
        _default_load_default_capability_registry,
    )()


def _compile_oracle_card(*args: Any, **kwargs: Any) -> Any:
    return _facade_attr(
        "compile_oracle_card",
        _default_compile_oracle_card,
    )(*args, **kwargs)


def _call_matches_probe(*args: Any, **kwargs: Any) -> Any:
    facade = sys.modules.get("scripts.work_selection_cohort_measurements")
    if facade is not None and hasattr(facade, "_matches_probe"):
        return facade._matches_probe(*args, **kwargs)
    from scripts.work_selection_cohort_matchers import _matches_probe

    return _matches_probe(*args, **kwargs)


def _call_matches_public_event_binding_closure_probe(*args: Any, **kwargs: Any) -> Any:
    facade = sys.modules.get("scripts.work_selection_cohort_measurements")
    if facade is not None and hasattr(facade, "_matches_public_event_binding_closure_probe"):
        return facade._matches_public_event_binding_closure_probe(*args, **kwargs)
    from scripts.work_selection_cohort_matchers import (
        _matches_public_event_binding_closure_probe,
    )

    return _matches_public_event_binding_closure_probe(*args, **kwargs)


load_default_capability_registry = _load_default_capability_registry
compile_oracle_card = _compile_oracle_card


def _additional_blocker_counts(cards: Mapping[str, int]) -> tuple[int, int]:
    return (
        sum(count == 1 for count in cards.values()),
        sum(count == 2 for count in cards.values()),
    )


def _pinned_cohort_record(cards_by_oracle_id, oracle_id):
    """Require the exact pinned record before measuring a frontier card."""
    record = cards_by_oracle_id.get(oracle_id)
    if record is None:
        raise WorkSelectionCohortMeasurementError(
            f"Cohort measurement lacks pinned card {oracle_id}"
        )
    return record


def _cohort_reaches_floor(coverage, complete_gain, ability_gain, residual_reduction):
    """Apply the three ordered alternatives in the cohort admission policy."""
    return (
        complete_gain >= int(coverage["minimum_complete_card_gain"])
        or ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )


def _compile_cohort_nodes(record, registry):
    """Compile one pinned card and index all its nodes without filtering."""
    compiled = compile_oracle_card(
        record,
        capability_registry=registry,
        capability_profile="commander_review",
    )
    nodes = {
        node.node_id: node
        for face in compiled.faces
        for node in face.nodes
    }
    return compiled, nodes


def _cohort_measurement_row(
    bundle_id: str,
    probe_id: str,
    cohort_fingerprint: str,
    *,
    affected_cards: int,
    complete_gain: int,
    blocker_counts: tuple[int, int],
    ability_gain: int,
    residual_reduction: int,
    reaches_floor: bool,
    candidate_accounting: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    one_additional, two_additional = blocker_counts
    row = {
        "measurement_id": "measurement:" + bundle_id.split(":", 1)[-1],
        "bundle_id": bundle_id,
        "probe_id": probe_id,
        "cohort_fingerprint": cohort_fingerprint,
        "affected_commander_cards": affected_cards,
        "complete_card_gain": complete_gain,
        "one_additional_blocker_cards": one_additional,
        "two_additional_blocker_cards": two_additional,
        "exact_ability_gain": ability_gain,
        "material_residual_reduction": residual_reduction,
        "decision": "bounded_executable" if reaches_floor else "retired_below_harvest_floor",
        "grants_gameplay_trust": False,
    }
    if candidate_accounting is not None:
        row["candidate_accounting"] = candidate_accounting
    return row


def _source_line(card_record: Any, ability: Mapping[str, Any]) -> str:
    faces = {
        "front": str(card_record.oracle_text),
        **{
            str(face.get("name") or ""): str(face.get("oracle_text") or "")
            for face in card_record.faces
            if str(face.get("name") or "")
        },
    }
    face_id = str(ability.get("face_id") or "front")
    text = faces.get(face_id, faces["front"])
    lines = text.splitlines()
    line_index = int(ability.get("source_line") or 0) - 1
    return lines[line_index] if 0 <= line_index < len(lines) else text


def _source_face_type_line(
    card_record: Any, ability: Mapping[str, Any]
) -> str:
    face_id = str(ability.get("face_id") or "front")
    if face_id == "front" or not card_record.faces:
        return str(card_record.type_line)
    for face in card_record.faces:
        if str(face.get("name") or "") == face_id:
            return str(face.get("type_line") or card_record.type_line)
    return str(card_record.type_line)


@lru_cache(maxsize=1)
def _spell_cast_probe_capability_registry():
    return load_default_capability_registry()


def _source_face_context(
    card_record: Any,
    ability: Mapping[str, Any],
) -> tuple[str, bool | None, Any]:
    face_id = str(ability.get("face_id") or "front")
    if face_id == "front":
        face_name = str(card_record.name)
        type_line = str(card_record.type_line)
    else:
        face = next(
            (
                value
                for value in card_record.faces
                if str(value.get("name") or "") == face_id
            ),
            None,
        )
        if face is None:
            face_name = str(card_record.name)
            type_line = str(card_record.type_line)
        else:
            face_name = str(face.get("name") or card_record.name)
            type_line = str(face.get("type_line") or card_record.type_line)
    _types, _permanent, _spell, support_source, attachment = (
        _face_type_context(type_line)
    )
    return face_name, support_source, attachment


_FIXED_ALL_DAMAGE_PREVENTION_FAMILIES = frozenset(
    {
        "continuous_layer:affected-player-ordering",
        "continuous_layer:continuous-effect-layers-and-dependencies",
        "event_binding:intervening-if-and-reflexive-trigger-grammar",
        "event_binding:normalized-event-binding",
        "replacement:damage-prevention",
        "replacement:replacement-applicability",
        "replacement:self-replacement-and-prevention-ordering",
        "target_or_choice:target-predicate",
    }
)


def _ability_family_ids(ability: Mapping[str, Any]) -> set[str]:
    return {
        str(family_id)
        for residual in ability.get("residuals", ())
        for family_id in residual.get("family_ids", ())
    }


def _fixed_all_damage_prevention_specs_for_ability(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> tuple[Any, ...] | None:
    if not _ability_family_ids(ability).issubset(
        _FIXED_ALL_DAMAGE_PREVENTION_FAMILIES
    ):
        return None
    source_name, _source_is_permanent, _attachment_relation = (
        _source_face_context(card_record, ability)
    )
    kind = str(ability.get("kind") or "")
    material = _without_parenthetical_reminder(source)
    bodies: list[str] = []
    if kind in {"spell_ability", "static_ability"}:
        bodies.append(material)
    elif kind == "activated_ability":
        parsed = parse_activated_abilities(
            card_name=source_name,
            oracle_text=material,
            keywords=getattr(card_record, "keywords", ()),
        )
        if len(parsed) == 1:
            bodies.append(parsed[0].effect_text)
    elif kind == "triggered_ability":
        binding = fixed_counter_trigger_binding(
            material,
            card_name=source_name,
        )
        if binding is not None:
            bodies.append(binding.body)
    expected_duration = (
        "static" if kind == "static_ability" else "until_end_of_turn"
    )
    for body in bodies:
        specs = fixed_all_damage_prevention_specs(
            body,
            card_name=source_name,
        )
        if specs is not None and all(
            spec.duration == expected_duration for spec in specs
        ):
            return specs
    return None

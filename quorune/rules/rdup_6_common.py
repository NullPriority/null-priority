"""Shared parameterized helpers for R-dup-6 rule clusters."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ..continuous_effect_state import ResolutionEffectSource
from ..creature_subtypes import canonical_creature_subtype
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value

_SUBTYPE_MARKER_RUNTIME_FIELDS = frozenset({"_runtime_source", "_replacement_selections", "reason"})


# --- Cluster A: combat attack requirements ---

def matches_normalized_rule_line(material_line: str, expected_text: str) -> bool:
    """Return whether normalized ``material_line`` equals ``expected_text``."""
    return " ".join(material_line.casefold().replace("\u2019", "'").split()) == expected_text


def combat_attack_requirement_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: Any,
    expected_text: str,
    dependencies: Sequence[str],
    reason: str,
    template_id: str,
    event: str,
    effect: Mapping[str, Any],
    capability_registry: Any,
    capability_profile: str,
    residuals: list[Any],
):
    """Build a static-ability combat declaration requirement OracleNode if text matches."""
    if not matches_normalized_rule_line(material_line, expected_text):
        return None
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleNode, append_residual

    gate = explicit_capabilities_gate(
        dependencies,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    blocked = (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=line,
            span=span,
            reason=reason,
            blockers=gate.blockers,
        ),
    ) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id,
        kind="static_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event=event,
        lowerable=True,
        exact=not blocked,
        template_id=template_id,
        effects=(dict(effect),),
        target_schema=None,
        mechanics=("cr-508-declare-attackers-step",),
        runtime_coverage=(),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def source_has_trusted_battlefield_capability(
    host: Any,
    card: Any,
    *,
    event: str,
    capability: str,
) -> bool:
    """Return whether ``card`` carries a current trusted battlefield program for ``capability``."""
    semantics = getattr(host, "semantics", None)
    if semantics is None:
        return False
    oracle_id = getattr(card, "oracle_id", None)
    if not oracle_id:
        record = host.card_record(card) if hasattr(host, "card_record") else None
        oracle_id = getattr(record, "oracle_id", None)
    if not oracle_id:
        return False
    for program in semantics.programs_for_oracle(oracle_id):
        if (
            program.event == event
            and program.active_zone == "battlefield"
            and capability in program.capability_dependencies
            and host.semantic_program_is_current_trusted(program)
        ):
            return True
    return False


# --- Cluster B: d20 receipts, controlled creatures, unique ref selection ---

def controlled_battlefield_creatures(
    host: Any,
    controller: str,
    *,
    include_tokens: bool = True,
) -> list[Any]:
    """Return phased-in battlefield creatures controlled by ``controller`` in sorted object-id order."""
    result: list[Any] = []
    for oid in sorted(host.state.players[controller].zones["battlefield"]):
        card = host.state.cards.get(oid)
        if card is None or card.zone != "battlefield" or card.phased_out or card.controller != controller:
            continue
        if not include_tokens and getattr(card, "is_token", False):
            continue
        effective = host._effective_card_data(card)
        types = host._type_parts(str(effective.get("type_line") or ""))[0]
        if "creature" in types:
            result.append(card)
    return result


def resolve_die_roll_receipt(
    host: Any,
    item: Any,
    *,
    instruction_pointer: int,
    outcome_context: str,
    sides: int,
    error_message: str,
) -> int:
    """Return a cached deterministic die-roll receipt or roll and persist a new one."""
    saved = item.context.get(outcome_context)
    if saved is not None:
        if (
            not isinstance(saved, Mapping)
            or saved.get("stack_ref") != item.ref
            or saved.get("instruction_pointer") != instruction_pointer
            or type(saved.get("result")) is not int
        ):
            raise GameRuleError(error_message)
        return saved["result"]
    from .night_shift_dice import roll_adjusted_game_die

    rolled = roll_adjusted_game_die(host, item, sides=sides, instruction_pointer=instruction_pointer)
    result = rolled.single_result
    item.context[outcome_context] = {
        "schema_version": 1,
        "stack_ref": item.ref,
        "instruction_pointer": instruction_pointer,
        "result": result,
    }
    return result


def validate_unique_ref_selection(
    selected_raw: Any,
    *,
    allowed_refs: Sequence[str],
    sequence_error: str,
    item_error: str,
    duplicate_template: str,
    disallowed_template: str,
    allow_none: bool = False,
    max_count: int | None = None,
    max_count_error: str | None = None,
) -> tuple[str, ...]:
    """Validate an ordered sequence of unique canonical card refs drawn from ``allowed_refs``."""
    if allow_none and selected_raw is None:
        return ()
    if isinstance(selected_raw, (str, bytes)) or not isinstance(selected_raw, Sequence):
        raise ValueError(sequence_error)
    if max_count is not None and len(selected_raw) > max_count:
        raise ValueError(max_count_error or f"Selection exceeds maximum of {max_count}")
    allowed = set(allowed_refs)
    seen: set[str] = set()
    ordered: list[str] = []
    for ref in selected_raw:
        if type(ref) is not str or not ref:
            raise ValueError(item_error)
        if ref in seen:
            raise ValueError(duplicate_template.format(ref=ref))
        if ref not in allowed:
            raise ValueError(disallowed_template.format(ref=ref))
        seen.add(ref)
        ordered.append(ref)
    return tuple(ordered)


# --- Cluster C: subtype-marker effects, validators, templates, intents ---

def canonical_subtype_or_raise(subtype: str, *, error_message: str) -> str:
    """Validate that ``subtype`` is already a canonical casefolded creature subtype."""
    canonical = canonical_creature_subtype(subtype)
    if canonical is None or canonical.casefold() != subtype:
        raise ValueError(error_message)
    return subtype


def build_subtype_marker_effect(
    *,
    op: str,
    field: str,
    version: int,
    subtype: str,
    error_prefix: str,
    card: str = "$target.0",
) -> dict[str, Any]:
    canonical = canonical_creature_subtype(subtype)
    if canonical is None:
        raise ValueError(f"{error_prefix}: {subtype!r}")
    return {
        "op": op,
        "card": card,
        field: {
            "schema_version": version,
            "subtype": canonical.casefold(),
        },
    }


def validate_subtype_marker_effect(
    effect: Mapping[str, Any],
    *,
    op: str,
    field: str,
    version: int,
    label: str,
    materialized: bool = False,
) -> str:
    if (
        not isinstance(effect, Mapping)
        or set(effect) - _SUBTYPE_MARKER_RUNTIME_FIELDS != {"op", "card", field}
        or effect.get("op") != op
    ):
        raise ValueError(f"{label} descriptor is malformed")
    card = effect.get("card")
    if not materialized and card != "$target.0":
        raise ValueError(f"{label} requires $target.0")
    if materialized and (type(card) is not str or not card or card.startswith("$")):
        label_lower = label[0].lower() + label[1:]
        raise ValueError(f"Resolved {label_lower} requires a bound card")
    marker = effect.get(field)
    if (
        not isinstance(marker, Mapping)
        or set(marker) != {"schema_version", "subtype"}
        or type(marker.get("schema_version")) is not int
        or marker["schema_version"] != version
        or type(marker.get("subtype")) is not str
    ):
        raise ValueError(f"{label} marker is malformed")
    return canonical_subtype_or_raise(
        marker["subtype"],
        error_message=f"{label} requires a canonical creature subtype",
    )


def match_subtype_marker_template(
    text: str,
    *,
    pattern: Any,
    template_id: str,
    effect_builder: Callable[[str], dict[str, Any]],
    target_schema: Mapping[str, Any],
    mechanics: tuple[str, ...],
):
    match = pattern.fullmatch(" ".join(text.strip().split()))
    if match is None:
        return None
    canonical = canonical_creature_subtype(match.group("subtype"))
    if canonical is None:
        return None
    return (
        template_id,
        (effect_builder(canonical),),
        dict(target_schema),
        mechanics,
    )


def subtype_marker_node_capabilities(
    effects: Sequence[Any],
    target_schema: Any,
    mechanics: Any,
    *,
    required_mechanics: set[str] | frozenset[str],
    expected_target: Mapping[str, Any],
    validator: Callable[[Mapping[str, Any]], str],
    dependencies: tuple[str, ...],
) -> tuple[str, ...]:
    if (
        len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or not required_mechanics.issubset(mechanics)
        or thaw_value(target_schema) != expected_target
    ):
        return ()
    try:
        validator(effects[0])
    except (TypeError, ValueError):
        return ()
    return dependencies


# --- Cluster D: targeted graveyard cast permission grants ---

def grant_targeted_graveyard_cast_permission(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str,
    annotation_field: str,
    allowed_kinds: set[str] | frozenset[str],
    expected_effect: Mapping[str, Any],
    runtime_deps_fn: Callable[[Any], Any],
    target_error: str,
    authority_error: str,
    card_error: str,
    required_deps: Sequence[str] | None = None,
    require_int_field: str | None = None,
) -> str:
    """Validate and record a turn-scoped graveyard cast permission annotation on the target card."""
    source = ResolutionEffectSource.from_effect(effect)
    item = next((entry for entry in host.state.stack if entry.ref == source.stack_ref), None)
    if (
        item is None
        or item.kind not in allowed_kinds
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
        or item.context.get("targets_revalidated") is not True
        or tuple(item.targets) != (effect.get("card"),)
        or source.object_id != item.source_object_id
    ):
        raise GameRuleError(target_error)
    program = host.semantics.get(item.semantic_key)
    expected = {**expected_effect, "card": effect["card"], "player": actor}
    if (
        program is None
        or not host.semantic_program_is_current_trusted(program)
        or not runtime_deps_fn(program)
        or (required_deps is not None and not set(required_deps) <= set(program.capability_dependencies))
        or (require_int_field is not None and type(effect.get(require_int_field)) is not int)
        or {
            key: value
            for key, value in thaw_value(effect).items()
            if key not in {"reason", "_runtime_source"}
        } != expected
    ):
        raise GameRuleError(authority_error)
    card = host._resolve_object(actor, effect["card"], zones={"graveyard"}, owned_only=True)
    if not card.is_card_object or card.face_down:
        raise GameRuleError(card_error)
    card.annotations[annotation_field] = {
        "schema_version": 1,
        "player": actor,
        "identity": card.logical_object_id,
        "turn_sequence": host.state.turn_sequence,
        "source": source.stack_ref,
    }
    host._log(
        actor,
        "permission.cast",
        "The selected card may be cast from its graveyard this turn.",
        {"object": card.ref, "player": actor, "reason": reason},
        importance=2,
        changed_objects=[card.object_id],
        changed_players=[actor],
    )
    return card.ref

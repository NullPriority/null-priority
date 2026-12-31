from __future__ import annotations

"""Oracle-text and compiled-IR probe matchers for work-selection cohort measurements."""

import re
from functools import partial
from typing import (
    Any,
    Callable,
    Mapping,
)

from quorune.abilities import parse_activated_abilities
from quorune.cast_lifecycles import HYBRID_WARP_LIFECYCLE_VERSION
from quorune.characteristic_evaluation import type_parts
from quorune.commander_pairing import partner_with_spec_for_material_line
from quorune.compiler.action_permission_templates import (
    static_action_permission_handler,
)
from quorune.compiler.activated_mana_nodes import _activated_effect_material
from quorune.compiler.activated_zone_change_costs import (
    fixed_activated_zone_change_cost,
)
from quorune.compiler.activation_restriction_templates import (
    static_activation_restriction_handler,
)
from quorune.compiler.cast_cost_modifier_templates import (
    self_spell_cost_reduction_handler,
    static_fixed_spell_cost_reduction_handler,
)
from quorune.compiler.continuous_templates import (
    attached_fixed_characteristics_handler,
    attached_quoted_ability_text,
    fixed_power_toughness_anthem_handler,
    fixed_public_state_characteristics_handler,
    fixed_query_characteristic_grant_handler,
    fixed_query_keyword_grant_handler,
    fixed_query_quoted_ability_text,
)
from quorune.compiler.damage_templates import source_pronoun_damage_effect_template
from quorune.compiler.destruction_templates import destruction_effect_template
from quorune.compiler.draw_templates import trigger_ability_word_material_line
from quorune.compiler.exile_templates import targeted_exile_effect_template
from quorune.compiler.fixed_cast_lifecycles import fixed_cast_lifecycle_spec
from quorune.compiler.fixed_counter_trigger_nodes import (
    FixedSpellCastCharacteristicQuery,
    MULTI_EVENT_BINDING_CLOSURE_VARIANTS,
    PUBLIC_ACTION_EVENT_BINDING_CLOSURE_VARIANTS,
    PUBLIC_EVENT_BINDING_CLOSURE_VARIANTS,
    fixed_counter_trigger_binding,
    fixed_typed_event_effect_trigger_node,
)
from quorune.compiler.fixed_entry_return_requirements import (
    fixed_entry_return_requirement_spec,
)
from quorune.compiler.fixed_library_selection_templates import (
    fixed_library_selection_effect_template,
)
from quorune.compiler.fixed_source_combat_growth import (
    FIXED_SOURCE_COMBAT_GROWTH_TEMPLATE_IDS,
    fixed_source_combat_growth_effect_template,
)
from quorune.compiler.hand_inspection_templates import (
    fixed_hand_inspection_effect_template,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.optional_effect_templates import fixed_optional_effect_template
from quorune.compiler.optional_payment_templates import (
    fixed_optional_mana_payment_template,
)
from quorune.compiler.oracle_source_text import is_nonexecuting_standalone_reminder
from quorune.compiler.public_cast_cost_modifiers import (
    public_cast_cost_modifier_template,
    public_cast_cost_modifier_v2_template,
)
from quorune.compiler.public_zone_move_templates import public_zone_move_effect_template
from quorune.compiler.qualified_zone_event_bindings import (
    COUNTER_QUALIFIED_ZONE_CAPABILITY,
    qualified_public_zone_event_binding_spec,
)
from quorune.compiler.query_characteristic_templates import (
    query_power_toughness_definition_handler,
    query_self_characteristics_handler,
)
from quorune.compiler.regeneration_templates import fixed_regeneration_effect_template
from quorune.compiler.static_cast_rule_templates import static_cast_rule_handler
from quorune.compiler.token_templates import fixed_token_creation_effect_template
from quorune.madness import fixed_madness_spec
from quorune.morph import (
    DISGUISE_CAST_METHOD,
    MEGAMORPH_CAST_METHOD,
    compile_fixed_mana_face_down_method,
)
from quorune.oracle_ir import (
    _effect_template,
    _face_type_context,
    _reviewed_atomic_effect_template,
    _reviewed_effect_template,
    _source_self_zone_trigger_match,
    _without_parenthetical_reminder,
)
from quorune.read_ahead import saga_chapter_line
from quorune.work_selection_evidence import WorkSelectionCohortMeasurementError
from scripts.work_selection_cohort_common import (
    _fixed_all_damage_prevention_specs_for_ability,
    _source_face_context,
    _source_face_type_line,
    _spell_cast_probe_capability_registry,
)
from scripts.work_selection_cohort_probes import (
    _PROBE_ABILITY_WORD_PUBLIC_EVENT_TRIGGER,
    _PROBE_ATTACHED_CHARACTERISTIC_CLOSURE,
    _PROBE_BATCHED_SUPPORT,
    _PROBE_BOUND_EFFECT_PROGRAM,
    _PROBE_CAST_CREATURE_TARGET,
    _PROBE_COUNTED_ACTIVATION_COST,
    _PROBE_COUNTER_PLACEMENT_EVENT,
    _PROBE_COUNTER_QUALIFIED_ZONE_EVENT,
    _PROBE_DECLARED_EFFECT_AMOUNT,
    _PROBE_ENTRY_DESIGNATIONS,
    _PROBE_ENTRY_DESIGNATIONS_V2,
    _PROBE_EVENT_CARD_RETURN,
    _PROBE_EXILE,
    _PROBE_FIXED_ACTIVATION_ZONE_CHANGE_PREDICATES,
    _PROBE_FIXED_ALL_DAMAGE_PREVENTION,
    _PROBE_FIXED_ANIMATION,
    _PROBE_FIXED_ATTACHMENT_ACTIONS,
    _PROBE_FIXED_BATTLEFIELD_QUERY_CHARACTERISTIC,
    _PROBE_FIXED_CASTING_SURFACE,
    _PROBE_FIXED_CAST_LIFECYCLES,
    _PROBE_FIXED_COMBAT_ENTRY_KEYWORD_LIFECYCLES,
    _PROBE_FIXED_CONTROL_UNTAP,
    _PROBE_FIXED_EFFECT_PAYMENT,
    _PROBE_FIXED_ENTRY_RETURN_REQUIREMENTS,
    _PROBE_FIXED_FACE_DOWN_LIFECYCLE,
    _PROBE_FIXED_HAND_INSPECTION,
    _PROBE_FIXED_KEYWORD_EVENT_EFFECTS,
    _PROBE_FIXED_LIBRARY_SELECTION,
    _PROBE_FIXED_MANA_MADNESS,
    _PROBE_FIXED_MULTI_EVENT_TRIGGER,
    _PROBE_FIXED_PUBLIC_NUMERIC_DAMAGE_TARGET,
    _PROBE_FIXED_SOURCE_COUNTER_ACTIVATION_COST,
    _PROBE_FIXED_SOURCE_PRONOUN_DAMAGE_TRIGGER,
    _PROBE_FIXED_TOKEN_PRODUCTION,
    _PROBE_KICKED_ENTRY,
    _PROBE_KICKED_SPELL,
    _PROBE_LINKED_EXILE_RETURN,
    _PROBE_NAMED_COUNTER_DOUBLING,
    _PROBE_OPTIONAL_EFFECT,
    _PROBE_OPTIONAL_MANA_PAYMENT,
    _PROBE_ORDINARY_SAGA_CHAPTER_PROGRAMS,
    _PROBE_PARTNER_WITH,
    _PROBE_PERMANENT_PRICE,
    _PROBE_PUBLIC_ACTION_EVENT_BINDING_CLOSURE,
    _PROBE_PUBLIC_CAST_COST_MODIFIER_CLOSURE,
    _PROBE_PUBLIC_COLLECTION_QUANTITY,
    _PROBE_PUBLIC_EVENT_BINDING_CLOSURE,
    _PROBE_PUBLIC_LIBRARY_ACTION_PERMISSIONS,
    _PROBE_PUBLIC_QUANTITY_MANA,
    _PROBE_PUBLIC_STATIC_ACTION_LEGALITY,
    _PROBE_PUBLIC_STATIC_CAST_COST_MODIFIER,
    _PROBE_QUALIFIED_ZONE_EVENT,
    _PROBE_QUERY_GATED_SELF_CHARACTERISTIC,
    _PROBE_QUERY_POWER_TOUGHNESS_DEFINITION,
    _PROBE_REGENERATION,
    _PROBE_SCALAR_EFFECT_AMOUNT,
    _PROBE_SELF_SPELL_COST_REDUCTION,
    _PROBE_SOURCE_COMBAT_GROWTH_TRIGGER,
    _PROBE_SOURCE_MAINTENANCE,
    _PROBE_SOURCE_SELF_REFERENCES,
    _PROBE_SPELL_CAST_CHARACTERISTIC,
    _PROBE_SPELL_HISTORY_TRANSFORMATIONS,
    _PROBE_STACK_CONTROLLER_PAYMENT,
    _PROBE_STANDALONE_REMINDER_LINES,
    _PROBE_STATIC_CHARACTERISTIC_SETTING,
    _PROBE_TAP_STATE_EVENT,
    _PROBE_TARGET_ANNOUNCEMENT,
    _PROBE_TEMPORARY_TARGET_INTERACTION,
    _PROBE_TOKEN,
    _PROBE_TOKEN_COPY_RECIPE,
    _PROBE_TRIGGER_ABILITY_WORD_CARRIER,
    _PROBE_TYPED_PUBLIC_EVENT_EFFECT_TRIGGER,
    _PROBE_TYPED_PUBLIC_STATE_CHARACTERISTIC_QUERY,
    _PROBE_TYPED_QUERY_SELF_CHARACTERISTIC,
    _PROBE_TYPED_QUOTED_ABILITY_GRANT,
    _PROBE_TYPED_SPELL_CAST_FACT_PREDICATE,
    _PROBE_WHOLE_HAND_DISCARD,
)


def _matches_query_self_characteristic_probe(
    probe_id: str,
    source: str,
    *,
    source_name: str,
) -> bool:
    """Keep the completed count grammar distinct from its gated extension."""

    if probe_id not in {
        _PROBE_TYPED_QUERY_SELF_CHARACTERISTIC,
        _PROBE_QUERY_GATED_SELF_CHARACTERISTIC,
        _PROBE_QUERY_POWER_TOUGHNESS_DEFINITION,
    }:
        raise WorkSelectionCohortMeasurementError(
            f"Unsupported query-characteristic probe: {probe_id}"
        )
    if probe_id == _PROBE_QUERY_POWER_TOUGHNESS_DEFINITION:
        return (
            query_power_toughness_definition_handler(
                source,
                source_name=source_name,
            )
            is not None
        )
    if query_self_characteristics_handler(source, source_name=source_name) is None:
        return False
    normalized = re.sub(
        r"\s+\([^()]*\)\.?$", "", source.strip()
    ).strip()
    ability_word = re.fullmatch(
        r"[A-Z][A-Za-z0-9' ]{0,80} — (?P<body>.+)",
        normalized,
    )
    if ability_word is not None:
        normalized = ability_word.group("body").strip()
    marker = normalized.casefold().rfind(" as long as ")
    query_gated = normalized.casefold().startswith("as long as ") or (
        marker > 0 and " gets " not in normalized[:marker].casefold()
    )
    return query_gated == (
        probe_id == _PROBE_QUERY_GATED_SELF_CHARACTERISTIC
    )


def _is_typed_public_state_characteristic_compilation(
    compiled: tuple[str, Mapping[str, Any], Any] | None,
) -> bool:
    if compiled is None:
        return False
    template_id, descriptor, _capabilities = compiled
    if template_id == "continuous-fixed-public-state-characteristics-v1":
        condition = descriptor.get("source_condition")
        return bool(
            isinstance(condition, Mapping)
            and condition.get("schema_version") == 2
            and condition.get("kind")
            in {
                "attached_matches_query",
                "query_count_at_least",
                "source_matches_query",
            }
        )
    if template_id not in {
        "continuous-fixed-query-anthem-v2",
        "continuous-fixed-query-characteristic-grant-v1",
        "continuous-fixed-query-keyword-grant-v2",
    }:
        return False
    condition = descriptor.get("condition")
    predicate = (
        condition.get("predicate")
        if isinstance(condition, Mapping)
        else None
    )
    state = (
        predicate.get("state_predicate")
        if isinstance(predicate, Mapping)
        else None
    )
    return bool(
        isinstance(state, Mapping)
        and any(
            state.get(field) is not None
            for field in (
                "attacking",
                "blocking",
                "enchanted",
                "equipped",
                "modified",
                "tapped",
            )
        )
    )


def _matches_typed_public_state_characteristic_query(
    source: str,
    *,
    source_name: str,
) -> bool:
    return any(
        _is_typed_public_state_characteristic_compilation(compiled)
        for compiled in (
            fixed_public_state_characteristics_handler(
                source,
                source_name=source_name,
            ),
            fixed_query_characteristic_grant_handler(source),
            fixed_query_keyword_grant_handler(source),
            fixed_power_toughness_anthem_handler(source),
        )
    )


def _token_instruction_candidates(line: str) -> tuple[str, ...]:
    normalized = " ".join(line.strip().split())
    bodies: list[str] = []
    if normalized.casefold().startswith("create "):
        bodies.append(normalized)
    elif normalized.startswith("• "):
        body = normalized[2:].strip()
        if body.casefold().startswith("create "):
            bodies.append(body)
    elif normalized.startswith("+ ") and " — " in normalized:
        body = normalized.split(" — ", 1)[1].strip()
        if body.casefold().startswith("create "):
            bodies.append(body)
    elif ": " in normalized and not normalized.startswith("{TK}"):
        body = normalized.split(": ", 1)[1].strip()
        if body.casefold().startswith("create "):
            bodies.append(body)
    elif normalized.casefold().startswith(("when ", "whenever ", "at ")):
        marker = normalized.casefold().find(", create ")
        if marker >= 0:
            bodies.append(normalized[marker + 2 :].strip())
    return tuple(dict.fromkeys(bodies))


_FIXED_NUMERIC_TARGET_SOURCE = re.compile(
    r"\btarget [^.]+? with (?:power|toughness|power or toughness|"
    r"total power and toughness) \d+ or (?:less|greater)\b",
    re.IGNORECASE,
)


_FIXED_DAMAGE_HISTORY_TARGET_SOURCE = re.compile(
    r"\btarget creature that (?:was dealt damage|dealt damage(?: to you)?) "
    r"this turn\b",
    re.IGNORECASE,
)


def _matches_fixed_public_numeric_damage_target(source: str) -> bool:
    normalized = " ".join(source.split())
    return bool(
        _FIXED_NUMERIC_TARGET_SOURCE.search(normalized)
        or _FIXED_DAMAGE_HISTORY_TARGET_SOURCE.search(normalized)
    )


def _exile_instruction_candidates(line: str) -> tuple[str, ...]:
    normalized = " ".join(line.strip().split())
    bodies = [normalized]
    if normalized.startswith("• "):
        bodies.append(normalized[2:].strip())
    if ": " in normalized and not normalized.startswith("{TK}"):
        bodies.append(normalized.split(": ", 1)[1].strip())
    if normalized.casefold().startswith(("when ", "whenever ", "at ")):
        marker = normalized.casefold().find(", exile ")
        if marker >= 0:
            bodies.append(normalized[marker + 2 :].strip())
    if " — " in normalized:
        bodies.append(normalized.split(" — ", 1)[1].strip())
    return tuple(dict.fromkeys(bodies))


def _optional_effect_instruction_candidates(line: str) -> tuple[str, ...]:
    normalized = " ".join(line.strip().split())
    candidates = [normalized]
    for candidate in tuple(candidates):
        if candidate.startswith("• "):
            candidates.append(candidate[2:].strip())
        if ": " in candidate and not candidate.startswith("{TK}"):
            candidates.append(candidate.split(": ", 1)[1].strip())
        if " — " in candidate:
            candidates.append(candidate.split(" — ", 1)[1].strip())
    for candidate in tuple(candidates):
        if candidate.casefold().startswith(
            ("when ", "whenever ", "at the beginning of ")
        ) and ", " in candidate:
            candidates.append(candidate.split(", ", 1)[1].strip())
    return tuple(
        dict.fromkeys(
            candidate
            for candidate in candidates
            if candidate.casefold().startswith("you may ")
        )
    )


def _fixed_regeneration_instruction_candidates(line: str) -> tuple[str, ...]:
    normalized = " ".join(
        _without_parenthetical_reminder(line).strip().split()
    )
    candidates = [normalized]
    for candidate in tuple(candidates):
        if candidate.startswith("• "):
            candidates.append(candidate[2:].strip())
        if ": " in candidate and not candidate.startswith("{TK}"):
            candidates.append(candidate.split(": ", 1)[1].strip())
        if " — " in candidate:
            candidates.append(candidate.split(" — ", 1)[1].strip())
    for candidate in tuple(candidates):
        if candidate.casefold().startswith(
            ("when ", "whenever ", "at the beginning of ")
        ) and ", " in candidate:
            candidates.append(candidate.split(", ", 1)[1].strip())
    return tuple(dict.fromkeys(candidates))


def _fixed_library_selection_instruction_candidates(
    line: str,
) -> tuple[str, ...]:
    normalized = " ".join(line.strip().split())
    candidates = [normalized]
    for marker in ("look at the top ", "reveal the top "):
        index = normalized.casefold().find(marker)
        if index >= 0:
            candidates.append(normalized[index:])
    return tuple(dict.fromkeys(candidates))


def _matches_integrated_spell_cast_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
    extended_only: bool,
) -> bool:
    card_name, source_is_permanent, attachment_relation = (
        _source_face_context(card_record, ability)
    )
    binding = fixed_counter_trigger_binding(source, card_name=card_name)
    subject = binding.spell_subject if binding is not None else None
    if (
        subject is None
        or (
            extended_only
            and not subject.extended
        )
        or (
            not extended_only
            and (
                subject.extended
                or not isinstance(
                    subject.characteristic_query,
                    FixedSpellCastCharacteristicQuery,
                )
            )
        )
    ):
        return False
    face_id = str(ability.get("face_id") or "front")
    face = next(
        (
            value
            for value in card_record.faces
            if str(value.get("name") or "") == face_id
        ),
        None,
    )
    type_line = str(
        (face or {}).get("type_line") or card_record.type_line
    )
    card_types, _permanent, _spell, _support, _attachment = (
        _face_type_context(type_line)
    )
    residuals = []
    node = fixed_typed_event_effect_trigger_node(
        node_id="probe:n1",
        line=source,
        material_line=source,
        span=SourceSpan(start=0, end=len(source), line=1),
        card_name=card_name,
        trusted_mechanics=frozenset(),
        capability_registry=_spell_cast_probe_capability_registry(),
        capability_profile="commander_review",
        residuals=residuals,
        effect_template=partial(
            _reviewed_effect_template,
            source_is_permanent=source_is_permanent,
            source_card_types=tuple(sorted(card_types)),
            source_attachment_relation=attachment_relation,
        ),
    )
    return bool(node is not None and node.exact and not residuals)


def _matches_spell_cast_characteristic_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> bool:
    return _matches_integrated_spell_cast_probe(
        source,
        card_record=card_record,
        ability=ability,
        extended_only=False,
    )


def _matches_typed_spell_cast_fact_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> bool:
    return _matches_integrated_spell_cast_probe(
        _without_parenthetical_reminder(source),
        card_record=card_record,
        ability=ability,
        extended_only=True,
    )


def _matches_typed_public_event_effect_trigger_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> bool:
    """Require both the selected event carrier and its integrated typed body."""

    material = _without_parenthetical_reminder(source)
    card_name, _source_is_permanent, _attachment_relation = (
        _source_face_context(card_record, ability)
    )
    binding = fixed_counter_trigger_binding(material, card_name=card_name)
    if (
        binding is None
        or binding.variant in {
            *PUBLIC_EVENT_BINDING_CLOSURE_VARIANTS,
            *PUBLIC_ACTION_EVENT_BINDING_CLOSURE_VARIANTS,
            *MULTI_EVENT_BINDING_CLOSURE_VARIANTS,
        }
        or not (
            binding.public_template_id is not None
            or re.fullmatch(
                r"Whenever (?:an opponent casts a (?:white|blue|black|red|green) "
                r"spell during your turn|you cast an instant spell during your "
                r"main phase), .+",
                material,
                re.IGNORECASE,
            )
        )
    ):
        return False
    return _typed_event_effect_node_is_exact(
        source,
        material=material,
        card_record=card_record,
        ability=ability,
    )


def _typed_event_effect_node_is_exact(
    source: str,
    *,
    material: str,
    card_record: Any,
    ability: Mapping[str, Any],
) -> bool:
    """Require the selected carrier and one integrated exact typed body."""

    card_name, source_is_permanent, attachment_relation = (
        _source_face_context(card_record, ability)
    )
    face_id = str(ability.get("face_id") or "front")
    face = next(
        (
            value
            for value in card_record.faces
            if str(value.get("name") or "") == face_id
        ),
        None,
    )
    type_line = str(
        (face or {}).get("type_line") or card_record.type_line
    )
    card_types, _permanent, _spell, _support, _attachment = (
        _face_type_context(type_line)
    )
    residuals = []
    node = fixed_typed_event_effect_trigger_node(
        node_id="probe:n1",
        line=source,
        material_line=material,
        span=SourceSpan(start=0, end=len(source), line=1),
        card_name=card_name,
        trusted_mechanics=frozenset(),
        capability_registry=_spell_cast_probe_capability_registry(),
        capability_profile="commander_review",
        residuals=residuals,
        effect_template=partial(
            _reviewed_effect_template,
            source_is_permanent=source_is_permanent,
            source_card_types=tuple(sorted(card_types)),
            source_attachment_relation=attachment_relation,
        ),
    )
    return bool(node is not None and node.exact and not residuals)


def _matches_event_binding_variant_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
    variants: frozenset[str],
) -> bool:
    """Match one source-controlled normalized-event grammar cohort."""

    material = _without_parenthetical_reminder(source)
    card_name, _source_is_permanent, _attachment_relation = (
        _source_face_context(card_record, ability)
    )
    binding = fixed_counter_trigger_binding(material, card_name=card_name)
    if (
        binding is None
        or binding.variant not in variants
    ):
        return False
    return _typed_event_effect_node_is_exact(
        source,
        material=material,
        card_record=card_record,
        ability=ability,
    )


def _matches_public_event_binding_closure_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> bool:
    """Match only the bounded post-v200 normalized-event grammar."""

    return _matches_event_binding_variant_probe(
        source,
        card_record=card_record,
        ability=ability,
        variants=PUBLIC_EVENT_BINDING_CLOSURE_VARIANTS,
    )


def _matches_public_action_event_binding_closure_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> bool:
    """Match only the bounded post-v202 public-action event grammar."""

    return _matches_event_binding_variant_probe(
        source,
        card_record=card_record,
        ability=ability,
        variants=PUBLIC_ACTION_EVENT_BINDING_CLOSURE_VARIANTS,
    )


def _matches_fixed_multi_event_trigger_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> bool:
    """Match only the bounded same-zone fixed multi-event grammar."""

    return _matches_event_binding_variant_probe(
        source,
        card_record=card_record,
        ability=ability,
        variants=MULTI_EVENT_BINDING_CLOSURE_VARIANTS,
    )


def _matches_ability_word_public_event_trigger_probe(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> bool:
    material = _without_parenthetical_reminder(source)
    if not re.fullmatch(
        r"(?:Heroic|Magecraft|Constellation|Battalion)\s+[—-]\s+.+",
        material,
        re.IGNORECASE,
    ):
        return False
    return _matches_typed_public_event_effect_trigger_probe(
        trigger_ability_word_material_line(material),
        card_record=card_record,
        ability=ability,
    )


def _fixed_hand_inspection_instruction_candidates(
    source: str,
    *,
    card_record: Any,
    ability: Mapping[str, Any],
) -> tuple[str, ...]:
    material = _without_parenthetical_reminder(source).strip()
    card_name, _source_is_permanent, _attachment_relation = (
        _source_face_context(card_record, ability)
    )
    candidates = [
        material,
        re.sub(r"^(?:[IVXLCDM]+|[•�])\s*[—-]\s*", "", material),
        trigger_ability_word_material_line(material),
    ]
    binding = fixed_counter_trigger_binding(material, card_name=card_name)
    if binding is not None:
        candidates.append(binding.body)
    candidates.extend(
        material[match.end() :]
        for match in re.finditer(
            r",\s+(?=(?:Target|Look at target)\b)",
            material,
            re.IGNORECASE,
        )
    )
    parsed = parse_activated_abilities(
        card_name=card_name,
        oracle_text=material,
        keywords=getattr(card_record, "keywords", ()),
    )
    candidates.extend(_activated_effect_material(activation) for activation in parsed)
    return tuple(dict.fromkeys(value for value in candidates if value))


_ProbeCategoryMatcher = Callable[..., bool]


def _require_probe_context(
    card_record: Any | None,
    ability: Mapping[str, Any] | None,
    message: str,
    *,
    require_ability: bool = True,
) -> None:
    if card_record is None or (require_ability and ability is None):
        raise WorkSelectionCohortMeasurementError(message)


def _card_texts(
    source: str,
    card_record: Any | None,
) -> tuple[str, ...]:
    if card_record is None:
        return (source,)
    return (
        source,
        *(str(face.get("oracle_text") or "") for face in card_record.faces),
    )


def _match_batched_and_text_probe(
    probe_id: str,
    source: str,
    *,
    card_record: Any | None = None,
    ability: Mapping[str, Any] | None = None,
) -> bool:
    if probe_id == _PROBE_CAST_CREATURE_TARGET:
        return bool(
            re.search(
                r"cast (?:a spell|an instant or sorcery spell) that targets a creature",
                source,
                re.I,
            )
        )
    if probe_id == _PROBE_PERMANENT_PRICE:
        return bool(
            card_record is not None
            and card_record.is_permanent_spell
            and re.search(
                r"^As an additional cost to cast this spell,",
                source,
                re.I | re.M,
            )
        )
    if probe_id == _PROBE_BATCHED_SUPPORT:
        return any(
            _matches_probe(probe, source, card_record=card_record, ability=ability)
            for probe in (
                _PROBE_SOURCE_MAINTENANCE,
                _PROBE_COUNTED_ACTIVATION_COST,
                _PROBE_KICKED_ENTRY,
                _PROBE_TARGET_ANNOUNCEMENT,
                _PROBE_KICKED_SPELL,
                _PROBE_EVENT_CARD_RETURN,
            )
        ) or bool(
            re.search(
                r"(?:counters?.*?\bX\b|that many.*?counters?|counters?.*?that many)",
                source,
                re.I,
            )
        )
    if probe_id == _PROBE_SOURCE_SELF_REFERENCES:
        _require_probe_context(
            card_record,
            ability,
            "Source-reference measurement requires original card context",
            require_ability=False,
        )
    texts = _card_texts(source, card_record)
    if probe_id == _PROBE_KICKED_SPELL:
        return any("if this spell was kicked," in text.casefold() for text in texts)
    if probe_id == _PROBE_EVENT_CARD_RETURN:
        return any(
            re.search(
                r"(?:dies|is put into a graveyard from the battlefield).*?return.*?hand",
                text,
                re.I,
            )
            for text in texts
        )
    if probe_id == _PROBE_TARGET_ANNOUNCEMENT:
        return any(
            re.search(r"becomes the target|cast a spell that targets", text, re.I)
            for text in texts
        )
    if probe_id == _PROBE_KICKED_ENTRY:
        return any("enters, if it was kicked," in text.casefold() for text in texts)
    if probe_id == _PROBE_COUNTED_ACTIVATION_COST:
        return any(
            re.search(
                r"\b(?:sacrifice|discard|exile|return) (?:two|three|four|five|six|seven|eight|nine|ten|[2-9]|10)\b",
                text,
                re.I,
            )
            for text in texts
        )
    if probe_id == _PROBE_SOURCE_MAINTENANCE:
        return any(
            re.search(r"\b(?:When|At the beginning of)\b.*\bsacrifice\b", text, re.I)
            for text in texts
        )
    if probe_id == _PROBE_SOURCE_SELF_REFERENCES:
        return any(
            re.search(r"\b(?:When|Whenever)\b|until end of turn", text, re.IGNORECASE)
            for text in texts
        )
    if probe_id == _PROBE_TOKEN_COPY_RECIPE:
        return any(
            re.search(
                r"create .+?tokens?.+?(?:copy|copies) of|\bpopulate\b", text, re.I
            )
            for text in texts
        )
    pattern = (
        r"basic land types? among|card types? among cards|colors? among|"
        r"mana symbols in the mana costs of|(?:greatest|highest|total) mana value (?:of|among)|"
        r"(?:one|two|three|four|five|[0-9]+) plus the number of|"
        r"(?:twice|[0-9]+ times) the number of|"
        r"the number of .+? plus (?:[0-9]+|the number of)|"
        r"toughness is equal to that number plus"
    )
    return any(re.search(pattern, text, re.IGNORECASE) for text in texts)


def _match_effect_pattern_and_state_probe(
    probe_id: str,
    source: str,
    *,
    card_record: Any | None = None,
    ability: Mapping[str, Any] | None = None,
) -> bool:
    if probe_id == _PROBE_TAP_STATE_EVENT:
        return bool(re.search(r"becomes (?:tapped|untapped)", source, re.IGNORECASE))
    if probe_id == _PROBE_SCALAR_EFFECT_AMOUNT:
        return any(
            term in source.casefold()
            for term in (
                "that much",
                "that many",
                "power",
                "toughness",
                "mana value",
                "where x",
            )
        )
    if probe_id == _PROBE_LINKED_EXILE_RETURN:
        return bool(re.search(r"\bexile\b.*\breturn\b", source, re.I | re.S))
    if probe_id == _PROBE_STACK_CONTROLLER_PAYMENT:
        return bool(re.search(r"counter target .+? unless .+? pays", source, re.I))
    if probe_id == _PROBE_FIXED_ANIMATION:
        return "until end of turn" in source.casefold() and any(
            word in source.casefold() for word in ("become", "base power")
        )
    if probe_id == _PROBE_FIXED_EFFECT_PAYMENT:
        return "if you do," in source.casefold() and bool(
            re.search(r"you may (?:pay|discard|sacrifice) ", source, re.I)
        )
    if probe_id == _PROBE_DECLARED_EFFECT_AMOUNT:
        # This only bounds the cohort. Actual lowering and strict runtime
        # binding below determine whether any card closes.
        return bool(
            card_record is not None
            and not card_record.faces
            and re.search(r"\bX\b", source)
        )
    if probe_id == _PROBE_NAMED_COUNTER_DOUBLING:
        return bool(
            re.search(r"double the number of [^\n.]+ counters on ", source, re.I)
        )
    if probe_id == _PROBE_PUBLIC_QUANTITY_MANA:
        return bool(
            re.search(
                r"Add (?:\{[WUBRGC]\} for each|an amount of \{[WUBRGC]\} equal to|X mana )",
                source,
                re.I,
            )
        )
    if probe_id == _PROBE_STATIC_CHARACTERISTIC_SETTING:
        from quorune.compiler.fixed_characteristic_settings import (
            fixed_characteristic_setting_handler,
        )

        return any(
            fixed_characteristic_setting_handler(line) is not None
            for line in source.splitlines()
        )
    if probe_id == _PROBE_WHOLE_HAND_DISCARD:
        return bool(
            re.search(r"\bdiscard(?:s)? (?:your|their)(?: entire)? hand", source, re.I)
        )
    if probe_id == _PROBE_BOUND_EFFECT_PROGRAM:
        return (" and " in source.casefold() or ". " in source) and any(
            word in source.casefold()
            for word in ("target ", "each player", "each opponent", "you ")
        )
    if probe_id in {_PROBE_ENTRY_DESIGNATIONS, _PROBE_ENTRY_DESIGNATIONS_V2}:
        return bool(
            re.search(
                r"As [^\n]+ enters, choose a (?:color|creature type)\.",
                source,
                re.IGNORECASE,
            )
        )
    if probe_id == _PROBE_FIXED_CONTROL_UNTAP:
        return (
            "gain control" in source.casefold()
            or "choose not to untap" in source.casefold()
        )
    if probe_id == _PROBE_TEMPORARY_TARGET_INTERACTION:
        return (
            "target " in source.casefold()
            and "until end of turn" in source.casefold()
        )
    return _matches_fixed_public_numeric_damage_target(source)


def _match_keyword_and_reminder_probe(
    probe_id: str,
    source: str,
    *,
    card_record: Any | None = None,
    ability: Mapping[str, Any] | None = None,
) -> bool:
    material = _without_parenthetical_reminder(source).strip()
    if probe_id == _PROBE_FIXED_COMBAT_ENTRY_KEYWORD_LIFECYCLES:
        fixed_cost = r"(?:\{(?:\d+|[WUBRGC])\})+"
        return bool(
            re.fullmatch(r"Myriad\.?", material, re.IGNORECASE)
            or re.fullmatch(
                rf"(?:(?:Commander )?Ninjutsu|Sneak|Web-slinging|Encore|Blitz) "
                rf"{fixed_cost}\.?",
                material,
                re.IGNORECASE,
            )
        )
    if probe_id == _PROBE_FIXED_KEYWORD_EVENT_EFFECTS:
        return bool(
            re.fullmatch(r"Ingest\.?", material, re.IGNORECASE)
            or re.fullmatch(
                r"(?:Afflict|Annihilator|Firebending|Mobilize|Soulshift) "
                r"(?:[1-9]|1\d|20)\.?",
                material,
                re.IGNORECASE,
            )
        )
    if probe_id == _PROBE_STANDALONE_REMINDER_LINES:
        transform = False
        dryad_arbor = False
        if card_record is not None and ability is not None:
            face_type_line = _source_face_type_line(card_record, ability)
            transform = str(getattr(card_record, "layout", "")) == "transform"
            normalized_type = face_type_line.replace("—", " ").casefold()
            dryad_arbor = (
                "land creature" in normalized_type
                and "forest dryad" in normalized_type
            )
        return is_nonexecuting_standalone_reminder(
            source,
            transform=transform,
            dryad_arbor=dryad_arbor,
        )
    if probe_id == _PROBE_SPELL_HISTORY_TRANSFORMATIONS:
        return bool(
            re.fullmatch(r"(?:Daybound|Nightbound)\.?", material, re.IGNORECASE)
            or re.fullmatch(
                r"At the beginning of each upkeep, if (?:no spells were cast "
                r"last turn|a player cast two or more spells last turn), "
                r"transform .+?\.?",
                material,
                re.IGNORECASE,
            )
        )
    if probe_id == _PROBE_PARTNER_WITH:
        return (
            partner_with_spec_for_material_line(
                _without_parenthetical_reminder(source)
            )
            is not None
        )
    if probe_id == _PROBE_FIXED_MANA_MADNESS:
        return (
            fixed_madness_spec(
                material_line=_without_parenthetical_reminder(source),
                oracle_line=source,
                line_index=0,
            )
            is not None
        )
    if probe_id == _PROBE_ORDINARY_SAGA_CHAPTER_PROGRAMS:
        _require_probe_context(
            card_record,
            ability,
            "Ordinary Saga chapter measurement requires card context",
        )
        _types, subtypes, _supertypes = type_parts(
            _source_face_type_line(card_record, ability)
        )
        return "saga" in subtypes and saga_chapter_line(source) is not None
    if probe_id == _PROBE_FIXED_FACE_DOWN_LIFECYCLE:
        raw_material = _without_parenthetical_reminder(source)
        method = compile_fixed_mana_face_down_method(raw_material)
        if method is not None:
            return method.method in {
                DISGUISE_CAST_METHOD,
                MEGAMORPH_CAST_METHOD,
            }
        binding = fixed_counter_trigger_binding(raw_material)
        return bool(
            binding is not None
            and binding.event.value == "permanent.turned_face_up"
            and binding.variant == "source_turned_face_up"
        )
    raw_material = _without_parenthetical_reminder(source)
    match = re.fullmatch(
        r"[A-Za-z][A-Za-z ']+\s+[—-]\s+(?P<body>.+)",
        raw_material,
    )
    return bool(
        match is not None
        and re.match(
            r"^(?:when|whenever|at the beginning of)\b",
            match.group("body"),
            re.IGNORECASE,
        )
    )


def _match_cast_legality_and_cost_probe(
    probe_id: str,
    source: str,
    *,
    card_record: Any | None = None,
    ability: Mapping[str, Any] | None = None,
) -> bool:
    if probe_id == _PROBE_PUBLIC_STATIC_ACTION_LEGALITY:
        source_name = (
            _source_face_context(card_record, ability)[0]
            if card_record is not None and ability is not None
            else "Static Action Rule Fixture"
        )
        cast_rule = static_cast_rule_handler(
            source,
            source_name=source_name,
        )
        activation_rule = static_activation_restriction_handler(source)
        return bool(
            cast_rule is not None
            or (
                activation_rule is not None
                and activation_rule[1].get("handler_id")
                == "restriction.activation.fixed-public.v1"
            )
        )
    if probe_id == _PROBE_PUBLIC_LIBRARY_ACTION_PERMISSIONS:
        lowered = static_action_permission_handler(source)
        return bool(
            lowered is not None
            and lowered[1].get("handler_id")
            in {
                "permission.action.library-top-visibility.v1",
                "permission.action.library-top-action.v1",
                "permission.action.additional-land-play.v1",
            }
        )
    if probe_id == _PROBE_SELF_SPELL_COST_REDUCTION:
        return self_spell_cost_reduction_handler(source) is not None
    if probe_id == _PROBE_PUBLIC_STATIC_CAST_COST_MODIFIER:
        return public_cast_cost_modifier_template(source) is not None
    if probe_id == _PROBE_PUBLIC_CAST_COST_MODIFIER_CLOSURE:
        return bool(
            self_spell_cost_reduction_handler(source) is not None
            or static_fixed_spell_cost_reduction_handler(source) is not None
            or public_cast_cost_modifier_v2_template(source) is not None
        )
    if probe_id == _PROBE_FIXED_CAST_LIFECYCLES:
        return fixed_cast_lifecycle_spec(source) is not None
    if probe_id == _PROBE_FIXED_CASTING_SURFACE:
        lifecycle = fixed_cast_lifecycle_spec(source)
        return bool(
            (
                lifecycle is not None
                and lifecycle.schema_version != HYBRID_WARP_LIFECYCLE_VERSION
            )
            or public_cast_cost_modifier_template(source) is not None
        )
    return fixed_entry_return_requirement_spec(source) is not None


def _match_zone_token_and_hand_probe(
    probe_id: str,
    source: str,
    *,
    card_record: Any | None = None,
    ability: Mapping[str, Any] | None = None,
) -> bool:
    if probe_id == _PROBE_FIXED_HAND_INSPECTION:
        _require_probe_context(
            card_record,
            ability,
            "Target-hand inspection measurement requires card context",
        )
        return any(
            fixed_hand_inspection_effect_template(body) is not None
            for body in _fixed_hand_inspection_instruction_candidates(
                source,
                card_record=card_record,
                ability=ability,
            )
        )
    if probe_id == _PROBE_FIXED_TOKEN_PRODUCTION:
        material = _without_parenthetical_reminder(source).strip()
        if fixed_token_creation_effect_template(material) is not None:
            return True
        if card_record is None:
            return False
        afterlife_parts = tuple(
            part.strip().rstrip(".") for part in material.split(",")
        )
        afterlife_matches = tuple(
            re.fullmatch(
                r"Afterlife (?P<count>[1-9]\d*)",
                part,
                re.IGNORECASE,
            )
            for part in afterlife_parts
        )
        return bool(
            "Afterlife" in getattr(card_record, "keywords", ())
            and afterlife_matches
            and all(
                match is not None and int(match.group("count")) <= 20
                for match in afterlife_matches
            )
        )
    if probe_id == _PROBE_TOKEN:
        return any(
            fixed_token_creation_effect_template(body) is not None
            for body in _token_instruction_candidates(source)
        )
    if probe_id == _PROBE_EXILE:
        return any(
            targeted_exile_effect_template(body) is not None
            or public_zone_move_effect_template(body) is not None
            for body in _exile_instruction_candidates(source)
        )
    return any(
        fixed_library_selection_effect_template(body) is not None
        for body in _fixed_library_selection_instruction_candidates(source)
    )


def _match_activation_and_damage_probe(
    probe_id: str,
    source: str,
    *,
    card_record: Any | None = None,
    ability: Mapping[str, Any] | None = None,
) -> bool:
    if probe_id == _PROBE_FIXED_ALL_DAMAGE_PREVENTION:
        _require_probe_context(
            card_record,
            ability,
            "All-damage prevention measurement requires card context",
        )
        return bool(
            _fixed_all_damage_prevention_specs_for_ability(
                source,
                card_record=card_record,
                ability=ability,
            )
        )
    if probe_id == _PROBE_FIXED_ACTIVATION_ZONE_CHANGE_PREDICATES:
        _require_probe_context(
            card_record,
            ability,
            "Fixed activation zone-change measurement requires card context",
        )
        source_name, _source_is_permanent, _attachment_relation = (
            _source_face_context(card_record, ability)
        )
        parsed = parse_activated_abilities(
            card_name=source_name,
            oracle_text=source,
            keywords=getattr(card_record, "keywords", ()),
        )
        if len(parsed) != 1:
            return False
        lowered = fixed_activated_zone_change_cost(parsed[0])
        return bool(
            lowered.compiled_cost
            and len(lowered.choices) == 1
            and lowered.choices[0].fixed_zone_change_cost() is not None
        )
    if probe_id == _PROBE_FIXED_SOURCE_COUNTER_ACTIVATION_COST:
        _require_probe_context(
            card_record,
            ability,
            "Fixed source-counter activation-cost measurement requires card context",
        )
        source_name, _source_is_permanent, _attachment_relation = (
            _source_face_context(card_record, ability)
        )
        parsed = parse_activated_abilities(
            card_name=source_name,
            oracle_text=source,
            keywords=getattr(card_record, "keywords", ()),
        )
        return bool(
            len(parsed) == 1
            and parsed[0].compiled_cost
            and parsed[0].source_counter_removal_cost is not None
        )
    _require_probe_context(
        card_record,
        ability,
        "Fixed-regeneration measurement requires card context",
    )
    card_name, source_is_permanent, attachment_relation = (
        _source_face_context(card_record, ability)
    )
    return any(
        fixed_regeneration_effect_template(
            body,
            card_name=card_name,
            source_is_permanent=source_is_permanent,
            source_attachment_relation=attachment_relation,
        )
        is not None
        or (
            (template := destruction_effect_template(body)) is not None
            and template.regeneration_prohibited
        )
        for body in _fixed_regeneration_instruction_candidates(source)
    )


def _match_attachment_and_characteristic_probe(
    probe_id: str,
    source: str,
    *,
    card_record: Any | None = None,
    ability: Mapping[str, Any] | None = None,
) -> bool:
    if probe_id == _PROBE_FIXED_ATTACHMENT_ACTIONS:
        _require_probe_context(
            card_record,
            ability,
            "Fixed attachment-action measurement requires card context",
        )
        material = _without_parenthetical_reminder(source).strip()
        source_name, _source_is_permanent, _attachment_relation = (
            _source_face_context(card_record, ability)
        )
        types, subtypes, _supertypes = type_parts(
            _source_face_type_line(card_record, ability)
        )
        known_keywords = {
            str(value).casefold()
            for value in getattr(card_record, "keywords", ())
        }
        if material.casefold() in {"living weapon", "for mirrodin!"}:
            return material.casefold() in known_keywords
        source_entry = _source_self_zone_trigger_match(
            material,
            card_name=source_name,
        )
        if source_entry is not None:
            return bool(
                source_entry.group("event").casefold() == "enters"
                and source_entry.group("body").casefold()
                == "attach it to target creature you control."
                and "artifact" in types
                and "equipment" in subtypes
            )
        if "equip" in known_keywords and "equipment" in subtypes:
            return bool(
                re.fullmatch(
                    r"Equip (?:creature token|commander|legendary creature|"
                    r"[A-Z][A-Za-z'-]*) (?:\{(?:\d+|[WUBRGC])\})+\.?",
                    material,
                )
                or re.fullmatch(
                    r"Equip \{(?:\d+|[WUBRGC])\}\. "
                    r"Activate only once each turn\.",
                    material,
                    re.IGNORECASE,
                )
            )
        return bool(
            "enchantment" in types
            and "aura" in subtypes
            and re.fullmatch(
                r"(?:\{(?:\d+|[WUBRGC])\})+: Attach this Aura to target "
                r"creature(?: other than enchanted creature)?\.?",
                material,
                re.IGNORECASE,
            )
        )
    if probe_id == _PROBE_TYPED_QUOTED_ABILITY_GRANT:
        if card_record is None:
            return False
        source_name, _source_is_permanent, _attachment_relation = (
            _source_face_context(card_record, ability or {})
        )
        return bool(
            fixed_query_quoted_ability_text(source) is not None
            or attached_quoted_ability_text(
                source,
                source_name=source_name,
            )
            is not None
        )
    if probe_id == _PROBE_FIXED_BATTLEFIELD_QUERY_CHARACTERISTIC:
        return any(
            handler(source) is not None
            for handler in (
                fixed_query_characteristic_grant_handler,
                fixed_query_keyword_grant_handler,
                fixed_power_toughness_anthem_handler,
            )
        )
    if probe_id == _PROBE_ATTACHED_CHARACTERISTIC_CLOSURE:
        _require_probe_context(
            card_record,
            ability,
            "Attached-characteristic measurement requires card context",
        )
        source_name, _source_is_permanent, _attachment_relation = (
            _source_face_context(card_record, ability)
        )
        return (
            attached_fixed_characteristics_handler(
                source,
                source_name=source_name,
            )
            is not None
        )
    _require_probe_context(
        card_record,
        ability,
        "Typed public-state characteristic measurement requires card context",
    )
    source_name, _source_is_permanent, _attachment_relation = (
        _source_face_context(card_record, ability)
    )
    return _matches_typed_public_state_characteristic_query(
        source,
        source_name=source_name,
    )


def _match_public_event_binding_probe(
    probe_id: str,
    source: str,
    *,
    card_record: Any | None = None,
    ability: Mapping[str, Any] | None = None,
) -> bool:
    if probe_id == _PROBE_COUNTER_PLACEMENT_EVENT:
        from quorune.compiler.counter_placement_event_bindings import (
            counter_placement_event_binding_spec,
        )

        return any(
            counter_placement_event_binding_spec(
                line, card_name=card_record.name if card_record else None
            )
            is not None
            for line in source.splitlines()
        )
    if probe_id in {_PROBE_QUALIFIED_ZONE_EVENT, _PROBE_COUNTER_QUALIFIED_ZONE_EVENT}:
        _require_probe_context(
            card_record,
            ability,
            "Qualified zone query measurement requires card context",
            require_ability=False,
        )
        for line in source.splitlines():
            binding = qualified_public_zone_event_binding_spec(
                trigger_ability_word_material_line(
                    _without_parenthetical_reminder(line)
                ),
                card_name=str(card_record.name),
            )
            if binding is not None and (
                COUNTER_QUALIFIED_ZONE_CAPABILITY in binding.capabilities
            ) == (probe_id == _PROBE_COUNTER_QUALIFIED_ZONE_EVENT):
                return True
        return False
    event_probes: dict[str, tuple[str, Callable[..., bool]]] = {
        _PROBE_TYPED_PUBLIC_EVENT_EFFECT_TRIGGER: (
            "Typed public-event measurement requires card context",
            _matches_typed_public_event_effect_trigger_probe,
        ),
        _PROBE_PUBLIC_EVENT_BINDING_CLOSURE: (
            "Public event-binding closure measurement requires card context",
            _matches_public_event_binding_closure_probe,
        ),
        _PROBE_PUBLIC_ACTION_EVENT_BINDING_CLOSURE: (
            "Public-action event-binding closure measurement requires card context",
            _matches_public_action_event_binding_closure_probe,
        ),
        _PROBE_FIXED_MULTI_EVENT_TRIGGER: (
            "Fixed multi-event trigger measurement requires card context",
            _matches_fixed_multi_event_trigger_probe,
        ),
        _PROBE_ABILITY_WORD_PUBLIC_EVENT_TRIGGER: (
            "Ability-word public-event measurement requires card context",
            _matches_ability_word_public_event_trigger_probe,
        ),
        _PROBE_SPELL_CAST_CHARACTERISTIC: (
            "Spell-cast characteristic measurement requires card context",
            _matches_spell_cast_characteristic_probe,
        ),
        _PROBE_TYPED_SPELL_CAST_FACT_PREDICATE: (
            "Typed spell-cast fact measurement requires card context",
            _matches_typed_spell_cast_fact_probe,
        ),
    }
    message, matcher = event_probes[probe_id]
    _require_probe_context(card_record, ability, message)
    return matcher(source, card_record=card_record, ability=ability)


def _match_trigger_effect_probe(
    probe_id: str,
    source: str,
    *,
    card_record: Any | None = None,
    ability: Mapping[str, Any] | None = None,
) -> bool:
    if probe_id == _PROBE_SOURCE_COMBAT_GROWTH_TRIGGER:
        _require_probe_context(
            card_record,
            ability,
            "Source combat-growth measurement requires card context",
        )
        card_name, _source_is_permanent, _attachment_relation = (
            _source_face_context(card_record, ability)
        )
        binding = fixed_counter_trigger_binding(
            _without_parenthetical_reminder(source),
            card_name=card_name,
        )
        return bool(
            binding is not None
            and fixed_source_combat_growth_effect_template(
                binding.body,
                event=binding.event.value,
                variant=binding.variant,
            )[0]
            in FIXED_SOURCE_COMBAT_GROWTH_TEMPLATE_IDS
        )
    if probe_id == _PROBE_OPTIONAL_EFFECT:
        _require_probe_context(
            card_record,
            ability,
            "Fixed optional-effect measurement requires card context",
        )
        card_name, source_is_permanent, _attachment_relation = (
            _source_face_context(card_record, ability)
        )
        binding = fixed_counter_trigger_binding(
            _without_parenthetical_reminder(source),
            card_name=card_name,
        )
        if binding is None or binding.variant in {
            *PUBLIC_EVENT_BINDING_CLOSURE_VARIANTS,
            *PUBLIC_ACTION_EVENT_BINDING_CLOSURE_VARIANTS,
            *MULTI_EVENT_BINDING_CLOSURE_VARIANTS,
        }:
            return False
        compile_effect = partial(
            _reviewed_atomic_effect_template,
            card_name=card_name,
            source_is_permanent=source_is_permanent,
        )
        return any(
            fixed_optional_effect_template(
                body,
                compile_effect=compile_effect,
            )
            is not None
            for body in _optional_effect_instruction_candidates(binding.body)
        )
    if probe_id == _PROBE_OPTIONAL_MANA_PAYMENT:
        _require_probe_context(
            card_record,
            ability,
            "Fixed optional mana-payment measurement requires card context",
        )
        card_name, source_is_permanent, attachment_relation = (
            _source_face_context(card_record, ability)
        )
        material = _without_parenthetical_reminder(source)
        binding = fixed_counter_trigger_binding(
            material,
            card_name=card_name,
        )
        source_self = _source_self_zone_trigger_match(
            material,
            card_name=card_name,
        )
        body = (
            binding.body
            if binding is not None
            else source_self.group("body")
            if source_self is not None
            else ""
        )
        return bool(
            body
            and fixed_optional_mana_payment_template(
                body,
                compile_effect=partial(
                    _effect_template,
                    card_name=card_name,
                    source_is_permanent=source_is_permanent,
                    source_attachment_relation=attachment_relation,
                ),
            )
            is not None
        )
    _require_probe_context(
        card_record,
        ability,
        "Fixed source-pronoun damage-trigger measurement requires card context",
    )
    card_name, _source_is_permanent, _attachment_relation = (
        _source_face_context(card_record, ability)
    )
    binding = _source_self_zone_trigger_match(
        _without_parenthetical_reminder(source),
        card_name=card_name,
    )
    return bool(
        binding is not None
        and binding.group("event").casefold() in {"enters", "dies"}
        and source_pronoun_damage_effect_template(binding.group("body"))
        is not None
    )


_PROBE_MATCHER_GROUPS: tuple[
    tuple[frozenset[str], _ProbeCategoryMatcher], ...
] = (
    (
        frozenset(
            {
                _PROBE_CAST_CREATURE_TARGET,
                _PROBE_PERMANENT_PRICE,
                _PROBE_BATCHED_SUPPORT,
                _PROBE_KICKED_SPELL,
                _PROBE_EVENT_CARD_RETURN,
                _PROBE_TARGET_ANNOUNCEMENT,
                _PROBE_KICKED_ENTRY,
                _PROBE_COUNTED_ACTIVATION_COST,
                _PROBE_SOURCE_MAINTENANCE,
                _PROBE_SOURCE_SELF_REFERENCES,
                _PROBE_TOKEN_COPY_RECIPE,
                _PROBE_PUBLIC_COLLECTION_QUANTITY,
            }
        ),
        _match_batched_and_text_probe,
    ),
    (
        frozenset(
            {
                _PROBE_TAP_STATE_EVENT,
                _PROBE_SCALAR_EFFECT_AMOUNT,
                _PROBE_LINKED_EXILE_RETURN,
                _PROBE_STACK_CONTROLLER_PAYMENT,
                _PROBE_FIXED_ANIMATION,
                _PROBE_FIXED_EFFECT_PAYMENT,
                _PROBE_DECLARED_EFFECT_AMOUNT,
                _PROBE_NAMED_COUNTER_DOUBLING,
                _PROBE_PUBLIC_QUANTITY_MANA,
                _PROBE_STATIC_CHARACTERISTIC_SETTING,
                _PROBE_WHOLE_HAND_DISCARD,
                _PROBE_BOUND_EFFECT_PROGRAM,
                _PROBE_ENTRY_DESIGNATIONS,
                _PROBE_ENTRY_DESIGNATIONS_V2,
                _PROBE_FIXED_CONTROL_UNTAP,
                _PROBE_TEMPORARY_TARGET_INTERACTION,
                _PROBE_FIXED_PUBLIC_NUMERIC_DAMAGE_TARGET,
            }
        ),
        _match_effect_pattern_and_state_probe,
    ),
    (
        frozenset(
            {
                _PROBE_FIXED_COMBAT_ENTRY_KEYWORD_LIFECYCLES,
                _PROBE_FIXED_KEYWORD_EVENT_EFFECTS,
                _PROBE_STANDALONE_REMINDER_LINES,
                _PROBE_SPELL_HISTORY_TRANSFORMATIONS,
                _PROBE_PARTNER_WITH,
                _PROBE_FIXED_MANA_MADNESS,
                _PROBE_ORDINARY_SAGA_CHAPTER_PROGRAMS,
                _PROBE_FIXED_FACE_DOWN_LIFECYCLE,
                _PROBE_TRIGGER_ABILITY_WORD_CARRIER,
            }
        ),
        _match_keyword_and_reminder_probe,
    ),
    (
        frozenset(
            {
                _PROBE_PUBLIC_STATIC_ACTION_LEGALITY,
                _PROBE_PUBLIC_LIBRARY_ACTION_PERMISSIONS,
                _PROBE_SELF_SPELL_COST_REDUCTION,
                _PROBE_PUBLIC_STATIC_CAST_COST_MODIFIER,
                _PROBE_PUBLIC_CAST_COST_MODIFIER_CLOSURE,
                _PROBE_FIXED_CAST_LIFECYCLES,
                _PROBE_FIXED_CASTING_SURFACE,
                _PROBE_FIXED_ENTRY_RETURN_REQUIREMENTS,
            }
        ),
        _match_cast_legality_and_cost_probe,
    ),
    (
        frozenset(
            {
                _PROBE_FIXED_HAND_INSPECTION,
                _PROBE_FIXED_TOKEN_PRODUCTION,
                _PROBE_TOKEN,
                _PROBE_EXILE,
                _PROBE_FIXED_LIBRARY_SELECTION,
            }
        ),
        _match_zone_token_and_hand_probe,
    ),
    (
        frozenset(
            {
                _PROBE_FIXED_ALL_DAMAGE_PREVENTION,
                _PROBE_FIXED_ACTIVATION_ZONE_CHANGE_PREDICATES,
                _PROBE_FIXED_SOURCE_COUNTER_ACTIVATION_COST,
                _PROBE_REGENERATION,
            }
        ),
        _match_activation_and_damage_probe,
    ),
    (
        frozenset(
            {
                _PROBE_FIXED_ATTACHMENT_ACTIONS,
                _PROBE_TYPED_QUOTED_ABILITY_GRANT,
                _PROBE_FIXED_BATTLEFIELD_QUERY_CHARACTERISTIC,
                _PROBE_ATTACHED_CHARACTERISTIC_CLOSURE,
                _PROBE_TYPED_PUBLIC_STATE_CHARACTERISTIC_QUERY,
            }
        ),
        _match_attachment_and_characteristic_probe,
    ),
    (
        frozenset(
            {
                _PROBE_COUNTER_PLACEMENT_EVENT,
                _PROBE_QUALIFIED_ZONE_EVENT,
                _PROBE_COUNTER_QUALIFIED_ZONE_EVENT,
                _PROBE_TYPED_PUBLIC_EVENT_EFFECT_TRIGGER,
                _PROBE_PUBLIC_EVENT_BINDING_CLOSURE,
                _PROBE_PUBLIC_ACTION_EVENT_BINDING_CLOSURE,
                _PROBE_FIXED_MULTI_EVENT_TRIGGER,
                _PROBE_ABILITY_WORD_PUBLIC_EVENT_TRIGGER,
                _PROBE_SPELL_CAST_CHARACTERISTIC,
                _PROBE_TYPED_SPELL_CAST_FACT_PREDICATE,
            }
        ),
        _match_public_event_binding_probe,
    ),
    (
        frozenset(
            {
                _PROBE_SOURCE_COMBAT_GROWTH_TRIGGER,
                _PROBE_OPTIONAL_EFFECT,
                _PROBE_OPTIONAL_MANA_PAYMENT,
                _PROBE_FIXED_SOURCE_PRONOUN_DAMAGE_TRIGGER,
            }
        ),
        _match_trigger_effect_probe,
    ),
)

_PROBE_MATCHERS: dict[str, _ProbeCategoryMatcher] = {
    probe_id: matcher
    for probe_ids, matcher in _PROBE_MATCHER_GROUPS
    for probe_id in probe_ids
}


def _matches_probe(
    probe_id: str,
    source: str,
    *,
    card_record: Any | None = None,
    ability: Mapping[str, Any] | None = None,
) -> bool:
    matcher = _PROBE_MATCHERS.get(probe_id)
    if matcher is None:
        raise WorkSelectionCohortMeasurementError(
            f"Unknown cohort measurement probe: {probe_id}"
        )
    return matcher(
        probe_id,
        source,
        card_record=card_record,
        ability=ability,
    )

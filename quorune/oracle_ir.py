from __future__ import annotations
from .compiler.entry_x_results import entry_x_typed_event_compiler
from .compiler.linked_exile_return_templates import linked_face_ability_compilers
from .source_entry_cast_information import source_entry_cast_runtime_coverage

import hashlib
import json
import re
from functools import partial
from typing import Any, Iterable, Mapping, Sequence

from .attachment_references import AttachmentReferenceKind
from .aura import keyword_target_schema
from .carddb import CardDatabase, CardRecord
from .compiler.declared_effect_amounts import cast_x_half_life_draw_trigger_compiler, declared_spell_effect_compiler
from .compiler.card_face_finalization import finalize_card_faces
from .compiler.face_type_context import PERMANENT_CARD_TYPES as _PERMANENT_CARD_TYPES, face_type_context as _face_type_context
from .compiler.regex_working_set import source_reference_cache_scope
from .cast_timing import (
    CAST_PERMISSION_ACTIVE_ZONE,
    CAST_PERMISSION_EVENT,
    PRINTED_FLASH_MECHANIC,
)
from .characteristic_evaluation import type_parts
from .compiler.corpus_reporting import (
    execute_oracle_operation,
    explain_oracle_ir,
    oracle_corpus_coverage,
)
from .compiler.fixed_public_characteristic_sets import (
    fixed_public_characteristic_set_effect_template,
)
from .compiler.fixed_attachment_keyword_nodes import fixed_attachment_keyword_node
from .compiler.temporary_player_rule_templates import delayed_spell_cast_template
from .compiler.saga_chapter_grants import (
    compile_early_material_nodes_with_saga_grants as _early_material_nodes,
)
from .compiler.effect_template_composition import (
    reviewed_contextual_effect_template,
)
from .compiler.activated_mana_nodes import (
    activated_oracle_node,
)
from .compiler.ability_keyword_fragments import (
    lower_ability_keyword_fragments,
)
from .compiler.closed_static_nodes import closed_static_card_node
from .compiler.replacement_residual_nodes import unowned_replacement_node
from .compiler.public_alternative_cost_nodes import (
    reject_cast_cost_composition,
)
from .compiler.dependency_gate import (
    dependency_gate as _dependency_gate,
    keyword_dependency_gate,
)
from .compiler.draw_templates import (
    draw_reveal_or_trigger_nodes,
    fixed_captured_draw_cast_effect_template, fixed_draw_effect_template, trigger_ability_word_material_line,
)
from .compiler.delayed_draw_templates import (
    fixed_next_turn_upkeep_draw_effect_template,
)
from .compiler.source_self_effect_templates import (
    source_self_contextual_effect_template,
)
from .compiler.fixed_controller_effect_sequences import (
    fixed_controller_effect_sequence_template,
)
from .compiler.controlled_spell_counter_nodes import (
    fixed_typed_or_controlled_spell_counter_trigger_node,
)
from .compiler.fixed_keyword_entry_nodes import fixed_keyword_entry_nodes
from .compiler.keyword_event_effect_nodes import (
    source_scaled_keyword_event_mechanics,
    fixed_keyword_event_effect_node,
    fixed_keyword_event_effect_mechanics,
)
from .compiler.fixed_library_selection_templates import (
    fixed_library_selection_effect_template,
)
from .compiler.hand_entry_templates import (
    fixed_private_hand_entry_effect_template,
)
from .compiler.hand_inspection_templates import (
    fixed_hand_inspection_effect_template,
)
from .compiler.temporary_target_interactions import (
    restrict_temporary_interaction_context,
)
from .compiler.explore_templates import single_explore_effect_template
from .compiler.keyword_templates import exact_keyword_material, keyword_mechanics
from .compiler.fractional_player_templates import fixed_player_result_template
from .compiler.library_search_templates import (
    fixed_library_search_effect_template,
)
from .compiler import spell_lifecycle_contexts as spell_lifecycle_context_owner
from .compiler import station_context_nodes as station_context_owner
from .compiler.bargain_nodes import printed_bargain_spec
from .compiler.leveler_context_nodes import (
    leveler_compilation_rows as _leveler_compilation_rows,
    leveler_face_ir as _leveler_face_ir,
    leveler_source_context as _leveler_source_context,
)
from .compiler import class_context_nodes as _class_context
from .compiler.mill_templates import fixed_mill_effect_template
from .compiler.impulse_access_templates import (
    fixed_impulse_access_effect_template,
)
from .compiler.independent_target_rows import prepare_target_clause_context, mark_independent_target_nodes
from .compiler.modal_templates import (
    fixed_choose_one_modal_spell_template,
    fixed_nonrepeating_modal_template,
)
from .compiler.monarch_templates import fixed_monarch_effect_template
from .compiler.venture_templates import fixed_initiative_effect_template, fixed_venture_effect_template
from .compiler.ring_templates import fixed_ring_temptation_template
from .compiler.keyword_nodes import (
    bloodthirst_keyword_node,
    closed_special_keyword_node,
    death_return_keyword_node,
    dredge_keyword_node,
    evolve_keyword_node,
    fabricate_keyword_node,
    keyword_node_plans,
    modular_keyword_nodes,
    prowess_keyword_node,
    read_ahead_keyword_node, ordinary_saga_chapter_nodes,
    riot_keyword_node,
    sunburst_keyword_node,
    unleash_keyword_nodes,
)
from .compiler.multi_keyword_nodes import multi_keyword_nodes
from .compiler.ir_model import (
    append_residual as _residual,
    OracleCardIR,
    OracleFaceIR,
    OracleNode,
    OracleResidual,
    SourceSpan,
)
from .compiler.prevention_templates import (
    fixed_prevention_effect_template,
    prevention_trigger_effect_template,
)
from .compiler.regeneration_templates import (
    fixed_regeneration_effect_template,
)
from .compiler.resolution_effect_templates import (
    typed_resolution_effect_template,
)
from .compiler.optional_effect_templates import fixed_optional_effect_template
from .compiler.optional_payment_templates import (
    reviewed_fixed_optional_mana_payment_trigger_template,
)
from .compiler.oracle_source_text import (
    source_lines as _source_lines,
    without_parenthetical_reminder as _without_parenthetical_reminder,
)
from .compiler.scry_templates import fixed_scry_effect_template
from .compiler.self_return_templates import fixed_self_return_effect_template
from .compiler.surveil_templates import fixed_surveil_effect_template
from .compiler.static_runtime_nodes import (
    runtime_handler_node,
)
from .compiler.spell_history_transform_nodes import (
    previous_turn_transform_trigger_node,
)
from .compiler.tap_state_templates import targeted_tap_state_effect_template
from .compiler.token_templates import fixed_token_creation_effect_template
from .fixed_keyword_entry_counters import FIXED_KEYWORD_ENTRY_MECHANICS
from .rules.capabilities import CapabilityRegistry
from .rules.source_references import (
    GrantedSourceReference,
    SourceReferenceSpec,
    bind_granted_ability_source_reference,
    substitute_gained_ability_self_name,
)
from .riot import RIOT_MECHANIC
from .read_ahead import READ_AHEAD_MECHANIC_ID, saga_chapter_numbers
from .semantics import SemanticProgram, SemanticRegistry
from .unleash import UNLEASH_MECHANIC
from .util import stable_json


ORACLE_IR_SCHEMA_VERSION = 1
ORACLE_COMPILER_VERSION = "oracle-ir-v1270"
ORACLE_OPERATIONS = {"parse", "explain", "residuals", "coverage"}
_TRIGGER_PREFIX = re.compile(
    r"^(when|whenever|at the beginning of|at end of combat)\b",
    re.IGNORECASE,
)
_ABILITY_WORD = re.compile(
    r"^(?P<word>[A-Za-z][A-Za-z ']+)\s+[—-]\s+(?P<body>.+)$"
)


def _read_ahead_face_context(
    type_line: str,
    material_rows: Sequence[tuple[str, str, SourceSpan]],
) -> tuple[tuple[str, ...], tuple[int, ...]]:
    _types, subtypes, _supertypes = type_parts(type_line)
    return tuple(sorted(subtypes)), saga_chapter_numbers(
        material_line for _line, material_line, _span in material_rows
    )


def _effect_template(
    text: str,
    *,
    card_name: str,
    source_is_permanent: bool | None = None, source_card_types: Sequence[str] = (), source_attachment_relation: AttachmentReferenceKind | None = None,
) -> tuple[
    str | None,
    tuple[Mapping[str, Any], ...],
    Mapping[str, Any] | None,
    tuple[str, ...],
]:
    """Compile only whole, reviewed Oracle sentence templates."""

    normalized = text.strip()
    variant = (fixed_monarch_effect_template(normalized) or fixed_venture_effect_template(normalized)
               or fixed_initiative_effect_template(normalized))
    if variant is not None:
        return variant.compiled()
    ring = fixed_ring_temptation_template(normalized)
    if ring is not None:
        return ring.compiled()
    delayed_draw = fixed_next_turn_upkeep_draw_effect_template(normalized)
    if delayed_draw is not None:
        return delayed_draw.compiled()
    draw_template = fixed_captured_draw_cast_effect_template(normalized) or fixed_draw_effect_template(normalized)
    if draw_template is not None:
        return draw_template
    player_result = fixed_player_result_template(normalized,source_name=card_name)
    if player_result is not None:
        return player_result.compiled()
    mill_template = fixed_mill_effect_template(normalized)
    if mill_template is not None:
        return mill_template.compiled()
    impulse_access = fixed_impulse_access_effect_template(normalized)
    if impulse_access is not None:
        return impulse_access.compiled()
    library_selection = fixed_library_selection_effect_template(normalized)
    if library_selection is not None:
        return library_selection.compiled()
    hand_inspection = fixed_hand_inspection_effect_template(normalized)
    if hand_inspection is not None:
        return hand_inspection.compiled()
    hand_entry = fixed_private_hand_entry_effect_template(normalized)
    if hand_entry is not None:
        return hand_entry.compiled()
    library_search = fixed_library_search_effect_template(normalized)
    if library_search is not None:
        return library_search.compiled()
    sequence = fixed_controller_effect_sequence_template(normalized)
    if sequence is not None:
        return sequence.compiled()
    regeneration = fixed_regeneration_effect_template(
        normalized,
        card_name=card_name,
        source_is_permanent=source_is_permanent,
        source_attachment_relation=source_attachment_relation,
    )
    if regeneration is not None:
        return regeneration.compiled()
    from .rules.query_temporary_keywords import query_temporary_keyword_template

    query_keyword = query_temporary_keyword_template(normalized)
    if query_keyword is not None:
        return query_keyword
    from .rules.query_counter_placement import query_counter_placement_template

    query_counter = query_counter_placement_template(normalized)
    if query_counter is not None:
        return query_counter
    self_return = fixed_self_return_effect_template(normalized)
    if self_return is not None:
        return self_return.compiled()
    typed = typed_resolution_effect_template(
        normalized,
        card_name=card_name,
        source_is_permanent=source_is_permanent,
        source_card_types=source_card_types,
        source_attachment_relation=source_attachment_relation,
    )
    if typed is not None:
        return typed
    tap_state = targeted_tap_state_effect_template(normalized, source_is_permanent=source_is_permanent, source_card_types=source_card_types, source_attachment_relation=source_attachment_relation)
    if tap_state is not None:
        return tap_state.compiled()
    explore = single_explore_effect_template(normalized)
    if explore is not None:
        return explore.compiled()
    match = re.fullmatch(
        r"goad target creature"
        r"(?P<relation> an opponent controls| you don't control)?\.?",
        normalized,
        re.IGNORECASE,
    )
    if match:
        opponent = bool(match.group("relation"))
        schema: dict[str, Any] = {
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": ["creature"],
            "count": 1,
        }
        if opponent:
            schema["controller_relation"] = "opponent"
        return (
            (
                "goad-target-opponent-creature-v1"
                if opponent
                else "goad-target-creature-v1"
            ),
            ({"op": "goad", "card": "$target.0"},),
            schema,
            ("goad", "cr-115-targets"),
        )
    match = re.fullmatch(
        r"this (?P<kind>artifact|creature|enchantment|permanent) gets "
        r"(?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) until end of turn\.?",
        normalized,
        re.IGNORECASE,
    )
    if match:
        from .compiler.fixed_target_effect_sequences import FixedSourceCharacteristicsTemplate
        return FixedSourceCharacteristicsTemplate(source_kind=match.group('kind').casefold(),
            power=int(match.group('power')), toughness=int(match.group('toughness'))).compiled()
    match = re.fullmatch(
        r"this (?P<kind>artifact|creature|enchantment|permanent) gains "
        r"(?P<keyword>deathtouch|double strike|first strike|flying|haste|"
        r"hexproof|indestructible|lifelink|menace|reach|trample|vigilance) "
        r"until end of turn\.?",
        normalized,
        re.IGNORECASE,
    )
    if match:
        keyword = match.group("keyword").casefold()
        return (
            f"grant-self-{keyword.replace(' ', '-')}-eot-v1",
            (
                {
                    "op": "grant_keyword_until_end_of_turn",
                    "card": "$source",
                    "keyword": keyword.title(),
                },
            ),
            None,
            ("cr-611-continuous-effects", keyword),
        )
    token_creation = fixed_token_creation_effect_template(normalized)
    if token_creation is not None:
        return token_creation.compiled()
    scry_template = fixed_scry_effect_template(normalized)
    if scry_template is not None:
        return scry_template.compiled()
    surveil_template = fixed_surveil_effect_template(normalized)
    if surveil_template is not None:
        return surveil_template.compiled()
    return None, (), None, ()


def _reviewed_atomic_effect_template(
    text: str,
    *,
    card_name: str,
    source_is_permanent: bool | None = None,
    source_card_types: Sequence[str] = (),
    source_attachment_relation: AttachmentReferenceKind | None = None,
) -> tuple[
    str | None,
    tuple[Mapping[str, Any], ...],
    Mapping[str, Any] | None,
    tuple[str, ...],
]:
    temporary_modifier = fixed_public_characteristic_set_effect_template(
        text.strip()
    )
    if temporary_modifier is not None:
        return temporary_modifier
    prevention = fixed_prevention_effect_template(
        text.strip(),
        card_name=card_name,
        source_attachment_relation=source_attachment_relation,
    )
    from .compiler.commander_learn_templates import commander_learn_effect_template
    compiled = prevention or commander_learn_effect_template(text) or _effect_template(
        text,
        card_name=card_name,
        source_is_permanent=source_is_permanent,
        source_card_types=source_card_types,
        source_attachment_relation=source_attachment_relation,
    )
    if compiled[0] is not None:
        return compiled
    optional = fixed_optional_effect_template(
        text,
        compile_effect=partial(
            _effect_template,
            card_name=card_name,
            source_is_permanent=source_is_permanent,
            source_card_types=source_card_types,
            source_attachment_relation=source_attachment_relation,
        ),
    )
    return optional.compiled() if optional is not None else compiled


_reviewed_effect_template = partial(
    reviewed_contextual_effect_template,
    compile_atomic=_reviewed_atomic_effect_template, compile_fixed=_effect_template,
)


def _contextual_effect_templates(
    source_is_permanent: bool | None,
    source_card_types: Sequence[str],
    source_attachment_relation: AttachmentReferenceKind | None,
    *,
    record: CardRecord | None = None,
    face_name: str | None = None,
) -> tuple[Any, Any]:
    from .compiler.preparation_nodes import preparation_effect_template, preparation_spell

    context = {
        "source_is_permanent": source_is_permanent,
        "source_card_types": source_card_types,
        "source_attachment_relation": source_attachment_relation,
    }
    fixed = _effect_template
    reviewed = _reviewed_effect_template
    if record is not None and (inset := preparation_spell(record, face_name)) is not None:
        fixed = partial(preparation_effect_template, spell=inset, compile_effect=_effect_template)
        atomic = partial(preparation_effect_template, spell=inset, compile_effect=_reviewed_atomic_effect_template)
        reviewed = partial(reviewed_contextual_effect_template, compile_atomic=atomic, compile_fixed=fixed)
    contextual_effect = partial(reviewed, **context)
    contextual_trigger_effect = partial(
        reviewed_fixed_optional_mana_payment_trigger_template,
        compile_trigger_effect=contextual_effect,
        compile_effect=partial(fixed, **context),
    )
    return contextual_effect, contextual_trigger_effect


def _ordinary_keyword_node(
    *,
    node_id: str,
    line: str,
    span: SourceSpan,
    mechanics: tuple[str, ...],
    gate: Any,
    handlers: tuple[Mapping[str, Any], ...],
    target_schema: Mapping[str, Any] | None,
    residual_ids: tuple[str, ...],
) -> OracleNode:
    """Materialize the common closed printed-keyword node shape."""

    flash = mechanics == (PRINTED_FLASH_MECHANIC,)
    closure = gate.closure
    return OracleNode(
        node_id=node_id,
        kind="keyword_ability",
        text=line,
        span=span,
        active_zone=CAST_PERMISSION_ACTIVE_ZONE if flash else "battlefield",
        event=CAST_PERMISSION_EVENT if flash else "continuous",
        lowerable=True,
        exact=not residual_ids,
        template_id=(
            "printed-flash-cast-permission-v1"
            if flash
            else "printed-keyword-list-v1"
        ),
        handlers=handlers,
        target_schema=target_schema,
        mechanics=mechanics,
        residual_ids=residual_ids,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure is not None else (),
        capability_profile=closure.profile if closure is not None else None,
        capability_fingerprint=(closure.fingerprint if closure is not None else None),
    )


def _keyword_node_for_mechanics(
    *,
    record: CardRecord,
    face_id: str,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    mechanics: tuple[str, ...],
    printed_power: str | None,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
) -> OracleNode:
    attachment_keyword = fixed_attachment_keyword_node(
        node_id=node_id,
        line=line,
        material_line=material_line,
        span=span,
        mechanics=mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
    if attachment_keyword is not None:
        return attachment_keyword
    closed_special = closed_special_keyword_node(
        record=record, face_id=face_id,
        node_id=node_id, line=line, material_line=material_line,
        span=span,
        mechanics=mechanics,
        printed_power=printed_power,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
    if closed_special is not None:
        return closed_special
    gate = keyword_dependency_gate(
        material_line=material_line,
        mechanics=mechanics,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        source_name=record.name,
    )
    enchant_target_schema = keyword_target_schema(material_line, mechanics)
    fragment_lowering = lower_ability_keyword_fragments(
        material_line,
        mechanics,
        source_name=record.name,
    )
    residual_id_values: list[str] = []
    if gate.blockers:
        residual_id_values.append(
            _residual(
                residuals,
                kind="dependency_contract",
                text=line,
                span=span,
                reason="recognized keyword lacks a trusted mechanic contract",
                blockers=gate.blockers,
            )
        )
    if fragment_lowering.residual_kind is not None:
        residual_id_values.append(
            _residual(
                residuals,
                kind=fragment_lowering.residual_kind,
                text=line,
                span=span,
                reason=str(fragment_lowering.residual_reason),
                blockers=fragment_lowering.residual_blockers,
            )
        )
    residual_ids = tuple(residual_id_values)
    if bloodthirst := bloodthirst_keyword_node(
        node_id=node_id, line=line, material_line=material_line,
        span=span, mechanics=mechanics, gate=gate,
        residual_ids=residual_ids,
    ):
        return bloodthirst
    if fabricate := fabricate_keyword_node(
        node_id=node_id,
        line=line,
        material_line=material_line,
        span=span,
        mechanics=mechanics,
        gate=gate,
        residual_ids=residual_ids,
    ):
        return fabricate
    if evolve := evolve_keyword_node(
        node_id=node_id,
        line=line,
        material_line=material_line,
        span=span,
        mechanics=mechanics,
        gate=gate,
        residual_ids=residual_ids,
    ):
        return evolve
    if prowess := prowess_keyword_node(
        node_id=node_id,
        line=line,
        material_line=material_line,
        span=span,
        mechanics=mechanics,
        gate=gate,
        residual_ids=residual_ids,
        handlers=fragment_lowering.handlers,
    ):
        return prowess
    if death_return := death_return_keyword_node(
        node_id=node_id,
        line=line,
        material_line=material_line,
        span=span,
        mechanics=mechanics,
        gate=gate,
        residual_ids=residual_ids,
    ):
        return death_return
    if dredge := dredge_keyword_node(
        node_id=node_id,
        line=line,
        material_line=material_line,
        span=span,
        mechanics=mechanics,
        gate=gate,
        residual_ids=residual_ids,
    ):
        return dredge
    return _ordinary_keyword_node(
        node_id=node_id,
        line=line,
        span=span,
        mechanics=mechanics,
        gate=gate,
        handlers=fragment_lowering.handlers,
        target_schema=enchant_target_schema,
        residual_ids=residual_ids,
    )


def _keyword_nodes(
    *,
    record: CardRecord,
    face_id: str,
    node_id: str,
    line: str, material_line: str, card_name: str, effect_template: Any,
    span: SourceSpan,
    keywords: Sequence[str],
    printed_card_types: tuple[str, ...],
    printed_subtypes: tuple[str, ...],
    saga_chapters: tuple[int, ...],
    printed_power: str | None,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
) -> tuple[OracleNode, ...]:
    if line.startswith("Each enchantment card in your hand has miracle."):
        from .compiler.miracle_nodes import granted_miracle_nodes
        grant = granted_miracle_nodes(**locals())
        if grant is not None:
            return grant
    from .compiler.entry_keyword_nodes import compound_entry_keyword_nodes
    entry_keyword=compound_entry_keyword_nodes(record=record,node_id=node_id,line=line,material_line=material_line,span=span,printed_card_types=printed_card_types,
        capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals)
    if entry_keyword is not None:return entry_keyword
    chapter_nodes = ordinary_saga_chapter_nodes(node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name, printed_subtypes=printed_subtypes, declared_chapters=saga_chapters, trusted_mechanics=trusted_mechanics, capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals, effect_template=effect_template)
    if chapter_nodes is not None: return chapter_nodes
    from .compiler.gift_card_spells import compile_permanent_gift_etb_trigger_node
    permanent_gift = compile_permanent_gift_etb_trigger_node(
        node_id=node_id, record=record, keyword_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals,
    )
    if permanent_gift is not None:
        return (permanent_gift,)

    material_line = exact_keyword_material(material_line, keywords)
    mechanics = keyword_mechanics(material_line, keywords) or fixed_keyword_event_effect_mechanics(material_line, keywords) or source_scaled_keyword_event_mechanics(material_line, card_name)
    if mechanics is None:
        return ()
    if 'ravenous' in mechanics:
        from .compiler.ravenous_nodes import unsupported_ravenous_node
        return (unsupported_ravenous_node(node_id=node_id,line=line,span=span,mechanics=mechanics,residuals=residuals),)

    multi_nodes = multi_keyword_nodes(**locals(), compile_single_keyword=_keyword_node_for_mechanics)
    if multi_nodes is not None: return multi_nodes
    if mechanics in {("time travel",), ("madness",), ("miracle",), ("partner with",), ("learn",)}: return ()

    keyword_event_effect = fixed_keyword_event_effect_node(node_id=node_id, line=line, material_line=material_line, span=span, mechanics=mechanics, capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
    if keyword_event_effect is not None: return (keyword_event_effect,)

    plans = keyword_node_plans(
        node_id=node_id,
        line=line,
        material_line=material_line,
        span=span,
        mechanics=mechanics,
    )
    nodes: list[OracleNode] = []
    for plan in plans:
        node_fields = dict(
            node_id=plan.node_id,
            line=plan.line,
            material_line=plan.material_line,
            span=plan.span,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
        )
        if (
            len(plan.mechanics) == 1
            and plan.mechanics[0] in FIXED_KEYWORD_ENTRY_MECHANICS
        ):
            nodes.extend(
                fixed_keyword_entry_nodes(
                    **node_fields,
                    mechanics=plan.mechanics,
                )
            )
            continue
        if plan.mechanics == ("sunburst",):
            node = sunburst_keyword_node(
                **node_fields,
                mechanics=plan.mechanics,
                printed_card_types=printed_card_types,
            )
            if node is not None:
                nodes.append(node)
            continue
        if plan.mechanics == (RIOT_MECHANIC,):
            nodes.append(
                riot_keyword_node(
                    **node_fields,
                )
            )
            continue
        if plan.mechanics == (READ_AHEAD_MECHANIC_ID,):
            nodes.append(
                read_ahead_keyword_node(
                    **node_fields,
                    printed_subtypes=printed_subtypes,
                    chapter_numbers=saga_chapters,
                )
            )
            continue
        if plan.mechanics == (UNLEASH_MECHANIC,):
            nodes.extend(
                unleash_keyword_nodes(
                    **node_fields,
                )
            )
            continue
        if plan.mechanics == ("modular",):
            nodes.extend(
                modular_keyword_nodes(
                    **node_fields,
                    mechanics=plan.mechanics,
                    trusted_mechanics=trusted_mechanics,
                )
            )
            continue
        nodes.append(
            _keyword_node_for_mechanics(
                record=record, face_id=face_id,
                **node_fields,
                mechanics=plan.mechanics,
                printed_power=printed_power,
                trusted_mechanics=trusted_mechanics,
            )
        )
    return tuple(nodes)


_SOURCE_SELF_ZONE_TRIGGER = re.compile(
    r"(?:when|whenever) (?P<subject>(?s:.*?)) (?P<event>enters|enter|dies|die|leaves the battlefield)(?P<turn> during your turn)?, (?P<body>.+)",
    re.IGNORECASE,
)
_SOURCE_SELF_ZONE_SUBJECTS = frozenset({
    "this artifact", "this aura", "this card", "this creature",
    "this enchantment", "this equipment", "this land", "this permanent",
    "this class", "this siege", "this vehicle",
})


def _source_self_zone_trigger_match(
    material_line: str,
    *,
    card_name: str,
) -> re.Match[str] | None:
    """Bind one mandatory source-self public zone-change trigger."""

    match = _SOURCE_SELF_ZONE_TRIGGER.fullmatch(material_line)
    if match is None:
        return None
    subject = match.group("subject")
    if match.group("event").casefold() in {"enter", "die"} and subject.casefold().startswith("this "):
        return None
    if subject.casefold() in _SOURCE_SELF_ZONE_SUBJECTS or SourceReferenceSpec(card_name).matches(subject):
        return match
    low_name = card_name.casefold()
    if "enters" not in low_name and "enter" not in low_name and "dies" not in low_name and "die" not in low_name and "leaves the battlefield" not in low_name:
        return None
    source_name = SourceReferenceSpec(card_name).regex_pattern
    match = re.fullmatch(
        rf"(?:when|whenever) "
        rf"(?P<subject>this (?:artifact|aura|card|creature|"
        rf"enchantment|equipment|land|permanent|class|siege|vehicle)|{source_name}) "
        rf"(?P<event>enters|enter|dies|die|leaves the battlefield)(?P<turn> during your turn)?, "
        rf"(?P<body>.+)",
        material_line,
        re.IGNORECASE,
    )
    if (
        match is not None
        and match.group("event").casefold() in {"enter", "die"}
        and match.group("subject").casefold().startswith("this ")
    ):
        return None
    return match


def _trigger_node(
    *,
    node_id: str,
    line: str, material_line: str | None = None,
    span: SourceSpan,
    card_name: str,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    effect_template: Any = _reviewed_effect_template,
) -> OracleNode | None:
    """Compile one closed ordinary or CR 615.13 triggered ability."""

    material_line = trigger_ability_word_material_line(material_line or _without_parenthetical_reminder(line))
    if not _TRIGGER_PREFIX.match(material_line):
        return None
    trigger = _source_self_zone_trigger_match(
        material_line,
        card_name=card_name,
    )
    prevention_trigger = prevention_trigger_effect_template(
        material_line,
        card_name=card_name,
    )
    template = None
    effects: tuple[Mapping[str, Any], ...] = ()
    target_schema = None
    mechanics: tuple[str, ...] = ()
    event_condition: Mapping[str, Any] | None = None
    event = "unresolved"
    recognized = False
    if prevention_trigger is not None:
        (
            template,
            effects,
            target_schema,
            mechanics,
            event_condition,
        ) = prevention_trigger
        event = "damage.prevented"
        recognized = True
    elif trigger:
        event_phrase = trigger.group("event").casefold()
        event_phrase = {"enter": "enters", "die": "dies"}.get(event_phrase, event_phrase)
        from .compiler.source_self_effect_templates import (
            compile_source_self_zone_effect, normalized_source_self_zone_event,
        )
        template,effects,target_schema,mechanics,event_condition=compile_source_self_zone_effect(
            trigger.group('body'),card_name=card_name,event_phrase=event_phrase,effect_template=effect_template)
        event = normalized_source_self_zone_event(event_phrase, template)
        if trigger.group("turn") is not None:
            if event_phrase != "dies" or event_condition is not None or event != "creature.dies.self":
                template = None
            else:
                event_condition = {"field": "source_controller_is_active_player", "op": "eq", "value": True}
        recognized = template is not None
    diagnostic_binding = None
    if not recognized:
        from .compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
        diagnostic_binding = fixed_counter_trigger_binding(material_line, card_name=card_name)
        if diagnostic_binding is not None:
            event = diagnostic_binding.event.value
            event_condition = diagnostic_binding.event_condition
    diagnostic_body = trigger.group("body") if trigger is not None else diagnostic_binding.body if diagnostic_binding is not None else ""
    trigger_event_known = trigger is not None and (trigger.group("turn") is None or recognized)
    event_known = (recognized or trigger_event_known or diagnostic_binding is not None) and not re.match(r"or\b", diagnostic_body, re.IGNORECASE)
    dependencies = (
        "cr-603-handling-triggered-abilities",
        *(
            ("trigger-event-normalized-zone-change",)
            if trigger is not None
            else ()
        ),
        *mechanics,
    )
    gate = _dependency_gate(
        mechanics=dependencies,
        effects=effects,
        target_schema=target_schema,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    if recognized and template is not None:
        residual_ids = (
            (
                _residual(
                    residuals,
                    kind="dependency_contract",
                    text=line,
                    span=span,
                    reason=(
                        "lowerable trigger depends on untrusted mechanic contracts"
                    ),
                    blockers=gate.blockers,
                ),
            )
            if gate.blockers
            else ()
        )
    else:
        residual_ids = (
            _residual(
                residuals,
                kind="trigger_effect" if event_known else "trigger",
                text=line,
                span=span,
                reason=(
                    "trigger effect has no exact generic template"
                    if event_known
                    else "trigger condition/event binding is not exact"
                ),
                blockers=() if event_known else (
                    "normalized event binding",
                    "intervening-if and reflexive-trigger grammar",
                ),
            ),
        )
    closure = gate.closure
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone=diagnostic_binding.active_zone if diagnostic_binding is not None else "battlefield",
        event=event,
        lowerable=recognized and template is not None,
        exact=recognized and template is not None and not gate.blockers,
        template_id=template,
        effects=effects,
        target_schema=target_schema,
        event_condition=event_condition,
        runtime_coverage=(*source_entry_cast_runtime_coverage(event_condition),
            *(("current_ability_fragment_required",)
              if template == "source-entry-greater-power-exile-color-protection-v1" else ())),
        mechanics=dependencies,
        residual_ids=residual_ids,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure is not None else (),
        capability_profile=closure.profile if closure is not None else None,
        capability_fingerprint=(
            closure.fingerprint if closure is not None else None
        ),
    )


def _first_colon_inside_card_name(line: str, card_name: str) -> bool:
    """Return True when the line's first ':' lies inside a literal reference to card_name."""
    if not card_name or ":" not in card_name or ":" not in line:
        return False
    first_colon = line.find(":")
    for match in re.finditer(re.escape(card_name), line, flags=re.IGNORECASE):
        if match.start() <= first_colon < match.end():
            return True
        if match.start() > first_colon:
            break
    return False


def _activated_or_fixed_event_trigger_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    card_name: str,
    type_line: str,
    keywords: Sequence[str],
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    effect_template: Any,
    trigger_effect_template: Any | None = None,
    activation_parse_line: str | None = None,
    bargain_spec: Any = None,
    room_door_face: str | None = None,
) -> OracleNode | None:
    from .compiler.typed_observer_nodes import specific_observer_node

    if observer := specific_observer_node(
        node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    ):
        return observer
    from .compiler.trigger_limit_nodes import limited_trigger_node
    from .compiler.state_trigger_nodes import public_state_trigger_node
    state_trigger=public_state_trigger_node(node_id=node_id,line=line,material_line=material_line,span=span,
        card_name=card_name,type_line=type_line,capability_registry=capability_registry,
        capability_profile=capability_profile,residuals=residuals)
    if state_trigger is not None:return state_trigger
    limited = limited_trigger_node(line=line, material_line=material_line, compile_inner=_activated_or_fixed_event_trigger_node,
        arguments=dict(node_id=node_id, span=span, card_name=card_name, type_line=type_line, keywords=keywords,
            trusted_mechanics=trusted_mechanics, capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals, effect_template=effect_template, trigger_effect_template=trigger_effect_template, bargain_spec=bargain_spec))
    if limited is not None:
        return limited
    activation_candidate = line if activation_parse_line is None else activation_parse_line
    activated = (
        None
        if _first_colon_inside_card_name(activation_candidate, card_name)
        else activated_oracle_node(
            node_id=node_id, line=line, span=span,
            parse_line=activation_parse_line,
            card_name=card_name, type_line=type_line,
            keywords=keywords, trusted_mechanics=trusted_mechanics,
            capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals,
            effect_template=effect_template,
        )
    )
    if activated is not None:
        return activated
    from .compiler.bargain_nodes import bargain_entry_trigger_node
    bargain_entry = bargain_entry_trigger_node(bargain_spec=bargain_spec, node_id=node_id, line=line, material_line=material_line,
        span=span, card_name=card_name, effect_template=trigger_effect_template or effect_template, trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
    if bargain_entry is not None:return bargain_entry
    from .compiler.tribute_nodes import tribute_unpaid_entry_node
    tribute_entry=tribute_unpaid_entry_node(node_id=node_id,line=line,material_line=material_line,span=span,
        card_name=card_name,effect_template=trigger_effect_template or effect_template,trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals)
    if tribute_entry is not None:return tribute_entry
    from .compiler.kicked_entry_trigger_nodes import fixed_source_entry_or_step_trigger_node
    source_entry = fixed_source_entry_or_step_trigger_node(
        node_id=node_id, line=line, material_line=material_line, span=span,
        card_name=card_name, effect_template=trigger_effect_template or effect_template,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    )
    if source_entry is not None:
        return source_entry
    history_transform = previous_turn_transform_trigger_node(
        node_id=node_id,
        line=line,
        material_line=material_line,
        span=span,
        card_name=card_name,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
    if history_transform is not None:
        return history_transform
    from .compiler.triggered_mana_nodes import fixed_triggered_mana_node
    triggered_mana = fixed_triggered_mana_node(
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if triggered_mana is not None:
        return triggered_mana
    from .compiler.room_bindings import own_door_binding
    return fixed_typed_or_controlled_spell_counter_trigger_node(
        node_id=node_id, line=line, material_line=trigger_ability_word_material_line(material_line), span=span,
        card_name=card_name, trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        effect_template=trigger_effect_template or effect_template,
        binding=own_door_binding(material_line, room_door_face),
    )


def _typed_whole_spell_face(
    record: CardRecord,
    *,
    face_id: str,
    face_name: str,
    type_line: str,
    keywords: Sequence[str],
    oracle_text: str,
    material_rows: Sequence[tuple[str, str, SourceSpan]],
    effect_template: Any,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
) -> OracleFaceIR | None:
    from .compiler.die_damage_table import compile_die_damage_table_face

    damage_table = compile_die_damage_table_face(
        face_id=face_id, face_name=face_name or record.name, oracle_text=oracle_text, material_rows=material_rows,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    if damage_table is not None:
        return damage_table
    from .compiler.laezels_acrobatics import compile_laezels_acrobatics_face

    acrobatics = compile_laezels_acrobatics_face(
        face_id=face_id, face_name=face_name or record.name, oracle_text=oracle_text, material_rows=material_rows,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if acrobatics is not None:
        return acrobatics
    from .compiler.slaughter_the_strong import compile_slaughter_the_strong_face
    from .compiler.command_the_dreadhorde import compile_command_the_dreadhorde_face
    from .compiler.hostile_negotiations import compile_hostile_negotiations_face
    from .compiler.chefs_kiss import compile_chefs_kiss_face
    from .compiler.murmurs_from_beyond import compile_murmurs_from_beyond_face
    from .compiler.zoyowas_justice import compile_zoyowas_justice_face
    from .compiler.plunge_into_darkness import compile_plunge_into_darkness_face

    for _compile_w12 in (
        compile_slaughter_the_strong_face,
        compile_command_the_dreadhorde_face,
        compile_hostile_negotiations_face,
        compile_chefs_kiss_face,
        compile_murmurs_from_beyond_face,
        compile_zoyowas_justice_face,
        compile_plunge_into_darkness_face,
    ):
        _w12_face = _compile_w12(
            face_id=face_id, face_name=face_name or record.name, oracle_text=oracle_text, material_rows=material_rows,
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        )
        if _w12_face is not None:
            return _w12_face
    from .compiler.die_table_spell_faces import compile_die_table_spell_face
    if die_table := compile_die_table_spell_face(
        face_id=face_id, face_name=face_name, oracle_text=oracle_text, material_rows=material_rows,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    ):
        return die_table
    from .compiler.contextual_spell_faces import compile_contextual_spell_face
    contextual = compile_contextual_spell_face(record=record,face_id=face_id,face_name=face_name,oracle_text=oracle_text,
        material_rows=material_rows,effect_template=effect_template,trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals)
    if contextual is not None:
        return contextual
    from .compiler.paired_spell_faces import compile_fixed_text_variant_face
    alternative = compile_fixed_text_variant_face(record=record, face_id=face_id, face_name=face_name,
        oracle_text=oracle_text, material_rows=material_rows, effect_template=effect_template,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals)
    if alternative is not None:
        return alternative
    from .compiler.additional_cost_payment_faces import compile_typed_additional_cost_face
    additional_cost_face = compile_typed_additional_cost_face(
        record=record, face_id=face_id, face_name=face_name, type_line=type_line,
        keywords=keywords, oracle_text=oracle_text, material_rows=material_rows,
        effect_template=effect_template, compile_inner=_activated_or_fixed_event_trigger_node,
        trigger_node=_trigger_node, grant_effect_templates=_contextual_effect_templates,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    )
    if additional_cost_face is not None:
        return additional_cost_face
    from .compiler.modal_spell_faces import compile_whole_modal_face
    return compile_whole_modal_face(record=record, face_id=face_id, face_name=face_name,
        type_line=type_line, keywords=keywords, oracle_text=oracle_text, material_rows=material_rows,
        effect_template=effect_template, trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals, compile_inner=_activated_or_fixed_event_trigger_node,
        trigger_node=_trigger_node, grant_effect_templates=_contextual_effect_templates,compile_keyword=_keyword_nodes)


def _prepare_face_source(record, face_id, type_line, oracle_text, *, check_bestow):
    """Prepare source rows and the per-face ability parser before node lowering."""
    from .compiler.bestow_nodes import face_has_fixed_bestow
    from .compiler.room_bindings import ROOM_REMINDER, printed_room_form, room_source_material

    rows, leveler_context = _leveler_source_context(
        record.layout, type_line, oracle_text, ordinary_saga="saga" in type_parts(type_line)[1],
    )
    compile_inner = _activated_or_fixed_event_trigger_node
    if printed_room_form(record) is not None:
        rows = tuple((line, room_source_material(material), span)
                     for line, material, span in rows if line != ROOM_REMINDER)
        compile_inner = partial(compile_inner, room_door_face=face_id)
    rows, station_context, cipher_context = spell_lifecycle_context_owner.contextual_source_rows(record, rows)
    from .compiler.cast_x_reveal_creatures import counted_reveal_trigger_compiler
    compile_inner = counted_reveal_trigger_compiler(record, compile_inner)
    compile_inner = entry_x_typed_event_compiler(record, cast_x_half_life_draw_trigger_compiler(record, compile_inner))
    bestow_grant_context = check_bestow and face_has_fixed_bestow(rows)
    class_context = _class_context.parse_class_context(layout=record.layout, type_line=type_line, material_rows=rows)
    return (rows, leveler_context, station_context, cipher_context, compile_inner,
            bestow_grant_context, class_context, _read_ahead_face_context(type_line, rows))


def _material_residual_node(
    *, node_id: str, line: str, span: SourceSpan, permanent: bool, residuals: list[OracleResidual],
) -> OracleNode:
    """Keep unmatched printed text and its reason in one source-spanned node."""
    if permanent:
        kind, active_zone, event = "static_ability", "battlefield", "continuous"
        reason = "static/continuous text has no exact typed contract"
        blockers = ("continuous-effect layers and dependencies",)
    else:
        kind, active_zone, event = "spell_ability", "stack", "resolve"
        reason = "spell effect has no exact generic template"
        blockers = ()
    residual_id = _residual(
        residuals, kind="static_ability" if permanent else "spell_effect",
        text=line, span=span, reason=reason, blockers=blockers,
    )
    return OracleNode(
        node_id=node_id, kind=kind, text=line, span=span, active_zone=active_zone, event=event,
        lowerable=False, exact=False, residual_ids=(residual_id,),
    )


def _single_face_spell_rows(record, material_rows):
    from .compiler.announced_mana_value_target import prepare_announced_target_spell_rows
    from .compiler.paid_alternative_cast_results import prepare_paid_opponent_draw_exile_rows

    from .rules.planar_vote import join_rows
    if record.type_line == "Sorcery":
        material_rows = join_rows(material_rows, record.mana_cost or "")
    material_rows = prepare_paid_opponent_draw_exile_rows(material_rows)
    material_rows = prepare_announced_target_spell_rows(material_rows, record.mana_cost)
    return material_rows


def _unresolved_multikicker_entry(record, type_line, row, node_id, residuals):
    line, material_line, span = row
    from .rules.multikicker_entry_return import TEXT as repeated_entry_text
    if material_line.strip() == repeated_entry_text:
        from .compiler.multikicker_nodes import _printed_cost
        if _printed_cost(record) is None or "enchantment" not in type_line.casefold():
            rid = _residual(residuals, kind="keyword_grammar", text=line, span=span,
                reason="Entry return needs one printed multikicker cost", blockers=("unlinked entry",))
            return OracleNode(node_id=node_id, kind="triggered_ability", text=line,
                span=span, active_zone="battlefield", event="unresolved",
                lowerable=False, exact=False, residual_ids=(rid,))
    return None


def _compile_face(
    record: CardRecord,
    *,
    face_id: str,
    face_name: str,
    type_line: str,
    oracle_text: str,
    keywords: Sequence[str],
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
) -> OracleFaceIR:
    nodes: list[OracleNode] = []
    residuals: list[OracleResidual] = []
    try:
        (card_types, permanent, spell, support_source_is_permanent,
         source_attachment_relation) = _face_type_context(type_line)
    except ValueError as exc:
        span = SourceSpan(start=0, end=len(type_line), line=1)
        residual_id = _residual(
            residuals,
            kind="unrecognized_type_line",
            text=type_line,
            span=span,
            reason=str(exc) or "printed type line is not recognized",
            blockers=("unrecognized_type_line",),
        )
        return OracleFaceIR(
            face_id=face_id,
            face_name=face_name,
            oracle_text=oracle_text,
            nodes=(
                OracleNode(
                    node_id=f"{face_id}:type",
                    kind="static_ability",
                    text=type_line,
                    span=span,
                    active_zone="unknown",
                    event="unresolved",
                    lowerable=False,
                    exact=False,
                    residual_ids=(residual_id,),
                ),
            ),
            residuals=tuple(residuals),
        )
    contextual_effect_template, contextual_trigger_effect_template = _contextual_effect_templates(
        support_source_is_permanent, tuple(sorted(card_types)), source_attachment_relation, record=record, face_name=face_name)
    (material_rows, leveler_context, station_context, cipher_context, compile_inner,
     bestow_grant_context, class_context, (printed_subtypes, saga_chapters)) = _prepare_face_source(
        record, face_id, type_line, oracle_text, check_bestow=source_attachment_relation is None
    )
    material_rows, closed_face = spell_lifecycle_context_owner.lower_complete_face(
        record, face_id=face_id, face_name=face_name, type_line=type_line, keywords=keywords,
        oracle_text=oracle_text, material_rows=material_rows, card_types=card_types, spell=spell,
        effect_template=contextual_effect_template, trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, context=cipher_context, compile_spell_face=_typed_whole_spell_face,
    )
    if closed_face is not None:
        return closed_face
    if attack_table := _attack_treasure_table(permanent, card_types, face_id, face_name or record.name,
                                              oracle_text, material_rows, capability_registry, capability_profile):
        return attack_table
    if spell and not record.faces:
        material_rows = _single_face_spell_rows(record, material_rows)
    material_rows,distinct_target_spans,modal_blocks=prepare_target_clause_context(material_rows,spell=spell,oracle_id=record.oracle_id,face_id=face_id,oracle_text=oracle_text,
        card_name=face_name or record.name,type_line=type_line,keywords=keywords,trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,capability_profile=capability_profile,effect_template=contextual_effect_template,
        activated_or_event_node=_activated_or_fixed_event_trigger_node,trigger_node=_trigger_node,
        allow_linked_card_type=permanent and class_context is None and leveler_context is None)
    compile_inner, contextual_trigger_node = linked_face_ability_compilers(
        record, material_rows, contextual_trigger_effect_template, compile_inner,
        card_name=face_name or record.name, card_types=card_types, permanent=permanent,
        trigger_node=_trigger_node, match_source=_source_self_zone_trigger_match)
    from .compiler.chosen_creature_departure_nodes import linked_creature_pair_material, source_linked_exile_node

    linked_creature_rows = linked_creature_pair_material(
        record, material_rows, source_name=face_name or record.name, card_types=card_types,
    )
    for index, row in (_class_context.class_compilation_rows(class_context, material_rows) if class_context is not None else _leveler_compilation_rows(leveler_context, material_rows)):
        if modal_blocks.append_to(index - 1, nodes=nodes, residuals=residuals):
            continue
        line, material_line, span = row; node_id = f"{face_id}:n{index}"
        if unresolved := _unresolved_multikicker_entry(record, type_line, row, node_id, residuals):
            nodes.append(unresolved)
            continue
        if linked_node := source_linked_exile_node(
            phase=linked_creature_rows.get(span.start), node_id=node_id, line=line, material_line=material_line,
            span=span, oracle_id=record.oracle_id, face_id=face_id, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals,
        ):
            nodes.append(linked_node)
            continue
        from .compiler.static_player_restrictions import static_player_restriction_nodes
        player_nodes = static_player_restriction_nodes(node_id=node_id, line=line, material_line=material_line,
            span=span, capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
        if player_nodes is not None:
            nodes.extend(player_nodes)
            continue
        early_nodes = _early_material_nodes(
            record=record, face_id=face_id, node_id=node_id, line=line, type_line=type_line,
            material_line=material_line, span=span,
            source_name=face_name or record.name, effect_template=contextual_effect_template, keywords=keywords,
            printed_card_types=tuple(sorted(card_types)),
            printed_subtypes=printed_subtypes, saga_chapters=saga_chapters,
            printed_power=None if record.faces else record.power,
            source_attachment_relation=(AttachmentReferenceKind.ENCHANTED if bestow_grant_context
                and material_line.casefold().startswith('enchanted creature ') and '"' in material_line
                else source_attachment_relation), trusted_mechanics=trusted_mechanics,
            capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals, keyword_node_compiler=_keyword_nodes, compile_inner=compile_inner, trigger_node=_trigger_node, grant_effect_templates=_contextual_effect_templates, material_line_for=_without_parenthetical_reminder,
        )
        if early_nodes is not None:
            nodes.extend(early_nodes)
            continue

        from .compiler.transform_opponent_nodes import transform_opponent_win_node

        if linked_win := transform_opponent_win_node(
            record=record, face_name=face_name, node_id=node_id, line=line, material_line=material_line, span=span,
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        ):
            nodes.append(linked_win)
            continue

        ability_node = compile_inner(
            node_id=node_id, line=line, material_line=material_line, span=span,
            activation_parse_line=material_line if station_context is not None
                and any(span.line in symbol.member_lines for symbol in station_context.symbols) else None,
            card_name=face_name or record.name, type_line=type_line,
            keywords=keywords, trusted_mechanics=trusted_mechanics, bargain_spec=printed_bargain_spec(record),
            capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals,
            effect_template=contextual_effect_template, trigger_effect_template=contextual_trigger_effect_template,
        )
        if ability_node is not None:
            nodes.append(ability_node)
            continue

        event_nodes = None if spell and delayed_spell_cast_template(material_line) is not None else draw_reveal_or_trigger_nodes(
            permanent=permanent, node_id=node_id,
            line=line, span=span,
            card_name=face_name or record.name,
            trusted_mechanics=trusted_mechanics,
            capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals,
            runtime_handler_node=runtime_handler_node,
            trigger_node=contextual_trigger_node,
            append_residual=_residual,
        )
        if event_nodes is not None:
            nodes.extend(event_nodes)
            continue

        closed_static = closed_static_card_node(
            record=record,
            node_id=node_id,
            line=line,
            material_line=material_line,
            span=span,
            face_name=face_name,
            type_line=type_line,
            permanent_card_types=_PERMANENT_CARD_TYPES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
        )
        if closed_static is not None:
            nodes.append(closed_static)
            continue

        unowned_replacement=unowned_replacement_node(node_id=node_id,line=line,
            material_line=material_line,span=span,source_name=face_name or record.name,
            spell=spell,permanent=permanent,record=record,oracle_text=oracle_text,
            compile_effect=contextual_effect_template,residuals=residuals)
        if unowned_replacement is not None:
            nodes.append(unowned_replacement)
            continue

        ability_word = _ABILITY_WORD.match(material_line)
        body = ability_word.group("body") if ability_word else material_line
        template, effects, target_schema, mechanics = (declared_spell_effect_compiler(record, is_spell=spell, oracle_text=oracle_text, compile_effect=contextual_effect_template, face_name=face_name) if spell else contextual_effect_template)(
            body,
            card_name=face_name or record.name,
        )
        if spell and template is not None:
            dependency_gate = _dependency_gate(
                mechanics=mechanics,
                effects=effects,
                target_schema=target_schema,
                trusted_mechanics=trusted_mechanics,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            missing = dependency_gate.blockers
            residual_ids = (
                (
                    _residual(
                        residuals,
                        kind="dependency_contract",
                        text=line,
                        span=span,
                        reason=(
                            "lowerable spell depends on untrusted "
                            "rules dependencies"
                        ),
                        blockers=missing,
                    ),
                )
                if missing
                else ()
            )
            nodes.append(
                OracleNode(
                    node_id=node_id,
                    kind="spell_ability",
                    text=line,
                    span=span,
                    active_zone="stack",
                    event="resolve",
                    lowerable=True,
                    exact=not missing,
                    template_id=template,
                    effects=effects,
                    target_schema=target_schema,
                    mechanics=mechanics,
                    residual_ids=residual_ids,
                    capability_dependencies=(
                        dependency_gate.capabilities
                    ),
                    capability_closure=(
                        dependency_gate.closure.reachable
                        if dependency_gate.closure is not None
                        else ()
                    ),
                    capability_profile=(
                        dependency_gate.closure.profile
                        if dependency_gate.closure is not None
                        else None
                    ),
                    capability_fingerprint=(
                        dependency_gate.closure.fingerprint
                        if dependency_gate.closure is not None
                        else None
                    ),
                )
            )
            continue

        nodes.append(
            _material_residual_node(
                node_id=node_id, line=line, span=span, permanent=permanent, residuals=residuals,
            )
        )
    nodes=mark_independent_target_nodes(nodes,distinct_target_spans)
    resolved_nodes = _class_context.apply_class_context(context=class_context, oracle_id=record.oracle_id, face_id=face_id, material_rows=material_rows, printed_keywords=keywords, nodes=reject_cast_cost_composition(restrict_temporary_interaction_context(record, face_id, nodes, residuals), residuals), residuals=residuals, capability_registry=capability_registry, capability_profile=capability_profile)
    resolved_nodes = station_context_owner.apply_station_context(context=station_context, card_name=face_name, oracle_id=record.oracle_id,
        face_id=face_id, oracle_text=oracle_text, material_rows=material_rows, nodes=resolved_nodes,
        residuals=residuals, capability_registry=capability_registry, capability_profile=capability_profile)
    return spell_lifecycle_context_owner.finish_contextual_face(cipher_context,
        leveler_context, record.oracle_id, face_id, face_name, oracle_text, material_rows,
        keywords, resolved_nodes, residuals, capability_registry, capability_profile,
    )


def _attack_treasure_table(permanent, card_types, face_id, face_name, oracle_text,
                          material_rows, capability_registry, capability_profile):
    if permanent and "creature" in card_types and len(material_rows) == 4:
        from .compiler.die_damage_table import compile_attack_treasure_table_face

        return compile_attack_treasure_table_face(
            face_id=face_id, face_name=face_name, oracle_text=oracle_text,
            material_rows=material_rows, capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
    return None


def compile_oracle_card(
    record: CardRecord,
    *,
    trusted_mechanics: Iterable[str] = (),
    capability_registry: CapabilityRegistry | None = None,
    capability_profile: str = "traditional",
) -> OracleCardIR:
    if (
        capability_registry is not None
        and capability_profile not in capability_registry.profiles
    ):
        raise ValueError(
            f"Unknown capability profile: {capability_profile}"
        )
    trusted = frozenset(
        str(mechanic).casefold() for mechanic in trusted_mechanics
    )
    face_values: list[tuple[str, str, str, str, Sequence[str]]] = []
    if record.faces:
        for index, face in enumerate(record.faces):
            face_values.append(
                (
                    str(face.get("name") or f"face-{index + 1}"),
                    str(face.get("name") or record.name),
                    str(face.get("type_line") or record.type_line),
                    str(face.get("oracle_text") or ""),
                    tuple(face.get("keywords") or record.keywords),
                )
            )
    else:
        face_values.append(
            (
                "front",
                record.name,
                record.type_line,
                record.oracle_text,
                record.keywords,
            )
        )
    scope_names = tuple(dict.fromkeys((record.name, *(face_name for _, face_name, *_ in face_values))))
    with source_reference_cache_scope(scope_names):
        faces = tuple(
            _compile_face(
                record,
                face_id=face_id,
                face_name=face_name,
                type_line=type_line,
                oracle_text=oracle_text,
                keywords=keywords,
                trusted_mechanics=trusted,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            for face_id, face_name, type_line, oracle_text, keywords in face_values
        )
    faces=finalize_card_faces(record,faces,material_line_for=_without_parenthetical_reminder,capability_registry=capability_registry,capability_profile=capability_profile)
    faces = _finalize_p1_w2_card_faces(
        faces,
        material_line_for=_without_parenthetical_reminder,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    oracle_hash = hashlib.sha256(
        record.oracle_text.encode("utf-8")
    ).hexdigest()
    semantic_payload = {
        "oracle_id": record.oracle_id,
        "oracle_hash": oracle_hash,
        "schema_version": ORACLE_IR_SCHEMA_VERSION,
        "compiler_version": ORACLE_COMPILER_VERSION,
        "faces": [face.to_dict() for face in faces],
    }
    return OracleCardIR(
        oracle_id=record.oracle_id,
        card_name=record.name,
        schema_version=ORACLE_IR_SCHEMA_VERSION,
        compiler_version=ORACLE_COMPILER_VERSION,
        oracle_hash=oracle_hash,
        faces=faces,
        semantic_hash=hashlib.sha256(
            stable_json(semantic_payload).encode("utf-8")
        ).hexdigest(),
    )


def _finalize_p1_w2_card_faces(
    faces: tuple[OracleFaceIR, ...],
    *,
    material_line_for: Any,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire reviewed P1-W2 card-specific node lowerings and modular P2 wire handlers."""
    face_names = {face.face_name for face in faces}
    if face_names & _P1_W2_FACE_NAMES:
        if "Bilbo, Thief in the Night" in face_names:
            from .rules.bilbo_thief_in_the_night import compile_bilbo_faces
            faces = compile_bilbo_faces(
                faces,
                material_line_for=material_line_for,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        if "Kellan, the Kid" in face_names:
            from .rules.kellan_the_kid import compile_kellan_faces
            faces = compile_kellan_faces(
                faces,
                material_line_for=material_line_for,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        if "Memory Vampire" in face_names:
            from .rules.memory_vampire import compile_memory_vampire_faces
            faces = compile_memory_vampire_faces(
                faces,
                material_line_for=material_line_for,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        if "Share the Spoils" in face_names:
            from .rules.share_the_spoils import compile_share_the_spoils_faces
            faces = compile_share_the_spoils_faces(
                faces,
                material_line_for=material_line_for,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        if "Fblthp, Lost on the Range" in face_names:
            from .rules.fblthp_lost_on_the_range import compile_fblthp_faces
            faces = compile_fblthp_faces(
                faces,
                material_line_for=material_line_for,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        if face_names & {"Invasion of Gobakhan", "Lightshield Array"}:
            from .rules.invasion_of_gobakhan import compile_invasion_of_gobakhan_faces
            faces = compile_invasion_of_gobakhan_faces(
                faces,
                material_line_for=material_line_for,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        if "Master Warcraft" in face_names:
            from .rules.master_warcraft import compile_master_warcraft_faces
            faces = compile_master_warcraft_faces(
                faces,
                material_line_for=material_line_for,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        if "Possibility Storm" in face_names:
            from .rules.possibility_storm import compile_possibility_storm_faces
            faces = compile_possibility_storm_faces(
                faces,
                material_line_for=material_line_for,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
    from .compiler.p2_face_registry import dispatch_p2_face_handlers
    faces = dispatch_p2_face_handlers(
        faces,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    return faces


_P1_W2_FACE_NAMES: frozenset[str] = frozenset({
    "Bilbo, Thief in the Night",
    "Kellan, the Kid",
    "Memory Vampire",
    "Share the Spoils",
    "Fblthp, Lost on the Range",
    "Invasion of Gobakhan",
    "Lightshield Array",
    "Master Warcraft",
    "Possibility Storm",
})


def _is_cr_607_2h_static_node(node: OracleNode) -> bool:
    """Return True when a node represents a static ability eligible for CR 607.2h linking."""

    return node.kind == "static_ability" or (
        node.kind == "keyword_ability" and node.event == "characteristics.evaluate"
    )


def linked_static_paragraph_id(face_id: str, line_number: int) -> str | None:
    """Return canonical CR 607.2h paragraph provenance ID, or None if malformed."""

    if (
        type(face_id) is not str
        or not face_id.strip()
        or face_id != face_id.strip()
        or type(line_number) is not int
        or line_number <= 0
    ):
        return None
    return f"{face_id}:p{line_number}"


def linked_static_paragraphs(ir: OracleCardIR) -> dict[tuple[str, int], str]:
    """Return {(face_id, line): paragraph_id} for CR 607.2h static+trigger paragraphs."""

    result: dict[tuple[str, int], str] = {}
    for face in ir.faces:
        by_line: dict[int, list[OracleNode]] = {}
        for node in face.nodes:
            line = getattr(getattr(node, "span", None), "line", None)
            if type(line) is not int or line <= 0:
                continue
            by_line.setdefault(line, []).append(node)
        for line, line_nodes in by_line.items():
            has_static = any(_is_cr_607_2h_static_node(node) for node in line_nodes)
            has_trigger = any(node.kind == "triggered_ability" for node in line_nodes)
            if not (has_static and has_trigger):
                continue
            paragraph_id = linked_static_paragraph_id(face.face_id, line)
            if paragraph_id is not None:
                result[(face.face_id, line)] = paragraph_id
    return result


def linked_static_paragraph_for_nodes(ir: OracleCardIR) -> dict[str, str]:
    """Map each CR 607.2h-linked triggered OracleNode.node_id to its paragraph ID."""

    paragraphs = linked_static_paragraphs(ir)
    if not paragraphs:
        return {}
    mapping: dict[str, str] = {}
    for face in ir.faces:
        for node in face.nodes:
            if node.kind != "triggered_ability":
                continue
            paragraph_id = paragraphs.get((face.face_id, node.span.line))
            if paragraph_id is not None:
                mapping[node.node_id] = paragraph_id
    return mapping


# Strict CR 607.2h allowlist of `(event, template_id)` pairs that may receive
# `provenance["linked_static_paragraph"]` from the compiler post-pass.
# `quorune/trigger_discovery.py:semantic_event_matches` fails closed whenever
# `linked_static_paragraph` is set unless the dispatched event context contains
# an exact matching `authorizing_paragraph`. No `_dispatch_semantic_event`
# emitter in `quorune/` currently produces `authorizing_paragraph`; Enlist's
# reflexive growth trigger is opted in because `quorune/rules/enlist.py` queues
# it directly by `semantic_key` (bypassing `semantic_event_matches`) and
# CR 607.2h dispatch tests target it explicitly. Do NOT widen this allowlist
# for another event/template until its runtime emitter supplies
# `context["authorizing_paragraph"]` and passes end-to-end runtime tests.
_LINKED_STATIC_PARAGRAPH_ALLOWLIST: frozenset[tuple[str, str]] = frozenset({
    ("combat.enlist.reflexive", "printed-enlist-reflexive-growth-v1"),
})


def _program_qualifies_for_linked_static_paragraph(program: SemanticProgram) -> bool:
    authored_by = str(program.provenance.get("authored_by") or "")
    if not authored_by.startswith("oracle-ir-v"):
        return False
    if not program.ability_id.startswith("trigger:"):
        return False
    template_id = program.provenance.get("template_id")
    if type(template_id) is not str:
        return False
    return (program.event, template_id) in _LINKED_STATIC_PARAGRAPH_ALLOWLIST


def attach_linked_static_paragraph_provenance(
    ir: OracleCardIR,
    programs: Iterable[SemanticProgram],
) -> list[SemanticProgram]:
    """Emit CR 607.2h `linked_static_paragraph` provenance on generated trigger programs."""

    paragraphs = linked_static_paragraphs(ir)
    result: list[SemanticProgram] = []
    for program in programs:
        if paragraphs and _program_qualifies_for_linked_static_paragraph(program):
            face_id = program.provenance.get("face_id")
            source_span = program.provenance.get("source_span")
            line = source_span.get("line") if isinstance(source_span, Mapping) else None
            paragraph_id = (
                paragraphs.get((face_id, line))
                if isinstance(face_id, str) and type(line) is int
                else None
            )
            if paragraph_id is not None:
                program.provenance["linked_static_paragraph"] = paragraph_id
        result.append(program)
    return result


_GRANTED_ABILITY_NODE_KINDS: frozenset[str] = frozenset({
    "granted_activated_ability",
    "granted_mana_ability",
    "granted_triggered_ability",
    "granted_static_ability",
})


def _text_references_source_name(text: str, source_name: str) -> bool:
    """Return True when ability text contains a non-literal CR 201.5/201.5c reference to source_name."""

    if (
        type(text) is not str
        or not text
        or type(source_name) is not str
        or not source_name.strip()
    ):
        return False
    sentinel = "\x00__CR_201_5_SELF__\x00"
    while sentinel in text:
        sentinel += "_"
    return (
        substitute_gained_ability_self_name(
            text,
            original_name=source_name,
            recipient_name=sentinel,
        )
        != text
    )


def _is_cr_201_5a_granted_source_node(node: OracleNode, face_name: str) -> bool:
    """Return True when a granted-ability node names its granting source (CR 201.5a)."""

    if node.kind not in _GRANTED_ABILITY_NODE_KINDS:
        return False
    # Self-copy retained abilities (e.g. Sakashima's `:copy-ability`) stay on the
    # same card and are subject to CR 201.5b substitution if gained by another name,
    # not CR 201.5a foreign-grantor binding.
    if node.node_id.endswith(":copy-ability"):
        return False
    return _text_references_source_name(node.text, face_name)


def granted_source_reference_nodes(ir: OracleCardIR) -> dict[str, str]:
    """Map each CR 201.5a granted-ability node_id to its granting face's printed name."""

    result: dict[str, str] = {}
    for face in ir.faces:
        if not face.face_name or not face.face_name.strip():
            continue
        for node in face.nodes:
            if _is_cr_201_5a_granted_source_node(node, face.face_name):
                result[node.node_id] = face.face_name
    return result


def bind_granted_source_references(
    ir: OracleCardIR,
    *,
    granting_source_object_id: str,
    granted_to_object_id: str | None = None,
) -> dict[str, GrantedSourceReference]:
    """Bind CR 201.5a GrantedSourceReference records for every granting-source reference node."""

    return {
        node_id: bind_granted_ability_source_reference(
            granting_source_object_id=granting_source_object_id,
            printed_name=printed_name,
            granted_to_object_id=granted_to_object_id,
        )
        for node_id, printed_name in granted_source_reference_nodes(ir).items()
    }


def rewrite_gained_ability_node_text(
    node: OracleNode,
    *,
    original_name: str,
    recipient_name: str,
) -> str:
    """Rewrite CR 201.5b self-name references when a different-named object gains a node's ability."""

    return substitute_gained_ability_self_name(
        node.text,
        original_name=original_name,
        recipient_name=recipient_name,
    )


def _program_qualifies_for_granted_source_reference(program: SemanticProgram) -> bool:
    authored_by = str(program.provenance.get("authored_by") or "")
    if not authored_by.startswith("oracle-ir-v"):
        return False
    return program.provenance.get("granted_only") is True


def _granted_source_reference_provenance_index(
    ir: OracleCardIR,
) -> dict[tuple[str, int, str | None], dict[str, Any]]:
    index: dict[tuple[str, int, str | None], dict[str, Any]] = {}
    for face in ir.faces:
        if not face.face_name or not face.face_name.strip():
            continue
        for node in face.nodes:
            if not _is_cr_201_5a_granted_source_node(node, face.face_name):
                continue
            line = getattr(getattr(node, "span", None), "line", None)
            if type(line) is not int or line <= 0:
                continue
            index[(face.face_id, line, node.template_id)] = {
                "rule": "201.5a",
                "granting_source_name": face.face_name,
                "node_id": node.node_id,
                "binding": "physical_object",
                "rebind_on_public_zone_move": True,
                "preserve_on_copy": True,
            }
    return index


def attach_granted_source_reference_provenance(
    ir: OracleCardIR,
    programs: Iterable[SemanticProgram],
) -> list[SemanticProgram]:
    """Emit CR 201.5a `granted_source_reference` provenance on granted-ability programs."""

    index = _granted_source_reference_provenance_index(ir)
    result: list[SemanticProgram] = []
    for program in programs:
        if index and _program_qualifies_for_granted_source_reference(program):
            face_id = program.provenance.get("face_id")
            source_span = program.provenance.get("source_span")
            line = source_span.get("line") if isinstance(source_span, Mapping) else None
            template_id = program.provenance.get("template_id")
            if isinstance(face_id, str) and type(line) is int:
                entry = index.get(
                    (face_id, line, template_id if isinstance(template_id, str) else None)
                )
                if entry is not None:
                    program.provenance["granted_source_reference"] = dict(entry)
        result.append(program)
    return result


def generated_programs(
    db: CardDatabase,
    record: CardRecord,
    *,
    trust_level: str = "provisional",
    trusted_mechanics: Iterable[str] = (),
    capability_registry: CapabilityRegistry | None = None,
    capability_profile: str = "traditional",
) -> list[SemanticProgram]:
    """Compatibility API for the extracted generated-program stage."""

    from .compiler.program_generation import generated_programs as generate

    programs = generate(
        db,
        record,
        trust_level=trust_level,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    needs_linked = any(_program_qualifies_for_linked_static_paragraph(program) for program in programs)
    needs_granted = any(_program_qualifies_for_granted_source_reference(program) for program in programs)
    if needs_linked or needs_granted:
        ir = compile_oracle_card(
            record,
            trusted_mechanics=trusted_mechanics,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        if needs_linked:
            programs = attach_linked_static_paragraph_provenance(ir, programs)
        if needs_granted:
            programs = attach_granted_source_reference_provenance(ir, programs)
    return programs


def register_generated_programs(
    db: CardDatabase,
    registry: SemanticRegistry,
    records: Iterable[CardRecord],
    *,
    trust_level: str = "provisional",
    trusted_mechanics: Iterable[str] = (),
    capability_registry: CapabilityRegistry | None = None,
    capability_profile: str = "traditional",
    promote_exact_runtime_handlers: bool = False,
    promote_exact_trigger_programs: bool = False,
    promote_exact_effect_programs: bool = False,
    promote_exact_capability_declarations: bool = False,
    compiled_oracle_irs: dict[str, tuple[CardRecord, OracleCardIR]] | None = None,
) -> dict[str, Any]:
    """Compatibility API for extracted generated-program registration."""

    from .compiler.program_generation import register_generated_programs as register

    record_list = tuple(records)
    result = register(
        db,
        registry,
        record_list,
        trust_level=trust_level,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        promote_exact_runtime_handlers=promote_exact_runtime_handlers,
        promote_exact_trigger_programs=promote_exact_trigger_programs,
        promote_exact_effect_programs=(
            promote_exact_effect_programs
        ),
        promote_exact_capability_declarations=(
            promote_exact_capability_declarations
        ),
        compiled_oracle_irs=compiled_oracle_irs,
    )
    seen_oracles: set[str] = set()
    for record in record_list:
        if record.oracle_id in seen_oracles:
            continue
        seen_oracles.add(record.oracle_id)
        oracle_programs = registry.programs_for_oracle(record.oracle_id)
        linked_candidates = [
            program
            for program in oracle_programs
            if _program_qualifies_for_linked_static_paragraph(program)
        ]
        granted_candidates = [
            program
            for program in oracle_programs
            if _program_qualifies_for_granted_source_reference(program)
        ]
        if not linked_candidates and not granted_candidates:
            continue
        cached = (
            compiled_oracle_irs.get(record.oracle_id)
            if compiled_oracle_irs is not None
            else None
        )
        ir = (
            cached[1]
            if cached is not None
            else compile_oracle_card(
                record,
                trusted_mechanics=trusted_mechanics,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        )
        updated: dict[str, SemanticProgram] = {}
        if linked_candidates:
            paragraphs = linked_static_paragraphs(ir)
            if paragraphs:
                for program in linked_candidates:
                    face_id = program.provenance.get("face_id")
                    source_span = program.provenance.get("source_span")
                    line = source_span.get("line") if isinstance(source_span, Mapping) else None
                    paragraph_id = (
                        paragraphs.get((face_id, line))
                        if isinstance(face_id, str) and type(line) is int
                        else None
                    )
                    if (
                        paragraph_id is not None
                        and program.provenance.get("linked_static_paragraph") != paragraph_id
                    ):
                        program.provenance["linked_static_paragraph"] = paragraph_id
                        updated[program.key] = program
        if granted_candidates:
            granted_index = _granted_source_reference_provenance_index(ir)
            if granted_index:
                for program in granted_candidates:
                    face_id = program.provenance.get("face_id")
                    source_span = program.provenance.get("source_span")
                    line = source_span.get("line") if isinstance(source_span, Mapping) else None
                    template_id = program.provenance.get("template_id")
                    entry = (
                        granted_index.get(
                            (face_id, line, template_id if isinstance(template_id, str) else None)
                        )
                        if isinstance(face_id, str) and type(line) is int
                        else None
                    )
                    if (
                        entry is not None
                        and program.provenance.get("granted_source_reference") != entry
                    ):
                        program.provenance["granted_source_reference"] = dict(entry)
                        updated[program.key] = program
        for program in updated.values():
            registry.put(program)
    return result

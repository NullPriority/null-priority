from __future__ import annotations
from .reconfigure_nodes import is_closed_reconfigure_program
from .ability_keyword_fragments import (
    independently_exact_protection_handler as _independently_exact_protection_handler,
)
from .fixed_instruction_program_closure import (
    is_closed_fixed_instruction_program,
    is_closed_fixed_next_turn_draw_program,
)
from ..rules.control_capability_shapes import resolution_control_node_capabilities
from ..rules.scheduled_player_shapes import is_closed_scheduled_player_program
from ..rules.additional_beginning import is_closed_additional_beginning_program
from ..rules.additional_end_step import is_closed_additional_end_step_program
from ..rules.affected_player_discard_capability_shapes import is_closed_fixed_bound_discard_program,is_closed_fixed_affected_player_discard_program
from ..rules.affected_player_discard_capability_shapes import is_closed_fixed_affected_player_hand_exile_program
from ..rules.alternative_discard_shapes import is_closed_alternative_discard_program
from ..rules.public_zone_move_capability_shapes import fixed_owner_zone_move_node_capabilities
from ..rules.linked_death_exile_life import is_closed_death_exile_return_program
from ..rules.target_characteristic_sets import is_closed_target_characteristic_set_program
from ..rules.source_keyword_choice_shapes import is_closed_source_keyword_choice_program
from ..rules.source_protection_choice_shapes import is_closed_source_protection_program
from ..rules.event_spell_copy import is_closed_next_cast_copy_program
from ..rules.delayed_draw_capability_shapes import is_closed_turn_creature_cast_draw_program
from ..rules.temporary_cast_timing import is_closed_temporary_cast_timing_program

from collections import Counter
from copy import deepcopy
from dataclasses import asdict
from functools import partial
import hashlib
from typing import Any, Callable, Iterable, Mapping, TYPE_CHECKING

from ..carddb import CardDatabase, CardRecord
from ..stack_resolution_authority_model import INTRINSIC_COUNTER_PROHIBITION_TEMPLATE
from ..keyword_counters import keyword_counter_mechanic

if TYPE_CHECKING:
    from .ir_model import OracleCardIR
from ..card_programs.reviewed_overlay import (
    retire_reviewed_programs,
)
from ..rules.capabilities import (
    CapabilityRegistry,
    capability_covered_mechanics,
    capability_dependencies_for_node,
)
from .modal_program_closure import is_closed_fixed_modal_program
from .public_zone_program_closure import is_closed_reanimation_effect_program,is_closed_graveyard_return_program
from .source_transform_program_closure import is_closed_source_transform_program
from .resolution_characteristic_program_closure import is_closed_resolution_characteristic_program
from ..rules.enlist_shapes import is_closed_enlist_reflexive_program
from ..rules.fixed_resolution_mana_shapes import is_closed_fixed_resolution_mana_program
from .fixed_effect_payment_templates import is_closed_fixed_effect_payment_program
from ..rules.stack_controller_payment_shapes import is_closed_stack_controller_payment_program
from .declared_effect_amounts import is_closed_declared_amount_program
from .permanent_additional_cost_nodes import PERMANENT_ADDITIONAL_COST_COVERAGE
from .public_query_effect_amounts import (
    AMOUNT_MECHANIC_CAPABILITIES,
    public_query_amount_program_is_closed,
)
from .prevention_templates import is_closed_fixed_prevention_program
from ..rules.counter_capability_shapes import (
    fixed_counter_placement_group_node_capabilities,
)
from ..rules.creature_power_damage_capability_shapes import (
    fixed_creature_power_damage_node_capabilities,
)
from ..rules.public_zone_move_capability_shapes import (
    fixed_public_zone_move_set_node_capabilities,
    public_graveyard_card_exile_node_capabilities,
)
from ..rules.counter_removal_capabilities import (
    all_counter_removal_node_capabilities,
    fixed_counter_removal_node_capabilities,
)
from ..rules.cumulative_upkeep_capability_shapes import (
    fixed_life_cumulative_upkeep_node_capabilities,
    fixed_mana_cumulative_upkeep_node_capabilities,
)
from ..rules.node_capability_shapes import (
    fixed_counter_placement_batch_node_capabilities,
    fixed_counter_placement_node_capabilities,
    fixed_counter_placement_set_node_capabilities,
    fixed_counter_placement_target_set_node_capabilities,
    fixed_self_counter_keyword_action_node_capabilities,
    fixed_bolster_node_capabilities,
    fixed_amass_node_capabilities,
    fixed_target_effect_sequence_node_capabilities,
    fixed_source_effect_sequence_node_capabilities,
    fixed_source_characteristics_node_capabilities,
    fixed_target_characteristics_node_capabilities,
    temporary_declaration_restriction_node_capabilities,
    fixed_player_counter_placement_node_capabilities,
    fixed_damage_node_capabilities,
    mass_destruction_node_capabilities,
    fixed_draw_node_capabilities,
    fixed_scry_node_capabilities,
    single_explore_node_capabilities,
    single_proliferate_node_capabilities,
    self_regeneration_node_capabilities,
    targeted_counter_node_capabilities,
    targeted_destruction_node_capabilities,
    targeted_exile_node_capabilities,
    targeted_return_to_hand_node_capabilities,
    targeted_tap_state_node_capabilities,
)
from ..rules.fixed_homogeneous_target_set_capability_shapes import (
    is_closed_fixed_homogeneous_target_set_program,
    is_closed_announced_target_set_program,
)
from ..rules.token_creation_capability_shapes import (
    fixed_token_creation_node_capabilities,
)
from ..rules.event_player_result_shapes import fixed_mill_node_capabilities,is_closed_fixed_event_player_result_program
from ..rules.event_player_choice_shapes import is_closed_event_player_sacrifice_program
from ..rules.champion_capability_shapes import is_closed_champion_program
from ..rules.impulse_access_capability_shapes import (
    is_closed_fixed_impulse_access_program,
)
from ..rules.library_search_capability_shapes import (
    fixed_library_search_node_capabilities,
    fixed_type_to_hand_search_node_capabilities,
)
from ..rules.hand_inspection_capability_shapes import (
    fixed_hand_inspection_node_capabilities,
)
from ..rules.temporary_target_interaction_shapes import (
    temporary_target_interaction_node_capabilities,
)
from ..rules.surveil_capability_shapes import fixed_surveil_node_capabilities
from ..rules.fixed_controller_effect_shapes import (
    fixed_counter_controller_effect_sequence_node_capabilities,
    fixed_controller_effect_sequence_node_capabilities,
    fixed_life_node_capabilities,
)
from ..rules.fixed_effect_clause_shapes import is_closed_fixed_effect_clause_sequence_program
from ..rules.closed_effect_program_shapes import (
    closed_effect_program_node_capabilities,
)
from ..rules.echo_capability_shapes import discard_echo_node_capabilities, fixed_mana_echo_node_capabilities
from ..rules.public_quantity_mana_shapes import is_closed_public_quantity_mana_program
from ..rules.upkeep_game_win import is_closed_upkeep_game_win_program
from ..rules.whole_hand_discard_shapes import is_closed_whole_hand_discard_program
from ..transmute import is_closed_transmute_program
from ..rules.fixed_effect_clause_shapes import is_closed_optional_composed_effect_program
from ..semantics import SemanticProgram, SemanticRegistry
from ..util import stable_json
from ..semantic_runtime.activated_abilities import (
    ACTIVATED_ABILITY_CATALOG_HANDLER_ID,
)
from .activated_ability_catalog import (
    catalog_carrier_is_shadowed,
    with_activated_ability_catalog,
    with_compiled_activated_ability_catalog,
)
from .generated_program_identity import (
    preserve_face_transform_programs,
    generated_ability_id as _generated_ability_id,
    generated_coverage as _generated_coverage,
    runtime_handler_footprint,
)
from .program_composition import (
    is_closed_composed_spell_effect_program,
    programs_from_generated_ir,
)


_EXILE_MECHANIC = "exile"



def _distinct_generated_siblings(
    existing: SemanticProgram,
    candidate: SemanticProgram,
) -> bool:
    authored_by = str(candidate.provenance.get("authored_by") or "")
    return bool(
        existing.key != candidate.key
        and authored_by.startswith("oracle-ir-v")
        and existing.provenance.get("authored_by") == authored_by
    )


def _generated_runtime_program_is_shadowed(
    candidate: SemanticProgram,
    existing_programs: Iterable[SemanticProgram],
) -> bool:
    # Typed grant fragments reference this exact key on their receiver.
    # A reviewed source event cannot substitute for that dependency.
    if candidate.provenance.get("granted_only") is True:
        return False
    existing = tuple(existing_programs)
    from ..card_programs.attached_grant_equivalence import reviewed_attached_grant_equivalent
    if any(reviewed_attached_grant_equivalent(candidate, program) for program in existing):
        return True
    footprint = runtime_handler_footprint(candidate)
    if footprint is not None and any(
        program.trust_level == "trusted"
        and runtime_handler_footprint(program) == footprint
        and not _distinct_generated_siblings(program, candidate)
        for program in existing
    ):
        return True
    return bool(
        candidate.ability_id.startswith("trigger:")
        and any(
            program.trust_level == "trusted"
            and program.active_zone == candidate.active_zone
            and program.event == candidate.event
            and not _distinct_generated_siblings(program, candidate)
            for program in existing
        )
    )




def rulings_source_hash(db: CardDatabase, record: CardRecord) -> str:
    rows = sorted(
        (asdict(ruling) for ruling in db.rulings(record)),
        key=lambda row: (
            str(row["published_at"]),
            str(row["source"]),
            str(row["comment"]),
            str(row["oracle_id"]),
        ),
    )
    return hashlib.sha256(stable_json(rows).encode("utf-8")).hexdigest()


def _has_executable_runtime_handler(program: SemanticProgram) -> bool:
    return any(
        handler.get("handler_id")
        != ACTIVATED_ABILITY_CATALOG_HANDLER_ID
        for handler in program.handlers
    )


def _copy_mapping(value: Any) -> dict[str, Any] | None:
    return dict(value) if value is not None else None


def _validate_generated_program_trust(
    ir: Any,
    *,
    trust_level: str,
    has_rules_derived_trust_carrier: bool,
    is_independently_exact: Callable[[Any], bool],
) -> None:
    if trust_level != "trusted":
        return
    generated_nodes = tuple(
        node
        for face in ir.faces
        for node in face.nodes
        if node.lowerable
        and (node.effects or node.handlers or node.capability_dependencies)
        and _generated_ability_id(
            kind=node.kind,
            face_id=face.face_id,
            line=node.span.line,
            static_declaration=_generated_static_declaration(node),
            node_id=node.node_id,
        )
        is not None
    )
    if not generated_nodes and has_rules_derived_trust_carrier:
        # A rules-derived card-form declaration can be the only executable
        # trust carrier (for example, a basic land whose Oracle line is solely
        # nonexecuting reminder text).  CardProgram residual and card-form
        # validation owns trust only when the caller found such a declaration.
        return
    if generated_nodes and any(
        is_independently_exact(node)
        for node in generated_nodes
    ):
        return
    raise ValueError(
        f"{ir.card_name} cannot be promoted to trusted generated "
        "semantics while material Oracle residuals remain on "
        "generated nodes"
    )


def _generated_static_declaration(node: Any) -> bool:
    from ..commander_pairing import PRINTED_COMMANDER_ELIGIBILITY_TEMPLATE
    from ..triggered_mana_model import (
        CHOSEN_TRIGGERED_MANA_CAPABILITY, FIXED_TRIGGERED_MANA_CAPABILITY, FIXED_TRIGGERED_MANA_EVENT,
        SOURCE_CHOSEN_TRIGGERED_MANA_CAPABILITY,
    )

    return bool(
        PERMANENT_ADDITIONAL_COST_COVERAGE in node.runtime_coverage
        or node.template_id == PRINTED_COMMANDER_ELIGIBILITY_TEMPLATE
        or node.handlers
        or (node.kind == "triggered_ability" and node.event == FIXED_TRIGGERED_MANA_EVENT
            and tuple(node.capability_dependencies) in ((FIXED_TRIGGERED_MANA_CAPABILITY,), (CHOSEN_TRIGGERED_MANA_CAPABILITY,),
                                                        (SOURCE_CHOSEN_TRIGGERED_MANA_CAPABILITY,)))
        or (
            node.kind == "keyword_ability"
            and node.capability_dependencies
        )
        or (
            node.kind == "static_ability"
            and node.template_id
            == INTRINSIC_COUNTER_PROHIBITION_TEMPLATE
            and tuple(node.capability_dependencies)
            == ("stack.counter.prohibition.intrinsic",)
            and not node.effects
        )
    )


def _is_closed_fixed_damage_program(program: SemanticProgram) -> bool:
    """Recognize only the reviewed fixed-damage effect-program family."""
    from ..damage_death_exile_model import DAMAGE_DEATH_EXILE_MECHANIC
    from ..excess_damage import EXCESS_TRAMPLE_MECHANIC

    template_id = str(program.provenance.get("template_id") or "")
    if not template_id.startswith("damage-"):
        return False
    required = set(
        fixed_damage_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value.startswith("cr-") or value in {
                    DAMAGE_DEATH_EXILE_MECHANIC, EXCESS_TRAMPLE_MECHANIC, "fixed-target-controller-damage",
                }
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_draw_program(program: SemanticProgram) -> bool:
    """Recognize only fixed-count draw effect programs with strict shapes."""

    required = set(
        fixed_draw_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value.startswith("cr-")
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_mill_program(program: SemanticProgram) -> bool:
    """Recognize only mandatory fixed-count single-player Mill effects."""

    required = set(
        fixed_mill_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_library_search_program(
    program: SemanticProgram,
) -> bool:
    """Recognize one restrictive fixed library search to the battlefield."""

    required = set(
        fixed_library_search_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_type_to_hand_search_program(
    program: SemanticProgram,
) -> bool:
    """Recognize only the closed fixed Typecycling search instruction."""

    required = set(
        fixed_type_to_hand_search_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _node_capabilities_close_program(
    program: SemanticProgram,
    resolver: Any,
) -> bool:
    required = set(
        resolver(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_life_program(program: SemanticProgram) -> bool:
    """Recognize only reviewed fixed controller or opponent life effects."""

    return _node_capabilities_close_program(
        program,
        fixed_life_node_capabilities,
    )


def _is_closed_fixed_scry_program(program: SemanticProgram) -> bool:
    """Recognize only one reviewed fixed controller Scry instruction."""

    return _node_capabilities_close_program(
        program,
        fixed_scry_node_capabilities,
    )


def _is_closed_fixed_creature_power_damage_program(
    program: SemanticProgram,
) -> bool:
    return _node_capabilities_close_program(
        program,
        fixed_creature_power_damage_node_capabilities,
    )


def _is_closed_fixed_hand_inspection_program(
    program: SemanticProgram,
) -> bool:
    return _node_capabilities_close_program(
        program,
        fixed_hand_inspection_node_capabilities,
    )


def _is_closed_fixed_surveil_program(program: SemanticProgram) -> bool:
    """Recognize one fixed positive controller Surveil instruction."""

    return _node_capabilities_close_program(
        program,
        fixed_surveil_node_capabilities,
    )


def _is_closed_fixed_token_creation_program(
    program: SemanticProgram,
) -> bool:
    """Recognize fixed token definitions and typed face-down entry."""
    if 'cloak' in program.coverage:
        from ..rules.cloak_shapes import cloak_node_capabilities
        required = cloak_node_capabilities(effects=program.effects, target_schema=program.target_schema,
                                           mechanics=set(program.coverage))
        return bool(required) and set(required) <= set(program.capability_dependencies)
    if all(effect.get('op') == 'manifest_card' for effect in program.effects):
        from ..rules.manifest_shapes import manifest_node_capabilities
        return bool(manifest_node_capabilities(effects=program.effects, target_schema=program.target_schema,
            mechanics=set(program.coverage)))

    return _node_capabilities_close_program(
        program,
        fixed_token_creation_node_capabilities,
    )


def _is_closed_composed_effect_program(
    program: SemanticProgram,
) -> bool:
    """Recognize a bounded program of independently closed components."""

    if is_closed_optional_composed_effect_program(program):return True
    if program.provenance.get("template_id") != "closed-effect-program-v1" and "closed-effect-program" not in program.coverage:
        return False
    required = set(
        closed_effect_program_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_controller_effect_sequence_program(
    program: SemanticProgram,
) -> bool:
    """Recognize the ordered fixed controller draw sequence family."""

    required = set(
        fixed_controller_effect_sequence_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_counter_controller_effect_sequence_program(
    program: SemanticProgram,
) -> bool:
    """Recognize one fixed counter and controller-effect sequence."""

    required = set(
        fixed_counter_controller_effect_sequence_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_single_explore_program(program: SemanticProgram) -> bool:
    """Recognize only one source or controlled target exploring once."""

    required = set(
        single_explore_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value in {"explore", "cr-115-targets"}
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_single_proliferate_program(
    program: SemanticProgram,
) -> bool:
    """Recognize one ordinary Proliferate instruction."""

    required = set(
        single_proliferate_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value == "proliferate"
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_targeted_tap_state_program(
    program: SemanticProgram,
) -> bool:
    """Recognize only the reviewed direct-target tap/untap effect family."""

    required = set(
        targeted_tap_state_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value in {"tap-and-untap", "cr-115-targets", "cr-615-prevention-effects", "fixed-resolution-control", "cr-611-continuous-effects"}
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_targeted_counter_program(
    program: SemanticProgram,
) -> bool:
    """Recognize only the reviewed direct stack-counter effect family."""

    required = set(
        targeted_counter_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value in {"counter", "cr-115-targets"}
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_counter_placement_program(
    program: SemanticProgram,
) -> bool:
    """Recognize only the reviewed fixed permanent-counter effect family."""

    keyword = (
        keyword_counter_mechanic(program.effects[0].get('counter'))
        if len(program.effects) == 1 else None
    )
    from ..rules.aggregated_arrival_counters import MATCHED_ARRIVAL_MECHANIC
    placement_mechanics = {
        'cr-122-counters', 'cr-115-targets', 'named-counter-doubling',
        'fixed-entry-event-object-counter', 'fixed-public-event-source-counter',
        'fixed-public-event-target-counter', MATCHED_ARRIVAL_MECHANIC, keyword,
    }
    required = set(
        fixed_counter_placement_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value in placement_mechanics
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_counter_removal_program(
    program: SemanticProgram,
) -> bool:
    """Recognize only the reviewed fixed permanent-counter removal family."""

    required = set(
        fixed_counter_removal_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value in {"cr-122-counters", "cr-115-targets"}
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_all_counter_removal_program(
    program: SemanticProgram,
) -> bool:
    """Recognize reviewed all-counter removal and its exact global token result."""

    required = set(
        all_counter_removal_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value in {"cr-122-counters", "cr-115-targets", "fixed-public-zone-move", "fixed-public-zone-move-set"}
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_counter_placement_batch_program(
    program: SemanticProgram,
) -> bool:
    """Recognize one reviewed fixed multi-kind counter batch."""

    required = set(
        fixed_counter_placement_batch_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_counter_placement_group_program(
    program: SemanticProgram,
) -> bool:
    """Recognize one reviewed fixed same-kind multi-subject placement."""

    required = set(
        fixed_counter_placement_group_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_self_counter_keyword_action_program(
    program: SemanticProgram,
) -> bool:
    """Recognize one capability-closed fixed self-counter keyword action."""

    required = set(
        fixed_self_counter_keyword_action_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_bolster_program(program: SemanticProgram) -> bool:
    """Recognize one capability-closed fixed positive Bolster action."""

    required = set(
        fixed_bolster_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_amass_program(program: SemanticProgram) -> bool:
    """Recognize one capability-closed fixed positive Amass action."""

    required = set(
        fixed_amass_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_target_effect_sequence_program(
    program: SemanticProgram,
) -> bool:
    """Recognize one closed target-threaded counter/characteristic sequence."""

    required = set(
        fixed_target_effect_sequence_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_source_effect_sequence_program(
    program: SemanticProgram,
) -> bool:
    """Recognize one closed source-threaded counter/characteristic sequence."""

    required = set(
        fixed_source_effect_sequence_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_target_characteristics_program(
    program: SemanticProgram,
) -> bool:
    """Recognize one closed targeted fixed characteristic effect."""

    required = set(
        fixed_target_characteristics_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_temporary_target_interaction_program(
    program: SemanticProgram,
) -> bool:
    required = set(
        temporary_target_interaction_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_source_characteristics_program(
    program: SemanticProgram,
) -> bool:
    """Recognize one closed source characteristic effect."""

    required = set(
        fixed_source_characteristics_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_temporary_declaration_restriction_program(
    program: SemanticProgram,
) -> bool:
    """Recognize one capability-closed temporary declaration restriction."""

    required = set(
        temporary_declaration_restriction_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_player_counter_placement_program(
    program: SemanticProgram,
) -> bool:
    """Recognize only the reviewed fixed player-counter effect family."""

    required = set(
        fixed_player_counter_placement_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value in {"cr-122-counters", "cr-115-targets"}
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_mana_cumulative_upkeep_program(
    program: SemanticProgram,
) -> bool:
    """Recognize exactly one ordinary fixed-mana upkeep trigger."""

    required = set(
        fixed_mana_cumulative_upkeep_node_capabilities(
            effects=program.effects,
            event_condition=program.event_condition,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value == "cumulative upkeep"
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_life_cumulative_upkeep_program(
    program: SemanticProgram,
) -> bool:
    """Recognize exactly one fixed-life cumulative-upkeep trigger."""

    required = set(
        fixed_life_cumulative_upkeep_node_capabilities(
            effects=program.effects,
            event_condition=program.event_condition,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value == "cumulative upkeep"
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_echo_program(
    program: SemanticProgram,
) -> bool:
    """Recognize one closed Echo payment and its shared upkeep condition."""

    for shape in (fixed_mana_echo_node_capabilities, discard_echo_node_capabilities):
        required = shape(
            effects=program.effects,
            event_condition=program.event_condition,
            target_schema=program.target_schema,
            mechanic_ids=(
                value for value in program.coverage if value == "echo"
            ),
        )
        if required:
            return set(required).issubset(program.capability_dependencies)
    return False


def _is_closed_fixed_counter_placement_set_program(
    program: SemanticProgram,
) -> bool:
    """Recognize only the reviewed fixed affected-set counter family."""

    required = set(
        fixed_counter_placement_set_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value in {"cr-122-counters", "cr-115-targets", "named-counter-doubling"}
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_counter_placement_target_set_program(
    program: SemanticProgram,
) -> bool:
    """Recognize only the reviewed fixed permanent target-set family."""

    required = set(
        fixed_counter_placement_target_set_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value in {"cr-122-counters", "cr-115-targets", "support"}
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_targeted_destruction_program(
    program: SemanticProgram,
) -> bool:
    """Recognize only the reviewed direct-target destruction family."""

    required = set(
        targeted_destruction_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value in {"destroy", "cr-115-targets", "regeneration-prohibition"}
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_self_regeneration_program(
    program: SemanticProgram,
) -> bool:
    """Recognize only the reviewed fixed regeneration effect family."""

    required = set(
        self_regeneration_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value for value in program.coverage if value in {"regenerate", "cr-115-targets"}
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_mass_destruction_program(
    program: SemanticProgram,
) -> bool:
    """Recognize fixed-set destruction and its closed committed follow-ups."""
    from ..affected_permanents import MISSING_COLOR_SET_MECHANIC
    from ..rules.destruction_result_model import DESTRUCTION_RESULT_MECHANIC

    required = set(
        mass_destruction_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value in {
                    "destroy", "destroy-fixed-set", "cr-115-targets", "regeneration-prohibition", "attached-destruction-set",
                    DESTRUCTION_RESULT_MECHANIC, MISSING_COLOR_SET_MECHANIC,
                }
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_targeted_exile_program(
    program: SemanticProgram,
) -> bool:
    """Recognize closed direct and versioned attached battlefield exile."""

    required = set(
        targeted_exile_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value in {_EXILE_MECHANIC, "cr-115-targets"}
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_targeted_return_to_hand_program(
    program: SemanticProgram,
) -> bool:
    """Recognize only the reviewed direct battlefield return family."""

    required = set(
        targeted_return_to_hand_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value in {"return-to-owner-hand", "cr-115-targets"}
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_targeted_graveyard_return_program(
    program: SemanticProgram,
) -> bool:
    """Recognize only the reviewed own-graveyard card return family."""

    return is_closed_graveyard_return_program(program)


def _is_closed_public_graveyard_card_exile_program(
    program: SemanticProgram,
) -> bool:
    required = set(
        public_graveyard_card_exile_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(
                value
                for value in program.coverage
                if value
                in {"exile", "fixed-public-zone-move", "cr-115-targets"}
            ),
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_public_zone_move_set_program(program: SemanticProgram) -> bool:
    return _node_capabilities_close_program(program, fixed_public_zone_move_set_node_capabilities)


def _is_closed_fixed_control_program(program: SemanticProgram) -> bool:
    return _node_capabilities_close_program(program, resolution_control_node_capabilities)


def _is_closed_fixed_owner_zone_move_program(program: SemanticProgram) -> bool:
    return _node_capabilities_close_program(program, fixed_owner_zone_move_node_capabilities)


def _is_closed_targeted_graveyard_cast_program(program: SemanticProgram) -> bool:
    from ..rules.graveyard_card_targets import targeted_graveyard_cast_node_capabilities
    return _node_capabilities_close_program(program, targeted_graveyard_cast_node_capabilities)


def _is_closed_graveyard_copy_cast_program(program: SemanticProgram) -> bool:
    from ..rules.graveyard_card_targets import graveyard_copy_cast_node_capabilities
    return _node_capabilities_close_program(program, graveyard_copy_cast_node_capabilities)



def _closed_effect_recognizers():
    from ..rules.hand_or_top_reveal import is_closed_hand_or_top_reveal_program
    from ..rules.apnap_counter_attack_truce import is_closed_counter_attack_truce_program
    from ..rules.stack_counter_followup import is_closed_stack_counter_followup_program
    from ..rules.library_order_shapes import is_closed_fixed_library_order_program
    from ..rules.library_result_capability_shapes import is_closed_public_library_piles_program
    from ..rules.fuse_shapes import closed_fused_program
    from ..rules.library_search_rule_shapes import is_closed_library_search_prohibition_program
    from ..rules.next_cast_counter_protection import is_closed_next_cast_protection_program
    from ..rules.land_play_permissions import is_closed_turn_land_plays_program
    from ..rules.chosen_attack_turn import is_closed_chosen_attack_turn_program
    from ..rules.selected_untap_price import is_closed_selected_untap_win_program
    from .nonleaf_effect_closure import (
        _is_closed_fixed_library_selection_program,
        _is_closed_variable_library_selection_program,
        source_and_selection_recognizers,
    )
    from ..rules.crew_capability_shapes import first_crew_draw_runtime_dependencies, is_closed_vehicle_animation_program
    from ..rules.reanimation_counter_allocation import program_dependencies as counter_allocation_dependencies
    from ..rules.linked_vehicle_token import program_dependencies as linked_vehicle_token_dependencies
    from ..rules.voyage_exile import program_dependencies as voyage_exile_dependencies
    from ..rules.vehicle_damage_land_play import program_dependencies as vehicle_damage_access_dependencies
    from ..rules.token_creation_capability_shapes import is_closed_fixed_vehicle_token_program

    return (
        is_closed_vehicle_animation_program,
        first_crew_draw_runtime_dependencies,
        counter_allocation_dependencies,
        linked_vehicle_token_dependencies,
        voyage_exile_dependencies,
        vehicle_damage_access_dependencies,
        is_closed_fixed_vehicle_token_program,
        *source_and_selection_recognizers(),
        is_closed_hand_or_top_reveal_program,
        _is_closed_targeted_graveyard_cast_program,
        _is_closed_graveyard_copy_cast_program,
        closed_fused_program,
        is_closed_library_search_prohibition_program,
        is_closed_next_cast_protection_program,
        is_closed_next_cast_copy_program,
        is_closed_turn_creature_cast_draw_program,
        is_closed_temporary_cast_timing_program,
        is_closed_turn_land_plays_program,
        is_closed_announced_target_set_program,
        is_closed_transmute_program,
        _is_closed_fixed_owner_zone_move_program,
        is_closed_fixed_instruction_program,
        is_closed_selected_untap_win_program,
        is_closed_fixed_bound_discard_program,is_closed_fixed_affected_player_discard_program,
        is_closed_fixed_affected_player_hand_exile_program,
        is_closed_alternative_discard_program,
        is_closed_reanimation_effect_program,
        is_closed_public_quantity_mana_program, is_closed_whole_hand_discard_program, _is_closed_fixed_control_program, is_closed_scheduled_player_program, is_closed_target_characteristic_set_program,
        is_closed_fixed_modal_program,
        is_closed_additional_beginning_program,
        is_closed_additional_end_step_program,
        is_closed_fixed_effect_payment_program,
        is_closed_stack_controller_payment_program,
        is_closed_stack_counter_followup_program,
        _is_closed_declared_amount_program,
        _is_closed_public_query_amount_program,
        _is_closed_fixed_creature_power_damage_program,
        _is_closed_fixed_damage_program, is_closed_fixed_next_turn_draw_program, is_closed_source_transform_program, is_closed_enlist_reflexive_program, is_closed_fixed_resolution_mana_program,
        _is_closed_fixed_draw_program,
        _is_closed_fixed_mill_program,is_closed_fixed_event_player_result_program,
        is_closed_counter_attack_truce_program,
        is_closed_event_player_sacrifice_program,
        is_closed_champion_program,
        is_closed_fixed_impulse_access_program,
        _is_closed_fixed_library_search_program,
        _is_closed_fixed_type_to_hand_search_program,
        _is_closed_fixed_life_program,
        _is_closed_fixed_library_selection_program,
        _is_closed_variable_library_selection_program,
        _is_closed_fixed_hand_inspection_program,
        _is_closed_fixed_scry_program,
        is_closed_fixed_library_order_program,
        is_closed_public_library_piles_program,
        _is_closed_fixed_surveil_program,
        _is_closed_fixed_token_creation_program,
        is_closed_fixed_prevention_program,
        is_closed_fixed_effect_clause_sequence_program,
        _is_closed_composed_effect_program,
        _is_closed_fixed_controller_effect_sequence_program,
        _is_closed_fixed_counter_controller_effect_sequence_program,
        _is_closed_single_explore_program, is_closed_reconfigure_program,
        _is_closed_single_proliferate_program,
        _is_closed_fixed_counter_placement_program,
        _is_closed_fixed_counter_removal_program,
        _is_closed_all_counter_removal_program,
        _is_closed_fixed_counter_placement_batch_program,
        _is_closed_fixed_counter_placement_group_program,
        _is_closed_fixed_self_counter_keyword_action_program,
        _is_closed_fixed_bolster_program,
        _is_closed_fixed_amass_program,
        _is_closed_fixed_target_characteristics_program,
        is_closed_resolution_characteristic_program,
        _is_closed_temporary_target_interaction_program,
        is_closed_source_keyword_choice_program,
        is_closed_source_protection_program,
        _is_closed_fixed_source_characteristics_program,
        _is_closed_temporary_declaration_restriction_program,
        _is_closed_fixed_target_effect_sequence_program,
        _is_closed_fixed_source_effect_sequence_program,
        _is_closed_fixed_counter_placement_set_program,
        _is_closed_fixed_counter_placement_target_set_program,
        is_closed_fixed_homogeneous_target_set_program,
        _is_closed_fixed_player_counter_placement_program,
        _is_closed_fixed_life_cumulative_upkeep_program,
        _is_closed_fixed_mana_cumulative_upkeep_program,
        _is_closed_fixed_echo_program,
        _is_closed_targeted_counter_program,
        _is_closed_targeted_destruction_program,
        _is_closed_self_regeneration_program,
        _is_closed_mass_destruction_program,
        _is_closed_targeted_exile_program,
        _is_closed_targeted_return_to_hand_program,
        is_closed_chosen_attack_turn_program,
        is_closed_upkeep_game_win_program,
        _is_closed_targeted_graveyard_return_program,
        _is_closed_public_graveyard_card_exile_program,
        _is_closed_fixed_public_zone_move_set_program,
        is_closed_death_exile_return_program,
        _is_closed_targeted_tap_state_program,
    )


def _is_closed_declared_amount_program(program: SemanticProgram) -> bool:
    return is_closed_declared_amount_program(program, required_dependencies=capability_dependencies_for_node(
        effects=program.effects, target_schema=program.target_schema,
        mechanic_ids=program.coverage, cost_schema=program.cost_schema), is_fixed_program=_is_closed_effect_program)


def _is_closed_public_query_amount_program(program: SemanticProgram) -> bool:
    """Refine existing fixed effect shapes without treating a scalar as prose."""

    if not set(AMOUNT_MECHANIC_CAPABILITIES).intersection(program.coverage):
        return False
    return public_query_amount_program_is_closed(
        program,
        required_dependencies=capability_dependencies_for_node(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
            cost_schema=program.cost_schema,
        )
    )


def _is_closed_effect_program(program: SemanticProgram) -> bool:
    """Return whether a reviewed capability-shaped effect owns execution."""
    from .nonleaf_effect_closure import direct_effect_program_is_closed, effect_program_is_closed
    from ..rules.artifact_search_exchange import artifact_search_exchange_program_dependencies

    from ..rules.paired_token_creators import is_closed_paired_token_program

    from ..rules.unpaid_creature_entry import is_closed_graveyard_copy_program

    if is_closed_paired_token_program(program) or is_closed_graveyard_copy_program(program):
        return True
    try:
        exchange_dependencies = artifact_search_exchange_program_dependencies(program)
    except ValueError:
        return False
    if exchange_dependencies:
        return set(exchange_dependencies) <= set(program.capability_dependencies)
    if direct_effect_program_is_closed(program):
        return True
    return effect_program_is_closed(program,recognizers=_closed_effect_recognizers(),
        recursive_is_closed=_is_closed_effect_program,composed_is_closed=is_closed_composed_spell_effect_program)


def generated_programs(
    db: CardDatabase,
    record: CardRecord,
    *,
    trust_level: str = "provisional",
    trusted_mechanics: Iterable[str] = (),
    capability_registry: CapabilityRegistry | None = None,
    capability_profile: str = "traditional",
    has_rules_derived_trust_carrier: bool = False,
) -> list[SemanticProgram]:
    """Lower exact Oracle IR nodes into the generic effect DSL."""

    # Imported lazily so oracle_ir can retain its stable public compatibility
    # functions without creating a module-initialization cycle.
    from ..oracle_ir import compile_oracle_card

    ir = compile_oracle_card(
        record,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    return _generated_programs_from_ir(
        db, record, ir,
        trust_level=trust_level,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        has_rules_derived_trust_carrier=has_rules_derived_trust_carrier,
    )


def _generated_programs_from_ir(
    db: CardDatabase,
    record: CardRecord,
    ir: OracleCardIR,
    *,
    trust_level: str,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    has_rules_derived_trust_carrier: bool,
) -> list[SemanticProgram]:
    """Lower the invocation's compiled IR through the existing trust boundary."""
    from ..oracle_ir import ORACLE_COMPILER_VERSION

    def is_independently_exact(node: Any) -> bool:
        if node.exact:
            return True
        if not _independently_exact_protection_handler(node):
            return False
        return capability_registry is None or capability_registry.closure(
            node.capability_dependencies,
            profile=capability_profile,
        ).trusted

    _validate_generated_program_trust(
        ir,
        trust_level=trust_level,
        has_rules_derived_trust_carrier=has_rules_derived_trust_carrier,
        is_independently_exact=is_independently_exact,
    )
    rulings_hash = rulings_source_hash(db, record)
    programs = programs_from_generated_ir(
        record=record, ir=ir, rulings_hash=rulings_hash, authored_by=ORACLE_COMPILER_VERSION,
        trust_level=trust_level, capability_registry=capability_registry, capability_profile=capability_profile,
        generated_ability_id=_generated_ability_id, is_static_declaration=_generated_static_declaration,
        is_independently_exact=is_independently_exact,
        represented_mechanics_for=lambda node: (
            capability_covered_mechanics(node.capability_dependencies)
            if trust_level == "trusted" and not node.exact and _independently_exact_protection_handler(node)
            else node.mechanics
        ),
        generated_coverage=_generated_coverage,
    )
    return list(
        with_compiled_activated_ability_catalog(
            record, preserve_face_transform_programs(programs), ir=ir, rulings_hash=rulings_hash,
            authored_by=ORACLE_COMPILER_VERSION,
            capability_registry=capability_registry, capability_profile=capability_profile,
        )
    )


def _serialized_effect_proof(program: SemanticProgram) -> str | None:
    if type(program) is not SemanticProgram:
        return None
    try:
        return stable_json(program.to_dict())
    except (TypeError, ValueError, RecursionError):
        return None


def _reported_effect_is_closed(
    program: SemanticProgram, checked_effects: Mapping[str, str],
) -> bool:
    earlier = checked_effects.get(program.key)
    return (
        earlier is not None and _serialized_effect_proof(program) == earlier
    ) or _is_closed_effect_program(program)


def _trusted_program_is_requested(
    program: SemanticProgram,
    *,
    promotable_effect_keys: set[str],
    promote_exact_trigger_programs: bool,
    promote_exact_effect_programs: bool,
    promote_exact_capability_declarations: bool,
    checked_effects: dict[str, str],
) -> bool:
    if _has_executable_runtime_handler(program):
        return True
    if (
        promote_exact_effect_programs
        and program.key in promotable_effect_keys
        and _is_closed_effect_program(program)
        and program.ability_id.startswith(("spell:", "ability:"))
    ):
        payload = _serialized_effect_proof(program)
        if payload is not None:
            checked_effects[program.key] = payload
        return True
    return bool(
        (
            promote_exact_trigger_programs
            and program.ability_id.startswith("trigger:")
        )
        or (
            promote_exact_capability_declarations
            and program.ability_id.startswith("static:")
            and program.capability_dependencies
        )
    )


def _trusted_generated_programs(
    lower_programs: Callable[..., list[SemanticProgram]],
    *,
    provisional_programs: list[SemanticProgram],
    promotable_effect_keys: set[str],
    trust_level: str,
    capability_registry: CapabilityRegistry | None,
    promote_exact_runtime_handlers: bool,
    promote_exact_trigger_programs: bool,
    promote_exact_effect_programs: bool,
    promote_exact_capability_declarations: bool,
    checked_effects: dict[str, str],
) -> dict[str, SemanticProgram]:
    promotion_requested = any(
        (
            promote_exact_runtime_handlers,
            promote_exact_trigger_programs,
            promote_exact_effect_programs,
            promote_exact_capability_declarations,
        )
    )
    candidate_exists = bool(
        promote_exact_trigger_programs
        and any(
            program.ability_id.startswith("trigger:")
            for program in provisional_programs
        )
        or any(
            _has_executable_runtime_handler(program)
            for program in provisional_programs
        )
        or (
            promote_exact_effect_programs
            and promotable_effect_keys
        )
        or (
            promote_exact_capability_declarations
            and any(
                program.ability_id.startswith("static:")
                and program.capability_dependencies
                for program in provisional_programs
            )
        )
    )
    if (
        not promotion_requested
        or trust_level != "provisional"
        or capability_registry is None
        or not candidate_exists
    ):
        return {}
    try:
        candidates = lower_programs(trust_level="trusted")
    except ValueError as exc:
        if "cannot be promoted to trusted generated semantics" not in str(exc):
            raise
        return {}
    return {
        program.key: program
        for program in candidates
        if _trusted_program_is_requested(
            program,
            promotable_effect_keys=promotable_effect_keys,
            promote_exact_trigger_programs=promote_exact_trigger_programs,
            promote_exact_effect_programs=(
                promote_exact_effect_programs
            ),
            promote_exact_capability_declarations=(
                promote_exact_capability_declarations
            ),
            checked_effects=checked_effects,
        )
    }


def _augment_existing_activation_catalog(registry, record, existing_programs, provisional_programs):
    augmented = with_activated_ability_catalog(record, existing_programs, reference_programs=provisional_programs)
    for existing, candidate in zip(existing_programs, augmented, strict=True):
        if existing.to_dict() != candidate.to_dict():
            registry.put(candidate)


def _generated_registration_roster(
    db: CardDatabase,
    records: Iterable[CardRecord],
    named_records: list[CardRecord],
) -> Iterable[CardRecord]:
    """Visit meld-expanded inputs before pending named-copy records."""
    from itertools import chain
    from ..meld_model import related_meld_records

    return chain(related_meld_records(db, records), named_records)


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
    from ..oracle_ir import ORACLE_COMPILER_VERSION, compile_oracle_card
    from ..rules.named_card_copy import catalog_records as named_copy_records, is_closed_named_copy_program

    generated = 0
    skipped_existing = 0
    promoted_runtime_handlers = 0
    promoted_exact_programs = 0
    promoted_exact_effect_programs = 0
    promoted_exact_fixed_damage_programs = 0
    promoted_exact_fixed_draw_programs = 0
    generation_parameters = dict(
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    cards_seen: set[str] = set()
    named_records = []
    for record in _generated_registration_roster(db, records, named_records):
        if record.oracle_id in cards_seen:
            continue
        cards_seen.add(record.oracle_id)
        ir = None
        # Custom mechanic iterables retain their original consumption order.
        if type(trusted_mechanics) is tuple and not trusted_mechanics:
            ir = compile_oracle_card(record, **generation_parameters)
            if compiled_oracle_irs is not None:
                compiled_oracle_irs[record.oracle_id] = (record, deepcopy(ir))
            lower_programs = partial(
                _generated_programs_from_ir, db, record, ir,
                has_rules_derived_trust_carrier=False, **generation_parameters,
            )
        else:
            lower_programs = partial(
                generated_programs, db, record,
                trusted_mechanics=trusted_mechanics, **generation_parameters,
            )
        provisional_programs = lower_programs(trust_level=trust_level)
        if not named_records and any(is_closed_named_copy_program(program) for program in provisional_programs):
            named_records.extend(named_copy_records(db))
        existing_programs = registry.programs_for_oracle(record.oracle_id)
        if (not provisional_programs and not existing_programs and ir is not None
                and capability_registry is not None and promote_exact_capability_declarations):
            from ..card_programs.adapters import retain_rules_only_card_program

            retain_rules_only_card_program(db, record, ir, registry, **generation_parameters)
        _augment_existing_activation_catalog(registry, record, existing_programs, provisional_programs)
        program_key_counts = Counter(
            program.key for program in provisional_programs
        )
        promotable_effect_keys = {
            program.key
            for program in provisional_programs
            if program_key_counts[program.key] == 1
            and program.ability_id.startswith(("spell:", "ability:"))
            and _is_closed_effect_program(program)
        }
        checked_effects: dict[str, str] = {}
        trusted_programs = _trusted_generated_programs(
            lower_programs,
            provisional_programs=provisional_programs,
            promotable_effect_keys=promotable_effect_keys,
            trust_level=trust_level,
            capability_registry=capability_registry,
            promote_exact_runtime_handlers=promote_exact_runtime_handlers,
            promote_exact_trigger_programs=promote_exact_trigger_programs,
            promote_exact_effect_programs=promote_exact_effect_programs,
            promote_exact_capability_declarations=promote_exact_capability_declarations,
            checked_effects=checked_effects,
        )
        runtime_programs = tuple(
            trusted_programs.get(provisional.key, provisional)
            for provisional in provisional_programs
        )
        retire_reviewed_programs(record,runtime_programs,registry,
            capability_registry=capability_registry,capability_profile=capability_profile)
        for provisional, program in zip(
            provisional_programs,
            runtime_programs,
            strict=True,
        ):
            if registry.get(program.key) is not None:
                skipped_existing += 1
                continue
            if catalog_carrier_is_shadowed(
                record,
                program,
                registry.programs_for_oracle(record.oracle_id),
            ):
                skipped_existing += 1
                continue
            if _generated_runtime_program_is_shadowed(
                program,
                registry.programs_for_oracle(record.oracle_id),
            ):
                # Reviewed event handlers take precedence. Trigger program
                # keys are author-defined, so key equality alone cannot detect
                # that a reviewed pack already owns this event family.
                skipped_existing += 1
                continue
            if program is not provisional:
                promoted_exact_programs += 1
                if _has_executable_runtime_handler(program):
                    promoted_runtime_handlers += 1
                if (
                    program.key in promotable_effect_keys
                    and _reported_effect_is_closed(program, checked_effects)
                    and program.ability_id.startswith(
                        ("spell:", "ability:")
                    )
                ):
                    promoted_exact_effect_programs += 1
                    if _is_closed_fixed_damage_program(program):
                        promoted_exact_fixed_damage_programs += 1
                    if _is_closed_fixed_draw_program(program):
                        promoted_exact_fixed_draw_programs += 1
            registry.put(program)
            generated += 1
    return {
        "cards_considered": len(cards_seen),
        "programs_generated": generated,
        "programs_skipped_existing": skipped_existing,
        "runtime_handlers_promoted": promoted_runtime_handlers,
        "exact_programs_promoted": promoted_exact_programs,
        "exact_effect_programs_promoted": promoted_exact_effect_programs,
        "exact_fixed_damage_programs_promoted": (
            promoted_exact_fixed_damage_programs
        ),
        "exact_fixed_draw_programs_promoted": (
            promoted_exact_fixed_draw_programs
        ),
        "trust_level": trust_level,
        "compiler_version": ORACLE_COMPILER_VERSION,
        "capability_registry_fingerprint": (
            capability_registry.fingerprint
            if capability_registry is not None
            else None
        ),
        "capability_profile": (
            capability_profile if capability_registry is not None else None
        ),
    }

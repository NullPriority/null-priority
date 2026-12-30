from __future__ import annotations

"""Read-only typed result-source information prepared by trigger orchestration."""

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..ability_source_information import retains_original_source_tap_status
from ..attachment_references import (
    ATTACHMENT_INFORMATION_VERSION,
    SourceAttachmentSnapshot,
    attachment_information_capabilities,
    capture_last_known_attachment_snapshot,
    capture_source_attachment_snapshot,
    required_attachment_relation,
)
from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
    FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
    FixedPublicStateConditionKind,
    FixedPublicStateConditionSpec,
)
from ..continuous_effect_model import ContinuousObjectIdentity
from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from ..replacement.immutable import FrozenMap
from .optional_counter_capability_shapes import opponent_damage_to_controller_condition

from ..creature_power_damage import capture_creature_power_damage_source_lki
from ..creature_power_damage_model import CREATURE_POWER_DAMAGE_LKI_CONTEXT


if TYPE_CHECKING:
    from ..model import CardInstance
    from ..semantics import SemanticProgram


def _trigger_attachment_payload(program: SemanticProgram):
    from .attached_greatest_power_condition import attached_greatest_power_event_condition

    from ..attachment_references import AttachmentReferenceKind, AttachmentReferenceSpec
    from ..bounded_hand_cast_model import is_equipped_damage_hand_cast_effect
    from ..extra_combat_model import EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_CAPABILITY

    condition = attached_greatest_power_event_condition(program.event_condition)
    if condition is not None:
        return (*program.effects, condition.to_dict())
    if (EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_CAPABILITY in program.capability_dependencies
            or any(is_equipped_damage_hand_cast_effect(effect) for effect in program.effects)):
        attachment = AttachmentReferenceSpec(AttachmentReferenceKind.EQUIPPED, "creature")
        return (*program.effects, attachment.to_dict())
    return program.effects


def _trigger_attachment_snapshot(
    cards: Mapping[str, CardInstance],
    source: CardInstance,
    program: SemanticProgram,
) -> SourceAttachmentSnapshot | None:
    relation = required_attachment_relation(_trigger_attachment_payload(program))
    if source.attached_to and any(effect.get("amount") == "original_attacker_power" for effect in program.effects):
        from ..attachment_references import AttachmentReferenceKind

        relation = AttachmentReferenceKind.EQUIPPED
    if relation is None:
        return None
    if cards.get(source.object_id) is source:
        return capture_source_attachment_snapshot(cards, source, relation)
    attached = cards.get(source.attached_to or "")
    return capture_last_known_attachment_snapshot(
        cards,
        source,
        relation,
        source_logical_object_id=source.logical_object_id,
        attached_to_ref=attached.ref if attached is not None else None,
    )


def _versioned_attachment_information(program: SemanticProgram) -> dict[str, int]:
    if attachment_information_capabilities(_trigger_attachment_payload(program)):
        return {ATTACHMENT_INFORMATION_VERSION: 1}
    return {}


def trigger_attachment_context(
    cards: Mapping[str, CardInstance],
    source: CardInstance,
    program: SemanticProgram,
) -> dict[str, Any]:
    """Capture current or last-known attachment and designation information for a trigger."""
    from ..attachment_source_return import attachment_source_return_context
    from ..designation_prevention import (
        DESIGNATION_INFORMATION_FIELD,
        capture_program_designation_information,
    )

    designation = capture_program_designation_information(source, program)
    extra = {DESIGNATION_INFORMATION_FIELD: designation} if designation is not None else {}
    extra.update(attachment_source_return_context(source, program))
    snapshot = _trigger_attachment_snapshot(cards, source, program)
    if snapshot is None:
        return {"source_logical_object_id": source.logical_object_id, **extra}

    from .attachment_controller_information import capture_attachment_controller_context

    return {
        "source_logical_object_id": snapshot.source.logical_object_id,
        "source_attachment_snapshot": snapshot.to_dict(),
        **_versioned_attachment_information(program),
        **capture_attachment_controller_context(cards, program, snapshot),
        **extra,
    }


def _collect_entry_and_death_source_information(
    host, *, source, program, event, stack_context, occurrence_context, source_characteristics,
):
    from .entry_x_graveyard_target import entry_x_graveyard_trigger_context
    from .entry_x_support import entry_x_support_trigger_context

    from .death_counter_shuffle import death_counter_shuffle_context
    from .owner_library_position_shapes import end_step_source_owner_shuffle_context
    from .kicked_artifact_entry import kicked_artifact_entry_trigger_context
    from .enchanted_departure_events import enchanted_departure_observer_context
    from .opposing_death_delayed_return import opposing_death_observer_context
    from .linked_death_token_copy import linked_death_token_leave_context

    from .linked_graveyard_mana import linked_graveyard_mana_source_context

    from .committed_nonland_mill import committed_mill_target_context

    from .cast_name_graveyard_returns import capture_cast_name_graveyard_return

    from .entrant_power_branch import original_entry_counter_source_power

    from .source_equipment_quantity import source_equipment_trigger_context
    from .p2_b1_w06 import capture_mirko_lki_power
    from ..semantic_runtime.combat_triggers_11_runtime import capture_taggerdy_lki_power
    from ..semantic_runtime.combat_triggers_12_runtime import capture_nacatl_copy_snapshot

    result = entry_x_graveyard_trigger_context(program, source, stack_context)
    result.update(capture_mirko_lki_power(host, source, program, source_characteristics))
    result.update(capture_taggerdy_lki_power(host, source, program, source_characteristics))
    result.update(capture_nacatl_copy_snapshot(host, source, program, source_characteristics))
    from .animate_land_source_power import capture_animate_land_source_lki
    result.update(capture_animate_land_source_lki(host, source, program, source_characteristics))
    result.update(source_equipment_trigger_context(program, source, event))
    result.update(original_entry_counter_source_power(program, source))
    result.update(linked_graveyard_mana_source_context(source, program, event))
    result.update(committed_mill_target_context(program, event, occurrence_context))
    result.update(capture_cast_name_graveyard_return(host, program, event, stack_context))
    result.update(kicked_artifact_entry_trigger_context(program, source, stack_context))
    from .manifest_shapes import death_manifest_context

    from .linked_play_damage import source_context as linked_play_source_context

    result.update(linked_play_source_context(program, source))
    result.update(death_manifest_context(source, program, event, occurrence_context))
    result.update(death_counter_shuffle_context(source, program, event, occurrence_context))
    from .dies_distribute_source_counters import capture_dies_distribute_source_counters_context
    result.update(capture_dies_distribute_source_counters_context(source, program, event, occurrence_context))
    from .etb_counter_on_convoke_payers import capture_etb_convoke_payers_context
    result.update(capture_etb_convoke_payers_context(source, program, event, occurrence_context))
    from .dies_create_token_triggers import capture_dies_create_token_source_context
    result.update(capture_dies_create_token_source_context(source, program, event, occurrence_context))
    from .etb_divided_damage_per_controller_power import capture_etb_divided_damage_source_context
    result.update(capture_etb_divided_damage_source_context(host, source, program, event, source_characteristics))
    result.update(end_step_source_owner_shuffle_context(source, program))
    result.update(entry_x_support_trigger_context(program, source, stack_context))
    result.update(enchanted_departure_observer_context(source, program, event, occurrence_context))
    from .enchanted_death_lesser_mv_hand import capture_enchanted_death_context

    result.update(capture_enchanted_death_context(source, program, event, occurrence_context))
    result.update(opposing_death_observer_context(source, program))
    result.update(linked_death_token_leave_context(source, program, event, occurrence_context))
    from .event_subscriptions import (
        OLDER_SOURCE_END_STEP_RETURN_CAPABILITY, ORIGINAL_SOURCE_ENTRY_TURN, older_source_end_step_return_dependencies,
    )

    if OLDER_SOURCE_END_STEP_RETURN_CAPABILITY in program.capability_dependencies:
        older_source_end_step_return_dependencies(program)
        entry_turn = source.entered_battlefield_turn_sequence
        if (event != "step.begin" or source.zone != "battlefield"
                or type(entry_turn) is not int or not 0 <= entry_turn < host.state.turn_sequence):
            raise ValueError("The older source return requires its original committed entry turn")
        result["source_logical_object_id"] = source.logical_object_id
        result[ORIGINAL_SOURCE_ENTRY_TURN] = entry_turn
    from .upkeep_game_win import source_counter_upkeep_win_context

    result.update(source_counter_upkeep_win_context(source, program))
    return result


def _collect_spell_cast_copy_source_information(
    host, result, *, source, program, event, stack_context, occurrence_context, source_characteristics, active_zone,
):
    from ..phasing_model import phase_out_effect, source_entry_phase_out_effect
    from ..extra_combat_model import uses_other_creature_extra_combat
    from .source_counter_distribution import uses_source_counter_distribution

    if (tuple(program.effects) in ((phase_out_effect(),), (source_entry_phase_out_effect(),))
            or any(uses_source_counter_distribution(effect) or uses_other_creature_extra_combat(effect)
                   for effect in program.effects)):
        result["source_logical_object_id"] = source.logical_object_id
    from .gravestorm import GRAVESTORM_FIELD, gravestorm_program_dependencies, capture_gravestorm_cast_source
    if any(GRAVESTORM_FIELD in effect for effect in program.effects):
        if event != 'spell.cast' or active_zone != 'stack':
            raise ValueError('Gravestorm requires its source spell cast')
        gravestorm_program_dependencies(program)
        from ..event_spell_copy_model import EVENT_SPELL_COPY_CONTEXT
        result[EVENT_SPELL_COPY_CONTEXT] = capture_gravestorm_cast_source(host,source,stack_context).to_dict()
    from .all_kind_counter_shapes import (
        COUNTER_KINDS_CAST_COPY_FIELD,
        capture_counter_kinds_cast_copy_source,
        counter_kinds_cast_copy_program_dependencies,
    )
    if any(COUNTER_KINDS_CAST_COPY_FIELD in effect for effect in program.effects):
        if event != 'spell.cast' or active_zone != 'stack':
            raise ValueError('Counter-kind cast copy requires its source spell cast')
        counter_kinds_cast_copy_program_dependencies(program)
        from ..event_spell_copy_model import EVENT_SPELL_COPY_CONTEXT
        result[EVENT_SPELL_COPY_CONTEXT] = capture_counter_kinds_cast_copy_source(host, source, stack_context).to_dict()
    from .demonstrate import DEMONSTRATE_FIELD, demonstrate_program_dependencies, capture_demonstrate_cast_source
    if any(DEMONSTRATE_FIELD in effect for effect in program.effects):
        if event != 'spell.cast' or active_zone != 'stack':
            raise ValueError('Demonstrate requires its source spell cast')
        demonstrate_program_dependencies(program)
        from ..event_spell_copy_model import EVENT_SPELL_COPY_CONTEXT
        result[EVENT_SPELL_COPY_CONTEXT] = capture_demonstrate_cast_source(host,source,stack_context).to_dict()
    from .ripple import RIPPLE_FIELD,RIPPLE_CAST_CONTEXT,ripple_program_dependencies,capture_ripple_cast_snapshot
    if any(RIPPLE_FIELD in effect for effect in program.effects):
        if event!='spell.cast' or active_zone!='stack':raise ValueError('Ripple source capture requires its actual spell cast')
        ripple_program_dependencies(program)
        result[RIPPLE_CAST_CONTEXT]=capture_ripple_cast_snapshot(host,source,stack_context,
            characteristics=source_characteristics).to_dict()
    from .revealed_library_cast import (
        MANA_VALUE_CAST_CONTEXT, MANA_VALUE_CAST_FIELD, capture_hand_cast_reveal_snapshot,
        uses_attacking_power_library_look, uses_odd_library_cast,
        mana_value_cast_program_dependencies,
    )
    if any(MANA_VALUE_CAST_FIELD in effect and not uses_attacking_power_library_look(effect)
           and not uses_odd_library_cast(effect)
           for effect in program.effects):
        mana_value_cast_program_dependencies(program)
        result[MANA_VALUE_CAST_CONTEXT] = capture_hand_cast_reveal_snapshot(occurrence_context, source.controller).to_dict()
    source_lki = capture_creature_power_damage_source_lki(
        host,
        source,
        program.effects,
        characteristics=source_characteristics,
    )
    if source_lki is not None:
        result[CREATURE_POWER_DAMAGE_LKI_CONTEXT] = source_lki
    from ..scalar_effect_amounts import scalar_source_context
    result.update(scalar_source_context(host, source, program.effects, characteristics=source_characteristics))
    from .increment_condition import paid_cast_power_trigger_context

    result.update(paid_cast_power_trigger_context(host, source, program, event, occurrence_context))
    if event == "spell.cast":
        from .spell_cast_events import shortfall_trigger_context

        result.update(shortfall_trigger_context(program, event, occurrence_context, source.controller))
        from .cast_coin_bounce_or_copy import capture_cast_coin_copy_context

        result.update(capture_cast_coin_copy_context(host, program, event, occurrence_context))


def _collect_targeting_and_event_source_information(
    host, result, *, source, program, event, stack_context, occurrence_context, source_characteristics, active_zone,
):
    from ..target_source import capture_targeting_source, TARGETING_SOURCE_CONTEXT
    from ..ability_source_information import complete_ability_source_information
    from ..fixed_token_production import uses_source_bound_populate
    from .endure_model import ENDURE_CAPABILITY
    source_bound_populate = any(uses_source_bound_populate(effect) for effect in program.effects)
    if source_bound_populate:
        result["source_logical_object_id"] = source.logical_object_id
    if (program.target_schema or source_bound_populate or complete_ability_source_information(host.state)
            or ENDURE_CAPABILITY in program.capability_dependencies):
        result[TARGETING_SOURCE_CONTEXT] = capture_targeting_source(
            host, source, characteristics=source_characteristics, zone=active_zone,
        ).to_dict()
    from .stack_damage_sources import fixed_damage_source_context
    result.update(fixed_damage_source_context(host, source, (program.effects, program.target_schema), characteristics=source_characteristics))
    from .combat_damage_entry_history import combat_damage_entry_trigger_context
    from .event_damage_sources import event_damage_source_context
    result.update(combat_damage_entry_trigger_context(program, event, occurrence_context))
    # A dealt occurrence's source is the dealer. Stack source identity names the observing permanent.
    dealer_context = occurrence_context if event == "damage.dealt" else {**stack_context, **result}
    result.update(event_damage_source_context(host, program, event, dealer_context))
    from .combat_recipient_goad import capture_equipment_combat_recipient
    result.update(capture_equipment_combat_recipient(host, source, program, event, occurrence_context))
    from .sorcerer_class_cast_damage import capture as capture_cast_damage_source
    result.update(capture_cast_damage_source(host,program,event,occurrence_context))
    from ..token_copy_references import copy_source_context
    result.update(copy_source_context(host, source, program.effects))
    from .source_charge_life_totals import source_charge_life_trigger_context
    from .opposing_owner_entry_life import graveyard_quest_source_context

    result.update(source_charge_life_trigger_context(source, program))
    result.update(graveyard_quest_source_context(source, program))
    from .linked_exile_return_shapes import counter_end_step_blink_source_context

    result.update(counter_end_step_blink_source_context(source, program))
    from .trigger_counter_sources import capture
    result.update(capture(host, source, program))
    result.update(original_source_tap_context(host.state, source, program))
    from .tap_state_capability_shapes import is_source_untap_counter_sequence

    if event in {"permanent.tap", "permanent.untap"} and is_source_untap_counter_sequence(
        program.effects, program.target_schema,
    ):
        result["source_logical_object_id"] = source.logical_object_id
    from .any_number_sacrifice import ANY_NUMBER_SACRIFICE_FIELD
    if any(ANY_NUMBER_SACRIFICE_FIELD in effect and effect.get("exclude_ref") == "$source.zone_object"
           for effect in program.effects):
        result["source_logical_object_id"] = source.logical_object_id


def trigger_result_source_information(host, *, source, program, event, stack_context, occurrence_context,
        source_characteristics, active_zone):
    """Collect typed result-source information after the occurrence has been sealed."""
    result = _collect_entry_and_death_source_information(
        host,
        source=source,
        program=program,
        event=event,
        stack_context=stack_context,
        occurrence_context=occurrence_context,
        source_characteristics=source_characteristics,
    )
    _collect_spell_cast_copy_source_information(
        host,
        result,
        source=source,
        program=program,
        event=event,
        stack_context=stack_context,
        occurrence_context=occurrence_context,
        source_characteristics=source_characteristics,
        active_zone=active_zone,
    )
    _collect_targeting_and_event_source_information(
        host,
        result,
        source=source,
        program=program,
        event=event,
        stack_context=stack_context,
        occurrence_context=occurrence_context,
        source_characteristics=source_characteristics,
        active_zone=active_zone,
    )
    return result


def trigger_public_predicate_value(host, field, *, source, context):
    from .experience_casts import FIELD as EXPERIENCE_CAST_THRESHOLD, cast_exceeds_experience

    if field == "played_land":
        from .unplayed_opponent_land_entry import is_played_land_entry_context

        return is_played_land_entry_context(context)
    if field == "source_controller_is_active_player":
        return source.controller == host.state.active_player
    if field == "defender_is_source_opponent":
        defender = context.get("defender")
        if type(defender) is not str or defender not in host.state.players:
            return False
        from ..team import TeamLedger

        return TeamLedger.read(host.state).are_opponents(source.controller, defender)
    if field == "source_is_tapped":
        return bool(getattr(source, "tapped", False)) and not getattr(source, "phased_out", False)
    if field == "player_is_source_opponent":
        player = context.get("player")
        if type(player) is not str or player not in host.state.players:
            return False
        from ..team import TeamLedger

        reference = context.get("intervening_condition_controller") or source.controller
        return TeamLedger.read(host.state).are_opponents(reference, player)
    if field == EXPERIENCE_CAST_THRESHOLD:
        return cast_exceeds_experience(host, source, context)
    return damage_history_condition_value(host, field, source=source, context=context)


def damage_history_condition_value(host, field, *, source, context):
    """Resolve the closed damage-history qualifiers for normalized triggers."""
    from ..errors import GameRuleError
    from ..source_damage_death import SOURCE_DAMAGE_DEATH_FIELD, source_damage_death_matches
    from .combat_damage_entry_history import COMBAT_DAMAGE_ENTRY_FIELD, combat_damage_dealer_entered_this_turn

    if field == SOURCE_DAMAGE_DEATH_FIELD:
        return source_damage_death_matches(host, source, context)
    if field != COMBAT_DAMAGE_ENTRY_FIELD:
        return None
    try:
        return combat_damage_dealer_entered_this_turn(host.state, context)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc


UNTAPPED_DAMAGE_DRAW_VARIANT = "opponent_damage_untapped_source_draw"
UNTAPPED_DAMAGE_DRAW_TEMPLATE = "fixed-counter-opponent-damage-untapped-source-draw-v1"
UNTAPPED_DAMAGE_DRAW_COVERAGE = "original_untapped_damage_draw_v1"
_LEGACY_DAMAGE_SOURCE_STATUS = "untapped_damage_source_status"
_ORIGINAL_SOURCE_STATUS = "original_source_tap_status"


def _source_status_field(state):
    if retains_original_source_tap_status(state):
        return _ORIGINAL_SOURCE_STATUS
    return _LEGACY_DAMAGE_SOURCE_STATUS


def untapped_damage_source_condition():
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY, schema_version=2,
        predicate=ObjectQuerySpec(zones=("battlefield",), state_predicate=PermanentStatePredicateSpec(tapped=False)),
    )


def _untapped_condition_atom():
    return {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "truthy", "value": True,
            "condition": untapped_damage_source_condition().to_dict()}


_DRAW_STEP_UNTAPPED_CONDITION = FrozenMap({"all": [
    {"all": [{"field": "step", "op": "eq", "value": "draw"}]},
    _untapped_condition_atom(),
]})


def _event_condition():
    return {"all": [opponent_damage_to_controller_condition(), _untapped_condition_atom()]}


def uses_untapped_damage_source(program):
    template = UNTAPPED_DAMAGE_DRAW_TEMPLATE.replace("fixed-counter-", "fixed-typed-effect-", 1)
    return (UNTAPPED_DAMAGE_DRAW_COVERAGE in program.coverage
            or template in str(program.provenance.get("template_id") or "").split("+"))


def untapped_damage_draw_runtime_dependencies(program):
    marked = uses_untapped_damage_source(program)
    if not marked and program.event != "damage.dealt":
        return ()
    condition = isinstance(program.event_condition, Mapping) and FrozenMap(program.event_condition) == FrozenMap(_event_condition())
    if not marked and not condition:
        return ()
    expected = FrozenMap({"op": "offer_optional_effect", "player": "$controller", "effects": [
        {"op": "draw", "player": "$controller", "count": 1, "private": True},
    ]})
    required_coverage = {CURRENT_ABILITY_FRAGMENT_COVERAGE, FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
                         UNTAPPED_DAMAGE_DRAW_COVERAGE, "intervening_condition"}
    if (
        (program.event, program.active_zone) != ("damage.dealt", "battlefield") or not condition
        or program.target_schema is not None or program.cost_schema is not None or program.handlers
        or not required_coverage <= set(program.coverage) or "one_or_more_event_batch" in program.coverage
        or len(program.effects) != 1 or FrozenMap(program.effects[0]) != expected
    ):
        raise ValueError("An untapped damage draw requires its original source, opposing dealer and optional private draw")
    child, = program.effects[0]["effects"]
    if type(child["count"]) is not int or child["private"] is not True:
        raise ValueError("An untapped damage draw requires one private card")
    return ("trigger.event.normalized_damage", "trigger.condition.fixed_public_state",
            "effect.choice.optional_fixed", "zone.draw.library_to_hand", "trigger.placement.apnap")


TAPPED_DRAW_SOURCE_DAMAGE_CAPABILITY = "trigger.condition.tapped_draw_source_damage"
TAPPED_DRAW_SOURCE_DAMAGE_TEMPLATE = "fixed-counter-tapped-draw-source-damage-v1"


def tapped_draw_source_condition():
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY, schema_version=2,
        predicate=ObjectQuerySpec(zones=("battlefield",), state_predicate=PermanentStatePredicateSpec(tapped=True)),
    )


def tapped_draw_damage_condition():
    return {"all": [
        {"all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "draw"},
        ]},
        {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "truthy", "value": True,
         "condition": tapped_draw_source_condition().to_dict()},
    ]}


_TAPPED_DRAW_DAMAGE_CONDITION = FrozenMap(tapped_draw_damage_condition())
_TAPPED_DRAW_DAMAGE_EFFECT = FrozenMap({"op": "damage", "source": "$source", "target": "$controller", "amount": 1})


def _tapped_draw_damage_shape(program):
    return (
        (program.event, program.active_zone) == ("step.begin", "battlefield")
        and FrozenMap(program.event_condition or {}) == _TAPPED_DRAW_DAMAGE_CONDITION
        and len(program.effects) == 1
        and FrozenMap(program.effects[0]) == _TAPPED_DRAW_DAMAGE_EFFECT
        and type(program.effects[0].get("amount")) is int
    )


def tapped_draw_damage_runtime_dependencies(program):
    template = TAPPED_DRAW_SOURCE_DAMAGE_TEMPLATE.replace("fixed-counter-", "fixed-typed-effect-", 1)
    marked = (TAPPED_DRAW_SOURCE_DAMAGE_CAPABILITY in program.capability_dependencies
              or template in str(program.provenance.get("template_id") or "").split("+"))
    closed = _tapped_draw_damage_shape(program)
    if not marked and not closed:
        return ()
    if (not closed or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or not {"intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE} <= set(program.coverage)):
        raise ValueError("Tapped draw damage requires its original source, own draw step, and fixed controller damage")
    return (TAPPED_DRAW_SOURCE_DAMAGE_CAPABILITY, "trigger.condition.fixed_public_state")


def original_source_tap_expectation(state, program) -> bool | None:
    from .second_main_tapped_hand_entry import CAPABILITY

    if CAPABILITY in program.capability_dependencies:
        return True
    if uses_untapped_damage_source(program):
        return False
    if _tapped_draw_damage_shape(program):
        return True
    if (
        program.event == "step.begin"
        and program.active_zone == "battlefield"
        and FIXED_PUBLIC_STATE_INTERVENING_COVERAGE in program.coverage
        and retains_original_source_tap_status(state)
        and isinstance(program.event_condition, Mapping)
        and FrozenMap(program.event_condition) == _DRAW_STEP_UNTAPPED_CONDITION
    ):
        return False
    return None


def original_source_tap_context(state, source, program):
    if original_source_tap_expectation(state, program) is None:
        return {}
    identity = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
    return {"source_logical_object_id": identity.logical_object_id,
            _source_status_field(state): {"schema_version": 1, "source": identity.to_dict(), "departure_tapped": None}}


def _read_source_status(context, field):
    value = context.get(field)
    if (
        not isinstance(value, Mapping) or set(value) != {"schema_version", "source", "departure_tapped"}
        or type(value["schema_version"]) is not int or value["schema_version"] != 1
        or value["departure_tapped"] is not None and type(value["departure_tapped"]) is not bool
    ):
        raise ValueError("An original source condition requires its versioned tap observation")
    identity = ContinuousObjectIdentity.from_dict(value["source"])
    if identity.logical_object_id != context.get("source_logical_object_id"):
        raise ValueError("A source tap condition lost its original identity")
    return value, identity


def pin_untapped_damage_source_departures(host, cards, *, error_type):
    departing = {card.logical_object_id: card for card in cards if card.zone == "battlefield"}
    if not departing:
        return

    field = _source_status_field(host.state)

    def capture(context):
        value, identity = _read_source_status(context, field)
        source = departing.get(identity.logical_object_id)
        if source is None or source.object_id != identity.object_id or value["departure_tapped"] is not None:
            return None
        return {**value, "departure_tapped": source.tapped}

    from ..trigger_processing import pin_trigger_context_entry

    try:
        pin_trigger_context_entry(host, field, capture)
    except (TypeError, ValueError) as exc:
        raise error_type(str(exc)) from exc


def recheck_original_source_tap(host, context, *, event, controller, source_object_id, expected_tapped, step="draw"):
    value, identity = _read_source_status(context, _source_status_field(host.state))
    if (identity.object_id != source_object_id or context.get("event") != event
            or context.get("intervening_condition_controller") != controller
            or event == "step.begin" and context.get("step") != step
            or expected_tapped and context.get("player") != controller):
        raise ValueError("A source tap condition changed its original occurrence or controller")
    source = host.state.cards.get(identity.object_id)
    if source is not None and source.zone == "battlefield" and source.logical_object_id == identity.logical_object_id:
        return source.tapped is expected_tapped
    if value["departure_tapped"] is None:
        raise ValueError("A departed source requires its last known tap status")
    return value["departure_tapped"] is expected_tapped


def match_death_or_damage_source(program, source, event, context):
    """Use the death or damage occurrence's source identity before generic conditions."""
    from ..errors import GameRuleError

    if event in ("creature.dies", "damage.dealt"):
        from .nontoken_subtype_death_or_damage import (
            CAPABILITY_ID as NONTOKEN_SUBTYPE_DEATH_OR_DAMAGE_CAPABILITY,
            extract_nontoken_subtype_from_condition,
            matches_nontoken_subtype_death_or_damage_event,
        )

        is_nontoken_subtype = (
            NONTOKEN_SUBTYPE_DEATH_OR_DAMAGE_CAPABILITY in program.capability_dependencies
            or (
                isinstance(program.event_condition, Mapping)
                and "event_subscriptions" in program.event_condition
                and extract_nontoken_subtype_from_condition(program.event_condition) is not None
            )
        )
        if is_nontoken_subtype:
            subtype = extract_nontoken_subtype_from_condition(program.event_condition)
            if subtype is None:
                return False
            observer_logical_id = (
                context.get("source_logical_object_id")
                if "intervening_condition_controller" in context
                else source.logical_object_id
            )
            observer_controller = context.get(
                "intervening_condition_controller",
                source.controller,
            )
            return matches_nontoken_subtype_death_or_damage_event(
                event,
                context,
                subtype=subtype,
                source_ref=source.ref,
                source_logical_object_id=observer_logical_id,
                source_controller=observer_controller,
            )
    if event == "creature.dies":
        from .alone_combat_death_exile import (
            CAPABILITY as ALONE_COMBAT_DEATH_CAPABILITY,
            SNAPSHOT_FIELD as ALONE_COMBAT_DEATH_SNAPSHOT,
            is_alone_combat_death_event,
        )

        if ALONE_COMBAT_DEATH_CAPABILITY in program.capability_dependencies:
            if ALONE_COMBAT_DEATH_SNAPSHOT not in context:
                return False
            try:
                return is_alone_combat_death_event(
                    {**context, "event": event},
                    source_object_id=source.object_id,
                )
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
    return None

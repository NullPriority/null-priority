from __future__ import annotations

"""Dispatch versioned temporary characteristics to their coherent owners."""

from collections.abc import Mapping

from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
from ..defender_permission import is_temporary_defender_permission
from ..errors import GameRuleError
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import thaw_value
from ..resolution_characteristic_model import FIXED_CHARACTERISTIC_INSTRUCTION_VERSIONS, FIXED_TARGET_COLOR_VERSION
from ..rules.fixed_stat_multipliers import is_fixed_stat_multiplier
from ..rules.power_toughness_switch import is_power_toughness_switch


def apply_creature_cohort_grant(host, effect, *, actor, reason):
    """Apply one temporary keyword to the retained public creature incarnations."""
    from ..continuous_effect_state import (
        ResolutionContinuousComponent, ResolutionEffectSource, create_resolution_continuous_effect_components,
    )
    from ..rules.main_phase_creature_cohort import current_creature_cohort_grant

    try:
        targets, keywords = current_creature_cohort_grant(host, effect, actor=actor)
        if not targets:
            return ()
        source = ResolutionEffectSource.from_effect(effect)
        create_resolution_continuous_effect_components(
            host, source=source, targets=targets,
            components=(ResolutionContinuousComponent(
                Layer.ABILITY, "6", tuple(ContinuousOperation("add_ability", keyword) for keyword in keywords),
            ),),
        )
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    refs = tuple(card.ref for card in targets)
    host._log(actor, "effect.mass_modify", f"The retained creatures gain {keywords[0].lower()} until end of turn.",
              {"objects": list(refs), "keywords": list(keywords), "reason": reason}, importance=1,
              changed_objects=[card.object_id for card in targets])
    return refs


def apply_source_subtype_progression(host, effect, *, actor, reason):
    """Resolve the original subtype test and commit the locked layer components."""
    from ..continuous_effect_state import (
        ResolutionContinuousComponent, ResolutionEffectSource, create_resolution_continuous_effect_components,
    )
    from ..rules.source_subtype_progression import progression_parts, ring_damage_outcome_program_dependencies

    try:
        frame = ResolutionEffectSource.from_effect(effect)
        data = {key: value for key, value in effect.items() if key not in {"_runtime_source", "reason"}}
        stage, fragment = progression_parts(data, materialized=True)
        card = host.state.cards.get(frame.object_id)
        if (card is None or data["card"] is None or card.zone != "battlefield" or card.phased_out
                or card.logical_object_id != frame.logical_object_id or card.ref != data["card"]):
            return ()
        _types, subtypes, _supertypes = host._effective_type_parts(card)
        previous = "citizen" if stage == "scout" else "scout"
        if previous not in subtypes:
            return ()

        layer_four = ResolutionContinuousComponent(
            Layer.TYPE, "4",
            (ContinuousOperation("set_creature_subtypes", ("halfling", "scout" if stage == "scout" else "rogue")),),
        )
        if fragment is not None:
            child = host.semantics.get(fragment.semantic_key)
            if child is None or not host.semantic_program_is_current_trusted(child):
                raise ValueError("The Rogue stage requires its current trusted combat-damage child")
            required = ring_damage_outcome_program_dependencies(child)
            if not required or not set(required) <= set(child.capability_dependencies) or child.ability_id != fragment.ability_id:
                raise ValueError("The Rogue stage has an invalid combat-damage child")
            layer_six = ResolutionContinuousComponent(
                Layer.ABILITY, "6", (ContinuousOperation("add_ability_fragment", data["ability_fragments"][0]),),
            )
            components = (layer_four, layer_six)
        else:
            components = (
                layer_four,
                ResolutionContinuousComponent(Layer.ABILITY, "6", (ContinuousOperation("add_ability", "Lifelink"),)),
                ResolutionContinuousComponent(Layer.POWER_TOUGHNESS, "7b", (ContinuousOperation("set_power_toughness", (2, 3)),)),
            )
        applied = create_resolution_continuous_effect_components(
            host, source=frame, targets=(card,), components=components, duration=ContinuousEffectDuration.ZONE_OBJECT,
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if applied:
        host._log(actor, "effect.characteristics.progressed", reason, {"source": card.ref, "stage": stage})
    return applied


def apply_captured_draw_keyword_grant(host, effect, *, actor, reason):
    """Apply one temporary keyword effect to the retained battlefield incarnations."""
    from ..continuous_effect_state import (
        ResolutionContinuousComponent, ResolutionEffectSource, create_resolution_continuous_effect_components,
    )
    from ..rules.captured_counter_keyword_grant import (
        CAPTURED_COUNTER_FLYING_VERSION, CAPTURED_COUNTER_KEYWORD_GRANT_FIELD,
        CAPTURED_COUNTER_TRAMPLE_VERSION,
        CAPTURED_LEGENDARY_COUNTER_KEYWORD_VERSION, resolving_legendary_counter_keyword,
    )
    from ..rules.captured_draw_keyword_grant import CAPTURED_DRAW_KEYWORD_GRANT_FIELD, decode_retained_keyword_grant

    counter = CAPTURED_COUNTER_KEYWORD_GRANT_FIELD in effect
    field = CAPTURED_COUNTER_KEYWORD_GRANT_FIELD if counter else CAPTURED_DRAW_KEYWORD_GRANT_FIELD
    payload = effect[field]
    if counter and isinstance(payload, Mapping) and payload.get("schema_version") == CAPTURED_COUNTER_FLYING_VERSION:
        keyword, version = "Flying", CAPTURED_COUNTER_FLYING_VERSION
        kinds = {"activated_ability", "activated_ability_copy"}
        next_turn = actor
        expiry = "until their controller's next turn"
    elif counter and isinstance(payload, Mapping) and payload.get("schema_version") == CAPTURED_COUNTER_TRAMPLE_VERSION:
        keyword, version = "Trample", CAPTURED_COUNTER_TRAMPLE_VERSION
        kinds = {"activated_ability", "activated_ability_copy"}
        next_turn = None
        expiry = "until end of turn"
    else:
        keyword, version = ("Vigilance" if counter else "Indestructible"), 1
        if counter and isinstance(payload, Mapping) and payload.get("schema_version") == CAPTURED_LEGENDARY_COUNTER_KEYWORD_VERSION:
            version = CAPTURED_LEGENDARY_COUNTER_KEYWORD_VERSION
        kinds = {"triggered_ability", "triggered_ability_copy"} if counter else {"spell", "spell_copy"}
        next_turn, expiry = None, "until end of turn"
    try:
        subjects = decode_retained_keyword_grant(effect, player=actor, field=field, version=version)
        source = ResolutionEffectSource.from_effect(effect)
        item = next((entry for entry in host.state.stack if entry.ref == source.stack_ref), None)
        if (actor not in host.active_seats or item is None or item.controller != actor
                or item.kind not in kinds or not item.context.get("currently_resolving")):
            raise ValueError("Retained keyword grant requires its original resolving stack object")
        if version == CAPTURED_LEGENDARY_COUNTER_KEYWORD_VERSION:
            keyword = resolving_legendary_counter_keyword(host, item)
        targets = tuple(
            card for subject in subjects
            if (card := host.state.cards.get(subject.object_id)) is not None
            and card.logical_object_id == subject.logical_object_id and card.zone == "battlefield"
            and not card.phased_out
        )
        if not targets:
            return ()
        create_resolution_continuous_effect_components(
            host, source=source, targets=targets, expires_on_next_turn_of=next_turn,
            components=(ResolutionContinuousComponent(
                Layer.ABILITY, "6", (ContinuousOperation("add_ability", keyword),),
            ),),
        )
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    refs = tuple(card.ref for card in targets)
    host._log(actor, "permanent.characteristics", f"The sampled creatures gain {keyword.casefold()} {expiry}.",
              {"objects": list(refs), "reason": reason}, importance=1,
              changed_objects=[card.object_id for card in targets])
    return refs


def _fixed_subtype_subjects(host, item, spec, selected, *, actor):
    from ..continuous_effect_state import matching_battlefield_objects

    targets = tuple(ref for ref in item.targets if ref is not None)
    if spec.scope == "target_players_creatures":
        if targets != (selected,) or selected not in host.active_seats:
            raise GameRuleError("The subtype result requires its revalidated target player")
        return matching_battlefield_objects(host, ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), controller=selected,
        ))
    if not isinstance(selected, (tuple, list)) or targets != tuple(selected):
        raise GameRuleError("The subtype result requires its revalidated creature targets")
    return tuple(host._resolve_object(actor, ref, zones={"battlefield"}) for ref in targets)


def _apply_paid_controller_subtype_set(host, effect, *, actor, reason):
    from ..continuous_effect_state import (
        ContinuousEffectStateError, ResolutionEffectSource, create_resolution_continuous_effect_components,
        matching_battlefield_objects,
    )
    from ..rules.creature_subtype_set_results import (
        paid_controller_subtype_set_components, paid_controller_subtype_set_runtime_dependencies,
        validate_paid_controller_subtype_set_effect,
    )

    try:
        validate_paid_controller_subtype_set_effect(effect, resolved=True)
        source = ResolutionEffectSource.from_effect(effect)
        item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
        if (item is None or item.kind != "activated_ability" or item.controller != actor or item.targets
                or item.context.get("currently_resolving") is not True
                or type(item.x_value) is not int or item.x_value < 0):
            raise ValueError("Paid controller types and base stats require their resolving announced X")
        program = host.semantics.get(item.semantic_key)
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or not paid_controller_subtype_set_runtime_dependencies(program)):
            raise ValueError("Paid controller types and base stats require their trusted activation")
        affected = matching_battlefield_objects(host, ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), controller=actor,
        ))
        if not affected:
            return []
        create_resolution_continuous_effect_components(
            host, source=source, targets=affected, components=paid_controller_subtype_set_components(item.x_value),
        )
    except (ContinuousEffectStateError, KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    refs = [card.ref for card in affected]
    host._log(actor, "permanent.characteristics", "Creature types and base stats changed until end of turn.",
              {"objects": refs, "subtype_set": "all", "base": item.x_value, "reason": reason},
              importance=1, changed_objects=[card.object_id for card in affected])
    return refs


def apply_creature_subtype_set_result(host, effect, *, actor, reason):
    """Commit a closed subtype result on its resolution-time set."""
    from ..continuous_effect_state import (
        ContinuousEffectStateError, ResolutionEffectSource, create_resolution_continuous_effect_components,
    )
    from ..rules.creature_subtype_set_results import (
        CREATURE_SUBTYPE_SET_RESULT_VERSION, CreatureSubtypeSetResult, creature_subtype_set_runtime_dependencies,
        is_paid_controller_subtype_set_result,
    )

    if is_paid_controller_subtype_set_result(effect):
        return _apply_paid_controller_subtype_set(host, effect, actor=actor, reason=reason)
    try:
        spec = CreatureSubtypeSetResult.from_mapping(effect.get("subtype_set_result"))
        fields = set(spec.to_instruction())
        if (set(effect) - {"_runtime_source", "reason"} != fields
                or type(effect.get("schema_version")) is not int
                or effect["schema_version"] != CREATURE_SUBTYPE_SET_RESULT_VERSION):
            raise ValueError("Invalid subtype set result version or fields")
        source = ResolutionEffectSource.from_effect(effect)
    except (ValueError, TypeError) as exc:
        raise GameRuleError(str(exc)) from exc
    item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
    permanent = spec.scope == "attacked_player_creature"
    permitted_kinds = {"triggered_ability", "triggered_ability_copy"} if permanent else {"spell", "spell_copy", "activated_ability"}
    if (
        item is None or item.kind not in permitted_kinds or item.controller != actor
        or item.context.get("currently_resolving") is not True or item.context.get("targets_revalidated") is not True
    ):
        raise GameRuleError("The subtype result requires its resolving stack frame")
    program = host.semantics.get(item.semantic_key)
    if (
        program is None or not host.semantic_program_is_current_trusted(program)
        or thaw_value(program.effects) != [spec.to_instruction()]
        or not creature_subtype_set_runtime_dependencies(program)
    ):
        raise GameRuleError("The subtype result requires its closed trusted program")
    affected = _fixed_subtype_subjects(host, item, spec, effect["subjects"], actor=actor)
    if not affected:
        return []
    try:
        create_resolution_continuous_effect_components(
            host, source=source, targets=affected, components=spec.components(),
            duration=ContinuousEffectDuration.ZONE_OBJECT if permanent else ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
    except ContinuousEffectStateError as exc:
        raise GameRuleError(str(exc)) from exc
    refs = [card.ref for card in affected]
    host._log(actor, "permanent.characteristics",
              "Creature type changed." if permanent else "Creature types changed until end of turn.",
              {"objects": refs, "subtype_set": spec.subtype_set, "reason": reason},
              importance=1, changed_objects=[card.object_id for card in affected])
    return refs


def apply_versioned_characteristic_effect(host,effect,*,actor,reason):
    from ..rules.attacking_target_ability_loss import FIELD as ATTACK_SUPPRESSION, apply as apply_attack_suppression

    if ATTACK_SUPPRESSION in effect:
        return True, apply_attack_suppression(host, effect, actor=actor, reason=reason)
    from ..rules.captured_counter_keyword_grant import CAPTURED_COUNTER_KEYWORD_GRANT_FIELD
    from ..rules.captured_draw_keyword_grant import CAPTURED_DRAW_KEYWORD_GRANT_FIELD
    from ..rules.main_phase_creature_cohort import COHORT_GRANT_FIELD
    from ..rules.nonhand_cast_entry_haste import FIELD as ENTRY_HASTE_FIELD, apply_original_entry_haste
    from ..rules.controller_hand_base_stats import FIELD as HAND_BASE_FIELD, apply_controller_hand_base_stats

    if HAND_BASE_FIELD in effect:
        return True, apply_controller_hand_base_stats(host, effect, actor=actor, reason=reason)
    from ..rules.declared_attack_stats import FIELD as DECLARED_ATTACK_STATS_FIELD, apply_declared_attack_stats

    if DECLARED_ATTACK_STATS_FIELD in effect:
        return True, apply_declared_attack_stats(host, effect, actor=actor, reason=reason)
    if ENTRY_HASTE_FIELD in effect:
        return True, apply_original_entry_haste(host, effect, actor=actor, reason=reason)
    if COHORT_GRANT_FIELD in effect:
        return True, apply_creature_cohort_grant(host, effect, actor=actor, reason=reason)
    if {CAPTURED_DRAW_KEYWORD_GRANT_FIELD, CAPTURED_COUNTER_KEYWORD_GRANT_FIELD}.intersection(effect):
        return True, apply_captured_draw_keyword_grant(host, effect, actor=actor, reason=reason)
    from ..rules.vehicle_dwarf_equipment import ANIMATION_FIELD as DWARF_EQUIPMENT_ANIMATION, apply_vehicle_animation
    if DWARF_EQUIPMENT_ANIMATION in effect:
        return True, apply_vehicle_animation(host, effect, actor=actor, reason=reason)
    from ..rules.target_artifact_animation import FIELD as ARTIFACT_ANIMATION, apply_target_artifact_animation
    if ARTIFACT_ANIMATION in effect:
        return True, apply_target_artifact_animation(host, effect, actor=actor, reason=reason)
    from ..rules.p2_sa_12 import FORM_FIELD, apply_entry_form
    if FORM_FIELD in effect:
        return True, apply_entry_form(host, effect, actor=actor, reason=reason)
    from ..rules.source_subtype_progression import PROGRESSION_FIELD
    if PROGRESSION_FIELD in effect:
        return True, apply_source_subtype_progression(host, effect, actor=actor, reason=reason)
    version=effect.get('schema_version')
    from ..rules.creature_subtype_set_results import is_creature_subtype_set_result
    from ..resolution_color_model import TARGET_COLOR_VERSIONS
    if is_creature_subtype_set_result(effect):
        return True, apply_creature_subtype_set_result(host, effect, actor=actor, reason=reason)
    if version in TARGET_COLOR_VERSIONS:
        from ..rules.resolution_colors import apply_resolution_color
        return True,apply_resolution_color(host,effect,actor=actor,reason=reason)
    if version == FIXED_TARGET_COLOR_VERSION:
        from ..continuous_effect_state import apply_fixed_target_color
        return True, apply_fixed_target_color(host, effect, actor=actor, reason=reason)
    if is_power_toughness_switch(effect):
        from ..continuous_effect_state import apply_power_toughness_switch
        return True, apply_power_toughness_switch(host, effect, actor=actor, reason=reason)
    if is_fixed_stat_multiplier(effect):
        from ..rules.fixed_stat_multipliers import apply_fixed_stat_multiplier
        return True, apply_fixed_stat_multiplier(host, effect, actor=actor, reason=reason)
    if version==11:
        from ..rules.temporary_keyword_removal import apply_temporary_keyword_removal
        return True,apply_temporary_keyword_removal(host,effect,actor=actor,reason=reason)
    if version == 10:
        from ..rules.block_capacity_effect import apply_temporary_block_capacity
        return True, apply_temporary_block_capacity(host, effect, actor=actor, reason=reason)
    from ..rules.blocked_damage_cast import GRANT_VERSION

    if version in {7, 8, 9, GRANT_VERSION}:
        from .temporary_ability_bundle import apply_temporary_ability_bundle
        return True,apply_temporary_ability_bundle(host,effect,actor=actor,reason=reason)
    if version==6:
        from ..continuous_effect_state import apply_target_characteristics
        return True,apply_target_characteristics(host,effect,actor=actor,reason=reason)
    if version==5:
        from ..rules.toughness_assignment_effect import apply_temporary_toughness_assignment
        return True,apply_temporary_toughness_assignment(host,effect,actor=actor,reason=reason)
    if version==4:
        from ..rules.as_unblocked_effect import apply_temporary_as_unblocked
        return True,apply_temporary_as_unblocked(host,effect,actor=actor,reason=reason)
    if is_temporary_defender_permission(effect):
        from ..rules.defender_permission_effect import apply_temporary_defender_permission
        return True,apply_temporary_defender_permission(host,effect,actor=actor,reason=reason)
    if type(version) is int and version in FIXED_CHARACTERISTIC_INSTRUCTION_VERSIONS:
        from ..continuous_effect_state import apply_fixed_resolution_characteristics
        return True,apply_fixed_resolution_characteristics(host,effect,actor=actor,reason=reason)
    return False,None

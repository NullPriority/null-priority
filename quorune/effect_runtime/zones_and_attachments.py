from __future__ import annotations

from ..characteristic_read_frames import read_characteristic_field

from typing import Any, Mapping

from ..attachments import attach_objects, attachment_source_allowed, detach_object
from ..attachment_source_return import apply_attachment_source_return
from .controlled_attachment_batch import commit_legal_object_attachment as _commit_legal_object_attachment
from ..rules.attachment_actions import (
    FORTIFY_RESULT, FORTIFY_SEMANTIC_KEY,
    ENTRY_ATTACHMENT_VERSION, PLANESWALKER_EQUIP_RESULT, PLANESWALKER_EQUIP_SEMANTIC_KEY,
    TARGETED_EQUIPMENT_VERSION, equipment_attachment_is_legal, uses_controlled_attachment_pair,
    resolve_targeted_equipment_attachment, validate_entry_attachment,
)
from ..continuous_effects import ContinuousOperation, Layer
from ..continuous_effect_state import (
    ContinuousEffectStateError,
    ResolutionEffectSource,
    create_resolution_continuous_effect,
    matching_battlefield_objects,
    resolution_effect_source,
)
from ..destruction import destroy_permanent_refs
from ..errors import GameRuleError
from ..effect_contracts import (
    effect_family_contract,
    REANIMATE_OPERATION,
)
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORDS
from ..model import CardInstance
from ..milling import mill_cards, MillRequest
from ..linked_exile_return import resolve_linked_exile_return, return_linked_exiled_objects
from .linked_loyalty_emblem import apply_linked_loyalty_emblem_exile
from ..rules.vehicle_damage_land_play import OPERATION as EXILE_VEHICLE_DAMAGE, resolve_vehicle_damage_land_play
from ..rules.voyage_exile import APPLY as APPLY_VOYAGE_CHOICE, resolve_voyage_choice
from ..rules.opponents_graveyards_exile_cast import apply_exile_pool_cast, apply_return_exile_pool
from ..rules.random_hand_exile_cast import RETURN_OPERATION as UNCAST_HAND_RETURN, apply_return as apply_uncast_hand_return
from .library_top_exile import apply_exile_top_library_card
from ..object_predicate import ObjectQueryError, ObjectQuerySpec
from ..targets import TargetGroup
from ..public_zone_moves import (
    GRAVEYARD_LIBRARY_TARGET_FIELD, STACK_SPELL_EXILE_FIELD,
)
from ..rules.reanimation_followup import REANIMATION_FOLLOWUP_VERSIONS, wrap_gift_reanimation
from ..util import unique_preserving_order
from ..zone_trigger_events import ZoneTransitionKind
from .linked_zone_movement import (
    apply_move_if_in_zone, apply_shuffle_into_library, commit_resolved_zone_movement,
    graveyard_bottom_orders,
)
from ..rules.page_counter_cost import resolve_page_exile
from .cast_spell_suspend import apply_cast_spell_suspend
from .stack_spell_exile import apply_stack_spell_exile
from .recover import apply_recover_source_result


_EXILE_ZONE = "exile"
_EXILE_RESULTS = {STACK_SPELL_EXILE_FIELD: apply_stack_spell_exile,
                  "page_exile_version": resolve_page_exile, "cast_spell_suspend_version": apply_cast_spell_suspend}

OPERATIONS = effect_family_contract("zones-and-attachments.v1").operations


def _destroy_resolved_target(
    host: Any, effect: Mapping[str, Any], card: CardInstance, *, actor: str, reason: str,
) -> CardInstance | None:
    if "target_condition" in effect:
        from .temporary_target_interactions import temporary_target_condition_matches

        if not temporary_target_condition_matches(host, effect, card):
            return None
    from ..rules.destruction_result_model import _NO_REPLACEMENT, maybe_replace_destroy_with_subtype_exile
    if (exiled := maybe_replace_destroy_with_subtype_exile(host, card, effect, reason=reason, actor=actor)) is not _NO_REPLACEMENT:
        return exiled
    result = destroy_permanent_refs(
        host,
        (card.ref,),
        actor=actor,
        reason=reason,
        replacement_selections=tuple(
            effect.get("_replacement_selections") or ()
        ),
    )
    return card if result.destroyed_object_ids else None


def _apply_bounce_or_destroy_or_discard_or_exile_or_move_or_sacrifice(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..rules.linked_hand_copy_cast import PAIR_FIELD
    from ..rules.linked_hand_mana_model import PAIR
    from ..rules.nonland_imprint_cost import PAIR as NONLAND_PAIR

    if operation == "bounce" and "return_artifact_counter_version" in effect:
        from ..rules.artifact_return_counter import commit_artifact_return

        return commit_artifact_return(host, effect, actor=actor, reason=reason)
    op = operation
    if op == "exile":
        from ..rules.self_death_exile_reflexive import (
            FIELD as SELF_DEATH_EXILE_FIELD, apply_self_death_exile_reflexive,
        )
        from ..rules.hit_counter_combat_exile import (
            FIELD as HIT_COUNTER_EXILE_FIELD, apply_hit_counter_combat_exile,
        )

        if SELF_DEATH_EXILE_FIELD in effect:
            return apply_self_death_exile_reflexive(
                host, effect, actor=actor, operation=op, reason=reason,
            )
        if HIT_COUNTER_EXILE_FIELD in effect:
            return apply_hit_counter_combat_exile(
                host, effect, actor=actor, operation=op, reason=reason,
            )
        from ..rules.cait_sith_fortune_teller import (
            FIELD as CAIT_SITH_EXILE_FIELD, apply_lucky_slots as apply_cait_sith_lucky_slots,
        )

        if CAIT_SITH_EXILE_FIELD in effect:
            return apply_cait_sith_lucky_slots(
                host, effect, actor=actor, operation=op, reason=reason,
            )
    if op == "sacrifice":
        from ..rules.sacrifice_reveal_creature_demon import (
            FIELD as SACRIFICE_REVEAL_DEMON_FIELD, apply_sacrifice_reveal_creature_demon,
        )

        if SACRIFICE_REVEAL_DEMON_FIELD in effect:
            return apply_sacrifice_reveal_creature_demon(
                host, effect, actor=actor, operation=op, reason=reason,
            )
        from ..rules.end_step_sacrifice_reveal_lesser import (
            REVEAL_FIELD as KETHEK_REVEAL_FIELD, apply_sacrifice_reveal_lesser,
        )

        if KETHEK_REVEAL_FIELD in effect:
            return apply_sacrifice_reveal_lesser(
                host, effect, actor=actor, operation=op, reason=reason,
            )
        from ..rules.industrial_advancement import (
            SACRIFICE_FIELD as IND_ADV_SACRIFICE_FIELD, apply_sacrifice as apply_industrial_advancement_sacrifice,
        )

        if IND_ADV_SACRIFICE_FIELD in effect:
            return apply_industrial_advancement_sacrifice(
                host, effect, actor=actor, operation=op, reason=reason,
            )
    if op == "move":
        from ..rules.industrial_advancement import (
            APPLY_FIELD as IND_ADV_APPLY_FIELD, apply_select as apply_industrial_advancement_select,
        )

        if IND_ADV_APPLY_FIELD in effect:
            return apply_industrial_advancement_select(
                host, effect, actor=actor, operation=op, reason=reason,
            )
        from ..rules.boonweaver_giant import (
            APPLY_FIELD as BOONWEAVER_APPLY_FIELD, apply_aura_attach as apply_boonweaver_aura_attach,
        )

        if BOONWEAVER_APPLY_FIELD in effect:
            return apply_boonweaver_aura_attach(
                host, effect, actor=actor, operation=op, reason=reason,
            )
        from ..rules.vault_101_birthday_party import (
            APPLY_FIELD as VAULT_101_APPLY_FIELD, apply_vault_101_entry,
        )

        if VAULT_101_APPLY_FIELD in effect:
            return apply_vault_101_entry(
                host, effect, actor=actor, operation=op, reason=reason,
            )
        from ..rules.sycorax_commander import (
            APPLY_FIELD as SYCORAX_APPLY_FIELD, apply_branch as apply_sycorax_branch,
        )

        if SYCORAX_APPLY_FIELD in effect:
            return apply_sycorax_branch(
                host, effect, actor=actor, operation=op, reason=reason,
            )
        from ..rules.cait_sith_fortune_teller import (
            APPLY_FIELD as CAIT_SITH_APPLY_FIELD, apply_pump as apply_cait_sith_pump,
        )

        if CAIT_SITH_APPLY_FIELD in effect:
            return apply_cait_sith_pump(
                host, effect, actor=actor, operation=op, reason=reason,
            )
        from ..rules.mysterious_stranger import (
            APPLY_FIELD as MYSTERIOUS_STRANGER_APPLY_FIELD, apply_action as apply_mysterious_stranger_action,
        )

        if MYSTERIOUS_STRANGER_APPLY_FIELD in effect:
            return apply_mysterious_stranger_action(
                host, effect, actor=actor, operation=op, reason=reason,
            )
        from ..rules.selected_commander_entry import FIELD, apply_selected_commander_entry
        from ..rules.mixed_owner_library_choice import MOVE_FIELD

        if FIELD in effect:
            return apply_selected_commander_entry(host, effect, actor=actor, reason=reason)
        if MOVE_FIELD in effect:
            from .mixed_owner_library import apply as apply_mixed_owner_library

            return apply_mixed_owner_library(host, effect, actor=actor, operation=op, reason=reason)
    from ..rules.imprint_tokens import FIELD as TOKEN_PAIR
    from ..rules.linked_exile_play import LINKED_EXILE_PLAY_FIELD, apply_linked_exile_play_effect
    if op == "exile" and LINKED_EXILE_PLAY_FIELD in effect:
        return apply_linked_exile_play_effect(host, effect, actor=actor, reason=reason)
    if op == "exile" and {PAIR, PAIR_FIELD, NONLAND_PAIR, TOKEN_PAIR}.intersection(effect):
        from .linked_hand_mana import apply_linked_hand_imprint

        return apply_linked_hand_imprint(host, effect, actor=actor, reason=reason)
    if op == "move" and "attacking_entry" in effect:
        from ..rules.attacking_card_entry import apply_attacking_entry_move

        return apply_attacking_entry_move(host, effect, actor=actor, reason=reason)
    if op == "exile" and (markers := _EXILE_RESULTS.keys() & effect.keys()):
        if len(markers) != 1:
            raise GameRuleError("An exile instruction cannot select multiple result owners")
        return _EXILE_RESULTS[markers.pop()](host, effect, actor=actor, reason=reason)
    from ..rules.opponent_spell_or_permanent_return import MIXED_ORDINAL_FIELD, OWNER_HAND_RETURN_FIELDS

    if op == "move" and MIXED_ORDINAL_FIELD in effect:
        from .opponent_spell_or_permanent_return import apply_mixed_ordinal_owner_move

        return apply_mixed_ordinal_owner_move(host, effect, actor=actor, reason=reason)
    if op == "move" and OWNER_HAND_RETURN_FIELDS.intersection(effect):
        from .opponent_spell_or_permanent_return import apply_opponent_spell_or_permanent_return

        return apply_opponent_spell_or_permanent_return(host, effect, actor=actor, reason=reason)
    graveyard_library_target = GRAVEYARD_LIBRARY_TARGET_FIELD in effect
    if graveyard_library_target:
        version = effect[GRAVEYARD_LIBRARY_TARGET_FIELD]
        if (type(version) is not int or version != 1 or op != "move"
                or effect.get("destination") != "library" or effect.get("position") not in ("top", "bottom")):
            raise GameRuleError("Invalid graveyard library target movement")
        if effect["card"] is None:
            return None
    implicit_zones = {
        "sacrifice": {"battlefield"},
        "destroy": {"battlefield"},
        "bounce": {"battlefield"},
        "discard": {"hand"},
    }
    if graveyard_library_target:
        implicit_zones["move"] = {"graveyard"}
    followup = None
    if 'hand_entry_query' in effect:
        from ..rules.ordered_source_owner_hand_entry import OWNER_HAND_MOVE, resolve_original_owner_hand_move
        from ..hand_entry_move import resolve_selected_hand_entry_card
        from ..rules.hand_entry_followup import decode_hand_entry_followup
        from ..continuous_effect_state import ResolutionEffectSource

        if OWNER_HAND_MOVE in effect:
            try:
                actor, effect = resolve_original_owner_hand_move(host, effect, stack_controller=actor)
            except (KeyError, TypeError, ValueError) as exc:
                raise GameRuleError(str(exc)) from exc
        card=resolve_selected_hand_entry_card(host,effect,actor=actor)
        followup = decode_hand_entry_followup(effect)
        if followup is not None:
            try:
                source = ResolutionEffectSource.from_effect(effect)
            except ContinuousEffectStateError as exc:
                raise GameRuleError(str(exc)) from exc
            previous_zone_counter = card.zone_change_counter
    else:
        card = host._resolve_object(actor,str(effect["card"]),zones=implicit_zones.get(op))
    if op == "destroy":
        return _destroy_resolved_target(host, effect, card, actor=actor, reason=reason)
    destination = {
        "sacrifice": "graveyard",
        "destroy": "graveyard",
        "exile": "exile",
        "bounce": "hand",
        "discard": "graveyard",
    }.get(op, str(effect.get("destination") or "graveyard"))
    from ..discard_effect_origin import authorized_legacy_discard_origin

    try:
        discard_origin = authorized_legacy_discard_origin(host.state, effect, controller=actor)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    moved = commit_resolved_zone_movement(
        host, card, effect, destination=destination, reason=reason, discard_origin=discard_origin, actor=actor,
        putting_player=actor if destination == "battlefield" and card.zone != "battlefield" else None,
        transition_kind=(ZoneTransitionKind.DISCARD if op == "discard" else ZoneTransitionKind.SACRIFICE
                         if op == "sacrifice" else ZoneTransitionKind.ORDINARY),
    )
    if followup is not None:
        from ..rules.hand_entry_followup import (
            HandEntryDrawRepeat, HandEntrySubtypeLife, committed_hand_entry_draw_repeat, committed_hand_entry_life,
        )
        from ..rules.reanimation_followup import commit_battlefield_entry_followup

        if isinstance(followup, HandEntryDrawRepeat):
            return committed_hand_entry_draw_repeat(host, actor=actor, source=source)
        if isinstance(followup, HandEntrySubtypeLife):
            return committed_hand_entry_life(host, moved, previous_zone_counter=previous_zone_counter,
                actor=actor, source=source, followup=followup)
        from ..rules.combat_departure import commit_hand

        if commit_hand(host, moved, previous_zone_counter, actor, source, followup):
            return moved
        commit_battlefield_entry_followup(host, moved, previous_zone_counter=previous_zone_counter,
            actor=actor, source=source, followup=followup)
    return moved



def _apply_prepare_graveyard_creature_aura(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    aura = host._resolve_object(
        actor,
        str(effect["aura"]),
        zones={"stack"},
    )
    target = host._resolve_object(
        actor,
        str(effect["card"]),
        zones={"graveyard"},
    )
    types, _, _ = host._type_parts(
        str(
            read_characteristic_field(host, target, "type_line")
            or ""
        )
    )
    if "creature" not in types:
        raise GameRuleError(
            "The Aura requires a creature card in a graveyard"
        )
    aura.annotations["pending_aura_target"] = target.ref
    return target.ref



def _apply_bestow_prepare(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    aura = host._resolve_object(
        actor,
        str(effect["aura"]),
        zones={"stack"},
    )
    target = host._resolve_object(
        actor,
        str(effect["card"]),
        zones={"battlefield"},
    )
    types, _, _ = host._type_parts(
        str(
            read_characteristic_field(host, target, "type_line")
            or ""
        )
    )
    if "creature" not in types:
        raise GameRuleError(
            "Bestow requires a creature target"
        )
    aura.annotations["bestowed"] = True
    aura.annotations["pending_aura_target"] = target.ref
    aura.annotations["pending_aura_zone"] = "battlefield"
    return target.ref



def _apply_reanimate_attached_creature_aura(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..rules.linked_enchantment_entry import LINKED_ENCHANTMENT_ENTRY_VERSION, apply_linked_enchantment_entry

    if LINKED_ENCHANTMENT_ENTRY_VERSION in effect:
        return apply_linked_enchantment_entry(host, effect, actor=actor, reason=reason)
    if "aura_incarnation" in effect:
        from ..aura.runtime import reanimate_graveyard_attachment

        try:
            source = ResolutionEffectSource.from_effect(effect)
        except ContinuousEffectStateError as exc:
            raise GameRuleError(str(exc)) from exc
        aura = host.state.cards.get(source.object_id)
        if (
            aura is None or aura.zone != "battlefield" or aura.phased_out
            or aura.ref != effect.get("aura")
            or aura.logical_object_id != effect["aura_incarnation"]
        ):
            return None
        return reanimate_graveyard_attachment(host, aura, actor=actor, reason=reason, effect=effect)

    # A saved Game Record v3 can supply the earlier reviewed effect body.
    aura = host._resolve_object(
        actor,
        str(effect["aura"]),
        zones={"battlefield"},
        controlled_only=True,
    )
    target_id = aura.attached_to
    if target_id not in host.state.cards:
        return None
    creature = host.state.cards[target_id]
    if creature.zone != "graveyard" or creature.attachments.count(aura.object_id) != 1:
        return None
    types, _, _ = host._type_parts(
        str(
            read_characteristic_field(host, creature, "type_line")
            or ""
        )
    )
    if "creature" not in types:
        return None
    host.move_card(
        creature.object_id,
        "battlefield",
        controller=actor,
        putting_player=actor,
        reason=reason,
        semantic_events=True,
    )
    # The legacy record has no compiled enchant contract. Recheck the
    # source after entry effects, before allocating a relation timestamp.
    source_types, source_subtypes, _ = host._type_parts(
        str(host._effective_card_data(aura).get("type_line") or "")
    )
    if (aura.zone != "battlefield" or aura.phased_out or creature.zone != "battlefield"
            or creature.phased_out or aura.object_id == creature.object_id
            or not attachment_source_allowed(source_types, source_subtypes, enchanting=True)):
        return None
    from ..attachments import artifact_recipient_types, renew_attachment_stickers
    from ..aura.runtime import _protection_allows_attachment

    current_types, _, _ = host._type_parts(str(host._effective_card_data(creature).get("type_line") or ""))
    if ("creature" not in current_types
            or not artifact_recipient_types(source_subtypes).issubset(current_types)
            or not _protection_allows_attachment(host, aura, creature, controller=aura.controller)):
        return None
    transition = attach_objects(
        host.state.cards,
        aura,
        creature,
        source_timestamp=host._next_zone_timestamp(),
        players=host.state.players,
    )
    renew_attachment_stickers(host, aura, transition)
    link_annotation = str(
        effect.get("link_annotation") or "reanimated_creature"
    )
    aura.annotations[link_annotation] = creature.object_id
    host._log(
        actor,
        str(effect.get("event_code") or "aura.reanimate"),
        (
            f"{actor} returned {creature.ref} and attached "
            f"{aura.ref} to it."
        ),
        {
            "aura": aura.ref,
            "creature": creature.ref,
        },
        importance=2,
        changed_objects=[aura.object_id, creature.object_id],
        changed_players=[actor],
    )
    return creature.ref

def _attachment_object(host: Any, actor: str, value: str) -> CardInstance:
    identity_matches = [
        card
        for card in host.state.cards.values()
        if card.object_id == value or card.ref.casefold() == value.casefold()
    ]
    if len(identity_matches) == 1:
        return identity_matches[0]
    return host._resolve_object(actor, value, zones={"battlefield"})


def _resolved_attachment_kinds(
    host: Any,
    attachment: CardInstance,
    requested: Any,
) -> tuple[str, ...]:
    types, subtypes, _ = host._type_parts(
        str(read_characteristic_field(host, attachment, "type_line") or "")
    )
    if not attachment_source_allowed(types, subtypes):
        return ()
    kinds = {
        "equipment": "artifact" in types and "equipment" in subtypes,
        "aura": "enchantment" in types and "aura" in subtypes,
        "fortification": "artifact" in types and "fortification" in subtypes,
    }
    # The requested kind identifies the instruction and its log entry.
    # It cannot waive another applicable attachment restriction.
    active = tuple(kind for kind, present in kinds.items() if present)
    if requested is None:
        return active
    primary = str(requested).casefold()
    if primary not in kinds:
        raise GameRuleError("Attach has an unsupported source kind")
    if primary not in active:
        return ()
    return (primary, *(kind for kind in active if kind != primary))


def _aura_destination_is_legal(host, attachment, target_ref: str) -> bool:
    from ..aura import legal_aura_target_refs

    spec = host._compiled_enchant_spec(attachment)
    return spec is not None and target_ref in legal_aura_target_refs(
        host, attachment, spec, controller=attachment.controller, as_target=False,
    )


def _attachment_target_is_legal(
    host: Any,
    attachment: CardInstance,
    creature: CardInstance,
    *,
    attachment_kind: str,
) -> bool:
    if attachment_kind in ("fortification", "equipment"):
        from ..rules.attachment_actions import artifact_attachment_is_legal

        return artifact_attachment_is_legal(
            host, attachment, creature, kind=attachment_kind,
            recipient_type="land" if attachment_kind == "fortification" else "creature",
        )
    return attachment_kind == "aura" and _aura_destination_is_legal(host, attachment, creature.ref)


def _attachment_activation_is_current(host, effect, *, equipment, target, actor):
    if FORTIFY_RESULT in effect:
        marker, key = FORTIFY_RESULT, FORTIFY_SEMANTIC_KEY
        fields = {"source", "target", "attachment_kind"}
    else:
        marker, key = PLANESWALKER_EQUIP_RESULT, PLANESWALKER_EQUIP_SEMANTIC_KEY
        fields = {"equipment", "creature"}
    source = ResolutionEffectSource.from_effect(effect)
    stack = host.state.stack
    item = stack[-1] if stack else None
    if (type(effect[marker]) is not int or effect[marker] != 1
            or set(effect) != fields | {"op", "reason", marker, "_runtime_source"}
            or item is None or item.ref != source.stack_ref or item.kind != "activated_ability"
            or item.semantic_key != key or item.controller != actor
            or item.context.get("currently_resolving") is not True):
        label = "Fortify" if marker == FORTIFY_RESULT else "Equip planeswalker"
        raise GameRuleError(f"{label} requires its resolving ability")
    return (
        source.object_id == item.source_object_id == equipment.object_id
        and source.logical_object_id == equipment.logical_object_id
        and item.targets == [target.ref]
        and target.controller == actor
        and not equipment.phased_out and not target.phased_out
    )


def _resolution_attachment_is_legal(host, effect, attachment, target, *, kinds: tuple[str, ...], actor):
    if not kinds:
        return False
    if uses_controlled_attachment_pair(effect):
        if attachment.controller != actor or target.controller != actor:
            return False
    if FORTIFY_RESULT in effect or PLANESWALKER_EQUIP_RESULT in effect:
        if not _attachment_activation_is_current(host, effect, equipment=attachment, target=target, actor=actor):
            return False
        if FORTIFY_RESULT in effect and (effect.get("attachment_kind") != "fortification"
                                         or kinds[0] != "fortification"):
            return False
    if PLANESWALKER_EQUIP_RESULT in effect:
        if not (
            kinds[0] == "equipment"
            and equipment_attachment_is_legal(host, attachment, target, recipient_type="planeswalker")
        ):
            return False
        kinds = kinds[1:]
    return all(_attachment_target_is_legal(host, attachment, target, attachment_kind=kind)
               for kind in kinds)


def _apply_attach_instruction(host, effect, *, actor, operation, reason):
    from ..manifest import MANIFEST_ATTACHMENT_RESULT
    from .controlled_attachment_batch import commit_attachment_selection

    handled, result = commit_attachment_selection(host, effect, actor=actor, reason=reason)
    if handled:
        return result

    from ..manifest import MANIFEST_AURA_RESULT, commit_manifest_aura
    if MANIFEST_ATTACHMENT_RESULT in effect or MANIFEST_AURA_RESULT in effect:
        from ..rules.manifest_shapes import manifested_attachment_is_current

        try:
            if MANIFEST_AURA_RESULT in effect and "target" not in effect:
                return commit_manifest_aura(host.state.cards, effect)
            if not manifested_attachment_is_current(host.state.cards, effect):
                return None
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
    if TARGETED_EQUIPMENT_VERSION in effect:
        try:
            attachment, recipient = resolve_targeted_equipment_attachment(host, effect, actor=actor)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        if attachment is None or recipient is None:
            return None
        if isinstance(attachment, tuple):
            for ref in attachment:
                _apply_attach(host, {**effect, "source": ref, "target": recipient},
                              actor=actor, operation=operation, reason=reason)
            return None
        effect = {**effect, "source": attachment, "target": recipient}
        if uses_controlled_attachment_pair(effect):
            effect["attachment_kind"] = None
    return _apply_attach(host, effect, actor=actor, operation=operation, reason=reason)


def _apply_attach(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    if ENTRY_ATTACHMENT_VERSION in effect:
        try:
            validate_entry_attachment(effect, resolved=True)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
    legacy_equipment_shape = (
        "equipment" in effect
        and "creature" in effect
        and "source" not in effect
        and "target" not in effect
    )
    has_source = "equipment" in effect or "source" in effect
    has_target = "creature" in effect or "target" in effect
    source_value = effect.get("equipment", effect.get("source"))
    target_value = effect.get("creature", effect.get("target"))
    if not has_source or not has_target:
        raise GameRuleError("Attach requires a source and target")
    if source_value is None or target_value is None:
        if isinstance(effect.get("_runtime_source"), Mapping):
            return None
        raise GameRuleError("Attach requires a source and target")
    attachment_value = str(source_value)
    creature_value = str(target_value)

    attachment = _attachment_object(host, actor, attachment_value)
    if attachment.zone != "battlefield":
        details = {
            ("equipment" if legacy_equipment_shape else "attachment"): attachment.ref,
            "creature": creature_value,
            "reason": reason,
            "result": (
                "equipment_not_on_battlefield"
                if legacy_equipment_shape
                else "source_not_on_battlefield"
            ),
        }
        host._log(
            actor,
            "attachment.no_effect",
            (
                f"{attachment.ref} could not become attached because "
                "it was no longer on the battlefield."
            ),
            details,
            importance=2,
        )
        return None
    # Entry instructions name a creature specifically. Generic battlefield
    # moves instead follow the compiled enchant domain, including players.
    generic_move = (
        "source" in effect and "target" in effect
        and "equipment" not in effect and "creature" not in effect
        and ENTRY_ATTACHMENT_VERSION not in effect and TARGETED_EQUIPMENT_VERSION not in effect
        and PLANESWALKER_EQUIP_RESULT not in effect and FORTIFY_RESULT not in effect
        and not uses_controlled_attachment_pair(effect)
    )
    if creature_value in host.state.players:
        from .controlled_attachment_batch import _commit_player_reattachment

        if (generic_move and not attachment.phased_out and creature_value in host.active_seats
                and _resolved_attachment_kinds(host, attachment, effect.get("attachment_kind")) == ("aura",)
                and _aura_destination_is_legal(host, attachment, creature_value)):
            _commit_player_reattachment(host, actor, attachment, creature_value, reason)
            return creature_value
        return None

    creature = _attachment_object(host, actor, creature_value)
    if attachment.phased_out or creature.phased_out or attachment is creature:
        return None
    if creature.zone != "battlefield":
        details = {
            ("equipment" if legacy_equipment_shape else "attachment"): attachment.ref,
            "creature": creature.ref,
            "reason": reason,
            "result": "creature_not_on_battlefield",
        }
        host._log(
            actor,
            "attachment.no_effect",
            (
                f"{attachment.ref} could not become attached because "
                f"{creature.ref} was no longer on the battlefield."
            ),
            details,
            importance=2,
        )
        return None
    kinds = _resolved_attachment_kinds(host, attachment, effect.get("attachment_kind"))
    if "aura" in kinds and not generic_move:
        target_types, _, _ = host._type_parts(str(read_characteristic_field(host, creature, "type_line") or ""))
        if "creature" not in target_types:
            return None
    if not kinds and not legacy_equipment_shape:
        return None
    if not kinds or not _resolution_attachment_is_legal(
        host, effect, attachment, creature, kinds=kinds, actor=actor
    ):
        if legacy_equipment_shape and not isinstance(effect.get('_runtime_source'), Mapping):
            raise GameRuleError(
                "Attach requires an Equipment and a creature"
            )
        host._log(
            actor,
            "attachment.no_effect",
            f"{attachment.ref} could not legally attach to {creature.ref}.",
            {
                "attachment": attachment.ref,
                "creature": creature.ref,
                "reason": reason,
                "result": "illegal_attachment",
            },
            importance=2,
        )
        return None
    from ..unattachment_triggers import dispatch_unattachment, prepare_equipment_unattachment

    former = (prepare_equipment_unattachment(host, attachment)
              if attachment.attached_to != creature.object_id else None)
    result = _commit_legal_object_attachment(host, actor, attachment, creature, kinds[0], reason,
                                             legacy_equipment_shape=legacy_equipment_shape)
    dispatch_unattachment(host, former)
    return result


def _apply_unattach(host: Any, effect: Mapping[str, Any], *, actor: str,
        operation: str, reason: str) -> Any:
    value = effect.get('source')
    if value is None and isinstance(effect.get('_runtime_source'), Mapping):
        return None
    if value is None:
        raise GameRuleError('Unattach requires a source')
    source = _attachment_object(host, actor, str(value))
    if source.zone != 'battlefield':
        return None
    from ..unattachment_triggers import dispatch_unattachment, prepare_equipment_unattachment
    former = prepare_equipment_unattachment(host, source)
    transition = detach_object(host.state.cards, source, players=host.state.players)
    if transition.changed:
        host._log(actor, 'attachment.unattach', f'{source.ref} became unattached.',
            {'attachment':source.ref, 'reason':reason}, importance=2)
        dispatch_unattachment(host, former)
    return source


def _apply_create_attached_token(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    allowed = {
        "op",
        "source",
        "controller",
        "name",
        "quantity",
        "characteristics",
        "_replacement_selections",
        "_runtime_source",
    }
    source = effect.get("source")
    runtime_source = effect.get("_runtime_source")
    controller = effect.get("controller")
    name = effect.get("name")
    characteristics = effect.get("characteristics")
    if (
        set(effect) - allowed
        or effect.get("quantity") != 1
        or "source" not in effect
        or not (
            isinstance(source, str)
            and bool(source)
            or source is None
            and isinstance(runtime_source, Mapping)
        )
        or (controller is not None and not isinstance(controller, str))
        or not isinstance(name, str)
        or not name
        or not isinstance(characteristics, Mapping)
    ):
        raise GameRuleError("Attached token creation has a closed fixed shape")
    created = host.create_token(
        str(effect.get("controller") or actor),
        name=name,
        quantity=1,
        characteristics=dict(characteristics),
        reason=reason,
        replacement_selections=tuple(
            effect.get("_replacement_selections") or ()
        ),
    )
    if created and source is not None:
        _apply_attach(
            host,
            {
                "attachment_kind": "equipment",
                "source": source,
                "target": created[0],
            },
            actor=actor,
            operation="attach",
            reason=reason,
        )
    return created



def _apply_exchange_artifact_zones(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    del operation
    typed = "schema_version" in effect
    if typed and (
        type(effect["schema_version"]) is not int or effect["schema_version"] != 1
        or set(effect) - {"op", "schema_version", "battlefield_card", "graveyard_card",
                          "_replacement_selections", "reason", "_runtime_source"}
        or not {"battlefield_card", "graveyard_card"} <= set(effect)
        or any(effect[key] is not None and (type(effect[key]) is not str or not effect[key])
               for key in ("battlefield_card", "graveyard_card"))
    ):
        raise GameRuleError("Artifact sacrifice and return requires both authorized target slots")
    battlefield_ref = effect.get("battlefield_card")
    graveyard_ref = effect.get("graveyard_card")
    if not battlefield_ref or not graveyard_ref:
        return None
    try:
        battlefield_card = host._resolve_object(
            actor,
            str(battlefield_ref),
            zones={"battlefield"},
        )
        graveyard_card = host._resolve_object(
            actor,
            str(graveyard_ref),
            zones={"graveyard"},
        )
    except GameRuleError:
        return None
    battlefield_types, _, _ = host._type_parts(
        str(
            read_characteristic_field(host, battlefield_card, "type_line")
            or ""
        )
    )
    graveyard_types, _, _ = host._type_parts(
        str(
            read_characteristic_field(host, graveyard_card, "type_line")
            or ""
        )
    )
    if (
        "artifact" not in battlefield_types
        or "artifact" not in graveyard_types
        or battlefield_card.controller != graveyard_card.owner
        or typed and (battlefield_card.phased_out or not graveyard_card.is_card_object
                      or battlefield_card.controller not in host.active_seats)
    ):
        return None
    movement = {}
    if typed:
        controller = battlefield_card.controller
        selections = effect.get("_replacement_selections", ())
        if not isinstance(selections, (list, tuple)):
            raise GameRuleError("Artifact sacrifice and return replacement choices are malformed")
        movement = {
            "transition_kinds": {battlefield_card.object_id: ZoneTransitionKind.SACRIFICE},
            "destination_controllers": {graveyard_card.object_id: controller},
            "putting_players": {graveyard_card.object_id: controller},
            "replacement_selections": tuple(selections),
        }
    host._move_cards_simultaneously(
        [
            (battlefield_card.object_id, "graveyard"),
            (graveyard_card.object_id, "battlefield"),
        ],
        reason=reason,
        log=True,
        **movement,
    )
    return [battlefield_card.ref, graveyard_card.ref]



def _apply_mill(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    del operation
    from ..rules.source_counter_mill_choice import COMMIT_FIELD, commit_source_counter_mill

    if COMMIT_FIELD in effect:
        return commit_source_counter_mill(host, effect, actor=actor, reason=reason)
    if "scope" in effect:
        from ..milling import mill_player_batch, mill_request
        from ..query_effect_amount_model import OPPONENT_HAND_MILL_KIND, OpponentHandMillCount
        scope = effect.get("scope")
        if (set(effect) - {"op", "scope", "count", "reason", "_runtime_source"}
                or scope not in {"all_active_players", "controller_opponents"}):
            raise GameRuleError("All-player Mill instruction is malformed")
        count = effect.get("count")
        if isinstance(count, Mapping) and count.get("kind") == OPPONENT_HAND_MILL_KIND:
            try:
                count = OpponentHandMillCount.from_dict(count, scope=scope)
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
        elif type(count) is not int or count < 0:
            raise GameRuleError("All-player Mill instruction is malformed")
        results = mill_player_batch(host, tuple(
            mill_request(host, actor=actor, player=seat, count=count, reason=reason)
            for seat in host.apnap_order()
            if effect['scope']!='controller_opponents' or seat!=actor
        ))
        return [ref for result in results for ref in result.refs]
    count = max(0, int(effect.get("count", 1)))
    if not count:
        return []
    result = mill_cards(
        host,
        MillRequest(
            actor=actor,
            player=str(effect.get("player") or actor),
            count=count,
            reason=reason,
        ),
    )
    return list(result.refs)



def _apply_reanimate(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..event_card_return import current_death_source_return_effect
    from ..rules.reanimation_followup import reanimation_entry_handler
    from ..rules.reanimation_subtype_counters import (
        apply_reanimation_subtype_counters, uses_reanimation_subtype_counters,
    )

    from ..rules.ascent_of_the_worthy import (
        apply_reanimate_flying_angel_warrior,
        uses_flying_angel_warrior_reanimation,
    )

    if uses_flying_angel_warrior_reanimation(effect):
        return apply_reanimate_flying_angel_warrior(host, effect, actor=actor, reason=reason)
    from ..rules.linked_exile_counter_reanimate import COMMIT_FIELD, apply_linked_exile_reanimate
    if COMMIT_FIELD in effect:
        return apply_linked_exile_reanimate(host, effect, actor=actor, reason=reason)
    if uses_reanimation_subtype_counters(effect):
        return apply_reanimation_subtype_counters(host, effect, actor=actor, reason=reason)
    if (entry_handler := reanimation_entry_handler(effect)) is not None:
        return entry_handler(host, effect, actor=actor, reason=reason)
    if 'attachment_return' in effect or effect.get('schema_version') == 7:
        return apply_attachment_source_return(host, effect, actor=actor, operation=operation, reason=reason)
    effect = current_death_source_return_effect(host, effect)
    if effect is None:
        return None
    from ..rules.reanimation_toughness_life import (
        RETURNED_TOUGHNESS_LIFE_FIELD, bind_returned_toughness_life, life_from_returned_toughness,
        uses_returned_toughness_life,
    )

    toughness_subject = None
    if uses_returned_toughness_life(effect):
        toughness_subject = bind_returned_toughness_life(host, effect, actor)
        if toughness_subject is None:
            from ..rules.committed_quantity_followups import CommittedQuantityFollowup

            return CommittedQuantityFollowup(())
        effect = {key: value for key, value in effect.items() if key not in {RETURNED_TOUGHNESS_LIFE_FIELD, "target_snapshot"}}
    followup = None
    if effect.get("schema_version") in REANIMATION_FOLLOWUP_VERSIONS:
        from ..continuous_effect_state import ResolutionEffectSource
        from ..rules.reanimation_followup import (
            REANIMATION_FINALITY_SPIRIT_VERSION,
            ReanimationFinalityHaste,
            ReturnedFinalitySpirit,
            apply_finality_spirit_reanimation,
            apply_saga_finality_haste,
            current_linked_subject,
            validate_reanimation_followup,
        )

        if effect.get("card") is None and effect.get("schema_version") == REANIMATION_FINALITY_SPIRIT_VERSION:
            stack_item = host.state.stack[-1] if getattr(host.state, "stack", None) else None
            if stack_item is not None and not stack_item.targets:
                from ..semantic_runtime.values import _empty_scalar_target_is_optional

                if _empty_scalar_target_is_optional(host, stack_item, "target_0"):
                    return None
        try:
            followup = validate_reanimation_followup(effect, materialized=True)
            source = ResolutionEffectSource.from_effect(effect)
        except (ValueError, TypeError) as exc:
            raise GameRuleError(str(exc)) from exc
        subject = effect["target_snapshot"]
        from ..rules.reanimation_followup import ReturnedCreatureQuality, ReturnedCreatureSubtypeTokens
        if isinstance(followup, (ReturnedCreatureQuality, ReturnedCreatureSubtypeTokens)) and effect["controller"] != actor:
            raise GameRuleError("A returned creature must be controlled by the resolving player")
        if isinstance(followup, ReturnedFinalitySpirit):
            return apply_finality_spirit_reanimation(host, effect, actor=actor, source=source, followup=followup, reason=reason)
        if isinstance(followup, ReanimationFinalityHaste):
            return apply_saga_finality_haste(host, effect, actor=actor, source=source, followup=followup, reason=reason)
        if current_linked_subject(host, subject, zone="graveyard") is None:
            if isinstance(followup, (ReturnedCreatureQuality, ReturnedCreatureSubtypeTokens)):
                from ..rules.committed_quantity_followups import CommittedQuantityFollowup

                return CommittedQuantityFollowup(())
            return None
        effect = {key: value for key, value in effect.items() if key not in {"schema_version", "followup", "target_snapshot"}}
    allowed = {
        "op",
        "card",
        "controller",
        "tapped",
        "reason",
        "_replacement_selections",
        "_runtime_source",
        "_aura_target_ref",
    }
    if set(effect) - allowed or not {
        "op",
        "card",
        "controller",
    }.issubset(effect):
        raise GameRuleError("Reanimation effect has an invalid shape")
    if effect.get("op") != REANIMATE_OPERATION:
        raise GameRuleError("Reanimation operation is unsupported")
    controller = effect.get("controller")
    if type(controller) is not str or not controller:
        raise GameRuleError("Reanimation controller is malformed")
    host._require_seat(controller, in_game=True)
    card_ref = effect.get("card")
    if card_ref is None:
        stack_item = host.state.stack[-1] if getattr(host.state, "stack", None) else None
        original_groups = (
            stack_item.context.get("target_groups")
            if stack_item is not None and isinstance(stack_item.context, Mapping)
            else None
        )
        if (
            stack_item is not None
            and isinstance(original_groups, Mapping)
            and original_groups.get("clause_0") == []
        ):
            from ..semantic_runtime.values import _empty_scalar_target_is_optional

            if _empty_scalar_target_is_optional(host, stack_item, "clause_0"):
                return None
        raise GameRuleError("Reanimation card reference is malformed")
    if type(card_ref) is not str or not card_ref:
        raise GameRuleError("Reanimation card reference is malformed")
    tapped = effect.get("tapped", False)
    if type(tapped) is not bool:
        raise GameRuleError("Reanimation tapped state is malformed")
    selections = effect.get("_replacement_selections", ())
    if not isinstance(selections, (list, tuple)):
        raise GameRuleError("Reanimation replacement selections are malformed")
    from ..aura.runtime import effect_aura_target_ref

    aura_target_ref = effect_aura_target_ref(effect)
    card = host._resolve_object(
        actor,
        card_ref,
        zones={"graveyard"},
    )
    types, _, _ = host._type_parts(
        str(
            read_characteristic_field(host, card, "type_line")
            or ""
        )
    )
    if not types.intersection(
        {
            "artifact",
            "battle",
            "creature",
            "enchantment",
            "land",
            "planeswalker",
        }
    ):
        raise GameRuleError(
            "Reanimation effect requires a permanent card"
        )
    entered = host.move_card(
        card.object_id,
        "battlefield",
        controller=controller,
        putting_player=actor,
        tapped=tapped,
        reason=reason,
        semantic_events=True,
        replacement_selections=tuple(selections),
        aura_target_ref=aura_target_ref,
    )
    if toughness_subject is not None:
        return life_from_returned_toughness(host, entered, toughness_subject)
    if followup is not None:
        from ..rules.reanimation_followup import commit_battlefield_entry_followup

        result = commit_battlefield_entry_followup(host, entered, previous_zone_counter=subject["zone_change_counter"],
            actor=actor, source=source, followup=followup)
        if result is not None:
            return result
    return entered



def _apply_exile_all(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..rules.airbend import apply_airbend_creature_set, uses_airbend_creature_set

    if "paid_power_max" in effect or "paid_mana_below" in effect:
        from ..rules.paid_revealed_creature_results import apply_paid_exile
        return apply_paid_exile(host, effect, actor, reason)
    if uses_airbend_creature_set(effect):
        return apply_airbend_creature_set(host, effect, actor=actor, reason=reason)
    from ..rules.airbend_target_announcement import (
        apply_target_announcement_airbend,
        uses_target_announcement_airbend,
    )
    if uses_target_announcement_airbend(effect):
        return apply_target_announcement_airbend(host, effect, actor=actor, reason=reason)
    from ..rules.legend_of_yangchen import (
        apply_airbend_other_nonland,
        uses_airbend_other_nonland,
    )
    if uses_airbend_other_nonland(effect):
        return apply_airbend_other_nonland(host, effect, actor=actor, reason=reason)
    specification = dict(effect.get("filter") or {})
    specification.setdefault("zones", ["battlefield"])
    specification.setdefault("categories", ["permanent"])
    specification.setdefault("min", 0)
    specification.setdefault("max", 10000)
    group = TargetGroup.from_mapping(
        specification,
        default_id="affected",
    )
    source_ref = str(effect.get("source") or "") or None
    refs = [
        str(row["ref"])
        for row in host._target_candidate_rows(actor, group)
        if host._target_row_matches(
            actor,
            group,
            row,
            source_ref=source_ref,
            as_target=False,
        )
    ]
    cards: list[CardInstance] = []
    for ref in refs:
        try:
            card = host._resolve_object(
                actor, ref, zones={"battlefield"}
            )
        except GameRuleError:
            continue
        cards.append(card)
    changes = [(card.object_id, _EXILE_ZONE) for card in cards]
    host._move_cards_simultaneously(changes, reason=reason, log=True)
    return [host.state.cards[object_id].ref for object_id, _ in changes]



def _apply_exile_opponent_graveyards(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    changes: list[tuple[str, str]] = []
    for opponent in host.active_seats:
        if opponent == actor:
            continue
        for object_id in list(
            host.state.players[opponent].zones["graveyard"]
        ):
            changes.append((object_id, "exile"))
    host._move_cards_simultaneously(
        changes,
        reason=reason,
        log=True,
    )
    return [host.state.cards[object_id].ref for object_id, _ in changes]



def _apply_exile_graveyard(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    player = str(effect["player"])
    if player not in host.active_seats:
        raise GameRuleError(
            "Graveyard exile requires an active player"
        )
    changes = [
        (object_id, "exile")
        for object_id in list(
            host.state.players[player].zones["graveyard"]
        )
    ]
    host._move_cards_simultaneously(
        changes,
        reason=reason,
        log=True,
    )
    return [
        host.state.cards[object_id].ref
        for object_id, _ in changes
    ]



def _apply_destroy_selected(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    refs: list[str] = []
    for raw_ref in effect.get("cards") or []:
        if raw_ref is None:
            continue
        try:
            card = host._resolve_object(
                actor,
                str(raw_ref),
                zones={"battlefield"},
            )
        except GameRuleError:
            continue
        refs.append(card.ref)
    result = destroy_permanent_refs(
        host,
        refs,
        actor=actor,
        reason=reason,
        regeneration_prohibited=effect.get("regeneration_prohibited") is True,
    )
    return [
        host.state.cards[object_id].ref
        for object_id in result.destroyed_object_ids
    ]



def _fixed_characteristic_keywords(
    effect: Mapping[str, Any],
) -> tuple[str, ...]:
    if "keywords" not in effect:
        return ()
    raw_keywords = effect["keywords"]
    if not isinstance(raw_keywords, list):
        raise GameRuleError("Fixed characteristic keywords must be a list")
    keywords = tuple(raw_keywords)
    if (
        not keywords
        or any(type(keyword) is not str for keyword in keywords)
        or len(set(keywords)) != len(keywords)
        or any(
            keyword not in FIXED_CHARACTERISTIC_KEYWORDS
            for keyword in keywords
        )
    ):
        raise GameRuleError(
            "Fixed characteristic keywords must be unique supported keywords"
        )
    return keywords


def _apply_modify_all_matching_permanents_until_end_of_turn(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..rules.relative_exile_protection import FIELD as RELATIVE_EXILE_FIELD, apply_relative_exile_protection

    if RELATIVE_EXILE_FIELD in effect:
        return apply_relative_exile_protection(host, effect, actor=actor)
    from ..rules.entry_death_shrink import FIELD as ENTRY_DEATH_SHRINK_FIELD, apply_entry_death_shrink

    if ENTRY_DEATH_SHRINK_FIELD in effect:
        try:
            return apply_entry_death_shrink(host, effect, actor=actor, commit_stats=_commit_temporary_stat_set)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    from ..rules.chosen_creature_departure import CHOSEN_CREATURE_DEBUFF
    from ..rules.combat_keyword_share import VERSION as COMBAT_KEYWORD_SHARE_VERSION
    from ..rules.attack_food_bonus import ATTACK_FOOD_STATS_VERSION_FIELD
    from ..rules.same_name_creature_modifiers import SAME_NAME_STAT_VERSION_FIELD, resolve_same_name_creature_stats
    from ..rules.target_player_stat_untap import TARGET_PLAYER_STAT_UNTAP_VERSION
    from ..rules.creature_stat_counter_set import STAT_MEMBERS_FIELD
    from .combat_keyword_share import apply_combat_keyword_share

    if STAT_MEMBERS_FIELD in effect:
        from .creature_stat_counter_set import revalidate_other_creature_stat_members

        try:
            affected = revalidate_other_creature_stat_members(host, effect, actor=actor)
        except (ContinuousEffectStateError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        return _commit_temporary_stat_set(host, effect, affected, actor=actor,
                                          power_delta=effect["power"], toughness_delta=effect["toughness"])
    if CHOSEN_CREATURE_DEBUFF in effect:
        from .chosen_creature_departure import apply_chosen_creature_debuff

        return apply_chosen_creature_debuff(host, effect, actor=actor, commit_stats=_commit_temporary_stat_set)
    if COMBAT_KEYWORD_SHARE_VERSION in effect:
        return apply_combat_keyword_share(host, effect, actor=actor)
    from ..rules.counter_snapshot_protection import FIELD as COUNTER_SNAPSHOT_FIELD

    if COUNTER_SNAPSHOT_FIELD in effect:
        from .counter_snapshot_protection import apply_counter_snapshot_protection

        return apply_counter_snapshot_protection(host, effect, actor=actor, reason=reason)
    from ..rules.other_attacker_power import DIRECT, FIELD as BONUS_FIELD, resolve as resolve_bonus

    if BONUS_FIELD in effect or DIRECT in effect:
        try:
            power, affected = resolve_bonus(host, effect, actor)
        except (TypeError, ValueError, KeyError, ContinuousEffectStateError) as exc:
            raise GameRuleError(str(exc)) from exc
        if not power or not affected:
            return []
        return _commit_temporary_stat_set(host, effect, affected, actor=actor,
                                          power_delta=power, toughness_delta=power)
    if ATTACK_FOOD_STATS_VERSION_FIELD in effect:
        return _apply_attack_food_stats(host, effect, actor=actor, reason=reason)
    if TARGET_PLAYER_STAT_UNTAP_VERSION in effect:
        return _apply_target_player_stats_then_untap(host, effect, actor=actor, reason=reason)
    if SAME_NAME_STAT_VERSION_FIELD in effect:
        try:
            spec, affected = resolve_same_name_creature_stats(host, effect)
        except (ContinuousEffectStateError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        return _commit_temporary_stat_set(
            host, effect, affected, actor=actor, power_delta=spec.power, toughness_delta=spec.toughness,
        )
    if 'event_player_set_version' in effect:
        from ..rules.event_player_modifiers import prepare_event_player_modifier_runtime
        try:effect=prepare_event_player_modifier_runtime(host,effect)
        except (TypeError,ValueError,KeyError) as exc:raise GameRuleError(str(exc)) from exc
        if effect is None:return []
    from ..next_turn_effect import split_next_turn_effect

    try:
        effect, next_turn = split_next_turn_effect(effect)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if next_turn and host.state.continuous_effects is None:
        raise GameRuleError("Next-turn expiry requires the resolution effect journal")
    expiry_player = actor if next_turn else None
    from ..rules.source_protection_choice_shapes import (
        PROTECTION_COLOR_FIELDS, validate_creature_protection_result,
    )

    chosen_protection_field = next((field for field in PROTECTION_COLOR_FIELDS if field in effect), None)
    keywords = () if chosen_protection_field is not None else _fixed_characteristic_keywords(effect)
    from ..rules.fixed_resolution_characteristic_shapes import (
        EACH_COLOR_PROTECTION_FIELD, fixed_set_each_color_protection_is_closed,
    )

    raw_predicate = effect.get("predicate")
    if raw_predicate is not None:
        try:
            predicate = ObjectQuerySpec.from_dict(raw_predicate)
        except ObjectQueryError as exc:
            raise GameRuleError(str(exc)) from exc
        power_delta = int(effect.get("power", 0))
        toughness_delta = int(effect.get("toughness", 0))
    else:
        amount = int(effect.get("amount", 0))
        scale = int(effect.get("scale", 1))
        required_type = str(
            effect.get("required_type") or ""
        ).casefold()
        if amount < 0 or not required_type:
            raise GameRuleError("Mass modification parameters are invalid")
        power_delta = int(effect.get("power_delta", 0)) + amount * scale
        toughness_delta = (
            int(effect.get("toughness_delta", 0)) + amount * scale
        )
        predicate = ObjectQuerySpec(
            zones=("battlefield",),
            types_all=(required_type,),
        )
    fragments = ()
    if EACH_COLOR_PROTECTION_FIELD in effect:
        if (next_turn or host.state.continuous_effects is None or not keywords
                or not fixed_set_each_color_protection_is_closed(effect, predicate, controller=actor)):
            raise GameRuleError("Protection from each color requires a closed resolution creature set")
        from ..ability_fragments import ProtectionQualityKind, ProtectionSpec, ability_fragment_to_dict

        fragments = tuple(
            ability_fragment_to_dict(ProtectionSpec(ProtectionQualityKind.COLOR, color))
            for color in "WUBRG"
        )
    elif chosen_protection_field is not None:
        if next_turn or host.state.continuous_effects is None:
            raise GameRuleError("Chosen color protection requires its ordinary until-end-of-turn grant")
        from ..ability_fragments import ProtectionQualityKind, ProtectionSpec, ability_fragment_to_dict

        try:
            color = validate_creature_protection_result(effect, actor, chosen_protection_field)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        fragments = (ability_fragment_to_dict(ProtectionSpec(ProtectionQualityKind.COLOR, color)),)
    try:
        affected = matching_battlefield_objects(host, predicate)
    except ContinuousEffectStateError as exc:
        raise GameRuleError(str(exc)) from exc
    return _commit_temporary_stat_set(
        host, effect, affected, actor=actor, power_delta=power_delta, toughness_delta=toughness_delta,
        keywords=keywords, expiry_player=expiry_player, fragments=fragments,
    )


def _apply_attack_food_stats(host, effect, *, actor, reason):
    from ..public_tap_state_sets import commit_public_tap_state_snapshot, snapshot_public_tap_state
    from ..rules.attack_food_bonus import resolve_attack_food_stats

    try:
        affected, food_entered = resolve_attack_food_stats(host, effect, actor=actor)
        snapshot = snapshot_public_tap_state(affected)
        changed = _commit_temporary_stat_set(host, effect, affected, actor=actor, power_delta=1, toughness_delta=1)
        if food_entered:
            commit_public_tap_state_snapshot(host, snapshot, actor=actor, tapped=False, reason=reason)
            _commit_temporary_stat_set(host, effect, affected, actor=actor, power_delta=2, toughness_delta=2)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    return changed


def _apply_target_player_stats_then_untap(host, effect, *, actor, reason):
    from ..public_tap_state_sets import commit_public_tap_state_snapshot, snapshot_public_tap_state
    from ..rules.target_player_stat_untap import ControllerSubtypeStatUntapSpec, decode_target_player_stat_untap

    try:
        spec, player = decode_target_player_stat_untap(effect, resolved=True)
        if isinstance(spec, ControllerSubtypeStatUntapSpec) and player != actor:
            raise ValueError("Controller subtype stats and untap require the resolving controller")
        if player not in host.affected_permanent_active_seats():
            return []
        affected = matching_battlefield_objects(host, spec.receivers(player))
        snapshot = snapshot_public_tap_state(affected)
        changed = _commit_temporary_stat_set(
            host, effect, affected, actor=actor, power_delta=spec.power, toughness_delta=spec.toughness,
        )
        commit_public_tap_state_snapshot(host, snapshot, actor=actor, tapped=False, reason=reason)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    return changed


def _commit_temporary_stat_set(host, effect, affected, *, actor, power_delta, toughness_delta,
                              keywords=(), expiry_player=None, fragments=()):
    affected_ids = [card.object_id for card in affected]
    if host.state.continuous_effects is not None:
        try:
            source = resolution_effect_source(host, effect)
            if (
                "keywords" not in effect
                or power_delta
                or toughness_delta
            ):
                create_resolution_continuous_effect(
                    host,
                    source=source,
                    targets=affected,
                    layer=Layer.POWER_TOUGHNESS,
                    sublayer="7c",
                    operations=(
                        ContinuousOperation(
                            "modify_power_toughness",
                            [power_delta, toughness_delta],
                        ),
                    ),
                    expires_on_next_turn_of=expiry_player,
                )
            if keywords or fragments:
                create_resolution_continuous_effect(
                    host,
                    source=source,
                    targets=affected,
                    layer=Layer.ABILITY,
                    sublayer="6",
                    operations=(
                        *(ContinuousOperation("add_ability", keyword) for keyword in keywords),
                        *(ContinuousOperation("add_ability_fragment", fragment) for fragment in fragments),
                    ),
                    expires_on_next_turn_of=expiry_player,
                )
        except ContinuousEffectStateError as exc:
            raise GameRuleError(str(exc)) from exc
    else:
        for card in affected:
            until_end = card.annotations.setdefault(
                "until_end_of_turn", {}
            )
            until_end["power"] = (
                int(until_end.get("power", 0)) + power_delta
            )
            until_end["toughness"] = (
                int(until_end.get("toughness", 0)) + toughness_delta
            )
            card.temporary_keywords = unique_preserving_order(
                [*card.temporary_keywords, *keywords]
            )
    host._log(
        actor,
        str(effect.get("event_code") or "effect.mass_modify"),
        (
            f"Matching permanents got {power_delta:+d}/{toughness_delta:+d} "
            "until end of turn."
        ),
        {
            "amount": effect.get("amount"),
            "power_delta": power_delta,
            "toughness_delta": toughness_delta,
            "keywords": list(keywords),
            "objects": [
                host.state.cards[object_id].ref
                for object_id in affected_ids
            ],
        },
        importance=2,
        changed_objects=affected_ids,
    )
    return [
        host.state.cards[object_id].ref
        for object_id in affected_ids
    ]



def _apply_pump_controlled_creatures(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    amount = int(effect.get("amount", 0))
    minimum = int(effect.get("minimum_amount", 0))
    if amount < minimum:
        return []
    keywords = [
        str(value)
        for value in effect.get("keywords", [])
    ]
    predicate = ObjectQuerySpec(
        zones=("battlefield",),
        controller=actor,
        types_all=("creature",),
    )
    affected = matching_battlefield_objects(host, predicate)
    changed = [card.object_id for card in affected]
    if host.state.continuous_effects is not None:
        try:
            if amount:
                create_resolution_continuous_effect(
                    host,
                    source=resolution_effect_source(host, effect),
                    targets=affected,
                    layer=Layer.POWER_TOUGHNESS,
                    sublayer="7c",
                    operations=(
                        ContinuousOperation(
                            "modify_power_toughness", [amount, amount]
                        ),
                    ),
                )
            if keywords:
                create_resolution_continuous_effect(
                    host,
                    source=resolution_effect_source(host, effect),
                    targets=affected,
                    layer=Layer.ABILITY,
                    sublayer="6",
                    operations=tuple(
                        ContinuousOperation("add_ability", keyword)
                        for keyword in keywords
                    ),
                )
        except ContinuousEffectStateError as exc:
            raise GameRuleError(str(exc)) from exc
    else:
        for card in affected:
            until_end = card.annotations.setdefault(
                "until_end_of_turn", {}
            )
            until_end["power"] = int(
                until_end.get("power", 0)
            ) + amount
            until_end["toughness"] = int(
                until_end.get("toughness", 0)
            ) + amount
            card.temporary_keywords = unique_preserving_order(
                [*card.temporary_keywords, *keywords]
            )
    host._log(
        actor,
        "effect.creature_pump",
        f"{actor}'s creatures got +{amount}/+{amount}.",
        {
            "amount": amount,
            "keywords": keywords,
            "objects": [
                host.state.cards[object_id].ref
                for object_id in changed
            ],
        },
        importance=2,
        changed_objects=changed,
        changed_players=[actor],
    )
    return [
        host.state.cards[object_id].ref
        for object_id in changed
    ]



def _apply_shuffle_graveyard_bottom_random(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    moved_by_player: dict[str, list[str]] = {}
    for seat, graveyard_ids in graveyard_bottom_orders(host, effect.get("players")):
        if not graveyard_ids:
            moved_by_player[seat] = []
            continue
        host._move_cards_simultaneously(
            [
                (object_id, "library")
                for object_id in graveyard_ids
            ],
            reason=reason,
            log=False,
        )
        library = host.state.players[seat].zones["library"]
        moved_set = set(graveyard_ids)
        remaining_ids = [
            object_id
            for object_id in library
            if object_id not in moved_set
        ]
        library[:] = [*graveyard_ids, *remaining_ids]
        moved_by_player[seat] = [
            host.state.cards[object_id].ref
            for object_id in graveyard_ids
        ]
        host._log(
            actor,
            "graveyard.bottom",
            (
                f"{seat} put {len(graveyard_ids)} graveyard "
                "card(s) on the bottom in a random order."
            ),
            {
                "player": seat,
                "count": len(graveyard_ids),
                "reason": reason,
            },
            importance=2,
            changed_objects=graveyard_ids,
            changed_players=[seat],
        )
    return moved_by_player



def _apply_reveal_top_permanent(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    seat = str(effect.get("player") or actor)
    library = host.state.players[seat].zones["library"]
    if not library:
        return None
    card = host.state.cards[library[-1]]
    card.known_to = list(host.seats)
    card.revealed_to = list(host.seats)
    host._log(
        actor,
        "library.reveal",
        f"{seat} revealed {card.ref} {card.printed_name}.",
        {"player": seat, "object": card.ref},
        importance=2,
        changed_objects=[card.object_id],
    )
    data = host._effective_card_data(card)
    types, _, _ = host._type_parts(
        str(data.get("type_line") or "")
    )
    if types.intersection(
        {
            "artifact",
            "battle",
            "creature",
            "enchantment",
            "land",
            "planeswalker",
        }
    ):
        host.move_card(
            card.object_id,
            "battlefield",
            controller=seat,
            putting_player=seat,
            reason=reason,
            semantic_events=True,
        )
    return card.ref


HANDLERS = {
    'recover_source_result': apply_recover_source_result,
    'linked_exile_return': resolve_linked_exile_return,
    'return_linked_exiled_objects': return_linked_exiled_objects,
    EXILE_VEHICLE_DAMAGE: resolve_vehicle_damage_land_play,
    APPLY_VOYAGE_CHOICE: resolve_voyage_choice,
    'prepare_graveyard_creature_aura': _apply_prepare_graveyard_creature_aura,
    'reanimate_attached_creature_aura': _apply_reanimate_attached_creature_aura,
    'attach': _apply_attach_instruction,
    'unattach': _apply_unattach,
    'create_attached_token': _apply_create_attached_token,
    'bestow_prepare': _apply_bestow_prepare,
    'bounce': _apply_bounce_or_destroy_or_discard_or_exile_or_move_or_sacrifice,
    'destroy': _apply_bounce_or_destroy_or_discard_or_exile_or_move_or_sacrifice,
    'destroy_selected': _apply_destroy_selected,
    'discard': _apply_bounce_or_destroy_or_discard_or_exile_or_move_or_sacrifice,
    'exile': _apply_bounce_or_destroy_or_discard_or_exile_or_move_or_sacrifice,
    'exile_all': _apply_exile_all,
    'exile_graveyard': _apply_exile_graveyard,
    'exile_opponent_graveyards': _apply_exile_opponent_graveyards,
    'exile_opponents_graveyards_for_turn_cast': apply_exile_pool_cast,
    'exile_for_linked_loyalty_emblem': apply_linked_loyalty_emblem_exile,
    UNCAST_HAND_RETURN: apply_uncast_hand_return,
    'return_opponents_graveyard_exile_pool': apply_return_exile_pool,
    'exile_top_library_card': apply_exile_top_library_card,
    'mill': _apply_mill,
    'move': _apply_bounce_or_destroy_or_discard_or_exile_or_move_or_sacrifice,
    'move_if_in_zone': apply_move_if_in_zone,
    'pump_controlled_creatures': _apply_pump_controlled_creatures,
    REANIMATE_OPERATION: wrap_gift_reanimation(_apply_reanimate),
    'reveal_top_permanent': _apply_reveal_top_permanent,
    'sacrifice': _apply_bounce_or_destroy_or_discard_or_exile_or_move_or_sacrifice,
    'shuffle_graveyard_bottom_random': _apply_shuffle_graveyard_bottom_random,
    'shuffle_into_library': apply_shuffle_into_library,
    'modify_all_matching_permanents_until_end_of_turn': _apply_modify_all_matching_permanents_until_end_of_turn,
    'exchange_artifact_zones': _apply_exchange_artifact_zones,
}

"""Per-effect binding helpers used by semantic value effect-mapping resolution."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Mapping

from ..affected_permanents import KICKED_ENTRY_DESTRUCTION_FIELD
from ..cast_origin_replacement import (
    CAST_ORIGIN_REPLACEMENT_VERSIONS,
    is_main_phase_cast_replacement,
    was_cast_during_own_main_phase,
)
from ..library_bottom_result_model import LIBRARY_BOTTOM_RESULT_OPERATION, LibraryBottomResultSpec
from ..linked_exile_return_model import SELECTED_EXILE_QUANTITY_KIND, conditional_exile_soldier_token
from ..rules.combat_point_counters import bind_point_game_loss, uses_point_game_loss
from .context import SemanticNodeError
from .query_effect_amounts import resolve_cast_x_amount

if TYPE_CHECKING:
    from .values import SemanticValueHost


def _resolve_kicked_entry_destruction(host, effect, item):
    from . import values as _values
    from ..affected_permanents import KickedEntryDestructionSpec

    try:
        spec = KickedEntryDestructionSpec.from_effect(effect)
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    facts = item.context
    cast_option = facts.get("cast_option")
    counter = facts.get("card_zone_change_counter")
    origin = facts.get("from")
    source_id = item.source_object_id
    first_token_entry = facts.get("token") is True and origin in ("stack", "outside")
    if (item.kind != "triggered_ability" or facts.get("event") != "permanent.enter"
            or facts.get("to") != "battlefield" or type(counter) is not int or counter < 0
            or counter == 0 and not first_token_entry
            or type(source_id) is not str or not source_id
            or facts.get("source_logical_object_id") != f"{source_id}@{counter}"
            or cast_option not in (None, "kicked")
            or cast_option == "kicked" and origin != "stack"):
        raise SemanticNodeError("Kicked entry destruction requires the committed self-entry occurrence")
    source_ref = _values.resolve_semantic_value(host, effect["source"], item)
    affected = spec.affected_set(kicked=cast_option == "kicked", source_ref=source_ref)
    return {"op": "destroy_all", "source": source_ref, "set": affected.to_dict()}


def _resolve_fixed_object_action(host, value, item):
    from . import values as _values
    from ..delayed_object_model import is_forced_block_status_effect, validate_forced_block_status_effect

    if is_forced_block_status_effect(value):
        try:
            validate_forced_block_status_effect(value, compiled=True)
        except (ValueError, TypeError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        ref = _values.resolve_semantic_value(host, value["object"], item)
        if ref is None:
            return {**value, "object": None}
        snapshot = item.context.get("target_snapshots", {}).get(ref)
        if (not isinstance(snapshot, Mapping) or snapshot.get("zone") != "battlefield"
                or type(snapshot.get("object_id")) is not str
                or type(snapshot.get("zone_change_counter")) is not int):
            raise SemanticNodeError("The blocked-status effect lost its announced attacking incarnation")
        identity = f"{snapshot['object_id']}@{snapshot['zone_change_counter']}"
        return {**value, "object": {"reference": ref, "logical_object_id": identity}}
    from ..rules.reanimation_followup import current_linked_subject, validate_linked_departure

    try:
        subject = validate_linked_departure(value)
    except (ValueError, TypeError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    return {**value, "object": None} if current_linked_subject(host, subject, zone="battlefield") is None else dict(value)


def _resolve_library_bottom_result(host, value, item):
    from . import values as _values
    try:
        if "_replacement_selections" in value:
            retained = {key: child for key, child in value.items() if key != "_replacement_selections"}
            spec = LibraryBottomResultSpec.from_effect(retained, actor=item.controller)
            role = "$target.0" if spec.targets_player else "$controller"
            if retained["player"] != _values.resolve_semantic_value(host, role, item):
                raise ValueError("Library-bottom replacement changed its printed library role")
            return dict(value)
        LibraryBottomResultSpec.from_effect(value)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    return {**value, "player": _values.resolve_semantic_value(host, value["player"], item)}


def _bind_condition_cast_fact(host, value, item):
    from . import values as _values
    from ..resolution_conditions import validate_resolution_condition_instruction
    from ..rules.foretold_spell_conditions import FORETOLD_CAST_VERSION

    try:
        validate_resolution_condition_instruction(value)
        if value["schema_version"] == FORETOLD_CAST_VERSION:
            from ..cast_lifecycles import was_foretold

            fact = was_foretold(item)
        elif is_main_phase_cast_replacement(value):
            fact = was_cast_during_own_main_phase(item)
        elif value["schema_version"] in CAST_ORIGIN_REPLACEMENT_VERSIONS:
            fact = _values.was_cast_from_origin(item, value["schema_version"])
        else:
            fact = _values.resolve_semantic_value(host, value["cast_fact"], item)
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    if value["schema_version"] == 10:
        from ..kicked_target_model import PREFIX_MANA
        child = value["effects"][0]
        if child.get("amount") == PREFIX_MANA:
            amount = item.context.get("kicked_prefix_mana_value")
            if type(amount) is not int or amount < 0:
                raise SemanticNodeError("Invalid original target mana value")
            value = {**value, "effects": [{**child, "amount": amount}]}
    return {**value, "player": _values.resolve_semantic_value(host, value["player"], item), "cast_fact": fact}


def _bind_conditional_exile_token(value, item):
    quantity = value.get("quantity")
    if value.get("op") == "create_token" and isinstance(quantity, Mapping) and quantity.get("kind") == SELECTED_EXILE_QUANTITY_KIND:
        from ..linked_exile_return import committed_conditional_exile_count
        from ..replacement.immutable import FrozenMap, thaw_value

        token = conditional_exile_soldier_token()
        if (set(quantity) != {"kind", "schema_version", "binding_id"} or type(quantity["schema_version"]) is not int
                or quantity["schema_version"] != 1 or type(quantity["binding_id"]) is not str
                or thaw_value(FrozenMap({**value, "quantity": 1})) != token):
            raise SemanticNodeError("Conditional exile token result has an invalid shape")
        try:
            count = committed_conditional_exile_count(item, quantity["binding_id"])
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return {**token, "controller": item.controller, "quantity": count}
    return None


def _resolve_stack_counter_followup(host, value, item):
    from . import values as _values
    from ..rules.stack_counter_followup import (
        captured_stack_target_mana_value, counter_library_position_is_applicable, materialize_stack_counter_followup,
    )

    source = host.state.cards.get(item.card_object_id or "")
    try:
        from ..rules.counter_paid_wizard import is_paid_wizard_counter, bind_paid_wizard_counter

        if is_paid_wizard_counter(value):
            return bind_paid_wizard_counter(host, item, value, lambda operand: _values.resolve_semantic_value(host, operand, item))
        if value["op"] == "resolve_stack_counter_name_scan":
            from ..rules.stack_counter_name_scan import bind_counter_name_scan

            target = _values.resolve_semantic_value(host, value["stack"], item)
            return bind_counter_name_scan(host, item, value, target_ref=target)
        return materialize_stack_counter_followup(
            value, resolve=lambda operand: _values.resolve_semantic_value(host, operand, item), snapshot=host._target_snapshot,
            mana_value=lambda ref: captured_stack_target_mana_value(host, ref),
            library_position=lambda ref: counter_library_position_is_applicable(host, ref),
            spell_source_ref=source.ref if source is not None and source.zone == "stack" else None,
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticNodeError(str(exc)) from exc


def _resolve_token_copy_creation(host, value, item):
    from . import values as _values
    from ..token_copy_recipes import TokenCopyRecipeSpec

    try:
        recipe = TokenCopyRecipeSpec.from_dict(value["copy_spec"])
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    # The nested reference declares capture; the copy owner resolves it later.
    return {key: recipe.to_dict() if key == "copy_spec" else _values.resolve_semantic_value(host, child, item)
            for key, child in value.items()}


def _resolve_landfall_plains_return(host, value, item):
    from ..rules.entry_type_return import bind_landfall_return

    try:
        return bind_landfall_return(host, value, item)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticNodeError(str(exc)) from exc


def _resolve_shared_entry_return(host, value, item):
    from ..rules.entry_type_return import bind_shared_entry_return

    try:
        return bind_shared_entry_return(host, value, item)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticNodeError(str(exc)) from exc


def _resolve_event_fact_mapping(host, value, item):
    from . import values as _values
    from ..rules.source_subtype_progression import uses_ring_damage_outcome

    if uses_ring_damage_outcome(value):
        return _bind_ring_damage_outcome(host, value, item)
    from ..rules.attacker_mana_payment import (
        ATTACKER_PAYER_REFERENCE, is_attacker_payment, original_attacker_controller,
    )
    from ..rules.cast_trigger_life_payment import CAST_TRIGGER_LIFE_PAYMENT_FIELD, materialize_cast_trigger_life_payment
    from ..rules.opponent_event_mana_payment import (
        materialize_opponent_source_power_payment, uses_opponent_source_power_payment,
    )
    from ..rules.named_cast_win import bind_named_cast_win, uses_named_cast_win

    try:
        if is_attacker_payment(value) and value.get("player") == ATTACKER_PAYER_REFERENCE:
            return _values.resolve_semantic_value(host, {**value, "player": original_attacker_controller(host, item)}, item)
        if CAST_TRIGGER_LIFE_PAYMENT_FIELD in value:
            return materialize_cast_trigger_life_payment(value, item)
        if uses_opponent_source_power_payment(value) and "source_power" in value:
            return materialize_opponent_source_power_payment(host, value, item)
        if uses_named_cast_win(value):
            return bind_named_cast_win(host, value, item)
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    return None


def _resolve_deferred_effect_mapping(host, value, item, deferred_field):
    from ..rules.committed_mill_cards import MilledManaDamage, uses_milled_mana_damage
    from ..rules.controlled_destruction_source_counters import (
        ControlledDestructionSourceCounters, uses_controlled_destruction_source_counters,
    )

    followup = value[deferred_field]
    if uses_controlled_destruction_source_counters(value):
        try:
            if followup.get("stack_ref") == "$stack":
                ControlledDestructionSourceCounters.from_dict(followup)
                followup = ControlledDestructionSourceCounters(item.ref).to_dict()
            elif ControlledDestructionSourceCounters.from_dict(followup, resolved=True).stack_ref != item.ref:
                raise ValueError("Destruction reward lost its resolving stack reference")
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
    elif uses_milled_mana_damage(value):
        try:
            followup = MilledManaDamage.from_dict(followup).bind_opponent(item).to_dict()
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
    preceding_action = {key: child for key, child in value.items() if key != deferred_field}
    from .value_effect_mapping import _resolve_effect_mapping

    return {**_resolve_effect_mapping(host, preceding_action, item), deferred_field: followup}


def _bind_ring_damage_outcome(host, value, item):
    from . import values as _values
    from ..ring_model import RING_TEMPTATION_OPERATION
    from ..ring_state import current_ring_state
    from ..rules.source_subtype_progression import ring_damage_outcome_dependencies

    try:
        ring_damage_outcome_dependencies(value)
        actor = _values.resolve_semantic_value(host, value["player"], item)
        victim = _values.resolve_semantic_value(host, value["damaged_player"], item)
        if (actor != item.controller or actor not in host.state.players or victim not in host.state.players
                or item.context.get("combat") is not True or item.context.get("target_kind") != "player"):
            raise ValueError("The Ring damage branch lost its original player-damage occurrence")
        ring = current_ring_state(host, actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    if ring is not None and ring.temptation_count >= 4:
        return {"op": "lose_game", "player": victim}
    return {"op": RING_TEMPTATION_OPERATION, "player": actor}


def _bind_target_damage(host, value, item):
    from ..announced_damage import ANNOUNCED_DAMAGE_EFFECT_FIELD, bind_announced_damage_recipients
    from ..rules.combat_player_creature_damage import (
        uses_combat_player_creature_damage, validate_combat_player_creature_damage_occurrence,
    )
    from ..rules.announced_x_damage_sets import SCALED_ANNOUNCED_TARGET_DAMAGE_FIELD, bind_scaled_announced_target_damage

    from ..rules import controlled_creature_damage

    if controlled_creature_damage.FIELD in value:
        return controlled_creature_damage.bind(host, value, item)
    if "shared_creature_type_damage" in value:
        from ..rules.targeted_time import bind_damage
        return bind_damage(host, value, item)
    if "fixed_target_role_damage" in value:
        from ..rules.fixed_damage_roles import bind_fixed_damage_roles

        value = bind_fixed_damage_roles(host, value, item)
    if "fixed_target_controller_damage" in value:
        from ..rules.fixed_dual_damage import bind_fixed_dual_damage

        value = {**value, "fixed_target_controller_damage": bind_fixed_dual_damage(host, value, item)}
    if SCALED_ANNOUNCED_TARGET_DAMAGE_FIELD in value:
        value = bind_scaled_announced_target_damage(
            host, value, item, amount=(value["amount"] if value[SCALED_ANNOUNCED_TARGET_DAMAGE_FIELD] == 2
                                       else resolve_cast_x_amount(value["amount"], item)),
        )
    if value.get(ANNOUNCED_DAMAGE_EFFECT_FIELD) is True:
        total, recipients = bind_announced_damage_recipients(host, value, item)
        value = {**value, "amount": total, ANNOUNCED_DAMAGE_EFFECT_FIELD: recipients}
    if uses_combat_player_creature_damage(value):
        validate_combat_player_creature_damage_occurrence(host, value, item)
    return value


def _resolve_counted_source_result(host, value, item):
    from ..rules.combat_point_counters import bind_attack_counter_hand_win, uses_attack_counter_hand_win

    if uses_attack_counter_hand_win(value):
        try:
            return bind_attack_counter_hand_win(host, value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if uses_point_game_loss(value):
        return bind_point_game_loss(host, value, item)
    from ..rules.attack_trigger_copy import resolved_quest_copy, uses_quest_copy

    if uses_quest_copy(value):
        try:
            return resolved_quest_copy(host, value, item)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    return None


def _resolve_granting_attachment_sacrifice(host: SemanticValueHost, item: Any) -> str | None:
    from ..granted_activation_model import (
        GRANTING_ATTACHMENT_PAYMENT_FIELD, GrantingAttachmentPayment, GrantingAttachmentPaymentKind,
    )

    try:
        payment = GrantingAttachmentPayment.from_dict(item.context.get(GRANTING_ATTACHMENT_PAYMENT_FIELD))
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    identity = payment.granting_object
    if payment.kind is not GrantingAttachmentPaymentKind.SACRIFICE or identity is None:
        raise SemanticNodeError('The resolved cost requires the original granting Equipment sacrifice')
    card = host.state.cards.get(identity.object_id)
    if (card is None or card.zone != 'battlefield' or card.phased_out
            or card.logical_object_id != identity.logical_object_id):
        return None
    return card.ref


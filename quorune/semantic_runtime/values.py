from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import re
from typing import Any, Callable, Mapping, Protocol

from ..attachment_references import (
    AttachmentReferenceError,
    AttachmentReferenceSpec,
    resolve_source_attachment,
)
from ..cast_origin_replacement import (
    CAST_ORIGIN_REPLACEMENT_VERSIONS, CAST_REPLACEMENT_VERSIONS, is_main_phase_cast_replacement,
    was_cast_during_own_main_phase, was_cast_from_origin,
)
from ..linked_exile_return_model import SELECTED_EXILE_QUANTITY_KIND, conditional_exile_soldier_token
from ..station import StationAbilityError, station_resolution_power
from ..spell_mana_conditions import ACTUAL_CAST_MANA_TOTAL_KIND, CAST_MANA_UNITS_KIND
from ..affected_permanents import KICKED_ENTRY_DESTRUCTION_FIELD
from ..graveyard_exile_token_model import GRAVEYARD_EXILE_TOKEN_OPERATION
from ..rules.graveyard_exile_type_outcomes import GRAVEYARD_EXILE_TYPE_OUTCOME_OPERATION
from ..rules.combat_point_counters import bind_point_game_loss, uses_point_game_loss
from ..paid_sacrifice_conditions import PAID_SACRIFICE_CONDITION_VALUE
from ..query_effect_amount_model import (
    PUBLIC_QUERY_AMOUNT_KIND,
    CAST_X_AMOUNT_KIND,
    PublicQueryAmountError,
)

from ..granted_activation_model import GRANTING_ATTACHMENT_SACRIFICE_REF
from .context import SemanticNodeError
from .explore import explore_source_controller
from .query_effect_amounts import resolve_public_query_amount, resolve_cast_x_amount
from ..scalar_effect_amount_model import SCALAR_AMOUNT_KIND
from ..rules.revealed_library_top import REVEAL_TOP_OPERATION
from ..scalar_effect_amounts import resolve_paid_sacrifice_condition, resolve_scalar_effect_amount
from .direct_target_fields import bound_mutation_target_overrides
from ..library_bottom_result_model import LIBRARY_BOTTOM_RESULT_OPERATION, LibraryBottomResultSpec


_INDEX_GROUP = "index"
_TARGET_GROUP_REFERENCE = re.compile(
    r"\$target_group\.(?P<group>clause_[0-3]|target_[0-9]+|mode_[1-5]:[A-Za-z_][A-Za-z0-9_]*)"
    r"(?P<scalar>\.0|(?P<current_controller>\.current_controller\.0))?"
)


class SemanticValueHost(Protocol):
    state: Any
    semantics: Any

    def _stack_target_schema(self, item: Any, program: Any) -> Mapping[str, Any] | None: ...

    def _stack_source_ref(self, item: Any) -> str | None: ...

    def _target_snapshot(self, target_ref: str) -> dict[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...


def _empty_scalar_target_is_optional(host: SemanticValueHost, item: Any, name: str) -> bool:
    from ..targets import target_plan
    try:
        program = host.semantics.get(item.semantic_key)
        schema = host._stack_target_schema(item, program)
        if schema is None:
            return False
        group = next((group for group in target_plan(schema, item.modes).groups
            if group.group_id == name), None)
    except (AttributeError, TypeError, ValueError, KeyError):
        return False
    return group is not None and group.min_targets == 0 and group.max_targets == 1


def _resolve_target_group_reference(host: SemanticValueHost, match: re.Match[str], item: Any) -> Any:
    name = match['group']
    original_groups = item.context.get('target_groups')
    groups = item.context.get('target_groups_current')
    if groups is None:
        groups = original_groups
    if not isinstance(groups, Mapping) or name not in groups:
        raise SemanticNodeError('Scoped target group is unavailable')
    refs = groups[name]
    if not isinstance(refs, (list, tuple)) or any(
        ref is not None and (type(ref) is not str or not ref) for ref in refs
    ):
        raise SemanticNodeError('Scoped target group is malformed')
    if not match['scalar']:
        return [ref for ref in refs if ref is not None]
    original = original_groups.get(name) if isinstance(original_groups, Mapping) else None
    if isinstance(original, (list, tuple)) and not original and not refs:
        if _empty_scalar_target_is_optional(host, item, name):
            return None
    if not isinstance(original, (list, tuple)) or len(original) != 1 or len(refs) > 1:
        raise SemanticNodeError('Scoped scalar target requires its one fixed role')
    ref = refs[0] if refs else None
    if ref is not None and match['current_controller']:
        return host._target_snapshot(ref).get('controller')
    return ref


def _resolve_attachment_reference(
    host: SemanticValueHost,
    value: Mapping[str, Any],
    item: Any,
) -> str | None:
    spec = AttachmentReferenceSpec.from_dict(value)
    if spec.schema_version in {2, 3}:
        from ..attachment_references import ATTACHMENT_INFORMATION_VERSION
        version=item.context.get(ATTACHMENT_INFORMATION_VERSION)
        if type(version) is not int or version!=1:
            raise AttachmentReferenceError('Attachment reference requires captured departure information')
    snapshot = item.context.get("source_attachment_snapshot")
    if not isinstance(snapshot, Mapping):
        raise AttachmentReferenceError(
            "Attachment-reference stack context is missing or malformed"
        )
    source_object_id = item.source_object_id or item.card_object_id
    source_logical_object_id = item.context.get("source_logical_object_id")
    if type(source_object_id) is not str or not source_object_id:
        raise AttachmentReferenceError(
            "Attachment-reference stack source identity is missing"
        )
    if (
        type(source_logical_object_id) is not str
        or not source_logical_object_id
    ):
        raise AttachmentReferenceError(
            "Attachment-reference stack source incarnation is missing"
        )
    target = resolve_source_attachment(
        host.state.cards,
        snapshot,
        spec,
        players=getattr(host.state, "players", None),
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
    )
    if target is None:
        return None
    facts = host._target_snapshot(target.ref)
    card_types = host._type_parts(str(facts.get("type_line") or ""))[0]
    if spec.required_color is not None and spec.required_color not in facts.get("colors", ()):
        return None
    if (
        spec.required_card_type != "permanent"
        and spec.required_card_type not in card_types
    ):
        return None
    return target.ref


def _resolve_typed_semantic_value(host, value, item):
    """Delegate typed amounts and public predicates to their narrow owners."""
    if value["kind"] == "postcombat_opponent_life_loss_mana_amount":
        from ..rules.postcombat_life_loss_mana import resolve_amount

        try:
            return resolve_amount(host, value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if value["kind"] == "target_player_greatest_creature_power":
        from ..rules.greatest_power_life import resolve_greatest_power_life_value

        try:
            return resolve_greatest_power_life_value(
                host, value, resolve=lambda ref: resolve_semantic_value(host, ref, item),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if value['kind']=='current_controller_life_effect_amount':
        from ..rules.current_life_effect_amounts import resolve_current_life_effect_amount
        try:return resolve_current_life_effect_amount(host,value,item)
        except (ValueError,TypeError) as exc:raise SemanticNodeError(str(exc)) from exc
    if value['kind']=='all_player_turn_life_loss_amount':
        from ..rules.turn_life_loss_recovery import resolve_all_player_turn_life_loss
        try:return resolve_all_player_turn_life_loss(host,value,item)
        except (ValueError,TypeError) as exc:raise SemanticNodeError(str(exc)) from exc
    if value['kind'] in {'per_player_public_query_life_loss_amount','bound_per_player_public_query_life_loss_amount'}:
        from .per_player_query_life import resolve_per_player_query_life
        try:return resolve_per_player_query_life(host,value,item)
        except (TypeError,ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
    from ..rules.redraw_history_damage import KIND as REDRAW_DAMAGE_KIND, resolve_redraw_damage_amount

    if value["kind"] == REDRAW_DAMAGE_KIND:
        try:
            return resolve_redraw_damage_amount(host, value, item)
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if value['kind'] in {'per_player_public_query_damage_amount','bound_per_player_public_query_damage_amount'}:
        from .per_player_query_damage import resolve_per_player_query_damage
        try:return resolve_per_player_query_damage(host,value,item)
        except (TypeError,ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
    if value['kind'] in {'per_player_current_life_damage_amount','bound_per_player_current_life_damage_amount'}:
        from .per_player_life_damage import resolve_per_player_life_damage
        try:return resolve_per_player_life_damage(host,value,item)
        except (TypeError,ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
    if value['kind']=='target_player_public_query_amount':
        from .target_player_query_amounts import resolve_target_player_query_amount
        try:return resolve_target_player_query_amount(host,value,item)
        except (TypeError,ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
    if value['kind']=='unique_player_maximum':
        from ..player_maximum import resolve_player_maximum
        try:return resolve_player_maximum(host,value,item)
        except (TypeError,ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
    if value['kind'] == 'devoured_entry_creatures_amount':
        from ..devour import resolve_devour_entry_amount
        try:
            return resolve_devour_entry_amount(value, item)
        except (ValueError, TypeError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if value['kind']=='source_entry_x_amount':
        from ..entry_x_amount_model import resolve_entry_x_amount
        try:return resolve_entry_x_amount(value,item)
        except (ValueError,TypeError) as exc:raise SemanticNodeError(str(exc)) from exc
    if value['kind'] in {'source_entry_designation_predicate','source_entry_designation_scope',
                         'source_entry_designation_library_filter'}:
        from ..designation_prevention import resolve_designation_predicate
        try:return resolve_designation_predicate(value,item)
        except (ValueError,TypeError) as exc:raise SemanticNodeError(str(exc)) from exc
    if value['kind'] == 'selected_target_count':
        from ..target_cardinality import resolve_selected_target_count
        try:return resolve_selected_target_count(value, item)
        except (TypeError, ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
    try:
        if value['kind'] == PUBLIC_QUERY_AMOUNT_KIND:
            return resolve_public_query_amount(host, value, item)
        if value['kind'] == CAST_X_AMOUNT_KIND:
            return resolve_cast_x_amount(value, item)
        if value['kind'] == SCALAR_AMOUNT_KIND:
            from ..counter_placement_sets import is_source_power_combat_counter_amount

            return resolve_scalar_effect_amount(
                host, value, item, use_phased_source_lki=is_source_power_combat_counter_amount(value),
            )
    except PublicQueryAmountError as exc:
        raise SemanticNodeError(str(exc)) from exc
    raise SemanticNodeError('Typed semantic value kind is unsupported')


def _resolve_kicked_entry_destruction(host, effect, item):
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
    source_ref = resolve_semantic_value(host, effect["source"], item)
    affected = spec.affected_set(kicked=cast_option == "kicked", source_ref=source_ref)
    return {"op": "destroy_all", "source": source_ref, "set": affected.to_dict()}


def _resolve_fixed_object_action(host, value, item):
    from ..delayed_object_model import is_forced_block_status_effect, validate_forced_block_status_effect

    if is_forced_block_status_effect(value):
        try:
            validate_forced_block_status_effect(value, compiled=True)
        except (ValueError, TypeError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        ref = resolve_semantic_value(host, value["object"], item)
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
    try:
        if "_replacement_selections" in value:
            retained = {key: child for key, child in value.items() if key != "_replacement_selections"}
            spec = LibraryBottomResultSpec.from_effect(retained, actor=item.controller)
            role = "$target.0" if spec.targets_player else "$controller"
            if retained["player"] != resolve_semantic_value(host, role, item):
                raise ValueError("Library-bottom replacement changed its printed library role")
            return dict(value)
        LibraryBottomResultSpec.from_effect(value)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    return {**value, "player": resolve_semantic_value(host, value["player"], item)}


def _bind_condition_cast_fact(host, value, item):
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
            fact = was_cast_from_origin(item, value["schema_version"])
        else:
            fact = resolve_semantic_value(host, value["cast_fact"], item)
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
    return {**value, "player": resolve_semantic_value(host, value["player"], item), "cast_fact": fact}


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
    from ..rules.stack_counter_followup import (
        captured_stack_target_mana_value, counter_library_position_is_applicable, materialize_stack_counter_followup,
    )

    source = host.state.cards.get(item.card_object_id or "")
    try:
        from ..rules.counter_paid_wizard import is_paid_wizard_counter, bind_paid_wizard_counter

        if is_paid_wizard_counter(value):
            return bind_paid_wizard_counter(host, item, value, lambda operand: resolve_semantic_value(host, operand, item))
        if value["op"] == "resolve_stack_counter_name_scan":
            from ..rules.stack_counter_name_scan import bind_counter_name_scan

            target = resolve_semantic_value(host, value["stack"], item)
            return bind_counter_name_scan(host, item, value, target_ref=target)
        return materialize_stack_counter_followup(
            value, resolve=lambda operand: resolve_semantic_value(host, operand, item), snapshot=host._target_snapshot,
            mana_value=lambda ref: captured_stack_target_mana_value(host, ref),
            library_position=lambda ref: counter_library_position_is_applicable(host, ref),
            spell_source_ref=source.ref if source is not None and source.zone == "stack" else None,
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticNodeError(str(exc)) from exc


def _resolve_token_copy_creation(host, value, item):
    from ..token_copy_recipes import TokenCopyRecipeSpec

    try:
        recipe = TokenCopyRecipeSpec.from_dict(value["copy_spec"])
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    # The nested reference declares capture; the copy owner resolves it later.
    return {key: recipe.to_dict() if key == "copy_spec" else resolve_semantic_value(host, child, item)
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
            return resolve_semantic_value(host, {**value, "player": original_attacker_controller(host, item)}, item)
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
    return {**_resolve_effect_mapping(host, preceding_action, item), deferred_field: followup}


def _bind_ring_damage_outcome(host, value, item):
    from ..ring_model import RING_TEMPTATION_OPERATION
    from ..ring_state import current_ring_state
    from ..rules.source_subtype_progression import ring_damage_outcome_dependencies

    try:
        ring_damage_outcome_dependencies(value)
        actor = resolve_semantic_value(host, value["player"], item)
        victim = resolve_semantic_value(host, value["damaged_player"], item)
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


def _resolve_effect_mapping(host, value, item):
    from ..rules.relative_exile_protection import FIELD as RELATIVE_EXILE_FIELD, bind_relative_exile_protection

    if RELATIVE_EXILE_FIELD in value:
        return bind_relative_exile_protection(host, item, value)
    from ..rules.cycling_activation_x import TOKEN_FIELD, bind_cycling_x_token

    from ..rules.depleted_pilot_tokens import FIELD as DEPLETED_PILOT_FIELD, bind_depleted_pilot_tokens

    if DEPLETED_PILOT_FIELD in value:
        try:
            return bind_depleted_pilot_tokens(host, item, value)
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.replacing_linked_exile import FIELD as REPLACING_EXILE_FIELD, bind_prior_exiles

    from ..rules.linked_power_toughness_exile import FIELD as LINKED_CHARACTERISTIC_EXILE, bind_effect as bind_linked_characteristic_exile

    if LINKED_CHARACTERISTIC_EXILE in value:
        return bind_linked_characteristic_exile(host, item, value,
            resolve_target=lambda target: resolve_semantic_value(host, target, item))
    if value.get(REPLACING_EXILE_FIELD) == "return_prior":
        return bind_prior_exiles(host, item, value)
    if value.get(REPLACING_EXILE_FIELD) == "retain":
        target = resolve_semantic_value(host, value["card"], item)
        if target is None:
            return None
        return {**value, "card": target}
    if TOKEN_FIELD in value:
        try:
            return bind_cycling_x_token(host, item, value)
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if (bound := _resolve_event_fact_mapping(host, value, item)) is not None:
        return bound
    from ..rules.controlled_return import uses_shared_entry_return
    from ..rules.landfall_plains_return import uses_landfall_return

    if uses_landfall_return(value):
        return _resolve_landfall_plains_return(host, value, item)
    if uses_shared_entry_return(value):
        return _resolve_shared_entry_return(host, value, item)
    if (bound := _resolve_counted_source_result(host, value, item)) is not None:
        return bound
    if KICKED_ENTRY_DESTRUCTION_FIELD in value:
        return _resolve_kicked_entry_destruction(host, value, item)
    if value.get("op") == LIBRARY_BOTTOM_RESULT_OPERATION:
        return _resolve_library_bottom_result(host, value, item)
    if value.get("op") == "look_top_shared_type_reveal":
        from ..rules.shared_type_library_model import SharedTypeLibraryResult
        try:
            SharedTypeLibraryResult.from_dict(value["result"])
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return {**value, "player": resolve_semantic_value(host, value["player"], item)}
    from ..token_copy_recipes import ENCHANTED_ARTIFACT_COPY_VERSION

    if (value.get("op") == "create_token" and isinstance(value.get("copy_spec"), Mapping)
            and value["copy_spec"].get("schema_version") in {3, 4, 5, 7, ENCHANTED_ARTIFACT_COPY_VERSION}):
        return _resolve_token_copy_creation(host, value, item)
    from ..colored_hand_reveal_model import REVEAL_RESULT_KIND, ColoredRevealResult
    if value.get('kind')==REVEAL_RESULT_KIND:
        try:ColoredRevealResult.from_dict(value)
        except (TypeError,ValueError,KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
        return dict(value)
    if value.get('op') == 'search' and value.get('schema_version') == 8:
        from ..library_search_model import QueryBoundLibrarySearchSpec
        try:
            retained = {key: child for key, child in value.items()
                        if key not in {"_search_completion", "_replacement_selections"}}
            QueryBoundLibrarySearchSpec.from_effect(retained, allow_resolved=True)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return dict(value)
    if value.get("op") in {"resolve_stack_counter_followup", "resolve_stack_counter_name_scan"}:
        return _resolve_stack_counter_followup(host, value, item)
    if value.get('op') == 'counter_unless_pay' and value.get('schema_version') == 6:
        from ..rules.stack_controller_payment_cost import bind_target_announcement_payment

        try:
            return bind_target_announcement_payment(
                host, value, item=item, resolve=lambda operand: resolve_semantic_value(host, operand, item),
            )
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if value.get('op') == 'counter_unless_pay' and value.get('schema_version') == 3:
        from ..rules.stack_controller_payment_cost import bind_stack_controller_quantity_payment

        try:
            return bind_stack_controller_quantity_payment(
                host, value, resolve=lambda operand: resolve_semantic_value(host, operand, item),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.optional_whole_hand_redraw import bind_target_damage_redraw, is_target_damage_redraw

    if is_target_damage_redraw(value) and "target" in value:
        try:
            return bind_target_damage_redraw(host, value, item,
                                              resolve_target=lambda operand: resolve_semantic_value(host, operand, item))
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if value.get('op') == 'counter_unless_pay' and value.get('schema_version') == 5:
        if resolve_semantic_value(host, value['stack'], item) is None:
            return {**value, 'stack': None}
    if value.get('op') == 'resolve_fixed_object_action' and value.get('schema_version') in {3, 4}:
        return _resolve_fixed_object_action(host, value, item)
    if value.get('op') == 'reanimate' and ('attachment_return' in value or value.get('schema_version') == 7):
        from ..attachment_source_return import bind_attachment_source_return
        try:return bind_attachment_source_return(value, item)
        except (TypeError, ValueError, KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
    if value.get('op')=='schedule_fixed_object_action':
        from ..delayed_object_actions import bind_delayed_object_instruction
        try:return bind_delayed_object_instruction(host,value,item)
        except (TypeError,ValueError,KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
    from ..rules.destroyed_creature_copy import COMMITTED_DEATH_COPY_FIELD

    if value.get("op") == "create_token" and COMMITTED_DEATH_COPY_FIELD in value:
        return dict(value)
    from ..rules.island_toughness_return import FIELD as ISLAND_TOUGHNESS, bind as bind_island_toughness

    if ISLAND_TOUGHNESS in value:
        try:
            return bind_island_toughness(host, value, item,
                                         resolve_source=lambda operand: resolve_semantic_value(host, operand, item))
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.hand_size_power_exile import FIELD as HAND_SIZE_POWER_EXILE, bind as bind_hand_size_power_exile

    if HAND_SIZE_POWER_EXILE in value:
        try:
            return bind_hand_size_power_exile(host, value, item,
                                              resolve_source=lambda operand: resolve_semantic_value(host, operand, item))
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    result_operations = (GRAVEYARD_EXILE_TOKEN_OPERATION, GRAVEYARD_EXILE_TYPE_OUTCOME_OPERATION)
    deferred_field = 'result' if value.get('op') in result_operations else 'followup'
    if deferred_field in value and value.get('op') in (
        'destroy', 'destroy_targets', 'destroy_all', 'mill', 'move_public_zone_set', REVEAL_TOP_OPERATION, *result_operations,
    ):
        return _resolve_deferred_effect_mapping(host, value, item, deferred_field)
    if value.get('op') == 'exile_creatures_then_power_tokens':
        from ..rules.exiled_power import validate
        validate(value)
        return {**value, 'controller': resolve_semantic_value(host, value['controller'], item),
                'source': resolve_semantic_value(host, value['source'], item),
                'token': resolve_semantic_value(host, value['token'], item)}
    if value.get('op')=='create_token_then_counters':
        from ..created_token_counter_model import validate_created_token_counter
        try:validate_created_token_counter(value)
        except (TypeError,ValueError,KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
        raw_amount = value['amount']
        amount = (
            resolve_semantic_value(host, raw_amount, item)
            if isinstance(raw_amount, Mapping)
            and raw_amount.get('kind') == SCALAR_AMOUNT_KIND
            else raw_amount
        )
        return {**value,'controller':resolve_semantic_value(host,value['controller'],item),
            'source':resolve_semantic_value(host,value['source'],item),
            'token':resolve_semantic_value(host,value['token'],item),
            'amount':amount}
    if value.get("op") == "apply_if_public_condition" and value.get("schema_version") in {10, 11, 73, *CAST_REPLACEMENT_VERSIONS}:
        value = _bind_condition_cast_fact(host, value, item)
        if value["schema_version"] in {10, 11}:
            return value
    return _resolve_effect_subject_values(host, value, item)


def _resolve_effect_subject_values(host, value, item):
    from ..rules.stack_damage_sources import bind_source_relative_damage, bound_stack_damage_source
    from ..rules.damage_capability_shapes import SOURCE_RELATIVE_DAMAGE_VERSION_FIELD
    from ..rules.random_opponent_damage import RANDOM_OPPONENT_DAMAGE_FIELD, bind_random_opponent_damage
    from ..rules.combat_player_creature_damage import (
        uses_combat_player_creature_damage, validate_combat_player_creature_damage_occurrence,
    )
    from .direct_target_fields import bound_graveyard_return_target_snapshot
    try:
        if SOURCE_RELATIVE_DAMAGE_VERSION_FIELD in value:
            value = bind_source_relative_damage(host, value, item, resolve=lambda operand: resolve_semantic_value(host, operand, item))
        value = _bind_target_damage(host, value, item)
        if uses_combat_player_creature_damage(value):
            validate_combat_player_creature_damage_occurrence(host, value, item)
        if RANDOM_OPPONENT_DAMAGE_FIELD in value:
            value = bind_random_opponent_damage(host, value, item)
        missing = bound_mutation_target_overrides(host, value, item,
            lambda reference: resolve_semantic_value(host, reference, item))
        if missing:
            return {**value, **missing}
        value = {**value, **bound_stack_damage_source(host, value, item),
            **bound_graveyard_return_target_snapshot(value, item,
                lambda reference: resolve_semantic_value(host, reference, item))}
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    source_exclusion = (
        value.get("op") == "choose_cards_apnap"
        and value.get("then") in {"return_owner_hand", "sacrifice"}
        and value.get("exclude_ref") == "$source.zone_object"
    )
    if source_exclusion:
        source_id = item.source_object_id
        source_incarnation = item.context.get("source_logical_object_id")
        if (
            type(source_id) is not str
            or not source_id
            or type(source_incarnation) is not str
            or not source_incarnation
        ):
            raise SemanticNodeError("Source exclusion requires the triggering source incarnation")
    resolved = {key: resolve_semantic_value(host, child, item) for key, child in value.items()}
    if value.get("op") == "linked_exile_return" and value.get("phase") == "exile" and isinstance(value.get("cards"), (list, tuple)):
        from ..pawprint_modes import REPEATABLE_MODE_SELECTION_FIELD

        schema = item.context.get("target_schema_override") or {}
        if schema.get(REPEATABLE_MODE_SELECTION_FIELD) is True:
            from ..native_rules import native
            from ..selection.target_query import target_identity_matches_snapshot

            try:
                resolved["cards"] = native.native_repeatable_blink_current_targets(
                    host, item.context.get("target_snapshots"), resolved["cards"], target_identity_matches_snapshot,
                )
            except (TypeError, ValueError) as exc:
                raise SemanticNodeError(str(exc)) from exc
    if source_exclusion and resolved["exclude_ref"] is None:
        del resolved["exclude_ref"]
    if value.get('op')=='damage':
        from ..rules.referenced_damage_shapes import referenced_damage_kind
        try:
            kind=referenced_damage_kind(value.get('target'))
            if kind is not None:
                target=resolved.get('target')
                if target is None:resolved['amount']=0
                elif kind!='controller':
                    card=next((c for c in host.state.cards.values() if c.ref==target),None)
                    if card is None:resolved['amount']=0
                    else:
                        types=host._type_parts(str(host._effective_card_data(card).get('type_line') or ''))[0]
                        if not types.intersection({'creature','planeswalker','battle'}):resolved['amount']=0
        except (TypeError,ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
    return resolved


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


def _resolve_wrapped_effect(host, value, item):
    from ..rules.cast_name_graveyard_returns import bind_cast_name_graveyard_return

    try:
        value = bind_cast_name_graveyard_return(host, value, item)
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    if value.get("op") == "place_counters":
        from ..counter_keyword_abilities import bind_scavenge_amount

        try:
            value = bind_scavenge_amount(host, item, value)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if value.get("op") == "place_counters_on_targets":
        from ..announced_counter_allocation import bind_announced_counter_allocation
        from ..rules.counter_target_set_shapes import bind_paid_white_entry_target_amount, bind_split_two_counter_allocation

        try:
            value = bind_paid_white_entry_target_amount(value, item)
            value = bind_split_two_counter_allocation(value, item)
            value = bind_announced_counter_allocation(value, item)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.entrant_power_branch import bind_entrant_power_branch, uses_entrant_power_branch

    if uses_entrant_power_branch(value):
        try:
            return bind_entrant_power_branch(
                host, value, item, resolve=lambda operand: resolve_semantic_value(host, operand, item),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.loyalty_damage import (
        LOYALTY_X_DAMAGE_FIELD,
        LOYALTY_X_DEATH_EXILE_FIELD,
        bind_loyalty_x_death_exile_damage,
        bind_loyalty_x_target_damage,
    )

    from ..rules.announced_three_target_damage import FIELD as SPELL_X_TARGET_FIELD, bind_spell_x_target_damage
    from ..rules.multikicker_target_shapes import RESULT_FIELD, bind_result as bind_multikicker_target_result

    if RESULT_FIELD in value:
        try:
            value = bind_multikicker_target_result(host, value, item)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if SPELL_X_TARGET_FIELD in value:
        try:
            value = bind_spell_x_target_damage(host, value, item)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if LOYALTY_X_DEATH_EXILE_FIELD in value:
        try:
            value = bind_loyalty_x_death_exile_damage(host, value, item)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if LOYALTY_X_DAMAGE_FIELD in value:
        try:
            value = bind_loyalty_x_target_damage(host, value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.loyalty_land_animation import check_loyalty_land_animation_target, uses_loyalty_land_animation

    if uses_loyalty_land_animation(value):
        return check_loyalty_land_animation_target(host, item, value)
    token = _bind_conditional_exile_token(value, item)
    return token if token is not None else _resolve_effect_mapping(host, value, item)


def resolve_semantic_value(host: SemanticValueHost, value: Any, item: Any) -> Any:
    """Resolve transport-safe runtime placeholders against one stack item."""

    if isinstance(value, list):
        return [resolve_semantic_value(host, child, item) for child in value]
    from ..paid_activation_card_types import REFERENCE_KIND as PAID_CARD_TYPES_REFERENCE, resolve_paid_type_condition
    if isinstance(value, Mapping) and value.get("kind") == PAID_CARD_TYPES_REFERENCE:
        try:
            return resolve_paid_type_condition(value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get("kind") == PAID_SACRIFICE_CONDITION_VALUE:
        try:
            return resolve_paid_sacrifice_condition(value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get('kind') in {CAST_MANA_UNITS_KIND, ACTUAL_CAST_MANA_TOTAL_KIND}:
        from ..rules.paid_mana_resolution import resolve_cast_mana_units
        try:return resolve_cast_mana_units(host,value,item)
        except (TypeError,ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get('kind') in {
            'target_controller_information','target_owner_information','occurrence_controller_information',
            'damage_dealer_controller_information','opponent_damage_source_sacrifice_player_set'}:
        return _resolve_target_information_value(host,value,item)
    from ..stack_target_change_model import STACK_TARGET_SPELL_MANA_VALUE_LOSS_KIND
    if isinstance(value, Mapping) and value.get("kind") == STACK_TARGET_SPELL_MANA_VALUE_LOSS_KIND:
        from ..rules.stack_target_change_shapes import resolve_stack_target_mana_value_loss

        try:
            return resolve_stack_target_mana_value_loss(host, value, item)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get("kind") == "first_main_source_counter_mana_amount":
        from ..rules.public_quantity_mana_shapes import resolve_source_counter_mana

        try:
            return resolve_source_counter_mana(host, value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get("kind") == "source_charge_life_total":
        from ..rules.source_charge_life_totals import resolve_source_charge_life_value

        try:
            return resolve_source_charge_life_value(host, value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get('kind') == 'reflexive_trigger_program':
        from ..reflexive_trigger_model import ReflexiveTriggerProgram
        try:
            return ReflexiveTriggerProgram.from_dict(value).to_dict()
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get("kind") == "source_attachment":
        return _resolve_attachment_reference(host, value, item)
    from ..rules.equipped_death_counters import AMOUNT_KIND, resolve_equipped_death_counter_amount

    if isinstance(value, Mapping) and value.get("kind") == AMOUNT_KIND:
        try:
            return resolve_equipped_death_counter_amount(host, value, lambda operand: resolve_semantic_value(host, operand, item))
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get('kind')=='source_attachment_controller_information':
        from ..rules.attachment_controller_information import resolve_attachment_controller
        try:return resolve_attachment_controller(host,value,item)
        except (TypeError,ValueError,KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
    from ..rules.experience_results import resolve_experience_amount, uses_experience_value

    if uses_experience_value(value):
        try:
            return resolve_experience_amount(host, value, item)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules import opponent_hand_threshold_draw, opponent_power_treasure

    if opponent_hand_threshold_draw.uses(value):
        try:
            return opponent_hand_threshold_draw.resolve(host, value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if opponent_power_treasure.uses(value):
        try:
            return opponent_power_treasure.resolve(host, value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules import cast_history_token_copy

    if cast_history_token_copy.uses(value):
        try:
            return cast_history_token_copy.resolve(host, value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.squirrel_token_copy import uses as uses_squirrel_copy, resolve as resolve_squirrel_copy
    if uses_squirrel_copy(value):
        try:return resolve_squirrel_copy(host,value,item)
        except (TypeError, ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
    from ..rules.selected_opponent_creature_tokens import (
        resolve_opponent_creature_token_count, uses_opponent_creature_token_count,
    )

    if uses_opponent_creature_token_count(value):
        try:
            return resolve_opponent_creature_token_count(host, value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.activation.paid_characteristic_results import PAID_TOUGHNESS_FOOD_AMOUNT_KIND, resolve_paid_toughness_food_quantity

    if isinstance(value, Mapping) and value.get("kind") == PAID_TOUGHNESS_FOOD_AMOUNT_KIND:
        try:
            return resolve_paid_toughness_food_quantity(host, value, item)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get("kind") == "one_time_game_info":
        spec = GameInfoQuerySpec.from_dict(value)
        return resolve_one_time_game_info(host, spec, item=item).value
    if isinstance(value, Mapping) and value.get("kind") == "untargeted_logical_object":
        card = resolve_untargeted_logical_object(host, value)
        return card.ref if card is not None else None
    if isinstance(value, Mapping) and value.get('kind') in (PUBLIC_QUERY_AMOUNT_KIND, CAST_X_AMOUNT_KIND, SCALAR_AMOUNT_KIND, 'source_entry_x_amount','devoured_entry_creatures_amount','selected_target_count', 'source_entry_designation_predicate','source_entry_designation_scope','source_entry_designation_library_filter','unique_player_maximum','target_player_public_query_amount','per_player_public_query_damage_amount','bound_per_player_public_query_damage_amount','per_player_current_life_damage_amount','bound_per_player_current_life_damage_amount','per_player_public_query_life_loss_amount','bound_per_player_public_query_life_loss_amount','all_player_turn_life_loss_amount','current_controller_life_effect_amount','target_player_greatest_creature_power',
            'postcombat_opponent_life_loss_mana_amount', 'post_redraw_each_opponent_draw_history_damage'):
        return _resolve_typed_semantic_value(host, value, item)
    if isinstance(value, dict):
        return _resolve_wrapped_effect(host, value, item)
    if not isinstance(value, str) or not value.startswith("$"):
        return value
    return _resolve_string_reference(host, value, item)


def _resolve_string_reference(host: SemanticValueHost, value: str, item: Any) -> Any:
    """Resolve stack, source, context and target references in their existing order."""
    if value == "$controller":
        return item.controller
    if value == "$active":
        return host.state.active_player
    if value == "$source":
        return host._stack_source_ref(item)
    if value == '$source.discarded_mana_value':
        from ..transmute import retained_transmute_mana_value
        try:
            return retained_transmute_mana_value(item)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
    if value == GRANTING_ATTACHMENT_SACRIFICE_REF:
        return _resolve_granting_attachment_sacrifice(host, item)
    if value in ("$source.zone_object", "$source.graveyard_object"):
        zone = "battlefield" if value == "$source.zone_object" else "graveyard"
        object_id = str(getattr(item, "source_object_id", None) or "")
        logical_object_id = str(getattr(item, "context", {}).get("source_logical_object_id") or "")
        source = host.state.cards.get(object_id)
        if (
            source is None
            or source.zone != zone
            or source.phased_out
            or not logical_object_id
            or source.logical_object_id != logical_object_id
        ):
            return None
        return source.ref
    from ..event_counter_reference import resolve_sealed_event_object_value
    try:matched, reference = resolve_sealed_event_object_value(host, item, value)
    except ValueError as exc:raise SemanticNodeError(str(exc)) from exc
    if matched:return reference
    if value == "$source.monstrosity_x":
        from ..permanent_designations import current_monstrosity_x, PermanentDesignationError

        try:
            amount = current_monstrosity_x(
                host.state.cards.get(item.source_object_id),
                item.context.get("source_logical_object_id"),
            )
        except PermanentDesignationError as exc:
            raise SemanticNodeError(str(exc)) from exc
        if amount is None:
            raise SemanticNodeError("Monstrosity X requires the original monstrous permanent")
        return amount
    if value == "$source.transform_count":
        count = getattr(item, "context", {}).get("source_transform_count")
        if type(count) is not int or count < 0:
            return None
        return count
    if value == "$source.controller":
        return explore_source_controller(item, host.state.cards)
    if value == "$source.connive_controller":
        from ..connive import connive_source_controller
        return connive_source_controller(item,host.state.cards)
    if value == "$card":
        card = host.state.cards.get(item.card_object_id or "")
        return card.ref if card else None
    if value == "$stack":
        return item.ref
    if value == "$x":
        return item.x_value or 0
    if value == "$neg_x":
        return -(item.x_value or 0)
    if value == "$turn_sequence":
        return host.state.turn_sequence
    if value == "$station.power":
        try:
            return station_resolution_power(host, item)
        except StationAbilityError as exc:
            raise SemanticNodeError(str(exc)) from exc
    if value.startswith("$context."):
        return item.context.get(value.removeprefix("$context."))
    target_group_match = _TARGET_GROUP_REFERENCE.fullmatch(value)
    if target_group_match:
        return _resolve_target_group_reference(host, target_group_match, item)
    if value == "$targets":
        return [target for target in item.targets if target is not None]
    current_controller_match = re.fullmatch(r"\$target\.current_controller[.\[](?P<index>\d+)\]?", value)
    if current_controller_match:
        index = int(current_controller_match.group(_INDEX_GROUP))
        if index >= len(item.targets) or item.targets[index] is None:
            return None
        snapshot = host._target_snapshot(str(item.targets[index]))
        return snapshot.get("controller")
    attribute_match = re.fullmatch(
        r"\$target\.(?P<attribute>controller|owner|mana_value|colors|type_line)"
        r"[.\[](?P<index>\d+)\]?",
        value,
    )
    if attribute_match:
        index = int(attribute_match.group(_INDEX_GROUP))
        if index >= len(item.targets):
            return None
        target_ref = item.targets[index]
        if target_ref is None:
            return None
        snapshot = dict(
            item.context.get("target_snapshots", {}).get(
                str(target_ref),
                host._target_snapshot(str(target_ref)),
            )
        )
        return snapshot.get(attribute_match.group("attribute"))
    target_match = re.fullmatch(r"\$target[.\[](?P<index>\d+)\]?", value)
    return _current_target_value(host, item, int(target_match.group(_INDEX_GROUP))) if target_match else value


def _current_target_value(host, item, index):
    if index >= len(item.targets):
        return None
    ref = item.targets[index]
    from ..pawprint_modes import has_repeatable_mode_slots
    schema = getattr(item, "context", {}).get("target_schema_override") or {}
    if ref is not None and has_repeatable_mode_slots(schema):
        from ..selection.target_query import target_identity_matches_snapshot

        snapshot = item.context.get("target_snapshots", {}).get(ref, {})
        if not target_identity_matches_snapshot(host, ref, snapshot):
            return None
    return ref


# ---------------------------------------------------------------------------
# CR 608.2h — Universal typed one-time game-info query, audited LKI & actor attribution
# ---------------------------------------------------------------------------


class InformationSourceKind(str, Enum):
    """Provenance of information returned for a CR 608.2h game-info query."""

    CURRENT = "current"
    LAST_KNOWN = "last_known"
    HIDDEN_WITHHELD = "hidden_withheld"


def _freeze_info_value(value: Any) -> Any:
    from ..replacement.immutable import freeze_value

    if isinstance(value, Mapping):
        return freeze_value(dict(value))
    if isinstance(value, list):
        return tuple(_freeze_info_value(item) for item in value)
    if isinstance(value, set):
        return frozenset(_freeze_info_value(item) for item in value)
    return value


def _require_nonempty_str(value: Any, label: str) -> str:
    if type(value) is not str or not value.strip():
        raise SemanticNodeError(f"{label} must be a nonempty string")
    return value


@dataclass(frozen=True, slots=True)
class GameInfoQuerySpec:
    """CR 608.2h: typed query evaluated once when an effect is applied."""

    query_id: str
    object_id: str | None = None
    logical_object_id: str | None = None
    expected_zone: str | None = None
    moved_to_hidden: bool = False
    fields: tuple[str, ...] = ()
    as_actor: bool = False

    def __post_init__(self) -> None:
        _require_nonempty_str(self.query_id, "Game-info query_id")
        if self.object_id is None:
            if self.logical_object_id is not None:
                raise SemanticNodeError("logical_object_id requires object_id")
            if self.as_actor:
                raise SemanticNodeError("as_actor attribution requires object_id")
            if self.moved_to_hidden:
                raise SemanticNodeError("moved_to_hidden requires object_id")
        else:
            _require_nonempty_str(self.object_id, "Game-info object_id")
            if self.logical_object_id is not None:
                _require_nonempty_str(self.logical_object_id, "Game-info logical_object_id")
        if self.expected_zone is not None:
            _require_nonempty_str(self.expected_zone, "Game-info expected_zone")
        if type(self.moved_to_hidden) is not bool:
            raise SemanticNodeError("Game-info moved_to_hidden must be a boolean")
        if type(self.as_actor) is not bool:
            raise SemanticNodeError("Game-info as_actor must be a boolean")
        if not isinstance(self.fields, (tuple, list)):
            raise SemanticNodeError("Game-info fields must be a sequence of strings")
        normalized: list[str] = []
        seen: set[str] = set()
        for field_name in self.fields:
            _require_nonempty_str(field_name, "Game-info field name")
            if field_name not in seen:
                seen.add(field_name)
                normalized.append(field_name)
        object.__setattr__(self, "fields", tuple(normalized))

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "one_time_game_info",
            "schema_version": 1,
            "query_id": self.query_id,
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
            "expected_zone": self.expected_zone,
            "moved_to_hidden": self.moved_to_hidden,
            "fields": list(self.fields),
            "as_actor": self.as_actor,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> GameInfoQuerySpec:
        expected_keys = {
            "kind",
            "schema_version",
            "query_id",
            "object_id",
            "logical_object_id",
            "expected_zone",
            "moved_to_hidden",
            "fields",
            "as_actor",
        }
        if not isinstance(value, Mapping) or set(value) != expected_keys:
            raise SemanticNodeError("Malformed one_time_game_info query spec")
        if value["kind"] != "one_time_game_info" or type(value["schema_version"]) is not int or value["schema_version"] != 1:
            raise SemanticNodeError("Unsupported one_time_game_info schema version")
        return cls(
            query_id=value["query_id"],
            object_id=value["object_id"],
            logical_object_id=value["logical_object_id"],
            expected_zone=value["expected_zone"],
            moved_to_hidden=value["moved_to_hidden"],
            fields=tuple(value["fields"]) if isinstance(value["fields"], (list, tuple)) else value["fields"],
            as_actor=value["as_actor"],
        )


@dataclass(frozen=True, slots=True)
class OneTimeGameInfoResult:
    """CR 608.2h: audited immutable result of a single game-info evaluation."""

    query_id: str
    source_kind: InformationSourceKind
    value: Any
    logical_object_id: str | None = None
    zone: str | None = None
    actor_object_id: str | None = None
    actor_logical_object_id: str | None = None
    actor_is_last_known: bool = False

    @property
    def used_lki(self) -> bool:
        return self.source_kind is InformationSourceKind.LAST_KNOWN

    def to_dict(self) -> dict[str, Any]:
        from ..replacement.immutable import thaw_value

        return {
            "query_id": self.query_id,
            "source_kind": self.source_kind.value,
            "value": thaw_value(self.value),
            "logical_object_id": self.logical_object_id,
            "zone": self.zone,
            "actor_object_id": self.actor_object_id,
            "actor_logical_object_id": self.actor_logical_object_id,
            "actor_is_last_known": self.actor_is_last_known,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> OneTimeGameInfoResult:
        expected_keys = {
            "query_id",
            "source_kind",
            "value",
            "logical_object_id",
            "zone",
            "actor_object_id",
            "actor_logical_object_id",
            "actor_is_last_known",
        }
        if not isinstance(data, Mapping) or set(data) != expected_keys:
            raise SemanticNodeError("Malformed OneTimeGameInfoResult payload")
        try:
            source_kind = InformationSourceKind(data["source_kind"])
        except ValueError as exc:
            raise SemanticNodeError(f"Unknown information source kind: {data['source_kind']!r}") from exc
        if type(data["actor_is_last_known"]) is not bool:
            raise SemanticNodeError("actor_is_last_known must be a boolean")
        return cls(
            query_id=_require_nonempty_str(data["query_id"], "query_id"),
            source_kind=source_kind,
            value=_freeze_info_value(data["value"]),
            logical_object_id=data["logical_object_id"],
            zone=data["zone"],
            actor_object_id=data["actor_object_id"],
            actor_logical_object_id=data["actor_logical_object_id"],
            actor_is_last_known=data["actor_is_last_known"],
        )


@dataclass(frozen=True, slots=True)
class ObjectActionActor:
    """CR 608.2h / 113.7a: object acting as it exists or most recently existed."""

    object_id: str
    logical_object_id: str | None
    source_kind: InformationSourceKind
    is_last_known: bool
    info: Any


class OneTimeGameInfoCache:
    """CR 608.2h: ensures each game-info query is evaluated only once per effect."""

    def __init__(self, initial: Mapping[str, OneTimeGameInfoResult] | None = None) -> None:
        self._entries: dict[str, OneTimeGameInfoResult] = {}
        if initial is not None:
            for key, result in initial.items():
                _require_nonempty_str(key, "Cache query_id")
                if not isinstance(result, OneTimeGameInfoResult) or result.query_id != key:
                    raise SemanticNodeError("Invalid initial cache entry")
                self._entries[key] = result

    def evaluate(
        self,
        query_id: str,
        evaluator: Callable[[], OneTimeGameInfoResult],
    ) -> OneTimeGameInfoResult:
        _require_nonempty_str(query_id, "Cache query_id")
        if query_id in self._entries:
            return self._entries[query_id]
        result = evaluator()
        if not isinstance(result, OneTimeGameInfoResult) or result.query_id != query_id:
            raise SemanticNodeError("One-time query evaluator returned mismatched result")
        self._entries[query_id] = result
        return result

    def get(self, query_id: str) -> OneTimeGameInfoResult | None:
        return self._entries.get(query_id)

    def keys(self) -> tuple[str, ...]:
        return tuple(self._entries.keys())

    def to_dict(self) -> dict[str, dict[str, Any]]:
        return {key: result.to_dict() for key, result in sorted(self._entries.items())}

    @classmethod
    def from_dict(cls, data: Mapping[str, Mapping[str, Any]]) -> OneTimeGameInfoCache:
        if not isinstance(data, Mapping):
            raise SemanticNodeError("Expected mapping for OneTimeGameInfoCache")
        return cls({
            key: OneTimeGameInfoResult.from_dict(entry)
            for key, entry in data.items()
        })


def _extract_object_snapshot_dict(
    host: SemanticValueHost,
    card: Any,
    *,
    is_public: bool,
) -> dict[str, Any]:
    from ..replacement.immutable import FrozenMap

    base: dict[str, Any] = {
        "object_id": str(card.object_id),
        "logical_object_id": str(card.logical_object_id),
        "ref": str(card.ref),
        "owner": str(card.owner),
        "zone": str(card.zone),
        "zone_change_counter": int(card.zone_change_counter),
        "known_to_actor": is_public,
    }
    if not is_public:
        return base
    effective: Mapping[str, Any] = {}
    if hasattr(host, "_effective_card_data"):
        raw_eff = host._effective_card_data(card)
        if isinstance(raw_eff, Mapping):
            effective = raw_eff
    from ..object_query import exact_numeric_characteristic

    eff_power = exact_numeric_characteristic(card, effective, "power")
    eff_toughness = exact_numeric_characteristic(card, effective, "toughness")
    base.update({
        "controller": getattr(card, "controller", None),
        "tapped": bool(getattr(card, "tapped", False)),
        "phased_out": bool(getattr(card, "phased_out", False)),
        "face_down": getattr(card, "face_down", False) is True,
        "counters": FrozenMap(dict(getattr(card, "counters", {}) or {})),
        "name": effective.get("name", getattr(card, "printed_name", None)),
        "type_line": str(effective.get("type_line") or ""),
        "mana_value": float(effective.get("mana_value", effective.get("cmc", 0)) or 0),
        "colors": tuple(str(c).upper() for c in effective.get("colors", ())),
        "keywords": tuple(str(k).casefold() for k in effective.get("keywords", ())),
        "power": eff_power if eff_power is not None else effective.get("power"),
        "toughness": eff_toughness if eff_toughness is not None else effective.get("toughness"),
    })
    return base


def capture_object_lki(
    host: SemanticValueHost,
    card: Any,
    *,
    fields: tuple[str, ...] | None = None,
) -> Any:
    """CR 608.2h: capture an audited immutable LKI snapshot of a public object."""
    from ..replacement.immutable import FrozenMap
    from ..zone_transition_model import PUBLIC_ZONES

    if card is None:
        raise SemanticNodeError("Cannot capture LKI for missing object")
    is_public = (
        getattr(card, "zone", None) in PUBLIC_ZONES
        and getattr(card, "face_down", False) is not True
    )
    snapshot = _extract_object_snapshot_dict(host, card, is_public=is_public)
    if fields:
        for field_name in fields:
            _require_nonempty_str(field_name, "LKI field name")
        snapshot = {k: v for k, v in snapshot.items() if k in fields or k in ("object_id", "logical_object_id", "zone", "known_to_actor")}
    return FrozenMap(snapshot)


def _lookup_lki_from_item(item: Any, spec: GameInfoQuerySpec) -> Mapping[str, Any] | None:
    if item is None:
        return None
    context = getattr(item, "context", None)
    if not isinstance(context, Mapping):
        return None
    object_lki = context.get("object_lki")
    if isinstance(object_lki, Mapping):
        if spec.logical_object_id is not None and spec.logical_object_id in object_lki:
            entry = object_lki[spec.logical_object_id]
            if isinstance(entry, Mapping):
                return entry
        if spec.object_id is not None and spec.object_id in object_lki:
            entry = object_lki[spec.object_id]
            if isinstance(entry, Mapping):
                return entry
    target_snapshots = context.get("target_snapshots")
    if isinstance(target_snapshots, Mapping):
        for entry in target_snapshots.values():
            if not isinstance(entry, Mapping):
                continue
            if entry.get("object_id") != spec.object_id:
                continue
            if spec.logical_object_id is not None:
                entry_logical = entry.get("logical_object_id")
                if entry_logical is None and type(entry.get("zone_change_counter")) is int:
                    entry_logical = f"{entry['object_id']}@{entry['zone_change_counter']}"
                if entry_logical != spec.logical_object_id:
                    continue
            return entry
    return None


def _project_info_fields(data: Mapping[str, Any], fields: tuple[str, ...]) -> Any:
    if not fields:
        return _freeze_info_value(data)
    return _freeze_info_value({key: data[key] for key in fields if key in data})


def resolve_one_time_game_info(
    host: SemanticValueHost,
    spec: GameInfoQuerySpec,
    *,
    item: Any = None,
    lki_snapshot: Mapping[str, Any] | None = None,
    cache: OneTimeGameInfoCache | None = None,
    evaluator: Callable[[SemanticValueHost], Any] | None = None,
) -> OneTimeGameInfoResult:
    """CR 608.2h: resolve a game-info query once using current public info or audited LKI."""
    if not isinstance(spec, GameInfoQuerySpec):
        raise SemanticNodeError("Expected a GameInfoQuerySpec")

    def _compute() -> OneTimeGameInfoResult:
        from ..zone_transition_model import HIDDEN_ZONES, PUBLIC_ZONES

        # Game-wide query (e.g. number of creatures on the battlefield).
        if spec.object_id is None:
            if evaluator is None:
                raise SemanticNodeError("Game-wide one-time query requires an evaluator")
            return OneTimeGameInfoResult(
                query_id=spec.query_id,
                source_kind=InformationSourceKind.CURRENT,
                value=_freeze_info_value(evaluator(host)),
            )

        card = host.state.cards.get(spec.object_id)
        expected_zone = spec.expected_zone
        in_expected_public = False
        if card is not None and not spec.moved_to_hidden:
            same_logical = (
                spec.logical_object_id is None
                or card.logical_object_id == spec.logical_object_id
            )
            zone_ok = (
                (card.zone == expected_zone and expected_zone in PUBLIC_ZONES)
                if expected_zone is not None
                else card.zone in PUBLIC_ZONES
            )
            visible_active = (
                getattr(card, "face_down", False) is not True
                and getattr(card, "phased_out", False) is not True
            )
            in_expected_public = same_logical and zone_ok and visible_active

        if in_expected_public:
            current_dict = _extract_object_snapshot_dict(host, card, is_public=True)
            value = (
                _freeze_info_value(evaluator(host))
                if evaluator is not None
                else _project_info_fields(current_dict, spec.fields)
            )
            return OneTimeGameInfoResult(
                query_id=spec.query_id,
                source_kind=InformationSourceKind.CURRENT,
                value=value,
                logical_object_id=current_dict["logical_object_id"],
                zone=current_dict["zone"],
                actor_object_id=current_dict["object_id"] if spec.as_actor else None,
                actor_logical_object_id=current_dict["logical_object_id"] if spec.as_actor else None,
                actor_is_last_known=False,
            )

        # Object left expected public zone, changed incarnation, phased out,
        # became face-down, or was moved from a public zone to a hidden zone:
        # consult audited LKI without leaking hidden-zone state.
        candidate_lki = lki_snapshot if lki_snapshot is not None else _lookup_lki_from_item(item, spec)
        if candidate_lki is not None:
            if not isinstance(candidate_lki, Mapping):
                raise SemanticNodeError("Malformed LKI snapshot")
            lki_oid = candidate_lki.get("object_id")
            if lki_oid is not None and lki_oid != spec.object_id:
                raise SemanticNodeError("LKI snapshot object_id does not match query")
            lki_logical = candidate_lki.get("logical_object_id")
            if lki_logical is None and type(candidate_lki.get("zone_change_counter")) is int and lki_oid is not None:
                lki_logical = f"{lki_oid}@{candidate_lki['zone_change_counter']}"
            if spec.logical_object_id is not None and lki_logical is not None and lki_logical != spec.logical_object_id:
                raise SemanticNodeError("LKI snapshot logical_object_id does not match query")
            if candidate_lki.get("known_to_actor") is False:
                return OneTimeGameInfoResult(
                    query_id=spec.query_id,
                    source_kind=InformationSourceKind.HIDDEN_WITHHELD,
                    value=None,
                    logical_object_id=lki_logical,
                    zone=candidate_lki.get("zone"),
                )
            return OneTimeGameInfoResult(
                query_id=spec.query_id,
                source_kind=InformationSourceKind.LAST_KNOWN,
                value=_project_info_fields(candidate_lki, spec.fields),
                logical_object_id=lki_logical,
                zone=candidate_lki.get("zone"),
                actor_object_id=(spec.object_id if spec.as_actor else None),
                actor_logical_object_id=(lki_logical if spec.as_actor else None),
                actor_is_last_known=spec.as_actor,
            )

        # No audited LKI available: withhold hidden info, or fail closed if departed.
        if card is not None and (
            card.zone in HIDDEN_ZONES
            or getattr(card, "face_down", False) is True
            or spec.moved_to_hidden
        ):
            return OneTimeGameInfoResult(
                query_id=spec.query_id,
                source_kind=InformationSourceKind.HIDDEN_WITHHELD,
                value=None,
                logical_object_id=None,
                zone=None,
            )
        raise SemanticNodeError(
            f"No audited last-known information available for {spec.object_id!r}"
        )

    if cache is not None:
        return cache.evaluate(spec.query_id, _compute)
    return _compute()


def resolve_object_action_actor(
    host: SemanticValueHost,
    spec: GameInfoQuerySpec,
    *,
    item: Any = None,
    lki_snapshot: Mapping[str, Any] | None = None,
    cache: OneTimeGameInfoCache | None = None,
) -> ObjectActionActor:
    """CR 608.2h / 113.7a: resolve the object performing an action as it exists or last existed."""
    if not isinstance(spec, GameInfoQuerySpec) or spec.object_id is None:
        raise SemanticNodeError("Object action attribution requires a specific-object query")
    actor_spec = GameInfoQuerySpec(
        query_id=spec.query_id,
        object_id=spec.object_id,
        logical_object_id=spec.logical_object_id,
        expected_zone=spec.expected_zone,
        moved_to_hidden=spec.moved_to_hidden,
        fields=spec.fields,
        as_actor=True,
    )
    result = resolve_one_time_game_info(
        host,
        actor_spec,
        item=item,
        lki_snapshot=lki_snapshot,
        cache=cache,
    )
    if result.source_kind is InformationSourceKind.HIDDEN_WITHHELD:
        raise SemanticNodeError("Cannot attribute an action to an unrecorded hidden object")
    return ObjectActionActor(
        object_id=result.actor_object_id or spec.object_id,
        logical_object_id=result.actor_logical_object_id,
        source_kind=result.source_kind,
        is_last_known=result.actor_is_last_known,
        info=result.value,
    )


# ---------------------------------------------------------------------------
# CR 608.2k — Typed untargeted logical-object handles (survive characteristic change)
# ---------------------------------------------------------------------------


class UntargetedObjectOrigin(str, Enum):
    """Where an untargeted object reference was originally established (CR 608.2k)."""

    COST = "cost"
    TRIGGER_CONDITION = "trigger_condition"


@dataclass(frozen=True, slots=True)
class UntargetedLogicalObjectHandle:
    """CR 608.2k: typed untargeted handle keyed on logical incarnation, not characteristics."""

    binding_id: str
    object_id: str
    logical_object_id: str
    zone_change_counter: int
    expected_zone: str
    origin: UntargetedObjectOrigin
    original_ref: str | None = None

    def __post_init__(self) -> None:
        _require_nonempty_str(self.binding_id, "Untargeted handle binding_id")
        _require_nonempty_str(self.object_id, "Untargeted handle object_id")
        _require_nonempty_str(self.logical_object_id, "Untargeted handle logical_object_id")
        if type(self.zone_change_counter) is not int or self.zone_change_counter < 0:
            raise SemanticNodeError("Untargeted handle zone_change_counter must be a nonnegative integer")
        _require_nonempty_str(self.expected_zone, "Untargeted handle expected_zone")
        if not isinstance(self.origin, UntargetedObjectOrigin):
            raise SemanticNodeError("Untargeted handle origin must be an UntargetedObjectOrigin")
        if self.original_ref is not None:
            _require_nonempty_str(self.original_ref, "Untargeted handle original_ref")

    def matches_card(self, card: Any, *, require_current_zone: bool = True) -> bool:
        """True iff ``card`` is the same logical object (ignores all characteristic changes)."""
        if card is None:
            return False
        if (
            getattr(card, "object_id", None) != self.object_id
            or getattr(card, "logical_object_id", None) != self.logical_object_id
            or getattr(card, "zone_change_counter", None) != self.zone_change_counter
            or getattr(card, "phased_out", False) is True
        ):
            return False
        if require_current_zone and getattr(card, "zone", None) != self.expected_zone:
            return False
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "untargeted_logical_object",
            "schema_version": 1,
            "binding_id": self.binding_id,
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
            "zone_change_counter": self.zone_change_counter,
            "expected_zone": self.expected_zone,
            "origin": self.origin.value,
            "original_ref": self.original_ref,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> UntargetedLogicalObjectHandle:
        expected_keys = {
            "kind",
            "schema_version",
            "binding_id",
            "object_id",
            "logical_object_id",
            "zone_change_counter",
            "expected_zone",
            "origin",
            "original_ref",
        }
        if not isinstance(value, Mapping) or set(value) != expected_keys:
            raise SemanticNodeError("Malformed untargeted_logical_object handle")
        if (
            value["kind"] != "untargeted_logical_object"
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
        ):
            raise SemanticNodeError("Unsupported untargeted_logical_object schema version")
        try:
            origin = UntargetedObjectOrigin(value["origin"])
        except ValueError as exc:
            raise SemanticNodeError(f"Unknown untargeted handle origin: {value['origin']!r}") from exc
        return cls(
            binding_id=value["binding_id"],
            object_id=value["object_id"],
            logical_object_id=value["logical_object_id"],
            zone_change_counter=value["zone_change_counter"],
            expected_zone=value["expected_zone"],
            origin=origin,
            original_ref=value["original_ref"],
        )


def bind_untargeted_logical_object(
    card: Any,
    *,
    binding_id: str,
    origin: UntargetedObjectOrigin | str,
    expected_zone: str | None = None,
) -> UntargetedLogicalObjectHandle:
    """CR 608.2k: create a typed untargeted logical-object handle from a live card."""
    if card is None:
        raise SemanticNodeError("Cannot bind untargeted handle for missing card")
    resolved_origin = (
        origin if isinstance(origin, UntargetedObjectOrigin) else UntargetedObjectOrigin(origin)
        if type(origin) is str and origin in {o.value for o in UntargetedObjectOrigin}
        else None
    )
    if resolved_origin is None:
        raise SemanticNodeError(f"Invalid untargeted handle origin: {origin!r}")
    zone = expected_zone if expected_zone is not None else getattr(card, "zone", None)
    return UntargetedLogicalObjectHandle(
        binding_id=binding_id,
        object_id=getattr(card, "object_id", None),
        logical_object_id=getattr(card, "logical_object_id", None),
        zone_change_counter=getattr(card, "zone_change_counter", None),
        expected_zone=zone,
        origin=resolved_origin,
        original_ref=getattr(card, "ref", None),
    )


def store_untargeted_handle_in_context(
    context: dict[str, Any],
    handle: UntargetedLogicalObjectHandle,
) -> dict[str, Any]:
    """Store a serialized CR 608.2k handle into a stack/trigger context without clobbering."""
    if not isinstance(context, dict) or not isinstance(handle, UntargetedLogicalObjectHandle):
        raise SemanticNodeError("Expected context dict and UntargetedLogicalObjectHandle")
    bucket = context.setdefault("untargeted_object_handles", {})
    if not isinstance(bucket, dict):
        raise SemanticNodeError("context['untargeted_object_handles'] must be a dict")
    payload = handle.to_dict()
    existing = bucket.get(handle.binding_id)
    if existing is not None and existing != payload:
        raise SemanticNodeError(
            f"Untargeted logical-object binding {handle.binding_id!r} is already bound to a different object"
        )
    bucket[handle.binding_id] = payload
    return payload


def resolve_untargeted_logical_object(
    host: SemanticValueHost,
    handle: UntargetedLogicalObjectHandle | Mapping[str, Any],
    *,
    require_current_zone: bool = True,
) -> Any | None:
    """CR 608.2k: resolve an untargeted object by logical identity, ignoring characteristic changes."""
    parsed = (
        handle
        if isinstance(handle, UntargetedLogicalObjectHandle)
        else UntargetedLogicalObjectHandle.from_dict(handle)
    )
    card = host.state.cards.get(parsed.object_id)
    if not parsed.matches_card(card, require_current_zone=require_current_zone):
        return None
    return card


def resolve_untargeted_handle_from_item(
    host: SemanticValueHost,
    item: Any,
    binding_id: str,
    *,
    require_current_zone: bool = True,
) -> Any | None:
    """CR 608.2k: look up and resolve a stored untargeted handle from a stack item's context."""
    _require_nonempty_str(binding_id, "Untargeted handle binding_id")
    context = getattr(item, "context", None)
    if not isinstance(context, Mapping):
        raise SemanticNodeError("Stack item context is missing")
    bucket = context.get("untargeted_object_handles")
    if not isinstance(bucket, Mapping) or binding_id not in bucket:
        raise SemanticNodeError(f"Untargeted logical-object binding {binding_id!r} is missing")
    return resolve_untargeted_logical_object(
        host,
        bucket[binding_id],
        require_current_zone=require_current_zone,
    )


__all__ = [
    "GameInfoQuerySpec",
    "InformationSourceKind",
    "ObjectActionActor",
    "OneTimeGameInfoCache",
    "OneTimeGameInfoResult",
    "SemanticValueHost",
    "UntargetedLogicalObjectHandle",
    "UntargetedObjectOrigin",
    "bind_untargeted_logical_object",
    "capture_object_lki",
    "resolve_object_action_actor",
    "resolve_one_time_game_info",
    "resolve_semantic_value",
    "resolve_untargeted_handle_from_item",
    "resolve_untargeted_logical_object",
    "store_untargeted_handle_in_context",
]


def _resolve_target_information_value(host,value,item):
    """Keep the related current, departure and physical-owner value codecs together."""
    from ..target_controller_information import (
        resolve_target_controller_information,resolve_target_owner_information,resolve_occurrence_controller_information,
    )
    from ..rules.opponent_damage_source_sacrifice import resolve_opponent_damage_source_players

    reader={'target_controller_information':resolve_target_controller_information,
        'target_owner_information':resolve_target_owner_information,
        'occurrence_controller_information':resolve_occurrence_controller_information,
        'damage_dealer_controller_information':resolve_occurrence_controller_information,
        'opponent_damage_source_sacrifice_player_set':resolve_opponent_damage_source_players}[value['kind']]
    try:return reader(host,value,item)
    except (TypeError,ValueError) as exc:raise SemanticNodeError(str(exc)) from exc

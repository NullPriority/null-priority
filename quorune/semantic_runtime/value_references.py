"""String, target-group, attachment, typed-amount, and target-info reference resolution."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Mapping

from ..attachment_references import (
    AttachmentReferenceError,
    AttachmentReferenceSpec,
    resolve_source_attachment,
)
from ..granted_activation_model import GRANTING_ATTACHMENT_SACRIFICE_REF
from ..query_effect_amount_model import (
    CAST_X_AMOUNT_KIND,
    PUBLIC_QUERY_AMOUNT_KIND,
    PublicQueryAmountError,
)
from ..scalar_effect_amount_model import SCALAR_AMOUNT_KIND
from ..station import StationAbilityError, station_resolution_power
from .context import SemanticNodeError
from .explore import explore_source_controller
from .query_effect_amounts import resolve_cast_x_amount
from .value_effect_handlers import _resolve_granting_attachment_sacrifice

if TYPE_CHECKING:
    from .values import SemanticValueHost

_INDEX_GROUP = "index"
_TARGET_GROUP_REFERENCE = re.compile(
    r"\$target_group\.(?P<group>clause_[0-3]|target_[0-9]+|mode_[1-5]:[A-Za-z_][A-Za-z0-9_]*)"
    r"(?P<scalar>\.0|(?P<current_controller>\.current_controller\.0))?"
)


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
    from . import values as _values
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
                host, value, resolve=lambda ref: _values.resolve_semantic_value(host, ref, item),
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
            return _values.resolve_public_query_amount(host, value, item)
        if value['kind'] == CAST_X_AMOUNT_KIND:
            return resolve_cast_x_amount(value, item)
        if value['kind'] == SCALAR_AMOUNT_KIND:
            from ..counter_placement_sets import is_source_power_combat_counter_amount

            return _values.resolve_scalar_effect_amount(
                host, value, item, use_phased_source_lki=is_source_power_combat_counter_amount(value),
            )
    except PublicQueryAmountError as exc:
        raise SemanticNodeError(str(exc)) from exc
    raise SemanticNodeError('Typed semantic value kind is unsupported')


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


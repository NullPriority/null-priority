"""Read current typed characteristics only within the actor's legal search window."""

from dataclasses import replace

from ..ability_fragments import static_component_keys
from ..carddb_characteristics import library_card_rules_names, public_object_rules_names
from ..carddb import library_uses_front
from ..errors import GameRuleError
from ..library_search_model import (
    COLORLESS_NONLAND_EXILE_SEARCH_CAPABILITY, COLORLESS_NONLAND_LIBRARY_QUERY,
    TARGET_NAME_PERMANENT_TYPES, TARGET_NAME_SEARCH_SNAPSHOT, TargetNameLibrarySearchSpec,
    validate_colorless_nonland_exile_search,
)
from ..replacement.immutable import FrozenMap
from ..native_rules import native
from ..object_query import ObjectQueryResult, _numeric_plan, object_matches_query, object_query_result
from ..qualified_library_search_model import QualifiedLibrarySearchSpec
from ..named_search_model import LiteralNameBattlefieldSearchSpec, decode_literal_library_search
from ..triggered_mana_model import FIXED_TRIGGERED_MANA_EVENT, fixed_triggered_mana_spec
from .activation.query import current_activation_catalog
from .current_face_keywords import library_card_keyword_abilities
from .library_search_rules import library_search_object_ids


def colorless_nonland_exile_search_options(host, player, effect):
    validate_colorless_nonland_exile_search(effect)
    options = []
    for object_id in library_search_object_ids(host, player, "library"):
        card = host.state.cards[object_id]
        record = host.card_record(card)
        if record is None or not card.is_card_object:
            continue
        if record.faces and library_uses_front(record.layout):
            card = replace(card, active_face=record.faces[0]["name"])
        effective = host._effective_card_data(card)
        row = object_query_result(
            card, effective, type_parts=host._type_parts(str(effective.get("type_line") or "")),
            known_to_actor=True, attached_to_ref=None,
        )
        if object_matches_query(row, COLORLESS_NONLAND_LIBRARY_QUERY):
            options.append({"id": card.ref, "name": card.printed_name})
    return options


def require_resolving_colorless_exile_search(host, item, effect):
    try:
        validate_colorless_nonland_exile_search(effect)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    program = host.semantics.get(item.semantic_key)
    if (item.kind != "activated_ability" or item.targets or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or COLORLESS_NONLAND_EXILE_SEARCH_CAPABILITY not in program.capability_dependencies
            or tuple(program.effects) != (FrozenMap(effect),)):
        raise GameRuleError("The exile search requires its original trusted resolving activation")


def grant_colorless_search_exile_casts(host, item, moved):
    from ..impulse_access import grant_temporary_cast_permission
    from ..impulse_access_model import ImpulseAccessDuration, TemporaryCastPermissionGrant

    grant = TemporaryCastPermissionGrant(item.controller, ImpulseAccessDuration.END_OF_TURN, None, True, item.ref)
    for card in moved:
        if card.zone == "exile" and not card.face_down and card.owner == item.controller and card.is_card_object:
            grant_temporary_cast_permission(host, card=card, grant=grant, reason=item.label,
                                            exclusive_free_cast=True, exile_incarnation=card.logical_object_id)


def qualified_library_card_matches(spec, row):
    return (object_matches_query(row, spec.query)
            and (spec.mana_value_max is None or row.mana_value <= spec.mana_value_max)
            and (not spec.mana_values_any or row.mana_value in spec.mana_values_any))


def library_card_has_mana_ability(host, card, effective):
    """Read actual typed abilities, independently of whether they can function in the library."""
    if any(ability.mana_ability for ability in current_activation_catalog(host, card, effective)):
        return True
    for key in static_component_keys(effective.get("ability_fragments", ())):
        program = host.semantics.get(key)
        if (program is not None and program.event == FIXED_TRIGGERED_MANA_EVENT
                and host.semantic_program_is_current_trusted(program)
                and fixed_triggered_mana_spec(program) is not None):
            return True
    return False


def qualified_library_search_options(host, player, effect):
    spec = QualifiedLibrarySearchSpec.from_effect(effect)
    actual_card_disjunction = spec.instant_or_flash or spec.artifact_mana_or_basic_land
    options = []
    stat_rows = []
    for oid in library_search_object_ids(host, player, "library"):
        card = host.state.cards[oid]
        if spec.stat_bound is not None or actual_card_disjunction:
            record = host.card_record(card)
            if record is None or card.is_token or (actual_card_disjunction and not card.is_card_object):
                continue
            if record.faces and library_uses_front(record.layout):
                # Use the normal face while retaining the original library identity for live effects.
                card = replace(card, active_face=record.faces[0]["name"])
        effective = host._effective_card_data(card)
        row = object_query_result(
            card, effective, type_parts=host._type_parts(str(effective.get("type_line") or "")),
            known_to_actor=True, attached_to_ref=None,
        )
        if spec.stat_bound is not None:
            stat_rows.append(row)
            continue
        if not qualified_library_card_matches(spec, row):
            continue
        if (spec.instant_or_flash and "instant" not in row.types
                and "flash" not in library_card_keyword_abilities(host, card)):
            continue
        if spec.artifact_mana_or_basic_land:
            basic_land = "land" in row.types and "basic" in row.supertypes
            if not basic_land and ("artifact" not in row.types or not library_card_has_mana_ability(host, card, effective)):
                continue
        if spec.keywords_any and library_card_keyword_abilities(host, card).isdisjoint(spec.keywords_any):
            continue
        options.append({"id": card.ref, "name": card.printed_name})
    if spec.stat_bound is not None:
        # Library cards have no controller (CR 108.4/110.2), while the native
        # helper's shared creature visitor currently casts controller to str
        # even when selected_controller is None and zone is "library".
        native_rows = tuple(
            replace(row, controller=row.owner)
            if row.zone == "library" and row.controller is None and type(row.owner) is str
            else row
            for row in stat_rows
        )
        positions = native.numeric_creature_positions(
            native_rows, ObjectQueryResult, None, _numeric_plan(spec.stat_bound), "library",
        )
        if positions is None:
            raise GameRuleError("Invalid creature statistics in the resolving library search")
        return [
            {"id": stat_rows[position].ref, "name": host.state.cards[stat_rows[position].object_id].printed_name}
            for position in positions
        ]
    return options


def literal_name_library_search_options(host, player, effect):
    try:
        spec = decode_literal_library_search(effect)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    battlefield = isinstance(spec, LiteralNameBattlefieldSearchSpec)
    names = {value.casefold() for value in (spec.names if battlefield else (spec.name,))}
    options = []
    for object_id in library_search_object_ids(host, player, "library"):
        card = host.state.cards[object_id]
        record = host.card_record(card)
        if record is None or names.isdisjoint(value.casefold() for value in library_card_rules_names(record)):
            continue
        if battlefield:
            data = host._effective_card_data(card)
            types = host._type_parts(str(data.get("type_line") or ""))[0]
            if not set(types).intersection(TARGET_NAME_PERMANENT_TYPES):
                continue
        options.append({"id": card.ref, "name": card.printed_name})
    return options


def _target_name_snapshot(host, player, effect, spec):
    card = host._resolve_object(player, effect["name_target"], zones={"battlefield"})
    data = host._effective_card_data(card)
    if (card.phased_out or (spec.permanent_to_battlefield and card.is_token)
            or "creature" not in host._type_parts(str(data.get("type_line") or ""))[0]):
        raise GameRuleError("Target-name search requires its current legal creature")
    names = public_object_rules_names(card, data, host.card_record(card))
    return {"reference": card.ref, "logical_object_id": card.logical_object_id, "names": list(dict.fromkeys(names))}


def bind_target_name_library_search(host, player, effect):
    try:
        spec = TargetNameLibrarySearchSpec.from_effect(effect, materialized=True)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if TARGET_NAME_SEARCH_SNAPSHOT in effect:
        raise GameRuleError("The target-name snapshot is only created as the search opens")
    return {**effect, TARGET_NAME_SEARCH_SNAPSHOT: _target_name_snapshot(host, player, effect, spec)}


def target_name_library_search_options(host, player, effect):
    try:
        spec = TargetNameLibrarySearchSpec.from_effect(effect, materialized=True)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    snapshot = effect.get(TARGET_NAME_SEARCH_SNAPSHOT)
    if snapshot != _target_name_snapshot(host, player, effect, spec):
        raise GameRuleError("The target-name search changed its original creature snapshot")
    names = frozenset(snapshot["names"])
    if not names:
        return []
    options = []
    for object_id in library_search_object_ids(host, player, "library"):
        card = host.state.cards[object_id]
        record = host.card_record(card)
        if record is None or names.isdisjoint(library_card_rules_names(record)):
            continue
        if spec.permanent_to_battlefield:
            data = host._effective_card_data(card)
            types = host._type_parts(str(data.get("type_line") or ""))[0]
            if not any(value in types for value in TARGET_NAME_PERMANENT_TYPES):
                continue
        options.append({"id": card.ref, "name": card.printed_name})
    return options



def move_subtype_search_results(host, owner, context, selected_cards, replacement_selections):
    """Keep selected nonpermanents private and move the remaining results as one batch."""
    from ..entry_counters import capture_prospective_entry_characteristics
    from ..external_entry_state_model import PERMANENT_CARD_TYPES

    entering = []
    for card in selected_cards:
        _, type_line = capture_prospective_entry_characteristics(host, card=card, enter_face=None)
        if host._type_parts(type_line)[0] & PERMANENT_CARD_TYPES:
            entering.append(card)
    controllers = {card.object_id: context.seat for card in entering}
    moved = owner.move_cards_simultaneously(
        tuple((card.object_id, "battlefield") for card in entering),
        destination_controllers=controllers,
        putting_players=controllers,
        reason=f"{context.item.label} search",
        log=False,
        replacement_selections=replacement_selections,
    )
    resulting = {card.object_id: card for card in moved}
    return [resulting.get(card.object_id, card) for card in selected_cards]

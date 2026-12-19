"""Commit the private Hideaway partition and retain exact exile look grants."""

from ..hideaway_model import (
    HIDEAWAY_DESTINATION, HIDEAWAY_MECHANIC, HIDEAWAY_PAIR, HIDEAWAY_SOURCE_ANNOTATION, HideawaySelection,
    uses_hideaway_selection, validate_hideaway_selection,
)
from ..linked_ability_exile_state import current_linked_ability_exile, record_linked_ability_exile
from ..linked_exile_return_model import ExiledObjectIdentity
from ..linked_library_imprint_model import library_imprint_source
from ..continuous_effect_model import ContinuousObjectIdentity
from ..zone_transitions import ZoneTransitionOwner
from .effect_shape_walkers import nested_effects
from .library_selection import LibrarySelectionError, place_library_remainder_on_bottom


def _selection_spec(effects, target_schema) -> HideawaySelection | None:
    if target_schema is not None or len(effects) != 1:
        return None
    try:
        return validate_hideaway_selection(effects[0], player="$controller")
    except (TypeError, ValueError):
        return None


def hideaway_selection_node_capabilities(*, effects, target_schema):
    selection = _selection_spec(effects, target_schema)
    return selection.capabilities if selection is not None else ()


def _selection_for_program(program) -> HideawaySelection | None:
    payloads = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                     if uses_hideaway_selection(effect))
    if not payloads and HIDEAWAY_MECHANIC not in program.coverage:
        return None
    selection = _selection_spec(payloads, program.target_schema)
    if (selection is None or tuple(program.effects) != payloads
            or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.provenance.get("template_id") != selection.template_id
            or program.handlers or program.cost_schema is not None or program.event_condition is not None
            or getattr(program, "trigger_limit", None) is not None):
        raise ValueError("Hideaway requires its exact self-entry trigger and whole private selection")
    return selection


def hideaway_selection_program_dependencies(program):
    selection = _selection_for_program(program)
    return selection.capabilities if selection is not None else ()


def _grant_exile_view(card, viewer):
    if card.face_down and viewer not in card.known_to:
        card.known_to = sorted({*card.known_to, viewer})
        return True
    return False


def grant_hideaway_control_view(host, permanent, controller):
    """Retain a current controller's look access on only the original exile incarnation."""
    if (host.state.cards.get(permanent.object_id) is not permanent
            or permanent.phased_out or permanent.zone != "battlefield"
            or controller != permanent.controller):
        return ()
    source = ContinuousObjectIdentity(permanent.object_id, permanent.logical_object_id)
    return tuple(
        identity.object_id
        for identity in current_linked_ability_exile(host, source=source, ability_pair=HIDEAWAY_PAIR)
        if _grant_exile_view(host.state.cards[identity.object_id], controller)
    )


def commit_hideaway_selection(host, *, actor, player, arrangement, cards, reason,
                             source_stack_ref, looked_are_public, selected_are_public, replacement_selections):
    if (actor != player or looked_are_public is not False or selected_are_public is not False
            or arrangement.selected_destination != HIDEAWAY_DESTINATION):
        raise LibrarySelectionError("Hideaway requires the controller's private library window")
    item = host.state.stack[-1] if host.state.stack else None
    if item is None or item.ref != source_stack_ref:
        raise LibrarySelectionError("Hideaway requires the active resolving trigger")
    try:
        source = library_imprint_source(item, actor=actor)
        program = host.semantics.get(item.semantic_key)
        if program is None or not host.semantic_program_is_current_trusted(program):
            raise ValueError("The resolving stack item does not own Hideaway selection")
        selection = _selection_for_program(program)
        if selection is None:
            raise ValueError("The resolving stack item does not own Hideaway selection")
    except (TypeError, ValueError) as exc:
        raise LibrarySelectionError(str(exc)) from exc
    return _commit_hideaway_partition(
        host, source=source, selection=selection, actor=actor,
        arrangement=arrangement, cards=cards, reason=reason, source_stack_ref=source_stack_ref,
        replacement_selections=replacement_selections,
    )


def _commit_hideaway_partition(host, *, source, selection: HideawaySelection, actor, arrangement, cards, reason,
                               source_stack_ref, replacement_selections):
    library = host.state.players[actor].zones["library"]
    # The shared selector has already revalidated order and incarnation.
    if len(arrangement.looked) != min(selection.look_count, len(library)):
        raise LibrarySelectionError("Hideaway requires the original top N cards of the library")
    if not arrangement.looked:
        return ()

    selected, = arrangement.selected_refs
    moved = ZoneTransitionOwner(host).move_card(
        cards[selected].object_id, "exile", reason=reason, semantic_events=True,
        private_library_exile_viewer=actor, private_replacement_journal=True,
        replacement_selections=replacement_selections,
    )
    if moved.zone == "exile":
        record_linked_ability_exile(
            host, source=source, ability_pair=HIDEAWAY_PAIR,
            objects=(ExiledObjectIdentity(moved.object_id, moved.ref, moved.logical_object_id),),
        )
        permanent = host.state.cards.get(source.object_id)
        if (permanent is not None and permanent.zone == "battlefield"
                and permanent.logical_object_id == source.logical_object_id):
            permanent.annotations[HIDEAWAY_SOURCE_ANNOTATION] = source.logical_object_id
            grant_hideaway_control_view(host, permanent, permanent.controller)

    place_library_remainder_on_bottom(host, actor, source_stack_ref, arrangement, cards)
    host._log(
        actor, "library.selection", "Put the rest of the privately viewed cards on the library bottom at random.",
        {"player": actor, "looked_count": len(arrangement.looked), "remainder_count": len(arrangement.remainder_refs),
         "remainder_destination": "library_bottom", "reason": reason},
        visibility=[actor, "analyst"], importance=1,
        changed_objects=[identity.object_id for identity in arrangement.looked], changed_players=[actor],
    )
    return tuple(identity.ref for identity in arrangement.looked)

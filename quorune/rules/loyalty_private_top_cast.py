"""One paid loyalty partition and an owner-only creature cast permission."""
from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


VERSION = 49
DESIGNATION_VERSION = 5
CAPABILITY = "library.exile.loyalty_private_top_creature_cast"
MECHANIC = "loyalty-private-top-creature-cast"
TEMPLATE = "loyalty-private-top-creature-cast-v1"
DESTINATION = "private_loyalty_creature_cast"
DEPENDENCIES = (CAPABILITY, "library.select.fixed_controller", "zone.change.destination_replacement")
_CONTINUATION = frozenset((
    "_choice_actor", "_effective_minimum", "_effective_maximum", "_eligible_groups",
    "_looked_objects", "_stack_label",
))


def selection_effect(count, *, controller="$controller"):
    if type(count) is not int or not 1 <= count <= 4:
        raise ValueError("Private loyalty selection requires a bounded fixed top window")
    return {
        "op": "fixed_library_selection", "schema_version": VERSION, "player": controller, "look_count": count,
        "public_reveal": False, "selected_reveal": False, "selection_policy": "fixed_any",
        "minimum": 1, "maximum": 1, "predicate_groups": [], "selected_destination": DESTINATION,
        "remainder_destination": "library_bottom", "remainder_order": "chosen",
    }


def uses_selection(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == "fixed_library_selection"
            and (effect.get("schema_version") == VERSION or effect.get("selected_destination") == DESTINATION))


def validate_selection(effect, *, controller="$controller"):
    if (not uses_selection(effect) or type(effect.get("schema_version")) is not int
            or type(effect.get("minimum")) is not int or type(effect.get("maximum")) is not int
            or effect.get("public_reveal") is not False or effect.get("selected_reveal") is not False
            or FrozenMap(effect) != FrozenMap(selection_effect(effect.get("look_count"), controller=controller))):
        raise ValueError("Private loyalty selection requires its exact single exile and chosen bottom")


def _closed_negative_loyalty(cost):
    from .owner_library_position_shapes import has_exact_tap_price

    if not isinstance(cost, Mapping) or cost.get("tap_source") is not False:
        return False
    amount, text = cost.get("loyalty_delta"), cost.get("text")
    return (
        type(amount) is int and amount < 0 and type(text) is str and text.replace("−", "-") == str(amount)
        and has_exact_tap_price({**cost, "loyalty_delta": None, "tap_source": True, "text": "{T}"})
    )


def node_dependencies(effects, target_schema, active_zone, cost_schema):
    if (target_schema is not None or active_zone != "battlefield" or len(effects) != 1
            or not _closed_negative_loyalty(cost_schema)):
        return ()
    try:
        validate_selection(effects[0])
    except (TypeError, ValueError):
        return ()
    return DEPENDENCIES


def program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and not any(uses_selection(effect)
            for effect in nested_effects((program.effects, program.handlers, program.target_schema, program.cost_schema)))):
        return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    required = node_dependencies(program.effects, program.target_schema, program.active_zone, program.cost_schema)
    if (not required or program.event != "activate" or program.event_condition is not None
            or not program.ability_id.startswith("ability:") or program.provenance.get("granted_only")
            or program.trigger_limit is not None or program.destination is not None or len(program.handlers) != 1):
        raise ValueError("Private loyalty selection requires its original untargeted paid activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key != program.key or ability.target_schema is not None
            or FrozenMap(activated_ability_cost(ability)) != FrozenMap(program.cost_schema)):
        raise ValueError("Private loyalty selection changed its original price or activation")
    return required


def _current_program(host, item, actor):
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (item is None or program is None or item.kind != "activated_ability" or item.controller != actor
            or item.targets or item.context.get("currently_resolving") is not True
            or CAPABILITY not in program.capability_dependencies
            or not host.semantic_program_is_current_trusted(program) or not program_dependencies(program)):
        raise ValueError("Private loyalty selection requires a current admitted resolving activation")
    return program


def require_private_selection_scope(host, item, actor, effect):
    if not uses_selection(effect):
        if item is not None and item.kind == "activated_ability" and effect.get("op") == "fixed_library_selection":
            program = host.semantics.get(item.semantic_key) if item.semantic_key else None
            if program is not None and CAPABILITY in program.capability_dependencies:
                raise ValueError("Private loyalty selection changed its original destination")
        return
    program = _current_program(host, item, actor)
    fields = set(effect).intersection(_CONTINUATION)
    if fields and (fields != _CONTINUATION or effect.get("_choice_actor") != actor):
        raise ValueError("Private loyalty selection changed its original chooser")
    base = {key: value for key, value in effect.items() if key not in fields}
    validate_selection(base, controller=actor)
    if FrozenMap(base) != FrozenMap({**program.effects[0], "player": actor}):
        raise ValueError("Private loyalty selection changed the paid activation's original window")


def committed_exile_viewer(state, card):
    from .private_opponent_top_exile import FIELD

    raw = card.annotations.get(FIELD)
    if (card.zone != "exile" or not card.is_card_object or not isinstance(raw, Mapping)
            or set(raw) != {"schema_version", "viewer", "identity"}
            or type(raw["schema_version"]) is not int or raw["schema_version"] != DESIGNATION_VERSION
            or raw["identity"] != card.logical_object_id or type(raw["viewer"]) is not str
            or raw["viewer"] != card.owner or raw["viewer"] not in state.players
            or not state.players[raw["viewer"]].in_game
            or card.face_down and tuple(card.known_to) != (raw["viewer"],)):
        return None
    return raw["viewer"]


def creature_cast_permission(host, seat, card):
    from ..rules.casting.face_queries import prospective_cast_card
    from .private_opponent_top_exile import DURATION

    viewer = committed_exile_viewer(host.state, card)
    if viewer is None or viewer != seat:
        return None
    view = card if card.active_face is not None else prospective_cast_card(host, card)
    types, _, _ = host._type_parts(str(host._effective_card_data(view, ignore_face_down=True).get("type_line") or ""))
    if "creature" not in types or "land" in types:
        return None
    return {"player": seat, "zone": "exile", "without_mana_cost": False,
            "allow_land": False, "allow_spell": True, "duration": DURATION}


def commit_selection(host, *, actor, player, arrangement, cards, reason, source_stack_ref,
                     looked_are_public, selected_are_public, replacement_selections):
    from ..zone_transitions import ZoneTransitionOwner
    from .library_partition import LibraryPartitionError, commit_ordered_library_partition
    from .library_selection import LibrarySelectionError
    from .private_opponent_top_exile import FIELD

    item = next((item for item in host.state.stack if item.ref == source_stack_ref), None)
    library = host.state.players[player].zones["library"]
    try:
        program = _current_program(host, item, actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise LibrarySelectionError(str(exc)) from exc
    if (actor != player or looked_are_public or selected_are_public
            or len(arrangement.looked) != min(program.effects[0]["look_count"], len(library))):
        raise LibrarySelectionError("Private loyalty selection changed its original private top window")
    if not arrangement.looked:
        return ()
    selected, = arrangement.selected_refs
    original = cards[selected].logical_object_id
    moved = ZoneTransitionOwner(host).move_card(
        cards[selected].object_id, "exile", private_library_exile_viewer=actor,
        private_replacement_journal=True, reason=reason, semantic_events=True, log=False,
        replacement_selections=replacement_selections,
    )
    if (moved.zone == "exile" and moved.face_down and moved.is_card_object and moved.owner == actor
            and moved.object_id == cards[selected].object_id and moved.logical_object_id != original
            and tuple(moved.known_to) == (actor,)):
        moved.annotations[FIELD] = {"schema_version": DESIGNATION_VERSION, "viewer": actor, "identity": moved.logical_object_id}
    bottom = [cards[ref].object_id for ref in arrangement.remainder_refs]
    try:
        commit_ordered_library_partition(library, top_top_first=(), bottom_bottom_first=bottom)
    except LibraryPartitionError as exc:
        raise LibrarySelectionError(str(exc)) from exc
    host._log(actor, "library.selection", "Finished the private loyalty library partition.",
              {"player": actor, "looked_count": len(arrangement.looked), "remainder_count": len(bottom)},
              visibility=[actor], importance=1, changed_players=[actor])
    return tuple(identity.ref for identity in arrangement.looked)

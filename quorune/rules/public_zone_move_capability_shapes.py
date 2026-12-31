from __future__ import annotations
from .rdup_5_common import is_closed_native_program

"""Capability closure for fixed public-origin zone-move effects."""

from typing import Any, Iterable, Mapping, Sequence
from .linked_exile_return_shapes import linked_exile_return_node_capabilities
from .spell_closure_common import is_unconditional_direct_spell_program, require_single_direct_spell_program
from ..linked_exile_return_model import LINKED_EXILE_RETURN_CAPABILITY, LINKED_EXILE_RETURN_MECHANIC

from ..affected_permanents import (
    AffectedPermanentSetError,
    AffectedPermanentSetSpec,
    DEFENDING_PLAYER_UNTAP_SET_FIELD,
    TARGET_PLAYER_CREATURE_UNTAP_SNAPSHOT_FIELD,
    TARGET_OPPONENT_NONLAND_UNTAP_SNAPSHOT_FIELD,
    decode_target_player_creature_untap_snapshot,
    target_player_creature_snapshot_target_schema,
    PermanentControllerRelation,
    decode_defending_player_creature_untap,
)
from ..attachment_references import (
    AttachmentReferenceError,
    AttachmentReferenceKind,
    AttachmentReferenceSpec,
)
from ..object_predicate import ObjectQueryError, ObjectQuerySpec, object_query_capabilities
from ..public_zone_moves import (
    ANNOUNCED_GRAVEYARD_RETURN_CAPABILITY, ANNOUNCED_GRAVEYARD_RETURN_VERSION,
    ANNOUNCED_MANA_VALUE_MAX_FIELD, PUBLIC_AURA_ENTRY_VERSIONS,
    SAME_TURN_GRAVEYARD_RETURN_VERSIONS, TARGETED_SAME_TURN_GRAVEYARD_RETURN_VERSION, PUBLIC_CHOSEN_GRAVEYARD_RETURN_VERSIONS,
    same_turn_graveyard_return_history_query, targeted_same_turn_graveyard_return_schema,
    OWN_GRAVEYARD_TYPE_CHOICE_FIELD,
    PUBLIC_ARTIFACT_HASTE_RETURN_VERSION, TARGET_PLAYER_GRAVEYARD_EXILE_VERSION,
    own_graveyard_type_return_dependencies,
    PUBLIC_GRAVEYARD_POWER_RETURN_CAPABILITY,
    PUBLIC_GRAVEYARD_POWER_RETURN_VERSION,
    FIXED_OWNER_ZONE_MOVE_CAPABILITY,
    FIXED_OWNER_ZONE_MOVE_MECHANIC,
    TARGET_PLAYER_COMMANDER_RETURN_CAPABILITY, TARGET_PLAYER_COMMANDER_RETURN_VERSION,
    target_player_commander_return_spec,
    owned_permanent_library_bottom_target_schema,
    OWNER_LIBRARY_POSITION_CAPABILITY, OWNER_LIBRARY_POSITION_MECHANIC, OWNER_LIBRARY_POSITION_OPERATION,
    GRAVEYARD_LIBRARY_TARGET_CAPABILITY,
    GRAVEYARD_LIBRARY_TARGET_FIELD,
    PublicZoneDestination,
    PublicZoneMoveSetSpec,
    PublicZoneOrigin,
    PublicZoneRelationAxis,
    PublicZoneSeatRelation,
    stack_spell_exile_node_capabilities,
)
from ..replacement.immutable import FrozenMap, thaw_value
from ..targets import TargetGroup
from ..util import stable_json
from .graveyard_card_targets import (
    GraveyardCardTargetError,
    PublicGraveyardCardTargetSpec,
    OwnGraveyardCardTargetSpec,
)
from .permanent_predicate_capability_shapes import direct_permanent_target_schema_is_closed, direct_target_predicate_capabilities


SELECTED_GRAVEYARDS_DRAW_CAPABILITY = "resolution.effect.selected_player_graveyards_exile_draw"
SELECTED_GRAVEYARDS_DRAW_MECHANIC = "selected-player-graveyards-exile-draw"
SELECTED_GRAVEYARDS_DRAW_TEMPLATE = f"{SELECTED_GRAVEYARDS_DRAW_MECHANIC}-v1"


def selected_graveyards_draw_target_schema():
    from ..target_cardinality import AnnouncedTargetCardinality

    return {"zones": ["player"], "categories": ["player"], "player_relation": "any",
            "count_parameter": AnnouncedTargetCardinality("up_to", "any_number", schema_version=2).to_dict()}


def selected_graveyards_draw_effects():
    moves = PublicZoneMoveSetSpec(
        query=ObjectQuerySpec(zones=("graveyard",)), origin=PublicZoneOrigin.GRAVEYARD,
        destination=PublicZoneDestination.EXILE, relation_axis=PublicZoneRelationAxis.OWNER,
        seat_relation=PublicZoneSeatRelation.TARGET_PLAYERS, target_seats="$targets",
    )
    return ({"op": "move_public_zone_set", "source": "$source", "set": moves.to_dict()},
            {"op": "draw", "player": "$controller", "count": 1, "private": True})


def selected_graveyards_draw_cost_is_closed(cost_schema):
    from .activation.paid_characteristic_price import source_tap_sacrifice_price_is_closed

    return (source_tap_sacrifice_price_is_closed(cost_schema, with_mana=True)
            and cost_schema["mana"]["GENERIC"] == 2 and sum(cost_schema["mana"].values()) == 2)


def selected_graveyards_draw_capabilities(*, effects, target_schema, mechanics, active_zone, cost_schema):
    from ..target_cardinality import ANY_NUMBER_TARGET_CAPABILITY

    if (SELECTED_GRAVEYARDS_DRAW_MECHANIC not in mechanics or active_zone != "battlefield"
            or not selected_graveyards_draw_cost_is_closed(cost_schema)
            or thaw_value(target_schema) != selected_graveyards_draw_target_schema()
            or tuple(thaw_value(effects)) != selected_graveyards_draw_effects()
            or type(effects[1].get("count")) is not int or effects[1].get("private") is not True):
        return ()
    return (SELECTED_GRAVEYARDS_DRAW_CAPABILITY, ANY_NUMBER_TARGET_CAPABILITY, "target.revalidate_resolution",
            "zone.move.fixed_public_set", "zone.change.destination_replacement", "zone.draw.library_to_hand",
            "activation.source_zone_change.fixed")


def selected_graveyards_draw_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

    effects = tuple(nested_effects((program.effects, program.handlers)))
    if (SELECTED_GRAVEYARDS_DRAW_CAPABILITY not in program.capability_dependencies
            and SELECTED_GRAVEYARDS_DRAW_MECHANIC not in program.coverage
            and not any(isinstance(effect.get("set"), Mapping)
                        and effect["set"].get("seat_relation") == PublicZoneSeatRelation.TARGET_PLAYERS.value for effect in effects)):
        return ()
    required = selected_graveyards_draw_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        active_zone=program.active_zone, cost_schema=program.cost_schema,
    )
    if (not required or program.event != "activate" or program.event_condition is not None
            or tuple(handler.get("handler_id") for handler in program.handlers) != ("activation.catalog.pinned.v1",)):
        raise ValueError("Selected-player graveyard exile and draw require the original paid battlefield activation")
    return required


def is_closed_selected_graveyards_draw(program):
    return is_closed_native_program(selected_graveyards_draw_runtime_dependencies, program)


_PLAYER_TARGETS = (
    {"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "any"},
    {"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "opponent"},
)

_ALLOWED_TARGET_DESTINATIONS = {
    ("graveyard",): ("library",),
    ("exile",): ("graveyard",),
    ("battlefield",): ("hand", "library"),
}


def _char_form(types_all=(), subtypes_any=(), supertypes_any=()) -> dict[str, list[str]]:
    return {
        "types_all": list(types_all),
        "subtypes_any": list(subtypes_any),
        "supertypes_any": list(supertypes_any),
    }


def _target_schema_values() -> frozenset[str]:
    base = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1}
    schemas = [base]
    for values in (
        ("artifact",), ("artifact", "creature"), ("artifact", "enchantment"),
        ("artifact", "creature", "enchantment"), ("creature",), ("creature", "land"),
        ("enchantment",), ("land",),
    ):
        schemas.append({**base, "types_any": list(values)})
    schemas.extend((
        {**base, "characteristic_forms_any": [_char_form(types_all=("creature",)), _char_form(subtypes_any=("vehicle",))]},
        {**base, "types_none": ["land"], "characteristic_forms_any": [
            _char_form(types_all=("artifact",)),
            _char_form(supertypes_any=("legendary",)),
            _char_form(subtypes_any=("saga",)),
        ]},
        {"zones": ["graveyard"], "categories": ["card"], "count": 1},
        {"zones": ["graveyard"], "categories": ["card"], "types_any": ["artifact", "instant", "sorcery"], "count": 1},
        {"zones": ["exile"], "categories": ["card"], "face_down": False, "count": 1},
    ))
    return frozenset(stable_json(value) for value in schemas)


_OWNER_ZONE_TARGET_SCHEMAS = _target_schema_values()


def fixed_owner_zone_move_covered_mechanics(
    capability_ids: Iterable[str],
) -> tuple[str, ...]:
    supplied = set(capability_ids)
    from .public_exile_result_model import (
        ATTACKING_EXILE_SEARCH_CAPABILITY, ATTACKING_EXILE_SEARCH_MECHANIC,
        CREATURE_EXILE_INCUBATE_CAPABILITY, CREATURE_EXILE_INCUBATE_MECHANIC,
    )
    from ..event_card_return import EVENT_HAND_RETURN_CAPABILITY, EVENT_HAND_RETURN_MECHANIC

    covered: set[str] = set()
    for capability, mechanics in (
        (TARGET_PLAYER_COMMANDER_RETURN_CAPABILITY, ("return-to-command-zone",)),
        (CREATURE_EXILE_INCUBATE_CAPABILITY, (CREATURE_EXILE_INCUBATE_MECHANIC,)),
        (EVENT_HAND_RETURN_CAPABILITY, (EVENT_HAND_RETURN_MECHANIC,)),
        (ATTACKING_EXILE_SEARCH_CAPABILITY, (ATTACKING_EXILE_SEARCH_MECHANIC,)),
        (LINKED_EXILE_RETURN_CAPABILITY, (LINKED_EXILE_RETURN_MECHANIC, "cr-115-targets")),
        (OWNER_LIBRARY_POSITION_CAPABILITY, (OWNER_LIBRARY_POSITION_MECHANIC,)),
        (FIXED_OWNER_ZONE_MOVE_CAPABILITY, (FIXED_OWNER_ZONE_MOVE_MECHANIC, "fixed-public-zone-move", "return-to-owner-hand")),
        ("zone.move.fixed_private_hand_choice", ("fixed-private-hand-entry", "fixed-public-zone-move")),
        ("permanent.tap_state.fixed_set", ("fixed-public-tap-state-set", "tap-and-untap")),
    ):
        if capability in supplied:
            covered.update(mechanics)
    return tuple(sorted(covered))


def _battlefield_owner_shuffle_is_closed(effect, target_schema, types_any):
    return (dict(effect) == {"op": "shuffle_into_library", "card": "$target.0"}
            and isinstance(target_schema, Mapping) and type(target_schema.get("count")) is int
            and thaw_value(target_schema) == {
                "zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                "types_any": types_any,
            })


def creature_owner_shuffle_is_closed(effect, target_schema):
    return _battlefield_owner_shuffle_is_closed(effect, target_schema, ["creature"])


def artifact_enchantment_owner_shuffle_is_closed(effect, target_schema):
    return _battlefield_owner_shuffle_is_closed(effect, target_schema, ["artifact", "enchantment"])


def face_up_exile_owner_shuffle_is_closed(effect, target_schema):
    return (dict(effect) == {"op": "shuffle_into_library", "card": "$target.0"}
            and _closed_owner_zone_target_schema(target_schema)
            and tuple(target_schema["zones"]) == ("exile",))


def _closed_owner_zone_target_schema(value: Mapping[str, Any] | None) -> bool:
    if not isinstance(value, Mapping):
        return False
    try:
        TargetGroup.from_mapping(value)
    except (TypeError, ValueError):
        return False
    if stable_json(dict(value)) in _OWNER_ZONE_TARGET_SCHEMAS:
        return True
    if value.get("zones") == ["battlefield"]:
        return direct_permanent_target_schema_is_closed(value)
    if value.get("zones") == ["graveyard"]:
        try:
            OwnGraveyardCardTargetSpec.from_target_schema(value)
        except (GraveyardCardTargetError, TypeError, ValueError):
            return False
        return True
    return False


def _closed_graveyard_library_target(effect, target_schema) -> bool:
    if (set(effect) != {"op", "card", "destination", "position", GRAVEYARD_LIBRARY_TARGET_FIELD}
            or type(effect[GRAVEYARD_LIBRARY_TARGET_FIELD]) is not int or effect[GRAVEYARD_LIBRARY_TARGET_FIELD] != 1
            or effect["op"] != "move" or effect["card"] != "$target.0" or effect["destination"] != "library"
            or effect["position"] not in ("top", "bottom") or not isinstance(target_schema, Mapping)):
        return False
    schema = dict(target_schema)
    if "source_exclusion" in schema and schema.pop("source_exclusion") is not True:
        return False
    if "up_to" in schema:
        up_to = schema.pop("up_to")
        if type(up_to) is not int or up_to != 1 or "count" in schema:
            return False
        schema["count"] = 1
    for spec in (OwnGraveyardCardTargetSpec, PublicGraveyardCardTargetSpec):
        try:
            spec.from_target_schema(schema)
        except (GraveyardCardTargetError, TypeError, ValueError):
            continue
        return True
    return False


def _closed_return_choice(effect: Mapping[str, Any]) -> bool:
    if set(effect) != {
        "op",
        "actor",
        "players",
        "zone",
        "predicate",
        "count",
        "then",
        "prompt",
    } or (
        effect.get("op") != "choose_cards_apnap"
        or effect.get("actor") != "$controller"
        or effect.get("zone") != "battlefield"
        or effect.get("count") != 1
        or effect.get("then") != "return_owner_hand"
        or type(effect.get("prompt")) is not str
        or not effect.get("prompt")
    ):
        return False
    try:
        predicate = ObjectQuerySpec.from_dict(effect["predicate"])
    except (KeyError, TypeError, ObjectQueryError):
        return False
    players = effect.get("players")
    expected = (
        ObjectQuerySpec(
            zones=("battlefield",),
            types_all=("creature",),
        )
        if players == "all"
        else ObjectQuerySpec(
            zones=("battlefield",),
            types_all=("land",),
            tapped=True,
        )
        if players == ["$controller"]
        else None
    )
    return bool(expected is not None and predicate == expected)


EXILED_FLASHBACK_HAND_CAPABILITY = "zone.single_owner_move.exiled_flashback_to_hand"
EXILED_FLASHBACK_HAND_DEPENDENCIES = (
    EXILED_FLASHBACK_HAND_CAPABILITY, FIXED_OWNER_ZONE_MOVE_CAPABILITY,
    "target.revalidate_resolution", "zone.change.destination_replacement",
)


def owned_exiled_flashback_target():
    return {"zones": ["exile"], "categories": ["card"], "count": 1, "owner_relation": "you",
            "face_down": False, "keywords_all": ["flashback"]}


def _owned_exiled_flashback_move(effect, target_schema):
    return (effect == {"op": "move", "card": "$target.0", "destination": "hand"}
            and isinstance(target_schema, Mapping)
            and stable_json(thaw_value(target_schema)) == stable_json(owned_exiled_flashback_target()))


def exiled_flashback_hand_runtime_dependencies(program):
    schema = program.target_schema
    candidate = (isinstance(schema, Mapping) and "exile" in (schema.get("zones") or ())
                 and any(e.get("op") == "move" and e.get("destination") == "hand"
                         and e.get("card") == "$target.0" for e in program.effects))
    if EXILED_FLASHBACK_HAND_CAPABILITY not in program.capability_dependencies and not candidate:
        return ()
    if (not is_unconditional_direct_spell_program(program) or program.trigger_limit is not None
            or len(program.effects) != 1 or FIXED_OWNER_ZONE_MOVE_MECHANIC not in program.coverage
            or not _owned_exiled_flashback_move(program.effects[0], schema)):
        raise ValueError("Exile to hand requires the original owned face-up flashback target and move")
    return EXILED_FLASHBACK_HAND_DEPENDENCIES


def fixed_owner_zone_move_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Recognize the closed owner-destination single-object move family."""
    from .owner_library_position_shapes import END_STEP_SOURCE_OWNER_SHUFFLE_FIELD, end_step_source_owner_shuffle_capabilities

    if len(effects) == 1 and END_STEP_SOURCE_OWNER_SHUFFLE_FIELD in effects[0]:
        return end_step_source_owner_shuffle_capabilities(effects, target_schema, mechanic_ids)
    if len(effects) == 1 and effects[0].get("op") == OWNER_LIBRARY_POSITION_OPERATION:
        from .owner_library_position_shapes import owner_library_position_node_capabilities

        return owner_library_position_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
    mechanics = {str(value).casefold() for value in mechanic_ids}
    linked = linked_exile_return_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    if linked:
        return linked
    from ..event_card_return import (
        event_hand_return_node_capabilities, event_library_move_capabilities,
        is_event_hand_return, is_event_library_move, validate_event_library_move,
    )

    if len(effects) == 1 and is_event_hand_return(effects[0]):
        return event_hand_return_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    if len(effects) == 1 and is_event_library_move(effects[0]):
        if target_schema is not None or FIXED_OWNER_ZONE_MOVE_MECHANIC not in mechanics:
            return ()
        try:
            validate_event_library_move(effects[0])
        except (TypeError, ValueError):
            return ()
        return (FIXED_OWNER_ZONE_MOVE_CAPABILITY, *event_library_move_capabilities(effects[0]))
    if FIXED_OWNER_ZONE_MOVE_MECHANIC not in mechanics or len(effects) != 1:
        return ()
    effect = effects[0]
    from .opponent_spell_or_permanent_return import (
        ENTRY_FIELD, FIELD, MIXED_ORDINAL_FIELD, OPPOSING_SPELL_FIELD, SPELL_FIELD,
        mixed_ordinal_capabilities, opponent_spell_or_permanent_return_capabilities,
    )

    if MIXED_ORDINAL_FIELD in effect:
        return mixed_ordinal_capabilities(effect, target_schema)
    if {FIELD, ENTRY_FIELD, SPELL_FIELD, OPPOSING_SPELL_FIELD}.intersection(effect):
        return opponent_spell_or_permanent_return_capabilities(effect, target_schema)
    if _owned_exiled_flashback_move(effect, target_schema):
        return EXILED_FLASHBACK_HAND_DEPENDENCIES
    if target_schema == owned_permanent_library_bottom_target_schema():
        expected = {"op": "move", "card": "$target.0", "destination": "library", "position": "bottom"}
        return (FIXED_OWNER_ZONE_MOVE_CAPABILITY, "target.revalidate_resolution") if effect == expected else ()
    if GRAVEYARD_LIBRARY_TARGET_FIELD in effect:
        return ((FIXED_OWNER_ZONE_MOVE_CAPABILITY, GRAVEYARD_LIBRARY_TARGET_CAPABILITY, "target.revalidate_resolution")
                if _closed_graveyard_library_target(effect, target_schema) else ())
    if _closed_return_choice(effect):
        return (
            (FIXED_OWNER_ZONE_MOVE_CAPABILITY,)
            if target_schema is None
            else ()
        )
    operation = effect.get("op")
    if operation not in {"move", "shuffle_into_library"}:
        return ()
    card = effect.get("card")
    targeted = card == "$target.0"
    attached = isinstance(card, Mapping)
    if targeted is not _closed_owner_zone_target_schema(target_schema):
        return ()
    if not targeted and target_schema is not None:
        return ()
    if attached:
        try:
            attachment = AttachmentReferenceSpec.from_dict(card)
        except (AttachmentReferenceError, TypeError):
            return ()
        if (
            attachment.relation is not AttachmentReferenceKind.ENCHANTED
            or attachment.required_card_type != "creature"
        ):
            return ()
    elif not targeted and card != "$source.zone_object":
        return ()

    if operation == "shuffle_into_library":
        from .target_recipient_results import target_recipient_prefix_is_closed

        face_up_exile_target = face_up_exile_owner_shuffle_is_closed(effect, target_schema)
        if set(effect) != {"op", "card"} or not (
            attached or face_up_exile_target or artifact_enchantment_owner_shuffle_is_closed(effect, target_schema)
            or creature_owner_shuffle_is_closed(effect, target_schema)
            or targeted and target_recipient_prefix_is_closed(effect, target_schema, "owner")
        ):
            return ()
    else:
        expected = {"op", "card", "destination"}
        destination = effect.get("destination")
        if destination == "library":
            expected.add("position")
            if effect.get("position") not in {"top", "bottom", 2, 3, 4}:
                return ()
        elif destination not in {"graveyard", "hand"}:
            return ()
        if set(effect) != expected:
            return ()
        if targeted and isinstance(target_schema, Mapping):
            zones = target_schema.get("zones")
            allowed = _ALLOWED_TARGET_DESTINATIONS.get(tuple(zones)) if isinstance(zones, (list, tuple)) else None
            if allowed is not None and destination not in allowed:
                return ()
    return (
        FIXED_OWNER_ZONE_MOVE_CAPABILITY,
        *(direct_target_predicate_capabilities(target_schema)
          if targeted and direct_permanent_target_schema_is_closed(target_schema) else ()),
        *(("target.revalidate_resolution",) if targeted else ()),
        *(("attachment.reference.current_or_lki",) if attached else ()),
    )


def public_graveyard_card_exile_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if not {
        "exile",
        "fixed-public-zone-move",
        "cr-115-targets",
    }.issubset(mechanics):
        return ()
    if len(effects) != 1 or target_schema is None:
        return ()
    try:
        PublicGraveyardCardTargetSpec.from_target_schema(target_schema)
    except (GraveyardCardTargetError, TypeError):
        return ()
    effect = effects[0]
    from ..graveyard_card_result_model import GRAVEYARD_CARD_COUNTER_LIFE_OPERATION
    if effect.get('op') == GRAVEYARD_CARD_COUNTER_LIFE_OPERATION:
        from .graveyard_card_results import graveyard_card_counter_life_node_capabilities
        return graveyard_card_counter_life_node_capabilities(effects=effects, target_schema=target_schema)
    if (
        set(effect) != {"op", "card"}
        or effect.get("op") != "exile_public_graveyard_card"
        or effect.get("card") != "$target.0"
    ):
        return ()
    return (
        "card.exile.public_graveyard",
        "target.revalidate_resolution",
    )


TRIGGERED_SOURCE_EXILE_MECHANIC = "triggered-source-exile"
_SOURCE_EXILE_BY_ZONE = {
    "battlefield": ("exile_permanent", "$source.zone_object", "permanent.exile.effect"),
    "graveyard": ("exile_public_graveyard_card", "$source.graveyard_object", "card.exile.public_graveyard"),
}


def triggered_source_exile_result(zone):
    operation, reference, _capability = _SOURCE_EXILE_BY_ZONE[zone]
    return {"op": operation, "card": reference}


def triggered_source_exile_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (target_schema is not None or len(effects) != 1
            or TRIGGERED_SOURCE_EXILE_MECHANIC not in mechanic_ids):
        return ()
    return tuple(capability for zone, (_, _, capability) in _SOURCE_EXILE_BY_ZONE.items()
                 if effects[0] == triggered_source_exile_result(zone))


def triggered_source_exile_runtime_dependencies(program):
    marked = TRIGGERED_SOURCE_EXILE_MECHANIC in program.coverage
    if not marked and not any(
        effect.get("op") in ("exile_permanent", "exile_public_graveyard_card")
        and effect.get("card") in ("$source.zone_object", "$source.graveyard_object")
        for effect in program.effects
    ):
        return ()
    from ..state_trigger_model import STATE_TRIGGER_EVENT

    if program.event == STATE_TRIGGER_EVENT:
        from .state_triggers import state_trigger_runtime_dependencies

        required = state_trigger_runtime_dependencies(program)
        if "permanent.exile.effect" not in required:
            raise ValueError("State-triggered exile must use the original source-counter subscription")
        return ("permanent.exile.effect",)
    zone = program.active_zone
    from .target_announcements import TARGET_ANNOUNCEMENT_CAPABILITY, TARGET_ANNOUNCEMENT_EVENT
    if program.event == TARGET_ANNOUNCEMENT_EVENT:
        from .stack_controller_payment_shapes import source_opponent_target_announcement_condition_is_closed
        if (zone != "battlefield" or program.target_schema is not None or len(program.effects) != 1
                or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
                or not source_opponent_target_announcement_condition_is_closed(program.event_condition)
                or program.effects[0] != triggered_source_exile_result(zone)):
            raise ValueError("Source exile requires the opponent targeting its original incarnation")
        return (_SOURCE_EXILE_BY_ZONE[zone][2], TARGET_ANNOUNCEMENT_CAPABILITY)
    if (program.event != "creature.dies" or zone not in _SOURCE_EXILE_BY_ZONE
            or program.target_schema is not None or len(program.effects) != 1
            or program.effects[0] != triggered_source_exile_result(zone)):
        raise ValueError("Triggered source exile requires one source-bound creature death result")
    return (_SOURCE_EXILE_BY_ZONE[zone][2],)


def _mixed_zone_exile_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    from ..public_zone_moves import FixedMixedZoneExileSpec, MIXED_ZONE_EXILE_CAPABILITY, MixedZoneExileScope

    spec = FixedMixedZoneExileSpec.from_dict(value["set"])
    if value != spec.effect():
        raise ValueError("Mixed-zone exile requires its exact original source and set")
    if spec.scope is MixedZoneExileScope.CONTROLLER_HAND_DRAW_AND_PLAY:
        from .controller_hand_exile import DEPENDENCIES

        return DEPENDENCIES
    return ("zone.move.fixed_public_set", MIXED_ZONE_EXILE_CAPABILITY)


def artifact_haste_return_program_dependencies(program):
    from ..public_zone_moves import ARTIFACT_HASTE_RETURN_CAPABILITY
    from .effect_shape_walkers import nested_effects

    values = tuple(effect for effect in nested_effects((program.effects, program.handlers, program.target_schema))
                   if isinstance(effect.get("set"), Mapping)
                   and effect["set"].get("schema_version") == PUBLIC_ARTIFACT_HASTE_RETURN_VERSION)
    if not values and ARTIFACT_HASTE_RETURN_CAPABILITY not in program.capability_dependencies:
        return ()
    if (len(values) != 1 or tuple(program.effects) != values
            or not is_unconditional_direct_spell_program(program)
            or program.target_schema is not None or program.trigger_limit is not None):
        raise ValueError("Artifact haste return requires its original complete untargeted spell")
    return public_zone_move_set_payload_dependencies(values[0])


def _commander_return_dependencies(value, spec):
    from ..replacement.immutable import immutable_fingerprint
    from .commander_keyword_grants import commander_permanent_query_dependencies

    expected = {"op": "move_public_zone_set", "source": "$source",
                "set": target_player_commander_return_spec().to_dict()}
    if immutable_fingerprint(value) != immutable_fingerprint(expected):
        raise ValueError("Commander return requires the exact targeted, controlled battlefield set")
    return (
        "zone.move.fixed_public_set", "zone.change.destination_replacement",
        TARGET_PLAYER_COMMANDER_RETURN_CAPABILITY, *object_query_capabilities(spec.query),
        *commander_permanent_query_dependencies(spec.query.to_dict()),
    )


def target_player_commander_return_program_dependencies(program):
    """Bind the direct command movement only as the first half of its complete physical spell."""
    from .effect_shape_walkers import nested_effects

    from ..compiler.program_composition import commander_return_sequence_is_closed, uses_commander_return_sequence

    if (not uses_commander_return_sequence(program)
            and not any(row.get("op") == "move_public_zone_set" and isinstance(row.get("set"), Mapping)
                        and (row["set"].get("schema_version") == TARGET_PLAYER_COMMANDER_RETURN_VERSION
                             or row["set"].get("destination") == "command")
                        for row in nested_effects((program.effects, program.handlers, program.target_schema)))):
        return ()

    if not commander_return_sequence_is_closed(program):
        raise ValueError("Returning controlled commanders requires one targeted set followed by one controller draw")
    return (*public_zone_move_set_payload_dependencies(program.effects[0]), "target.revalidate_resolution",
            "zone.draw.library_to_hand")


def public_zone_move_set_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    """Require the explicit owners of the versioned public zone sets."""
    from ..public_zone_moves import is_mixed_zone_exile_spec

    if is_mixed_zone_exile_spec(value["set"]):
        return _mixed_zone_exile_payload_dependencies(value)
    spec = PublicZoneMoveSetSpec.from_dict(value["set"])
    if spec.schema_version == TARGET_PLAYER_COMMANDER_RETURN_VERSION:
        return _commander_return_dependencies(value, spec)
    from ..public_zone_moves import (
        ARTIFACT_HASTE_RETURN_CAPABILITY, NONHISTORIC_NONLAND_RETURN_CAPABILITY,
        PUBLIC_NONHISTORIC_NONLAND_RETURN_VERSION,
    )

    if spec.schema_version == PUBLIC_ARTIFACT_HASTE_RETURN_VERSION:
        if set(value) != {"op", "source", "set"} or value.get("source") != "$source" or value.get("op") != "move_public_zone_set":
            raise ValueError("Artifact haste return requires the complete typed movement")
        return ("zone.move.fixed_public_set", "zone.change.destination_replacement",
                "attachment.aura.typed_restriction", "continuous.resolution.fixed_characteristics_until_end_of_turn",
                ARTIFACT_HASTE_RETURN_CAPABILITY)

    if spec.schema_version == PUBLIC_NONHISTORIC_NONLAND_RETURN_VERSION:
        if set(value) != {"op", "source", "set"} or value.get("source") != "$source":
            raise ValueError("Nonhistoric return requires the original complete battlefield set effect")
        return ("zone.move.fixed_public_set", "zone.change.destination_replacement", NONHISTORIC_NONLAND_RETURN_CAPABILITY)
    from .cast_name_graveyard_returns import CAST_NAME_RETURN_CAPABILITY, CAST_NAME_RETURN_VERSION

    from ..public_zone_moves import ARRIVAL_BATCH_VERSION, OPPONENT_GRAVEYARD_ASSIMILATION_VERSION

    arrival = ()
    if spec.schema_version == OPPONENT_GRAVEYARD_ASSIMILATION_VERSION:
        from .opponent_graveyard_trigger_return import ARRIVAL_DEPENDENCIES

        if (set(value) != {"op", "source", "set"} or value.get("source") != "$source"
                or value.get("op") != "move_public_zone_set"):
            raise ValueError("Opponent graveyard assimilation requires the original spell effect")
        arrival = ARRIVAL_DEPENDENCIES
    history = (
        same_turn_graveyard_return_history_query(spec.seat_relation).capability_dependencies
        if spec.schema_version in SAME_TURN_GRAVEYARD_RETURN_VERSIONS else ()
    )
    from ..target_controller_information import TARGET_OWNER_INFORMATION_CAPABILITY

    return (
        "zone.move.fixed_public_set",
        *history,
        *arrival,
        *(("zone.move.current_turn_graveyard_arrivals",) if spec.schema_version == ARRIVAL_BATCH_VERSION else ()),
        *object_query_capabilities(spec.query),
        *((TARGET_OWNER_INFORMATION_CAPABILITY,) if isinstance(spec.target_seat, Mapping) else ()),
        *((CAST_NAME_RETURN_CAPABILITY,) if spec.schema_version == CAST_NAME_RETURN_VERSION else ()),
        *((PUBLIC_GRAVEYARD_POWER_RETURN_CAPABILITY,)
          if spec.schema_version == PUBLIC_GRAVEYARD_POWER_RETURN_VERSION else ()),
        *(("attachment.aura.typed_restriction",) if spec.schema_version in PUBLIC_AURA_ENTRY_VERSIONS
            and spec.destination is PublicZoneDestination.BATTLEFIELD else ()),
        *((ANNOUNCED_GRAVEYARD_RETURN_CAPABILITY,) if spec.schema_version == ANNOUNCED_GRAVEYARD_RETURN_VERSION else ()),
    )


def public_zone_move_set_runtime_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    """Do not retroactively add payload dependencies to historical set versions."""
    from .island_toughness_return import FIELD as ISLAND_TOUGHNESS, payload_dependencies as island_dependencies

    if ISLAND_TOUGHNESS in value:
        return island_dependencies(value)
    from .hand_size_power_exile import FIELD as HAND_SIZE_POWER_EXILE, payload_dependencies as hand_size_power_dependencies

    if HAND_SIZE_POWER_EXILE in value:
        return hand_size_power_dependencies(value)
    raw = value["set"]
    from ..public_zone_moves import is_mixed_zone_exile_spec

    if is_mixed_zone_exile_spec(raw):
        return _mixed_zone_exile_payload_dependencies(value)
    if isinstance(raw, Mapping) and raw.get("schema_version") == ANNOUNCED_GRAVEYARD_RETURN_VERSION:
        from ..query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY

        if (set(value) != {"op", "source", "set"} or value.get("source") != "$source"
                or CastXAmountSpec.from_dict(raw.get(ANNOUNCED_MANA_VALUE_MAX_FIELD)) != CastXAmountSpec()):
            raise ValueError("A graveyard return requires the spell's announced X")
        projected = {**value, "set": {**raw, ANNOUNCED_MANA_VALUE_MAX_FIELD: 2}}
        return (*public_zone_move_set_payload_dependencies(projected), DECLARED_AMOUNT_CAPABILITY)
    from ..public_zone_moves import PUBLIC_LOYALTY_COLORED_EXILE_VERSION

    if isinstance(raw, Mapping) and raw.get("schema_version") == PUBLIC_LOYALTY_COLORED_EXILE_VERSION:
        from .loyalty_spell_results import LOYALTY_COLORED_EXILE_CAPABILITY, loyalty_colored_exile_effect
        from ..query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY

        if thaw_value(value) != loyalty_colored_exile_effect():
            raise ValueError("A colored exile set requires the exact loyalty X payload")
        projected = {**value, "set": {**raw, ANNOUNCED_MANA_VALUE_MAX_FIELD: 0}}
        return (*public_zone_move_set_payload_dependencies(projected), DECLARED_AMOUNT_CAPABILITY,
                LOYALTY_COLORED_EXILE_CAPABILITY, "zone.change.destination_replacement")
    spec = PublicZoneMoveSetSpec.from_dict(raw)
    if spec.schema_version in PUBLIC_CHOSEN_GRAVEYARD_RETURN_VERSIONS:
        raise ValueError("Chosen graveyard return is generated only by its original public choice")
    from ..public_zone_moves import PUBLIC_NONHISTORIC_NONLAND_RETURN_VERSION, PUBLIC_NEGATIVE_POWER_EXILE_VERSION

    return public_zone_move_set_payload_dependencies(value) if spec.schema_version in {
        TARGET_PLAYER_COMMANDER_RETURN_VERSION,
        *PUBLIC_AURA_ENTRY_VERSIONS, PUBLIC_GRAVEYARD_POWER_RETURN_VERSION,
        PUBLIC_NONHISTORIC_NONLAND_RETURN_VERSION, PUBLIC_NEGATIVE_POWER_EXILE_VERSION,
    } else ()


CHOSEN_COLOR_PERMANENT_RETURN_TEMPLATE = "chosen-color-permanent-return-v1"


def chosen_color_permanent_return_effect() -> dict[str, Any]:
    from ..compiler.source_protection_choices import COLORS

    branches = {}
    for symbol, _ in COLORS:
        spec = PublicZoneMoveSetSpec(
            query=ObjectQuerySpec(zones=("battlefield",), colors_any=(symbol,)),
            origin=PublicZoneOrigin.BATTLEFIELD, destination=PublicZoneDestination.OWNER_HAND,
        )
        branches[symbol] = [{"op": "move_public_zone_set", "source": "$source", "set": spec.to_dict()}]
    return {
        "op": "choose_option", "player": "$controller", "prompt": "Choose a color.",
        "options": [{"id": symbol, "label": label} for symbol, label in COLORS],
        "then_by_choice": branches,
    }


def chosen_color_permanent_return_capabilities(effect, target_schema, mechanics):
    expected = chosen_color_permanent_return_effect()
    if (target_schema is not None or "cr-115-targets" in mechanics
            or stable_json(effect) != stable_json(expected)):
        return ()
    return tuple(sorted({
        capability
        for branch in expected["then_by_choice"].values()
        for capability in public_zone_move_set_payload_dependencies(branch[0])
    }))


def chosen_color_permanent_return_runtime_dependencies(program):
    if program.provenance.get("template_id") != CHOSEN_COLOR_PERMANENT_RETURN_TEMPLATE:
        return ()
    if ((program.event, program.active_zone) != ("resolve", "stack")
            or len(program.effects) != 1 or program.target_schema is not None
            or program.cost_schema is not None or program.handlers):
        raise ValueError("A chosen-color return requires one ordinary nontargeted spell effect")
    required = chosen_color_permanent_return_capabilities(program.effects[0], program.target_schema, program.coverage)
    if not required:
        raise ValueError("A chosen-color return requires one exact public return set for each of the five colors")
    return required


CHOSEN_TYPE_TAP_STATE_TEMPLATE = "chosen-type-target-player-tap-state-v1"
CHOSEN_TYPE_TAP_STATE_FIELD = "chosen_type_tap_state"
CHOSEN_TYPE_TAP_STATE_TARGET = {
    "zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "any",
}
CHOSEN_TYPE_TAP_STATE_MECHANICS = (
    "tap-and-untap", "fixed-public-tap-state-set", "cr-115-targets",
)


def _target_player_tap_set(card_type, tapped):
    return {
        "op": "set_public_tap_state", "source": "$source", "tapped": tapped,
        "set": AffectedPermanentSetSpec(
            query=ObjectQuerySpec(zones=("battlefield",), types_all=(card_type,), tapped=not tapped),
            controller_relation=PermanentControllerRelation.TARGET_PLAYER, target_controller="$target.0",
        ).to_dict(),
    }


def chosen_type_tap_state_effect():
    types = ("artifact", "creature", "land")
    return {
        "op": "choose_option", "player": "$controller", CHOSEN_TYPE_TAP_STATE_FIELD: 1,
        "prompt": "Choose artifact, creature, or land.",
        "options": [{"id": kind, "label": kind.title()} for kind in types],
        "then_by_choice": {
            kind: [{
                "op": "choose_option", "player": "$controller",
                "prompt": "Tap or untap the chosen type?",
                "options": [{"id": "tap", "label": "Tap"}, {"id": "untap", "label": "Untap"}],
                "then_by_choice": {
                    "tap": [_target_player_tap_set(kind, True)],
                    "untap": [_target_player_tap_set(kind, False)],
                },
            }]
            for kind in types
        },
    }


def chosen_type_tap_state_capabilities(effect, target_schema, mechanics):
    expected = chosen_type_tap_state_effect()
    if (
        not set(CHOSEN_TYPE_TAP_STATE_MECHANICS) <= set(mechanics)
        or stable_json(target_schema) != stable_json(CHOSEN_TYPE_TAP_STATE_TARGET)
        or stable_json(effect) != stable_json(expected)
    ):
        return ()
    dependencies = set()
    for options in expected["then_by_choice"].values():
        for result in options[0]["then_by_choice"].values():
            owned = fixed_public_tap_state_set_node_capabilities(
                effects=result, target_schema=target_schema, mechanic_ids=mechanics,
            )
            if not owned:
                return ()
            dependencies.update(owned)
    return tuple(sorted(dependencies))


def targeted_same_turn_graveyard_return_runtime_dependencies(program):
    if "zone.move.fixed_public_set" not in program.capability_dependencies:
        return ()
    from ..public_zone_moves import TARGETED_SAME_TURN_GRAVEYARD_RETURN_VERSIONS
    from .effect_shape_walkers import nested_effects

    if not any(
        effect.get("op") == "move_public_zone_set" and isinstance(effect.get("set"), Mapping)
        and effect["set"].get("schema_version") in TARGETED_SAME_TURN_GRAVEYARD_RETURN_VERSIONS
        for effect in nested_effects((program.effects, program.handlers))
    ):
        return ()
    if (program.event, program.active_zone) != ("resolve", "stack") or program.handlers or len(program.effects) != 1:
        raise ValueError("Targeted same-turn graveyard return requires its original resolving spell")
    required = fixed_public_zone_move_set_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Targeted same-turn graveyard return requires its original current arrival target schema")
    return required


def chosen_type_tap_state_runtime_dependencies(program):
    if not any(CHOSEN_TYPE_TAP_STATE_FIELD in effect for effect in program.effects) and (
        program.provenance.get("template_id") != CHOSEN_TYPE_TAP_STATE_TEMPLATE
    ):
        return ()
    require_single_direct_spell_program(
        program, "A chosen type tap-state set requires one complete resolving spell instruction",
    )
    required = chosen_type_tap_state_capabilities(program.effects[0], program.target_schema, program.coverage)
    if not required:
        raise ValueError("A chosen type tap-state set requires six exact results and the original target player")
    return required


def _targeted_same_turn_return_capabilities(spec, target_schema, mechanics, dependencies):
    from ..target_history import GRAVEYARD_BATTLEFIELD_ARRIVAL_FIELD

    if (
        spec.target_refs != "$targets" or "cr-115-targets" not in mechanics
        or thaw_value(FrozenMap(target_schema or {})) != targeted_same_turn_graveyard_return_schema(spec)
        or type(target_schema.get(GRAVEYARD_BATTLEFIELD_ARRIVAL_FIELD)) is not bool
    ):
        return ()
    return (*dependencies, "target.revalidate_resolution")


def _untargeted_payload_deps(effect, target_schema, loader):
    try:
        return loader(effect) if target_schema is None else ()
    except (TypeError, ValueError):
        return ()


def fixed_public_zone_move_set_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    from ..public_zone_moves import is_mixed_zone_exile_spec

    if (len(effects) == 1 and effects[0].get("op") == "move_public_zone_set"
            and is_mixed_zone_exile_spec(effects[0].get("set"))):
        if target_schema is not None:
            return ()
        try:
            return _mixed_zone_exile_payload_dependencies(effects[0])
        except (ValueError, TypeError, KeyError):
            return ()
    mechanic_ids = tuple(mechanic_ids)
    from .private_hand_entry_shapes import private_hand_collection_node_capabilities
    for resolver in (
        stack_spell_exile_node_capabilities,
        private_hand_collection_node_capabilities,
        fixed_private_hand_entry_node_capabilities,
    ):
        owned = resolver(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids)
        if owned:
            return owned
    if len(effects) == 1 and CHOSEN_TYPE_TAP_STATE_FIELD in effects[0]:
        return chosen_type_tap_state_capabilities(effects[0], target_schema, mechanic_ids)
    public_tap_state = fixed_public_tap_state_set_node_capabilities(
        effects=effects,
        target_schema=target_schema,
        mechanic_ids=mechanic_ids,
    )
    if public_tap_state:
        return public_tap_state
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if not {
        "fixed-public-zone-move",
        "fixed-public-zone-move-set",
    }.issubset(mechanics) or len(effects) != 1:
        return ()
    effect = effects[0]
    from ..public_zone_moves import OWNER_BOTTOM_CAPABILITY, OWNER_BOTTOM_MECHANIC, owner_bottom_effect
    if OWNER_BOTTOM_MECHANIC in mechanics:
        if target_schema is not None or type(effect.get("schema_version")) is not int or dict(effect) != owner_bottom_effect():
            return ()
        return (OWNER_BOTTOM_CAPABILITY, "zone.change.destination_replacement", "zone.move.fixed_public_set")
    from .island_toughness_return import FIELD as ISLAND_TOUGHNESS, payload_dependencies as island_dependencies
    if ISLAND_TOUGHNESS in effect:
        return _untargeted_payload_deps(effect, target_schema, island_dependencies)
    from .hand_size_power_exile import FIELD as HAND_SIZE_POWER_EXILE, payload_dependencies as hand_size_power_dependencies
    if HAND_SIZE_POWER_EXILE in effect:
        return _untargeted_payload_deps(effect, target_schema, hand_size_power_dependencies)
    if effect.get("op") == "choose_option":
        color_return = chosen_color_permanent_return_capabilities(effect, target_schema, mechanics)
        if color_return:
            return color_return
    from ..public_zone_moves import PUBLIC_SAME_NAME_MOVE_TARGET_FIELD
    raw_set = effect.get("set")
    if isinstance(raw_set, Mapping) and PUBLIC_SAME_NAME_MOVE_TARGET_FIELD in raw_set:
        from .same_name_zone_moves import same_name_zone_move_node_capabilities

        return same_name_zone_move_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    if OWN_GRAVEYARD_TYPE_CHOICE_FIELD in effect:
        if target_schema is not None or "cr-115-targets" in mechanics:
            return ()
        try:
            return own_graveyard_type_return_dependencies(effect)
        except (TypeError, ValueError):
            return ()
    return _public_move_payload_capabilities(effect, target_schema, mechanics)


def _public_move_payload_capabilities(effect, target_schema, mechanics) -> tuple[str, ...]:
    from .public_exile_result_model import (
        ATTACKING_EXILE_SEARCH_MECHANIC, CREATURE_EXILE_INCUBATE_MECHANIC, PUBLIC_EXILE_RESULT_MECHANIC,
        PublicExileFollowup,
    )

    from .affected_library_search_batch import EXILE_LAND_SEARCH_MECHANIC

    has_followup = "followup" in effect
    supplied_followup = {
        PUBLIC_EXILE_RESULT_MECHANIC, ATTACKING_EXILE_SEARCH_MECHANIC,
        EXILE_LAND_SEARCH_MECHANIC, CREATURE_EXILE_INCUBATE_MECHANIC,
    } & mechanics
    if len(supplied_followup) != int(has_followup):
        return ()
    expected = {"op", "source", "set"} | ({"followup"} if has_followup else set())
    if (
        set(effect) != expected
        or effect.get("op") != "move_public_zone_set"
        or effect.get("source") != "$source"
    ):
        return ()
    try:
        spec = PublicZoneMoveSetSpec.from_dict(effect["set"])
        result_caps = ()
        if has_followup:
            followup = PublicExileFollowup.from_dict(effect["followup"])
            followup.validate_move(spec)
            followup_rules = {
                2: (ATTACKING_EXILE_SEARCH_MECHANIC, _PLAYER_TARGETS[0]),
                3: (EXILE_LAND_SEARCH_MECHANIC, None),
                4: (CREATURE_EXILE_INCUBATE_MECHANIC, None),
            }
            if followup.schema_version in followup_rules:
                expected_mechanic, expected_target = followup_rules[followup.schema_version]
                target_ok = (target_schema is None if expected_target is None
                             else dict(target_schema or {}) == expected_target)
                if supplied_followup != {expected_mechanic} or not target_ok:
                    return ()
            elif supplied_followup != {PUBLIC_EXILE_RESULT_MECHANIC}:
                return ()
            result_caps = followup.capability_dependencies
    except (KeyError, TypeError, ValueError):
        return ()
    if spec.schema_version in PUBLIC_CHOSEN_GRAVEYARD_RETURN_VERSIONS:
        return ()
    from .cast_name_graveyard_returns import CAST_NAME_RETURN_VERSION, CAST_NAMES_VALUE

    if spec.schema_version == CAST_NAME_RETURN_VERSION and (
        has_followup or spec.cast_spell_names != CAST_NAMES_VALUE
    ):
        return ()
    if spec.schema_version == TARGET_PLAYER_COMMANDER_RETURN_VERSION:
        if (has_followup or not isinstance(target_schema, Mapping)
                or type(target_schema.get("count")) is not int
                or thaw_value(target_schema) != _PLAYER_TARGETS[0]
                or not {"cr-115-targets", "return-to-command-zone"} <= mechanics):
            return ()
        try:
            return (*_commander_return_dependencies(effect, spec), "target.revalidate_resolution")
        except (KeyError, TypeError, ValueError):
            return ()
    if spec.schema_version == TARGET_PLAYER_GRAVEYARD_EXILE_VERSION and (
        has_followup or dict(target_schema or {}) != _PLAYER_TARGETS[0]
        or type(target_schema.get("count")) is not int or "exile" not in mechanics
    ):
        return ()
    if spec.schema_version == PUBLIC_ARTIFACT_HASTE_RETURN_VERSION and (target_schema is not None or has_followup):
        return ()
    from ..public_zone_moves import OPPONENT_GRAVEYARD_ASSIMILATION_VERSION

    if spec.schema_version == OPPONENT_GRAVEYARD_ASSIMILATION_VERSION:
        from .opponent_graveyard_trigger_return import is_opponent_arrival_schema

        if (has_followup or spec.target_refs != "$targets" or "cr-115-targets" not in mechanics
                or "fixed-per-player-target-set" not in mechanics or not is_opponent_arrival_schema(target_schema)):
            return ()
    dependencies = (*public_zone_move_set_payload_dependencies(effect), *result_caps)
    if spec.schema_version == OPPONENT_GRAVEYARD_ASSIMILATION_VERSION:
        return dependencies
    if spec.schema_version == TARGETED_SAME_TURN_GRAVEYARD_RETURN_VERSION:
        return _targeted_same_turn_return_capabilities(spec, target_schema, mechanics, dependencies)
    targeted = spec.seat_relation is PublicZoneSeatRelation.TARGET_PLAYER
    if targeted:
        if (
            "cr-115-targets" not in mechanics
            or dict(target_schema or {}) not in _PLAYER_TARGETS
            or spec.target_seat != "$target.0"
        ):
            return ()
        return (*dependencies, "target.revalidate_resolution")
    if target_schema is not None or "cr-115-targets" in mechanics:
        return ()
    return dependencies


def fixed_private_hand_entry_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    from .hand_entry_followup import (
        HAND_ENTRY_DRAW_REPEAT_DEPENDENCIES, HAND_ENTRY_FOLLOWUP_CAPABILITY, HAND_ENTRY_SUBTYPE_LIFE_CAPABILITIES,
        VERSIONED_HAND_ENTRY_FIELDS, HandEntryDrawRepeat, HandEntrySubtypeLife, decode_hand_entry_followup,
    )
    from .attacking_card_entry import (
        ATTACKING_CARD_ENTRY_CAPABILITY, ATTACKING_HAND_RETURN_DEPENDENCIES, DelayedAttackingHandReturn,
        decode_hand_attacking_entry,
    )
    from .reanimation_followup import battlefield_entry_followup_capabilities

    mechanics = {str(value).casefold() for value in mechanic_ids}
    if (
        not {"fixed-private-hand-entry", "fixed-public-zone-move"}.issubset(
            mechanics
        )
        or len(effects) != 1
        or target_schema is not None
    ):
        return ()
    effect = effects[0]
    if (
        set(effect) != {"op", "player", "query", "tapped"} | VERSIONED_HAND_ENTRY_FIELDS.intersection(effect)
        or effect.get("op") != "put_card_from_hand"
        or effect.get("player") != "$controller"
        or type(effect.get("tapped")) is not bool
    ):
        return ()
    from ..hand_entry_queries import decode_hand_entry_queries, hand_entry_query_capabilities, uses_distinct_land_entry
    if uses_distinct_land_entry(effect["query"]) and (effect["tapped"] or VERSIONED_HAND_ENTRY_FIELDS.intersection(effect)):
        return ()
    try:
        decode_hand_entry_queries(effect["query"])
        followup = decode_hand_entry_followup(effect)
        attacking = decode_hand_attacking_entry(effect)
    except (KeyError, TypeError, ValueError):
        return ()
    base = ("zone.move.fixed_private_hand_choice", "zone.change.destination_replacement", *hand_entry_query_capabilities(effect["query"]))
    if attacking:
        return_caps = ATTACKING_HAND_RETURN_DEPENDENCIES if isinstance(followup, DelayedAttackingHandReturn) else ()
        return tuple(dict.fromkeys((*base, ATTACKING_CARD_ENTRY_CAPABILITY, *return_caps)))
    if followup is None:
        return base
    from .reanimation_followup import LandfallHandEntry, landfall_entry_dependencies
    if isinstance(followup, LandfallHandEntry):
        return tuple(dict.fromkeys((*base, *landfall_entry_dependencies())))
    if isinstance(followup, HandEntrySubtypeLife):
        return (*base, *HAND_ENTRY_SUBTYPE_LIFE_CAPABILITIES)
    if isinstance(followup, HandEntryDrawRepeat):
        return (*base, *HAND_ENTRY_DRAW_REPEAT_DEPENDENCIES)
    return tuple(dict.fromkeys((*base, HAND_ENTRY_FOLLOWUP_CAPABILITY, *battlefield_entry_followup_capabilities(followup))))


def fixed_public_tap_state_set_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if (
        not {"tap-and-untap", "fixed-public-tap-state-set"}.issubset(
            mechanics
        )
        or len(effects) != 1
    ):
        return ()
    from ..affected_permanents import COMBAT_PLAYER_LAND_TAP_FIELD, decode_combat_player_land_tap
    from .opponent_mana_tap_lands import (
        OPPONENT_MANA_TAP_LANDS_FIELD,
        decode_opponent_mana_tap_lands,
    )

    for field, decoder, exceptions, event_cap in (
        (OPPONENT_MANA_TAP_LANDS_FIELD, decode_opponent_mana_tap_lands, (TypeError, ValueError),
         "trigger.event.normalized_public_action"),
        (COMBAT_PLAYER_LAND_TAP_FIELD, decode_combat_player_land_tap, (TypeError, ValueError),
         "trigger.event.normalized_damage"),
        (DEFENDING_PLAYER_UNTAP_SET_FIELD, decode_defending_player_creature_untap, (TypeError, ValueError, KeyError),
         "trigger.event.normalized_self_attack"),
    ):
        if field in effects[0]:
            if target_schema is not None or "cr-115-targets" in mechanics:
                return ()
            try:
                group = decoder(effects[0])
            except exceptions:
                return ()
            return ("permanent.tap_state.fixed_set", event_cap, *object_query_capabilities(group.query))

    from ..affected_permanents import (
        TARGET_UNSPENT_MANA_FIELD,
        UNTARGETED_CONTROLLER_UNTAP_SNAPSHOT_FIELD,
        decode_target_unspent_mana_tap,
        decode_untargeted_controller_untap_snapshot,
        target_unspent_mana_target_schema,
    )

    if UNTARGETED_CONTROLLER_UNTAP_SNAPSHOT_FIELD in effects[0]:
        if target_schema is not None or "cr-115-targets" in mechanics:
            return ()
        try:
            spec = decode_untargeted_controller_untap_snapshot(effects[0])
        except (TypeError, AffectedPermanentSetError):
            return ()
        return (
            "permanent.tap_state.fixed_set",
            "untap.step.prohibit_next_controller",
            *object_query_capabilities(spec.query),
        )
    if TARGET_OPPONENT_NONLAND_UNTAP_SNAPSHOT_FIELD in effects[0]:
        from .tap_state_capability_shapes import opponent_nonland_tap_capabilities
        return opponent_nonland_tap_capabilities(effects[0], target_schema, mechanics)
    for field, schema_fn, decoder, extra_caps in (
        (TARGET_PLAYER_CREATURE_UNTAP_SNAPSHOT_FIELD, target_player_creature_snapshot_target_schema,
         decode_target_player_creature_untap_snapshot, ("untap.step.prohibit_next_controller",)),
        (TARGET_UNSPENT_MANA_FIELD, target_unspent_mana_target_schema,
         decode_target_unspent_mana_tap, ()),
    ):
        if field in effects[0]:
            if ("cr-115-targets" not in mechanics or type((target_schema or {}).get("count")) is not int
                    or target_schema != schema_fn()):
                return ()
            try:
                spec = decoder(effects[0])
            except (TypeError, AffectedPermanentSetError):
                return ()
            return ("permanent.tap_state.fixed_set", "target.revalidate_resolution",
                    *extra_caps, *object_query_capabilities(spec.query))

    from ..source_tap_effect import SOURCE_TAP_UNTAP_CAPABILITY, split_source_tap_untap_restraint
    try:
        effect, restraint = split_source_tap_untap_restraint(effects[0])
    except ValueError:
        return ()
    if (
        set(effect) != {"op", "source", "set", "tapped"}
        or effect.get("op") != "set_public_tap_state"
        or effect.get("source") != "$source"
        or type(effect.get("tapped")) is not bool
    ):
        return ()
    try:
        spec = AffectedPermanentSetSpec.from_dict(effect["set"])
    except (KeyError, TypeError, AffectedPermanentSetError):
        return ()
    dependencies = (
        "permanent.tap_state.fixed_set",
        *object_query_capabilities(spec.query),
        *((SOURCE_TAP_UNTAP_CAPABILITY,) if restraint else ()),
    )
    targeted = (
        spec.controller_relation is PermanentControllerRelation.TARGET_PLAYER
    )
    if targeted:
        if (
            "cr-115-targets" not in mechanics
            or dict(target_schema or {}) not in _PLAYER_TARGETS
            or spec.target_controller != "$target.0"
        ):
            return ()
        return (
            *dependencies,
            "target.revalidate_resolution",
        )
    if target_schema is not None or "cr-115-targets" in mechanics:
        return ()
    return dependencies


__all__ = [
    "fixed_owner_zone_move_covered_mechanics",
    "fixed_owner_zone_move_node_capabilities",
    "fixed_public_zone_move_set_node_capabilities",
    "fixed_private_hand_entry_node_capabilities",
    "fixed_public_tap_state_set_node_capabilities",
    "public_graveyard_card_exile_node_capabilities",
]

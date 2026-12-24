"""Grant a paid cast only for the selected owned graveyard incarnation and turn."""

from collections.abc import Mapping

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from .cast_grant_riders import CastGrantRiderBinding
from .owner_library_position_shapes import has_exact_tap_price
from .rdup_6_common import grant_targeted_graveyard_cast_permission


LOYALTY_GRAVEYARD_CAST_CAPABILITY = "casting.permission.targeted_graveyard_loyalty"
LOYALTY_GRAVEYARD_CAST_MECHANIC = "targeted-graveyard-loyalty-cast-permission"
LOYALTY_GRAVEYARD_CAST_FIELD = "loyalty_graveyard_cast"
_CAST_MARKER = "loyalty_graveyard_cast_source"


def loyalty_graveyard_cast_effect():
    return {"op":"grant_cast_permission", "card":"$target.0", "player":"$controller",
            "zone":"graveyard", "types_any":["instant","sorcery"], LOYALTY_GRAVEYARD_CAST_FIELD:1}


def loyalty_graveyard_targets():
    from .graveyard_card_targets import targeted_graveyard_cast_schema

    return targeted_graveyard_cast_schema("you")


def has_closed_loyalty_minus_three(cost):
    if not isinstance(cost, Mapping) or cost.get("tap_source") is not False:
        return False
    text = cost.get("text")
    if type(text) is not str or text.replace("−","-") != "-3":
        return False
    return type(cost.get("loyalty_delta")) is int and cost["loyalty_delta"] == -3 and has_exact_tap_price(
        {**cost,"loyalty_delta":None,"tap_source":True,"text":"{T}"},
    )


def loyalty_graveyard_cast_dependencies(effects, target_schema, active_zone, cost_schema):
    if (thaw_value(effects) != [loyalty_graveyard_cast_effect()] or type(effects[0][LOYALTY_GRAVEYARD_CAST_FIELD]) is not int
            or thaw_value(target_schema) != loyalty_graveyard_targets()
            or active_zone != "battlefield" or not has_closed_loyalty_minus_three(cost_schema)):
        return ()
    return (LOYALTY_GRAVEYARD_CAST_CAPABILITY, "target.revalidate_resolution",
            "casting.permission.source_graveyard_exile", "zone.impulse_access.fixed")


def loyalty_graveyard_cast_runtime_dependencies(program):
    from .source_sac_graveyard_cast import FIELD as SOURCE_SAC_FIELD
    if any(SOURCE_SAC_FIELD in effect for effect in program.effects):return ()
    if (LOYALTY_GRAVEYARD_CAST_CAPABILITY not in program.capability_dependencies
            and not any(LOYALTY_GRAVEYARD_CAST_FIELD in effect for effect in program.effects)):
        return ()
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    from ..compiler.activated_costs import activated_ability_cost

    required = loyalty_graveyard_cast_dependencies(
        program.effects, program.target_schema, program.active_zone, program.cost_schema,
    )
    if (not required or program.event != "activate" or program.event_condition is not None
            or program.provenance.get("granted_only") or len(program.handlers) != 1):
        raise ValueError("A graveyard cast permission needs its complete original loyalty activation.")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key != program.key or thaw_value(ability.target_schema) != loyalty_graveyard_targets()
            or not has_closed_loyalty_minus_three(activated_ability_cost(ability))):
        raise ValueError("The announced graveyard permission changed its loyalty price or target.")
    return required


def grant_loyalty_graveyard_cast_permission(host, effect, *, actor, reason):
    from .source_sac_graveyard_cast import FIELD as SOURCE_SAC_FIELD,grant as grant_source_sac
    if SOURCE_SAC_FIELD in effect:return grant_source_sac(host,effect,actor=actor,reason=reason)
    return grant_targeted_graveyard_cast_permission(
        host,
        effect,
        actor=actor,
        reason=reason,
        annotation_field=LOYALTY_GRAVEYARD_CAST_FIELD,
        allowed_kinds={"activated_ability"},
        expected_effect=loyalty_graveyard_cast_effect(),
        runtime_deps_fn=loyalty_graveyard_cast_runtime_dependencies,
        target_error="The graveyard cast permission requires its revalidated original target.",
        authority_error="The graveyard cast permission needs its exact original loyalty authority.",
        card_error="The graveyard cast permission requires its current physical card.",
        require_int_field=LOYALTY_GRAVEYARD_CAST_FIELD,
    )


def current_loyalty_graveyard_cast_permission(state, seat, card):
    raw = card.annotations.get(LOYALTY_GRAVEYARD_CAST_FIELD)
    if (card.zone != "graveyard" or card.owner != seat or card.face_down or not card.is_card_object
            or seat not in state.players or not state.players[seat].in_game
            or not isinstance(raw,Mapping) or set(raw) != {"schema_version","player","identity","turn_sequence","source"}
            or type(raw["schema_version"]) is not int or raw["schema_version"] != 1 or raw["player"] != seat
            or raw["identity"] != card.logical_object_id or type(raw["turn_sequence"]) is not int
            or raw["turn_sequence"] != state.turn_sequence or type(raw["source"]) is not str or not raw["source"]):
        return None
    return {"player":seat,"zone":"graveyard","without_mana_cost":False,"allow_land":False,
            "allow_spell":True,"turn_sequence":state.turn_sequence,"source":raw["source"],
            _CAST_MARKER:raw["source"]}


def mark_loyalty_graveyard_cast_options(options, temporary_permission, *, excluded):
    if excluded or temporary_permission is None or _CAST_MARKER not in temporary_permission:
        return options
    return [
        {**option,_CAST_MARKER:temporary_permission[_CAST_MARKER]}
        if not any(term in str(option.get("id") or "") for term in ("flashback","escape","disturb","aftermath","jump-start","retrace"))
        else option for option in options
    ]


def commit_loyalty_graveyard_cast_use(selected, card, proposal):
    from .turn_cast_grant_model import TURN_CAST_GRANT_FIELD
    from ..zone_object_state import mark_cast_grant_rider

    marker = selected.get(_CAST_MARKER)
    if marker is None or TURN_CAST_GRANT_FIELD in selected:
        return
    if type(marker) is not str or not marker or proposal.origin != "graveyard" or card.zone != "stack" or card.owner != proposal.seat:
        raise GameRuleError("A graveyard cast lost its original loyalty permission.")
    mark_cast_grant_rider(card, CastGrantRiderBinding("graveyard_exile", card.logical_object_id, proposal.seat, marker))

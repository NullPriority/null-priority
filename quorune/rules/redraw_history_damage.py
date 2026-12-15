"""Read draw history after a complete hand redraw and seal one simultaneous damage batch."""

from collections.abc import Mapping

from ..announced_damage import AllocatedDamageRecipient
from ..continuous_effect_state import matching_battlefield_objects
from ..fixed_damage_set import snapshot_fixed_damage_set
from ..fixed_damage_set_model import FixedDamageSetSpec, PlayerDamageGroup, PlayerDamageRelation
from ..hand_library_redraw_model import HandLibraryPlacement, HandLibraryRedrawSpec, HandLibraryScope, HandLibrarySelection
from ..native_rules import native
from ..object_predicate import ObjectQuerySpec
from ..per_player_query_damage_model import BoundPerPlayerQueryDamage
from ..replacement.immutable import FrozenMap
from ..turn_history import drawn_hand_incarnations_this_turn
from .effect_shape_walkers import nested_effects


CAPABILITY = "damage.batch.post_redraw_opponent_draw_history"
KIND = "post_redraw_each_opponent_draw_history_damage"
TEMPLATE = "hand-redraw-metalcraft-draw-history-damage-v1"
_AMOUNT = FrozenMap({"kind": KIND, "schema_version": 1})
_SPEC = FixedDamageSetSpec((PlayerDamageGroup(PlayerDamageRelation.OPPONENTS),))


def redraw_damage_effects():
    return (
        HandLibraryRedrawSpec(HandLibraryPlacement.SHUFFLE, HandLibrarySelection.ALL,
                              HandLibraryScope.ALL_PLAYERS, 0).effect(),
        {"op": "damage_fixed_set", "source": "$source", "amount": dict(_AMOUNT), **_SPEC.to_dict()},
    )


def uses_redraw_damage(effect):
    amount = effect.get("amount")
    return isinstance(amount, Mapping) and amount.get("kind") == KIND


def redraw_damage_node_dependencies(effects, target_schema, mechanics, cost_schema=None):
    from .damage_capability_shapes import fixed_damage_node_capabilities
    from .hand_library_redraw import hand_library_redraw_node_capabilities

    if (target_schema is not None or cost_schema is not None or len(effects) != 2
            or tuple(map(FrozenMap, effects)) != tuple(map(FrozenMap, redraw_damage_effects()))
            or type(effects[1]["amount"].get("schema_version")) is not int):
        return ()
    redraw = hand_library_redraw_node_capabilities(
        effects=effects[:1], target_schema=None, mechanic_ids=mechanics,
    )
    damage = fixed_damage_node_capabilities(
        effects=({**effects[1], "amount": 1},), target_schema=None,
        mechanic_ids={"cr-120-damage", "fixed-simultaneous-damage"},
    )
    if not redraw or not damage:
        return ()
    return tuple(sorted({
        CAPABILITY, "condition.history.fixed_public_query", "damage.batch.per_player_public_quantity",
        "quantity_expression.public_query_effect_amount", *redraw, *damage,
    }))


def redraw_damage_program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not any(uses_redraw_damage(effect) for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = redraw_damage_node_dependencies(
        program.effects, program.target_schema, program.coverage, program.cost_schema,
    )
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.event_condition is not None or program.handlers):
        raise ValueError("Post-redraw damage requires the original complete untargeted spell")
    return required


def resolve_redraw_damage_amount(host, value, item):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    required = redraw_damage_program_dependencies(program) if program is not None else ()
    if (not required or not host.semantic_program_is_current_trusted(program)
            or not set(required) <= set(program.capability_dependencies)
            or item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True
            or item.targets or item.controller not in host.active_seats
            or type(value.get("schema_version")) is not int or FrozenMap(value) != _AMOUNT):
        raise ValueError("Post-redraw damage lost its original authorized resolving spell")
    artifacts = matching_battlefield_objects(host, ObjectQuerySpec(
        zones=("battlefield",), controller=item.controller, types_all=("artifact",),
    ))
    snapshot = snapshot_fixed_damage_set(host, actor=item.controller, spec=_SPEC)

    def committed_draw_count(seat):
        draws = drawn_hand_incarnations_this_turn(
            host.state.turn_history, turn_sequence=host.state.turn_sequence, player=seat,
        )
        return None if draws is None else len(draws)

    shares = native.native_metalcraft_redraw_damage_shares(
        len(artifacts), [recipient.ref for recipient in snapshot.recipients], committed_draw_count,
    )
    results = tuple(AllocatedDamageRecipient(seat, None, amount) for seat, amount in shares)
    return BoundPerPlayerQueryDamage(item.controller, PlayerDamageRelation.OPPONENTS, results).to_dict()

"""One draw when the original linked return produces a matching new incarnation."""

from collections.abc import Mapping

from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..linked_exile_return_model import (
    ExiledObjectIdentity, LINKED_EXILE_RETURN_CAPABILITY, LINKED_EXILE_RETURN_MECHANIC,
    LINKED_EXILE_RETURN_OPERATION, LinkedExileReturnSpec,
)
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects


TEMPLATE = "linked-return-matching-creature-subtype-draw-v1"
CAPABILITY = "zone.linked_exile_return.post_return_creature_subtype_draw"
FIELD = "post_return_creature_subtype_draw"
BINDING = "blink:post-return-animalfolk-draw"
MECHANICS = (LINKED_EXILE_RETURN_MECHANIC, "cr-115-targets", "cr-121-drawing-a-card")
SUBTYPES = {"bird", "frog", "otter", "rat"}
_DEPENDENCIES = (CAPABILITY, LINKED_EXILE_RETURN_CAPABILITY, "target.revalidate_resolution", "zone.draw.library_to_hand")


def linked_subtype_draw_target():
    from ..compiler.direct_target import DirectPermanentTargetSpec

    return DirectPermanentTargetSpec(types_any=("creature",), controller_relation="you").to_target_schema()


def linked_subtype_draw_effects():
    spec = LinkedExileReturnSpec().to_dict()
    common = {"op": LINKED_EXILE_RETURN_OPERATION, "binding_id": BINDING, "spec": spec}
    return (
        {**common, "phase": "exile", "cards": "$targets"},
        {**common, "phase": "return"},
        {"op": "draw", "player": "$controller", "count": 1, "private": True, FIELD: BINDING},
    )


def uses_linked_subtype_draw(effect):
    return isinstance(effect, Mapping) and (effect.get("binding_id") == BINDING or FIELD in effect)


def linked_subtype_draw_node_capabilities(effects, target_schema, mechanics):
    if (thaw_value(effects) != list(linked_subtype_draw_effects())
            or thaw_value(target_schema) != linked_subtype_draw_target()
            or not set(MECHANICS) <= set(mechanics)
            or type(effects[2].get("count")) is not int or effects[2].get("private") is not True):
        return ()
    return _DEPENDENCIES


def linked_subtype_draw_runtime_dependencies(program):
    if not any(uses_linked_subtype_draw(effect) for effect in nested_effects(program.effects)):
        return ()
    required = linked_subtype_draw_node_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or program.event_condition is not None or program.cost_schema is not None or program.handlers):
        raise ValueError("The subtype draw requires the complete original single-target linked return")
    return required


def require_linked_subtype_draw_source(host, item, *, actor):
    program = host.semantics.get(item.semantic_key)
    if (item.kind not in {"spell", "spell_copy"} or item.controller != actor or len(item.targets) != 1
            or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not linked_subtype_draw_runtime_dependencies(program)):
        raise GameRuleError("The subtype draw lost its original resolving creature target")


def record_linked_subtype_draw_arrivals(host, binding, returned_refs):
    exiled = tuple(ExiledObjectIdentity.from_dict(row) for row in binding["objects"])
    returned_slots = set(returned_refs)
    arrivals = [
        ContinuousObjectIdentity(card.object_id, card.logical_object_id).to_dict()
        for original in exiled if (card := host.state.cards.get(original.object_id)) is not None
        and card.ref in returned_slots and card.zone == "battlefield"
        and card.logical_object_id != original.logical_object_id
    ]
    if len(arrivals) != len(returned_refs):
        raise GameRuleError("The subtype draw lost one of its linked returned objects")
    binding["returned"] = arrivals


def bind_linked_subtype_draw(host, item, effect):
    require_linked_subtype_draw_source(host, item, actor=item.controller)
    if FrozenMap(effect) != FrozenMap(linked_subtype_draw_effects()[2]):
        raise GameRuleError("The subtype draw changed its original result")
    binding = item.context.get("linked_exile_returns", {}).get(BINDING)
    if (not isinstance(binding, Mapping) or set(binding) != {"spec", "objects", "completed", "returned"}
            or binding["completed"] is not True or binding["spec"] != LinkedExileReturnSpec().to_dict()):
        raise GameRuleError("The subtype draw requires its completed linked return")
    exiles = {row.object_id: row for row in (ExiledObjectIdentity.from_dict(value) for value in binding["objects"])}
    qualified = False
    for value in binding["returned"]:
        arrival = ContinuousObjectIdentity.from_dict(value)
        original = exiles.get(arrival.object_id)
        if original is None or original.logical_object_id == arrival.logical_object_id:
            raise GameRuleError("The subtype draw cannot use a different return's object")
        card = host.state.cards.get(arrival.object_id)
        if (card is not None and card.zone == "battlefield" and not card.phased_out
                and card.logical_object_id == arrival.logical_object_id):
            _, subtypes, _ = host._effective_type_parts(card)
            qualified |= bool(SUBTYPES.intersection(subtypes))
    if qualified:
        return {"op": "draw", "player": item.controller, "count": 1, "private": True}
    return None

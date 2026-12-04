"""Revalidate the captured public group before its ordinary stat effect."""

from ..continuous_effect_state import matching_battlefield_objects, resolution_effect_source
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..rules.creature_stat_counter_set import (
    affected_others, make_stat_counter_set_followups, other_creature_stat_counter_runtime_dependencies,
)


def revalidate_other_creature_stat_members(host, effect, *, actor):
    runtime = resolution_effect_source(host, effect)
    item = next((entry for entry in host.state.stack if entry.ref == runtime.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.controller != actor or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not other_creature_stat_counter_runtime_dependencies(program)):
        raise ValueError("The creature set needs its original resolving chapter")
    query = ObjectQuerySpec(zones=("battlefield",), controller=actor, types_all=("creature",))
    affected = affected_others(matching_battlefield_objects(host, query), item.context.get("source_logical_object_id"))
    members = tuple((card.ref, card.logical_object_id) for card in affected)
    expected, _ = make_stat_counter_set_followups(program.effects[0], members, runtime.stack_ref)
    actual = FrozenMap({key: value for key, value in effect.items() if key != "_runtime_source"})
    if actual != expected or type(effect.get("power")) is not int or type(effect.get("toughness")) is not int:
        raise ValueError("The retained other-creature set changed before its stat modification")
    return affected

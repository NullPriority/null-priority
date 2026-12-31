"""Closed authority for an entry payment's opponent-targeting reflexive child."""

from ..replacement.immutable import thaw_value
from ..util import stable_json
CAPABILITY = 'trigger.reflexive.entry_opponent_destroy'

from ..native_rules import native
native_entry_opponents_destroy_child_matches = native.native_entry_opponents_destroy_child_matches
native_entry_opponents_destroy_parent_matches = native.native_entry_opponents_destroy_parent_matches


def entry_opponents_destroy_child_capabilities(child):
    from ..compiler.entry_opponents_destroy_reflexive import BODY
    from ..compiler.per_player_target_sets import per_player_target_set_template
    from .per_player_target_sets import per_player_target_node_capabilities

    expected = per_player_target_set_template(BODY)
    if expected is None:
        return ()
    _, effects, schema, mechanics = expected
    actual = stable_json({"effects": [thaw_value(effect) for effect in child.effects],
                          "target_schema": thaw_value(child.target_schema), "mechanic_ids": child.mechanic_ids})
    canonical = stable_json({"effects": effects, "target_schema": schema, "mechanic_ids": mechanics})
    if not native_entry_opponents_destroy_child_matches(child.schema_version, actual, canonical):
        return ()
    owned = per_player_target_node_capabilities(
        effects=tuple(thaw_value(effect) for effect in child.effects),
        target_schema=thaw_value(child.target_schema), mechanic_ids=child.mechanic_ids,
    )
    return (*owned, CAPABILITY) if owned else ()


def validate_entry_opponents_destroy_parent(program, payment, child):
    owned = entry_opponents_destroy_child_capabilities(child)
    if not owned:
        if CAPABILITY in getattr(program, 'capability_dependencies', ()):
            raise ValueError('Entry opponent destruction lost its original bounded child')
        return
    requirements = payment.requirements or {}
    generic = requirements.get("GENERIC", 0)
    other_mana = sum(value for key, value in requirements.items() if key != "GENERIC")
    if not native_entry_opponents_destroy_parent_matches(
        program.event, program.active_zone, program.ability_id, program.event_condition is not None,
        bool(program.handlers), program.cost_schema is not None, payment.kind, generic, other_mana,
    ):
        raise ValueError("Opponent destruction requires its original self-entry and exact two-mana payment")
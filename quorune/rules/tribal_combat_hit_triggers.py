"""Individual combat hits by this incarnation or a controlled subtype peer."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..fixed_token_production import fixed_creature_token_characteristics, fixed_ordinary_token_name
from ..replacement.immutable import thaw_value
from ..util import stable_json
from .condition_schema_common import combat_player_damage_condition


CAPABILITY = "trigger.event.tribal_self_or_other_combat_hit"
TEMPLATE = "combat-player-hit-self-or-other-subtype-flying-token-v1"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_damage", "trigger.placement.apnap",
    "trigger.effect.fixed_event", "token.creation.fixed_definition", "combat.block.flying",
)


def combat_hit_condition():
    """Match the final damage event, never the dealer's characteristics at resolution."""
    identity = "$source.logical_object_id"
    subject = {"any": [
        {"all": [
            {"field": "source_logical_object_id", "op": "eq", "value": identity},
            {"field": "source", "op": "eq", "value": "$source.ref"},
        ]},
        {"all": [
            {"field": "source_logical_object_id", "op": "ne", "value": identity},
            {"field": "source", "op": "ne", "value": "$source.ref"},
            {"field": "source_controller", "op": "eq", "value": "$source.controller"},
            {"field": "source_subtypes", "op": "contains_any", "value": ["tyranid"]},
        ]},
    ]}
    return combat_player_damage_condition({"all": [
        {"field": "amount", "op": "gt", "value": 0}, subject,
    ]})


def fixed_result():
    """The only supported output has a literal fixed definition and no choices."""
    subtypes = "Tyranid Gargoyle"
    definition = fixed_creature_token_characteristics(("Creature",), subtypes, ["U"], "1", "1")
    return {
        "op": "create_token", "controller": "$controller", "quantity": 1,
        "name": fixed_ordinary_token_name(subtypes),
        "characteristics": {**definition, "keywords": ["Flying"]},
    }


def matches_occurrence(program):
    """Require the original singular subscription and its complete occurrence predicate."""
    return (
        (program.event, program.active_zone) == ("damage.dealt", "battlefield")
        and CURRENT_ABILITY_FRAGMENT_COVERAGE in program.coverage
        and "one_or_more_event_batch" not in program.coverage
        and program.trigger_limit is None and program.target_schema is None
        and program.cost_schema is None and not program.handlers
        and stable_json(thaw_value(program.event_condition)) == stable_json(combat_hit_condition())
    )


def runtime_dependencies(program):
    """Verify the concrete result even when the claimed supplier has been removed."""
    template = program.provenance.get("template_id")
    if template != TEMPLATE and CAPABILITY not in program.capability_dependencies:
        if program.event != "damage.dealt" or program.event_condition != combat_hit_condition():
            return ()
    if (template != TEMPLATE or not matches_occurrence(program)
            or stable_json(thaw_value(program.effects)) != stable_json([fixed_result()])):
        raise ValueError("Per-hit token creation requires the exact damage predicate and fixed result")
    return DEPENDENCIES

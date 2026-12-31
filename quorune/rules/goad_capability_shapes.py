from __future__ import annotations

from ..goad_instruction import validate_fixed_goad, GOAD_CAPABILITY, GOAD_MECHANIC, GOAD_BLOCK_PROHIBITION_VERSION
from ..next_turn_effect import NEXT_TURN_EFFECT_CAPABILITY
from ..compiler.direct_target import DirectPermanentTargetSpec
from .permanent_predicate_capability_shapes import direct_permanent_target_schema_is_closed,direct_target_predicate_capabilities
from .rdup_5_common import is_closed_node_capabilities_program


def fixed_goad_node_capabilities(*,effects,target_schema,mechanic_ids,**kwargs):
    del kwargs
    if not {GOAD_MECHANIC,'goad','bound-effect-program'} & set(mechanic_ids) or len(effects)!=1:return ()
    effect=effects[0]
    legacy=set(effect)=={'op','card'} and effect.get('op')=='goad'
    try:query=None if legacy else validate_fixed_goad(effect)
    except (ValueError,TypeError):return ()
    if effect.get("schema_version") == GOAD_BLOCK_PROHIBITION_VERSION:
        if (target_schema is not None or query.excluded_controllers != ("$controller",)
                or not {"cr-611-continuous-effects", "cr-509-declare-blockers-step"} <= set(mechanic_ids)):
            return ()
        return (
            GOAD_CAPABILITY, "combat.declaration.typed_components",
            "continuous.resolution.declaration_rules_until_end_of_turn", NEXT_TURN_EFFECT_CAPABILITY,
        )
    if query is not None:
        if query.controller=='$target.0':
            if target_schema!={'zones':['player'],'categories':['player'],'player_relation':'any','count':1}:return ()
            return (GOAD_CAPABILITY,'target.revalidate_resolution')
        if target_schema is not None:return ()
        if query.controller not in {None,'$controller'} or query.excluded_controllers not in {(),('$controller',)} or query.exclude_ref not in {None,'$source'}:return ()
        return (GOAD_CAPABILITY,)
    if effect['card']!='$target.0' or not direct_permanent_target_schema_is_closed(target_schema):return ()
    target=DirectPermanentTargetSpec.from_target_schema(target_schema)
    if 'creature' not in target.types_all and target.types_any!=('creature',):return ()
    return tuple(sorted({GOAD_CAPABILITY,'target.revalidate_resolution',*direct_target_predicate_capabilities(target_schema)}))


def is_closed_fixed_goad_program(program):
    return is_closed_node_capabilities_program(fixed_goad_node_capabilities, program)


OPPOSING_GOAD_BLOCK = "opposing_controller_goad_block"


def goad_block_target(effects, schema, relation):
    """Both ordered effects refer to the same, single mandatory creature."""
    return (
        schema == {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
                   "controller_relation": relation, "count": 1}
        and type(schema["count"]) is int
        and tuple(effects) == (
            {"op": "goad", "card": "$target.0"},
            {"op": "grant_declaration_restriction_until_end_of_turn", "card": "$target.0",
             "restriction": "cant_block"},
        )
    )


def opposing_goad_block_dependencies(program):
    from ..targets import OPPOSING_CONTROLLER_RELATION

    marked = OPPOSING_GOAD_BLOCK in program.coverage
    if not marked and not (
            (program.target_schema or {}).get("controller_relation") == OPPOSING_CONTROLLER_RELATION
            and any(effect.get("op") == "goad" for effect in program.effects)):
        return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    if (not marked or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or program.event_condition != {"field": "controller", "op": "eq", "value": "$source.controller"}
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or program.provenance.get("granted_only")
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch",
                    "closed-effect-program", "bound-effect-program"} <= set(program.coverage)
            or not goad_block_target(program.effects, program.target_schema, OPPOSING_CONTROLLER_RELATION)):
        raise ValueError("The attack must goad and prevent blocking by one opposing creature")
    return (GOAD_CAPABILITY, "target.revalidate_resolution", "trigger.event.normalized_public_action",
            "trigger.effect.fixed_event", "trigger.placement.apnap")


GOADED_DAMAGE_TEMPLATE = "goaded-combat-damage-per-opponent-treasure-v1"
GOADED_DAMAGE_CAPABILITY = "trigger.combat_damage_opponent.one_or_more_goaded_create_treasure"
GOADED_DAMAGE_DEPENDENCIES = (
    GOADED_DAMAGE_CAPABILITY, GOAD_CAPABILITY, "trigger.event.normalized_damage",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
    "token.creation.fixed_definition", "mana.activated.fixed_output",
)


def goaded_damage_condition():
    return {"all": [
        {"field": "combat", "op": "eq", "value": True},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "goaded_creature_hit_opponent", "op": "eq", "value": True},
    ]}


def goaded_damage_treasure_dependencies(program):
    """Require the occurrence predicate and per-recipient grouping together."""
    opposing = opposing_goad_block_dependencies(program)
    template = program.provenance.get("template_id")
    if template != GOADED_DAMAGE_TEMPLATE and GOADED_DAMAGE_CAPABILITY not in program.capability_dependencies:
        from ..trigger_conditions import condition_mentions_field

        if not (condition_mentions_field(program.event_condition, "goaded_creature_hit_opponent")
                and any(effect.get("op") == "create_token" for effect in program.effects)):
            return opposing
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..compiler.token_templates import fixed_token_creation_effect_template
    from ..replacement.immutable import immutable_fingerprint

    token = fixed_token_creation_effect_template("Create a Treasure token.")
    if (template != GOADED_DAMAGE_TEMPLATE or token is None
            or (program.event, program.active_zone) != ("damage.dealt", "battlefield")
            or program.trigger_limit is not None or program.target_schema is not None
            or program.cost_schema is not None or program.handlers
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch"} <= set(program.coverage)
            or not set(GOADED_DAMAGE_DEPENDENCIES) <= set(program.capability_dependencies)
            or immutable_fingerprint(program.event_condition) != immutable_fingerprint(goaded_damage_condition())
            or immutable_fingerprint(program.effects) != immutable_fingerprint((token.effect,))):
        raise ValueError("Goaded damage requires exactly one Treasure per damaged opponent per event")
    return GOADED_DAMAGE_DEPENDENCIES

from __future__ import annotations

"""Strict capability shape for Fight and fixed creature-power damage."""

from collections.abc import Iterable, Mapping, Sequence
from importlib import import_module
from typing import Any
from .spell_closure_common import is_unconditional_direct_spell_program

from ..creature_power_damage_model import (
    CREATURE_POWER_DAMAGE_CAPABILITY,
    CREATURE_POWER_DAMAGE_LKI_CONTEXT,
    CREATURE_POWER_DAMAGE_MECHANIC,
    CREATURE_POWER_DAMAGE_OPERATION,
    CREATURE_POWER_DAMAGE_MULTIPLE_CAPABILITY,
    CREATURE_SELF_DAMAGE_SET_DEPENDENCIES, CREATURE_CONTROLLER_DAMAGE_SET_DEPENDENCIES,
    CREATURE_CONTROLLER_DAMAGE_SET_CAPABILITY, is_creature_controller_damage_set,
    validate_creature_controller_damage_set,
    is_creature_self_damage_set,
    validate_creature_self_damage_set,
    OCCURRENCE_POWER_DAMAGE_LKI,
    OCCURRENCE_POWER_DAMAGE_SOURCE,
    OCCURRENCE_POWER_DAMAGE_VERSION,
    creature_power_damage_multiplier,
    occurrence_power_damage_in,
    TARGET_POWER_DAMAGE_COHORT_DEPENDENCIES,
    target_power_damage_cohort_schema, uses_target_power_damage_cohort, validate_target_power_damage_cohort,
)
from ..replacement.immutable import thaw_value
from ..creature_subtypes import canonical_creature_subtype
from .fixed_stat_multipliers import (
    STAT_MULTIPLIER_MECHANIC, fixed_stat_multiplier_runtime_dependencies, is_fixed_stat_multiplier,
)


_FIXED_POWER_DAMAGE_DEPENDENCIES = (
    CREATURE_POWER_DAMAGE_CAPABILITY,
    "damage.amount.positive",
    "damage.result.multitype_permanent",
    "target.revalidate_resolution",
)

ENTRY_FIGHT_DRAW = "entry-optional-fight-watched-death-draw-v1"
ENTRY_FIGHT_DRAW_CAPABILITY = "trigger.etb.optional_fight_delayed_die_draw"


def entry_fight_draw_node_capabilities(effects, target_schema, mechanics):
    """The delayed result belongs only to this complete entry and optional fight."""
    if ENTRY_FIGHT_DRAW not in mechanics or len(effects) != 1 or not isinstance(target_schema, Mapping):
        return ()
    from ..compiler.creature_power_damage_templates import entry_fight_draw_template
    from ..replacement.immutable import FrozenMap, thaw_value

    body = entry_fight_draw_template()
    schema = thaw_value(FrozenMap(target_schema))
    if (schema != body.target_schema or schema.get("globally_distinct") is not True
            or any(type(group["count"]) is not int for group in schema["groups"])
            or schema["groups"][0]["source_exclusion"] is not True
            or (offered := thaw_value(FrozenMap(effects[0]))) != body.effects[0]):
        return ()
    # Mapping equality accepts 1 for True. Type-check the submitted fight itself.
    required = fixed_creature_power_damage_node_capabilities(
        effects=offered["effects"], target_schema=schema, mechanic_ids=body.mechanics,
    )
    if not required:
        return ()
    return (ENTRY_FIGHT_DRAW_CAPABILITY, "effect.choice.optional_fixed", "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change", "trigger.placement.apnap",
            "zone.draw.library_to_hand", *required)


def entry_fight_draw_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    template = (getattr(program, "provenance", None) or {}).get("template_id")
    if (template != ENTRY_FIGHT_DRAW and ENTRY_FIGHT_DRAW not in program.coverage
            and ENTRY_FIGHT_DRAW_CAPABILITY not in program.capability_dependencies):
        return ()
    required = entry_fight_draw_node_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or template != ENTRY_FIGHT_DRAW or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.event_condition is not None or program.handlers or program.trigger_limit is not None
            or program.cost_schema is not None):
        raise ValueError("The death draw requires a complete optional self-entry fight with both original roles")
    return required


OPPONENT_CAST_POWER_DAMAGE_TEMPLATE = "opponent-noncreature-cast-source-power-damage-v1"


def opponent_noncreature_cast_condition():
    from ..compiler.spell_cast_predicates import (
        FixedSpellCastController, FixedSpellCastQuality, FixedSpellCastSubject,
    )

    return FixedSpellCastSubject(
        controller=FixedSpellCastController.OPPONENT,
        quality=FixedSpellCastQuality.NONCREATURE,
    ).event_condition


def opponent_cast_power_damage_effect():
    return {
        "op": CREATURE_POWER_DAMAGE_OPERATION,
        "kind": "bite",
        "source": "$source",
        "target": "$context.player",
        "target_must_be_creature": False,
        "source_lki": "$context." + CREATURE_POWER_DAMAGE_LKI_CONTEXT,
    }


def opponent_cast_power_damage_node_capabilities(effects, target_schema, mechanics):
    from ..compiler.event_player_results import (
        EVENT_PLAYER_DAMAGE_CAPABILITY, EVENT_PLAYER_DAMAGE_MECHANIC,
        EVENT_PLAYER_RESULT_CAPABILITY, EVENT_PLAYER_RESULT_MECHANIC,
    )

    required_mechanics = {
        CREATURE_POWER_DAMAGE_MECHANIC, EVENT_PLAYER_DAMAGE_MECHANIC, EVENT_PLAYER_RESULT_MECHANIC,
    }
    if (target_schema is not None or not required_mechanics <= set(mechanics)
            or tuple(effects) != (opponent_cast_power_damage_effect(),)):
        return ()
    return (
        CREATURE_POWER_DAMAGE_CAPABILITY, EVENT_PLAYER_DAMAGE_CAPABILITY, EVENT_PLAYER_RESULT_CAPABILITY,
        "damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki",
        "trigger.effect.fixed_event", "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
    )


_ATTACHED_CREATURE = {
    "kind": "source_attachment",
    "relation": "enchanted_object",
    "required_card_type": "creature",
    "schema_version": 1,
}


def _creature_group(group: object, *, group_id: str, allow_subtype_only: bool = False) -> bool:
    from ..targets import OPPOSING_CONTROLLER_RELATION

    if not isinstance(group, Mapping):
        return False
    value = dict(group)
    if value.pop("id", None) != group_id:
        return False
    if value.pop("zones", None) != ["battlefield"]:
        return False
    if value.pop("categories", None) != ["permanent"]:
        return False
    types = value.pop("types_any", None)
    if value.get("subtypes_any") in (["wolf", "werewolf"], ("wolf", "werewolf")):
        return (
            group_id == "fighter" and types is None
            and set(value) == {"controller_relation", "count", "source_exclusion", "subtypes_any"}
            and value["controller_relation"] == "you" and type(value["count"]) is int and value["count"] == 1
            and value["source_exclusion"] is True
        )
    if types != ["creature"] and (types is not None or not allow_subtype_only):
        return False
    relation = value.pop("controller_relation", None)
    if "subtypes_none" in value:
        excluded = value.pop("subtypes_none")
        return (relation == "opponent" and group_id == "opponent" and types == ["creature"]
                and value == {"count": 1} and type(value["count"]) is int
                and isinstance(excluded, (tuple, list)) and len(excluded) == 1
                and isinstance(excluded[0], str) and canonical_creature_subtype(excluded[0]) == excluded[0])
    if relation == OPPOSING_CONTROLLER_RELATION:
        return group_id == "opponent" and types == ["creature"] and value == {"count": 1} and type(value["count"]) is int
    if relation not in {
        "any",
        "opponent",
        "you",
    }:
        return False
    count = value.pop("count", None)
    minimum = value.pop("min", None)
    maximum = value.pop("max", None)
    if not (
        (count == 1 and minimum is None and maximum is None)
        or (count is None and minimum == 0 and maximum == 1)
    ):
        return False
    colors = value.pop("colors_any", None)
    if colors is not None and colors != ("G",) and colors != ["G"]:
        return False
    subtypes = value.pop("subtypes_any", None)
    if subtypes is not None and (
        not isinstance(subtypes, (list, tuple))
        or len(subtypes) != 1
        or type(subtypes[0]) is not str
        or not subtypes[0]
    ):
        return False
    state = value.pop("state_predicate", None)
    if state is not None and state != {
        "kind": "counter_minimum",
        "counter_name": "+1/+1",
        "minimum": 1,
    }:
        return False
    combat = value.pop("combat_state", None)
    if combat not in {None, "attacking", "blocking"}:
        return False
    exclusion = value.pop("source_exclusion", None)
    if types is None:
        return (
            relation == "you" and count == 1 and minimum is None and maximum is None
            and subtypes is not None and canonical_creature_subtype(subtypes[0]) == subtypes[0]
            and all(term is None for term in (colors, state, combat, exclusion)) and not value
        )
    return exclusion in {None, True} and not value


def _recipient_group(group: object, *, direct: bool) -> bool:
    if not isinstance(group, Mapping):
        return False
    value = dict(group)
    if value.get("id") != "recipient":
        return False
    different = value.pop("different_from_groups", None)
    if (
        different is not None
        and different != ("fighter",)
        and different != ["fighter"]
    ):
        return False
    if different is not None and not direct:
        return False
    source_exclusion = value.pop("source_exclusion", None)
    if source_exclusion not in {None, True} or (
        source_exclusion is not None and direct
    ):
        return False
    if value == {
        "id": "recipient",
        "zones": ["player", "battlefield"],
        "categories": ["player", "permanent"],
        "predicate": "damageable",
        "count": 1,
    }:
        return True
    if value == {'id':'recipient','zones':['player'],'categories':['player'],'count':1}:
        return type(value['count']) is int
    if value.get("types_any") in (["creature", "planeswalker"], ['creature','planeswalker','battle']):
        return set(value) == {
            "id",
            "zones",
            "categories",
            "types_any",
            "controller_relation",
            "count",
        } and value.get("zones") == ["battlefield"] and value.get(
            "categories"
        ) == ["permanent"] and value.get("controller_relation") in {
            "any",
            "opponent",
        } and value.get("count") == 1 and type(value.get('count')) is int
    return _creature_group(value, group_id="recipient")


def _source_is_closed(source: object) -> bool:
    return source == "$source" or source == _ATTACHED_CREATURE


def occurrence_power_damage_event_is_closed(event, active_zone):
    return active_zone == "battlefield" and event in {"creature.enter", "creature.dies", "permanent.enter"}


def _occurrence_power_damage_capabilities(effect, target_schema, mechanics):
    from ..creature_power_damage_model import (
        SOURCE_POWER_OPPONENT_DAMAGE_CAPABILITY,
        is_occurrence_power_opponent_damage,
        validate_occurrence_power_opponent_damage,
    )
    from .damage_capability_shapes import fixed_damage_node_capabilities

    if is_occurrence_power_opponent_damage(effect):
        if target_schema is not None or "cr-120-damage" not in mechanics:
            return ()
        try:
            validate_occurrence_power_opponent_damage(effect)
        except (TypeError, ValueError):
            return ()
        return tuple(sorted({
            CREATURE_POWER_DAMAGE_CAPABILITY,
            SOURCE_POWER_OPPONENT_DAMAGE_CAPABILITY,
            "resolution.event_object.fixed_result",
            "damage.amount.positive",
            "damage.result.player_life",
            "damage.source.event_object_current_or_lki",
        }))
    schema = thaw_value(target_schema)
    if not isinstance(schema, Mapping) or type(effect.get("schema_version")) is not int:
        return ()
    kind = effect.get("kind")
    if kind not in {"bite", "fight"}:
        return ()
    if kind == "fight" and schema.get("types_any") != ["creature"]:
        return ()
    expected = {
        "op": CREATURE_POWER_DAMAGE_OPERATION, "schema_version": OCCURRENCE_POWER_DAMAGE_VERSION,
        "kind": kind, "source": OCCURRENCE_POWER_DAMAGE_SOURCE, "source_lki": OCCURRENCE_POWER_DAMAGE_LKI,
        "target": "$target.0", "target_must_be_creature": schema.get("types_any") == ["creature"],
    }
    if kind == "fight":
        opponent_creature = {
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": ["creature"],
            "controller_relation": "opponent",
            "count": 1,
        }
        if (
            effect != expected
            or type(effect.get("target_must_be_creature")) is not bool
            or effect.get("target_must_be_creature") is not True
            or schema != opponent_creature
            or type(schema.get("count")) is not int
            or not {"cr-115-targets", "cr-120-damage"} <= set(mechanics)
        ):
            return ()
        return tuple(sorted({
            CREATURE_POWER_DAMAGE_CAPABILITY,
            "resolution.event_object.fixed_result",
            "damage.amount.positive",
            "damage.result.multitype_permanent",
            "target.revalidate_resolution",
        }))
    from .source_blocked_combat import BLOCKED_DAMAGE_FIELD, blocked_damage_target

    if BLOCKED_DAMAGE_FIELD in effect:
        if effect[BLOCKED_DAMAGE_FIELD] is not True or schema != blocked_damage_target():
            return ()
        expected[BLOCKED_DAMAGE_FIELD] = True
    if effect != expected or type(effect.get("target_must_be_creature")) is not bool:
        return ()
    damage = fixed_damage_node_capabilities(
        effects=({"op": "damage", "source": "$source", "target": "$target.0", "amount": 1},),
        target_schema=schema, mechanic_ids=mechanics,
    )
    if not damage:
        return ()
    return tuple(sorted({CREATURE_POWER_DAMAGE_CAPABILITY, "resolution.event_object.fixed_result", *damage}))


def occurrence_power_damage_runtime_dependencies(program):
    from .turned_face_up_fight import runtime_requirements

    leaves = tuple(occurrence_power_damage_in(program.effects))
    if leaves and program.event == "creature.becomes_blocked":
        from .source_blocked_combat import blocked_damage_requirements

        if owners := blocked_damage_requirements(program):
            return owners
    if leaves and program.event == "creature.attacks":
        from .equipped_attack_bite import equipped_attack_bite_program_dependencies
        if owners := equipped_attack_bite_program_dependencies(program):
            return owners
    if owners := runtime_requirements(program, leaves):
        return owners
    if not leaves:
        return ()
    target_schema = program.target_schema
    event = program.event
    if len(program.effects) == 1 and "reflexive_program" in program.effects[0]:
        from .reflexive_payment_shapes import reflexive_payment_parts

        payment, consequence = reflexive_payment_parts(program.effects[0])
        if payment.kind not in {"mana", "energy"} or target_schema is not None:
            raise ValueError("Reflexive occurrence power damage requires its fixed payment before its own target")
        target_schema = consequence.target_schema
        event = event.removesuffix(".self")
    if (len(leaves) != 1 or "one_or_more_event_batch" in program.coverage
            or not occurrence_power_damage_event_is_closed(event, program.active_zone)):
        raise ValueError("Occurrence power damage requires one closed entry or death event")
    owners = _occurrence_power_damage_capabilities(
        leaves[0], target_schema, ("cr-115-targets", "cr-120-damage"),
    )
    if not owners:
        raise ValueError("Occurrence power damage lost its event source or declared target")
    return (*owners, "trigger.event.normalized_zone_change")


def _targeted_self_bite_capabilities(effect, target_schema):
    expected = {
        "op": CREATURE_POWER_DAMAGE_OPERATION,
        "kind": "bite",
        "source": "$target.0",
        "target": "$target.0",
        "target_must_be_creature": True,
        "source_lki": None,
    }
    group = {
        "id": "fighter",
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "controller_relation": "any",
        "count": 1,
    }
    if effect != expected or effect.get("target_must_be_creature") is not True:
        return ()
    schema = thaw_value(target_schema)
    if schema != {"groups": [group]} or type(schema["groups"][0]["count"]) is not int:
        return ()
    return tuple(sorted(_FIXED_POWER_DAMAGE_DEPENDENCIES))


def _creature_self_damage_set_capabilities(effects, target_schema, mechanics):
    if (len(effects) != 1 or target_schema is not None or "cr-115-targets" in mechanics
            or not {CREATURE_POWER_DAMAGE_MECHANIC, "cr-120-damage"} <= mechanics):
        return ()
    if is_creature_controller_damage_set(effects[0]):
        try:
            validate_creature_controller_damage_set(effects[0])
        except (TypeError, ValueError):
            return ()
        return CREATURE_CONTROLLER_DAMAGE_SET_DEPENDENCIES
    try:
        validate_creature_self_damage_set(effects[0])
    except (TypeError, ValueError):
        return ()
    return CREATURE_SELF_DAMAGE_SET_DEPENDENCIES


def target_power_damage_cohort_node_capabilities(effects, target_schema):
    schema = thaw_value(target_schema)
    if len(effects) != 1 or schema != target_power_damage_cohort_schema():
        return ()
    if type(schema["groups"][0]["count"]) is not int:
        return ()
    try:
        validate_target_power_damage_cohort(effects[0])
    except (TypeError, ValueError):
        return ()
    return TARGET_POWER_DAMAGE_COHORT_DEPENDENCIES


def target_power_damage_cohort_program_dependencies(program):
    from .effect_shape_walkers import nested_effects

    leaves = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                   if uses_target_power_damage_cohort(effect))
    if not leaves:
        return ()
    required = target_power_damage_cohort_node_capabilities(program.effects, program.target_schema)
    if (not required or leaves != tuple(program.effects) or program.handlers or program.cost_schema is not None
            or (program.event, program.active_zone) != ("resolve", "stack") or program.event_condition is not None):
        raise ValueError("Target-power damage requires its complete resolving spell and sole controlled target")
    return required


def trample_bite_target_schema():
    group = {"zones": ["battlefield"], "categories": ["permanent"],
             "types_any": ["creature"], "count": 1}
    return {"groups": [
        {"id": "fighter", "controller_relation": "you", **group},
        {"id": "recipient", "controller_relation": "opponent", **group},
    ]}


def _trample_bite_node_capabilities(effects, target_schema, mechanics):
    from ..creature_power_damage_model import TRAMPLE_BITE_DEPENDENCIES, validate_trample_bite

    schema = thaw_value(target_schema)
    if (len(effects) != 1 or schema != trample_bite_target_schema()
            or any(type(group["count"]) is not int for group in schema["groups"])
            or not {CREATURE_POWER_DAMAGE_MECHANIC, "cr-115-targets", "cr-120-damage"} <= mechanics):
        return ()
    try:
        validate_trample_bite(effects[0])
    except (TypeError, ValueError):
        return ()
    return TRAMPLE_BITE_DEPENDENCIES


def trample_bite_program_dependencies(program):
    from ..creature_power_damage_model import TRAMPLE_BITE_CAPABILITY, uses_trample_bite
    from .effect_shape_walkers import nested_effects

    marked = tuple(effect for effect in nested_effects((*program.effects, *program.handlers))
                   if uses_trample_bite(effect))
    if not marked and TRAMPLE_BITE_CAPABILITY not in program.capability_dependencies:
        return ()
    required = _trample_bite_node_capabilities(program.effects, program.target_schema, set(program.coverage))
    if (len(marked) != 1 or not required
            or not is_unconditional_direct_spell_program(program)
            or program.trigger_limit is not None):
        raise ValueError("Creature-power excess damage requires the two original mandatory spell targets")
    return required


def _flying_bite_capabilities(effects, schema):
    from ..native_rules import native
    native_turn_result_fields = native.native_turn_result_fields
    from ..compiler.creature_power_damage_templates import flying_bite_template
    from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

    _, expected, roles, _ = flying_bite_template().compiled()
    if not native_turn_result_fields(effects, schema, expected, roles):
        return ()
    recipient = {key: value for key, value in roles["groups"][1].items() if key != "id"}
    return tuple(sorted({*_FIXED_POWER_DAMAGE_DEPENDENCIES, *direct_target_predicate_capabilities(recipient)}))


def _power_damage_recipient_is_closed(kind, target_group, direct, schema, mechanics):
    if kind == "fight":
        if "fight" not in mechanics or not _creature_group(
            target_group,
            group_id="opponent",
        ):
            return False
        if (direct and schema.get("globally_distinct") is not True) or (
            not direct and "globally_distinct" in schema
        ):
            return False
    else:
        if "globally_distinct" in schema or not _recipient_group(
            target_group,
            direct=direct,
        ):
            return False
    return True


_CORE_POWER_DAMAGE_MECHANICS = frozenset({CREATURE_POWER_DAMAGE_MECHANIC, "cr-115-targets", "cr-120-damage"})
_CORE_POWER_DAMAGE_FIELDS = frozenset({"op", "kind", "source", "target", "target_must_be_creature", "source_lki"})


def _fight_excess_red_route(effects, target_schema, mechanics):
    try:
        return import_module(".turn_retained_resolution_mana", __package__).fight_excess_red_node_dependencies(effects, target_schema, mechanics)
    except (TypeError, ValueError, KeyError):
        return ()


def _mod(name: str):
    return import_module(name, __package__)


_SPECIAL_POWER_DAMAGE_ROUTES = (
    (lambda e, _m: any(_mod("..excess_damage").BITE_EXCESS_ELF_FIELD in x for x in e), lambda e, ts, m: _mod("..excess_damage").bite_excess_elf_capabilities(e, ts, m)),
    (lambda e, _m: any(_mod("..creature_power_damage_model").uses_trample_bite(x) for x in e), _trample_bite_node_capabilities),
    (lambda e, _m: _mod(".turn_retained_resolution_mana").uses_fight_excess_red(e), _fight_excess_red_route),
    (lambda e, _m: any(uses_target_power_damage_cohort(x) for x in e), lambda e, ts, _m: target_power_damage_cohort_node_capabilities(e, ts)),
    (lambda e, _m: any(_mod(".source_power_opponent_damage").uses_source_power_opponent_damage(x) for x in e), lambda e, ts, m: _mod(".source_power_opponent_damage").source_power_opponent_damage_node_capabilities(e, ts, m)),
    (lambda e, _m: len(e) == 1 and _mod("..creature_power_damage_model").is_occurrence_power_opponent_damage(e[0]), lambda e, ts, m: _occurrence_power_damage_capabilities(e[0], ts, m)),
    (lambda e, _m: any(is_creature_self_damage_set(x) or is_creature_controller_damage_set(x) for x in e), _creature_self_damage_set_capabilities),
    (lambda _e, m: _mod("..reciprocal_power_damage").RECIPROCAL_POWER_MECHANIC in m, lambda e, ts, m: _mod("..reciprocal_power_damage").reciprocal_power_damage_capabilities(effects=e, target_schema=ts, mechanic_ids=m)),
)


def _power_damage_prep_dependencies(prep, *, kind, target_schema, mechanics) -> tuple[str, ...] | None:
    keys = set(prep)
    if keys == {"op", "card", "power", "toughness"} and (
        prep.get("op") == "modify_stats_until_end_of_turn" and prep.get("card") == "$target.0"
        and type(prep.get("power")) is int and type(prep.get("toughness")) is int
        and (prep.get("power"), prep.get("toughness")) != (0, 0)
        and "cr-611-continuous-effects" in mechanics
    ):
        return ("continuous.resolution.fixed_characteristics_until_end_of_turn",)
    if keys == {"op", "card", "counter", "amount", "source"} and (
        prep.get("op") == "place_counters" and prep.get("card") == "$target.0"
        and prep.get("counter") == "+1/+1" and type(prep.get("amount")) is int
        and prep.get("amount", 0) > 0 and prep.get("source") == "$source"
        and "cr-122-counters" in mechanics
    ):
        return ("counter.producer.fixed_effect",)
    if (kind == "fight" and is_fixed_stat_multiplier(prep) and prep.get("card") == "$target.0"
            and {STAT_MULTIPLIER_MECHANIC, "cr-611-continuous-effects"} <= mechanics):
        try:
            return fixed_stat_multiplier_runtime_dependencies(prep, target_schema=target_schema)
        except (TypeError, ValueError):
            return None
    return None


def _power_damage_subjects_are_closed(*, source, target, lki, kind, groups, direct) -> bool:
    if direct:
        return (lki is None and target == "$target.1" and len(groups) == 2
                and _creature_group(groups[0], group_id="fighter", allow_subtype_only=kind == "bite"))
    expected_lki = "$context." + CREATURE_POWER_DAMAGE_LKI_CONTEXT if source == "$source" else None
    return _source_is_closed(source) and target == "$target.0" and len(groups) == 1 and lki == expected_lki


def fixed_creature_power_damage_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Recognize the compiler-owned Fight, bite, and self-damage set shapes."""

    mechanics = {str(value).casefold() for value in mechanic_ids}
    for matches, handler in _SPECIAL_POWER_DAMAGE_ROUTES:
        if matches(effects, mechanics):
            return handler(effects, target_schema, mechanics)
    if not _CORE_POWER_DAMAGE_MECHANICS.issubset(mechanics) or len(effects) not in {1, 2}:
        return ()
    effect = effects[-1]
    if effect.get("source") == effect.get("target") == "$target.0":
        return _targeted_self_bite_capabilities(effect, target_schema) if len(effects) == 1 else ()
    if effect.get("schema_version") == OCCURRENCE_POWER_DAMAGE_VERSION:
        from .equipped_attack_bite import equipped_attack_bite_node_capabilities
        if owners := equipped_attack_bite_node_capabilities(effects, target_schema, mechanics):
            return owners
        return _occurrence_power_damage_capabilities(effect, target_schema, mechanics) if len(effects) == 1 else ()
    try:
        multiplier = creature_power_damage_multiplier(effect)
    except (TypeError, ValueError):
        return ()
    fields = _CORE_POWER_DAMAGE_FIELDS | ({"schema_version", "power_multiplier"} if multiplier == 2 else frozenset())
    if multiplier == 2 and effect.get("source") != "$target.0":
        return ()
    kind, must_be_creature = effect.get("kind"), effect.get("target_must_be_creature")
    if (set(effect) != fields or effect.get("op") != CREATURE_POWER_DAMAGE_OPERATION
            or kind not in {"bite", "fight"} or type(must_be_creature) is not bool
            or (kind == "fight" and must_be_creature is not True)):
        return ()
    schema = dict(target_schema or {})
    groups = schema.get("groups")
    if (set(schema) - {"groups", "globally_distinct"}) or not isinstance(groups, (list, tuple)):
        return ()
    source, direct = effect.get("source"), effect.get("source") == "$target.0"
    prep_dependencies: tuple[str, ...] = ()
    if len(effects) == 2:
        resolved_prep = _power_damage_prep_dependencies(
            effects[0], kind=kind, target_schema=target_schema, mechanics=mechanics,
        ) if direct else None
        if resolved_prep is None:
            return ()
        prep_dependencies = resolved_prep
    if not _power_damage_subjects_are_closed(
        source=source, target=effect.get("target"), lki=effect.get("source_lki"),
        kind=kind, groups=groups, direct=direct,
    ):
        return ()
    target_group = groups[-1]
    if isinstance(target_group, Mapping) and "keywords_all" in target_group:
        return _flying_bite_capabilities(effects, schema)
    if not _power_damage_recipient_is_closed(kind, target_group, direct, schema, mechanics):
        return ()
    dependencies = {*_FIXED_POWER_DAMAGE_DEPENDENCIES, *prep_dependencies}
    if multiplier == 2:
        dependencies.add(CREATURE_POWER_DAMAGE_MULTIPLE_CAPABILITY)
    if kind == "bite" and isinstance(target_group, Mapping) and (
        target_group.get("predicate") == "damageable" or target_group.get("zones") == ["player"]
    ):
        dependencies.add("damage.result.player_life")
    return tuple(sorted(dependencies))


def fixed_creature_power_damage_covered_mechanics(
    capability_ids: Iterable[str],
) -> tuple[str, ...]:
    capabilities = set(capability_ids)
    if CREATURE_POWER_DAMAGE_CAPABILITY in capabilities:
        return (CREATURE_POWER_DAMAGE_MECHANIC, "fight")
    if CREATURE_CONTROLLER_DAMAGE_SET_CAPABILITY in capabilities:
        return (CREATURE_POWER_DAMAGE_MECHANIC, "cr-120-damage")
    return ()


__all__ = [
    "fixed_creature_power_damage_covered_mechanics",
    "fixed_creature_power_damage_node_capabilities",
]

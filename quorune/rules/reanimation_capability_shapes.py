from __future__ import annotations

"""Capability closure for exact graveyard-to-battlefield effects."""

from collections.abc import Iterable, Mapping, Sequence

from ..compiler.reanimation_templates import (
    FIXED_TARGET_REANIMATION_CAPABILITY, FIXED_NON_DRAGON_REANIMATION_CAPABILITY,
    FIXED_TARGET_REANIMATION_MECHANIC,
    RELATIVE_TARGET_REANIMATION_MECHANIC,
    reanimation_type_exclusions_supported, relative_reanimation_scope,
)
from ..relative_power_target import MANA_VALUE_POWER_CAPABILITY, MANA_VALUE_POWER_PREDICATES
from ..effect_contracts import REANIMATE_OPERATION
from .reanimation_followup import (
    REANIMATION_FOLLOWUP_CAPABILITY, REANIMATION_FOLLOWUP_MECHANIC,
    REANIMATION_FOLLOWUP_VERSIONS, DelayedReanimationSacrifice, ReanimationFinalityHaste,
    battlefield_entry_followup_capabilities, validate_reanimation_followup,
)
from ..targets import TargetGroup
from ..target_numeric import (
    TargetNumericCharacteristic,
    TargetNumericComparison,
)


_PERMANENT_TYPES = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)


def fixed_target_reanimation_covered_mechanics(
    capability_ids: Iterable[str],
) -> tuple[str, ...]:
    from .attacking_card_entry import ATTACKING_CARD_ENTRY_CAPABILITY, SOURCE_GRAVEYARD_ATTACKING_ENTRY_MECHANIC

    from .reanimation_toughness_life import RETURNED_TOUGHNESS_LIFE_CAPABILITY, RETURNED_TOUGHNESS_LIFE_MECHANIC

    supplied = set(capability_ids)
    covered = (FIXED_TARGET_REANIMATION_MECHANIC, "cr-115-targets") if FIXED_TARGET_REANIMATION_CAPABILITY in supplied else ()
    if RETURNED_TOUGHNESS_LIFE_CAPABILITY in supplied:
        covered = (*covered, RETURNED_TOUGHNESS_LIFE_MECHANIC)
    if covered and MANA_VALUE_POWER_CAPABILITY in supplied:
        covered = (*covered, RELATIVE_TARGET_REANIMATION_MECHANIC)
    if ATTACKING_CARD_ENTRY_CAPABILITY in supplied:
        covered = (*covered, SOURCE_GRAVEYARD_ATTACKING_ENTRY_MECHANIC)
    from .death_battlefield_return import (
        DEATH_BATTLEFIELD_RETURN_CAPABILITY, DEATH_BATTLEFIELD_RETURN_MECHANIC,
        DEATH_EQUIPMENT_RETURN_CAPABILITY, DEATH_EQUIPMENT_RETURN_MECHANIC,
        COUNTERLESS_DEATH_RETURN_CAPABILITY, COUNTERLESS_DEATH_RETURN_MECHANIC,
    )

    if COUNTERLESS_DEATH_RETURN_CAPABILITY in supplied:
        covered = (*covered, COUNTERLESS_DEATH_RETURN_MECHANIC)
    if DEATH_EQUIPMENT_RETURN_CAPABILITY in supplied:
        covered = (*covered, DEATH_EQUIPMENT_RETURN_MECHANIC)

    if DEATH_BATTLEFIELD_RETURN_CAPABILITY in supplied:
        covered = (*covered, DEATH_BATTLEFIELD_RETURN_MECHANIC)
    from .sacrifice_battlefield_return import (
        CAPABILITY as SACRIFICE_RETURN_CAPABILITY, GRAVEYARD_CAPABILITY, GRAVEYARD_MECHANIC,
        MECHANIC as SACRIFICE_RETURN_MECHANIC,
    )

    if GRAVEYARD_CAPABILITY in supplied:
        covered = (*covered, GRAVEYARD_MECHANIC)

    if SACRIFICE_RETURN_CAPABILITY in supplied:
        covered = (*covered, SACRIFICE_RETURN_MECHANIC)
    from .ordered_graveyard_reanimation import (
        ORDERED_GRAVEYARD_REANIMATION_CAPABILITY, ORDERED_GRAVEYARD_REANIMATION_MECHANIC,
    )

    if ORDERED_GRAVEYARD_REANIMATION_CAPABILITY in supplied:
        covered = (*covered, ORDERED_GRAVEYARD_REANIMATION_MECHANIC)
    from .enchanted_departure_return import (
        ENCHANTED_DEPARTURE_RETURN_CAPABILITY, ENCHANTED_DEPARTURE_RETURN_MECHANIC,
        COIN_DEPARTURE_RETURN_CAPABILITY, COIN_DEPARTURE_RETURN_MECHANIC,
    )

    if ENCHANTED_DEPARTURE_RETURN_CAPABILITY in supplied:
        covered = (*covered, ENCHANTED_DEPARTURE_RETURN_MECHANIC)
    if COIN_DEPARTURE_RETURN_CAPABILITY in supplied:
        covered = (*covered, COIN_DEPARTURE_RETURN_MECHANIC)
    from .opposing_death_delayed_return import (
        OPPOSING_DEATH_DELAYED_RETURN_CAPABILITY, OPPOSING_DEATH_DELAYED_RETURN_MECHANIC,
    )

    if OPPOSING_DEATH_DELAYED_RETURN_CAPABILITY in supplied:
        covered = (*covered, OPPOSING_DEATH_DELAYED_RETURN_MECHANIC)
    from .attached_death_reattachment import CAPABILITY as REATTACHMENT_CAPABILITY, MECHANIC as REATTACHMENT_MECHANIC

    if REATTACHMENT_CAPABILITY in supplied:
        covered = (*covered, REATTACHMENT_MECHANIC)
    from .revival_return import CAPABILITY as REVIVAL_CAPABILITY, MECHANIC as REVIVAL_MECHANIC

    return (*covered, REVIVAL_MECHANIC) if REVIVAL_CAPABILITY in supplied else covered


_REANIMATION_DEPS = None


def _load_reanimation_deps():
    global _REANIMATION_DEPS
    if _REANIMATION_DEPS is not None:
        return _REANIMATION_DEPS
    from .attached_death_reattachment import MECHANIC as REATTACHMENT_MECHANIC, attached_death_node_dependencies
    from .experience_results import experience_graveyard_node_capabilities, uses_experience_graveyard_return
    from .reanimation_toughness_life import (
        RETURNED_TOUGHNESS_LIFE_MECHANIC, returned_toughness_life_node_capabilities, uses_returned_toughness_life,
    )
    from .reanimation_subtype_counters import (
        reanimation_subtype_counters_node_capabilities, uses_reanimation_subtype_counters,
    )
    from .reanimation_entry_subtype import entry_subtype_reanimation_node_capabilities, uses_entry_subtype_reanimation
    from .revival_return import MECHANIC as REVIVAL_MECHANIC, revival_return_node_capabilities
    from .ordered_graveyard_reanimation import ORDERED_GRAVEYARD_REANIMATION_MECHANIC
    from .enchanted_departure_return import ENCHANTED_DEPARTURE_RETURN_MECHANIC, COIN_DEPARTURE_RETURN_MECHANIC
    from .enchanted_departure_events import enchanted_departure_return_node_capabilities
    from .opposing_death_delayed_return import (
        EQUIPPED_DEATH_DELAYED_RETURN_VERSION, OPPOSING_DEATH_DELAYED_RETURN_MECHANIC,
        equipped_death_delayed_return_node_capabilities, opposing_death_delayed_return_node_capabilities,
    )
    from .sacrifice_battlefield_return import (
        GRAVEYARD_MECHANIC, MECHANIC as SACRIFICE_RETURN_MECHANIC,
        graveyard_node_capabilities, node_capabilities as sacrifice_return_capabilities,
    )
    from .death_battlefield_return import death_battlefield_return_node_capabilities
    from .entry_and_death_characteristics import DEATH_ENCHANTMENT_RETURN_FIELD, death_enchantment_return_capabilities
    from .life_gained_target_reanimation import PREDICATE as LIFE_GAINED_REANIMATION_TARGET, life_gained_reanimation_node_capabilities

    _REANIMATION_DEPS = (
        REATTACHMENT_MECHANIC, attached_death_node_dependencies,
        experience_graveyard_node_capabilities, uses_experience_graveyard_return,
        RETURNED_TOUGHNESS_LIFE_MECHANIC, returned_toughness_life_node_capabilities, uses_returned_toughness_life,
        reanimation_subtype_counters_node_capabilities, uses_reanimation_subtype_counters,
        entry_subtype_reanimation_node_capabilities, uses_entry_subtype_reanimation,
        REVIVAL_MECHANIC, revival_return_node_capabilities,
        ORDERED_GRAVEYARD_REANIMATION_MECHANIC,
        ENCHANTED_DEPARTURE_RETURN_MECHANIC, COIN_DEPARTURE_RETURN_MECHANIC, enchanted_departure_return_node_capabilities,
        EQUIPPED_DEATH_DELAYED_RETURN_VERSION, OPPOSING_DEATH_DELAYED_RETURN_MECHANIC,
        equipped_death_delayed_return_node_capabilities, opposing_death_delayed_return_node_capabilities,
        GRAVEYARD_MECHANIC, SACRIFICE_RETURN_MECHANIC, graveyard_node_capabilities, sacrifice_return_capabilities,
        death_battlefield_return_node_capabilities,
        DEATH_ENCHANTMENT_RETURN_FIELD, death_enchantment_return_capabilities,
        LIFE_GAINED_REANIMATION_TARGET, life_gained_reanimation_node_capabilities,
    )
    return _REANIMATION_DEPS


def fixed_target_reanimation_node_capabilities(
    *,
    effects: Sequence[Mapping[str, object]],
    target_schema: Mapping[str, object] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Recognize one closed graveyard-to-battlefield move."""

    (
        REATTACHMENT_MECHANIC, attached_death_node_dependencies,
        experience_graveyard_node_capabilities, uses_experience_graveyard_return,
        RETURNED_TOUGHNESS_LIFE_MECHANIC, returned_toughness_life_node_capabilities, uses_returned_toughness_life,
        reanimation_subtype_counters_node_capabilities, uses_reanimation_subtype_counters,
        entry_subtype_reanimation_node_capabilities, uses_entry_subtype_reanimation,
        REVIVAL_MECHANIC, revival_return_node_capabilities,
        ORDERED_GRAVEYARD_REANIMATION_MECHANIC,
        ENCHANTED_DEPARTURE_RETURN_MECHANIC, COIN_DEPARTURE_RETURN_MECHANIC, enchanted_departure_return_node_capabilities,
        EQUIPPED_DEATH_DELAYED_RETURN_VERSION, OPPOSING_DEATH_DELAYED_RETURN_MECHANIC,
        equipped_death_delayed_return_node_capabilities, opposing_death_delayed_return_node_capabilities,
        GRAVEYARD_MECHANIC, SACRIFICE_RETURN_MECHANIC, graveyard_node_capabilities, sacrifice_return_capabilities,
        death_battlefield_return_node_capabilities,
        DEATH_ENCHANTMENT_RETURN_FIELD, death_enchantment_return_capabilities,
        LIFE_GAINED_REANIMATION_TARGET, life_gained_reanimation_node_capabilities,
    ) = _REANIMATION_DEPS if _REANIMATION_DEPS is not None else _load_reanimation_deps()

    mechanics = {str(value).casefold() for value in mechanic_ids}
    if REATTACHMENT_MECHANIC in mechanics:
        return attached_death_node_dependencies(effects, target_schema)
    if any(uses_experience_graveyard_return(effect) for effect in effects):
        return experience_graveyard_node_capabilities(effects, target_schema)
    if RETURNED_TOUGHNESS_LIFE_MECHANIC in mechanics or any(uses_returned_toughness_life(effect) for effect in effects):
        return returned_toughness_life_node_capabilities(effects, target_schema)
    if any(uses_reanimation_subtype_counters(effect) for effect in effects):
        return reanimation_subtype_counters_node_capabilities(effects, target_schema)
    if any(uses_entry_subtype_reanimation(effect) for effect in effects):
        return entry_subtype_reanimation_node_capabilities(effects, target_schema)
    if REVIVAL_MECHANIC in mechanics:
        return revival_return_node_capabilities(effects, target_schema)
    if ORDERED_GRAVEYARD_REANIMATION_MECHANIC in mechanics:
        return ordered_graveyard_reanimation_node_capabilities(effects, target_schema)
    if {ENCHANTED_DEPARTURE_RETURN_MECHANIC, COIN_DEPARTURE_RETURN_MECHANIC}.intersection(mechanics):
        return enchanted_departure_return_node_capabilities(effects, target_schema)
    if any(effect.get("op") == "reanimate" and effect.get("schema_version") == EQUIPPED_DEATH_DELAYED_RETURN_VERSION
           for effect in effects):
        return equipped_death_delayed_return_node_capabilities(effects, target_schema)
    if OPPOSING_DEATH_DELAYED_RETURN_MECHANIC in mechanics:
        return opposing_death_delayed_return_node_capabilities(effects, target_schema)
    if GRAVEYARD_MECHANIC in mechanics:
        return graveyard_node_capabilities(effects, target_schema)
    if SACRIFICE_RETURN_MECHANIC in mechanics:
        return sacrifice_return_capabilities(effects, target_schema)
    death_return = death_battlefield_return_node_capabilities(effects, target_schema, mechanics)
    if death_return is not None:
        return death_return
    if len(effects) == 1 and "attacking_card_entry" in effects[0]:
        from .attacking_card_entry import (
            ATTACKING_CARD_ENTRY_CAPABILITY,
            GRANT_VAMPIRE_EXILE_FIELD,
            SOURCE_GRAVEYARD_ATTACKING_ENTRY_MECHANIC,
            validate_attacking_entry_choice,
        )

        try:
            move = validate_attacking_entry_choice(effects[0], actor="$controller", compiled=True)
            target = TargetGroup.from_mapping(target_schema) if target_schema is not None else None
        except (ValueError, TypeError):
            return ()
        if move["card"] == "$source":
            if target_schema is not None or SOURCE_GRAVEYARD_ATTACKING_ENTRY_MECHANIC not in mechanics:
                return ()
            counters = ("counter.producer.effect_entry",) if "entry_counter" in move else ()
            return (ATTACKING_CARD_ENTRY_CAPABILITY, "zone.change.destination_replacement", *counters)
        if target is None or target.types_any != ("creature",) and "creature" not in target.types_all:
            return ()
        base = {"op": REANIMATE_OPERATION, "card": move["card"], "controller": move["controller"], "tapped": True}
        required = fixed_target_reanimation_node_capabilities(effects=(base,), target_schema=target_schema, mechanic_ids=mechanics)
        if not required:
            return ()
        extra = ()
        if GRANT_VAMPIRE_EXILE_FIELD in move:
            from ..state_trigger_model import NO_LEGENDARY_VAMPIRE_EXILE_VERSION, PublicStateTriggerSpec, no_legendary_vampire_condition

            state_spec = PublicStateTriggerSpec(no_legendary_vampire_condition(), NO_LEGENDARY_VAMPIRE_EXILE_VERSION)
            extra = (*state_spec.capabilities, "permanent.exile.effect")
        return tuple(dict.fromkeys((*required, ATTACKING_CARD_ENTRY_CAPABILITY, "target.revalidate_resolution", *extra)))
    if len(effects) == 1 and effects[0].get('op') == REANIMATE_OPERATION and effects[0].get('schema_version') in REANIMATION_FOLLOWUP_VERSIONS:
        return _reanimation_followup_capabilities(effects[0], target_schema=target_schema, mechanics=mechanics)
    if len(effects) == 1 and DEATH_ENCHANTMENT_RETURN_FIELD in effects[0]:
        return death_enchantment_return_capabilities(effects, target_schema)
    if len(effects) == 1 and "entry_form" in effects[0]:
        return event_enchantment_return_capabilities(effects[0], target_schema, mechanics)
    if len(effects) == 1 and effects[0].get('schema_version') == 2:
        from ..event_card_return import (EVENT_BATTLEFIELD_RETURN_MECHANIC,
            EVENT_BATTLEFIELD_RETURN_CAPABILITY, EVENT_TRANSFORMED_RETURN_CAPABILITY, event_battlefield_return_effect)
        effect = effects[0]
        transformed = effect.get("transformed_entry", False)
        try:
            expected = event_battlefield_return_effect(tapped=effect['tapped'],
                entry_counter=effect['entry_counter'], controller=effect['controller'], transformed_entry=transformed)
        except (ValueError, TypeError, KeyError):
            return ()
        if target_schema is not None or EVENT_BATTLEFIELD_RETURN_MECHANIC not in mechanics or dict(effect) != expected:
            return ()
        return (EVENT_BATTLEFIELD_RETURN_CAPABILITY, 'zone.change.destination_replacement',
            *((EVENT_TRANSFORMED_RETURN_CAPABILITY,) if transformed else ()),
            *(('attachment.reference.current_or_lki',) if effect['controller'] == '$controller' else ()),
            *(('counter.producer.effect_entry',) if effect['entry_counter'] else ()))
    if isinstance(target_schema, Mapping) and target_schema.get("predicate") == LIFE_GAINED_REANIMATION_TARGET:
        return life_gained_reanimation_node_capabilities(effects, target_schema, mechanics)
    return _ordinary_target_reanimation_capabilities(effects, target_schema, mechanics)


def _ordinary_target_reanimation_capabilities(effects, target_schema, mechanics):
    if (
        FIXED_TARGET_REANIMATION_MECHANIC not in mechanics
        or "cr-115-targets" not in mechanics
        or len(effects) != 1
        or not isinstance(target_schema, Mapping)
    ):
        return ()
    from .milled_land_return import PREDICATE as MILLED_LAND, node_dependencies as milled_land_dependencies

    if target_schema.get("predicate") == MILLED_LAND:
        return milled_land_dependencies(effects, target_schema)
    if target_schema.get("predicate") in MANA_VALUE_POWER_PREDICATES:
        return ()
    effect = effects[0]
    if (
        set(effect) != {"op", "card", "controller", "tapped"}
        or effect.get("op") != REANIMATE_OPERATION
        or effect.get("card") != "$target.0"
        or effect.get("controller") not in {"$controller", "$target.owner.0"}
        or type(effect.get("tapped")) is not bool
    ):
        return ()
    try:
        target = TargetGroup.from_mapping(target_schema)
    except (TypeError, ValueError):
        return ()
    if (
        target.zones != ("graveyard",)
        or target.categories != ("card",)
        or target.owner_relation not in {"any", "you", "opponent"}
        or target.controller_relation != "any"
        or target.min_targets not in {0, 1}
        or target.max_targets != 1
        or not set((*target.types_any, *target.types_all)).intersection(
            _PERMANENT_TYPES
        )
        or not reanimation_type_exclusions_supported(target)
        or target.keywords_all
        or target.keywords_none
        or target.colors_any
        or target.colors_all
        or target.colors_none
        or target.colorless is not None
        or target.color_count_min is not None
        or target.color_count_equal is not None
        or target.damage_history is not None
        or target.state_predicate is not None
    ):
        return ()
    numeric = target.numeric_characteristic
    if numeric is not None and (
        numeric.characteristic is not TargetNumericCharacteristic.POWER
        or numeric.comparison is not TargetNumericComparison.AT_MOST
        or set(target.types_any) != {"creature"}
    ):
        return ()
    forms = tuple(form.to_dict() for form in target.characteristic_forms_any)
    if forms not in (
        (),
        (
            {
                "types_all": ["creature"],
                "subtypes_any": [],
                "supertypes_any": [],
            },
            {
                "types_all": [],
                "subtypes_any": ["vehicle"],
                "supertypes_any": [],
            },
        ),
        (
            {
                "types_all": ["creature"],
                "subtypes_any": [],
                "supertypes_any": [],
            },
            {
                "types_all": [],
                "subtypes_any": ["spacecraft"],
                "supertypes_any": [],
            },
        ),
    ):
        return ()
    if target.subtypes_none == ("dragon",):
        if target.types_any != ("creature",) or target.types_all or target.subtypes_any:
            return ()
        return (FIXED_TARGET_REANIMATION_CAPABILITY, FIXED_NON_DRAGON_REANIMATION_CAPABILITY,
                "target.revalidate_resolution")
    return (FIXED_TARGET_REANIMATION_CAPABILITY,)


def relative_target_reanimation_node_capabilities(*, effects, target_schema, mechanics):
    if not {RELATIVE_TARGET_REANIMATION_MECHANIC, FIXED_TARGET_REANIMATION_MECHANIC, "cr-115-targets"} <= set(mechanics):
        return ()
    if len(effects) != 1 or relative_reanimation_scope(target_schema) is None:
        return ()
    effect = effects[0]
    if dict(effect) != {"op": REANIMATE_OPERATION, "card": "$target.0", "controller": "$controller", "tapped": False}:
        return ()
    if effect["tapped"] is not False:
        return ()
    return FIXED_TARGET_REANIMATION_CAPABILITY, MANA_VALUE_POWER_CAPABILITY, "target.revalidate_resolution"


def event_enchantment_return_capabilities(effect, target_schema, mechanics):
    from ..event_card_return import (
        EVENT_BATTLEFIELD_RETURN_CAPABILITY, EVENT_BATTLEFIELD_RETURN_MECHANIC, EVENT_ENCHANTMENT_RETURN_CAPABILITY,
        event_enchantment_return_effect,
    )
    from ..replacement.immutable import thaw_value

    if (target_schema is not None or EVENT_BATTLEFIELD_RETURN_MECHANIC not in mechanics
            or type(effect.get("schema_version")) is not int or effect.get("tapped") is not False
            or thaw_value(effect) != event_enchantment_return_effect()):
        return ()
    return (EVENT_ENCHANTMENT_RETURN_CAPABILITY, EVENT_BATTLEFIELD_RETURN_CAPABILITY,
            "zone.change.destination_replacement", "continuous.resolution.indefinite_enchantment_form")


def event_enchantment_return_runtime_dependencies(program):
    from ..event_card_return import EVENT_ENCHANTMENT_RETURN_VERSION
    from .effect_shape_walkers import nested_effects

    if not any(effect.get("op") == REANIMATE_OPERATION and (
            "entry_form" in effect or effect.get("schema_version") == EVENT_ENCHANTMENT_RETURN_VERSION)
            for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if ((program.event, program.active_zone) != ("creature.dies.self", "battlefield")
            or program.handlers or program.cost_schema is not None or program.event_condition is not None
            or len(program.effects) != 1):
        raise ValueError("Enchantment return requires the original creature-death occurrence")
    required = event_enchantment_return_capabilities(program.effects[0], program.target_schema, program.coverage)
    if not required:
        raise ValueError("Enchantment return requires its original creature incarnation and owner")
    return required


def attached_event_battlefield_return_runtime_dependencies(program):
    from ..event_card_return import EVENT_BATTLEFIELD_RETURN_MECHANIC, EVENT_TRANSFORMED_RETURN_CAPABILITY
    from .attachment_source_return import ATTACHMENT_DEATH_TRANSFORM_MECHANIC, attachment_source_return_runtime_dependencies
    from .effect_shape_walkers import nested_effects

    effects = tuple(nested_effects(program.effects))
    if EVENT_TRANSFORMED_RETURN_CAPABILITY in program.capability_dependencies or any(
        "transformed_entry" in effect for effect in effects
    ):
        required = fixed_target_reanimation_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        if (EVENT_TRANSFORMED_RETURN_CAPABILITY not in required
                or (program.event, program.active_zone) != ("creature.dies.self", "battlefield")
                or program.event_condition is not None or program.handlers or program.cost_schema is not None):
            raise ValueError("Transformed return requires the source's exact battlefield death instruction")
        return required
    if not any(effect.get('op') == REANIMATE_OPERATION and effect.get('schema_version') == 2
               and effect.get('controller') == '$controller' for effect in effects):
        return ()
    if ATTACHMENT_DEATH_TRANSFORM_MECHANIC in getattr(program, "coverage", ()):
        return attachment_source_return_runtime_dependencies(program)
    required = fixed_target_reanimation_node_capabilities(effects=program.effects,
        target_schema=program.target_schema, mechanic_ids=(EVENT_BATTLEFIELD_RETURN_MECHANIC,))
    if (not required or program.active_zone != 'battlefield' or program.event != 'creature.dies'
            or program.event_condition != {'field': 'attachments', 'op': 'contains_any', 'value': ['$source.ref']}):
        raise ValueError('Controller return requires the source-bound attached creature death')
    return required


def event_battlefield_return_runtime_dependencies(program):
    return (event_enchantment_return_runtime_dependencies(program)
            or attached_event_battlefield_return_runtime_dependencies(program))


def source_power_reanimation_runtime_dependencies(program):
    from .milled_land_return import runtime_dependencies as milled_land_dependencies

    if required := milled_land_dependencies(program):
        return required
    schema = program.target_schema
    claimed = RELATIVE_TARGET_REANIMATION_MECHANIC in program.coverage
    if not claimed and not (
        isinstance(schema, Mapping) and schema.get("predicate") in MANA_VALUE_POWER_PREDICATES
        and any(effect.get("op") == REANIMATE_OPERATION for effect in program.effects)
    ):
        return ()
    from .backup_attack_triggers import attack_reanimate_nonland_runtime_dependencies
    if required := attack_reanimate_nonland_runtime_dependencies(program):
        return required
    from ..reanimation_entry_counters import CONDITIONAL_REANIMATION_COUNTER_VERSION

    conditional = (len(program.effects) == 1
        and program.effects[0].get("schema_version") == CONDITIONAL_REANIMATION_COUNTER_VERSION)
    if conditional:
        from .reanimation_entry_counters import reanimation_entry_counter_node_capabilities
        required = reanimation_entry_counter_node_capabilities(
            effects=program.effects, target_schema=schema, mechanic_ids=program.coverage,
        )
    else:
        required = relative_target_reanimation_node_capabilities(
            effects=program.effects, target_schema=schema, mechanics=program.coverage,
        )
    scope = relative_reanimation_scope(schema)
    attack_return = "trigger.attack.reanimate_creature_mv_le_source_power"
    if attack_return in getattr(program, "capability_dependencies", ()):
        if conditional or scope != "mandatory_creature" or program.event != "creature.attacks":
            raise ValueError("Attack reanimation requires one mandatory creature and no additional counters")
        required = (*required, attack_return) if required else ()
        conditional_attack = True
    else:
        conditional_attack = conditional
    expected_event = {
        "optional_permanent": "creature.attacks",
        "mandatory_creature": "creature.attacks" if conditional_attack else "step.begin",
        "another_creature": "creature.dies.self",
    }.get(scope)
    if not required or program.active_zone != "battlefield" or program.event != expected_event:
        raise ValueError("Relative reanimation requires its exact triggered source and graveyard target")
    if program.event == "creature.attacks" and program.event_condition != {"field": "card", "op": "eq", "value": "$source.ref"}:
        raise ValueError("Relative attack reanimation requires its own attack")
    return required


def ordered_graveyard_reanimation_node_capabilities(effects, target_schema):
    from .ordered_graveyard_reanimation import (
        ORDERED_GRAVEYARD_REANIMATION_CAPABILITY, validate_ordered_graveyard_reanimation,
    )

    if target_schema is not None or len(effects) != 1:
        return ()
    effect, = effects
    try:
        followup = validate_ordered_graveyard_reanimation(effect)
    except (KeyError, TypeError, ValueError):
        return ()
    return (
        ORDERED_GRAVEYARD_REANIMATION_CAPABILITY,
        "zone.graveyard.ordered_simultaneous_arrival",
        *battlefield_entry_followup_capabilities(followup),
    )


def ordered_graveyard_reanimation_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects
    from .ordered_graveyard_reanimation import (
        ORDERED_GRAVEYARD_REANIMATION_MECHANIC, is_ordered_graveyard_reanimation,
    )

    if (ORDERED_GRAVEYARD_REANIMATION_MECHANIC not in program.coverage
            and not any(is_ordered_graveyard_reanimation(effect) for effect in nested_effects(program.effects))):
        return ()
    required = ordered_graveyard_reanimation_node_capabilities(program.effects, program.target_schema)
    if (not required or program.event != "resolve" or program.active_zone != "stack"
            or program.event_condition is not None or program.cost_schema is not None or program.handlers):
        raise ValueError("Ordered graveyard return requires its exact untargeted resolving spell")
    return required


def _reanimation_followup_capabilities(effect, *, target_schema, mechanics):
    from ..reanimation_entry_counters import REANIMATION_ENTRY_COUNTER_MECHANIC
    from .reanimation_followup import (
        CONDITIONAL_ELF_WARRIORS_VERSION,
        FINALITY_SPIRIT_TARGET_SCHEMA,
        QUALITY_CAPABILITY,
        QUALITY_VERSION,
        REANIMATION_FINALITY_HASTE_VERSION,
        REANIMATION_FINALITY_SPIRIT_VERSION,
        ReturnedFinalitySpirit,
    )

    if effect.get("schema_version") == REANIMATION_FINALITY_SPIRIT_VERSION:
        from ..replacement.immutable import thaw_value

        if (
            thaw_value(target_schema) != FINALITY_SPIRIT_TARGET_SCHEMA
            or type((target_schema or {}).get("mana_value_max")) is not int
            or type((target_schema or {}).get("up_to")) is not int
            or not {FIXED_TARGET_REANIMATION_MECHANIC, "cr-115-targets"} <= mechanics
        ):
            return ()
        try:
            followup = validate_reanimation_followup(effect)
        except (ValueError, TypeError):
            return ()
        if not isinstance(followup, ReturnedFinalitySpirit):
            return ()
        return (
            FIXED_TARGET_REANIMATION_CAPABILITY,
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
            *battlefield_entry_followup_capabilities(followup),
        )

    if effect.get("schema_version") == CONDITIONAL_ELF_WARRIORS_VERSION:
        from ..replacement.immutable import thaw_value
        from .reanimation_entry_subtype import OWN_CREATURE_TARGET

        if (
            thaw_value(target_schema) != OWN_CREATURE_TARGET
            or type(target_schema.get("count")) is not int
            or not {FIXED_TARGET_REANIMATION_MECHANIC, "cr-115-targets"} <= mechanics
        ):
            return ()
        try:
            validate_reanimation_followup(effect)
        except (ValueError, TypeError):
            return ()
        return (
            FIXED_TARGET_REANIMATION_CAPABILITY,
            QUALITY_CAPABILITY,
            "target.revalidate_resolution",
            "token.creation.fixed_definition",
        )

    if effect.get("schema_version") == QUALITY_VERSION:
        from ..replacement.immutable import thaw_value
        from .reanimation_entry_subtype import TARGET

        if (thaw_value(target_schema) != {**TARGET, "owner_relation": "any"}
                or type(target_schema.get("count")) is not int
                or not {FIXED_TARGET_REANIMATION_MECHANIC, "cr-115-targets"} <= mechanics):
            return ()
        try:
            quality = validate_reanimation_followup(effect).quality
        except (ValueError, TypeError):
            return ()
        keywords = (("combat.attack.haste", "activation.tap_untap_cost.haste") if quality == "haste"
                    else ("permanent.indestructible.ordinary", "library.scry.fixed_controller"))
        return (FIXED_TARGET_REANIMATION_CAPABILITY, QUALITY_CAPABILITY, "target.revalidate_resolution",
                "continuous.resolution.fixed_keyword_zone_object", *keywords)

    special = effect.get("schema_version") == REANIMATION_FINALITY_HASTE_VERSION
    if not ({REANIMATION_FOLLOWUP_MECHANIC, REANIMATION_ENTRY_COUNTER_MECHANIC} & set(mechanics)
            if special else REANIMATION_FOLLOWUP_MECHANIC in mechanics):
        return ()
    try:
        followup = validate_reanimation_followup(effect)
    except (ValueError, TypeError):
        return ()
    if isinstance(followup, DelayedReanimationSacrifice):
        from ..replacement.immutable import FrozenMap, thaw_value

        if (thaw_value(FrozenMap(target_schema or {})) != followup.target_schema()
                or type(target_schema.get("count")) is not int):
            return ()
    elif isinstance(followup, ReanimationFinalityHaste):
        from ..replacement.immutable import FrozenMap
        from .reanimation_followup import saga_reanimation_target_schema
        from .announced_mana_value_target import (
            bind_announced_mana_value_limit, has_activation_saga_graveyard_mana_value_equality,
        )

        if has_activation_saga_graveyard_mana_value_equality(target_schema):
            try:
                target_schema = bind_announced_mana_value_limit(target_schema, 0, activation=True)
            except ValueError:
                return ()
        amount = (target_schema or {}).get("mana_value")
        if (type(amount) is not int or amount < 0
                or FrozenMap(target_schema) != FrozenMap(saga_reanimation_target_schema(amount))):
            return ()
    elif followup.exile_on_leave and (target_schema is None or "min" in target_schema):
        return ()
    base = {key: value for key, value in effect.items() if key not in {"schema_version", "followup"}}
    required = fixed_target_reanimation_node_capabilities(effects=(base,),
        target_schema=target_schema, mechanic_ids=mechanics)
    if not required:
        return ()
    return (*required, *((REANIMATION_FOLLOWUP_CAPABILITY,) if not special else ()),
            "target.revalidate_resolution", *battlefield_entry_followup_capabilities(followup))


__all__ = [
    "fixed_target_reanimation_covered_mechanics",
    "fixed_target_reanimation_node_capabilities",
]

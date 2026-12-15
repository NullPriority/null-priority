"""Exact owner-hand movement for the represented spell-or-permanent scopes."""

from collections.abc import Mapping

from ..replacement.immutable import thaw_value
from .effect_shape_walkers import contains_nested_key, nested_effects
from .modal_selection import OPTIONAL_CAST_TRIGGER_MODAL_CAPABILITY, optional_trigger_mode_capability


CAPABILITY = "zone.move.opponent_spell_or_nonland_owner_hand"
FIELD = "opponent_spell_or_nonland_return"
SUBJECT = "opponent-spell-or-nonland-permanent"
ENTRY_CAPABILITY = "zone.move.entry_spell_or_permanent_owner_hand"
ENTRY_FIELD = "entry_spell_or_permanent_return"
ENTRY_SUBJECT = "entry-spell-or-permanent"
SPELL_CAPABILITY = "zone.move.stack_spell_owner_hand"
SPELL_FIELD = "stack_spell_owner_hand_return"
SPELL_SUBJECT = "stack-spell"
SPELL_OR_CREATURE = "spell_or_battlefield_creature"


def spell_or_creature_schema():
    return {**entry_target_schema(), "predicate": SPELL_OR_CREATURE, "source_exclusion": True}


def spell_or_creature_effect():
    return {**spell_return_effect(), SPELL_FIELD: 2}
COPY_RETURN_FIELD = "copied_stack_spell_return"
OPPOSING_SPELL_CAPABILITY = "zone.move.other_controller_spell_owner_hand"
OPPOSING_SPELL_FIELD = "other_controller_spell_return"
OPPOSING_SPELL_SUBJECT = "other-controller-spell"
OWNER_HAND_RETURN_FIELDS = frozenset({FIELD, ENTRY_FIELD, SPELL_FIELD, OPPOSING_SPELL_FIELD, COPY_RETURN_FIELD})
REQUIREMENTS = (CAPABILITY, "zone.single_owner_move.fixed_destination",
                "target.revalidate_resolution", "zone.change.destination_replacement")


MIXED_ORDINAL_FIELD = "mixed_spell_or_nonland_owner_ordinal"
MIXED_ORDINAL_CAPABILITY = "zone.move.spell_or_nonland_owner_library_ordinal"
MIXED_ORDINAL_SUBJECT = "spell-or-nonland-permanent-owner-ordinal"


def mixed_ordinal_target_schema():
    return {"zones": ["stack", "battlefield"], "categories": ["spell", "permanent"],
            "types_none": ["land"], "count": 1, "source_exclusion": True}


def mixed_ordinal_effect():
    return {"op": "move", "card": "$target.0", "destination": "library", "position": 2, MIXED_ORDINAL_FIELD: 1}


def mixed_ordinal_capabilities(effect, schema):
    if (
        isinstance(schema, Mapping) and type(schema.get("count")) is int
        and type(effect.get("position")) is int and type(effect.get(MIXED_ORDINAL_FIELD)) is int
        and thaw_value(effect) == mixed_ordinal_effect()
        and thaw_value(schema) == mixed_ordinal_target_schema()
    ):
        return (MIXED_ORDINAL_CAPABILITY, *REQUIREMENTS[1:])
    return ()


def mixed_ordinal_program_dependencies(program):
    secondary = (program.target_schema, program.handlers, program.cost_schema, program.event_condition)
    if (MIXED_ORDINAL_CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, *secondary), MIXED_ORDINAL_FIELD)):
        return ()
    if ((program.event, program.active_zone) != ("resolve", "stack") or len(program.effects) != 1
            or program.handlers or program.cost_schema is not None or program.event_condition is not None
            or program.trigger_limit is not None or program.requires_arbiter
            or contains_nested_key(secondary, MIXED_ORDINAL_FIELD)):
        raise ValueError("Mixed ordinal movement requires its original single-target spell")
    required = mixed_ordinal_capabilities(program.effects[0], program.target_schema)
    if not required:
        raise ValueError("Mixed ordinal movement requires its closed spell-or-nonland target and second position")
    return required


def target_schema():
    return {"zones": ["stack", "battlefield"], "categories": ["spell", "permanent"],
            "types_none": ["land"], "controller": "opponent", "count": 1,
            "source_exclusion": True}


def effect():
    return {"op": "move", "card": "$target.0", "destination": "hand", FIELD: 1}


def entry_target_schema():
    return {"zones":["stack", "battlefield"], "categories":["spell", "permanent"], "count":1}


def entry_effect():
    return {"op":"move", "card":"$target.0", "destination":"hand", ENTRY_FIELD:1}


def spell_return_target_schema():
    return {"zones": ["stack"], "categories": ["spell"], "count": 1}


def spell_return_effect():
    return {"op": "move", "card": "$target.0", "destination": "hand", SPELL_FIELD: 1}


def copy_and_return_spell_effects():
    from ..stack_spell_copy_model import FixedStackSpellCopySpec

    return (*FixedStackSpellCopySpec().effects,
            {"op": "move", "card": "$target.0", "destination": "hand", COPY_RETURN_FIELD: 1})


def copy_and_return_spell_capabilities(effects, schema):
    from ..stack_spell_copy_model import FixedStackSpellCopySpec, STACK_SPELL_COPY_CAPABILITY

    if (not isinstance(schema, Mapping) or len(effects) != 2 or not isinstance(effects[1], Mapping)
            or type(effects[1].get(COPY_RETURN_FIELD)) is not int
            or tuple(thaw_value(effect) for effect in effects) != copy_and_return_spell_effects()
            or type(schema.get("count")) is not int
            or thaw_value(schema) != FixedStackSpellCopySpec().target_schema):
        return ()
    return (STACK_SPELL_COPY_CAPABILITY, *REQUIREMENTS[1:])


def spell_target_schema():
    return {"zones": ["stack"], "categories": ["spell"], "controller": "opponent",
            "source_exclusion": True, "count": 1}


def spell_effect():
    return {"op": "move", "card": "$target.0", "destination": "hand", OPPOSING_SPELL_FIELD: 1}


def opponent_spell_or_permanent_return_capabilities(instruction, schema):
    if (type(instruction.get(SPELL_FIELD)) is int and thaw_value(instruction) == spell_or_creature_effect()
            and isinstance(schema, Mapping) and thaw_value(schema) == spell_or_creature_schema()
            and type(schema["count"]) is int and schema.get("source_exclusion") is True):
        return (SPELL_CAPABILITY, *REQUIREMENTS[1:])
    if (type(instruction.get(SPELL_FIELD)) is int and thaw_value(instruction) == spell_return_effect()
            and thaw_value(schema) == spell_return_target_schema()):
        return (SPELL_CAPABILITY, *REQUIREMENTS[1:])
    if (type(instruction.get(OPPOSING_SPELL_FIELD)) is int and thaw_value(instruction) == spell_effect()
            and thaw_value(schema) == spell_target_schema()):
        return (OPPOSING_SPELL_CAPABILITY, *REQUIREMENTS[1:])
    if (type(instruction.get(ENTRY_FIELD)) is int and thaw_value(instruction) == entry_effect()
            and thaw_value(schema) == entry_target_schema()):
        return (ENTRY_CAPABILITY, *REQUIREMENTS[1:])
    if (type(instruction.get(FIELD)) is int and thaw_value(instruction) == effect()
            and thaw_value(schema) == target_schema()):
        return REQUIREMENTS
    return ()


def _closed_spell_mode(mode):
    if not isinstance(mode, Mapping):
        return None
    effects, groups = mode.get("effects"), mode.get("groups")
    if (not isinstance(effects, (list, tuple)) or len(effects) != 1 or not isinstance(effects[0], Mapping)
            or not isinstance(groups, (list, tuple)) or len(groups) != 1 or not isinstance(groups[0], Mapping)):
        return None
    effect = effects[0]
    group = {key: value for key, value in groups[0].items() if key != "id"}
    if OPPOSING_SPELL_FIELD in effect and opponent_spell_or_permanent_return_capabilities(effect, group):
        return effect
    return None


def _modal_spell_return_dependencies(program):
    schema = program.target_schema
    marked = tuple(row for row in nested_effects((program.effects, program.handlers, schema)) if OPPOSING_SPELL_FIELD in row)
    if not marked and OPPOSING_SPELL_CAPABILITY not in program.capability_dependencies:
        return ()
    if optional_trigger_mode_capability(schema) != OPTIONAL_CAST_TRIGGER_MODAL_CAPABILITY:
        raise ValueError("The targeted spell return requires an optional single mode")
    represented = tuple(
        effect for mode in schema["modes"].values() if (effect := _closed_spell_mode(mode)) is not None
    )
    if not marked or marked != represented:
        raise ValueError("The targeted spell return requires an independently closed modal branch")
    return (OPPOSING_SPELL_CAPABILITY, *REQUIREMENTS[1:])


def modal_spell_or_creature_group(schema):
    if not isinstance(schema, Mapping) or set(schema) != {"mode_count", "min_modes", "max_modes", "modes"}:
        return None
    modes = schema["modes"]
    if not isinstance(modes, Mapping):
        return None
    for name, mode in modes.items():
        if not isinstance(mode, Mapping) or not isinstance(name, str):
            continue
        group = name + "_target_1"
        if (thaw_value(mode.get("effects")) == [spell_or_creature_effect()]
                and thaw_value(mode.get("groups")) == [{**spell_or_creature_schema(), "id": group}]):
            return name, group
    return None


def opponent_spell_or_permanent_return_runtime_dependencies(program):
    if required := mixed_ordinal_program_dependencies(program):
        return required
    modal_required = _modal_spell_return_dependencies(program)
    fields = {FIELD, ENTRY_FIELD, SPELL_FIELD, COPY_RETURN_FIELD}
    marked = tuple(row for row in nested_effects((program.effects, program.handlers, program.target_schema))
                   if fields.intersection(row))
    if any(COPY_RETURN_FIELD in row for row in marked):
        required = copy_and_return_spell_capabilities(program.effects, program.target_schema)
        if (not required or (program.event, program.active_zone) != ("resolve", "stack")
                or program.handlers or program.event_condition is not None or program.cost_schema is not None):
            raise ValueError("Copy and return requires its exact spell target and ordered results")
        return required
    if not marked and not {CAPABILITY, ENTRY_CAPABILITY, SPELL_CAPABILITY}.intersection(program.capability_dependencies):
        return modal_required
    if (len(marked) == 1 and marked[0].get(SPELL_FIELD) == 2 and not program.effects
            and not program.handlers and program.cost_schema is None and program.event_condition is None
            and (program.event, program.active_zone) == ("resolve", "stack") and program.ability_id.startswith("spell:")
            and program.trigger_limit is None and modal_spell_or_creature_group(program.target_schema)):
        from .modal_node_capabilities import modal_schema_runtime_dependencies

        # Each mode owns its local target group and resolves only its selected effects.
        required = modal_schema_runtime_dependencies(program.target_schema)
        if SPELL_CAPABILITY not in required:
            raise ValueError("A modal return must retain its branch-local spell or creature target")
        return required
    from_entry = len(marked) == 1 and ENTRY_FIELD in marked[0]
    event, zone = ("permanent.enter.self", "battlefield") if from_entry else ("resolve", "stack")
    effects = tuple(program.effects)
    trailing_draw = {"op": "draw", "player": "$controller", "count": 1, "private": True}
    if len(marked) == 1 and SPELL_FIELD in marked[0] and len(effects) == 2:
        if marked[0][SPELL_FIELD] != 1:
            raise ValueError("Mixed creature or spell movement has no trailing draw")
        if (thaw_value(effects[1]) != trailing_draw or type(effects[1].get("count")) is not int
                or effects[1].get("private") is not True):
            raise ValueError("Stack spell return supports only its independent ordinary draw follower")
        effects = effects[:1]
    if (len(marked) != 1 or effects != marked or program.handlers or program.event != event
            or program.active_zone != zone or from_entry and program.event_condition is not None):
        raise ValueError("Spell-or-permanent return requires its exact spell or entry event")
    required = opponent_spell_or_permanent_return_capabilities(marked[0], program.target_schema)
    if not required:
        raise ValueError("Spell-or-permanent return requires its exact single target scope")
    if SPELL_FIELD in marked[0]:
        if program.cost_schema is not None or program.event_condition is not None:
            raise ValueError("Stack spell return requires its original unconditioned spell body")
        if len(program.effects) == 2:
            return (*required, "zone.draw.library_to_hand")
    return required

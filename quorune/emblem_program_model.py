from __future__ import annotations

"""Closed immutable references to independently compiled emblem abilities."""

from dataclasses import dataclass
from typing import Any, Mapping

from .received_damage_model import FIXED_DAMAGE_REMAINDER_CAPABILITY, is_command_fixed_damage_remainder
from .rules.turn_cast_grant_model import (
    COMMAND_GRAVEYARD_CAST_CAPABILITY, COMMAND_GRAVEYARD_CAST_HANDLER, TURN_CAST_GRANT_EVENT,
)

EMBLEM_PROGRAM_CAPABILITY = 'object.emblem.compiled_abilities'
EMBLEM_THEN_LAND_SEARCH_CAPABILITY = "activation.loyalty.emblem_then_land_search"
EMBLEM_THEN_LAND_SEARCH_MECHANIC = "emblem-then-tapped-land-type-search"
EMBLEM_RECOVERY_HAND_SIZE_CAPABILITY = "object.emblem.recovery_and_no_maximum_hand_size"
EMBLEM_CHILD_COVERAGE = 'compiled-emblem-child'
EMBLEM_PROGRAM_ANNOTATION = 'compiled_emblem_v1'
EMBLEM_LAND_MANA_CAPABILITY = "object.emblem.controlled_land_subtype_mana"
EMBLEM_LAND_MANA_COVERAGE = "command-emblem-controlled-land-mana"


@dataclass(frozen=True, slots=True)
class EmblemAbilityProgram:
    semantic_key: str
    kind: str
    event: str
    text: str
    capabilities: tuple[str, ...]

    def __post_init__(self):
        if any(type(value) is not str or not value.strip() or value != value.strip()
               for value in (self.semantic_key, self.event, self.text)):
            raise ValueError('An emblem ability requires canonical program, event and display text')
        if (not isinstance(self.capabilities, tuple) or not self.capabilities
                or any(type(value) is not str or not value for value in self.capabilities)
                or tuple(sorted(set(self.capabilities))) != self.capabilities):
            raise ValueError('Emblem ability capabilities must be canonical and nonempty')
        from .semantic_runtime.command_step_emblems import COMMAND_STEP_CAPABILITIES

        if self.event in COMMAND_STEP_CAPABILITIES:
            if self.kind != "static" or COMMAND_STEP_CAPABILITIES[self.event] not in self.capabilities:
                raise ValueError("An emblem turn-step child requires its exact static command authority")
        elif self.event == TURN_CAST_GRANT_EVENT:
            if self.kind != 'static' or COMMAND_GRAVEYARD_CAST_CAPABILITY not in self.capabilities:
                raise ValueError('An emblem cast child requires exact static command authority')
        elif self.event == 'damage':
            if self.kind != 'static' or FIXED_DAMAGE_REMAINDER_CAPABILITY not in self.capabilities:
                raise ValueError('An emblem damage child requires exact command prevention authority')
        elif (self.kind not in {'static', 'triggered'}
              or (self.kind == 'static') != (self.event == 'characteristics.evaluate')):
            raise ValueError('The emblem ability source owner is unsupported')

    def to_dict(self):
        return {'semantic_key': self.semantic_key, 'kind': self.kind, 'event': self.event,
                'text': self.text, 'capabilities': list(self.capabilities)}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {'semantic_key', 'kind', 'event', 'text', 'capabilities'}
                or not isinstance(value['capabilities'], (list, tuple))):
            raise ValueError('An emblem ability has a closed program-reference schema')
        return cls(**{**value, 'capabilities': tuple(value['capabilities'])})


@dataclass(frozen=True, slots=True)
class CompiledEmblemSpec:
    oracle_id: str
    abilities: tuple[EmblemAbilityProgram, ...]
    schema_version: int = 1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError('Unsupported compiled emblem version')
        if type(self.oracle_id) is not str or not self.oracle_id or self.oracle_id != self.oracle_id.strip():
            raise ValueError('An emblem requires its creating Oracle source identity')
        if (not isinstance(self.abilities, tuple) or not 1 <= len(self.abilities) <= 4
                or any(not isinstance(value, EmblemAbilityProgram) for value in self.abilities)
                or len({value.semantic_key for value in self.abilities}) != len(self.abilities)):
            raise ValueError('An emblem requires distinct closed ability programs')

    @property
    def capabilities(self):
        return tuple(sorted({'object.emblem.creation', EMBLEM_PROGRAM_CAPABILITY,
                             *(cap for ability in self.abilities for cap in ability.capabilities)}))

    def to_dict(self):
        return {'schema_version': self.schema_version, 'oracle_id': self.oracle_id,
                'abilities': [ability.to_dict() for ability in self.abilities]}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {'schema_version', 'oracle_id', 'abilities'}
                or not isinstance(value['abilities'], (list, tuple))):
            raise ValueError('Compiled emblems have a closed schema')
        return cls(oracle_id=value['oracle_id'], schema_version=value['schema_version'],
                   abilities=tuple(EmblemAbilityProgram.from_dict(row) for row in value['abilities']))


def compiled_emblem_effect_dependencies(effect):
    if not isinstance(effect, Mapping) or effect.get('op') != 'create_compiled_emblem':
        return ()
    if set(effect) != {'op', 'controller', 'emblem'} or effect['controller'] != '$controller':
        raise ValueError('Compiled emblem creation requires the resolving controller')
    return CompiledEmblemSpec.from_dict(effect['emblem']).capabilities


def _emblem_land_mana_dependencies(program):
    """Admit the command provider and its exact typed battlefield mana fragment."""
    if (EMBLEM_LAND_MANA_COVERAGE not in program.coverage
            and EMBLEM_LAND_MANA_CAPABILITY not in program.capability_dependencies):
        return ()
    # The parent retains the child's capability in its creation specification.
    if program.active_zone != "command" and EMBLEM_LAND_MANA_COVERAGE not in program.coverage:
        return ()
    from .basic_land_types import BASIC_LAND_MANA
    from .granted_activation_model import GrantedActivatedAbilitySpec
    from .object_predicate import ObjectQuerySpec
    from .replacement.immutable import thaw_value
    from .semantic_runtime.continuous_components import FixedQueryAbilityGrantHandler

    if (program.active_zone != "command" or program.event != "characteristics.evaluate"
            or program.effects or len(program.handlers) != 1 or program.target_schema is not None
            or program.event_condition is not None or EMBLEM_LAND_MANA_COVERAGE not in program.coverage):
        raise ValueError("A land-mana emblem needs one exact command characteristic grant")
    grant = FixedQueryAbilityGrantHandler().validate(thaw_value(program.handlers[0]))
    subtype, = grant.predicate.subtypes_all
    if (subtype not in BASIC_LAND_MANA or grant.predicate != ObjectQuerySpec(
                zones=("battlefield",), types_all=("land",), subtypes_all=(subtype,))
            or grant.target_controller != "source_controller" or grant.exclude_source or grant.abilities
            or len(grant.fragments) != 1 or not isinstance(grant.fragments[0], GrantedActivatedAbilitySpec)):
        raise ValueError("The emblem may grant its mana ability only to controlled lands of the named basic subtype")
    fragment, = grant.fragments
    if (fragment.semantic_key != f"{program.oracle_id}:{fragment.ability_id}"
            or len(fragment.fixed_mana_outputs) != 1 or len(fragment.fixed_mana_outputs[0]) != 1
            or not 1 <= fragment.fixed_mana_outputs[0][0][1] <= 4
            or fragment != GrantedActivatedAbilitySpec(
                fragment.ability_id, fragment.semantic_key, "{T}", fragment.effect_text,
                tap_source=True, mana_ability=True, fixed_mana_outputs=fragment.fixed_mana_outputs)):
        raise ValueError("The emblem must grant one fixed tap-only mana ability")
    return (EMBLEM_LAND_MANA_CAPABILITY, "continuous.ability.fixed_query_grant")


def has_recovery_hand_size_emblem_reference(value):
    abilities = value.get("abilities") if isinstance(value, Mapping) else None
    return isinstance(abilities, (list, tuple)) and any(
        isinstance(ability, Mapping) and isinstance(ability.get("capabilities"), (list, tuple))
        and EMBLEM_RECOVERY_HAND_SIZE_CAPABILITY in ability["capabilities"]
        for ability in abilities
    )


def is_recovery_hand_size_emblem_creation(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == "create_compiled_emblem"
            and has_recovery_hand_size_emblem_reference(effect.get("emblem")))


def is_exact_permanent_recovery_for_emblem(effect):
    from .external_entry_state_model import PERMANENT_CARD_TYPES
    from .object_predicate import ObjectQuerySpec
    from .public_zone_moves import (
        PublicZoneDestination, PublicZoneMoveSetSpec, PublicZoneOrigin, PublicZoneRelationAxis,
        PublicZoneSeatRelation,
    )
    from .replacement.immutable import FrozenMap

    if (not isinstance(effect, Mapping) or set(effect) != {"op", "source", "set"}
            or effect.get("op") != "move_public_zone_set" or effect["source"] != "$source"):
        return False
    expected = PublicZoneMoveSetSpec(
        query=ObjectQuerySpec(zones=("graveyard",), types_any=tuple(sorted(PERMANENT_CARD_TYPES)), token=False),
        origin=PublicZoneOrigin.GRAVEYARD, destination=PublicZoneDestination.OWNER_HAND,
        relation_axis=PublicZoneRelationAxis.OWNER, seat_relation=PublicZoneSeatRelation.ACTOR,
        schema_version=2,
    )
    try:
        return PublicZoneMoveSetSpec.from_dict(effect["set"]) == expected and FrozenMap(effect["set"]) == FrozenMap(expected.to_dict())
    except (KeyError, TypeError, ValueError):
        return False


def recovery_hand_size_emblem_node_capabilities(effects, target_schema, mechanic_ids):
    from .maximum_hand_size import NO_MAXIMUM_HAND_SIZE_CAPABILITY_ID
    from .rules.fixed_effect_clause_shapes import FIXED_EFFECT_CLAUSE_SEQUENCE_CAPABILITY
    from .rules.public_zone_move_capability_shapes import fixed_public_zone_move_set_node_capabilities

    if (target_schema is not None or len(effects) != 2 or not is_exact_permanent_recovery_for_emblem(effects[0])
            or not is_recovery_hand_size_emblem_creation(effects[1])):
        return ()
    spec = CompiledEmblemSpec.from_dict(effects[1]["emblem"])
    if (len(spec.abilities) != 1 or spec.abilities[0].kind != "static" or spec.abilities[0].event != "characteristics.evaluate"
            or NO_MAXIMUM_HAND_SIZE_CAPABILITY_ID not in spec.abilities[0].capabilities):
        return ()
    recovery = fixed_public_zone_move_set_node_capabilities(
        effects=effects[:1], target_schema=None, mechanic_ids=mechanic_ids,
    )
    creation = compiled_emblem_effect_dependencies(effects[1])
    if not recovery or EMBLEM_RECOVERY_HAND_SIZE_CAPABILITY not in creation:
        return ()
    return tuple(sorted({*recovery, *creation, FIXED_EFFECT_CLAUSE_SEQUENCE_CAPABILITY}))


def command_no_maximum_emblem_dependencies(program):
    from .maximum_hand_size import NO_MAXIMUM_HAND_SIZE_CAPABILITY_ID, no_maximum_hand_size_handler_descriptor
    from .replacement.immutable import FrozenMap

    if EMBLEM_RECOVERY_HAND_SIZE_CAPABILITY not in program.capability_dependencies:
        return ()
    if (program.active_zone != "command" or program.event != "characteristics.evaluate"
            or program.provenance.get("granted_only") is not True or EMBLEM_CHILD_COVERAGE not in program.coverage
            or program.effects or program.cost_schema is not None or program.target_schema is not None
            or program.event_condition is not None or program.trigger_limit is not None or len(program.handlers) != 1):
        raise ValueError("Command hand-size authority requires its original standalone static emblem child")
    handler, = program.handlers
    if (FrozenMap(handler) != FrozenMap(no_maximum_hand_size_handler_descriptor())
            or type(handler.get("schema_version")) is not int or type(handler["spec"].get("schema_version")) is not int):
        raise ValueError("Command hand-size authority applies only to its exact controller no-maximum component")
    return (EMBLEM_RECOVERY_HAND_SIZE_CAPABILITY, NO_MAXIMUM_HAND_SIZE_CAPABILITY_ID, EMBLEM_PROGRAM_CAPABILITY)


def _recovery_hand_size_emblem_parent_dependencies(program):
    from .rules.loyalty_spell_results import loyalty_result_cost_is_closed
    from .semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    required = recovery_hand_size_emblem_node_capabilities(program.effects, program.target_schema, program.coverage)
    cost = (program.cost_schema or {}).get("loyalty_delta")
    if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
            or type(cost) is not int or cost >= 0 or not loyalty_result_cost_is_closed(program.cost_schema, cost)
            or len(program.handlers) != 1 or program.event_condition is not None
            or program.trigger_limit is not None or program.provenance.get("granted_only") is True
            or CompiledEmblemSpec.from_dict(program.effects[1]["emblem"]).oracle_id != program.oracle_id):
        raise ValueError("Recovery and a hand-size emblem require the original negative-loyalty activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.mana_ability or ability.builtin_semantic_key != program.key
            or ability.loyalty_delta != cost or ability.zones != ("battlefield",)):
        raise ValueError("Recovery and a hand-size emblem lost their paid loyalty source")
    return required


def compiled_emblem_runtime_dependencies(program):
    from .delayed_object_model import (
        ARTIFACT_GRAVEYARD_RETURN_DEPENDENCIES, ARTIFACT_GRAVEYARD_RETURN_EVENT,
        artifact_graveyard_return_condition, artifact_graveyard_return_effect, is_artifact_graveyard_return,
        validate_artifact_graveyard_return,
    )

    from .rules.emblem_cast_target_control import emblem_cast_target_control_dependencies
    from .rules.effect_shape_walkers import nested_effects
    from .semantic_runtime.command_step_emblems import command_step_program_dependencies

    required = {
        *emblem_cast_target_control_dependencies(program), *command_step_program_dependencies(program),
        *_emblem_land_mana_dependencies(program),
    }
    def visit(value):
        if isinstance(value, Mapping):
            required.update(compiled_emblem_effect_dependencies(value))
            if is_artifact_graveyard_return(value):
                validate_artifact_graveyard_return(value, compiled=True)
                if (program.event != ARTIFACT_GRAVEYARD_RETURN_EVENT
                        or program.event_condition != artifact_graveyard_return_condition()
                        or program.target_schema is not None or program.handlers
                        or tuple(program.effects) != (artifact_graveyard_return_effect(),)
                        or EMBLEM_CHILD_COVERAGE not in program.coverage):
                    raise ValueError("Delayed artifact return requires its exact command-zone subscription")
                required.update(ARTIFACT_GRAVEYARD_RETURN_DEPENDENCIES)
            for child in value.values():
                visit(child)
        elif isinstance(value, (list, tuple)):
            for child in value:
                visit(child)
    visit(program.effects)
    if any(is_recovery_hand_size_emblem_creation(effect) for effect in nested_effects(program.effects)):
        required.update(_recovery_hand_size_emblem_parent_dependencies(program))
    elif EMBLEM_RECOVERY_HAND_SIZE_CAPABILITY in program.capability_dependencies:
        required.update(command_no_maximum_emblem_dependencies(program))
    if EMBLEM_THEN_LAND_SEARCH_MECHANIC in program.coverage or EMBLEM_THEN_LAND_SEARCH_CAPABILITY in program.capability_dependencies:
        cost = (program.cost_schema or {}).get("loyalty_delta")
        continuation = compiled_emblem_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        if ((program.event, program.active_zone) != ("activate", "battlefield")
                or type(cost) is not int or cost >= 0 or len(program.handlers) != 1 or program.event_condition is not None
                or EMBLEM_THEN_LAND_SEARCH_CAPABILITY not in continuation
                or CompiledEmblemSpec.from_dict(program.effects[0]["emblem"]).oracle_id != program.oracle_id):
            raise ValueError("An emblem then a tapped land search requires its original loyalty activation")
        from .semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

        ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
        if ability.mana_ability or ability.builtin_semantic_key != program.key or ability.loyalty_delta != cost:
            raise ValueError("An emblem then a tapped land search must use its own paid loyalty activation")
        required.update(continuation)
    command_cast = program.active_zone == 'command' and program.event == TURN_CAST_GRANT_EVENT
    if command_cast:
        if not program.handlers or any(h.get('handler_id') != COMMAND_GRAVEYARD_CAST_HANDLER for h in program.handlers):
            raise ValueError('A command cast child must carry the closed graveyard grant handler')
        required.add(COMMAND_GRAVEYARD_CAST_CAPABILITY)
    command_static = (program.active_zone == 'command' and program.provenance.get('granted_only') is True
                      and program.event == 'characteristics.evaluate')
    command_prevention = program.active_zone == 'command' and program.event == 'damage'
    if command_prevention:
        if (len(program.handlers) != 1 or program.effects or program.target_schema is not None
                or not is_command_fixed_damage_remainder(program.handlers[0])):
            raise ValueError('A command damage child requires the fixed controller-and-planeswalker component')
        required.add(FIXED_DAMAGE_REMAINDER_CAPABILITY)
    if EMBLEM_CHILD_COVERAGE in program.coverage or command_static or command_cast or command_prevention:
        if (program.active_zone != 'command' or program.provenance.get('granted_only') is not True
                or program.cost_schema is not None or EMBLEM_CHILD_COVERAGE not in program.coverage):
            raise ValueError('An emblem child must be a command-zone-only ability')
        required.add(EMBLEM_PROGRAM_CAPABILITY)
    return tuple(sorted(required))


def compiled_emblem_node_capabilities(*, effects, target_schema, mechanic_ids):
    from .library_search_model import ANY_NUMBER_TAPPED_LAND_TYPE_VERSION, counted_search_bound_dependencies

    if target_schema is not None or not effects:
        return ()
    try:
        if any(is_recovery_hand_size_emblem_creation(effect) for effect in effects):
            return recovery_hand_size_emblem_node_capabilities(effects, target_schema, mechanic_ids)
        emblem = compiled_emblem_effect_dependencies(effects[0])
        if len(effects) == 1:
            return emblem
        if (len(effects) == 2 and emblem and EMBLEM_THEN_LAND_SEARCH_MECHANIC in mechanic_ids
                and effects[1].get("schema_version") == ANY_NUMBER_TAPPED_LAND_TYPE_VERSION):
            return (*emblem, *counted_search_bound_dependencies(effects[1]), EMBLEM_THEN_LAND_SEARCH_CAPABILITY)
    except (TypeError, ValueError, KeyError):
        return ()
    return ()


def is_closed_compiled_emblem_program(program):
    required = compiled_emblem_node_capabilities(effects=program.effects,
        target_schema=program.target_schema, mechanic_ids=program.coverage)
    if not required or not set(required) <= set(program.capability_dependencies):
        return False
    if EMBLEM_RECOVERY_HAND_SIZE_CAPABILITY in required:
        try:
            return bool(_recovery_hand_size_emblem_parent_dependencies(program))
        except (TypeError, ValueError, KeyError):
            return False
    return CompiledEmblemSpec.from_dict(program.effects[0]['emblem']).oracle_id == program.oracle_id

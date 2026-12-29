from __future__ import annotations

"""Closed immutable references to independently compiled emblem abilities."""

from dataclasses import dataclass
from typing import Any, Mapping

from .native_rules import native
from .received_damage_model import FIXED_DAMAGE_REMAINDER_CAPABILITY, is_command_fixed_damage_remainder
from .rules.turn_cast_grant_model import (
    COMMAND_GRAVEYARD_CAST_CAPABILITY, COMMAND_GRAVEYARD_CAST_HANDLER, TURN_CAST_GRANT_EVENT,
)

EMBLEM_PROGRAM_CAPABILITY = 'object.emblem.compiled_abilities'
EMBLEM_THEN_LAND_SEARCH_CAPABILITY = "activation.loyalty.emblem_then_land_search"
EMBLEM_THEN_LAND_SEARCH_MECHANIC = "emblem-then-tapped-land-type-search"
EMBLEM_CHILD_COVERAGE = 'compiled-emblem-child'
EMBLEM_PROGRAM_ANNOTATION = 'compiled_emblem_v1'
EMBLEM_LAND_MANA_CAPABILITY = "object.emblem.controlled_land_subtype_mana"
EMBLEM_LAND_MANA_COVERAGE = "command-emblem-controlled-land-mana"
DRAW_THEN_EMBLEM_MECHANIC = "fixed-draw-then-command-emblem"
DRAW_THEN_EMBLEM_CAPABILITY = "activation.loyalty.draw_then_command_emblem"
OPPONENT_DRAW_LOSS_EMBLEM_CAPABILITY = "object.emblem.opponent_draw_loss"
OPPONENT_DRAW_LOSS_EMBLEM_FIELD = "opponent_draw_loss_emblem_version"
OPPONENT_DRAW_LOSS_CHILD_CAPABILITIES = (
    OPPONENT_DRAW_LOSS_EMBLEM_CAPABILITY, "life.change.effect", "trigger.event.normalized_card_draw",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
)
EACH_OPPONENT_UPKEEP_DAMAGE_EMBLEM_CAPABILITY = "object.emblem.each_opponent_upkeep_damage"
EACH_OPPONENT_UPKEEP_DAMAGE_EMBLEM_FIELD = "each_opponent_upkeep_damage_emblem_version"
EACH_OPPONENT_UPKEEP_DAMAGE_CHILD_CAPABILITIES = (
    EACH_OPPONENT_UPKEEP_DAMAGE_EMBLEM_CAPABILITY,
    "damage.amount.positive",
    "damage.result.player_life",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)


def each_opponent_upkeep_damage_emblem_child_effect():
    return {"op": "damage", "source": "$source", "target": "$controller", "amount": 1}


def uses_each_opponent_upkeep_damage_emblem(effect):
    return isinstance(effect, Mapping) and EACH_OPPONENT_UPKEEP_DAMAGE_EMBLEM_FIELD in effect


def each_opponent_upkeep_damage_emblem_spec(effect, *, materialized=False):
    expected = {"op", "controller", "emblem", EACH_OPPONENT_UPKEEP_DAMAGE_EMBLEM_FIELD}
    if materialized:
        expected.add("recipients")
    if (set(effect) != expected or effect.get("op") != "create_compiled_emblem"
            or type(effect[EACH_OPPONENT_UPKEEP_DAMAGE_EMBLEM_FIELD]) is not int
            or effect[EACH_OPPONENT_UPKEEP_DAMAGE_EMBLEM_FIELD] != 1
            or effect.get("controller") != "$each_opponent"):
        raise ValueError("The each-opponent upkeep damage emblem has a closed schema")
    if materialized:
        recipients = effect.get("recipients")
        if (not isinstance(recipients, (list, tuple))
                or any(type(seat) is not str or not seat or seat.startswith("$") for seat in recipients)
                or len(set(recipients)) != len(recipients)):
            raise ValueError("The each-opponent emblem requires unique resolved opponent seats")
    spec = CompiledEmblemSpec.from_dict(effect["emblem"])
    if len(spec.abilities) != 1:
        raise ValueError("The each-opponent upkeep damage emblem requires one command trigger")
    ability = spec.abilities[0]
    if ((ability.kind, ability.event) != ("triggered", "step.begin")
            or set(ability.capabilities) != {EMBLEM_PROGRAM_CAPABILITY, *EACH_OPPONENT_UPKEEP_DAMAGE_CHILD_CAPABILITIES}):
        raise ValueError("The each-opponent upkeep damage emblem lost its original upkeep trigger")
    return spec


def opponent_draw_loss_emblem_target_schema():
    return {"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "opponent"}


def opponent_draw_loss_emblem_child_effect():
    return {"op": "lose_life", "player": "$controller", "amount": 2}


def uses_opponent_draw_loss_emblem(effect):
    return isinstance(effect, Mapping) and OPPONENT_DRAW_LOSS_EMBLEM_FIELD in effect


def opponent_draw_loss_emblem_spec(effect, *, materialized=False):
    expected = {"op", "controller", "emblem", OPPONENT_DRAW_LOSS_EMBLEM_FIELD}
    controller = effect.get("controller")
    if (set(effect) != expected or effect.get("op") != "create_compiled_emblem"
            or type(effect[OPPONENT_DRAW_LOSS_EMBLEM_FIELD]) is not int
            or effect[OPPONENT_DRAW_LOSS_EMBLEM_FIELD] != 1
            or type(controller) is not str or not controller
            or materialized and controller.startswith("$")
            or not materialized and controller != "$target.0"):
        raise ValueError("The draw-loss emblem must belong to its exact targeted opponent")
    spec = CompiledEmblemSpec.from_dict(effect["emblem"])
    if len(spec.abilities) != 1:
        raise ValueError("The draw-loss emblem requires one command trigger")
    ability = spec.abilities[0]
    if ((ability.kind, ability.event) != ("triggered", "card.drawn")
            or set(ability.capabilities) != {EMBLEM_PROGRAM_CAPABILITY, *OPPONENT_DRAW_LOSS_CHILD_CAPABILITIES}):
        raise ValueError("The draw-loss emblem lost its original committed-draw subscription")
    return spec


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
        elif self.event == 'activate':
            if self.kind != 'activated' or 'object.emblem.sacrifice_power_life_draw' not in self.capabilities:
                raise ValueError('An emblem activated child requires exact command activation authority')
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
    if uses_opponent_draw_loss_emblem(effect):
        return (*opponent_draw_loss_emblem_spec(effect).capabilities, "target.revalidate_resolution")
    if uses_each_opponent_upkeep_damage_emblem(effect):
        return each_opponent_upkeep_damage_emblem_spec(effect).capabilities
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


def command_storm_program_dependencies(program):
    from .semantic_runtime.command_storm_grants import (
        COMMAND_STORM_CAPABILITY, COMMAND_STORM_COVERAGE, COMMAND_STORM_HANDLER, CommandStormGrantHandler,
    )

    marked = COMMAND_STORM_COVERAGE in program.coverage or any(
        descriptor.get("handler_id") == COMMAND_STORM_HANDLER for descriptor in program.handlers
    )
    if not marked:
        return ()
    if not native.valid_command_storm_program(program) or COMMAND_STORM_COVERAGE not in program.coverage:
        raise ValueError("A command Storm grant requires the exact registered emblem ability")
    CommandStormGrantHandler().validate(program.handlers[0])
    return (COMMAND_STORM_CAPABILITY, EMBLEM_PROGRAM_CAPABILITY)


def _draw_then_emblem_capabilities(effects, target_schema):
    from .semantic_runtime.command_storm_grants import COMMAND_STORM_CAPABILITY

    if target_schema is not None or len(effects) != 2 or not native.fixed_controller_draw_before_emblem(effects[0]):
        return ()
    required = compiled_emblem_effect_dependencies(effects[1])
    if COMMAND_STORM_CAPABILITY not in required:
        return ()
    return (*required, DRAW_THEN_EMBLEM_CAPABILITY, "zone.draw.library_to_hand")


def compiled_emblem_runtime_dependencies(program):
    from .delayed_object_model import (
        ARTIFACT_GRAVEYARD_RETURN_DEPENDENCIES, ARTIFACT_GRAVEYARD_RETURN_EVENT,
        artifact_graveyard_return_condition, artifact_graveyard_return_effect, is_artifact_graveyard_return,
        validate_artifact_graveyard_return,
    )

    from .rules.emblem_cast_target_control import emblem_cast_target_control_dependencies
    from .semantic_runtime.command_step_emblems import command_step_program_dependencies

    required = {
        *emblem_cast_target_control_dependencies(program), *command_step_program_dependencies(program),
        *_emblem_land_mana_dependencies(program), *command_storm_program_dependencies(program),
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
    if any(uses_opponent_draw_loss_emblem(effect) for effect in program.effects):
        from .replacement.immutable import FrozenMap
        from .semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

        cost = (program.cost_schema or {}).get("loyalty_delta")
        if ((program.event, program.active_zone) != ("activate", "battlefield")
                or type(cost) is not int or cost != -8 or len(program.effects) != 1 or len(program.handlers) != 1
                or FrozenMap(program.target_schema or {}) != FrozenMap(opponent_draw_loss_emblem_target_schema())
                or type(program.target_schema.get("count")) is not int
                or program.event_condition is not None or program.trigger_limit is not None
                or opponent_draw_loss_emblem_spec(program.effects[0]).oracle_id != program.oracle_id):
            raise ValueError("The draw-loss emblem requires its exact targeted loyalty activation")
        ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
        if ability.mana_ability or ability.builtin_semantic_key != program.key or ability.loyalty_delta != cost:
            raise ValueError("The targeted emblem changed its original loyalty payment")
    if any(uses_each_opponent_upkeep_damage_emblem(effect) for effect in program.effects):
        from .semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

        cost = (program.cost_schema or {}).get("loyalty_delta")
        if ((program.event, program.active_zone) != ("activate", "battlefield")
                or type(cost) is not int or cost != 2 or len(program.effects) != 1 or len(program.handlers) != 1
                or program.target_schema is not None
                or program.event_condition is not None or program.trigger_limit is not None
                or each_opponent_upkeep_damage_emblem_spec(program.effects[0]).oracle_id != program.oracle_id):
            raise ValueError("The each-opponent upkeep damage emblem requires its exact +2 loyalty activation")
        ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
        if ability.mana_ability or ability.builtin_semantic_key != program.key or ability.loyalty_delta != cost:
            raise ValueError("The each-opponent emblem changed its original loyalty payment")
    if EACH_OPPONENT_UPKEEP_DAMAGE_EMBLEM_CAPABILITY in program.capability_dependencies and program.active_zone == "command":
        from .replacement.immutable import FrozenMap

        if (program.event != "step.begin" or program.handlers or program.target_schema is not None
                or program.trigger_limit is not None
                or tuple(map(FrozenMap, program.effects)) != (FrozenMap(each_opponent_upkeep_damage_emblem_child_effect()),)):
            raise ValueError("The opponent-owned upkeep damage emblem must deal 1 damage to its owner on upkeep")
        required.update(EACH_OPPONENT_UPKEEP_DAMAGE_CHILD_CAPABILITIES)
    if OPPONENT_DRAW_LOSS_EMBLEM_CAPABILITY in program.capability_dependencies and program.active_zone == "command":
        from .replacement.immutable import FrozenMap

        if (program.event != "card.drawn" or program.handlers or program.target_schema is not None
                or program.event_condition is not None or program.trigger_limit is not None
                or tuple(map(FrozenMap, program.effects)) != (FrozenMap(opponent_draw_loss_emblem_child_effect()),)
                or type(program.effects[0]["amount"]) is not int):
            raise ValueError("The opponent-owned emblem must lose its own life after any actual card draw")
        required.update(OPPONENT_DRAW_LOSS_CHILD_CAPABILITIES)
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
    if DRAW_THEN_EMBLEM_MECHANIC in program.coverage or DRAW_THEN_EMBLEM_CAPABILITY in program.capability_dependencies:
        from .semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

        ordered = _draw_then_emblem_capabilities(program.effects, program.target_schema)
        if (not ordered or not native.closed_draw_then_emblem_activation(program)
                or CompiledEmblemSpec.from_dict(program.effects[1]["emblem"]).oracle_id != program.oracle_id):
            raise ValueError("The draw then emblem sequence requires its exact untargeted loyalty activation")
        ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
        if ability.mana_ability or ability.builtin_semantic_key != program.key or ability.loyalty_delta != program.cost_schema["loyalty_delta"]:
            raise ValueError("The draw then emblem sequence changed its original loyalty payment")
        required.update(ordered)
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
    from .rules.sacrifice_power_emblem import is_closed as is_closed_sacrifice_power_emblem

    command_activated = (
        program.active_zone == 'command'
        and program.event == 'activate'
        and program.cost_schema is not None
        and is_closed_sacrifice_power_emblem(program)
    )
    if EMBLEM_CHILD_COVERAGE in program.coverage or command_static or command_cast or command_prevention:
        if (program.active_zone != 'command' or program.provenance.get('granted_only') is not True
                or (program.cost_schema is not None and not command_activated)
                or EMBLEM_CHILD_COVERAGE not in program.coverage):
            raise ValueError('An emblem child must be a command-zone-only ability')
        required.add(EMBLEM_PROGRAM_CAPABILITY)
    return tuple(sorted(required))


def compiled_emblem_node_capabilities(*, effects, target_schema, mechanic_ids):
    from .library_search_model import ANY_NUMBER_TAPPED_LAND_TYPE_VERSION, counted_search_bound_dependencies

    if not effects:
        return ()
    try:
        if len(effects) == 1 and uses_each_opponent_upkeep_damage_emblem(effects[0]):
            if target_schema is not None:
                return ()
            return compiled_emblem_effect_dependencies(effects[0])
        if len(effects) == 1 and uses_opponent_draw_loss_emblem(effects[0]):
            from .replacement.immutable import FrozenMap

            if (isinstance(target_schema, Mapping) and type(target_schema.get("count")) is int
                    and FrozenMap(target_schema) == FrozenMap(opponent_draw_loss_emblem_target_schema())):
                return compiled_emblem_effect_dependencies(effects[0])
            return ()
        if target_schema is not None:
            return ()
        if DRAW_THEN_EMBLEM_MECHANIC in mechanic_ids:
            return _draw_then_emblem_capabilities(effects, target_schema)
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
    index = 1 if DRAW_THEN_EMBLEM_MECHANIC in program.coverage else 0
    return CompiledEmblemSpec.from_dict(program.effects[index]['emblem']).oracle_id == program.oracle_id

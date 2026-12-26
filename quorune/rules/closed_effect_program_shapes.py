from __future__ import annotations

"""Capability closure for bounded programs of mandatory typed effects."""

from typing import Any, Iterable, Mapping, NamedTuple, Sequence

from ..compiler.closed_effect_programs import has_one_closed_target_slot, CLOSED_EFFECT_PROGRAM_TEMPLATE_ID
from .fixed_effect_clause_shapes import (
    _contains_target_reference,
    closed_effect_component_capabilities,
)
from ..fractional_quantity_model import HALF_QUANTITY_KIND
from .public_quantity_mana_shapes import fixed_then_named_graveyard_mana_capabilities
from ..linked_exile_return_model import LINKED_EXILE_RETURN_OPERATION
from ..replacement.immutable import thaw_value
from .bound_effect_program_shapes import (
    bound_effect_program_node_capabilities, has_target_controller_recipient, has_target_controller_search_role,
)


CLOSED_EFFECT_PROGRAM_MECHANIC = "closed-effect-program"
CLOSED_EFFECT_PROGRAM_CAPABILITY = (
    "resolution.effect_program.closed_components"
)


GROUPED_DESTROY_DRAW_TURN_CAPABILITY = "resolution.effect_program.grouped_destroy_draw_extra_turn"
ENTRY_DESTROY_MILL_TEMPLATE = "entry-optional-destruction-target-mill-v1"


def grouped_entry_destroy_mill_dependencies(effects, target_schema):
    """An omitted creature never changes the slot occupied by the mandatory player."""
    if (len(effects) != 2 or effects[0].get("op") != "destroy_targets"
            or effects[1].get("op") != "mill"):
        return ()
    from ..target_clause_binding import scope_clause_effect
    from ..util import stable_json
    from .fixed_homogeneous_target_set_capability_shapes import fixed_homogeneous_target_set_node_capabilities
    from .mill_capability_shapes import fixed_mill_node_capabilities

    creature = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"]}
    player = {"zones": ["player"], "categories": ["player"]}
    expected = {"groups": [
        {**creature, "id": "clause_0", "min": 0, "max": 1},
        {**player, "id": "clause_1", "min": 1, "max": 1},
    ]}
    destroy, mill = effects
    if (stable_json(thaw_value(target_schema)) != stable_json(expected)
            or destroy.get("cards") != "$target_group.clause_0"
            or mill.get("player") != "$target_group.clause_1.0"
            or type(mill.get("count")) is not int or mill["count"] != 3):
        return ()
    removal = fixed_homogeneous_target_set_node_capabilities(
        effects=(scope_clause_effect(destroy, 0, restore=True),), target_schema={**creature, "up_to": 1},
        mechanic_ids=("fixed-homogeneous-target-set", "cr-115-targets", "destroy"),
    )
    milling = fixed_mill_node_capabilities(
        effects=(scope_clause_effect(mill, 1, restore=True),), target_schema={**player, "count": 1},
        mechanic_ids=("mill", "cr-115-targets"),
    )
    if not removal or not milling:
        return ()
    return tuple(sorted({CLOSED_EFFECT_PROGRAM_CAPABILITY, *removal, *milling}))


def destroy_draw_turn_target_schema():
    from ..compiler.program_composition import _composed_target_schema

    return _composed_target_schema((
        {"zones": ["battlefield"], "categories": ["permanent"], "count": 1},
        {"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1},
    ))


def grouped_destroy_draw_turn_dependencies(effects, target_schema):
    from ..target_clause_binding import scope_clause_effect
    from ..util import stable_json

    if len(effects) != 3:
        return ()
    destroy, draw, turn = effects
    if (thaw_value(destroy) != {"op": "destroy", "card": "$target_group.clause_0.0"}
            or set(draw) != {"op", "player", "count", "private"} or draw["op"] != "draw"
            or draw["player"] != "$target_group.clause_1.0" or type(draw["count"]) is not int or draw["count"] < 1
            or draw["private"] is not True
            or thaw_value(turn) != {"op": "extra_turn", "player": "$controller", "source": "$source"}):
        return ()
    if stable_json(thaw_value(target_schema)) != stable_json(destroy_draw_turn_target_schema()):
        return ()
    destroy_schema = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1}
    draw_schema = {"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1}
    parts = (
        closed_effect_component_capabilities((scope_clause_effect(destroy, 0, restore=True),), target_schema=destroy_schema,
                                             mechanics={"destroy", "cr-115-targets"}),
        closed_effect_component_capabilities((scope_clause_effect(draw, 1, restore=True),), target_schema=draw_schema,
                                             mechanics={"cr-121-drawing-a-card", "cr-115-targets"}),
        closed_effect_component_capabilities((turn,), target_schema=None,
                                             mechanics={"fixed-extra-turn-after-current"}),
    )
    if any(not part for part in parts):
        return ()
    return tuple(sorted({CLOSED_EFFECT_PROGRAM_CAPABILITY, GROUPED_DESTROY_DRAW_TURN_CAPABILITY,
                         *(capability for part in parts for capability in part)}))


def _linked_exile_then_life_dependencies(effects, target_schema, mechanics):
    return _linked_exile_suffix_dependencies(effects, target_schema, mechanics, suffix_operation="life")


LINKED_EXILE_ENERGY_CAPABILITY = "resolution.effect_program.linked_exile_energy"


def _linked_exile_then_energy_dependencies(effects, target_schema, mechanics):
    if (
        len(effects) != 3
        or not all(isinstance(effect, Mapping) for effect in effects)
        or not isinstance(target_schema, Mapping)
    ):
        return ()
    exile, restore, gain = effects
    binding_id = exile.get("binding_id")
    if (
        exile.get("op") != LINKED_EXILE_RETURN_OPERATION
        or restore.get("op") != LINKED_EXILE_RETURN_OPERATION
        or exile.get("phase") != "exile"
        or restore.get("phase") != "return"
        or exile.get("cards") != "$targets"
        or not isinstance(binding_id, str)
        or not binding_id
        or restore.get("binding_id") != binding_id
        or thaw_value(exile.get("spec")) != thaw_value(restore.get("spec"))
        or set(gain) != {"op", "subjects", "counter", "amount", "source"}
        or gain.get("op") != "place_player_counters"
        or gain.get("subjects") != "controller"
        or gain.get("counter") != "energy"
        or type(gain.get("amount")) is not int
        or gain["amount"] <= 0
        or gain.get("source") != "$source"
    ):
        return ()
    from .linked_exile_return_shapes import linked_exile_return_node_capabilities
    from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

    linked = linked_exile_return_node_capabilities(
        effects=effects[:2], target_schema=target_schema, mechanic_ids=mechanics,
    )
    suffix = closed_effect_component_capabilities(effects[2:], target_schema=None, mechanics=mechanics)
    if not linked or not suffix:
        return ()
    predicate_schema = {**thaw_value(target_schema), "count": 1}
    predicate_schema.pop("up_to", None)
    return (
        *linked,
        *suffix,
        LINKED_EXILE_ENERGY_CAPABILITY,
        "target.revalidate_resolution",
        *direct_target_predicate_capabilities(predicate_schema),
    )


def _linked_exile_suffix_dependencies(effects, target_schema, mechanics, *, suffix_operation="create_token"):
    if (len(effects) != 3 or not isinstance(effects[0], Mapping) or not isinstance(effects[2], Mapping)
            or effects[0].get("op") != LINKED_EXILE_RETURN_OPERATION or effects[2].get("op") != suffix_operation):
        return ()
    from ..native_rules import native
    ZoneTransitionModel = native.ZoneTransitionModel

    if not ZoneTransitionModel.linked_return_suffix(effects, target_schema):
        return ()
    from .linked_exile_return_shapes import linked_exile_return_node_capabilities
    from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

    linked = linked_exile_return_node_capabilities(
        effects=effects[:2], target_schema=target_schema, mechanic_ids=mechanics,
    )
    suffix = closed_effect_component_capabilities(effects[2:], target_schema=None, mechanics=mechanics)
    if not linked or not suffix:
        return ()
    # The linked owner checks cardinality. The predicate owner reads the one-target domain.
    predicate_schema = {**thaw_value(target_schema), "count": 1}
    predicate_schema.pop("up_to", None)
    return (*linked, *suffix, "target.revalidate_resolution", *direct_target_predicate_capabilities(predicate_schema))


def closed_effect_program_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Own a bounded ordered program when every flattened effect is closed."""

    mechanics = {str(value).casefold() for value in mechanic_ids}
    from . import source_counter_token_threshold
    if source_counter_token_threshold.MECHANIC in mechanics:
        return source_counter_token_threshold.node_dependencies(effects, target_schema, mechanics)
    from .sequential_condition_shapes import sequential_condition_node_capabilities,SEQUENTIAL_CONDITION_MECHANIC
    if SEQUENTIAL_CONDITION_MECHANIC in mechanics:
        return sequential_condition_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics)
    if "bound-effect-program" in mechanics:
        return bound_effect_program_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    if (
        CLOSED_EFFECT_PROGRAM_MECHANIC not in mechanics
        or not 2 <= len(effects) <= 8
        or any(has_target_controller_recipient(effect) or has_target_controller_search_role(effect)
               for effect in effects)
    ):
        return ()
    named_mana = fixed_then_named_graveyard_mana_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
    )
    if named_mana:
        return (CLOSED_EFFECT_PROGRAM_CAPABILITY, *named_mana)
    if entry := grouped_entry_destroy_mill_dependencies(effects, target_schema):
        required = {"fixed-homogeneous-target-set", "cr-115-targets", "destroy", "mill",
                    "cr-603-handling-triggered-abilities", "trigger-event-normalized-zone-change"}
        return entry if required <= mechanics else ()
    grouped = grouped_destroy_draw_turn_dependencies(effects, target_schema)
    if grouped:
        return grouped
    target_effects = tuple(
        effect for effect in effects if _contains_target_reference(effect)
    )
    if target_schema is None:
        if target_effects:
            return ()
    elif not target_effects or not has_one_closed_target_slot(target_schema):
        return ()

    component_mechanics = mechanics - {CLOSED_EFFECT_PROGRAM_MECHANIC}
    dependencies = {CLOSED_EFFECT_PROGRAM_CAPABILITY}
    linked_suffix = (
        _linked_exile_then_life_dependencies(effects, target_schema, component_mechanics)
        or _linked_exile_then_energy_dependencies(effects, target_schema, component_mechanics)
        or _linked_exile_suffix_dependencies(effects, target_schema, component_mechanics)
    )
    if linked_suffix:
        return tuple(sorted(dependencies.union(linked_suffix)))
    if target_effects:
        for target_effect in target_effects:
            target_dependencies = closed_effect_component_capabilities((target_effect,),target_schema=target_schema,mechanics=component_mechanics)
            if not target_dependencies:return ()
            dependencies.update(target_dependencies)
    for effect in effects:
        if _contains_target_reference(effect):
            continue
        component = closed_effect_component_capabilities(
            (effect,),
            target_schema=None,
            mechanics=component_mechanics,
        )
        if not component:
            return ()
        dependencies.update(component)
    return tuple(sorted(dependencies))


def _ordered_body_runtime_dependencies(program, schema):
    from ..compiler.program_composition import composed_spell_family_runtime_dependencies
    from ..compiler.public_query_effect_amounts import public_query_amount_shape_context

    composed = composed_spell_family_runtime_dependencies(
        program, capability=CLOSED_EFFECT_PROGRAM_CAPABILITY, mechanic=CLOSED_EFFECT_PROGRAM_MECHANIC,
    )
    if composed is not None:
        if CLOSED_EFFECT_PROGRAM_CAPABILITY not in composed:
            raise ValueError("Composed ordered programs require the closed component owner")
        return composed

    effects = program.effects
    mechanics = set(program.coverage) | {CLOSED_EFFECT_PROGRAM_MECHANIC}
    grouped = grouped_destroy_draw_turn_dependencies(effects, schema)
    if grouped or GROUPED_DESTROY_DRAW_TURN_CAPABILITY in program.capability_dependencies:
        if (not grouped or (program.event, program.active_zone) != ("resolve", "stack")
                or program.cost_schema is not None or program.event_condition is not None or program.handlers):
            raise ValueError("The ordered destruction, draw and turn require independent ordinary spell targets")
        return grouped
    if effects and effects[-1].get("op") == "apply_if_public_condition":
        from .resolution_condition_shapes import RESOLUTION_CONDITION_MECHANIC, resolution_condition_node_capabilities

        owned = resolution_condition_node_capabilities(
            effects=effects, target_schema=schema,
            mechanic_ids=mechanics | {RESOLUTION_CONDITION_MECHANIC},
            cost_schema=getattr(program, "cost_schema", None),
        )
        if CLOSED_EFFECT_PROGRAM_CAPABILITY not in owned:
            raise ValueError("Conditional ordered programs require their complete prefix and branches")
        return owned

    suffix_dependencies = ()
    if any(effect.get("op") == "encode_cipher" for effect in effects):
        from ..cipher_model import CIPHER_CAPABILITY, CIPHER_HANDLER

        if (
            effects[-1] != {"op": "encode_cipher"}
            or getattr(program, "event", None) != "resolve"
            or getattr(program, "active_zone", None) != "stack"
            or sum(effect.get("op") == "encode_cipher" for effect in effects) != 1
            or not any(handler.get("handler_id") == CIPHER_HANDLER for handler in getattr(program, "handlers", ()))
        ):
            raise ValueError("Ordered Cipher programs require one terminal owned encoding instruction")
        effects = effects[:-1]
        suffix_dependencies = (CIPHER_CAPABILITY,)

    if not 2 <= len(effects) <= 8:
        raise ValueError("Closed ordered programs require two to eight effects")
    named_mana = fixed_then_named_graveyard_mana_capabilities(
        effects=effects, target_schema=schema, mechanic_ids=mechanics,
    )
    if named_mana:
        return tuple(sorted({CLOSED_EFFECT_PROGRAM_CAPABILITY, *named_mana, *suffix_dependencies}))
    if any(isinstance(value, Mapping) and value.get("kind") == HALF_QUANTITY_KIND
           for effect in effects for value in (effect.get("amount"), effect.get("count"))):
        owned = closed_effect_program_node_capabilities(
            effects=effects, target_schema=schema, mechanic_ids=program.coverage,
        )
        if not owned:
            raise ValueError("Ordered fractional effects require all closed result owners")
    else:
        context = public_query_amount_shape_context(effects, mechanics, target_schema=schema)
        if context is None:
            raise ValueError("Ordered programs require their validated amount shapes")
        effects, mechanics = context
        owned = closed_effect_program_node_capabilities(
            effects=effects, target_schema=schema, mechanic_ids=mechanics,
        )
        if not owned:
            raise ValueError("Ordered programs require every complete child owner")
    return tuple(sorted({*owned, *suffix_dependencies}))


class _DirectResolutionSpell(NamedTuple):
    template: str
    version_field: str
    mechanics: tuple[str, ...]
    spell_capability: str
    primitives: tuple[str, ...]
    handler_id: str
    family: str | None
    controller_field: bool
    handler_claims_spell: bool = False

    @property
    def dependencies(self):
        return (self.spell_capability, *self.primitives)


# Independent runtime contracts for one instruction on a resolving spell.
# Shared batch version fields and primitive capabilities are not ownership keys.
_DIRECT_RESOLUTIONS = {
    "p2_b2_02_nipton_lottery": _DirectResolutionSpell(
        "p2-b2-02-nipton-lottery-v1", "p2_b2_02_version",
        ("p2-b2-02", "cr-608-2c-resolution", "cr-701-8-destroy", "haste"),
        "spell.random.nipton_lottery_steal_untap_haste_wipe",
        ("permanent.destroy.effect", "permanent.untap.effect",
         "continuous.resolution.fixed_characteristics_until_end_of_turn"),
        "p2.b2_02.nipton-lottery.v1", "spell.random_control_and_wipe", controller_field=False,
    ),
    "p2_b3_05_traverse_eternity_draw": _DirectResolutionSpell(
        "p2-b3-05-traverse-eternity-resolve-v1", "p2_b3_05_version",
        ("p2-b3-05", "historic", "cr-121-1", "cr-202-3e", "cr-608-2c", "cr-608-2h", "cr-700-6"),
        "spell.traverse_eternity.draw_greatest_historic_mv", ("zone.draw.library_to_hand",),
        "p2.b3_05.historic_maximum_draw.v1", "zone.draw",
        controller_field=True, handler_claims_spell=True,
    ),
    "p2_b3_09_harsh_mercy_resolve": _DirectResolutionSpell(
        "p2-b3-09-harsh-mercy-resolve-v1", "p2_b3_09_version",
        ("p2-b3-09", "cr-101-4", "cr-205-3m", "cr-608-2c", "cr-701-8", "cr-701-19"),
        "spell.harsh_mercy.each_player_creature_type_destroy_no_regen",
        ("permanent.destroy.fixed_set", "permanent.destroy.regeneration_prohibition"),
        "choice.p2_b3_09.harsh_mercy.v1", None, controller_field=True,
    ),
}
_RESOLUTION_TEMPLATES = frozenset(row.template for row in _DIRECT_RESOLUTIONS.values())
_RESOLUTION_CAPABILITIES = frozenset(row.spell_capability for row in _DIRECT_RESOLUTIONS.values())


def needs_live_resolution_binding(operation):
    """These operations require a fresh handler lookup even in a deck snapshot."""
    return operation in _DIRECT_RESOLUTIONS


def direct_resolution_spell_dependencies(program):
    """Derive the complete intrinsic requirements independently of live registries."""
    from .effect_shape_walkers import nested_effects
    from .spell_closure_common import is_unconditional_direct_spell_program

    provenance = getattr(program, "provenance", None)
    template = provenance.get("template_id") if isinstance(provenance, Mapping) else None
    effect = program.effects[0] if len(program.effects) == 1 else {}
    op = effect.get("op")
    contract = _DIRECT_RESOLUTIONS.get(op) if isinstance(op, str) else None
    if contract is None:
        if ((isinstance(template, str) and template in _RESOLUTION_TEMPLATES)
                or _RESOLUTION_CAPABILITIES.intersection(getattr(program, "capability_dependencies", ()))
                or any(row["op"].casefold() in _DIRECT_RESOLUTIONS
                       for row in nested_effects((program.effects, getattr(program, "handlers", ()))))):
            raise ValueError("A direct resolving spell requires its original standalone instruction")
        return ()

    expected = {"op": op, contract.version_field: 1}
    if contract.controller_field:
        expected["player"] = "$controller"
    face = provenance.get("face_id") if isinstance(provenance, Mapping) else None
    oracle = getattr(program, "oracle_id", None)
    if (not is_unconditional_direct_spell_program(program) or template != contract.template
            or type(face) is not str or not face.strip() or face != face.strip() or len(face.split(":")) != 1
            or type(oracle) is not str or not oracle.strip() or oracle != oracle.strip()
            or "components" in provenance or provenance.get("granted_only")
            or program.ability_id != f"spell:{face}" or program.key != f"{oracle}:{program.ability_id}"
            or program.destination != "graveyard"
            or program.target_schema is not None or program.trigger_limit is not None
            or type(program.version) is not int or program.version != 1
            or type(program.semantic_schema_version) is not int or program.semantic_schema_version != 3
            or type(effect.get(contract.version_field)) is not int or effect != expected
            or tuple(program.coverage) != ("generated_oracle_ir", "spell_resolution", *contract.mechanics)
            or sorted(program.capability_dependencies) != sorted(contract.dependencies)):
        raise ValueError("Invalid direct spell descriptor, controller or capability scope")
    return contract.dependencies


def _type_round_handler(operation, contract, registry):
    handler = registry.handler_for_operation(operation)
    fields = (contract.version_field, "player", "_caster", "_stack_ref", "_order", "_chosen_types")
    if (getattr(handler, "requires_round_responder", False) is not True
            or getattr(handler, "continuation_fields", None) != fields or handler.private_data
            or handler.projected_fields != ("prompt", "choosing_player", "chosen_types")
            or handler.mutation_path != ("HarshMercyDestroyIntent",)):
        raise ValueError("Invalid creature type choice continuation")
    return registry.describe(operation)


def validate_direct_resolution_handler(operation, descriptor, *, choice_registry):
    """Check the live executor separately from cached descriptor requirements."""
    contract = _DIRECT_RESOLUTIONS.get(operation)
    if contract is None:
        return
    if contract.family is None:
        if descriptor is not None:
            raise ValueError("A direct executor would bypass the creature type choice round")
        descriptor = _type_round_handler(operation, contract, choice_registry())
    required = contract.dependencies if contract.handler_claims_spell else contract.primitives
    if (not isinstance(descriptor, Mapping)
            or descriptor.get("operation") != operation
            or descriptor.get("handler_id") != contract.handler_id
            or descriptor.get("family") != contract.family
            or type(descriptor.get("schema_version")) is not int or descriptor["schema_version"] != 1
            or sorted(descriptor.get("capability_dependencies", ())) != sorted(required)):
        raise ValueError("Missing or incompatible direct resolution handler")


def closed_effect_program_runtime_dependencies(program):
    """Keep the persisted ordered-program kind bound to its mutation owner."""
    if direct := direct_resolution_spell_dependencies(program):
        return direct

    from .graveyard_exchange_model import graveyard_exchange_program_dependencies
    from .death_counter_shuffle import death_counter_shuffle_dependencies
    from .equipped_death_counters import equipped_death_counter_program_dependencies
    from .bound_effect_program_shapes import source_target_counter_batch_program_dependencies
    from .qualified_token_creators import qualified_token_creator_program_dependencies
    from .permanent_resolution_choices import token_then_vigilance_runtime_dependencies
    from .fixed_effect_clause_shapes import (
        equipped_counter_proliferate_runtime_dependencies, fixed_proliferate_sequence_runtime_dependencies,
    )

    from .linked_exile_activations import linked_exile_activation_runtime_dependencies

    from . import source_counter_token_threshold
    if threshold := source_counter_token_threshold.runtime_dependencies(program):
        return threshold
    if exchange := graveyard_exchange_program_dependencies(program):
        return exchange
    if departure := death_counter_shuffle_dependencies(program):
        return departure
    if equipped := equipped_death_counter_program_dependencies(program):
        return equipped
    if linked_activation := linked_exile_activation_runtime_dependencies(program):
        return linked_activation
    if proliferate := fixed_proliferate_sequence_runtime_dependencies(program):
        return proliferate
    if paired := source_target_counter_batch_program_dependencies(program):
        return paired
    if qualified := qualified_token_creator_program_dependencies(program):
        return qualified
    if counter_choice := token_then_vigilance_runtime_dependencies(program):
        return counter_choice
    from .prepared_creature_power_damage_shapes import untapped_controller_damage_runtime_dependencies

    if counter_proliferate := equipped_counter_proliferate_runtime_dependencies(program):
        return counter_proliferate

    if prepared_damage := untapped_controller_damage_runtime_dependencies(program):
        return prepared_damage
    if any('optional_target_result' in effect for effect in program.effects):
        from .optional_target_results import optional_target_result_runtime_dependencies
        return optional_target_result_runtime_dependencies(program)
    from .target_recipient_results import target_recipient_result_runtime_dependencies
    from .sequential_condition_shapes import sequential_condition_runtime_dependencies
    sequential=sequential_condition_runtime_dependencies(program)
    if sequential:return sequential
    recipient=target_recipient_result_runtime_dependencies(program)
    if recipient:return recipient
    schema=getattr(program,'target_schema',None)
    # Reconstruct the two-slot obligation independently of template and coverage
    # labels. The ability must be current on entry, not again on resolution.
    if (any((effect.get("op") == "destroy_targets" and effect.get("cards") == "$target_group.clause_0")
            or (effect.get("op") == "mill" and effect.get("player") == "$target_group.clause_1.0")
            for effect in program.effects)
            and (program.event == "permanent.enter.self"
                 or {"destroy_targets", "mill"} <= {effect.get("op") for effect in program.effects})):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        owned = grouped_entry_destroy_mill_dependencies(program.effects, schema)
        if (not owned or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
                or program.event_condition is not None or program.cost_schema is not None
                or program.handlers or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
            raise ValueError("Independent destruction and mill require the original self-entry trigger")
        return (*owned, "trigger.event.normalized_zone_change", "trigger.placement.apnap")
    if isinstance(schema,Mapping) and isinstance(schema.get('modes'),Mapping):
        definitions=tuple(schema['modes'].values())
        marked=CLOSED_EFFECT_PROGRAM_MECHANIC in program.coverage or any(
            isinstance(branch,Mapping) and CLOSED_EFFECT_PROGRAM_MECHANIC in branch.get('mechanics',()) for branch in definitions)
        if not marked:return ()
        from ..compiler.modal_templates import FIXED_CHOOSE_ONE_MODAL_MECHANIC,FIXED_NONREPEATING_MODAL_MECHANIC
        from .modal_capability_shapes import FIXED_MODAL_WRAPPER_MECHANICS,fixed_choose_one_modal_branches,fixed_nonrepeating_modal_branches
        modal=FIXED_NONREPEATING_MODAL_MECHANIC if FIXED_NONREPEATING_MODAL_MECHANIC in program.coverage else FIXED_CHOOSE_ONE_MODAL_MECHANIC
        mechanics={modal,*set(program.coverage).intersection(FIXED_MODAL_WRAPPER_MECHANICS)}
        for definition in definitions:
            if not isinstance(definition,Mapping) or not isinstance(definition.get('mechanics'),(list,tuple)):
                raise ValueError('Modal ordered-program scope is malformed')
            mechanics.update(definition['mechanics'])
        decode=fixed_nonrepeating_modal_branches if FIXED_NONREPEATING_MODAL_MECHANIC in mechanics else fixed_choose_one_modal_branches
        branches=decode(effects=program.effects,target_schema=schema,mechanic_ids=tuple(sorted(mechanics)))
        if branches is None:raise ValueError('Modal ordered-program branches are malformed')
        from ..pawprint_modes import PAWPRINT_MECHANIC
        from .modal_node_capabilities import fixed_modal_capability_dependencies

        modal_owned = fixed_modal_capability_dependencies(
            effects=program.effects, target_schema=schema, mechanics=tuple(sorted(mechanics)),
            allow_pawprint_draw=PAWPRINT_MECHANIC in program.coverage,
        )
        if not modal_owned:raise ValueError('Modal ordered-program sibling branches are not independently closed')
        required=set()
        for branch in branches:
            if CLOSED_EFFECT_PROGRAM_MECHANIC not in branch.mechanics:continue
            owned=closed_effect_program_node_capabilities(effects=branch.effects,target_schema=branch.target_schema,mechanic_ids=branch.mechanics)
            if not owned:raise ValueError('Modal ordered-program branch lacks its complete ordered effect owner')
            required.update(owned)
        if CLOSED_EFFECT_PROGRAM_CAPABILITY not in required:raise ValueError('Modal ordered-program annotation has no owning branch')
        return tuple(sorted({*required,*modal_owned}))
    from ..public_zone_moves import OWNER_LIBRARY_POSITION_OPERATION
    from .targeted_return_spell_copy import LAND_PAYMENT_FIELD

    if any(effect.get("op") != OWNER_LIBRARY_POSITION_OPERATION and LAND_PAYMENT_FIELD not in effect
           and has_target_controller_recipient(effect) for effect in program.effects):
        from .cast_spell_suspend import SELF_SUSPEND_MECHANIC, cast_spell_suspend_runtime_dependencies
        from .optional_source_damage import OPTIONAL_SOURCE_DAMAGE_FIELD, optional_source_damage_runtime_dependencies

        if SELF_SUSPEND_MECHANIC in program.coverage:
            return cast_spell_suspend_runtime_dependencies(program)
        if (
            any(OPTIONAL_SOURCE_DAMAGE_FIELD in effect for effect in program.effects)
            and CLOSED_EFFECT_PROGRAM_MECHANIC not in program.coverage
            and program.provenance.get("template_id") != CLOSED_EFFECT_PROGRAM_TEMPLATE_ID
        ):
            return optional_source_damage_runtime_dependencies(program)

        from ..compiler.public_query_effect_amounts import public_query_amount_shape_context

        projected = public_query_amount_shape_context(program.effects, set(program.coverage), target_schema=schema)
        if projected is None:
            raise ValueError("A target controller result requires its closed amount shape")
        effects, mechanics = projected
        owned = closed_effect_program_node_capabilities(
            effects=effects, target_schema=schema, mechanic_ids=mechanics,
        )
        if not owned:
            raise ValueError("A target controller result requires its preceding closed target instruction")
        return owned
    if any(has_target_controller_search_role(effect) for effect in program.effects):
        owned = closed_effect_program_node_capabilities(
            effects=program.effects, target_schema=schema, mechanic_ids=program.coverage,
        )
        if not owned:
            raise ValueError("Target controller search requires its preceding closed target instruction")
        return owned
    provenance = getattr(program, 'provenance', {})
    stored_program = isinstance(provenance, Mapping) and provenance.get('template_id') == CLOSED_EFFECT_PROGRAM_TEMPLATE_ID
    if CLOSED_EFFECT_PROGRAM_MECHANIC not in program.coverage and not stored_program:
        return ()
    if (len(program.effects) == 1
            and program.effects[0].get("op") == "apply_if_public_condition"
            and program.effects[0].get("schema_version") == 5):
        from .resolution_condition_shapes import bound_resolution_condition_runtime_dependencies

        owned = bound_resolution_condition_runtime_dependencies(program)
        if CLOSED_EFFECT_PROGRAM_CAPABILITY not in owned:
            raise ValueError("Kicked ordered programs require their complete scoped branches")
        return owned
    if (len(program.effects) == 1
            and program.effects[0].get('op') == 'offer_optional_mana_payment'
            and program.effects[0].get('schema_version') == 2):
        from .fixed_effect_payment_shapes import fixed_effect_payment_node_capabilities
        owned=fixed_effect_payment_node_capabilities(effects=program.effects,
            target_schema=schema,mechanic_ids=program.coverage)
        if CLOSED_EFFECT_PROGRAM_CAPABILITY not in owned:
            raise ValueError('Paid ordered programs require a closed payment and complete child sequence')
        return owned
    return _ordered_body_runtime_dependencies(program, schema)


__all__ = [
    "CLOSED_EFFECT_PROGRAM_CAPABILITY",
    "CLOSED_EFFECT_PROGRAM_MECHANIC",
    "closed_effect_program_node_capabilities",
    "closed_effect_program_runtime_dependencies",
    "direct_resolution_spell_dependencies",
    "needs_live_resolution_binding",
    "validate_direct_resolution_handler",
]

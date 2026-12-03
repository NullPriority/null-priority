"""Capture the paid creature immediately before the selected sacrifice owner."""
from collections.abc import Mapping
from dataclasses import replace

from ...activation_cost_choice import CostChoice
from ...activation_paid_characteristic_model import (
    ACTIVATION_PAID_STAT_CONTEXT, ACTIVATION_PAID_STAT_MECHANIC, ACTIVATION_PAID_STAT_CAPABILITY,
    ActivationPaidCreatureFact, ActivationPaidCreatureCharacteristics, ACTIVATION_PAID_SUBTYPE_CONTEXT,
)
from ...scalar_effect_amount_model import (PaidCreatureStatSnapshot, ScalarAmountOrigin, ScalarEffectAmountSpec,
    SCALAR_AMOUNT_CAPABILITY, SCALAR_AMOUNT_MECHANIC, scalar_amount_specs)
from ...object_predicate import ObjectQuerySpec
from ...object_query import exact_numeric_characteristic
from ...paid_sacrifice_conditions import (
    ACTIVATION_PAID_LEGENDARY_AMASS_CAPABILITY, ACTIVATION_PAID_SUBTYPE_CAPABILITY, ACTIVATION_PAID_THRULL_COUNTERS_CAPABILITY,
    ACTIVATION_PAID_SUSPECTED_DRAW_CAPABILITY, PAID_SUSPECTED_CONDITION_KIND,
    PaidSacrificeCharacteristics, paid_sacrifice_condition_from_reference,
    is_activation_paid_creature_reference,
)
from ..activation_costs import activation_choice_candidates
from .paid_characteristic_price import (
    activation_creature_sacrifice_choice, activation_paid_creature_choice, activation_paid_suspected_choice,
    source_sacrifice_power_price_is_closed, source_tap_sacrifice_price_is_closed,
)

SOURCE_INHERITANCE_FIELD = "sacrificed_source_inheritance"
SOURCE_INHERITANCE_CONTEXT = "sacrificed_source_inheritance_receipt"
SOURCE_EQUIPMENT_COMMIT = "sacrificed_source_equipment_result"
SOURCE_INHERITANCE_MECHANIC = "sacrificed-source-counters-and-equipment"
SOURCE_INHERITANCE_TEMPLATE = "sacrificed-source-counters-and-equipment-v1"
_SOURCE_INHERITANCE_TARGET = {
    "zones": ["battlefield"], "categories": ["permanent"], "count": 1,
    "types_any": ["creature"], "controller_relation": "you",
}
_SOURCE_INHERITANCE_PREFIX = {
    "op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": "Indestructible",
}
_SOURCE_INHERITANCE_DEPENDENCIES = (
    "activation.source_zone_change.fixed", "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "permanent.indestructible.ordinary", "target.revalidate_resolution", "counter.producer.fixed_effect",
    "counter.placement.quantity_replacement", "attachment.action.fixed_source",
)


def source_inheritance_instruction(phase="counters"):
    return {"op": "choose_option", SOURCE_INHERITANCE_FIELD: 1, "phase": phase}


def uses_source_inheritance(effect):
    return isinstance(effect, Mapping) and SOURCE_INHERITANCE_FIELD in effect


def source_inheritance_capabilities(*, effects, target_schema, mechanics, active_zone, cost_schema):
    from ...replacement.immutable import thaw_value

    if (
        SOURCE_INHERITANCE_MECHANIC not in mechanics or active_zone != "battlefield"
        or thaw_value(target_schema) != _SOURCE_INHERITANCE_TARGET
        or thaw_value(effects) != [_SOURCE_INHERITANCE_PREFIX, source_inheritance_instruction()]
        or type(effects[1].get(SOURCE_INHERITANCE_FIELD)) is not int
        or not isinstance(cost_schema, Mapping) or cost_schema.get("tap_source") is not False
        or not source_tap_sacrifice_price_is_closed({**cost_schema, "tap_source": True}, with_mana=True)
        or {name: value for name, value in cost_schema["mana"].items() if value} != {"GENERIC": 1}
    ):
        return ()
    return _SOURCE_INHERITANCE_DEPENDENCIES


def source_inheritance_program_dependencies(program):
    from ...compiler.activated_costs import activated_ability_cost
    from ...replacement.immutable import thaw_value
    from ...semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    required = source_inheritance_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        active_zone=program.active_zone, cost_schema=program.cost_schema,
    )
    if (
        not required or program.event != "activate" or program.event_condition is not None
        or len(program.handlers) != 1 or program.provenance.get("granted_only") is True
    ):
        raise ValueError("Source inheritance requires the original one-mana self-sacrifice activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (
        ability.builtin_semantic_key != program.key or ability.mana_ability or ability.sorcery_speed
        or ability.activation_conditions or ability.zones != ("battlefield",)
        or thaw_value(ability.target_schema) != _SOURCE_INHERITANCE_TARGET
        or activated_ability_cost(ability) != thaw_value(program.cost_schema)
    ):
        raise ValueError("Source inheritance does not match its exact activation catalog")
    return required


def capture_source_inheritance(host, program, source, actor, incarnation):
    if program is None or not any(uses_source_inheritance(effect) for effect in program.effects):
        return {}
    from ...attachment_references import AttachmentObjectIdentity
    from ...counter_snapshot import permanent_counter_snapshot

    required = source_inheritance_program_dependencies(program)
    if not set(required) <= set(program.capability_dependencies) or not host.semantic_program_is_current_trusted(program):
        raise ValueError("Source inheritance requires its trusted activation program")
    source = host.state.cards.get(source.object_id)
    if (source is None or source.logical_object_id != incarnation or source.zone != "battlefield"
            or source.controller != actor or source.phased_out):
        raise ValueError("Source inheritance requires the live source immediately before its sacrifice")
    equipment = []
    for object_id in sorted(set(source.attachments)):
        attached = host.state.cards.get(object_id)
        if attached is None or attached.zone != "battlefield" or attached.phased_out or attached.attached_to != source.object_id:
            continue
        types, subtypes, _ = host._effective_type_parts(attached)
        if "artifact" in types and "equipment" in subtypes:
            equipment.append(AttachmentObjectIdentity(attached.object_id, attached.logical_object_id, attached.ref).to_dict())
    return {SOURCE_INHERITANCE_CONTEXT: {
        "schema_version": 1, "program": program.key, "object_id": source.object_id,
        "source_incarnation": incarnation, "counters": dict(permanent_counter_snapshot(source.counters)),
        "equipment": equipment,
    }}


def _retained_source_inheritance(host, item):
    from ...attachment_references import AttachmentObjectIdentity
    from ...counter_snapshot import permanent_counter_snapshot
    from ...selection.target_query import target_identity_matches_snapshot

    if (item is None or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.context.get("currently_resolving") is not True or item.context.get("targets_revalidated") is not True
            or item.controller not in host.active_seats or len(item.targets) != 1):
        raise ValueError("Source inheritance requires its original resolving targeted activation")
    program = host.semantics.get(item.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise ValueError("Source inheritance has no current trusted activation")
    source_inheritance_program_dependencies(program)
    receipt = item.context.get(SOURCE_INHERITANCE_CONTEXT)
    if (
        not isinstance(receipt, Mapping)
        or set(receipt) != {"schema_version", "program", "object_id", "source_incarnation", "counters", "equipment"}
        or type(receipt["schema_version"]) is not int or receipt["schema_version"] != 1
        or receipt["program"] != item.semantic_key or receipt["object_id"] != item.source_object_id
        or not isinstance(receipt["object_id"], str) or not receipt["object_id"]
        or not isinstance(receipt["source_incarnation"], str) or not receipt["source_incarnation"]
        or receipt["source_incarnation"] != item.context.get("source_logical_object_id")
    ):
        raise ValueError("Source inheritance lost its committed source receipt")
    original = host.state.cards.get(item.source_object_id)
    if original is not None and original.logical_object_id == receipt["source_incarnation"]:
        raise ValueError("Source inheritance requires a paid source departure")
    counters = permanent_counter_snapshot(receipt["counters"])
    if counters != receipt["counters"] or not isinstance(receipt["equipment"], (list, tuple)):
        raise ValueError("Source inheritance receipt is malformed")
    equipment = tuple(AttachmentObjectIdentity.from_dict(entry) for entry in receipt["equipment"])
    ids = tuple(row.object_id for row in equipment)
    if ids != tuple(sorted(set(ids))) or item.source_object_id in ids:
        raise ValueError("Source inheritance requires distinct preserved Equipment")
    ref = item.targets[0]
    snapshots = item.context.get("target_snapshots") or {}
    identity = snapshots.get(ref, {}) if isinstance(ref, str) else {}
    if (
        identity.get("object_id") is None or identity.get("zone_change_counter") is None
        or not target_identity_matches_snapshot(host, ref, identity)
    ):
        return None, counters, equipment
    card = host.state.cards.get(identity["object_id"])
    if (card is None or card.zone != "battlefield" or card.phased_out or card.controller != item.controller
            or "creature" not in host._effective_type_parts(card)[0]):
        return None, counters, equipment
    return card, counters, equipment


def _current_inherited_equipment(host, target, equipment):
    from ..attachment_actions import equipment_attachment_is_legal

    if target is None:
        return {}
    result = {}
    for row in equipment:
        card = host.state.cards.get(row.object_id)
        if (card is not None and card.ref == row.reference and card.logical_object_id == row.logical_object_id
                and card.zone == "battlefield" and not card.phased_out
                and equipment_attachment_is_legal(host, card, target)):
            result[card.ref] = card
    return result


def bind_source_inheritance(host, item, effect):
    from ...replacement.immutable import thaw_value

    phase = effect.get("phase")
    if (phase not in {"counters", "equipment"} or type(effect.get(SOURCE_INHERITANCE_FIELD)) is not int
            or thaw_value(effect) != source_inheritance_instruction(phase)):
        raise ValueError("Source inheritance result has an invalid phase or payload")
    target, counters, equipment = _retained_source_inheritance(host, item)
    if target is None:
        return None
    bound = {**effect, "player": item.controller, "target": target.ref, "target_identity": target.logical_object_id}
    if phase == "counters":
        return {**bound, "counters": dict(counters)}
    available = _current_inherited_equipment(host, target, equipment)
    return {**bound, "equipment": {ref: card.logical_object_id for ref, card in available.items()}}


def apply_inherited_equipment(host, effect, *, actor, reason):
    from ...continuous_effect_state import ResolutionEffectSource
    from ...effect_runtime.controlled_attachment_batch import commit_object_attachment_moves
    from ...errors import GameRuleError

    try:
        source = ResolutionEffectSource.from_effect(effect)
        raw = set(effect) - {"_runtime_source", "reason"}
        if (raw != {"op", SOURCE_EQUIPMENT_COMMIT, "equipment", "equipment_identity"}
                or effect["op"] != "attach" or type(effect[SOURCE_EQUIPMENT_COMMIT]) is not int
                or effect[SOURCE_EQUIPMENT_COMMIT] != 1):
            raise ValueError("Source inheritance attachment result is malformed")
        item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
        target, _, recorded = _retained_source_inheritance(host, item)
        if actor != item.controller:
            raise ValueError("Source inheritance lost its resolving controller")
        available = _current_inherited_equipment(host, target, recorded)
        equipment = available.get(effect["equipment"])
        if equipment is None or equipment.logical_object_id != effect["equipment_identity"]:
            raise ValueError("The chosen former Equipment is no longer eligible")
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    return commit_object_attachment_moves(host, actor, target, ((equipment, "equipment"),), reason)


SOURCE_SACRIFICE_POWER_LIFE_MECHANIC = "source-sacrifice-power-life"
SOURCE_SACRIFICE_POWER_LIFE_TEMPLATE = "source-sacrifice-power-life-v1"


def source_sacrifice_power_life_effect():
    amount = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, characteristic="power")
    return {"op": "life", "player": "$controller", "delta": amount.to_dict()}


def source_sacrifice_power_life_capabilities(*, effects, target_schema, mechanics, active_zone, cost_schema):
    from ...replacement.immutable import thaw_value
    from ...util import stable_json

    if (
        active_zone == "battlefield" and target_schema is None
        and {SOURCE_SACRIFICE_POWER_LIFE_MECHANIC, SCALAR_AMOUNT_MECHANIC, "cr-119-life"} <= set(mechanics)
        and stable_json(thaw_value(effects)) == stable_json([source_sacrifice_power_life_effect()])
        and source_sacrifice_power_price_is_closed(cost_schema)
    ):
        return (SCALAR_AMOUNT_CAPABILITY, "life.change.effect", "activation.source_zone_change.fixed")
    return ()


def source_sacrifice_power_life_runtime_dependencies(program):
    if (SOURCE_SACRIFICE_POWER_LIFE_MECHANIC not in program.coverage
            and program.provenance.get("template_id") != SOURCE_SACRIFICE_POWER_LIFE_TEMPLATE):
        return ()
    from ...compiler.activated_costs import activated_ability_cost
    from ...replacement.immutable import thaw_value
    from ...semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    capabilities = source_sacrifice_power_life_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        active_zone=program.active_zone, cost_schema=program.cost_schema,
    )
    if (not capabilities or program.event != "activate" or program.event_condition is not None
            or program.provenance.get("granted_only") is True or len(program.handlers) != 1):
        raise ValueError("Source sacrifice life gain requires its closed battlefield activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key != program.key or ability.mana_ability or ability.sorcery_speed
            or ability.activation_conditions or ability.target_schema is not None
            or ability.zones != ("battlefield",)
            or activated_ability_cost(ability) != thaw_value(program.cost_schema)):
        raise ValueError("Source sacrifice life gain does not match its activation catalog")
    return capabilities


SACRIFICED_SOURCE_COUNTER_TOKEN_MECHANIC = "sacrificed-source-counter-total-tokens"


def sacrificed_source_counter_token_effect():
    from ...fixed_token_production import TOKEN_LITERAL_NAME_VERSION_FIELD, fixed_ordinary_token_name
    from ...scalar_effect_amount_model import SACRIFICED_SOURCE_COUNTER_TOTAL_VERSION

    return {
        "op": "create_token", "controller": "$controller", "name": fixed_ordinary_token_name("Spider"),
        "quantity": ScalarEffectAmountSpec(
            ScalarAmountOrigin.SOURCE, schema_version=SACRIFICED_SOURCE_COUNTER_TOTAL_VERSION,
        ).to_dict(),
        "characteristics": {
            "type_line": "Token Creature — Spider", TOKEN_LITERAL_NAME_VERSION_FIELD: 1,
            "colors": ["G"], "power": "2", "toughness": "2", "keywords": ["Reach"],
        },
    }


def sacrificed_source_counter_token_capabilities(*, effects, target_schema, mechanics, active_zone, cost_schema):
    from ...replacement.immutable import thaw_value
    from ...scalar_effect_amount_model import SACRIFICED_SOURCE_COUNTER_TOTAL_CAPABILITY

    if (active_zone != "battlefield" or target_schema is not None
            or SACRIFICED_SOURCE_COUNTER_TOKEN_MECHANIC not in mechanics
            or thaw_value(effects) != [sacrificed_source_counter_token_effect()]
            or not source_tap_sacrifice_price_is_closed(cost_schema, with_mana=False)):
        return ()
    return (SACRIFICED_SOURCE_COUNTER_TOTAL_CAPABILITY, SCALAR_AMOUNT_CAPABILITY,
            "token.creation.fixed_definition", "token.creation.quantity_replacement", "activation.source_zone_change.fixed")


def sacrificed_source_counter_token_program_dependencies(program):
    if SOURCE_INHERITANCE_MECHANIC in program.coverage or any(uses_source_inheritance(effect) for effect in program.effects):
        return source_inheritance_program_dependencies(program)
    from ...compiler.activated_costs import activated_ability_cost
    from ...replacement.immutable import thaw_value
    from ...scalar_effect_amount_model import SACRIFICED_SOURCE_COUNTER_TOTAL_CAPABILITY, SACRIFICED_SOURCE_COUNTER_TOTAL_VERSION
    from ...semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    if (SACRIFICED_SOURCE_COUNTER_TOTAL_CAPABILITY not in program.capability_dependencies
            and not any(spec.schema_version == SACRIFICED_SOURCE_COUNTER_TOTAL_VERSION
                        for spec in scalar_amount_specs((program.effects, program.handlers)))):
        return ()
    capabilities = sacrificed_source_counter_token_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        active_zone=program.active_zone, cost_schema=program.cost_schema,
    )
    if (not capabilities or program.event != "activate" or program.event_condition is not None
            or len(program.handlers) != 1 or program.provenance.get("granted_only") is True):
        raise ValueError("Sacrificed source counter tokens require their exact battlefield activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key != program.key or ability.mana_ability or not ability.sorcery_speed
            or ability.activation_conditions or ability.target_schema is not None or ability.zones != ("battlefield",)
            or activated_ability_cost(ability) != thaw_value(program.cost_schema)):
        raise ValueError("Counter-total tokens require their ordinary sorcery-speed tap and self-sacrifice catalog")
    return capabilities


def is_closed_sacrificed_source_counter_token_program(program):
    try:
        required = sacrificed_source_counter_token_program_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def _activation_price_matches(ability, program, choice, *, card_type="creature"):
    from ...replacement.immutable import thaw_value

    return (
        ability.builtin_semantic_key == program.key
        and not ability.mana_ability
        and activation_creature_sacrifice_choice(ability, card_type=card_type) == choice
        and dict(ability.mana) == dict(program.cost_schema['mana'])
        and ability.tap_source == program.cost_schema['tap_source']
        and thaw_value(ability.target_schema) == thaw_value(program.target_schema)
    )


def _granted_paid_toughness_is_closed(program, choice):
    expected_price = ObjectQuerySpec(
        zones=('battlefield',), controller='$actor', types_any=('creature',), known_to_actor=True,
    )
    amount = ScalarEffectAmountSpec(
        ScalarAmountOrigin.PAID_ACTIVATION_CREATURE, characteristic='toughness', schema_version=13,
    )
    return (
        program.ability_id.startswith('ability:granted:')
        and 'granted_activated_ability' in program.coverage
        and not program.handlers and program.target_schema is None
        and program.cost_schema['tap_source'] and not any(program.cost_schema['mana'].values())
        and not choice.another and choice.fixed_zone_change_cost().predicate == expected_price
        and tuple(program.effects) == ({'op': 'life', 'player': '$controller', 'delta': amount.to_dict()},)
    )


def activation_paid_stat_program_is_closed(program):
    specs = scalar_amount_specs(program.effects)
    choice = activation_creature_sacrifice_choice(program.cost_schema)
    if (program.event != 'activate' or program.active_zone != 'battlefield'
            or ACTIVATION_PAID_STAT_MECHANIC not in program.coverage or choice is None
            or not program.effects or any(e.get('op') == 'mana' for e in program.effects)
            or not specs or any(s.origin is not ScalarAmountOrigin.PAID_ACTIVATION_CREATURE for s in specs)):
        return False
    if getattr(program, 'provenance', {}).get('granted_only') is True:
        if not _granted_paid_toughness_is_closed(program, choice):
            return False
    else:
        from ...semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
        if len(program.handlers) != 1:
            return False
        try:
            ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
        except (TypeError, ValueError):
            return False
        if not _activation_price_matches(ability, program, choice):
            return False
    from ...compiler.public_query_effect_amounts import public_query_amount_program_is_closed
    return public_query_amount_program_is_closed(program,
        required_dependencies=(SCALAR_AMOUNT_CAPABILITY, ACTIVATION_PAID_STAT_CAPABILITY))


def granted_paid_activation_price_matches(program, ability):
    """Compare the current printed-fragment cost to the sealed paid-stat child."""
    if (program is None or program.provenance.get('granted_only') is not True
            or ACTIVATION_PAID_STAT_MECHANIC not in program.coverage):
        return True
    priced = activation_creature_sacrifice_choice(program.cost_schema)
    if (priced is None or not _granted_paid_toughness_is_closed(program, priced)
            or ability.choices != (CostChoice('sacrifice', card_type='creature'),)
            or ability.granting_attachment_payment is not None or ability.sorcery_speed):
        return False
    # The existing grant codec retains the simple sacrifice choice. Project its
    # exact typed equivalent for comparison and pay through the live choice.
    equivalent = replace(ability, choices=(priced,))
    return _activation_price_matches(equivalent, program, priced)


def activation_paid_characteristic_runtime_dependencies(program):
    references = tuple(effect["cast_fact"] for effect in program.effects
                       if is_activation_paid_creature_reference(effect.get("cast_fact")))
    if not references:
        return ()
    if len(references) != 1:
        raise ValueError("Activation paid characteristics require one retained condition")
    condition = paid_sacrifice_condition_from_reference(references[0])
    legendary = condition.trait == "legendary"
    suspected = condition.kind == PAID_SUSPECTED_CONDITION_KIND
    from ...semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    from ..resolution_condition_shapes import resolution_condition_node_capabilities

    choice = (activation_paid_suspected_choice(program.cost_schema) if suspected
              else activation_paid_creature_choice(program.cost_schema, legendary=legendary))
    if ((program.event, program.active_zone) != ("activate", "battlefield")
            or len(program.handlers) != 1 or choice is None):
        raise ValueError("Activation paid creature characteristics require its ordinary sacrifice ability")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if not _activation_price_matches(ability, program, choice):
        raise ValueError("Activation paid creature characteristics changed its printed price")
    dependencies = resolution_condition_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage, cost_schema=program.cost_schema,
    )
    capabilities = ((ACTIVATION_PAID_LEGENDARY_AMASS_CAPABILITY,) if legendary
                    else (ACTIVATION_PAID_SUBTYPE_CAPABILITY, ACTIVATION_PAID_THRULL_COUNTERS_CAPABILITY))
    expected = (ACTIVATION_PAID_SUSPECTED_DRAW_CAPABILITY,) if suspected else capabilities
    if not set(expected).intersection(dependencies):
        raise ValueError("Activation paid creature characteristics require its complete source effects")
    return dependencies


def _selected_paid_creature(host, proposal, source, ability, response, choice):
    if choice is None or 'cost_cards' in response and 'cost_objects' in response:
        raise ValueError('Paid activation creature selection is unavailable or ambiguous')
    refs = response.get('cost_cards', response.get('cost_objects', ()))
    if (not isinstance(refs, (list, tuple)) or len(refs) != 1 or type(refs[0]) is not str
            or refs[0] not in activation_choice_candidates(host, proposal.seat, source, choice, ability=ability)):
        raise ValueError('Paid activation requires one legal controlled creature')
    return host._resolve_object(proposal.seat, refs[0], zones={'battlefield'})


def _capture_activation_paid_characteristics(host, proposal, source, ability, response, program):
    choice = activation_creature_sacrifice_choice(ability)
    dependencies = activation_paid_characteristic_runtime_dependencies(program)
    if not set(dependencies) <= set(program.capability_dependencies) or not _activation_price_matches(ability, program, choice):
        raise ValueError("Activation paid creature characteristics require the reviewed current sacrifice price")
    card = _selected_paid_creature(host, proposal, source, ability, response, choice)
    data = host._effective_card_data(card)
    facts = PaidSacrificeCharacteristics(
        card.logical_object_id, *(tuple(sorted(values)) for values in host._type_parts(data["type_line"])),
    )
    suspected = card.suspected_at is not None if ACTIVATION_PAID_SUSPECTED_DRAW_CAPABILITY in dependencies else None
    fact = ActivationPaidCreatureCharacteristics(program.key, source.logical_object_id, card.ref, facts, suspected=suspected)
    return ACTIVATION_PAID_SUBTYPE_CONTEXT, fact.to_dict()


def capture_activation_paid_creature_fact(host, proposal, source, ability, response):
    from ...public_quantity_mana_model import PAID_ACTIVATION_MANA_VALUE_CONTEXT, PAID_SACRIFICE_QUANTITY_MANA_VERSION
    from ...public_quantity_mana_runtime import public_quantity_output

    output = public_quantity_output(ability)
    if output is not None and output.schema_version == PAID_SACRIFICE_QUANTITY_MANA_VERSION:
        from ...public_quantity_reductions import public_mana_value
        from ...scalar_effect_amount_model import PaidSacrificeManaValueSnapshot

        choice, = ability.choices
        card = _selected_paid_creature(host, proposal, source, ability, response, choice)
        snapshot = PaidSacrificeManaValueSnapshot(card.logical_object_id, public_mana_value(host._effective_card_data(card)))
        return PAID_ACTIVATION_MANA_VALUE_CONTEXT, {"paid_object_id": card.object_id, "snapshot": snapshot.to_dict()}

    program = host.semantics.get(proposal.semantic_key)
    if program is None:
        return None
    from ..paid_artifact_library_search import capture_paid_artifact_search_receipt, is_paid_artifact_search

    if any(is_paid_artifact_search(effect) for effect in program.effects):
        return capture_paid_artifact_search_receipt(host, proposal, source, ability, response, program)
    if any(s.origin is ScalarAmountOrigin.PAID_SACRIFICE_MANA_VALUE for s in scalar_amount_specs(program.effects)):
        from ...public_quantity_reductions import public_mana_value
        from ...scalar_effect_amount_model import PaidSacrificeManaValueSnapshot
        from .paid_characteristic_price import (
            PAID_ENCHANTMENT_MANA_VALUE_CONTEXT, activation_enchantment_pump_is_exact,
            activation_enchantment_sacrifice_choice,
        )

        choice = activation_enchantment_sacrifice_choice(program.cost_schema)
        if (not activation_enchantment_pump_is_exact(
                effects=program.effects, cost_schema=program.cost_schema, target_schema=program.target_schema,
            ) or not _activation_price_matches(ability, program, choice, card_type="enchantment")):
            raise ValueError("Paid activation mana value has no current enchantment-sacrifice authority")
        card = _selected_paid_creature(host, proposal, source, ability, response, choice)
        snapshot = PaidSacrificeManaValueSnapshot(card.logical_object_id, public_mana_value(host._effective_card_data(card)))
        return PAID_ENCHANTMENT_MANA_VALUE_CONTEXT, {
            "paid_object_id": card.object_id, "snapshot": snapshot.to_dict(),
            "program": program.key, "source_logical": source.logical_object_id,
        }
    from .paid_mana_value_damage import PAID_DAMAGE_MANA_VALUE_MECHANIC, capture_paid_damage_mana_value

    if PAID_DAMAGE_MANA_VALUE_MECHANIC in program.coverage:
        return capture_paid_damage_mana_value(host, proposal, source, ability, response, program)
    if any(is_activation_paid_creature_reference(effect.get("cast_fact")) for effect in program.effects):
        return _capture_activation_paid_characteristics(host, proposal, source, ability, response, program)
    if not any(s.origin is ScalarAmountOrigin.PAID_ACTIVATION_CREATURE for s in scalar_amount_specs(program.effects)):
        return None
    if not activation_paid_stat_program_is_closed(program):
        raise ValueError('Paid activation creature result has no complete price and result owner')
    if not granted_paid_activation_price_matches(program, ability):
        raise ValueError('Granted paid creature result has a different effective activation price')
    choice = (ability.choices[0] if program.provenance.get('granted_only') is True
        else activation_creature_sacrifice_choice(ability))
    card = _selected_paid_creature(host, proposal, source, ability, response, choice)
    data = host._effective_card_data(card)
    stats = PaidCreatureStatSnapshot(card.logical_object_id,
        exact_numeric_characteristic(card, data, 'power'), exact_numeric_characteristic(card, data, 'toughness'))
    fact = ActivationPaidCreatureFact(program.key, source.logical_object_id, card.ref, card.logical_object_id, stats)
    return ACTIVATION_PAID_STAT_CONTEXT, fact.to_dict()

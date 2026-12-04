"""Pay one artifact creature or Vehicle batch and link it to the actual token."""

from collections.abc import Mapping
from dataclasses import replace

from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..linked_exile_return_model import OWNER_FRONT_FACE_UP_RETURN_VERSION, ExiledObjectIdentity, LinkedExileReturnSpec
from ..replacement.immutable import FrozenMap, thaw_value


CAPABILITY = "activation.exile_vehicle_components.linked_token"
COST_KIND = "exile_vehicle_components"
COST_TEXT = "{5}, Exile this Vehicle and four other artifact creatures and/or Vehicles you control"
CONTEXT = "paid_vehicle_token_components"
FIELD = "linked_vehicle_token"
TEMPLATE = "paid-vehicle-components-linked-token-v1"
MECHANIC = "paid-vehicle-components-linked-token"
DEPENDENCIES = (
    CAPABILITY, "activation.selected_zone_change.fixed", "zone.linked_exile_return.fixed",
    "token.creation.fixed_definition", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
)
RESULT_TEXT = (
    "Create Mechtitan, a legendary 10/10 Construct artifact creature token with flying, vigilance, trample, "
    "lifelink, and haste that's all colors. When that token leaves the battlefield, return all cards exiled "
    "with this Vehicle except this card to the battlefield tapped under their owners' control."
)
KEYWORDS = ("Flying", "Vigilance", "Trample", "Lifelink", "Haste")
COUNT = 4
VERSION = 1
_DEPARTURE = "vehicle.component_token.leave"
_TOKEN_CONDITION = "departing_vehicle_component_token"
_CHOICES = {"k": COST_KIND, "n": COUNT, "z": "battlefield"}


def validate_cost_choice(choice):
    if (choice.count != COUNT or choice.zone != "battlefield" or choice.another
            or any(value is not None for value in (
                choice.card_type, choice.predicate, choice.counter_amount, choice.tap_schema_version,
                choice.return_schema_version, choice.sacrifice_schema_version, choice.predicate_union,
                choice.count_parameter, choice.sacrifice_name,
            ))):
        raise ValueError("Vehicle token creation requires its exact four other components")


def has_vehicle_component_cost(ability):
    return any(choice.kind == COST_KIND for choice in ability.choices)


def token_effect():
    return {
        "op": "create_token", FIELD: VERSION, "name": "Mechtitan", "quantity": 1,
        "characteristics": {
            "type_line": "Legendary Token Artifact Creature — Construct",
            "power": "10", "toughness": "10", "colors": ["W", "U", "B", "R", "G"],
            "keywords": list(KEYWORDS),
        },
    }


def recompile_cost(ability):
    from ..activation_cost_choice import CostChoice

    if (ability.cost_text != COST_TEXT or ability.effect_text.replace("’", "'") != RESULT_TEXT
            or ability.choices or len(ability.uncompiled_costs) != 1):
        return ability
    candidate = replace(ability, choices=(CostChoice(kind=COST_KIND, count=COUNT),), uncompiled_costs=())
    validate_closed_ability(candidate)
    return candidate


def exact_cost_schema(schema):
    if not isinstance(schema, Mapping):
        return False
    return thaw_value(schema) == {
        "text": COST_TEXT, "mana": {**dict.fromkeys(("B", "C", "G", "R", "U", "W"), 0), "GENERIC": 5},
        "complex_symbols": [], "tap_source": False, "untap_source": False,
        "discard_source": False, "sacrifice_source": False, "exile_source": False,
        "life_payment": 0, "energy_payment": 0, "loyalty_delta": None, "source_counter_removal_cost": None,
        "choices": [_CHOICES], "uncompiled_costs": [],
    }


def validate_closed_ability(ability):
    from ..compiler.activated_costs import activated_ability_cost

    if (ability.zones != ("battlefield",) or ability.mana_ability or ability.sorcery_speed
            or ability.target_schema is not None or ability.activation_conditions
            or ability.effect_text.replace("’", "'") != RESULT_TEXT
            or not exact_cost_schema(activated_ability_cost(ability))):
        raise ValueError("Vehicle component payment belongs to its complete linked token ability")


def node_capabilities(*, effects, target_schema, mechanics, active_zone, cost_schema):
    if (active_zone != "battlefield" or target_schema is not None or MECHANIC not in mechanics
            or not exact_cost_schema(cost_schema) or len(effects) != 1
            or type(effects[0].get(FIELD)) is not int or thaw_value(effects[0]) != token_effect()):
        return ()
    return DEPENDENCIES


def program_dependencies(program):
    if (program.provenance.get("template_id") != TEMPLATE and CAPABILITY not in program.capability_dependencies
            and not any(FIELD in effect for effect in program.effects)):
        return ()
    required = node_capabilities(effects=program.effects, target_schema=program.target_schema,
        mechanics=program.coverage, active_zone=program.active_zone, cost_schema=program.cost_schema)
    if not required or program.event != "activate" or program.event_condition is not None or len(program.handlers) != 1:
        raise ValueError("Linked token creation requires its complete original activation")
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    validate_closed_ability(ability)
    if ability.builtin_semantic_key != program.key:
        raise ValueError("Linked token creation does not match its registered activation")
    return required


def component_candidates(host, actor, source):
    refs = []
    for object_id in host.state.players[actor].zones["battlefield"]:
        card = host.state.cards[object_id]
        if card.object_id == source.object_id or card.controller != actor or card.phased_out:
            continue
        types, subtypes, _ = host._type_parts(host._effective_card_data(card).get("type_line") or "")
        if "vehicle" in subtypes or {"artifact", "creature"} <= types:
            refs.append(card.ref)
    return tuple(refs)


def pay_components(host, proposal, source, ability, response):
    from .activation_zone_change_costs import counted_activation_replacement_selections

    validate_closed_ability(ability)
    program = host.semantics.get(proposal.semantic_key)
    required = program_dependencies(program) if program is not None else ()
    if not required or not set(required) <= set(program.capability_dependencies):
        raise GameRuleError("The vehicle components require their original registered token ability")
    if "cost_cards" in response and "cost_objects" in response:
        raise GameRuleError("Choose the four components in one selection")
    refs = response.get("cost_cards", response.get("cost_objects", ()))
    candidates = component_candidates(host, proposal.seat, source)
    if (source.zone != "battlefield" or source.controller != proposal.seat or source.phased_out
            or not isinstance(refs, (tuple, list)) or len(refs) != COUNT
            or any(type(ref) is not str or ref not in candidates for ref in refs) or len(set(refs)) != COUNT):
        raise GameRuleError("Exile this permanent and four distinct other eligible permanents you control")
    cards = tuple(host._resolve_object(proposal.seat, ref, zones={"battlefield"}, controlled_only=True)
                  for ref in refs)
    source_identity = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
    selections = counted_activation_replacement_selections(response, (source.ref, *refs))
    moved = host._move_cards_simultaneously(
        tuple((card.object_id, "exile") for card in (source, *cards)),
        reason="activated ability cost", replacement_selections=selections,
    )
    exiles = [
        ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id).to_dict()
        for card in moved if card.object_id != source.object_id and card.zone == "exile"
        and card.is_card_object and not card.is_token and not card.is_spell_copy
    ]
    return [card.object_id for card in (source, *cards)], (CONTEXT, {
        "version": VERSION, "source": source_identity.to_dict(), "exiles": exiles,
    })


def _bound_activation(host, actor, effect):
    from ..continuous_effect_state import ResolutionEffectSource

    try:
        source = ResolutionEffectSource.from_effect(effect)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    required = program_dependencies(program) if program is not None else ()
    instruction = {key: value for key, value in effect.items() if key not in {"_runtime_source", "_replacement_selections", "reason"}}
    if (item is None or item.controller != actor or item.context.get("currently_resolving") is not True
            or item.kind not in {"activated_ability", "activated_ability_copy"}
            or not required or not set(required) <= set(program.capability_dependencies)
            or FrozenMap(instruction) != FrozenMap(token_effect())):
        raise GameRuleError("Linked token creation requires its original resolving activation")
    receipt = item.context.get(CONTEXT)
    if (not isinstance(receipt, Mapping) or set(receipt) != {"version", "source", "exiles"}
            or type(receipt["version"]) is not int or receipt["version"] != VERSION
            or not isinstance(receipt["exiles"], (tuple, list))):
        raise GameRuleError("Linked token creation lost its sealed cost receipt")
    identity = ContinuousObjectIdentity.from_dict(receipt["source"])
    exiles = tuple(ExiledObjectIdentity.from_dict(row) for row in receipt["exiles"])
    if (identity.object_id != item.source_object_id
            or identity.logical_object_id != item.context.get("source_logical_object_id")
            or len(exiles) != len({value.object_id for value in exiles})
            or any(value.object_id == identity.object_id for value in exiles)):
        raise GameRuleError("The sealed exiles lost their original component payment")
    return item, identity, exiles


def create_linked_vehicle_token(host, effect, *, actor, reason):
    from ..trigger_processing import schedule_delayed_trigger

    _item, source, exiles = _bound_activation(host, actor, effect)
    created = host.create_token(actor, name=effect["name"], quantity=effect["quantity"],
        characteristics=thaw_value(effect["characteristics"]), reason=reason,
        replacement_selections=tuple(effect.get("_replacement_selections", ())))
    if not created:
        return created
    cards = [host._resolve_object(actor, ref, zones={"battlefield"}) for ref in created]
    identities = [ContinuousObjectIdentity(card.object_id, card.logical_object_id).to_dict() for card in cards]
    return_effect = {"op": "return_linked_exiled_objects", "objects": [card.to_dict() for card in exiles],
                     "spec": LinkedExileReturnSpec(tapped=True, schema_version=OWNER_FRONT_FACE_UP_RETURN_VERSION).to_dict()}
    schedule_delayed_trigger(
        host, controller=actor, label="Return the cards exiled for Mechtitan",
        event_kind=_DEPARTURE, condition={_TOKEN_CONDITION: identities},
        stack_template={"context": {"dynamic_effects": [return_effect]}},
        source_object_id=source.object_id, source_logical_object_id=source.logical_object_id,
        referred_object_ids=tuple(card.object_id for card in cards), once=True,
    )
    return created


def collect_linked_vehicle_token_leave(host, occurrence, pending):
    if not occurrence.token or not host.state.delayed_triggers:
        return
    from ..trigger_processing import TriggerProcessingOwner

    identity = ContinuousObjectIdentity(occurrence.object_id, occurrence.previous_logical_object_id)
    owner = TriggerProcessingOwner(host)
    for trigger in owner.matching_delayed_triggers(_DEPARTURE, {_TOKEN_CONDITION: identity.to_dict()}):
        pending.append(owner.materialize_delayed_trigger(trigger))

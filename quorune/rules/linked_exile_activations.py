"""Read the activated abilities of current creature cards in one public exile link."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..continuous_effect_model import ContinuousObjectIdentity
from ..fixed_token_production import food_token_effect
from ..granted_activation_model import LinkedExileActivatedGrant
from ..linked_ability_exile_state import current_linked_ability_exile
from ..linked_exile_activation_model import (
    LINKED_ACTIVATION_BINDING, LINKED_ACTIVATION_PAIR, LINKED_EXILE_ACTIVATION_CAPABILITY,
    LINKED_SELF_ACTIVATION_CAPABILITY, LINKED_SELF_ACTIVATION_FIELD, LINKED_SELF_ACTIVATION_RECEIPT,
    read_self_activation_receipt, self_activation_receipt, validate_grant_pair,
)
from ..linked_exile_return_model import validate_linked_ability_binding
from ..replacement.face_status_copy import current_copy_history
from ..replacement.immutable import thaw_value
from .activation.query import bind_creature_donor_activations
from .effect_shape_walkers import nested_effects


LINKED_ACTIVATION_TRIGGER_DEPENDENCIES = (
    LINKED_EXILE_ACTIVATION_CAPABILITY,
    "card.exile.public_graveyard", "resolution.effect.fixed_homogeneous_target_set",
    "target.revalidate_resolution", "token.creation.fixed_definition",
    "trigger.effect.fixed_event", "trigger.event.normalized_public_action",
    "trigger.event.normalized_zone_change", "trigger.placement.apnap", "trigger.subscription.fixed_multi_event",
    "zone.exile.linked_ability_pair",
)


def exile_target_schema():
    return {"zones": ["graveyard"], "categories": ["card"], "owner_relation": "any", "up_to": 1}


def _source_subscriptions():
    return {"event_subscriptions": [
        {"event": event, "condition": {"field": "card", "op": "eq", "value": "$source.ref"}}
        for event in ("permanent.enter", "creature.attacks")
    ]}


def graveyard_exile_and_food_effects(binding=None):
    exile = {"op": "exile_public_graveyard_targets", "cards": "$targets", "maximum_targets": 1}
    if binding is not None:
        validate_linked_ability_binding(binding)
        exile.update({LINKED_ACTIVATION_BINDING: binding, LINKED_ACTIVATION_PAIR: "$context." + LINKED_ACTIVATION_PAIR})
    return (exile, food_token_effect(1))


@dataclass(frozen=True, slots=True)
class GrantOrigin:
    """Identify a particular copy effect without leaking its copiable values."""
    incarnation: str
    copy_scope: str | None
    timestamp: int

    @classmethod
    def from_card(cls, card):
        history = current_copy_history(card)
        scope = None
        if history.effective.values is not None:
            scope = history.ordered[-1][0].value if history.ordered else "permanent"
        return cls(card.logical_object_id, scope, history.effective.timestamp)

    def binding(self, donor: "GrantOrigin") -> str:
        # bind_donor_activation_catalog also includes the donor incarnation and
        # ability id. Keep native bindings byte-compatible with saved actions.
        if self.copy_scope is None and donor.copy_scope is None:
            return self.incarnation
        from json import dumps

        return dumps(("copy-grant-v1", self.incarnation, self.copy_scope, self.timestamp,
                      donor.copy_scope, donor.timestamp), separators=(",", ":"))


def source_pair(source, binding):
    validate_linked_ability_binding(binding)
    origin = GrantOrigin.from_card(source)
    if origin.copy_scope is None:
        return binding
    return f"{binding}:{origin.copy_scope}:{origin.timestamp}"


def linked_exile_activation_trigger_context(source, program):
    if LINKED_EXILE_ACTIVATION_CAPABILITY not in program.capability_dependencies or not program.effects:
        return {}
    binding = program.effects[0].get(LINKED_ACTIVATION_BINDING)
    if binding is None:
        return {}
    pair = LinkedExileActivatedGrant(source.object_id, source.logical_object_id, source_pair(source, binding))
    return {LINKED_ACTIVATION_PAIR: pair.to_dict()}


def is_graveyard_exile_and_food_trigger(program, *, event_condition):
    return (program.event == "permanent.enter" and program.active_zone == "battlefield"
            and not program.handlers and getattr(program, "cost_schema", getattr(program, "cost", None)) is None
            and thaw_value(program.target_schema) == exile_target_schema()
            and thaw_value(event_condition) == _source_subscriptions())


def linked_exile_activation_runtime_dependencies(program):
    nested = tuple(nested_effects((*program.effects, *program.handlers)))
    if any(LINKED_SELF_ACTIVATION_RECEIPT in row for row in nested):
        raise ValueError("A persisted program cannot declare an announced linked activation receipt")
    if any(LINKED_SELF_ACTIVATION_FIELD in row for row in nested):
        return self_linked_activation_dependencies(program)
    if not any(LINKED_ACTIVATION_PAIR in row or LINKED_ACTIVATION_BINDING in row for row in nested):
        return ()
    effects = tuple(thaw_value(row) for row in program.effects)
    binding = effects[0].get(LINKED_ACTIVATION_BINDING) if effects else None
    if (binding is None or effects != graveyard_exile_and_food_effects(binding)
            or not is_graveyard_exile_and_food_trigger(program, event_condition=program.event_condition)):
        raise ValueError("Linked activation exile requires the complete entry-or-attack trigger")
    return LINKED_ACTIVATION_TRIGGER_DEPENDENCIES


def is_closed_linked_exile_activation_program(program):
    try:
        required = linked_exile_activation_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def linked_exile_activated_abilities(host, recipient, fragments):
    """Use the ordinary activation authority with the Food as its actual source."""
    grants = tuple(fragment for fragment in fragments if isinstance(fragment, LinkedExileActivatedGrant))
    if not grants or recipient.zone != "battlefield" or recipient.phased_out:
        return ()
    result = []
    for grant in grants:
        source = ContinuousObjectIdentity(grant.source_object_id, grant.source_logical_object_id)
        for exiled in current_linked_ability_exile(host, source=source, ability_pair=validate_grant_pair(grant.pair)):
            donor = host.state.cards[exiled.object_id]
            if donor.face_down:
                continue
            result.extend(bind_creature_donor_activations(
                host, donor, binding_identity=f'{grant.source_logical_object_id}:{grant.pair}',
                ability_prefix='linked-exile', first_line_index=30_000 + len(result),
            ))
    return tuple(result)


_SELF_EXILE_SCOPES = {
    "exile_public_graveyard_card": (
        {"zones": ["graveyard"], "categories": ["card"], "owner_relation": "you",
         "count": 1, "types_any": ["creature"]},
        "card.exile.public_graveyard",
    ),
    "exile_permanent": (
        {"zones": ["battlefield"], "categories": ["permanent"], "count": 1, "types_any": ["creature"]},
        "permanent.exile.effect",
    ),
}
_SELF_COUNTER = {"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1",
                 "amount": 1, "source": "$source"}
_SELF_MANA_ONLY_FIELDS = {
    "complex_symbols": [], "tap_source": False, "untap_source": False, "discard_source": False,
    "sacrifice_source": False, "exile_source": False, "life_payment": 0, "energy_payment": 0,
    "loyalty_delta": None, "source_counter_removal_cost": None, "choices": [], "uncompiled_costs": [],
}


def _closed_self_linked_cost(cost):
    if not isinstance(cost, Mapping) or set(cost) != {*_SELF_MANA_ONLY_FIELDS, "text", "mana"}:
        return False
    mana = cost.get("mana")
    return (
        type(cost["text"]) is str and bool(cost["text"])
        and isinstance(mana, Mapping) and set(mana) == {"W", "U", "B", "R", "G", "C", "GENERIC"}
        and all(type(value) is int and value >= 0 for value in mana.values())
        and sum(mana.values()) > 0
        and all(type(cost[key]) is type(value) and cost[key] == value for key, value in _SELF_MANA_ONLY_FIELDS.items())
    )


def _matches_self_linked_catalog(program, cost, schema):
    # A source node has no catalog yet. The generated program must own its one
    # ordinary activation catalog entry, with no second runtime component.
    if not hasattr(program, "cost_schema"):
        return not program.handlers
    if len(program.handlers) != 1:
        return False
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    try:
        ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    except (TypeError, ValueError, KeyError):
        return False
    return (
        program.ability_id == f"ability:{ability.ability_id}" and ability.compiled_cost
        and ability.cost_text == cost["text"] and dict(ability.mana) == cost["mana"]
        and ability.zones == ("battlefield",) and thaw_value(ability.target_schema) == schema
    )


def self_linked_activation_scope(program, *, marked):
    """Validate the complete mana-only activated exile and ordinary source counter."""
    if (program.event != "activate" or program.active_zone != "battlefield"
            or program.event_condition is not None or len(program.effects) != 2):
        return None
    first, counter = (thaw_value(effect) for effect in program.effects)
    if not isinstance(first, Mapping) or not isinstance(counter, Mapping):
        return None
    operation = first.get("op")
    expected = _SELF_EXILE_SCOPES.get(operation)
    schema = thaw_value(program.target_schema)
    fields = {"op", "card", LINKED_SELF_ACTIVATION_FIELD} if marked else {"op", "card"}
    cost = thaw_value(getattr(program, "cost_schema", getattr(program, "cost", None)))
    if (
        expected is None or set(first) != fields or first["card"] != "$target.0"
        or not isinstance(schema, Mapping) or type(schema.get("count")) is not int or schema != expected[0]
        or type(counter.get("amount")) is not int or counter != _SELF_COUNTER
        or not _closed_self_linked_cost(cost) or not _matches_self_linked_catalog(program, cost, schema)
    ):
        return None
    if marked:
        validate_linked_ability_binding(first[LINKED_SELF_ACTIVATION_FIELD])
    return expected[1]


def self_linked_activation_dependencies(program):
    hits = tuple(row for row in nested_effects((*program.effects, *program.handlers)) if LINKED_SELF_ACTIVATION_FIELD in row)
    owner = self_linked_activation_scope(program, marked=True)
    if len(hits) != 1 or owner is None:
        raise ValueError("A self-linked activation requires its exact announced exile and original counter")
    return (owner, LINKED_SELF_ACTIVATION_CAPABILITY, "zone.exile.linked_ability_pair",
            "target.revalidate_resolution", "counter.producer.fixed_effect")


def capture_self_linked_activation(host, program, source, ability):
    """Seal native and copied native pairs before payment; borrowed halves have no pair."""
    if program is None or not program.effects or LINKED_SELF_ACTIVATION_FIELD not in program.effects[0]:
        return {}
    dependencies = self_linked_activation_dependencies(program)
    if (not set(dependencies) <= set(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)):
        raise ValueError("A linked activation has no trusted pair authority")
    binding = program.effects[0][LINKED_SELF_ACTIVATION_FIELD]
    from ..abilities import ActivatedAbility

    native = tuple(
        value if isinstance(value, ActivatedAbility) else ActivatedAbility.from_dict(value)
        for value in host._effective_card_data(source).get("activated_abilities", ())
    )
    has_companion = any(
        value.ability_id == ability.ability_id and host._semantic_key_for_ability(source, value) == program.key
        for value in native
    )
    identity = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
    pair = source_pair(source, binding) if has_companion else None
    return {LINKED_SELF_ACTIVATION_RECEIPT: self_activation_receipt(identity, binding, pair)}


def retain_committed_self_activation_form(source, receipt):
    """Preserve the announced native copy before a later copy can replace it."""
    if not receipt:
        return
    identity, binding, pair = read_self_activation_receipt(receipt[LINKED_SELF_ACTIVATION_RECEIPT])
    if (pair is not None and source.zone == "battlefield"
            and identity == ContinuousObjectIdentity(source.object_id, source.logical_object_id)
            and pair == source_pair(source, binding)):
        from ..entry_results import retain_linked_copy_forms

        retain_linked_copy_forms(source)


def bind_self_linked_activation_exile(host, item, effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (
        program is None or not is_closed_linked_exile_activation_program(program)
        or not host.semantic_program_is_current_trusted(program)
        or thaw_value(program.effects[0]) != thaw_value(effect)
        or item.kind != "activated_ability" or item.context.get("currently_resolving") is not True
        or item.context.get("targets_revalidated") is not True or len(item.targets) != 1
        or type(item.targets[0]) is not str or not item.targets[0]
    ):
        raise ValueError("Linked exile requires its original resolving ability and live declared target")
    value = item.context.get(LINKED_SELF_ACTIVATION_RECEIPT)
    source, binding, pair = read_self_activation_receipt(value)
    if (
        source != ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))
        or binding != effect.get(LINKED_SELF_ACTIVATION_FIELD)
    ):
        raise ValueError("Linked exile lost its original announced source and pair")
    # A granted activation without its linked static sibling still executes its ordinary body.
    return {
        "op": effect["op"], "card": item.targets[0],
        **({LINKED_SELF_ACTIVATION_RECEIPT: thaw_value(value)} if pair is not None else {}),
    }


def self_link_for_exile_intent(effect, source_context):
    source, _binding, pair = read_self_activation_receipt(effect[LINKED_SELF_ACTIVATION_RECEIPT])
    if (pair is None or source_context is None
            or (source_context.object_id is not None
                and source != ContinuousObjectIdentity(source_context.object_id, source_context.logical_object_id))):
        raise ValueError("A linked exile intent needs its announced source and matching companion")
    return source, pair

"""Retain a current source's new exile and return only its prior bound cards."""

from collections.abc import Mapping

from ..conditional_exile_model import (
    ConditionalExileBinding, conditional_return_objects, conditional_source_remains, source_conditional_bindings,
)
from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..linked_exile_return_model import (
    CONDITIONAL_EXILE_CAPABILITY, LINKED_EXILE_RETURN_CAPABILITY, OWNER_FRONT_FACE_UP_RETURN_VERSION,
    ExiledObjectIdentity, LinkedExileReturnSpec,
)
from ..replacement.immutable import FrozenMap, thaw_value
from ..selection.target_query import target_identity_matches_snapshot
from ..zone_transitions import ZoneTransitionOwner


CAPABILITY = "zone.exile_until_source_departure.replace_prior_linked_creatures"
MECHANIC = "replace-prior-linked-creature-exile"
TEMPLATE = "enters-or-attacks-replace-prior-linked-creature-exile-v1"
FIELD = "replace_linked_creature_exile"
RECEIPT = "replace_linked_creature_exile_prior"
_SUFFIX = ":replace-prior-creature-exile"
_TARGET = FrozenMap({"zones": ["battlefield"], "categories": ["permanent"],
                     "up_to": 1, "types_any": ["creature"], "source_exclusion": True})
_CONDITION = FrozenMap({"event_subscriptions": [
    {"event": event, "condition": {"field": "card", "op": "eq", "value": "$source.ref"}}
    for event in ("permanent.enter", "creature.attacks")
]})
DEPENDENCIES = (
    CAPABILITY, CONDITIONAL_EXILE_CAPABILITY, LINKED_EXILE_RETURN_CAPABILITY,
    "target.revalidate_resolution", "trigger.subscription.fixed_multi_event",
)


def effects():
    return ({"op": "linked_exile_return", "card": "$target.0", FIELD: "retain"},
            {"op": "return_linked_exiled_objects", FIELD: "return_prior"})


def compiled():
    return TEMPLATE, effects(), thaw_value(_TARGET), (MECHANIC, "cr-115-targets")


def node_capabilities(*, effects, target_schema, mechanic_ids):
    if (MECHANIC not in mechanic_ids or not isinstance(target_schema, Mapping)
            or type(target_schema.get("up_to")) is not int or FrozenMap(target_schema) != _TARGET
            or thaw_value(effects) != list(compiled()[1])):
        return ()
    return DEPENDENCIES


def program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and not any(FIELD in effect for effect in program.effects)):
        return ()
    required = node_capabilities(effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage)
    if (not required or (program.event, program.active_zone) != ("permanent.enter", "battlefield")
            or FrozenMap(program.event_condition or {}) != _CONDITION or program.cost_schema is not None or program.handlers):
        raise ValueError("The replacing exile needs its original enters-or-attacks ability")
    return required


def is_closed_replacing_exile_program(program):
    try:
        required = program_dependencies(program)
    except ValueError:
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def belongs_to_replacing_exile(binding):
    return binding.binding_id.endswith(_SUFFIX)


def _trusted_trigger(host, item):
    program = host.semantics.get(item.semantic_key)
    if (program is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("currently_resolving") is not True
            or not program_dependencies(program) or not host.semantic_program_is_current_trusted(program)):
        raise GameRuleError("The linked exile must use its own original resolving trigger")
    return program


def validate_bound_linked_target(effect):
    if (set(effect) - {"_runtime_source", "_replacement_selections", "reason"} != {"op", "card", FIELD}
            or effect.get("op") != "linked_exile_return" or effect.get(FIELD) != "retain"
            or type(effect["card"]) is not str or not effect["card"]):
        raise ValueError("The linked exile requires one current original target")


def apply_current_exile(host, item, effect, *, actor, reason):
    validate_bound_linked_target(effect)
    if (item.controller != actor or item.context.get("targets_revalidated") is not True or RECEIPT in item.context):
        raise GameRuleError("The linked exile must use one unspent original target")
    program = _trusted_trigger(host, item)
    identity = ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))
    if not conditional_source_remains(identity, host.state.cards):
        return ()
    target = effect["card"]
    snapshot = item.context.get("target_snapshots", {}).get(target)
    if (target not in item.targets or not isinstance(snapshot, Mapping)
            or not target_identity_matches_snapshot(host, target, snapshot)):
        return ()
    permanent = host._resolve_object(actor, target, zones={"battlefield"})
    if permanent.phased_out or permanent.object_id == identity.object_id:
        return ()
    source_card = host.state.cards[identity.object_id]
    pair = f":{program.key}{_SUFFIX}"
    prior = [
        ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id).to_dict()
        for binding in source_conditional_bindings(source_card) if binding.binding_id.endswith(pair)
        for card in conditional_return_objects(binding, host.state.cards)
    ]
    from ..semantic_runtime.triggered_token_movement import capture_triggered_token_move_cause

    owner = ZoneTransitionOwner(host)
    moved = owner.move_cards_simultaneously(
        ((permanent.object_id, "exile"),), reason=reason,
        triggered_movement_cause=capture_triggered_token_move_cause(host, item, actor),
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )
    committed = tuple(card for card in moved if card.zone == "exile")
    if not committed:
        return ()
    if conditional_source_remains(identity, host.state.cards):
        retained = tuple(ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id)
                         for card in committed if card.is_card_object and not card.is_token and not card.is_spell_copy)
        if retained:
            owner.remember_conditional_exile(ConditionalExileBinding(item.ref+pair, identity, retained))
    item.context[RECEIPT] = prior
    return tuple(card.ref for card in committed)


def bind_prior_exiles(host, item, effect):
    _trusted_trigger(host, item)
    if FrozenMap(effect) != FrozenMap(effects()[1]):
        raise GameRuleError("Only the original linked return can release prior exiles")
    objects = item.context.get(RECEIPT)
    if not objects:
        return None
    if not isinstance(objects, (list, tuple)):
        raise GameRuleError("Prior linked exile receipt is malformed")
    actual = tuple(ExiledObjectIdentity.from_dict(row) for row in objects)
    return {
        "op": "return_linked_exiled_objects", "objects": [value.to_dict() for value in actual],
        "spec": LinkedExileReturnSpec(schema_version=OWNER_FRONT_FACE_UP_RETURN_VERSION).to_dict(),
    }

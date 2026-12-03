"""Closed identities for an activated-ability grant from linked exile."""

from typing import Mapping


LINKED_EXILE_ACTIVATION_CAPABILITY = "continuous.ability.linked_exile_activations"
LINKED_EXILE_ACTIVATION_HANDLER = "continuous.ability.linked-exile-activated.v1"
LINKED_EXILE_ACTIVATION_EVENT = "characteristics.evaluate"
LINKED_ACTIVATION_BINDING = "linked_activation_binding"
LINKED_ACTIVATION_PAIR = "linked_activation_pair"


def validate_grant_pair(pair: str) -> str:
    from .linked_exile_return_model import validate_linked_ability_binding
    from .replacement.face_status_copy import CopyExpiry

    if type(pair) is not str:
        raise ValueError("A linked activation grant requires its exact ability pair")
    domain, separator, remainder = pair.partition(":")
    identity, suffix, copy = remainder.partition(":")
    validate_linked_ability_binding(domain + separator + identity)
    if suffix:
        scope, delimiter, timestamp = copy.partition(":")
        if (scope not in {"permanent", *(item.value for item in CopyExpiry)} or not delimiter
                or not timestamp.isascii() or not timestamp.isdecimal()
                or (len(timestamp) > 1 and timestamp.startswith("0"))):
            raise ValueError("A linked activation grant requires its exact copied pair")
    return pair


def grant_descriptor(binding: str) -> dict:
    from .linked_exile_return_model import validate_linked_ability_binding

    validate_linked_ability_binding(binding)
    return {"handler_id": LINKED_EXILE_ACTIVATION_HANDLER, "schema_version": 1,
            "event": LINKED_EXILE_ACTIVATION_EVENT, "binding_id": binding}


def descriptor_binding(descriptor: Mapping) -> str:
    if not isinstance(descriptor, Mapping) or type(descriptor.get("schema_version")) is not int:
        raise ValueError("A linked activation grant requires a versioned descriptor")
    binding = descriptor.get("binding_id")
    if dict(descriptor) != grant_descriptor(binding):
        raise ValueError("A linked activation grant has a closed descriptor")
    return binding


LINKED_SELF_ACTIVATION_CAPABILITY = "continuous.ability.linked_self_exile_activations"
LINKED_SELF_ACTIVATION_HANDLER = "continuous.ability.linked-self-exile-activated.v1"
LINKED_SELF_ACTIVATION_FIELD = "linked_self_activation_binding"
LINKED_SELF_ACTIVATION_RECEIPT = "_linked_self_activation_receipt"


def self_grant_descriptor(binding):
    descriptor = grant_descriptor(binding)
    return {**descriptor, "handler_id": LINKED_SELF_ACTIVATION_HANDLER}


def self_descriptor_binding(descriptor):
    if not isinstance(descriptor, Mapping) or type(descriptor.get("schema_version")) is not int:
        raise ValueError("A self-linked activation grant requires its explicit descriptor version")
    binding = descriptor.get("binding_id")
    if dict(descriptor) != self_grant_descriptor(binding):
        raise ValueError("A self-linked activation grant has a closed descriptor")
    return binding


def self_activation_receipt(source, binding, pair):
    from .continuous_effect_model import ContinuousObjectIdentity
    from .linked_exile_return_model import validate_linked_ability_binding

    if not isinstance(source, ContinuousObjectIdentity):
        raise ValueError("A linked activation receipt requires the original source incarnation")
    validate_linked_ability_binding(binding)
    if pair is not None:
        validate_grant_pair(pair)
        if pair != binding and not pair.startswith(binding + ":"):
            raise ValueError("The activation receipt cannot use another linked pair")
    return {
        "schema_version": 1, "source": source.to_dict(), "binding": binding, "pair": pair,
    }


def read_self_activation_receipt(value):
    from .continuous_effect_model import ContinuousObjectIdentity
    from .replacement.immutable import thaw_value

    if not isinstance(value, Mapping) or type(value.get("schema_version")) is not int:
        raise ValueError("A linked activation receipt requires its explicit version")
    source = ContinuousObjectIdentity.from_dict(value.get("source"))
    binding, pair = value.get("binding"), value.get("pair")
    if thaw_value(value) != self_activation_receipt(source, binding, pair):
        raise ValueError("A linked activation receipt has a closed shape")
    return source, binding, pair

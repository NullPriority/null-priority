"""Closed announced-X public reveal and its library/zone transaction dependencies."""

from collections.abc import Mapping

from ..query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import FrozenMap
from .rdup_5_common import single_effect_node_capabilities

OPERATION = "announced_revealed_permanents"
MECHANIC = "announced-revealed-permanent-set"
CAPABILITY = "library.reveal.announced_permanent_set"
PERMANENT_TYPES = frozenset(("artifact", "battle", "creature", "enchantment", "land", "planeswalker"))
ARTIFACT_REVEAL_VERSION = 2
DEPENDENCIES = (
    CAPABILITY, DECLARED_AMOUNT_CAPABILITY, "library.select.fixed_controller",
    "zone.change.destination_replacement", "zone.graveyard.ordered_simultaneous_arrival",
    "attachment.aura.simple_object", "attachment.aura.typed_restriction",
)


def announced_permanent_reveal_effect(*, artifacts_only=False):
    version = ARTIFACT_REVEAL_VERSION if artifacts_only else 1
    return {"op": OPERATION, "schema_version": version, "player": "$controller", "amount": CastXAmountSpec().to_dict()}


def validate_announced_permanent_reveal(effect, *, actor=None):
    if not isinstance(effect, Mapping):
        raise ValueError("An announced permanent reveal requires a closed instruction")
    version = effect.get("schema_version")
    if type(version) is not int or version not in (1, ARTIFACT_REVEAL_VERSION):
        raise ValueError("Unknown announced permanent reveal scope")
    if actor is None:
        original = announced_permanent_reveal_effect(artifacts_only=version == ARTIFACT_REVEAL_VERSION)
        if FrozenMap(effect) != FrozenMap(original):
            raise ValueError("An announced permanent reveal requires the original locked X")
        return
    if (set(effect) != {"op", "schema_version", "player", "amount"} or effect.get("op") != OPERATION
            or effect.get("player") != actor or type(effect.get("amount")) is not int or effect["amount"] < 0):
        raise ValueError("An announced permanent reveal requires its original player and resolved nonnegative X")


def announced_permanent_reveal_node_capabilities(*, effects, target_schema, mechanic_ids):
    return single_effect_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        mechanic=MECHANIC, payload_dependencies_fn=validate_announced_permanent_reveal,
        capabilities=DEPENDENCIES,
    )


def announced_permanent_reveal_payload_dependencies(effect):
    if effect.get("op") != OPERATION:
        return ()
    validate_announced_permanent_reveal(effect)
    return DEPENDENCIES


def is_closed_announced_permanent_reveal_program(program):
    required = announced_permanent_reveal_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return ((program.event, program.active_zone) == ("resolve", "stack")
            and bool(required) and set(required).issubset(program.capability_dependencies))

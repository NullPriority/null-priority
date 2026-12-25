"""Executable shape and independent runtime minimum for land untap choices."""
from collections.abc import Mapping

from ..untargeted_untap_model import (
    FixedLandUntapChoiceSpec, UNTARGETED_UNTAP_OPERATION,
    UNTARGETED_UNTAP_CAPABILITY, UNTARGETED_UNTAP_MECHANIC,
)
from .rdup_5_common import single_effect_node_capabilities


def untargeted_untap_payload_dependencies(value):
    if not isinstance(value, Mapping) or value.get('op') != UNTARGETED_UNTAP_OPERATION:
        return ()
    spec = FixedLandUntapChoiceSpec.from_effect(value)
    if value["player"] != ("$context.player" if spec.scheduled else "$controller"):
        raise ValueError("Land untap requires its resolving controller or exact scheduled participant")
    return (UNTARGETED_UNTAP_CAPABILITY, 'permanent.untap.effect')


def scheduled_land_untap_candidates(host, actor):
    from .untap_permissions import untap_is_permitted

    return tuple(sorted(
        row.ref for row in host.affected_permanent_object_rows(actor)
        if row.zone == "battlefield" and row.controller == actor and row.tapped and not row.phased_out
        and "land" in row.types and untap_is_permitted(host, host.state.cards[row.object_id])
    ))


def fixed_land_untap_choice_capabilities(*, effects, target_schema, mechanic_ids):
    return single_effect_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        mechanic=UNTARGETED_UNTAP_MECHANIC,
        payload_dependencies_fn=untargeted_untap_payload_dependencies,
    )


def is_closed_fixed_land_untap_choice_program(program):
    required = fixed_land_untap_choice_capabilities(
        effects=program.effects, target_schema=program.target_schema,
        mechanic_ids=program.coverage,
    )
    return bool(required) and set(required) <= set(program.capability_dependencies)

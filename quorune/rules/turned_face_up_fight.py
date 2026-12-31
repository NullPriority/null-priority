"""A turned-up creature fights a target chosen by the trigger controller."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..creature_power_damage_model import (
    CREATURE_POWER_DAMAGE_CAPABILITY, CREATURE_POWER_DAMAGE_MECHANIC, CREATURE_POWER_DAMAGE_OPERATION,
    OCCURRENCE_POWER_DAMAGE_CONTEXT, OCCURRENCE_POWER_DAMAGE_LKI,
    OCCURRENCE_POWER_DAMAGE_SOURCE, OCCURRENCE_POWER_DAMAGE_VERSION,
)
from ..face_up_effect_model import TURN_FACE_UP_EVENT

CAPABILITY = "trigger.turned_face_up.optional_creature_fight"
TEMPLATE = "controlled-turn-up-optional-fight-v1"
COVERAGE = "controlled_turn_up_optional_fight"
REQUIREMENTS = (
    CAPABILITY, "trigger.event.normalized_public_action", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "effect.choice.optional_fixed", CREATURE_POWER_DAMAGE_CAPABILITY,
    "resolution.event_object.fixed_result", "damage.amount.positive",
    "damage.result.multitype_permanent", "target.revalidate_resolution",
)


def condition():
    # CR 603.4 and 708.8. Check the permanent after it has turned up.
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "types", "op": "contains_any", "value": ["creature"]},
    ]}


def target():
    return {
        "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
        "controller_relation": "opponent", "count": 1,
    }


def optional_fight():
    # The choice is made on resolution. Only the opposing creature is targeted.
    return {
        "op": "offer_optional_effect", "player": "$controller",
        "effects": [{
            "op": CREATURE_POWER_DAMAGE_OPERATION, "schema_version": OCCURRENCE_POWER_DAMAGE_VERSION,
            "kind": "fight", "source": OCCURRENCE_POWER_DAMAGE_SOURCE,
            "source_lki": OCCURRENCE_POWER_DAMAGE_LKI, "target": "$target.0",
            "target_must_be_creature": True,
        }],
    }


def result():
    return (
        TEMPLATE, (optional_fight(),), target(),
        ("fixed-optional-effect-choice", CREATURE_POWER_DAMAGE_MECHANIC, "fight", "cr-115-targets", "cr-120-damage"),
    )


def runtime_requirements(program, leaves):
    """Recover both roles independently of declared dependencies and coverage."""
    if (CAPABILITY not in getattr(program, "capability_dependencies", ())
            and COVERAGE not in getattr(program, "coverage", ())
            and not (leaves and program.event == TURN_FACE_UP_EVENT)):
        return ()
    if ((program.event, program.active_zone) != (TURN_FACE_UP_EVENT, "battlefield")
            or not {COVERAGE, CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"} <= set(program.coverage)
            or "one_or_more_event_batch" in program.coverage or program.trigger_limit is not None
            or program.handlers or program.cost_schema is not None
            or program.event_condition != condition() or program.target_schema != target()
            or len(leaves) != 1 or len(program.effects) != 1 or program.effects[0] != optional_fight()):
        raise ValueError("Turn-up fight requires one controlled creature event, target and optional fight")
    from .creature_power_damage_capability_shapes import _occurrence_power_damage_capabilities

    owners = _occurrence_power_damage_capabilities(
        leaves[0], program.target_schema, ("cr-115-targets", "cr-120-damage"),
    )
    if not owners:
        raise ValueError("Turn-up fight has no closed occurrence damage supplier")
    return tuple(sorted({*REQUIREMENTS, *owners}))


def _fighter(host, context):
    reference = context.get("card")
    oid = context.get("object_id")
    identity = context.get("logical_object_id")
    if (not all(isinstance(value, str) and value for value in (reference, oid, identity))
            or context.get("object_ref") != reference
            or context.get("card_object_identity", identity) != identity):
        raise ValueError("Turn-up fight requires one original public permanent")
    card = host.state.cards.get(oid)
    if (card is None or card.ref != reference or card.logical_object_id != identity
            or card.zone != "battlefield" or card.phased_out):
        return None
    types = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0]
    return card if "creature" in types else None


def capture_turn_up_fighter(host, context):
    from ..creature_power_damage import occurrence_creature_power_snapshot, validate_occurrence_power_snapshot

    card = _fighter(host, context)
    if card is None or card.controller != context.get("controller") or "creature" not in context.get("types", ()):
        raise ValueError("Turn-up fight lost its triggering creature")
    identity = {"card_object_identity": card.logical_object_id}
    snapshot, _ = validate_occurrence_power_snapshot(
        {**context, **identity}, occurrence_creature_power_snapshot(host, card),
    )
    return {**identity, OCCURRENCE_POWER_DAMAGE_CONTEXT: snapshot}


def still_a_creature(host, context):
    """Only creature status is intervening. Control need not persist."""
    from ..creature_power_damage import validate_occurrence_power_snapshot

    if context.get("event") != TURN_FACE_UP_EVENT:
        raise ValueError("Turn-up fight has a different trigger event")
    validate_occurrence_power_snapshot(context, context.get(OCCURRENCE_POWER_DAMAGE_CONTEXT))
    return _fighter(host, context) is not None

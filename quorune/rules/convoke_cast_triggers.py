"""Closed cast occurrence and ordered controller result for a spell with convoke."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap
from .fixed_controller_effect_shapes import fixed_controller_effect_sequence_node_capabilities


CAPABILITY = "trigger.event.other_convoke_cast_scry_draw"
TEMPLATE = "other-convoke-cast-scry-draw-v1"
RESULT = (
    "resolution.effect_sequence.fixed_controller",
    "library.scry.fixed_controller",
    "zone.draw.library_to_hand",
)
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.event.spell_cast_keyword",
    "trigger.effect.fixed_event", "trigger.placement.apnap", *RESULT,
)


def condition():
    # These are the committed stack spell's characteristics, never its payment choices.
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "card", "op": "ne", "value": "$source.ref"},
        {"field": "keywords", "op": "contains_any", "value": ["convoke"]},
    ]}


def is_scry_then_draw(effects, target_schema, mechanics):
    if len(effects) != 2 or target_schema is not None:
        return False
    scry, draw = effects
    if (type(scry.get("count")) is not int or type(draw.get("count")) is not int
            or draw.get("private") is not True
            or dict(scry) != {"op": "scry", "player": "$controller", "count": 2}
            or dict(draw) != {"op": "draw", "player": "$controller", "count": 1, "private": True}):
        return False
    return set(fixed_controller_effect_sequence_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
    )) == set(RESULT)


def runtime_dependencies(program):
    marker = (getattr(program, "provenance", None) or {}).get("template_id") == TEMPLATE
    if not marker and CAPABILITY not in getattr(program, "capability_dependencies", ()):
        return ()
    if (not marker or (program.event, program.active_zone) != ("spell.cast", "battlefield")
            or program.provenance.get("granted_only") or program.handlers
            or program.cost_schema is not None or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition())
            or not is_scry_then_draw(program.effects, program.target_schema, program.coverage)):
        raise ValueError("The original other-spell convoke subscription requires scry two then draw one")
    return DEPENDENCIES


def committed_keywords(host, proposal, card, program, item, effective, cast_type_line):
    """Capture the selected spell after costs and before updating historic ordinal."""
    keywords = tuple(effective.get("keywords") or ())
    if not any(CAPABILITY in p.capability_dependencies
               for p in host.semantics.programs_for_event("spell.cast")):
        return keywords
    from ..compiled_cast_costs import compiled_convoke_specs
    from ..semantic_runtime.draw_library_03_runtime import peri_brown_grants_convoke
    from ..semantic_runtime.spell_payment_grants import (
        active_spell_payment_grants, matching_spell_payment_kinds,
    )

    # A printed keyword summary alone is insufficient. The selected face must
    # have the compiled ability, or a live provider must supply it to this spell.
    other = tuple(k for k in keywords if k.casefold() != "convoke")
    seat = proposal.seat
    if not card.face_down and compiled_convoke_specs(host, card.oracle_id, spell_program=program):
        return (*other, "convoke")
    if "convoke" in item.context.get("next_spell_payment_grants", ()):
        return (*other, "convoke")
    grants = active_spell_payment_grants(host, seat)
    if "convoke" in matching_spell_payment_kinds(
        host, seat, card, grants, origin=proposal.origin,
        cast_type_line=cast_type_line, face_down=card.face_down,
    ):
        return (*other, "convoke")
    if not card.face_down and peri_brown_grants_convoke(
        host, seat, host.card_record(card), schema={"type_line": cast_type_line},
    ):
        return (*other, "convoke")
    return other

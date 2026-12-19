"""Optional self-death graveyard exile with a CR 603.12 reflexive consequence."""

from __future__ import annotations

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..errors import GameRuleError
from ..reflexive_trigger_model import BOUND_REFLEXIVE_PROGRAM_VERSION, ReflexiveTriggerProgram
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects
from .source_references import SourceReferenceSpec


OPERATION = "exile"
FIELD = "self_death_exile_reflexive"
TEMPLATE = "self-death-optional-exile-reflexive-exile-opponents-creatures-v1"
EVENT = "creature.dies.self"
_CONSEQUENCE_TEXT = "for each opponent, exile up to one target creature that player controls."
DEPENDENCIES = (
    "effect.choice.optional_fixed",
    "trigger.reflexive.fixed_action_result",
    "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "permanent.exile.effect",
    "resolution.effect.fixed_homogeneous_target_set",
    "target.cardinality.any_number",
    "target.revalidate_resolution",
    "target.set.one_per_player",
)


def consequence_program() -> ReflexiveTriggerProgram:
    from ..compiler.per_player_target_sets import per_player_target_set_template

    compiled = per_player_target_set_template(_CONSEQUENCE_TEXT)
    if compiled is None:
        raise ValueError("The per-opponent creature exile consequence is unavailable")
    _, effects, target_schema, mechanics = compiled
    return ReflexiveTriggerProgram(
        effects, target_schema, mechanics, schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION,
    )


def child_effect() -> dict:
    return {
        "op": OPERATION,
        "schema_version": 1,
        FIELD: 1,
        "reflexive_program": consequence_program().to_dict(),
    }


def instruction() -> dict:
    return {
        "op": "offer_optional_effect",
        "player": "$controller",
        "effects": [child_effect()],
    }


def validate_child(effect: Mapping) -> None:
    if (
        not isinstance(effect, Mapping)
        or effect.get("op") != OPERATION
        or type(effect.get("schema_version")) is not int
        or type(effect.get(FIELD)) is not int
        or thaw_value(FrozenMap(effect)) != child_effect()
    ):
        raise ValueError("Self-death optional exile reflexive child is malformed")


def matches_clause(text: str, *, card_name: str) -> bool:
    import re

    normalized = " ".join(text.replace("’", "'").split())
    match = re.fullmatch(
        r"when (?P<source>.+?) dies, you may exile it\. when you do, "
        r"for each opponent, exile up to one target creature that player controls\.",
        normalized,
        re.IGNORECASE,
    )
    return match is not None and SourceReferenceSpec(card_name).matches(match.group("source"))


def program_dependencies(program) -> tuple[str, ...]:
    if not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if (
        (program.event, program.active_zone) != (EVENT, "battlefield")
        or program.event_condition is not None
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or len(program.effects) != 1
        or thaw_value(FrozenMap(program.effects[0])) != instruction()
    ):
        raise ValueError("Self-death optional exile reflexive requires its exact dies trigger")
    return DEPENDENCIES


def apply_self_death_exile_reflexive(host, effect: Mapping, *, actor: str, operation: str, reason: str):
    from ..continuous_effect_state import ResolutionEffectSource
    from ..target_source import (
        BOUND_TARGETING_SOURCE_VERSION, TARGETING_SOURCE_CONTEXT, capture_targeting_source,
    )
    from ..zone_transitions import ZoneTransitionOwner
    from .reflexive_triggers import _place_reflexive_trigger

    del operation
    clean = {k: v for k, v in effect.items() if k not in ("_runtime_source", "reason", "_replacement_selections")}
    try:
        validate_child(clean)
        source_meta = ResolutionEffectSource.from_effect(effect)
        item = next((entry for entry in host.state.stack if entry.ref == source_meta.stack_ref), None)
        program = host.semantics.get(item.semantic_key) if item is not None else None
        if (
            item is None
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor
            or actor not in host.active_seats
            or item.context.get("currently_resolving") is not True
            or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not program_dependencies(program)
            or not set(DEPENDENCIES).issubset(program.capability_dependencies)
        ):
            raise ValueError("Self-death exile reflexive lost its trusted resolving dies trigger")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    card = host.state.cards.get(item.source_object_id) if item.source_object_id else None
    expected_identity = item.context.get("graveyard_logical_object_id") or item.context.get("source_logical_object_id")
    if (
        card is None
        or card.zone != "graveyard"
        or (expected_identity and card.logical_object_id != expected_identity)
    ):
        return None
    prior_identity = card.logical_object_id
    ZoneTransitionOwner(host).move_card(
        card.object_id, "exile", reason=reason or "Optional self-death exile",
        semantic_events=True, replacement_selections=effect.get("_replacement_selections", ()),
    )
    current = host.state.cards.get(card.object_id)
    if current is None or current.zone != "exile" or current.logical_object_id == prior_identity:
        return None
    binding = capture_targeting_source(host, current, schema_version=BOUND_TARGETING_SOURCE_VERSION)
    consequence = consequence_program()
    return _place_reflexive_trigger(
        host, item, consequence, source_id=current.object_id,
        source_context={
            TARGETING_SOURCE_CONTEXT: binding.to_dict(),
            "source_logical_object_id": binding.logical_object_id,
        },
    )

"""Optional self-death graveyard exile with a CR 603.12 reflexive consequence."""

from __future__ import annotations

from collections.abc import Mapping

from ..errors import GameRuleError
from ..reflexive_trigger_model import BOUND_REFLEXIVE_PROGRAM_VERSION, ReflexiveTriggerProgram
from ..replacement.immutable import FrozenMap, thaw_value
from ..util import stable_json
from .dependency_validators import validate_effect_field_trigger_program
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


RETURN_TEMPLATE = "self-death-optional-exile-reflexive-return-creature-v1"
RETURN_CAPABILITY = "trigger.dies.optional_exile_self_reflexive_return_creature"
RETURN_VERSION = 2
RETURN_DEPENDENCIES = (
    RETURN_CAPABILITY, "effect.choice.optional_fixed", "trigger.reflexive.fixed_action_result",
    "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "target.ability_source.current_or_lki", "target.revalidate_resolution",
    "card.return.own_graveyard_to_owner_hand",
)


def _return_consequence():
    from ..compiler.return_to_hand_templates import TargetedOwnGraveyardReturnToHandEffectTemplate
    from .graveyard_card_targets import GraveyardCardTargetKind, targeted_own_graveyard_return_node_capabilities

    body = TargetedOwnGraveyardReturnToHandEffectTemplate(GraveyardCardTargetKind.CREATURE_CARD)
    required = targeted_own_graveyard_return_node_capabilities(
        effects=body.effects, target_schema=body.target_schema, mechanic_ids=body.mechanics,
    )
    if not required or not set(required) <= set(RETURN_DEPENDENCIES):
        raise ValueError("The reflexive graveyard return lacks its closed target and result")
    return ReflexiveTriggerProgram(
        body.effects, body.target_schema, body.mechanics, schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION,
    )


def consequence_program(version=1) -> ReflexiveTriggerProgram:
    if type(version) is not int or version not in (1, RETURN_VERSION):
        raise ValueError("Unknown self-death exile consequence")
    if version == RETURN_VERSION:
        return _return_consequence()

    from ..compiler.per_player_target_sets import per_player_target_set_template

    compiled = per_player_target_set_template(_CONSEQUENCE_TEXT)
    if compiled is None:
        raise ValueError("The per-opponent creature exile consequence is unavailable")
    _, effects, target_schema, mechanics = compiled
    return ReflexiveTriggerProgram(
        effects, target_schema, mechanics, schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION,
    )


def child_effect(version=1) -> dict:
    return {
        "op": OPERATION,
        "schema_version": 1,
        FIELD: version,
        "reflexive_program": consequence_program(version).to_dict(),
    }


def instruction(version=1) -> dict:
    return {
        "op": "offer_optional_effect",
        "player": "$controller",
        "effects": [child_effect(version)],
    }


def validate_child(effect: Mapping) -> None:
    if (
        not isinstance(effect, Mapping)
        or effect.get("op") != OPERATION
        or type(effect.get("schema_version")) is not int
        or type(effect.get(FIELD)) is not int
        or stable_json(thaw_value(FrozenMap(effect))) != stable_json(child_effect(effect[FIELD]))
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


def matches_return_clause(text: str, *, card_name: str) -> bool:
    import re

    match = re.fullmatch(
        r"When (?P<source>.+?) dies, you may exile (?:it|this card)\. When you do, "
        r"return target creature card from your graveyard to your hand\.",
        " ".join(text.split()), re.I,
    )
    return match is not None and (
        match["source"].casefold() == "this creature"
        or SourceReferenceSpec(card_name).matches(match["source"])
    )


def program_dependencies(program) -> tuple[str, ...]:
    from .effect_shape_walkers import nested_effects

    claims = [row for row in nested_effects((program.effects, program.handlers)) if FIELD in row]
    template = (getattr(program, "provenance", None) or {}).get("template_id")
    if not claims:
        if template in (TEMPLATE, RETURN_TEMPLATE) or RETURN_CAPABILITY in getattr(program, "capability_dependencies", ()):
            raise ValueError("Self-death exile lost its original instruction")
        return ()
    if len(claims) != 1:
        raise ValueError("Expected one self-death exile")
    validate_child(claims[0])
    version = claims[0][FIELD]
    returning = version == RETURN_VERSION
    if (returning and template != RETURN_TEMPLATE) or (
        not returning and (template == RETURN_TEMPLATE or RETURN_CAPABILITY in program.capability_dependencies)
    ):
        raise ValueError("The self-death consequence does not match the source template")
    return validate_effect_field_trigger_program(
        program,
        field=FIELD,
        event=EVENT,
        event_condition={},
        expected_effects=(instruction(version),),
        dependencies=RETURN_DEPENDENCIES if returning else DEPENDENCIES,
        error_message="Self-death optional exile reflexive requires its exact dies trigger",
        require_none_condition=True,
    )


def _declared_exile(host, item, child, actor):
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor or actor not in host.active_seats
            or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)):
        raise ValueError("Self-death exile lost its trusted resolving trigger")
    required = program_dependencies(program)
    if not required or not set(required) <= set(program.capability_dependencies):
        raise ValueError("Missing self-death exile authority")
    declared = program.effects[0]["effects"][0]
    if stable_json(thaw_value(FrozenMap(child))) != stable_json(thaw_value(FrozenMap(declared))):
        raise ValueError("The paid action changed its declared reflexive consequence")
    return ReflexiveTriggerProgram.from_dict(declared["reflexive_program"])


def _arrival(host, item, version):
    card = host.state.cards.get(item.source_object_id)
    if card is None or card.zone != "graveyard":
        return None
    context = item.context
    if version == RETURN_VERSION or "card_zone_change_counter" in context:
        # CR 400.7e. The source identity is the departing permanent. The
        # committed move counter identifies the card in its new graveyard.
        change = context.get("card_zone_change_counter")
        if (context.get("event") != "creature.dies" or context.get("from") != "battlefield"
                or context.get("to") != "graveyard" or context.get("card") != card.ref
                or type(change) is not int or change < 1 or card.zone_change_counter != change
                or context.get("card_object_identity") != context.get("source_logical_object_id")
                or not context.get("source_logical_object_id")):
            return None
        return card
    expected = context.get("graveyard_logical_object_id") or context.get("source_logical_object_id")
    return card if expected and card.logical_object_id == expected else None


def unavailable_return_exile(host, item, effect):
    children = effect.get("effects", ())
    if not (isinstance(children, (list, tuple)) and len(children) == 1
            and isinstance(children[0], Mapping) and children[0].get(FIELD) == RETURN_VERSION):
        return False
    _declared_exile(host, item, children[0], effect.get("player"))
    return _arrival(host, item, RETURN_VERSION) is None


def apply_self_death_exile_reflexive(host, effect: Mapping, *, actor: str, operation: str, reason: str):
    from .scope_store_common import resolving_stack_item
    from ..target_source import (
        BOUND_TARGETING_SOURCE_VERSION, TARGETING_SOURCE_CONTEXT, capture_targeting_source,
    )
    from ..zone_transitions import ZoneTransitionOwner
    from .reflexive_triggers import _place_reflexive_trigger

    clean = {k: v for k, v in effect.items() if k not in ("_runtime_source", "reason", "_replacement_selections")}
    try:
        validate_child(clean)
        source_meta, item = resolving_stack_item(host, effect)
        consequence = _declared_exile(host, item, clean, actor)
        if (operation != OPERATION or not host.state.stack or host.state.stack[-1] is not item
                or source_meta.object_id != item.source_object_id
                or source_meta.logical_object_id != item.context.get("source_logical_object_id")):
            raise ValueError("Self-death exile lost its original resolving source")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    card = _arrival(host, item, clean[FIELD])
    if card is None:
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
    return _place_reflexive_trigger(
        host, item, consequence, source_id=current.object_id,
        source_context={
            TARGETING_SOURCE_CONTEXT: binding.to_dict(),
            "source_logical_object_id": binding.logical_object_id,
        },
    )

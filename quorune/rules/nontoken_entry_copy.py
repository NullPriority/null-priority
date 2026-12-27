"""A mandatory intervening-if trigger copying the entering nontoken permanent twice."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import immutable_fingerprint
from ..token_copy_recipes import TokenCopyRecipeSpec
from ..token_copy_references import COPY_REFERENCE_CONTEXT
from .effect_shape_walkers import contains_nested_key


CAPABILITY = "token.creation.nontoken_entry_copy"
MECHANIC = "nontoken-entry-copy"
TEMPLATE = "nontoken-entry-copy-v1"
FIELD = "nontoken_entry_copy"
CONDITION = {"field": "token", "op": "eq", "value": False}
DEPENDENCIES = (
    CAPABILITY, "token.creation.fixed_copy", "token.creation.quantity_replacement",
    "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def effect():
    return {"op": "create_token", "controller": "$controller", "quantity": 2,
            "copy_spec": TokenCopyRecipeSpec("source").to_dict(), FIELD: 1}


def node_dependencies(effects, target_schema, mechanics):
    if (target_schema is not None or len(effects) != 1
            or not {MECHANIC, "cr-111-tokens", "cr-707-copying-objects",
                    "cr-603-handling-triggered-abilities"}.issubset(mechanics)
            or immutable_fingerprint(effects[0]) != immutable_fingerprint(effect())):
        return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and program.provenance.get("template_id") != TEMPLATE
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    if ((program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.provenance.get("template_id") != TEMPLATE or not program.ability_id.startswith("trigger:")
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"}.issubset(program.coverage)
            or immutable_fingerprint(program.event_condition) != immutable_fingerprint(CONDITION)
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or not node_dependencies(program.effects, program.target_schema, program.coverage)):
        raise ValueError("Entry copies require the original nontoken self-entry condition and exact pair")
    return DEPENDENCIES


def recheck(host, program, source_object_id, context):
    """Use the committed entry identity even if that physical card has returned."""
    references = context.get(COPY_REFERENCE_CONTEXT)
    original = references.get("source") if isinstance(references, Mapping) else None
    logical = context.get("card_object_identity")
    if (not runtime_dependencies(program) or context.get("event") != "permanent.enter"
            or context.get("to") != "battlefield" or type(context.get("token")) is not bool
            or immutable_fingerprint(context.get("intervening_condition")) != immutable_fingerprint(CONDITION)
            or not source_object_id or not isinstance(original, Mapping)
            or original.get("object_id") != source_object_id or original.get("zone") != "battlefield"
            or not context.get("card") or original.get("ref") != context["card"]
            or type(logical) is not str or not logical or original.get("logical_object_id") != logical
            or context.get("source_logical_object_id", logical) != logical
            or not isinstance(original.get("snapshot"), Mapping)):
        raise ValueError("Entry copy lost the original entrant or its copiable values")
    current = host.state.cards.get(source_object_id)
    if current is not None and current.logical_object_id == logical:
        if current.ref != original["ref"] or current.is_token is not context["token"]:
            raise ValueError("Entry facts disagree with the original permanent")
    return not context["token"]


def resolving_self_trigger(host, item, original_controller):
    """Validate the occurrence controller or the engine's committed stack copy."""
    context = item.context
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets or item.modes
            or context.get("currently_resolving") is not True
            or not any(active is item for active in host.state.stack)
            or original_controller not in host.state.players):
        return False
    if "copied_from_stack" not in context:
        return item.kind == "triggered_ability" and item.controller == original_controller

    # CR 707.10. A copy retains its parent's kind and occurrence. The
    # original may already have been countered or its controller eliminated.
    parent = context["copied_from_stack"]
    if type(parent) is not str or not parent.strip() or parent == item.ref:
        return False
    for event in reversed(host.state.events):
        if event.code == "stack.copy" and event.details.get("copy_stack") == item.ref:
            return event.actor == item.controller and event.details.get("source_stack") == parent
    return False


def bind(host, item, raw_effect):
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not resolving_self_trigger(host, item, item.context.get("controller"))
            or immutable_fingerprint(raw_effect) != immutable_fingerprint(effect())):
        raise ValueError("Entry copies lost their original resolving trigger")
    if not recheck(host, program, item.source_object_id, item.context):
        return None
    # The token transaction resolves this source recipe against current values
    # or the departure snapshot, once for the entire replacement-aware batch.
    return {key: value for key, value in raw_effect.items() if key != FIELD}

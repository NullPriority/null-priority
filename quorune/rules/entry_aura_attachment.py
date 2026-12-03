"""One optional attachment from an original Aura to a committed creature entrant."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_effect_state import ResolutionEffectSource
from ..event_counter_reference import EVENT_ENTRY_OBJECT, resolve_sealed_event_object_value
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key

ENTRY_AURA_ATTACHMENT_VERSION = "entry_aura_attachment_version"
ENTRY_AURA_ATTACHMENT_CAPABILITY = "attachment.aura.optional_committed_creature_arrival"
ENTRY_AURA_ATTACHMENT_TEMPLATE = "optional-attach-original-aura-to-committed-creature-entry-v1"
ENTRY_AURA_ATTACHMENT_DEPENDENCIES = (
    ENTRY_AURA_ATTACHMENT_CAPABILITY, "attachment.aura.simple_object",
    "effect.choice.optional_fixed", "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def entry_aura_attachment_condition():
    return {"field": "token", "op": "in", "value": [False, True]}


def entry_aura_attachment_condition_matches(condition):
    if not isinstance(condition, Mapping):
        return False
    values = condition.get("value")
    return (isinstance(values, (tuple, list)) and all(type(value) is bool for value in values)
            and FrozenMap(condition) == FrozenMap(entry_aura_attachment_condition()))


def entry_aura_attachment_effect():
    return {"op": "attach", "attachment_kind": "aura", "source": "$source.zone_object",
            "target": EVENT_ENTRY_OBJECT, ENTRY_AURA_ATTACHMENT_VERSION: 1}


def optional_entry_aura_attachment():
    return {"op": "offer_optional_effect", "player": "$controller", "effects": [entry_aura_attachment_effect()]}


def validate_entry_aura_attachment(effect, *, resolved=False):
    if not isinstance(effect, Mapping) or type(effect.get(ENTRY_AURA_ATTACHMENT_VERSION)) is not int:
        raise ValueError("Malformed optional entry Aura attachment version")
    expected = entry_aura_attachment_effect()
    if resolved:
        if any(type(effect.get(key)) is not str or not effect[key] or effect[key].startswith("$")
               for key in ("source", "target")):
            raise ValueError("Entry Aura attachment needs both bound public references")
        expected.update(source=effect["source"], target=effect["target"])
    if dict(effect) != expected:
        raise ValueError("Entry Aura attachment fields are closed")
    return ENTRY_AURA_ATTACHMENT_DEPENDENCIES


def entry_aura_attachment_runtime_dependencies(program):
    if (ENTRY_AURA_ATTACHMENT_CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers, program.target_schema), ENTRY_AURA_ATTACHMENT_VERSION)):
        return ()
    if ((program.event, program.active_zone) != ("creature.enter", "battlefield")
            or not entry_aura_attachment_condition_matches(program.event_condition)
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None or "one_or_more_event_batch" in program.coverage
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or "cr-701-3-attach" not in program.coverage
            or tuple(map(FrozenMap, program.effects)) != (FrozenMap(optional_entry_aura_attachment()),)):
        raise ValueError("Entry Aura attachment requires its original untargeted optional creature-arrival trigger")
    return validate_entry_aura_attachment(program.effects[0]["effects"][0])


def _require_original_entry(host, item, actor):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    context = item.context
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or item.kind != "triggered_ability" or item.controller != actor or actor not in host.active_seats
            or context.get("event") != "creature.enter" or context.get("currently_resolving") is not True
            or any(type(context.get(key)) is not str or not context[key]
                   for key in ("card", "card_object_identity", "source_logical_object_id"))):
        raise ValueError("Entry Aura attachment lost its original resolving event and actor")
    required = entry_aura_attachment_runtime_dependencies(program)
    if not required or not set(required) <= set(program.capability_dependencies):
        raise ValueError("Entry Aura attachment lacks its versioned program authority")


def _live_pair(host, item):
    source = host.state.cards.get(item.source_object_id)
    if (source is None or source.zone != "battlefield" or source.phased_out
            or source.logical_object_id != item.context["source_logical_object_id"]):
        return None
    _, entrant_ref = resolve_sealed_event_object_value(host, item, EVENT_ENTRY_OBJECT)
    if entrant_ref is None:
        return None
    entrant = next((card for card in host.state.cards.values() if card.ref == entrant_ref), None)
    if entrant is None or source.attached_to == entrant.object_id:
        return None
    source_types, source_subtypes, _ = host._type_parts(
        str(host._effective_card_data(source).get("type_line") or ""))
    entrant_types, _, _ = host._type_parts(str(host._effective_card_data(entrant).get("type_line") or ""))
    if "enchantment" not in source_types or "aura" not in source_subtypes or "creature" not in entrant_types:
        return None
    from ..aura import legal_aura_target_refs

    enchant = host._compiled_enchant_spec(source)
    if enchant is None or entrant_ref not in legal_aura_target_refs(
        host, source, enchant, controller=source.controller, as_target=False,
    ):
        return None
    return source.ref, entrant_ref


def prepare_optional_entry_aura_attachment(host, item, raw_effect, effect):
    if not contains_nested_key(raw_effect, ENTRY_AURA_ATTACHMENT_VERSION):
        return effect
    _require_original_entry(host, item, effect.get("player"))
    if FrozenMap(raw_effect) != FrozenMap(optional_entry_aura_attachment()):
        raise ValueError("Entry Aura attachment lost its original optional wrapper")
    pair = _live_pair(host, item)
    if pair is None:
        return None
    child, = effect["effects"]
    validate_entry_aura_attachment(child, resolved=True)
    if (child["source"], child["target"]) != pair:
        raise ValueError("Entry Aura attachment changed one of its captured references")
    return effect


def revalidate_entry_aura_attachment(host, effect, *, actor):
    source = ResolutionEffectSource.from_effect(effect)
    item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
    if item is None:
        raise ValueError("Entry Aura attachment lost its original stack authority")
    _require_original_entry(host, item, actor)
    child = {key: value for key, value in effect.items() if key not in {"reason", "_runtime_source"}}
    validate_entry_aura_attachment(child, resolved=True)
    pair = _live_pair(host, item)
    if pair is None:
        return None
    if (child["source"], child["target"]) != pair:
        raise ValueError("Entry Aura attachment changed one of its original objects")
    return {key: value for key, value in effect.items() if key != ENTRY_AURA_ATTACHMENT_VERSION}

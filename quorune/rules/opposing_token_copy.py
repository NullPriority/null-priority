from __future__ import annotations

"""Once-per-turn group copies of exactly the opposing tokens that entered together."""

from collections.abc import Mapping
from ..event_counter_reference import event_object_identity
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from ..token_copy_references import COPY_REFERENCE_CONTEXT, named_occurrence_copy_reference, _snapshot
from .unpaid_creature_entry import graveyard_copy_reference_key


CAPABILITY = "token.creation.opposing_entry_copy_batch_once"
TEMPLATE = "opposing-grouped-entry-tapped-copy-batch-v1"
KIND = "opposing_entered_tokens_tapped"
VERSION = 7
GROUP = "opposing_token_copy_entry_group"
TOKEN_CREATION_GROUP = "opposing_copy_token_creation_batch"
DEPENDENCIES = (CAPABILITY, "token.creation.current_battlefield_copy_batch", "token.creation.fixed_copy",
                "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
                "trigger.usage.once_per_turn")


def condition():
    return {"all": [
        {"field": "controller", "op": "ne", "value": "$source.controller"},
        {"field": "token", "op": "truthy", "value": True},
    ]}


def effect():
    return {"op": "create_token_batch", "controller": "$controller",
            "copy_batch": {"schema_version": VERSION, "kind": KIND}}


def opposing_token_copy_dependencies(program):
    marker = any(isinstance(row.get("copy_batch"), Mapping) and row["copy_batch"].get("kind") == KIND
                 for row in program.effects)
    if not marker and CAPABILITY not in program.capability_dependencies:
        return ()
    if ((program.event, program.active_zone) != ("permanent.enter", "battlefield")
            or program.provenance.get("template_id") != TEMPLATE or program.handlers or program.cost_schema is not None
            or program.target_schema is not None or program.requires_arbiter
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition())
            or FrozenMap(program.trigger_limit or {}) != FrozenMap({"schema_version": 1, "kind": "once_per_turn"})
            or len(program.effects) != 1 or FrozenMap(program.effects[0]) != FrozenMap(effect())):
        raise ValueError("The opposing copy batch needs the exact grouped entry and once-per-turn trigger")
    return DEPENDENCIES


def _entry_model(host, source, context):
    from ..token_copy_recipes import TokenCopyRecipeError

    group = native.opposing_token_copy_group(context, source.controller)
    subject = event_object_identity("permanent.enter", context)
    logical = subject["logical_object_id"]
    card = host.state.cards.get(logical.rpartition("@")[0])
    if (card is None or card.zone != "battlefield" or card.logical_object_id != logical or card.ref != subject["reference"]
            or not card.is_token):
        raise TokenCopyRecipeError("The simultaneous opposing token lost its exact arriving incarnation")
    return group, graveyard_copy_reference_key(card.logical_object_id), _snapshot(host, card)


def capture_opposing_token_copy_context(host, program, source, event, context):
    if CAPABILITY not in program.capability_dependencies:
        return {}
    if event != "permanent.enter" or not opposing_token_copy_dependencies(program):
        raise ValueError("Only the original opposing token entry may capture its copy values")
    group, key, snapshot = _entry_model(host, source, context)
    return {GROUP: group, "source_logical_object_id": source.logical_object_id,
            COPY_REFERENCE_CONTEXT: {key: snapshot}}


def coalesce_opposing_token_copy_before_usage(host, program, source, event, context, pending):
    if (CAPABILITY not in program.capability_dependencies or event != "permanent.enter" or not pending):
        return False
    group = native.opposing_token_copy_group(context, source.controller)
    same_occurrence = [
        item for item in pending if item.semantic_key == program.key and item.source_object_id == source.object_id
        and item.context.get("source_logical_object_id") == source.logical_object_id and item.context.get(GROUP) == group
    ]
    if not same_occurrence:
        return False
    _, key, snapshot = _entry_model(host, source, context)
    for item in same_occurrence:
        item.context[COPY_REFERENCE_CONTEXT].setdefault(key, snapshot)
    return True


def prepare_opposing_token_copy_batch(host, item, actor):
    from ..token_creation import _token_specification_inputs
    from ..token_copy_recipes import TokenCopyRecipeError

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or CAPABILITY not in program.capability_dependencies or not opposing_token_copy_dependencies(program)
            or item.controller != actor or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("currently_resolving") is not True or item.targets or not item.context.get(GROUP)):
        raise TokenCopyRecipeError("The opposing token copies lost their original resolving trigger group")
    tokens, types, subtypes, sources = [], set(), set(), {}
    references = item.context.get(COPY_REFERENCE_CONTEXT)
    if not references:
        raise TokenCopyRecipeError("The original opposing copy group has no retained models")
    for key in references:
        model = named_occurrence_copy_reference(host, item, key)
        if model is None:
            raise TokenCopyRecipeError("An original opposing copy model lost its current or departure values")
        specs, member_types, member_subtypes, member_sources = _token_specification_inputs(
            host, actor, name="", quantity=1, tapped=True, attacking=None, attacking_groups=(),
            battle_protector=None, copy_of=model["ref"], copy_source_zone="battlefield",
            copy_snapshot=model["snapshot"], characteristics=None, temporary_keywords=(), aura_target_ref=None,
        )
        tokens.extend(specs)
        types.update(member_types)
        subtypes.update(member_subtypes)
        sources.update((source.object_id, source) for source in member_sources)
    return tuple(tokens), types, subtypes, tuple(sources.values())

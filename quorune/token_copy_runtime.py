from __future__ import annotations

"""Copy recipe preparation and aftercare through existing token/zone owners."""

from copy import deepcopy
from typing import Any, Mapping, Sequence

from .token_copy_recipes import (
    TokenCopyBatchKind, TokenCopyBatchSpec, TokenCopyExceptionSpec, TokenCopyRecipeError,
    TokenCopyRecipeSpec, apply_copy_exception,
)
from .token_copy_recipient_model import has_occurrence_copy_recipient
from .token_copy_references import copy_reference_snapshot


COPY_AFTERCARE = "token_copy_aftercare_v1"


def _recipe_snapshot(
    host: Any, raw: Mapping[str, Any], exception: TokenCopyExceptionSpec, *, spell: bool = False,
) -> dict[str, Any] | None:
    """Use one exception projection for the optional offer, batches and commit."""
    from .token_creation import _prohibited_token_types
    from .token_creation_identity import _validate_copy_snapshot

    _validate_copy_snapshot(raw)
    # An artifact-only exception must not erase a forbidden source type.
    model_types, _, _ = host._type_parts(str(raw["characteristics"].get("type_line") or ""))
    if _prohibited_token_types(model_types, spell=spell):
        return None
    snapshot = deepcopy(dict(raw))
    from .copy_value_types import require_copy_colors

    modified = apply_copy_exception(require_copy_colors(snapshot["characteristics"]), exception)
    snapshot["characteristics"] = modified
    snapshot["annotations"] = {**snapshot["annotations"], "copy_overrides": deepcopy(modified)}
    _validate_copy_snapshot(snapshot)
    return snapshot


def apply_copy_recipe(host: Any, effect: Mapping[str, Any], *, actor: str, reason: str, bound_reference=None) -> list[str]:
    from .rules.paid_entrant_artifact_copy import FIELD

    if FIELD in effect:
        return _apply_paid_entrant_artifact_copy(host, effect, actor=actor, reason=reason)
    recipe = TokenCopyRecipeSpec.from_dict(effect["copy_spec"])
    source = effect.get("_runtime_source")
    stack_ref = source.get("stack_ref") if isinstance(source, Mapping) else None
    item = next((item for item in host.state.stack if item.ref == stack_ref), None)
    if item is None or item.controller != actor:
        raise TokenCopyRecipeError("Copy recipe requires its authoritative resolving stack item")
    from .rules.unpaid_creature_entry import GRAVEYARD_COPY_COMMIT, selected_graveyard_copy_reference

    if GRAVEYARD_COPY_COMMIT in effect:
        if bound_reference is not None or recipe != TokenCopyRecipeSpec("event_object"):
            raise TokenCopyRecipeError("Grouped entry copying requires its original single copy recipe")
        bound_reference = selected_graveyard_copy_reference(host, item, effect, actor)
    if 'combat_enchantment_model' in effect:
        from .rules.combat_enchantment_copy import selected_reference
        if bound_reference is not None or recipe != TokenCopyRecipeSpec('event_object'):
            raise TokenCopyRecipeError('Combat copy requires its single selected current model')
        bound_reference = selected_reference(host, item, effect, actor)
        effect = {key:value for key,value in effect.items() if key != 'combat_enchantment_model'}
    recipient = actor
    occurrence_copy = has_occurrence_copy_recipient(effect)
    if occurrence_copy:
        from .rules.token_copy_recipients import resolved_occurrence_copy_recipient

        recipient = resolved_occurrence_copy_recipient(host, effect, item)
        if recipient not in host.active_seats:
            return []
    elif "cast_entry_source_copy_recipient" in effect:
        from .rules.named_artifact_echo import resolved_entry_copy_recipient

        recipient = resolved_entry_copy_recipient(host, item, effect)
        if recipient is None:
            return []
    elif 'copy_recipient_binding' in effect:
        from .rules.token_copy_recipients import resolved_copy_recipient
        recipient = resolved_copy_recipient(effect, item)
        if recipient is None:return []
        effect = {**effect, '_copy_target': {'schema_version': 1, 'index': 1}}
    target=effect.get('_copy_target')
    if target is not None and (not isinstance(target,Mapping) or set(target)!={'schema_version','index'}
            or type(target['schema_version']) is not int or target['schema_version']!=1
            or recipe.origin!='target' or type(target['index']) is not int or not 0<=target['index']<len(item.targets)):
        raise TokenCopyRecipeError('Modal copy target lost its bound announcement slot')
    if target is not None and item.targets[target['index']] is None:return []
    from .rules.attached_copy_payment import FALLBACK_FIELD

    from .rules.graveyard_exile_tokens import graveyard_exile_token_copy_reference

    reference = graveyard_exile_token_copy_reference(host, item, effect, actor=actor, bound_reference=bound_reference)
    if reference is None:
        reference = copy_reference_snapshot(
            host, item, recipe, target_index=None if target is None else target['index'],
            paid_attachment=FALLBACK_FIELD in effect,
        )
    if reference is None:
        return []
    snapshot = _recipe_snapshot(host, reference["snapshot"], recipe.exception, spell=reference["zone"] == "stack")
    if snapshot is None:
        return []
    if recipe.creation_origin=='embalm':
        from .conditional_copy_model import EMBALMED_DESIGNATION
        snapshot['annotations'][EMBALMED_DESIGNATION]=True
    cleanup_plan = None
    haste_source = None
    if recipe.post_entry_grant is not None or recipe.source_bound_cleanup:
        from .continuous_effect_state import ResolutionEffectSource
        from .created_token_cleanup import CreatedTokenCleanupPlan
        from .created_token_cleanup_model import CreatedTokenCleanupSpec
        from .semantic_runtime.context import SemanticSourceContext

        grant = recipe.post_entry_grant
        if item.context.get("currently_resolving") is not True:
            detail = ("Post-entry copy grants require their current resolving stack item" if grant is not None
                      else "Source-bound copy aftercare requires its current resolving stack item")
            raise TokenCopyRecipeError(detail)
        if grant is not None:
            parent = host.semantics.get(item.semantic_key)
            child = host.semantics.get(grant.semantic_key)
            if (parent is None or child is None or not parent.oracle_id or child.oracle_id != parent.oracle_id
                    or child.ability_id != grant.ability_id or child.event != grant.event
                    or not host.semantic_program_is_current_trusted(child)):
                raise TokenCopyRecipeError("Post-entry copy requires its original trusted token death trigger")
        cleanup_plan = CreatedTokenCleanupPlan(
            CreatedTokenCleanupSpec("sacrifice", "next_end_step"), SemanticSourceContext(**dict(source)),
        )
        haste_source = ResolutionEffectSource(**dict(source))
    elif recipe.cleanup != "none" or recipe.temporary_keywords:
        snapshot["annotations"][COPY_AFTERCARE] = {"cleanup": recipe.cleanup, "controller": actor,
            "binding": f"{item.stack_id}:token-copy", "keywords": list(recipe.temporary_keywords),
            "keyword_duration": recipe.keyword_duration, "source": dict(source)}
    from .copied_token_aura_entry import copied_aura_token_selections, clear_copied_aura_token_selections
    from .token_creation import create_tokens
    created = create_tokens(host, recipient, name="", quantity=effect["quantity"],
        copy_of=reference["ref"], copy_snapshot=snapshot, copy_source_zone=reference["zone"],
        tapped=effect.get("tapped", False),
        reason=reason, replacement_selections=tuple(effect.get("_replacement_selections") or ()),
        copied_aura_selections=copied_aura_token_selections(item), token_cleanup=cleanup_plan,
        post_entry_haste_source=haste_source, post_entry_triggered_grant=recipe.post_entry_grant)
    clear_copied_aura_token_selections(item)
    return created


def _apply_paid_entrant_artifact_copy(host, effect, *, actor, reason):
    from .continuous_effect_state import (
        ResolutionContinuousComponent, create_resolution_continuous_effect_components,
        resolution_effect_source,
    )
    from .continuous_effects import ContinuousEffectDuration
    from .replacement.immutable import FrozenMap
    from .resolution_characteristic_model import FixedResolutionCharacteristicsSpec
    from .rules.paid_entrant_artifact_copy import (
        FIELD, copy_effect, is_closed_paid_entrant_artifact_copy_program,
    )
    from .token_copy_references import COPY_REFERENCE_CONTEXT

    fields = {key: value for key, value in effect.items()
              if key not in {"_runtime_source", "_replacement_selections"}}
    if (fields.get("controller") != actor or type(fields.get(FIELD)) is not int
            or type(fields.get("quantity")) is not int
            or FrozenMap(fields) != FrozenMap({**copy_effect(), "controller": actor})):
        raise TokenCopyRecipeError("Artifact copy animation requires its exact paid instruction")
    source = resolution_effect_source(host, effect)
    item = host.state.stack[-1] if host.state.stack else None
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (item is None or item.ref != source.stack_ref or item.controller != actor
            or item.context.get("currently_resolving") is not True or program is None
            or not is_closed_paid_entrant_artifact_copy_program(program)
            or not host.semantic_program_is_current_trusted(program)):
        raise TokenCopyRecipeError("Artifact copy animation requires its trusted resolving trigger")
    event = item.context.get("event_context", item.context)
    receipt = item.context.get(COPY_REFERENCE_CONTEXT, {}).get("event_object", {})
    if (item.context.get("event") != "artifact.enter" or not receipt
            or receipt.get("logical_object_id") != event.get("card_object_identity")
            or receipt.get("ref") != event.get("card")):
        raise TokenCopyRecipeError("Artifact copy animation lost the original entering incarnation")

    recipe = TokenCopyRecipeSpec.from_dict(effect["copy_spec"])
    reference = copy_reference_snapshot(host, item, recipe)
    if reference is None:
        return []
    created = apply_copy_recipe(host, {key: val for key, val in effect.items() if key != FIELD},
                                actor=actor, reason=reason, bound_reference=reference)
    tokens = [host._resolve_object(actor, ref, zones={"battlefield"}) for ref in created]
    targets = tuple(token for token in tokens if "creature" not in host._type_parts(
        host._effective_card_data(token)["type_line"],
    )[0])
    if targets:
        settings = FixedResolutionCharacteristicsSpec(
            card_types=("Creature",), creature_subtypes=("Robot", "Villain"), retain_types=True,
            retain_creature_subtypes=True, base_power=2, base_toughness=2,
        )
        create_resolution_continuous_effect_components(
            host, source=source, targets=targets, duration=ContinuousEffectDuration.ZONE_OBJECT,
            components=tuple(ResolutionContinuousComponent(*row) for row in settings.layer_operations()),
        )
    return created


def enchantment_copy_available(host, item, actor, effect):
    """An Aura that cannot enter attached is not a legal optional creation."""
    from .aura import AuraEntryChoiceRequired
    from .replacement import ReplacementChoiceRequired
    from .token_creation import (
        _preflight_aura_token_specs, _resolved_token_specs, _token_replacement_effects, _token_specification_inputs,
    )

    recipe = TokenCopyRecipeSpec.from_dict(effect["copy_spec"])
    reference = copy_reference_snapshot(host, item, recipe)
    if reference is None:
        return False
    snapshot = _recipe_snapshot(host, reference["snapshot"], recipe.exception, spell=reference["zone"] == "stack")
    if snapshot is None:
        return False
    specs, types, subtypes, sources = _token_specification_inputs(
        host, actor, name="", quantity=1, tapped=False, attacking=None, attacking_groups=(),
        battle_protector=None, copy_of=reference["ref"], copy_source_zone=reference["zone"],
        copy_snapshot=snapshot, characteristics=None, temporary_keywords=(), aura_target_ref=None,
    )
    if not specs:
        return False
    replacements = _token_replacement_effects(host, actor, types, subtypes, sources)
    try:
        result = _resolved_token_specs(host, actor, quantity=1, token_specs=specs,
            created_types=types, created_subtypes=subtypes, replacement_effects=replacements, replacement_selections=())
        return bool(_preflight_aura_token_specs(host, actor, result.specs, copied_aura_selections=()))
    except (AuraEntryChoiceRequired, ReplacementChoiceRequired):
        return True


def apply_copy_batch(host: Any, effect: Mapping[str, Any], *, actor: str, reason: str) -> list[str]:
    from .copied_token_aura_entry import copied_aura_token_selections, clear_copied_aura_token_selections
    from .token_creation import _create_token_specs

    spec = TokenCopyBatchSpec.from_effect(effect, actor=actor)
    source = effect.get("_runtime_source")
    item = host.state.stack[-1] if host.state.stack else None
    if (item is None or item.controller != actor or item.context.get("currently_resolving") is not True
            or not isinstance(source, Mapping) or source.get("stack_ref") != item.ref):
        raise TokenCopyRecipeError("Copy batch requires its current resolving stack item")
    opposing_pair = spec.kind is TokenCopyBatchKind.OPPOSING_PERMANENT_PAIR
    copies_per_model = 2 if opposing_pair else 1
    if spec.kind is TokenCopyBatchKind.ANNOUNCED_PERMANENT_MULTICOPIES:
        from .token_copy_recipes import announced_permanent_copies_per_model

        copies_per_model = announced_permanent_copies_per_model(host, effect, item)
    cleanup = None
    if spec.kind is TokenCopyBatchKind.OPPOSING_ENTERED_TOKENS_TAPPED:
        from .rules.opposing_token_copy import prepare_opposing_token_copy_batch

        tokens, card_types, subtypes, sources = prepare_opposing_token_copy_batch(host, item, actor)
    else:
        models = _copy_batch_models(host, item, actor, spec)
        if not models:
            return []
        if opposing_pair and (len(item.targets) != 1 or len(models) != 1):
            raise TokenCopyRecipeError("A permanent pair requires one revalidated permanent")
        if opposing_pair or spec.kind in (
            TokenCopyBatchKind.ANNOUNCED_HASTY_COPIES, TokenCopyBatchKind.BOUNDED_OPPOSING_COPIES,
        ):
            from .created_token_cleanup import CreatedTokenCleanupPlan
            from .created_token_cleanup_model import CreatedTokenCleanupSpec
            from .semantic_runtime.context import SemanticSourceContext

            action = "sacrifice" if opposing_pair else "exile"
            cleanup = CreatedTokenCleanupPlan(CreatedTokenCleanupSpec(action, "next_end_step"),
                                              SemanticSourceContext(**dict(source)))
        tokens, card_types, subtypes, sources = _prepare_copy_batch(
            host, actor, models, spec.exception, quantity=copies_per_model,
        )
    haste_source = None
    if opposing_pair or spec.kind is TokenCopyBatchKind.BOUNDED_OPPOSING_COPIES:
        from .continuous_effect_state import ResolutionEffectSource

        haste_source = ResolutionEffectSource(**dict(source))
    if not tokens:
        return []
    created = _create_token_specs(
        host, actor, token_specs=tokens, created_types=card_types, created_subtypes=subtypes,
        replacement_sources=sources, base_name="", base_quantity=len(tokens) * copies_per_model, reason=reason,
        replacement_selections=tuple(effect.get("_replacement_selections") or ()),
        copied_aura_selections=copied_aura_token_selections(item), token_cleanup=cleanup,
        post_entry_haste_source=haste_source, post_entry_haste_zone_object=haste_source is not None,
    )
    if opposing_pair and not created:
        # CR 603.7. Prevention can leave the delayed instruction with an empty set.
        from .created_token_cleanup import capture_created_token_cleanup, schedule_created_token_cleanup

        captured = capture_created_token_cleanup(host, cleanup, controller=actor)
        schedule_created_token_cleanup(host, actor, (), captured.spec, label="Token cleanup",
                                       source=captured.source, source_binding=captured.source_binding)
    clear_copied_aura_token_selections(item)
    return created


def _copy_batch_models(host, item, actor, spec):
    from .continuous_effect_state import matching_battlefield_objects

    if spec.uses_announced_models:
        if item.context.get("targets_revalidated") is not True:
            raise TokenCopyRecipeError("Announced copy batch requires its revalidated targets")
        models = tuple(host._resolve_object(actor, ref, zones={"battlefield"})
                       for ref in item.targets if ref is not None)
    else:
        if spec.targets_player:
            if len(item.targets) != 1 or item.targets[0] not in host.active_seats:
                raise TokenCopyRecipeError("Copy batch requires its one current player target")
            player = item.targets[0]
        else:
            if item.targets:
                raise TokenCopyRecipeError("Controller's model set requires an untargeted instruction")
            player = actor
        chosen = None
        if spec.uses_chosen_entry_models:
            from .designation_prevention import source_entry_designation_value
            from .entry_designations import EntryDesignationKind
            from .rules.token_creation_capability_shapes import chosen_entry_token_copy_program_dependencies

            program = host.semantics.get(item.semantic_key)
            if (program is None or not host.semantic_program_is_current_trusted(program)
                    or not chosen_entry_token_copy_program_dependencies(program)
                    or item.kind != "triggered_ability"):
                raise TokenCopyRecipeError("Chosen-type copy batch requires its original end-step trigger")
            chosen = source_entry_designation_value(item, EntryDesignationKind.CREATURE_TYPE)
            if chosen is None:
                return ()
        models = matching_battlefield_objects(host, spec.model_query(player, chosen_type=chosen))
    return models


def _prepare_copy_batch(host, actor, models, exception, *, quantity=1):
    from .token_creation import _token_specification_inputs, token_copy_snapshot

    tokens = []
    card_types: set[str] = set()
    subtypes: set[str] = set()
    sources: dict[str, Any] = {}
    for model in models:
        snapshot = token_copy_snapshot(host, model)
        if exception != TokenCopyExceptionSpec():
            snapshot = _recipe_snapshot(host, snapshot, exception)
            if snapshot is None:
                continue
        specs, model_types, model_subtypes, model_sources = _token_specification_inputs(
            host, actor, name="", quantity=quantity, tapped=False, attacking=None, attacking_groups=(),
            battle_protector=None, copy_of=model.ref, copy_source_zone="battlefield",
            copy_snapshot=snapshot, characteristics=None, temporary_keywords=(), aura_target_ref=None,
        )
        if not specs:
            continue
        tokens.extend(specs)
        card_types.update(model_types)
        subtypes.update(model_subtypes)
        sources.update((source.object_id, source) for source in model_sources)
    return tuple(tokens), card_types, subtypes, tuple(sources.values())


def finish_copy_aftercare(host: Any, controller: str, created: Sequence[str]) -> None:
    groups: dict[str, tuple[Mapping[str, Any], list[Any]]] = {}
    for object_id in created:
        card = host.state.cards[object_id]
        metadata = card.annotations.pop(COPY_AFTERCARE, None)
        if metadata is None:
            continue
        if not isinstance(metadata, Mapping) or set(metadata) != {"cleanup", "controller", "binding", "keywords", "keyword_duration", "source"} or metadata["controller"] != controller:
            raise TokenCopyRecipeError("Copy aftercare metadata is malformed")
        group = groups.setdefault(metadata["binding"], (metadata, []))
        group[1].append(card)
    for metadata, cards in groups.values():
        if metadata["keywords"]:
            from .continuous_effects import ContinuousEffectDuration, ContinuousOperation, Layer
            from .continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect
            create_resolution_continuous_effect(host, source=ResolutionEffectSource(**metadata["source"]),
                targets=cards, layer=Layer.ABILITY, sublayer="6",
                operations=tuple(ContinuousOperation("add_ability", keyword) for keyword in metadata["keywords"]),
                duration=ContinuousEffectDuration(metadata["keyword_duration"]))
        if metadata["cleanup"] == "none":
            continue
        if metadata["cleanup"] not in {"sacrifice_next_end_step", "exile_next_end_step"}:
            raise TokenCopyRecipeError("Copy aftercare lifecycle is unsupported")
        from .created_token_cleanup_model import CreatedTokenCleanupSpec
        from .created_token_cleanup import schedule_created_token_cleanup
        schedule_created_token_cleanup(host, controller, cards,
            CreatedTokenCleanupSpec('sacrifice' if metadata['cleanup'] == 'sacrifice_next_end_step' else 'exile', 'next_end_step'),
            label='Copied token cleanup')

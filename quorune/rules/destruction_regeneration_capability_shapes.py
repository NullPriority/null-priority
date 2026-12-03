from __future__ import annotations

"""Closed capability shapes for destruction and regeneration effects."""

from typing import Any, Iterable, Mapping, Sequence

from ..affected_permanents import (
    AffectedPermanentSetError,
    AffectedPermanentSetSpec,
    KICKED_ENTRY_DESTRUCTION_CAPABILITIES,
    KICKED_ENTRY_DESTRUCTION_FIELD,
    KickedEntryDestructionSpec,
    PermanentControllerRelation as AffectedControllerRelation,
)
from ..attachment_references import (
    AttachmentReferenceError,
    AttachmentReferenceSpec,
)
from ..compiler.fixed_source_effect_sequences import SOURCE_ZONE_OBJECT
from ..replacement.immutable import thaw_value
from ..targets import owned_permanent_target_schema
from .permanent_predicate_capability_shapes import (
    direct_permanent_target_schema_is_closed,
    direct_target_predicate_capabilities,
)


def regeneration_covered_mechanics(supplied: set[str]) -> set[str]:
    """Project the regeneration owners back to their existing mechanic names."""
    mapping = {
        'regenerate': {'permanent.regeneration.fixed_effect', 'permanent.regeneration.self_activation'},
        'attached-destruction-set': {'permanent.destroy.attached_set'},
        'regeneration-prohibition': {'permanent.destroy.regeneration_prohibition'},
    }
    return {mechanic for mechanic, capabilities in mapping.items() if supplied.intersection(capabilities)}


OWNED_TARGET_DESTRUCTION_CAPABILITY = "permanent.destroy.owned_target"


def _is_owned_permanent_target(schema):
    return (isinstance(schema, Mapping) and schema.get("owner_relation") == "you"
            and type(schema.get("count")) is int and thaw_value(schema) == owned_permanent_target_schema())


def owned_target_destruction_runtime_dependencies(program):
    """Derive authority from the owned target and require its printed scope."""
    schema = program.target_schema
    template = getattr(program, "provenance", {}).get("template_id", "")
    if ("destroy-target-permanent-you-own-" not in str(template)
            and not (_is_owned_permanent_target(schema)
                     and any(effect.get("op") == "destroy" for effect in program.effects))):
        return ()
    if not _is_owned_permanent_target(schema):
        raise ValueError("Owned destruction must retain the ability controller's ownership restriction")
    prohibits_regeneration = (len(program.effects) == 1
                             and program.effects[0].get("regeneration_prohibited") is True)
    if (("destroy-target-permanent-you-own-regeneration-prohibited-v1" in str(template) and not prohibits_regeneration)
            or ("destroy-target-permanent-you-own-v2" in str(template) and prohibits_regeneration)):
        raise ValueError("Owned destruction must retain its printed regeneration instruction")
    mechanics = ("destroy", "cr-115-targets")
    if prohibits_regeneration:
        mechanics += ("regeneration-prohibition",)
    required = targeted_destruction_node_capabilities(
        effects=program.effects, target_schema=schema, mechanic_ids=mechanics,
    )
    if OWNED_TARGET_DESTRUCTION_CAPABILITY not in required:
        raise ValueError("Owned destruction requires one closed destruction instruction")
    handlers = getattr(program, "handlers", ())
    if handlers:
        from ..semantic_runtime.activated_abilities import ACTIVATED_ABILITY_CATALOG_HANDLER_ID

        if (program.event != "activate" or len(handlers) != 1
                or handlers[0].get("handler_id") != ACTIVATED_ABILITY_CATALOG_HANDLER_ID):
            raise ValueError("Owned destruction accepts only ordinary activation catalog metadata")
    return required


def targeted_destruction_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return capabilities only for the closed direct destruction grammar."""

    from .revolt_target_destruction import FIELD, revolt_destruction_node_capabilities

    if any(FIELD in effect for effect in effects):
        return (revolt_destruction_node_capabilities(effects, target_schema)
                if {"destroy", "cr-115-targets"} <= set(mechanic_ids) else ())
    if _is_owned_permanent_target(target_schema):
        if len(effects) != 1 or set(effects[0]) - {"op", "card", "regeneration_prohibited"}:
            return ()
        from ..compiler.direct_target import DirectPermanentTargetSpec

        ordinary = targeted_destruction_node_capabilities(
            effects=effects, target_schema=DirectPermanentTargetSpec().to_target_schema(),
            mechanic_ids=mechanic_ids,
        )
        return (*ordinary, OWNED_TARGET_DESTRUCTION_CAPABILITY) if ordinary else ()

    from .aura_attachment_targets import aura_attachment_destruction_dependencies
    from .damage_permanent_recipients import damaged_creature_destroy_node_capabilities

    mechanics = {str(value).casefold() for value in mechanic_ids}
    occurrence = damaged_creature_destroy_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
    )
    if occurrence:
        return occurrence
    try:
        attached = aura_attachment_destruction_dependencies(effects, target_schema)
    except ValueError:
        return ()
    if attached:
        return attached if {"destroy", "cr-115-targets"}.issubset(mechanics) and "regeneration-prohibition" not in mechanics else ()
    if target_schema is None and len(effects)==1 and set(effects[0])=={'op','card'} and effects[0].get('op')=='destroy' and 'destroy' in mechanics and 'cr-115-targets' not in mechanics and isinstance(effects[0].get('card'),Mapping):
        try:AttachmentReferenceSpec.from_dict(effects[0]['card'])
        except (TypeError,ValueError):return ()
        return ('permanent.destroy.effect','attachment.reference.current_or_lki')
    if (target_schema is None and len(effects)==1 and effects[0].get('op')=='destroy' and effects[0].get('card')=='$event.permanent_object'
            and 'destroy' in mechanics and 'cr-115-targets' not in mechanics):
        prohibited=effects[0].get('regeneration_prohibited') is True
        if set(effects[0])!={'op','card',*({'regeneration_prohibited'} if prohibited else set())} or ('regeneration-prohibition' in mechanics) is not prohibited:return ()
        return ('permanent.destroy.effect','resolution.event_object.fixed_result',*(('permanent.destroy.regeneration_prohibition',) if prohibited else ()))
    if not {"destroy", "cr-115-targets"}.issubset(mechanics) or len(effects) != 1:
        return ()
    effect = effects[0]
    from .destroyed_creature_toughness_life import (
        destroyed_creature_toughness_dependencies, uses_destroyed_creature_toughness_life,
    )

    if uses_destroyed_creature_toughness_life(effect):
        if "regeneration-prohibition" in mechanics:
            return ()
        try:
            return destroyed_creature_toughness_dependencies(effect, target_schema)
        except (TypeError, ValueError):
            return ()
    if not direct_permanent_target_schema_is_closed(target_schema):
        return ()
    from .nonbasic_land_source_untap import nonbasic_land_source_untap_dependencies, uses_nonbasic_land_source_untap
    from .artifact_destruction_treasure import artifact_destruction_treasure_dependencies, uses_artifact_destruction_treasure
    from .destroyed_creature_copy import destroyed_creature_copy_dependencies, uses_destroyed_creature_copy

    if uses_destroyed_creature_copy(effect):
        try:
            return destroyed_creature_copy_dependencies(effect, target_schema)
        except (TypeError, ValueError):
            return ()

    if uses_nonbasic_land_source_untap(effect):
        try:
            return nonbasic_land_source_untap_dependencies(effect, target_schema)
        except (KeyError, TypeError, ValueError):
            return ()

    from .target_controller_library_reveal import target_controller_library_dependencies, uses_target_controller_library_reveal

    if uses_target_controller_library_reveal(effect):
        try:
            return target_controller_library_dependencies(effect, target_schema)
        except (TypeError, ValueError):
            return ()

    if uses_artifact_destruction_treasure(effect):
        try:
            return artifact_destruction_treasure_dependencies(effect, target_schema)
        except (TypeError, ValueError):
            return ()
    regeneration_prohibited = effect.get("regeneration_prohibited")
    expected_fields = {"op", "card"} | (
        {"regeneration_prohibited"}
        if regeneration_prohibited is True
        else set()
    )
    if (
        set(effect) != expected_fields
        or effect.get("op") != "destroy"
        or effect.get("card") != "$target.0"
        or ("regeneration-prohibition" in mechanics)
        is not (regeneration_prohibited is True)
    ):
        return ()
    assert target_schema is not None
    return (
        "permanent.destroy.effect",
        *(
            ("permanent.destroy.regeneration_prohibition",)
            if regeneration_prohibited is True
            else ()
        ),
        *direct_target_predicate_capabilities(target_schema),
        "target.revalidate_resolution",
    )


def self_regeneration_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ownership for one closed fixed-object regeneration action."""

    mechanics = {str(value).casefold() for value in mechanic_ids}
    contextual_mechanics = {
        value
        for value in mechanics
        if value.startswith("trigger-") or value.startswith("cr-603-")
        or value == "fixed-typed-event-effect-trigger"
    }
    effect_mechanics = mechanics - contextual_mechanics
    if len(effects) != 1:
        return ()
    effect = effects[0]
    from ..regeneration import controlled_creature_regeneration_dependencies, is_controlled_creature_regeneration

    if is_controlled_creature_regeneration(effect):
        if target_schema is not None or effect_mechanics != {"regenerate"}:
            return ()
        try:
            return controlled_creature_regeneration_dependencies(effect)
        except (TypeError, ValueError):
            return ()
    if set(effect) != {"op", "card"} or effect.get("op") != "regenerate":
        return ()
    reference = effect.get("card")
    if target_schema is None and effect_mechanics == {"regenerate"}:
        if reference == SOURCE_ZONE_OBJECT:
            return ("permanent.regeneration.self_activation",)
        if not isinstance(reference, Mapping):
            return ()
        try:
            AttachmentReferenceSpec.from_dict(reference)
        except (AttachmentReferenceError, TypeError):
            return ()
        return (
            "permanent.regeneration.fixed_effect",
            "permanent.regeneration.self_activation",
            "attachment.reference.current_or_lki",
        )
    if (
        effect_mechanics != {"regenerate", "cr-115-targets"}
        or reference != "$target.0"
        or not direct_permanent_target_schema_is_closed(target_schema)
    ):
        return ()
    assert target_schema is not None
    return (
        "permanent.regeneration.fixed_effect",
        "permanent.regeneration.self_activation",
        *direct_target_predicate_capabilities(target_schema),
        "target.revalidate_resolution",
    )


def kicked_entry_destruction_runtime_dependencies(program) -> tuple[str, ...]:
    from .effect_shape_walkers import nested_effects

    values = (*program.effects, *getattr(program, "handlers", ()))
    if not any(KICKED_ENTRY_DESTRUCTION_FIELD in effect for effect in nested_effects(values)):
        return ()
    if ((program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.event_condition is not None or program.target_schema is not None
            or len(program.effects) != 1 or getattr(program, "handlers", ())):
        raise ValueError("Kicked entry destruction requires one complete unconditional self-entry trigger")
    KickedEntryDestructionSpec.from_effect(program.effects[0])
    return KICKED_ENTRY_DESTRUCTION_CAPABILITIES


def _relative_power_destruction_capabilities(effect, target_schema, mechanics):
    from .qualified_destruction import (
        TARGET_RELATIVE_POWER_DESTRUCTION_DEPENDENCIES, relative_power_destruction_instruction,
    )
    from ..replacement.immutable import thaw_value

    if "cr-115-targets" not in mechanics:
        return ()
    try:
        spec = relative_power_destruction_instruction(effect)
    except (TypeError, ValueError):
        return ()
    target = thaw_value(target_schema)
    if target != spec.target_schema() or type(target["count"]) is not int:
        return ()
    return TARGET_RELATIVE_POWER_DESTRUCTION_DEPENDENCIES


def mass_destruction_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return capabilities only for the closed fixed-set destruction grammar."""

    mechanics = {str(value).casefold() for value in mechanic_ids}
    if (
        not {"destroy", "destroy-fixed-set"}.issubset(mechanics)
        or len(effects) != 1
    ):
        return ()
    effect = effects[0]
    if KICKED_ENTRY_DESTRUCTION_FIELD in effect:
        if target_schema is not None or "fixed-kicked-entry-trigger" not in mechanics:
            return ()
        try:
            KickedEntryDestructionSpec.from_effect(effect)
        except (ValueError, TypeError):
            return ()
        return KICKED_ENTRY_DESTRUCTION_CAPABILITIES
    from .qualified_destruction import (
        SOURCE_INCARNATION_EXCLUSION_FIELD, is_relative_power_destruction_set, source_incarnation_excluding_destruction,
        is_combat_damaged_controller_destruction_set, is_same_name_anchored_destruction_set,
        same_name_anchored_destruction_node_capabilities,
    )
    if is_same_name_anchored_destruction_set(effect.get("set")):
        return same_name_anchored_destruction_node_capabilities(effects, target_schema, mechanics)
    if is_combat_damaged_controller_destruction_set(effect.get("set")):
        return ()
    if is_relative_power_destruction_set(effect.get("set")):
        return _relative_power_destruction_capabilities(effect, target_schema, mechanics)
    if SOURCE_INCARNATION_EXCLUSION_FIELD in effect:
        if target_schema is not None or "cr-115-targets" in mechanics:
            return ()
        try:
            source_incarnation_excluding_destruction(effect)
        except (TypeError, ValueError):
            return ()
        return ("permanent.destroy.fixed_set",)

    from .destruction_result_model import (
        CREATURE_TYPE_DESTRUCTION_DEPENDENCIES, CREATURE_TYPE_DESTRUCTION_FIELD,
        ChosenCreatureTypeDestruction, DESTRUCTION_RESULT_MECHANIC, DestructionFollowup,
    )

    if CREATURE_TYPE_DESTRUCTION_FIELD in effect:
        if target_schema is not None or mechanics.intersection({"cr-115-targets", "regeneration-prohibition"}):
            return ()
        try:
            ChosenCreatureTypeDestruction.from_effect(effect)
        except (TypeError, ValueError):
            return ()
        return CREATURE_TYPE_DESTRUCTION_DEPENDENCIES

    has_followup = "followup" in effect
    if has_followup != (DESTRUCTION_RESULT_MECHANIC in mechanics):
        return ()
    try:
        result_caps = (
            DestructionFollowup.from_destruction_effect(effect).capability_dependencies if has_followup else ()
        )
    except (TypeError, ValueError):
        return ()
    regeneration_prohibited = effect.get("regeneration_prohibited")
    expected_fields = {"op", "source", "set"} | ({"followup"} if has_followup else set()) | (
        {"regeneration_prohibited"}
        if regeneration_prohibited is True
        else set()
    )
    if (
        set(effect) != expected_fields
        or effect.get("op") != "destroy_all"
        or effect.get("source") != "$source"
        or ("regeneration-prohibition" in mechanics)
        is not (regeneration_prohibited is True)
    ):
        return ()
    try:
        spec = AffectedPermanentSetSpec.from_dict(effect["set"])
    except (AffectedPermanentSetError, KeyError, TypeError):
        return ()
    targeted = spec.controller_relation is AffectedControllerRelation.TARGET_PLAYER
    from ..attachment_destruction_model import AttachmentDestructionSetSpec, ATTACHED_DESTRUCTION_CAPABILITY, AttachedDestructionScope
    if isinstance(spec, AttachmentDestructionSetSpec):
        if has_followup or regeneration_prohibited is not None or 'attached-destruction-set' not in mechanics:
            return ()
        expected = None
        if spec.targeted:
            kind = 'land' if spec.scope is AttachedDestructionScope.AURAS_ON_LAND else 'creature'
            expected = {'zones':['battlefield'],'categories':['permanent'],'count':1,'types_any':[kind]}
        if target_schema != expected or ('cr-115-targets' in mechanics) is not spec.targeted:
            return ()
        if spec.targeted and spec.target_ref != '$target.0':
            return ()
        return ('permanent.destroy.fixed_set', ATTACHED_DESTRUCTION_CAPABILITY,
                *(('target.revalidate_resolution',) if spec.targeted else ()))
    schema = dict(target_schema or {})
    valid_player_schemas = (
        {
            "zones": ["player"],
            "categories": ["player"],
            "count": 1,
            "player_relation": "any",
        },
        {
            "zones": ["player"],
            "categories": ["player"],
            "count": 1,
            "player_relation": "opponent",
        },
    )
    prohibition_capability = (
        ("permanent.destroy.regeneration_prohibition",)
        if regeneration_prohibited is True
        else ()
    )
    from .qualified_destruction import qualified_destruction_capabilities
    query_capabilities=qualified_destruction_capabilities(spec.query)
    if spec.mana_value_filter is not None:
        query_capabilities=(*query_capabilities,*spec.mana_value_filter.capability_dependencies)
    if targeted:
        if "cr-115-targets" not in mechanics or schema not in valid_player_schemas:
            return ()
        if spec.target_controller != "$target.0":
            return ()
        return (
            "permanent.destroy.fixed_set",
            *query_capabilities,
            *prohibition_capability,
            *result_caps,
            "target.revalidate_resolution",
        )
    if target_schema is not None or "cr-115-targets" in mechanics:
        return ()
    return ("permanent.destroy.fixed_set", *query_capabilities, *prohibition_capability, *result_caps)


__all__ = [
    "mass_destruction_node_capabilities",
    "self_regeneration_node_capabilities",
    "targeted_destruction_node_capabilities",
]

from __future__ import annotations

"""Capability shape for temporary direct-target interaction programs."""

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from ..ability_fragments import ProtectionSpec, ability_fragment_from_dict
from ..compiler.direct_target import DirectPermanentTargetSpec
from ..compiler.temporary_target_interactions import (
    TEMPORARY_TARGET_INTERACTION_MECHANIC,
)
from ..compiler.fixed_target_effect_sequences import TEMPORARY_TARGET_CHARACTERISTIC_KEYWORDS
from ..rules.permanent_predicate_capability_shapes import (
    direct_permanent_target_schema_is_closed,
    direct_target_predicate_capabilities,
)
from .temporary_target_interactions import (
    TEMPORARY_TARGET_INTERACTION_CAPABILITY, CHOSEN_COLOR_TARGET_GRANT_CAPABILITY,
    CHOSEN_COLOR_TARGET_GRANT_FIELD, CHOSEN_COLOR_TARGET_GRANT_MECHANIC,
    CHOSEN_CARD_TYPE_PROTECTION_CAPABILITY, CHOSEN_CARD_TYPE_PROTECTION_FIELD,
    chosen_card_type_target_protection_effect,
    LAND_COUNT_SIGN_CAPABILITY, LAND_COUNT_SIGN_FIELD, LAND_COUNT_SIGN_MECHANIC,
    TargetConditionSpec, chosen_color_target_grant_effect, land_count_sign_payload_dependencies,
    TemporaryTargetInteractionError,
)


_KEYWORDS = frozenset(value.title() for value in TEMPORARY_TARGET_CHARACTERISTIC_KEYWORDS) | {"Protection"}


def _condition(value: object) -> bool:
    if value is None:
        return True
    if not isinstance(value, Mapping):
        return False
    try:
        TargetConditionSpec.from_dict(value)
    except (TemporaryTargetInteractionError, TypeError, ValueError):
        return False
    return True


def _protection_fragment(value: object) -> bool:
    if not isinstance(value, Mapping):
        return False
    try:
        fragment = ability_fragment_from_dict(value)
        return isinstance(fragment, ProtectionSpec)
    except (TypeError, ValueError):
        return False


def _chosen_color_target_grant_capabilities(effects, target_schema, mechanics):
    from ..replacement.immutable import FrozenMap
    from ..fixed_blocker_restrictions import CAPABILITY as BLOCKER_CAPABILITY
    from ..qualified_hexproof import QUALIFIED_HEXPROOF_CAPABILITY
    from .temporary_ability_grant import decode_temporary_ability_grant

    target = DirectPermanentTargetSpec(
        types_any=("creature",), controller_relation="you", source_exclusion=True,
    ).to_target_schema()
    if (FrozenMap(target_schema or {}) != FrozenMap(target)
            or not {TEMPORARY_TARGET_INTERACTION_MECHANIC, CHOSEN_COLOR_TARGET_GRANT_MECHANIC,
                    "cr-115-targets", "cr-611-continuous-effects", "cr-509-declare-blockers-step"} <= mechanics
            or len(effects) != 1 or type(effects[0].get(CHOSEN_COLOR_TARGET_GRANT_FIELD)) is not int
            or FrozenMap(effects[0]) != FrozenMap(chosen_color_target_grant_effect())):
        return ()
    try:
        for grant, _restriction in effects[0]["then_by_choice"].values():
            decode_temporary_ability_grant(grant)
    except (KeyError, TypeError, ValueError):
        return ()
    return (
        CHOSEN_COLOR_TARGET_GRANT_CAPABILITY, TEMPORARY_TARGET_INTERACTION_CAPABILITY,
        QUALIFIED_HEXPROOF_CAPABILITY, "damage.result.toxic", BLOCKER_CAPABILITY,
        "combat.declaration.typed_components", "continuous.resolution.declaration_rules_until_end_of_turn",
        "continuous.resolution.fixed_characteristics_until_end_of_turn",
        "target.revalidate_resolution", *direct_target_predicate_capabilities(target_schema),
    )


def chosen_color_target_grants_runtime_dependencies(program):
    if (CHOSEN_COLOR_TARGET_GRANT_MECHANIC not in program.coverage
            and CHOSEN_COLOR_TARGET_GRANT_CAPABILITY not in program.capability_dependencies
            and not any(CHOSEN_COLOR_TARGET_GRANT_FIELD in effect for effect in program.effects)):
        return ()
    required = _chosen_color_target_grant_capabilities(
        program.effects, program.target_schema, set(program.coverage),
    )
    if not required or (program.event, program.active_zone) != ("activate", "battlefield"):
        raise ValueError("Chosen-color grants require their exact battlefield activation and original creature target")
    return required


def _chosen_card_type_protection_capabilities(effects, target_schema, mechanics):
    from ..replacement.immutable import FrozenMap

    target = DirectPermanentTargetSpec(
        types_any=("creature",), controller_relation="you", source_exclusion=True,
    ).to_target_schema()
    if (not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
            or FrozenMap(target_schema) != FrozenMap(target)
            or not {TEMPORARY_TARGET_INTERACTION_MECHANIC,
                    "cr-115-targets", "cr-611-continuous-effects", "protection"} <= mechanics
            or len(effects) != 1 or type(effects[0].get(CHOSEN_CARD_TYPE_PROTECTION_FIELD)) is not int
            or FrozenMap(effects[0]) != FrozenMap(chosen_card_type_target_protection_effect())):
        return ()
    return (
        CHOSEN_CARD_TYPE_PROTECTION_CAPABILITY, TEMPORARY_TARGET_INTERACTION_CAPABILITY,
        "continuous.resolution.fixed_characteristics_until_end_of_turn", "protection.typed.debt",
        "target.revalidate_resolution", *direct_target_predicate_capabilities(target_schema),
    )


def chosen_card_type_protection_runtime_dependencies(program):
    from ..compiler.activated_costs import activated_ability_cost, plain_tap_activation_price_is_closed
    from ..replacement.immutable import thaw_value
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    from .effect_shape_walkers import contains_nested_key

    if (CHOSEN_CARD_TYPE_PROTECTION_CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers, program.cost_schema, program.target_schema),
                                        CHOSEN_CARD_TYPE_PROTECTION_FIELD)):
        return ()
    required = _chosen_card_type_protection_capabilities(
        program.effects, program.target_schema, set(program.coverage),
    )
    if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
            or program.destination is not None or program.event_condition is not None or program.trigger_limit is not None
            or program.provenance.get("granted_only") is True or len(program.handlers) != 1
            or not plain_tap_activation_price_is_closed(program.cost_schema)):
        raise ValueError("Chosen card-type protection requires its tap-only battlefield activation and original target")
    descriptor, = program.handlers
    if type(descriptor.get("schema_version")) is not int:
        raise ValueError("Chosen card-type protection requires its original activation catalog")
    ability = ActivatedAbilityCatalogHandler().validate(descriptor)
    if (program.ability_id != f"ability:{ability.ability_id}" or ability.builtin_semantic_key != program.key
            or ability.zones != ("battlefield",) or ability.mana_ability or ability.sorcery_speed
            or ability.activation_conditions or thaw_value(ability.target_schema) != thaw_value(program.target_schema)
            or not plain_tap_activation_price_is_closed(activated_ability_cost(ability))):
        raise ValueError("Chosen card-type protection catalog changed its activation or target")
    return required


def _keyword_choice_capabilities(
    effect: Mapping[str, Any],
    target_schema: Mapping[str, Any],
    mechanics: set[str],
) -> tuple[str, ...]:
    dependencies: set[str] = set()
    options = effect.get("options")
    branches = effect.get("then_by_choice")
    if (
        set(effect)
        != {"op", "player", "prompt", "options", "then_by_choice"}
        or effect.get("player")
        not in {"$controller", "$target.current_controller.0"}
        or not isinstance(options, (list, tuple))
        or not isinstance(branches, Mapping)
        or not isinstance(effect.get("prompt"), str)
        or not effect.get("prompt")
    ):
        return ()
    identities = [
        option.get("id") for option in options
        if isinstance(option, Mapping) and set(option) == {"id", "label"}
        and type(option.get("label")) is str and option.get("label")
    ]
    if (
        len(identities) != len(options)
        or any(type(value) is not str for value in identities)
        or len(set(identities)) != len(identities)
        or set(identities) != set(branches)
        or not (
            set(identities) == {"W", "U", "B", "R", "G"}
            or (len(identities) == 2 and set(identities) <= _KEYWORDS - {"Protection"})
        )
        or (len(identities) == 2 and effect.get("player") != "$controller")
    ):
        return ()
    for identity, branch in branches.items():
        if not isinstance(branch, (list, tuple)) or len(branch) != 1:
            return ()
        grant = branch[0]
        if (
            not isinstance(grant, Mapping)
            or grant.get("op") != "grant_keyword_until_end_of_turn"
            or grant.get("keyword") != (
                "Protection" if identity in "WUBRG" else identity
            )
        ):
            return ()
        if identity in "WUBRG":
            try:
                fragment = ability_fragment_from_dict(grant.get("ability_fragment"))
            except (TypeError, ValueError):
                return ()
            if not isinstance(fragment, ProtectionSpec) or fragment.quality != identity:
                return ()
        owned = temporary_target_interaction_node_capabilities(
            effects=branch, target_schema=target_schema, mechanic_ids=mechanics
        )
        if not owned:
            return ()
        dependencies.update(owned)
    return tuple(sorted(dependencies))


def _land_count_sign_capabilities(effects, target_schema, mechanics):
    from ..replacement.immutable import FrozenMap

    target = DirectPermanentTargetSpec(types_any=("creature",)).to_target_schema()
    if (FrozenMap(target_schema or {}) != FrozenMap(target) or len(effects) != 1
            or not {TEMPORARY_TARGET_INTERACTION_MECHANIC, LAND_COUNT_SIGN_MECHANIC,
                    "cr-115-targets", "cr-611-continuous-effects"} <= mechanics):
        return ()
    try:
        return land_count_sign_payload_dependencies(effects[0])
    except (TypeError, ValueError):
        return ()


def land_count_sign_runtime_dependencies(program):
    if (LAND_COUNT_SIGN_MECHANIC not in program.coverage
            and LAND_COUNT_SIGN_CAPABILITY not in program.capability_dependencies
            and not any(LAND_COUNT_SIGN_FIELD in effect for effect in program.effects)):
        return ()
    cost = (program.cost_schema or {}).get("loyalty_delta")
    required = _land_count_sign_capabilities(program.effects, program.target_schema, set(program.coverage))
    if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
            or type(cost) is not int or cost >= 0):
        raise ValueError("A land-count sign choice requires its original paid loyalty activation")
    return required


def temporary_target_interaction_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Recognize one closed temporary program over one direct target."""

    mechanics = {str(value).casefold() for value in mechanic_ids}
    if any(CHOSEN_CARD_TYPE_PROTECTION_FIELD in effect for effect in effects):
        return _chosen_card_type_protection_capabilities(effects, target_schema, mechanics)
    if LAND_COUNT_SIGN_MECHANIC in mechanics:
        return _land_count_sign_capabilities(effects, target_schema, mechanics)
    if CHOSEN_COLOR_TARGET_GRANT_MECHANIC in mechanics:
        return _chosen_color_target_grant_capabilities(effects, target_schema, mechanics)
    if (
        TEMPORARY_TARGET_INTERACTION_MECHANIC not in mechanics
        or not 1 <= len(effects) <= 4
        or not direct_permanent_target_schema_is_closed(target_schema)
    ):
        return ()
    assert target_schema is not None
    DirectPermanentTargetSpec.from_target_schema(target_schema)
    dependencies = {
        TEMPORARY_TARGET_INTERACTION_CAPABILITY,
        "target.revalidate_resolution",
        *direct_target_predicate_capabilities(target_schema),
    }
    seen_keyword_grants: set[tuple[str, str]] = set()
    for effect in effects:
        operation = effect.get("op")
        condition = effect.get("target_condition")
        if not _condition(condition):
            return ()
        condition_field = {"target_condition"} if condition is not None else set()
        if operation == "modify_stats_until_end_of_turn":
            if (
                set(effect)
                != {"op", "card", "power", "toughness"} | condition_field
                or effect.get("card") != "$target.0"
                or any(
                    not (
                        type(value) is int
                        or (type(value) is str and value in {"$x", "$neg_x"})
                    )
                    for value in (effect.get("power"), effect.get("toughness"))
                )
            ):
                return ()
            dependencies.add(
                "continuous.resolution.fixed_characteristics_until_end_of_turn"
            )
            continue
        if operation == "grant_keyword_until_end_of_turn":
            fragment = effect.get("ability_fragment")
            fragment_field = {"ability_fragment"} if fragment is not None else set()
            keyword = effect.get("keyword")
            identity = (str(keyword), str(condition))
            if (
                set(effect)
                != {"op", "card", "keyword"} | condition_field | fragment_field
                or effect.get("card") != "$target.0"
                or type(keyword) is not str or keyword not in _KEYWORDS
                or identity in seen_keyword_grants
                or (fragment is not None) != (keyword == "Protection")
                or (fragment is not None and not _protection_fragment(fragment))
            ):
                return ()
            seen_keyword_grants.add(identity)
            dependencies.add(
                "continuous.resolution.fixed_characteristics_until_end_of_turn"
            )
            if keyword == "Protection":
                dependencies.add("protection.typed.debt")
            continue
        if operation == "choose_option":
            owned = _keyword_choice_capabilities(effect, target_schema, mechanics)
            if not owned:
                return ()
            dependencies.update(owned)
            continue
        if operation == "grant_declaration_restriction_until_end_of_turn":
            if (
                set(effect) != {"op", "card", "restriction"}
                or effect.get("card") != "$target.0"
                or effect.get("restriction") != "unblockable"
            ):
                return ()
            dependencies.update(
                {
                    "combat.declaration.typed_components",
                    "continuous.resolution.declaration_rules_until_end_of_turn",
                }
            )
            continue
        if operation == "regenerate":
            if set(effect) != {"op", "card"} or effect.get("card") != "$target.0":
                return ()
            from .destruction_regeneration_capability_shapes import self_regeneration_node_capabilities
            owned=self_regeneration_node_capabilities(effects=(effect,),target_schema=target_schema,
                mechanic_ids={'regenerate','cr-115-targets'})
            if not owned:return ()
            dependencies.update(owned)
            continue
        return ()
    return tuple(sorted(dependencies))


__all__ = ["temporary_target_interaction_node_capabilities"]

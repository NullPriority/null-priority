from __future__ import annotations

"""Strict CardProgram node shapes with reviewed capability ownership."""

from typing import Any, Iterable, Mapping, Sequence

from ..native_rules import native
native_counter_stack_schemas = native.native_counter_stack_schemas
native_stack_counter_schema_closed = native.native_stack_counter_schema_closed

from ..next_turn_effect import NEXT_TURN_EFFECT_CAPABILITY, NEXT_TURN_EFFECT_FIELD, split_next_turn_effect
from .counter_placement_capability_shapes import fixed_counter_placement_node_capabilities, fixed_counter_placement_set_node_capabilities

from .casting_additional_costs import (
    AdditionalCostError, announced_zone_cost_capabilities,
    DAMAGE_QUALIFIED_SACRIFICE_VERSION,
    FixedCounterPlacementAdditionalCost,
    FixedSacrificeAdditionalCost,
    FixedZoneChangeAdditionalCost,
)
from .casting_additional_cost_groups import (
    fixed_alternative_additional_cost_node_capabilities,
    fixed_life_payment_additional_cost_node_capabilities,
    fixed_zone_change_additional_cost_capability,
)
from ..creature_subtypes import canonical_creature_subtype
from ..compiler.direct_target import DirectPermanentTargetSpec
from ..resolution_characteristic_model import (
    CHARACTERISTIC_OPERATION, FIXED_CHARACTERISTIC_INSTRUCTION_VERSIONS, FIXED_TARGET_COLOR_VERSION,
)
from ..defender_permission import is_temporary_defender_permission
from ..compiler.fixed_target_effect_sequences import (
    FIXED_SOURCE_CHARACTERISTIC_CAPABILITY,
    FIXED_SOURCE_CHARACTERISTIC_MECHANIC,
    FIXED_TARGET_CHARACTERISTIC_KEYWORDS,
)
from ..compiler.fixed_source_effect_sequences import (
    FIXED_SOURCE_SEQUENCE_MECHANIC,
    SOURCE_ZONE_OBJECT,
)
from ..keyword_counters import keyword_counter_mechanic
from .temporary_declaration_restrictions import (
    TEMPORARY_DECLARATION_RESTRICTION_KINDS,
    LOCKED_BLOCK_REQUIREMENTS,
    single_target_schema_from_declaration_group,
    temporary_declaration_restriction,
)
from .amass_capability_shapes import fixed_amass_node_capabilities
from .cumulative_upkeep_capability_shapes import (
    fixed_life_cumulative_upkeep_node_capabilities,
    fixed_mana_cumulative_upkeep_node_capabilities,
)
from .destruction_regeneration_capability_shapes import (
    mass_destruction_node_capabilities as _mass_destruction_capabilities,
    self_regeneration_node_capabilities as _self_regeneration_capabilities,
    targeted_destruction_node_capabilities as _targeted_destruction_capabilities,
)
from .damage_capability_shapes import fixed_damage_node_capabilities
from .fixed_target_sequence_shapes import fixed_target_effect_sequence_node_capabilities
from .permanent_predicate_capability_shapes import (
    direct_permanent_target_schema_is_closed,
    direct_target_predicate_capabilities,
    fixed_counter_target_schema_is_closed,
    fixed_counter_target_set_state_capabilities,
    public_state_query_capabilities,
)
from .tap_state_capability_shapes import targeted_tap_state_node_capabilities

_EXILE_MECHANIC = "exile"


def _mechanic_set(mechanic_ids: Iterable[str]) -> set[str]:
    return {str(value).casefold() for value in mechanic_ids}


def _single_additional_cost(cost_schema: Mapping[str, Any] | None, cost_type: type[Any]) -> Any | None:
    if not isinstance(cost_schema, Mapping) or set(cost_schema) != {"additional_costs"}:
        return None
    raw_costs = cost_schema.get("additional_costs")
    if not isinstance(raw_costs, list) or len(raw_costs) != 1:
        return None
    try:
        return cost_type.from_descriptor(raw_costs[0])
    except (AdditionalCostError, TypeError):
        return None


def _is_modify_stats_effect(
    effect: Mapping[str, Any], *, target_key: str, target_value: str,
) -> bool:
    return (
        effect.get("op") == "modify_stats_until_end_of_turn"
        and set(effect) == {"op", target_key, "power", "toughness"}
        and effect.get(target_key) == target_value
        and type(effect.get("power")) is int
        and type(effect.get("toughness")) is int
        and (effect["power"] != 0 or effect["toughness"] != 0)
    )


def _is_grant_keyword_effect(
    effect: Mapping[str, Any], *, target_value: str, granted: set[str],
) -> bool:
    keyword = effect.get("keyword")
    return (
        effect.get("op") == "grant_keyword_until_end_of_turn"
        and set(effect) == {"op", "card", "keyword"}
        and effect.get("card") == target_value
        and keyword in _FIXED_TARGET_SEQUENCE_KEYWORDS
        and keyword not in granted
    )


def fixed_counter_additional_cost_node_capabilities(
    *, cost_schema: Mapping[str, Any] | None
) -> tuple[str, ...]:
    """Recognize exactly one mandatory fixed counter casting cost."""
    cost = _single_additional_cost(cost_schema, FixedCounterPlacementAdditionalCost)
    return ("casting.additional_cost.fixed_counter_placement",) if cost is not None and cost.schema_version == 1 else ()


def fixed_sacrifice_additional_cost_node_capabilities(
    *, cost_schema: Mapping[str, Any] | None
) -> tuple[str, ...]:
    """Recognize exactly one mandatory fixed sacrifice casting cost."""
    cost = _single_additional_cost(cost_schema, FixedSacrificeAdditionalCost)
    return ("casting.additional_cost.fixed_sacrifice",) if cost is not None else ()


def fixed_zone_change_additional_cost_node_capabilities(
    *, cost_schema: Mapping[str, Any] | None
) -> tuple[str, ...]:
    """Recognize one typed single-object zone-change casting cost."""
    cost = _single_additional_cost(cost_schema, FixedZoneChangeAdditionalCost)
    if cost is None:
        return ()
    capability = fixed_zone_change_additional_cost_capability(cost)
    if cost.schema_version == DAMAGE_QUALIFIED_SACRIFICE_VERSION:
        return (capability, "casting.additional_cost.fixed_sacrifice")
    return (capability, *announced_zone_cost_capabilities(cost))


_DRAW_TARGET_SCHEMAS: tuple[Mapping[str, Any], ...] = (
    {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": "any",
        "count": 1,
    },
    {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": "opponent",
        "count": 1,
    },
)

_TARGETED_RETURN_TO_HAND_SCHEMAS: tuple[Mapping[str, Any], ...] = (
    {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
     "types_any": ["creature"], "owner_relation": "you"},
    *tuple(
        {
            "zones": ["battlefield"],
            "categories": ["permanent"],
            **({"types_any": list(kinds)} if kinds else {}),
            "count": 1,
        }
        for kinds in (
            ("artifact",),
            ("creature",),
            ("enchantment",),
            ("land",),
            (),
            ("artifact", "enchantment"),
            ("creature", "planeswalker"),
        )
    ),
    {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_none": ["land"],
        "count": 1,
    },
)
_TARGETED_EXPLORE_SCHEMA = {
    "zones": ["battlefield"],
    "categories": ["permanent"],
    "types_any": ["creature"],
    "controller_relation": "you",
    "count": 1,
}
_FIXED_TARGET_SEQUENCE_KEYWORDS = frozenset(
    value.title() for value in FIXED_TARGET_CHARACTERISTIC_KEYWORDS
)
_TARGETED_COUNTER_SCHEMAS = native_counter_stack_schemas()


def _positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _strict_positive_int(value: Any) -> bool:
    return type(value) is int and value > 0


def fixed_draw_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return the draw capability only for the closed fixed-count grammar."""

    mechanics = _mechanic_set(mechanic_ids)
    if "cr-121-drawing-a-card" not in mechanics or len(effects) != 1:
        return ()
    effect = effects[0]
    operation = effect.get("op")
    if operation == "draw_each_player" and "controls_permanent_named" in effect:
        from .named_controller_draw import valid

        if target_schema is None and valid(effect):
            return ("zone.draw.library_to_hand", "state_query.permanent.public_state_predicate")
        return ()
    if operation == "draw_with_actions":
        expected_actions = [
            {"action": "reveal", "public": True},
            {
                "action": "discard_unless_type",
                "card_type": "land",
            },
        ]
        if (
            target_schema is None
            and set(effect)
            == {
                "op",
                "player",
                "count",
                "private",
                "post_draw_actions",
            }
            and effect.get("player") == "$controller"
            and effect.get("count") == 1
            and type(effect.get("count")) is int
            and effect.get("private") is True
            and effect.get("post_draw_actions") == expected_actions
        ):
            return ("zone.draw.library_to_hand", "zone.draw.specifically_drawn_card_actions")
        return ()
    if target_schema is None and operation == "draw_each_player" and _positive_int(effect.get("count")):
        keys = set(effect)
        if (
            keys == {"op", "count"}
            or (keys == {"op", "count", "scope"} and effect.get("scope") == "controller_opponents")
            or (
                keys == {"op", "count", "scope", "controller_count"}
                and effect.get("scope") == "controller_and_opponents"
                and _positive_int(effect.get("controller_count"))
            )
        ):
            return ("zone.draw.library_to_hand",)
    if (
        operation == "draw_each_player"
        and set(effect) == {"op", "players", "count"}
        and effect.get("players") == ["$controller", "$target.0"]
        and _positive_int(effect.get("count"))
        and dict(target_schema or {}) in _DRAW_TARGET_SCHEMAS
        and target_schema.get("player_relation") == "opponent"
        and type(target_schema.get("count")) is int
        and "cr-115-targets" in mechanics
    ):
        return ("target.revalidate_resolution", "zone.draw.library_to_hand")
    if operation not in {"draw", "offer_draw"}:
        return ()
    expected_fields = (
        {"op", "player", "count", "private"}
        if operation == "draw"
        else {"op", "player", "drawer", "count", "private"}
    )
    if (
        set(effect) != expected_fields
        or not _positive_int(effect.get("count"))
        or effect.get("private") is not True
    ):
        return ()
    player = effect.get("player")
    drawer = effect.get("drawer", player)
    if player == "$controller" and drawer == "$controller":
        return (
            ("zone.draw.library_to_hand",)
            if target_schema is None
            else ()
        )
    if (
        (
            (operation == "draw" and player == "$target.0")
            or (operation == "offer_draw" and player == "$controller")
        )
        and drawer == "$target.0"
        and dict(target_schema or {}) in _DRAW_TARGET_SCHEMAS
        and "cr-115-targets" in mechanics
    ):
        return (
            "target.revalidate_resolution",
            "zone.draw.library_to_hand",
        )
    return ()


def fixed_scry_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return the Scry capability only for one fixed controller instruction."""

    mechanics = _mechanic_set(mechanic_ids)
    if "scry" not in mechanics or len(effects) != 1:
        return ()
    effect = effects[0]
    if (
        target_schema is None
        and set(effect) == {"op", "player", "count"}
        and effect.get("op") == "scry"
        and effect.get("player") == "$controller"
        and _positive_int(effect.get("count"))
    ):
        return ("library.scry.fixed_controller",)
    return ()


def single_explore_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return capabilities only for one permanent exploring once."""

    mechanics = _mechanic_set(mechanic_ids)
    if "explore" not in mechanics or len(effects) != 1:
        return ()
    from .entry_explore import entry_explore_node_capabilities

    if entry := entry_explore_node_capabilities(effects, target_schema):
        return entry
    effect = effects[0]
    if (
        set(effect) != {"op", "player", "card"}
        or effect.get("op") != "explore"
    ):
        return ()
    if (
        target_schema is None
        and effect.get("player") == "$source.controller"
        and effect.get("card") in ("$source", "$source.zone_object")
    ):
        return ("keyword_action.explore.single",)
    if (
        "cr-115-targets" in mechanics
        and dict(target_schema or {}) == _TARGETED_EXPLORE_SCHEMA
        and effect.get("player") == "$target.controller.0"
        and effect.get("card") == "$target.0"
    ):
        return (
            "keyword_action.explore.single",
            "target.revalidate_resolution",
        )
    return ()


def single_proliferate_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return the capability for one unmodified Proliferate instruction."""

    mechanics = _mechanic_set(mechanic_ids)
    if (
        "proliferate" not in mechanics
        or target_schema is not None
        or len(effects) != 1
    ):
        return ()
    from ..counter_placement_event_model import has_canonical_proliferate_choice_order
    from .proliferate_phase_out import uses_proliferate_phase_out, validate_proliferate_phase_out

    try:
        if uses_proliferate_phase_out(effects[0]):
            return validate_proliferate_phase_out(effects[0])
        if dict(effects[0]) != {"op": "proliferate"} and not has_canonical_proliferate_choice_order(effects[0]):
            return ()
    except (TypeError, ValueError):
        return ()
    return ("counter.producer.proliferate",)


def fixed_self_counter_keyword_action_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ownership for one exact fixed self-counter keyword action."""

    mechanics = _mechanic_set(mechanic_ids)
    from .controlled_counter_monstrosity import (
        CONTROLLED_COUNTER_MONSTROSITY_MECHANIC, controlled_counter_monstrosity_node_capabilities,
    )
    if CONTROLLED_COUNTER_MONSTROSITY_MECHANIC in mechanics:
        return controlled_counter_monstrosity_node_capabilities(effects, target_schema)
    if (
        target_schema is not None
        or len(effects) != 1
        or "cr-122-counters" not in mechanics
    ):
        return ()
    effect = effects[0]
    if (
        set(effect) != {"op", "action", "amount", "source"}
        or effect.get("op") != "fixed_self_counter_keyword_action"
        or effect.get("source") != "$source"
        or not _positive_int(effect.get("amount"))
    ):
        return ()
    action = effect.get("action")
    if action == "adapt" and "adapt" in mechanics:
        return ("keyword_action.adapt.fixed",)
    if action == "monstrosity" and "monstrosity" in mechanics:
        return ("keyword_action.monstrosity.fixed",)
    if action == "renown" and "renown" in mechanics:
        return ("counter.producer.renown",)
    if action == "fading" and "fading" in mechanics and effect["amount"] == 1:
        return ("counter.lifecycle.fading",)
    if action in {"vanishing_upkeep", "vanishing_sacrifice"} and "vanishing" in mechanics and effect["amount"] == 1:
        return ("counter.lifecycle.vanishing",)
    return ()


def fixed_bolster_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ownership for one exact fixed positive Bolster action."""

    mechanics = _mechanic_set(mechanic_ids)
    if (
        target_schema is not None
        or len(effects) != 1
        or not {"bolster", "cr-122-counters"}.issubset(mechanics)
    ):
        return ()
    effect = effects[0]
    if (
        set(effect) != {"op", "player", "amount"}
        or effect.get("op") != "fixed_bolster"
        or effect.get("player") != "$controller"
        or not (
            _positive_int(effect.get("amount"))
            or effect.get("amount") == "differently_named_artifact_tokens"
        )
    ):
        return ()
    return ("counter.producer.bolster",)


def targeted_destruction_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return capabilities only for the closed direct destruction grammar."""
    return _targeted_destruction_capabilities(
        effects=effects,
        target_schema=target_schema,
        mechanic_ids=mechanic_ids,
    )


def self_regeneration_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ownership for one closed fixed-object regeneration action."""
    return _self_regeneration_capabilities(
        effects=effects,
        target_schema=target_schema,
        mechanic_ids=mechanic_ids,
    )


def mass_destruction_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return capabilities only for the closed fixed-set destruction grammar."""
    return _mass_destruction_capabilities(
        effects=effects,
        target_schema=target_schema,
        mechanic_ids=mechanic_ids,
    )


def targeted_return_to_hand_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return capabilities only for the closed direct battlefield grammar."""

    if len(effects) != 1:
        return ()
    mechanics = _mechanic_set(mechanic_ids)
    if not {"return-to-owner-hand", "cr-115-targets"}.issubset(mechanics):
        return ()
    try:
        direct_target = DirectPermanentTargetSpec.from_target_schema(target_schema)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        direct_target = None
    if (
        dict(target_schema or {}) not in _TARGETED_RETURN_TO_HAND_SCHEMAS
        and direct_target is None
    ):
        return ()
    effect = effects[0]
    from .return_controlled_draw import FIELD, return_controlled_draw_node_dependencies

    if FIELD in effect:
        return return_controlled_draw_node_dependencies(effect, target_schema)
    if (
        set(effect) != {"op", "card"}
        or effect.get("op") != "bounce"
        or effect.get("card") != "$target.0"
    ):
        return ()
    return (
        "permanent.return.owner_hand",
        *(
            direct_target_predicate_capabilities(target_schema)  # type: ignore[arg-type]
            if direct_target is not None
            else ()
        ),
        "target.revalidate_resolution",
    )


def targeted_exile_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ownership for the closed battlefield exile shapes."""

    mechanics = _mechanic_set(mechanic_ids)
    from .exile_distributed_copy import MARKER, node_capabilities
    if any(MARKER in effect for effect in effects):
        return node_capabilities(effects, target_schema, mechanics)
    from .exile_unless_subtype_life import FIELD as SUBTYPE_LIFE_FIELD, exile_unless_subtype_life_node_capabilities
    if any(SUBTYPE_LIFE_FIELD in effect for effect in effects):
        return exile_unless_subtype_life_node_capabilities(effects, target_schema, mechanics)
    from ..relative_power_target import GREATEST_CREATURE_POWER_PREDICATE
    from .damage_permanent_recipients import damaged_creature_exile_node_capabilities

    occurrence = damaged_creature_exile_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
    )
    if occurrence:
        return occurrence

    if (
        isinstance(target_schema, Mapping) and target_schema.get("predicate") == GREATEST_CREATURE_POWER_PREDICATE
        and {_EXILE_MECHANIC, "cr-115-targets"} <= mechanics
        and len(effects) == 1 and effects[0].get("op") == "exile_permanent"
    ):
        from .greatest_power_target_shapes import greatest_power_target_node_capabilities

        return greatest_power_target_node_capabilities(
            effects=effects, target_schema=target_schema, mechanics=mechanics,
        )
    if (target_schema is None and _EXILE_MECHANIC in mechanics
            and 'cr-115-targets' not in mechanics and len(effects) == 1
            and set(effects[0]) == {'op', 'card'} and effects[0].get('op') == 'exile_permanent'):
        from ..attachment_references import AttachmentReferenceKind, AttachmentReferenceSpec
        expected = AttachmentReferenceSpec(AttachmentReferenceKind.ENCHANTED, 'permanent', schema_version=2)
        try:
            actual = AttachmentReferenceSpec.from_dict(effects[0]['card'])
        except (TypeError, ValueError):
            return ()
        if actual == expected:
            return ('permanent.exile.effect', 'object.reference.source_attachment_information')
        return ()
    if (
        not {_EXILE_MECHANIC, "cr-115-targets"}.issubset(mechanics)
        or len(effects) != 1
        or not direct_permanent_target_schema_is_closed(target_schema)
    ):
        return ()
    effect = effects[0]
    if (
        set(effect) != {"op", "card"}
        or effect.get("op") != "exile_permanent"
        or effect.get("card") != "$target.0"
    ):
        return ()
    assert target_schema is not None
    return (
        "permanent.exile.effect",
        *direct_target_predicate_capabilities(target_schema),
        "target.revalidate_resolution",
    )


def fixed_stack_counter_target_schema_is_closed(target_schema: Mapping[str, Any] | None) -> bool:
    return native_stack_counter_schema_closed(target_schema, _TARGETED_COUNTER_SCHEMAS)


def targeted_counter_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return capabilities only for the closed direct stack-counter grammar."""

    from ..stack_counter import (
        COUNTERED_ABILITY_ACTIVATION_LOCK_FIELD, COUNTERED_ABILITY_SOURCE_DESTROY_FIELD,
        COUNTERED_ABILITY_SOURCE_LOSS_FIELD,
    )

    from .stack_counter_name_scan import COUNTER_NAME_SCAN_OPERATION

    if effects and (
        effects[0].get("op") in {"resolve_stack_counter_followup", COUNTER_NAME_SCAN_OPERATION}
        or COUNTERED_ABILITY_SOURCE_LOSS_FIELD in effects[0]
        or COUNTERED_ABILITY_SOURCE_DESTROY_FIELD in effects[0]
        or COUNTERED_ABILITY_ACTIVATION_LOCK_FIELD in effects[0]
    ):
        from .stack_counter_followup import stack_counter_followup_node_capabilities
        return stack_counter_followup_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids)
    if len(effects) == 1 and effects[0].get("op") == "counter_unless_pay":
        from .stack_controller_payment_shapes import stack_controller_payment_node_capabilities
        return stack_controller_payment_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids)

    if (
        len(effects) == 1
        and target_schema is None
        and isinstance(effects[0], dict)
        and effects[0].get("op") == "counter_opponent_spells"
        and set(effects[0]) == {"op", "schema_version", "player"}
        and effects[0].get("schema_version") == 1
        and effects[0].get("player") == "$controller"
    ):
        return ("stack.counter.effect",)
    mechanics = _mechanic_set(mechanic_ids)
    if not {"counter", "cr-115-targets"}.issubset(mechanics) or len(effects) != 1:
        return ()
    from ..stack_spell_targeting import (
        CURRENT_TARGET_COUNTER, CURRENT_TARGET_COUNTER_CAPABILITIES, stack_spell_target_predicate,
    )
    try:
        if stack_spell_target_predicate(target_schema) is not None:
            return CURRENT_TARGET_COUNTER_CAPABILITIES if effects[0] == CURRENT_TARGET_COUNTER else ()
    except (TypeError, ValueError):
        return ()
    from ..stack_counter import (
        other_controller_ability_counter_capabilities,
        other_controller_spell_counter_capabilities,
    )
    if qualified := other_controller_ability_counter_capabilities(effects[0], target_schema):
        return qualified
    if qualified := other_controller_spell_counter_capabilities(effects[0], target_schema):
        return qualified
    if not fixed_stack_counter_target_schema_is_closed(target_schema):
        return ()
    from ..zone_trigger_events import COUNTER_DESTINATION_FIELD, COUNTER_SUSPEND_DESTINATION, counter_destination_payload_dependencies

    effect = effects[0]
    if effect.get(COUNTER_DESTINATION_FIELD) == COUNTER_SUSPEND_DESTINATION:
        from .counter_spell_suspend import counter_suspend_node_capabilities

        try:
            return counter_suspend_node_capabilities(effect, target_schema)
        except (ValueError, TypeError):
            return ()
    from ..stack_counter import (
        ANNOUNCED_X_COUNTER_FIELD, CONTROLLER_POISONED_COUNTER_FIELD,
        CREATURE_COUNT_COUNTER_FIELD, GREATEST_PERMANENT_MV_COUNTER_FIELD,
        NO_MANA_SPENT_COUNTER_FIELD, SHARED_CREATURE_COLOR_COUNTER_FIELD,
        announced_x_counter_capabilities, no_mana_spent_counter_capabilities,
        resolve_controller_poisoned_counter_capabilities, resolve_creature_count_counter_capabilities,
        resolve_greatest_permanent_mv_counter_capabilities, resolve_shared_creature_color_counter_capabilities,
    )

    for field, resolver in (
        (SHARED_CREATURE_COLOR_COUNTER_FIELD, resolve_shared_creature_color_counter_capabilities),
        (GREATEST_PERMANENT_MV_COUNTER_FIELD, resolve_greatest_permanent_mv_counter_capabilities),
        (CONTROLLER_POISONED_COUNTER_FIELD, resolve_controller_poisoned_counter_capabilities),
        (CREATURE_COUNT_COUNTER_FIELD, resolve_creature_count_counter_capabilities),
        (ANNOUNCED_X_COUNTER_FIELD, announced_x_counter_capabilities),
        (NO_MANA_SPENT_COUNTER_FIELD, no_mana_spent_counter_capabilities),
    ):
        if field in effect:
            try:
                return resolver(effect, target_schema)
            except (ValueError, TypeError):
                return ()
    destination_present = COUNTER_DESTINATION_FIELD in effect
    fields = {"op", "stack"} | ({COUNTER_DESTINATION_FIELD} if destination_present else set())
    if (
        set(effect) != fields
        or effect.get("op") != "counter_stack_target"
        or effect.get("stack") != "$target.0"
    ):
        return ()
    if destination_present and tuple(target_schema.get("categories", ())) != ("spell",):
        return ()
    try:
        destination_dependencies = counter_destination_payload_dependencies(effect)
    except ValueError:
        return ()
    from ..ability_source_information import ability_source_filter_dependencies
    return (
        "stack.counter.effect",
        "target.revalidate_resolution",
        *destination_dependencies,
        *ability_source_filter_dependencies(target_schema),
    )


def stack_counter_covered_mechanics(supplied: set[str]) -> set[str]:
    from .stack_controller_payment_cost import STACK_CONTROLLER_PAYMENT_CAPABILITY, STACK_CONTROLLER_PAYMENT_MECHANIC
    covered = {"counter"} if "stack.counter.effect" in supplied else set()
    if STACK_CONTROLLER_PAYMENT_CAPABILITY in supplied:
        covered.add(STACK_CONTROLLER_PAYMENT_MECHANIC)
    return covered


def fixed_counter_placement_batch_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ownership for one closed fixed multi-kind counter batch."""
    from .graveyard_counter_batch import FIELD as GRAVEYARD_BATCH, node_dependencies as graveyard_batch_dependencies

    if any(GRAVEYARD_BATCH in effect for effect in effects):
        return graveyard_batch_dependencies(effects, target_schema)

    mechanics = _mechanic_set(mechanic_ids)
    if "cr-122-counters" not in mechanics or len(effects) != 1:
        return ()
    effect = effects[0]
    if (
        set(effect) != {"op", "card", "placements", "source"}
        or effect.get("op") != "place_counter_batch"
        or effect.get("source") != "$source"
    ):
        return ()
    placements = effect.get("placements")
    if not isinstance(placements, (list, tuple)) or not 2 <= len(
        placements
    ) <= 3:
        return ()
    names: set[str] = set()
    keyword_counter = False
    for placement in placements:
        if not isinstance(placement, Mapping) or set(placement) != {
            "counter",
            "amount",
        }:
            return ()
        counter_name = placement.get("counter")
        amount = placement.get("amount")
        if (
            type(counter_name) is not str
            or not counter_name
            or counter_name != " ".join(counter_name.casefold().split())
            or counter_name in names
            or not _strict_positive_int(amount)
        ):
            return ()
        names.add(counter_name)
        counter_mechanic = keyword_counter_mechanic(counter_name)
        if counter_mechanic is not None:
            if counter_mechanic not in mechanics:
                return ()
            keyword_counter = True
    result = (
        "counter.producer.fixed_multikind_effect",
        *(("counter.characteristic.keyword",) if keyword_counter else ()),
    )
    if target_schema is None and effect.get("card") in {"$source", "$source.zone_object"}:
        return result
    if (
        "cr-115-targets" in mechanics
        and effect.get("card") == "$target.0"
        and fixed_counter_target_schema_is_closed(target_schema)
    ):
        assert target_schema is not None
        return (
            *result,
            *direct_target_predicate_capabilities(target_schema),
            "target.revalidate_resolution",
        )
    return ()


def fixed_source_effect_sequence_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ownership for one closed source-threaded counter sequence."""

    mechanics = _mechanic_set(mechanic_ids)
    if (
        target_schema is not None
        or not {
            FIXED_SOURCE_SEQUENCE_MECHANIC,
            "cr-122-counters",
            "cr-611-continuous-effects",
        }.issubset(mechanics)
        or not 2 <= len(effects) <= 4
    ):
        return ()
    counter = effects[0]
    if (
        set(counter) != {"op", "card", "counter", "amount", "source"}
        or counter.get("op") != "place_counters"
        or counter.get("card") != SOURCE_ZONE_OBJECT
        or type(counter.get("counter")) is not str
        or not counter.get("counter")
        or not _strict_positive_int(counter.get("amount"))
        or counter.get("source") != "$source"
    ):
        return ()
    counter_mechanic = keyword_counter_mechanic(counter.get("counter"))
    if counter_mechanic is not None and counter_mechanic not in mechanics:
        return ()
    grants: set[str] = set()
    for effect in effects[1:]:
        if _is_modify_stats_effect(effect, target_key="card", target_value=SOURCE_ZONE_OBJECT):
            continue
        if _is_grant_keyword_effect(effect, target_value=SOURCE_ZONE_OBJECT, granted=grants):
            keyword = effect["keyword"]
            keyword_mechanic = keyword_counter_mechanic(keyword)
            if keyword_mechanic is not None and keyword_mechanic not in mechanics:
                return ()
            grants.add(keyword)
            continue
        return ()
    return (
        "continuous.resolution.fixed_characteristics_until_end_of_turn",
        *(("counter.characteristic.keyword",) if counter_mechanic else ()),
        "counter.producer.fixed_effect",
        "resolution.effect_sequence.fixed_source",
    )


def fixed_target_characteristics_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ownership for one closed targeted fixed characteristic effect."""

    from .fixed_stat_multipliers import is_fixed_stat_multiplier, fixed_stat_multiplier_node_capabilities
    if any(is_fixed_stat_multiplier(effect) for effect in effects):
        return fixed_stat_multiplier_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids)
    if any(effect.get("schema_version") == 12 and effect.get("op") == "apply_source_characteristics_until_end_of_turn" for effect in effects):
        from .power_toughness_switch import power_toughness_switch_node_capabilities
        return power_toughness_switch_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids)
    if len(effects) == 1 and effects[0].get('op') == 'choose_option':
        from .temporary_keyword_removal import chosen_keyword_removal_capabilities
        return chosen_keyword_removal_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanic_ids)
    if any(effect.get('schema_version')==11 and effect.get('op')=='apply_source_characteristics_until_end_of_turn' for effect in effects):
        from .temporary_keyword_removal import temporary_keyword_removal_capabilities
        return temporary_keyword_removal_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanic_ids)

    if any(effect.get('schema_version') == 6 and effect.get('op') == 'apply_source_characteristics_until_end_of_turn' for effect in effects):
        from .target_characteristic_sets import target_characteristic_set_capabilities
        return target_characteristic_set_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanic_ids)
    mechanics = _mechanic_set(mechanic_ids)
    if not {
        "cr-115-targets",
        "cr-611-continuous-effects",
    }.issubset(mechanics) or not 1 <= len(effects) <= 3:
        return ()
    schema = dict(target_schema or {})
    if len(effects) == 2 and (
        _is_modify_stats_effect(effects[0], target_key="cards", target_value="$targets")
        and effects[1].get("op") == "grant_declaration_restriction_until_end_of_turn"
        and set(effects[1]) == {"op", "cards", "restriction"}
        and effects[1].get("cards") == "$targets"
        and effects[1].get("restriction") in TEMPORARY_DECLARATION_RESTRICTION_KINDS
    ):
        single = single_target_schema_from_declaration_group(schema)
        if single is not None and direct_permanent_target_schema_is_closed(single) and (
            "creature" in single.get("types_all", ()) or single.get("types_any") == ["creature"]
        ):
            required = {"cr-115-targets", "cr-611-continuous-effects", *temporary_declaration_restriction(str(effects[1]["restriction"])).mechanics}
            if required.issubset(mechanics):
                return (
                    "continuous.resolution.fixed_characteristics_until_end_of_turn",
                    "combat.declaration.typed_components",
                    "continuous.resolution.declaration_rules_until_end_of_turn",
                    *direct_target_predicate_capabilities(single),
                    "target.revalidate_resolution",
                )
        return ()
    if not direct_permanent_target_schema_is_closed(schema):
        return ()
    DirectPermanentTargetSpec.from_target_schema(schema)
    granted_keywords: set[str] = set()
    for effect in effects:
        if _is_modify_stats_effect(effect, target_key="card", target_value="$target.0"):
            continue
        if _is_grant_keyword_effect(effect, target_value="$target.0", granted=granted_keywords):
            granted_keywords.add(effect["keyword"])
            continue
        return ()
    return (
        "continuous.resolution.fixed_characteristics_until_end_of_turn",
        *direct_target_predicate_capabilities(schema),
        "target.revalidate_resolution",
    )


def _source_color_choice_dependencies(effects, target_schema, mechanic_ids):
    from ..compiler.source_protection_choices import source_color_choice
    from ..replacement.immutable import thaw_value

    choice = thaw_value(effects[0])
    if target_schema is not None or choice not in (source_color_choice(0), source_color_choice(1)):
        return ()
    mechanics = tuple(mechanic_ids)
    dependencies = set()
    for branch in choice["then_by_choice"].values():
        if any(type(branch[0][key]) is not int for key in ("power", "toughness")):
            return ()
        required = fixed_source_characteristics_node_capabilities(
            effects=branch, target_schema=None, mechanic_ids=mechanics,
        )
        if not required:
            return ()
        dependencies.update(required)
    return tuple(sorted(dependencies))


BLOCKER_SHRINK_GRANT = "static.artifact_creatures.menace_and_block_shrink"
BLOCKER_SHRINK_GRANT_TEMPLATE = "continuous-fixed-query-keyword-block-trigger-v1"
BLOCKER_SHRINK_REQUIREMENTS = (
    "continuous.ability.fixed_query_grant", "continuous.ability.fixed_query_keyword_grant",
    "combat.block.menace", "trigger.event.normalized_public_action", "trigger.placement.apnap",
    "trigger.event.block_pair_counterpart", "continuous.resolution.fixed_characteristics_until_end_of_turn",
    FIXED_SOURCE_CHARACTERISTIC_CAPABILITY,
)


def new_blocker_condition():
    return {"all": [{"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "new_block_by_creature", "op": "eq", "value": True}]}


def blocker_shrink_requirements(program):
    """Reconstruct the live query and typed grant without relying on declared dependencies."""
    combined = any(
        handler.get("handler_id") == "continuous.ability.fixed-query-grant.v1"
        and "Menace" in handler.get("modifier", {}).get("add_abilities", ())
        for handler in program.handlers
    )
    if (not combined and BLOCKER_SHRINK_GRANT not in program.capability_dependencies
            and program.provenance.get("template_id") != BLOCKER_SHRINK_GRANT_TEMPLATE):
        return ()
    from ..ability_fragments import GrantedTriggeredAbilitySpec
    from ..object_predicate import ObjectQuerySpec
    from ..semantic_runtime.continuous_components import FixedQueryAbilityGrantHandler

    if ((program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(program.handlers) != 1 or program.effects or program.target_schema is not None
            or program.cost_schema is not None or program.event_condition is not None):
        raise ValueError("A live keyword and trigger grant needs one static battlefield component")
    grant = FixedQueryAbilityGrantHandler().validate(program.handlers[0])
    expected = ObjectQuerySpec(zones=("battlefield",), types_all=("artifact", "creature"))
    if (grant.target_controller != "source_controller" or grant.exclude_source or grant.predicate != expected
            or grant.abilities != ("Menace",) or len(grant.fragments) != 1):
        raise ValueError("The two grants must cover the same controlled artifact creatures")
    fragment, = grant.fragments
    if (not isinstance(fragment, GrantedTriggeredAbilitySpec) or fragment.schema_version != 1
            or fragment.event != "creature.becomes_blocked_by"
            or fragment.semantic_key != f"{program.oracle_id}:{fragment.ability_id}"):
        raise ValueError("The block trigger must refer to its own untargeted child")
    return (BLOCKER_SHRINK_GRANT, *BLOCKER_SHRINK_REQUIREMENTS)


def validate_blocker_shrink_child(program, lookup):
    if not blocker_shrink_requirements(program):
        return
    from ..replacement.immutable import FrozenMap
    from ..compiler.fixed_target_effect_sequences import FixedSourceCharacteristicsTemplate

    fragment, = program.handlers[0]["modifier"]["add_ability_fragments"]
    child = lookup(fragment["value"]["semantic_key"])
    shape = FixedSourceCharacteristicsTemplate(source_kind="block-counterpart", power=-1, toughness=-1)
    expected = {**shape.effects[0], "card": "$event.block_counterpart"}
    if (child is None or child.oracle_id != program.oracle_id or child.ability_id != fragment["value"]["ability_id"]
            or child.provenance.get("granted_only") is not True or "granted_triggered_ability" not in child.coverage
            or any(not program.provenance.get(key) or child.provenance.get(key) != program.provenance[key]
                   for key in ("source_span", "face_id"))
            or (child.event, child.active_zone) != ("creature.becomes_blocked_by", "battlefield")
            or child.handlers or child.target_schema is not None or child.cost_schema is not None
            or child.trigger_limit is not None or FrozenMap(child.event_condition or {}) != FrozenMap(new_blocker_condition())
            or len(child.effects) != 1 or FrozenMap(child.effects[0]) != FrozenMap(expected)
            or not set(child.capability_dependencies).issubset(program.capability_dependencies)):
        raise ValueError("Expected one granted trigger shrinking only its original blocking creature")


def _block_counterpart_characteristics_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Validate the blocking counterpart before checking its ordinary source effect."""
    from ..compiler.fixed_target_effect_sequences import FixedSourceCharacteristicsTemplate
    if target_schema is not None or len(effects) != 1:
        return ()
    keywords = effects[0].get('keywords')
    if not isinstance(keywords, list) or len(keywords) > 1:
        return ()
    try:
        if keywords:
            template = FixedSourceCharacteristicsTemplate(source_kind='block-counterpart', keywords=tuple(keywords))
        else:
            template = FixedSourceCharacteristicsTemplate(source_kind='block-counterpart', power=-1, toughness=-1)
            if any(type(effects[0].get(field)) is not int for field in ("power", "toughness")):
                return ()
    except ValueError:
        return ()
    if effects[0] != {**template.effects[0], 'card': '$event.block_counterpart'}:
        return ()
    required = fixed_source_characteristics_node_capabilities(
        effects=template.effects, target_schema=None, mechanic_ids=mechanic_ids)
    return (*required, 'trigger.event.block_pair_counterpart') if required else ()


def fixed_source_characteristics_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ownership for one closed source-bound characteristic effect."""

    if len(effects) == 1 and effects[0].get("op") == "choose_option" and effects[0].get("prompt") == "Choose a color.":
        return _source_color_choice_dependencies(effects, target_schema, mechanic_ids)
    if len(effects) == 1 and isinstance(effects[0].get("card"), Mapping):
        from .fixed_resolution_characteristic_shapes import (
            fixed_attached_characteristic_node_capabilities, is_attached_characteristic_effect,
        )
        if is_attached_characteristic_effect(effects[0]):
            return fixed_attached_characteristic_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids)

    if any(effect.get('card') == '$event.block_counterpart' for effect in effects):
        return _block_counterpart_characteristics_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )

    if any(effect.get('schema_version')==11 and effect.get('op')=='apply_source_characteristics_until_end_of_turn' for effect in effects):
        from .temporary_keyword_removal import temporary_keyword_removal_capabilities
        return temporary_keyword_removal_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanic_ids)
    if any(effect.get('schema_version') == 10 and effect.get('op') == 'apply_source_characteristics_until_end_of_turn' for effect in effects):
        from .block_capacity_effect import temporary_block_capacity_capabilities
        return temporary_block_capacity_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids)
    if any(effect.get('schema_version') == 5 and effect.get('op') == 'apply_source_characteristics_until_end_of_turn' for effect in effects):
        from .toughness_assignment_effect import temporary_toughness_capabilities
        return temporary_toughness_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanic_ids)
    if any(effect.get('schema_version') == 4 and effect.get('op') == 'apply_source_characteristics_until_end_of_turn' for effect in effects):
        from .as_unblocked_effect import temporary_as_unblocked_capabilities
        return temporary_as_unblocked_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanic_ids)
    if any(is_temporary_defender_permission(effect) for effect in effects):
        from .defender_permission_effect import temporary_defender_permission_capabilities
        return temporary_defender_permission_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanic_ids)
    if any((effect.get('op') == CHARACTERISTIC_OPERATION
            and effect.get('schema_version') in {FIXED_TARGET_COLOR_VERSION,22,23})
           or (effect.get("op") == "choose_option" and effect.get("prompt") == "Choose a color for the target.")
           for effect in effects):
        from .resolution_characteristic_shapes import fixed_target_color_node_capabilities
        return fixed_target_color_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids)
    from .creature_subtype_set_results import is_creature_subtype_set_result

    if any(is_creature_subtype_set_result(effect) or (
            effect.get('op') == CHARACTERISTIC_OPERATION and type(effect.get('schema_version')) is int
            and effect['schema_version'] in FIXED_CHARACTERISTIC_INSTRUCTION_VERSIONS
    ) for effect in effects):
        from .resolution_characteristic_shapes import fixed_resolution_characteristic_capabilities
        return fixed_resolution_characteristic_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanic_ids)

    mechanics = _mechanic_set(mechanic_ids)
    if (
        target_schema is not None
        or FIXED_SOURCE_CHARACTERISTIC_MECHANIC not in mechanics
        or "cr-611-continuous-effects" not in mechanics
        or len(effects) != 1
    ):
        return ()
    effect = effects[0]
    expected_fields = {
        "op",
        "card",
        "set_card_types",
        "set_subtypes",
        "set_colors",
        "base_power",
        "base_toughness",
        "power",
        "toughness",
        "keywords",
    }
    if (
        set(effect) != expected_fields
        or effect.get("op")
        != "apply_source_characteristics_until_end_of_turn"
        or effect.get("card") != SOURCE_ZONE_OBJECT
    ):
        return ()
    from ..cast_event_amounts import is_colorless_cast_source_growth_effect

    if is_colorless_cast_source_growth_effect(effect):
        from ..cast_event_amounts import cast_mana_value_amount_dependencies
        from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES

        required = cast_mana_value_amount_dependencies(effects, mechanics)
        return ("continuous.resolution.fixed_characteristics_until_end_of_turn", FIXED_SOURCE_CHARACTERISTIC_CAPABILITY,
                *FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES["Trample"], *required)
    set_card_types = effect.get("set_card_types")
    set_subtypes = effect.get("set_subtypes")
    set_colors = effect.get("set_colors")
    base_power = effect.get("base_power")
    base_toughness = effect.get("base_toughness")
    power = effect.get("power")
    toughness = effect.get("toughness")
    keywords = effect.get("keywords")
    if set_card_types is not None and (
        not isinstance(set_card_types, list)
        or set_card_types != ["Artifact", "Creature"]
    ):
        return ()
    if set_subtypes is not None and (
        not isinstance(set_subtypes, list)
        or any(
            type(value) is not str or not value
            or canonical_creature_subtype(value) is None
            for value in set_subtypes
        )
        or len(set(set_subtypes)) != len(set_subtypes)
        or set_card_types is None
    ):
        return ()
    if set_colors is not None and (
        not isinstance(set_colors, list)
        or any(value not in "WUBRG" for value in set_colors)
        or set_colors != [value for value in "WUBRG" if value in set_colors]
        or len(set_colors) not in {0, 1, 2, 5}
    ):
        return ()
    if (
        (base_power is None) is not (base_toughness is None)
        or any(
            value is not None and type(value) is not int
            for value in (base_power, base_toughness)
        )
        or any(
            value is not None and value < 0
            for value in (base_power, base_toughness)
        )
        or type(power) is not int
        or type(toughness) is not int
        or not isinstance(keywords, list)
        or any(
            keyword not in _FIXED_TARGET_SEQUENCE_KEYWORDS
            for keyword in keywords
        )
        or len(set(keywords)) != len(keywords)
        or len(keywords) > 2
    ):
        return ()
    return _source_type_setting_dependencies(base_power, power, set_card_types, set_subtypes, toughness)


def _source_type_setting_dependencies(base_power, power, set_card_types, set_subtypes, toughness):
    if (
        (set_card_types is None) is not (set_subtypes is None)
        or (set_card_types is None) is not (base_power is None)
        or (base_power is not None and (power or toughness))
    ):
        return ()
    # Explicit +0/+0 is a closed, known modifier. The runtime deliberately
    # returns the source without creating continuous components for this case.
    return (
        "continuous.resolution.fixed_characteristics_until_end_of_turn",
        FIXED_SOURCE_CHARACTERISTIC_CAPABILITY,
    )


def temporary_declaration_restriction_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ownership for one closed target or source declaration rule."""

    if len(effects) != 1:
        return ()
    effect = effects[0]
    from .temporary_attack_requirements import (
        LIVE_OPPONENT_ATTACK_RULES, live_opponent_attack_node_capabilities,
    )
    if effect.get("restriction") in LIVE_OPPONENT_ATTACK_RULES:
        return live_opponent_attack_node_capabilities(effect, target_schema, mechanic_ids)
    if NEXT_TURN_EFFECT_FIELD in effect:
        if effect.get("restriction") in LOCKED_BLOCK_REQUIREMENTS:
            return ()
        try:
            original, _ = split_next_turn_effect(effect)
        except ValueError:
            return ()
        dependencies = temporary_declaration_restriction_node_capabilities(
            effects=(original,), target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
        return (*dependencies, NEXT_TURN_EFFECT_CAPABILITY) if dependencies else ()
    kind = effect.get("restriction")
    if isinstance(kind, Mapping):
        from .source_optional_unblockable import (
            SOURCE_OPTIONAL_UNBLOCKABLE_KIND, source_optional_unblockable_node_capabilities,
        )
        if kind.get("kind") == SOURCE_OPTIONAL_UNBLOCKABLE_KIND:
            return source_optional_unblockable_node_capabilities(
                effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
            )
        from ..temporary_attack_requirement_model import TEMPORARY_ATTACK_REQUIREMENT_KIND
        if kind.get('kind') == TEMPORARY_ATTACK_REQUIREMENT_KIND:
            from .temporary_attack_requirements import temporary_attack_requirement_node_capabilities
            return temporary_attack_requirement_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids)
        from ..temporary_all_blocker_model import TEMPORARY_ALL_BLOCKER_KIND
        if kind.get('kind') == TEMPORARY_ALL_BLOCKER_KIND:
            from .temporary_all_blockers import temporary_all_blocker_node_capabilities
            return temporary_all_blocker_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids)
        from ..source_block_pair_model import SOURCE_BLOCK_PAIR_KIND
        if kind.get('kind') == SOURCE_BLOCK_PAIR_KIND:
            from .source_block_pairs import source_block_pair_node_capabilities
            return source_block_pair_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids)
        from .fixed_blocker_restriction_shapes import fixed_blocker_restriction_node_capabilities
        return fixed_blocker_restriction_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids)
    group_target = set(effect) == {"op", "cards", "restriction"} and effect.get("cards") == "$targets"
    live_group = set(effect) == {"op", "set", "restriction"}
    if group_target or live_group:
        from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
        from ..declaration_rule_effects import declaration_group_query_is_closed
        if effect.get("op") != "grant_declaration_restriction_until_end_of_turn" or kind not in TEMPORARY_DECLARATION_RESTRICTION_KINDS:
            return ()
        schema = dict(target_schema or {})
        if group_target:
            single = single_target_schema_from_declaration_group(schema)
            if single is None:
                return ()
            if not direct_permanent_target_schema_is_closed(single) or not (
                "creature" in single.get("types_all", ()) or single.get("types_any") == ["creature"]
            ):
                return ()
        else:
            try:
                spec = AffectedPermanentSetSpec.from_dict(effect["set"])
            except (TypeError, ValueError):
                return ()
            if schema or not declaration_group_query_is_closed(spec.query) or spec.exclude_source or spec.controller_relation not in {
                PermanentControllerRelation.ANY, PermanentControllerRelation.ACTOR, PermanentControllerRelation.OPPONENTS,
            }:
                return ()
        required = {"cr-611-continuous-effects", *temporary_declaration_restriction(str(kind)).mechanics}
        if group_target:
            required.add("cr-115-targets")
        if not required.issubset(_mechanic_set(mechanic_ids)):
            return ()
        return ("combat.declaration.typed_components", "continuous.resolution.declaration_rules_until_end_of_turn",
                *(direct_target_predicate_capabilities(single) if group_target else public_state_query_capabilities(spec.query.state_predicate)),
                *(("target.revalidate_resolution",) if group_target else ()))
    if (
        set(effect) != {"op", "card", "restriction"}
        or effect.get("op")
        != "grant_declaration_restriction_until_end_of_turn"
        or effect.get("card") not in {"$source", SOURCE_ZONE_OBJECT, "$target.0"}
        or kind not in TEMPORARY_DECLARATION_RESTRICTION_KINDS and kind not in LOCKED_BLOCK_REQUIREMENTS
    ):
        return ()
    schema = dict(target_schema or {})
    target_subject = effect.get("card") == "$target.0"
    if kind in LOCKED_BLOCK_REQUIREMENTS:
        if target_subject and schema != {"zones": ["battlefield"], "categories": ["permanent"],
                                         "types_any": ["creature"], "count": 1}:
            return ()
        if not target_subject and (kind != "be_blocked_this_turn" or effect.get("card") != SOURCE_ZONE_OBJECT):
            return ()
    if (target_subject and not direct_permanent_target_schema_is_closed(target_schema)) or (not target_subject and schema):
        return ()
    required_mechanics = {
        "cr-611-continuous-effects",
        *temporary_declaration_restriction(str(kind)).mechanics,
    }
    if target_subject:
        required_mechanics.add("cr-115-targets")
    if not required_mechanics.issubset(_mechanic_set(mechanic_ids)):
        return ()
    return (
        "combat.declaration.typed_components",
        "continuous.resolution.declaration_rules_until_end_of_turn",
        *(direct_target_predicate_capabilities(target_schema) if target_subject else ()),
        *(("target.revalidate_resolution",) if target_subject else ()),
    )


def fixed_counter_placement_target_set_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return capabilities only for one closed optional permanent target set."""

    mechanics = _mechanic_set(mechanic_ids)
    support = "support" in mechanics
    if not {"cr-122-counters", "cr-115-targets"}.issubset(mechanics):
        return ()
    if len(effects) != 1:
        return ()
    effect = effects[0]
    expected_effect_fields = {
        "op",
        "cards",
        "maximum_targets",
        "counter",
        "amount",
        "source",
    }
    maximum = effect.get("maximum_targets")
    if (
        set(effect) != expected_effect_fields
        or effect.get("op") != "place_counters_on_targets"
        or effect.get("cards") != "$targets"
        or effect.get("source") != "$source"
        or not _strict_positive_int(maximum)
        or type(effect.get("counter")) is not str
        or not effect["counter"].strip()
        or not _strict_positive_int(effect.get("amount"))
    ):
        return ()
    counter_mechanic = keyword_counter_mechanic(effect.get("counter"))
    if counter_mechanic is not None and counter_mechanic not in mechanics:
        return ()
    characteristic_capabilities = (
        ("counter.characteristic.keyword",)
        if counter_mechanic is not None
        else ()
    )
    schema = dict(target_schema or {})
    allowed_schema_fields = {
        "zones",
        "categories",
        "types_any",
        "types_none",
        "controller_relation",
        "source_exclusion",
        "support_source_context",
        "state_predicate",
        "up_to",
    }
    if (
        set(schema) - allowed_schema_fields
        or schema.get("zones") != ["battlefield"]
        or schema.get("categories") != ["permanent"]
        or type(schema.get("up_to")) is not int
        or schema.get("up_to") != maximum
        or schema.get("controller_relation", "any")
        not in {"any", "you", "opponent"}
    ):
        return ()
    types_any = schema.get("types_any", ())
    if "types_any" in schema:
        if not isinstance(types_any, (list, tuple)) or tuple(types_any) not in {
            ("artifact",),
            ("battle",),
            ("creature",),
            ("enchantment",),
            ("land",),
            ("planeswalker",),
        }:
            return ()
    types_none = schema.get("types_none", ())
    if "types_none" in schema:
        if (
            not isinstance(types_none, (list, tuple))
            or tuple(types_none) != ("creature",)
            or tuple(types_any) != ("artifact",)
        ):
            return ()
    if "source_exclusion" in schema and schema["source_exclusion"] is not True:
        return ()
    state_capabilities = fixed_counter_target_set_state_capabilities(
        schema,
        types_any=tuple(types_any),
    )
    if state_capabilities is None:
        return ()
    if support:
        source_context = schema.get("support_source_context")
        if (
            str(effect.get("counter")).casefold() != "+1/+1"
            or effect.get("amount") != 1
            or tuple(types_any) != ("creature",)
            or "types_none" in schema
            or "controller_relation" in schema
            or bool(state_capabilities)
            or source_context not in {"permanent", "spell"}
            or (
                source_context == "permanent"
                and schema.get("source_exclusion") is not True
            )
            or (
                source_context == "spell"
                and "source_exclusion" in schema
            )
        ):
            return ()
        return (
            "counter.producer.support",
            "counter.producer.fixed_permanent_target_set_effect",
        )
    if "source_exclusion" in schema and not (
        effect.get("counter") == "slime"
        and effect.get("amount") == 1
        and schema
        == {
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": ["creature"],
            "source_exclusion": True,
            "up_to": 1,
        }
    ):
        return ()
    if "support_source_context" in schema:
        return ()
    return (
        "counter.producer.fixed_permanent_target_set_effect",
        *characteristic_capabilities,
        *state_capabilities,
        "target.revalidate_resolution",
    )


def fixed_player_counter_placement_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return capabilities only for one closed player-counter placement."""

    mechanics = _mechanic_set(mechanic_ids)
    if "cr-122-counters" not in mechanics or len(effects) != 1:
        return ()
    effect = effects[0]
    subject = effect.get("subjects")
    from ..rad_counter_model import RAD_CAPABILITY, RAD_PRODUCER_FIELD, versioned_rad_player_counter_effect

    try:
        versioned_rad = versioned_rad_player_counter_effect(effect)
    except ValueError:
        return ()
    base_fields = {"op", "subjects", "counter", "amount", "source"}
    if versioned_rad:
        base_fields.add(RAD_PRODUCER_FIELD)
    expected_fields = (
        base_fields | {"target"} if subject == "target" else base_fields
    )
    if (
        set(effect) != expected_fields
        or effect.get("op") != "place_player_counters"
        or subject
        not in {"controller", "target", "each-player", "each-opponent"}
        or type(effect.get("counter")) is not str
        or not effect["counter"].strip()
        or not _strict_positive_int(effect.get("amount"))
        or effect.get("source") != "$source"
    ):
        return ()
    required = ("counter.producer.fixed_player_effect",)
    if versioned_rad:
        required = (*required, RAD_CAPABILITY)
    if subject != "target":
        return required if target_schema is None else ()
    valid_schemas = (
        {
            "zones": ["player"],
            "categories": ["player"],
            "count": 1,
        },
        {
            "zones": ["player"],
            "categories": ["player"],
            "count": 1,
            "player_relation": "opponent",
        },
    )
    if (
        effect.get("target") != "$target.0"
        or "cr-115-targets" not in mechanics
        or dict(target_schema or {}) not in valid_schemas
    ):
        return ()
    return (*required, "target.revalidate_resolution")


__all__ = [
    "direct_target_predicate_capabilities",
    "fixed_alternative_additional_cost_node_capabilities",
    "fixed_counter_additional_cost_node_capabilities",
    "fixed_life_payment_additional_cost_node_capabilities",
    "fixed_sacrifice_additional_cost_node_capabilities",
    "fixed_zone_change_additional_cost_node_capabilities",
    "fixed_damage_node_capabilities",
    "mass_destruction_node_capabilities",
    "fixed_draw_node_capabilities",
    "fixed_counter_placement_node_capabilities",
    "fixed_counter_placement_batch_node_capabilities",
    "fixed_counter_target_schema_is_closed",
    "fixed_target_effect_sequence_node_capabilities",
    "fixed_source_effect_sequence_node_capabilities",
    "fixed_source_characteristics_node_capabilities",
    "fixed_target_characteristics_node_capabilities",
    "temporary_declaration_restriction_node_capabilities",
    "fixed_counter_placement_set_node_capabilities",
    "fixed_counter_placement_target_set_node_capabilities",
    "fixed_player_counter_placement_node_capabilities",
    "fixed_life_cumulative_upkeep_node_capabilities",
    "fixed_mana_cumulative_upkeep_node_capabilities",
    "single_explore_node_capabilities",
    "single_proliferate_node_capabilities",
    "self_regeneration_node_capabilities",
    "fixed_self_counter_keyword_action_node_capabilities",
    "fixed_bolster_node_capabilities",
    "fixed_amass_node_capabilities",
    "targeted_destruction_node_capabilities",
    "targeted_exile_node_capabilities",
    "targeted_return_to_hand_node_capabilities",
    "targeted_tap_state_node_capabilities",
    "targeted_counter_node_capabilities",
]

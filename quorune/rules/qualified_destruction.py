"""Descriptor-owned capability requirements for qualified destruction sets."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import Enum
from operator import gt, lt
from typing import Any

from ..affected_permanents import AffectedPermanentSetError, AffectedPermanentSetSpec
from ..attachment_destruction_model import uses_enchanted_permanent_state
from ..object_predicate import ObjectQuerySpec
from ..object_query import ObjectQueryResult
from ..mana_value_filter import ManaValueComparison, ManaValueFilter
from ..query_effect_amount_model import CastXAmountSpec
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects

QUALIFIED_DESTRUCTION_CAPABILITY='permanent.destroy.qualified_fixed_set'


COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_KIND = "combat_damaged_controller_mana_value_destruction"
COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_CAPABILITY = "permanent.destroy.combat_damaged_controller_mana_value"
COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_TEMPLATE = "combat-damaged-controller-mana-value-destruction-v1"


@dataclass(frozen=True, slots=True, init=False)
class CombatDamagedControllerDestructionSpec(AffectedPermanentSetSpec):
    controllers: tuple[str, ...] | None

    def __init__(self, value: int | CastXAmountSpec, controllers: tuple[str, ...] | None = None):
        if controllers is None:
            if value != CastXAmountSpec():
                raise AffectedPermanentSetError("An unbound combat damage set requires its announced X")
        elif (type(value) is not int or not isinstance(controllers, tuple) or not controllers
                or any(type(seat) is not str or not seat or seat.startswith("$") for seat in controllers)
                or controllers != tuple(sorted(set(controllers)))):
            raise AffectedPermanentSetError("A bound combat damage set requires a fixed X and unique player seats")
        AffectedPermanentSetSpec.__init__(
            self, query=ObjectQuerySpec(zones=("battlefield",), excluded_types=("land",)),
            mana_value_filter=ManaValueFilter(ManaValueComparison.EQUAL, value),
        )
        object.__setattr__(self, "controllers", controllers)

    def to_dict(self) -> dict[str, Any]:
        return {"selection_kind": COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_KIND, "schema_version": 1,
                "mana_value_filter": self.mana_value_filter.to_dict(),
                "controllers": list(self.controllers) if self.controllers is not None else None}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> CombatDamagedControllerDestructionSpec:
        if (not is_combat_damaged_controller_destruction_set(value)
                or set(value) != {"selection_kind", "schema_version", "mana_value_filter", "controllers"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise AffectedPermanentSetError("Combat damage destruction requires its closed versioned set")
        mana_value = ManaValueFilter.from_dict(value["mana_value_filter"])
        controllers = value["controllers"]
        if (mana_value.comparison is not ManaValueComparison.EQUAL
                or controllers is not None and not isinstance(controllers, (list, tuple))):
            raise AffectedPermanentSetError("Combat damage destruction requires exact mana value and player seats")
        return cls(mana_value.value, tuple(controllers) if controllers is not None else None)


def is_combat_damaged_controller_destruction_set(value: object) -> bool:
    return isinstance(value, Mapping) and value.get("selection_kind") == COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_KIND


def combat_damaged_controller_destruction_effect():
    return {"op": "destroy_all", "source": "$source",
            "set": CombatDamagedControllerDestructionSpec(CastXAmountSpec()).to_dict()}


def combat_damaged_controller_destruction_node_capabilities(effects, target_schema):
    if (target_schema is not None or len(effects) != 1
            or FrozenMap(effects[0]) != FrozenMap(combat_damaged_controller_destruction_effect())):
        return ()
    try:
        spec = CombatDamagedControllerDestructionSpec.from_dict(effects[0]["set"])
    except (TypeError, ValueError):
        return ()
    from ..public_history_query_model import PUBLIC_HISTORY_QUERY_CAPABILITY

    return (COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_CAPABILITY, "permanent.destroy.fixed_set",
            PUBLIC_HISTORY_QUERY_CAPABILITY, *spec.mana_value_filter.capability_dependencies)


def combat_damaged_controller_destruction_price(cost) -> bool:
    from ..activation_usage import ActivationLimit
    from ..activation_x import exact_mana_only_x_activation_cost

    if not isinstance(cost, Mapping) or cost.get("activation_limit") != ActivationLimit.ONCE_PER_TURN.value:
        return False
    ordinary_cost = thaw_value(FrozenMap(cost))
    del ordinary_cost["activation_limit"]
    return exact_mana_only_x_activation_cost(ordinary_cost)


def combat_damaged_controller_destruction_runtime_dependencies(program):
    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                   if is_combat_damaged_controller_destruction_set(effect.get("set")))
    if not marked and COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_CAPABILITY not in program.capability_dependencies:
        return ()
    from ..activation_usage import ACTIVATION_ONCE_PER_TURN_CAPABILITY, ActivationLimit
    from ..activation_x import ANNOUNCED_ACTIVATION_X_CAPABILITY
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    required = combat_damaged_controller_destruction_node_capabilities(program.effects, program.target_schema)
    if (not required or marked != tuple(program.effects) or program.event_condition is not None
            or (program.event, program.active_zone) != ("activate", "battlefield")
            or not combat_damaged_controller_destruction_price(program.cost_schema)
            or len(program.handlers) != 1):
        raise ValueError("Combat damage destruction requires its complete unlimited-timing once-per-turn X activation")
    abilities = activated_abilities_from_descriptors(program.handlers)
    if len(abilities) != 1:
        raise ValueError("Combat damage destruction needs the original activation descriptor")
    ability, = abilities
    if (ability.builtin_semantic_key != program.key or ability.zones != ("battlefield",)
            or ability.mana_ability or ability.sorcery_speed or ability.activation_conditions
            or ability.activation_limit is not ActivationLimit.ONCE_PER_TURN
            or ability.target_schema is not None
            or FrozenMap(activated_ability_cost(ability)) != FrozenMap(program.cost_schema)):
        raise ValueError("Combat damage destruction changed the original activated price or timing")
    return (*required, ANNOUNCED_ACTIVATION_X_CAPABILITY, ACTIVATION_ONCE_PER_TURN_CAPABILITY)


def is_closed_combat_damaged_controller_destruction_program(program) -> bool:
    try:
        required = combat_damaged_controller_destruction_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def bind_combat_damaged_controller_destruction(host, item, effect):
    from ..damage_turn_history import players_dealt_combat_damage_by_this_turn

    program = host.semantics.get(item.semantic_key)
    logical_id = item.context.get("source_logical_object_id")
    if (item.kind != "activated_ability" or item.context.get("currently_resolving") is not True
            or item.targets or item.controller not in host.active_seats
            or type(logical_id) is not str or logical_id.rpartition("@")[0] != item.source_object_id
            or not logical_id.rpartition("@")[2].isdigit()
            or type(item.x_value) is not int or item.x_value < 0
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not combat_damaged_controller_destruction_runtime_dependencies(program)):
        raise ValueError("Combat damage destruction lost the original resolving source or announced X")
    initial = FrozenMap(effect) == FrozenMap(combat_damaged_controller_destruction_effect())
    controllers = tuple(seat for seat in players_dealt_combat_damage_by_this_turn(host.state, logical_id)
                        if seat in host.active_seats)
    if not controllers:
        if not initial:
            raise ValueError("Combat damage destruction lost its committed player set before resume")
        return None
    result = {"op": "destroy_all", "source": host._semantic_value("$source", item),
              "set": CombatDamagedControllerDestructionSpec(item.x_value, controllers).to_dict()}
    if initial:
        return result
    selections = effect.get("_replacement_selections")
    if (not isinstance(selections, (list, tuple)) or not selections
            or FrozenMap({key: value for key, value in effect.items() if key != "_replacement_selections"}) != FrozenMap(result)):
        raise ValueError("Combat damage destruction changed its bound set before replacement resume")
    return dict(effect)


TARGET_RELATIVE_POWER_DESTRUCTION_KIND = "target_relative_power_destruction"
TARGET_RELATIVE_POWER_DESTRUCTION_CAPABILITY = "permanent.destroy.target_relative_power_set"
TARGET_RELATIVE_POWER_DESTRUCTION_DEPENDENCIES = (
    TARGET_RELATIVE_POWER_DESTRUCTION_CAPABILITY,
    "permanent.destroy.fixed_set",
    "target.revalidate_resolution",
)


class RelativePowerDestructionScope(str, Enum):
    GREATER = "greater"
    LESS_THAN_CONTROLLED = "less_than_controlled"


@dataclass(frozen=True, slots=True, init=False)
class RelativePowerDestructionSetSpec(AffectedPermanentSetSpec):
    scope: RelativePowerDestructionScope
    target_ref: str

    def __init__(self, scope: RelativePowerDestructionScope, target_ref: str):
        if not isinstance(scope, RelativePowerDestructionScope) or type(target_ref) is not str or not target_ref:
            raise AffectedPermanentSetError("Relative-power destruction requires one typed comparison and target")
        AffectedPermanentSetSpec.__init__(self, query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)))
        object.__setattr__(self, "scope", scope)
        object.__setattr__(self, "target_ref", target_ref)

    @property
    def target_must_be_controlled(self) -> bool:
        return self.scope is RelativePowerDestructionScope.LESS_THAN_CONTROLLED

    def target_schema(self) -> dict[str, Any]:
        schema = {
            "zones": ["battlefield"], "categories": ["permanent"],
            "count": 1, "types_any": ["creature"],
        }
        if self.target_must_be_controlled:
            schema["controller_relation"] = "you"
        return schema

    def to_dict(self) -> dict[str, Any]:
        return {
            "selection_kind": TARGET_RELATIVE_POWER_DESTRUCTION_KIND,
            "schema_version": 1, "scope": self.scope.value, "target_ref": self.target_ref,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> RelativePowerDestructionSetSpec:
        if (
            not isinstance(value, Mapping)
            or set(value) != {"selection_kind", "schema_version", "scope", "target_ref"}
            or value["selection_kind"] != TARGET_RELATIVE_POWER_DESTRUCTION_KIND
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
        ):
            raise AffectedPermanentSetError("Relative-power destruction has a closed versioned selection")
        return cls(RelativePowerDestructionScope(value["scope"]), value["target_ref"])


def is_relative_power_destruction_set(value: object) -> bool:
    return isinstance(value, Mapping) and value.get("selection_kind") == TARGET_RELATIVE_POWER_DESTRUCTION_KIND


def relative_power_destruction_instruction(
    effect: Mapping[str, Any], *, resolved: bool = False,
) -> RelativePowerDestructionSetSpec:
    fields = set(effect)
    if resolved:
        fields -= {"reason", "_replacement_selections"}
    if (fields != {"op", "source", "set"} or effect["op"] != "destroy_all"
            or not is_relative_power_destruction_set(effect["set"])):
        raise ValueError("Relative-power destruction requires its exact simultaneous instruction")
    spec = RelativePowerDestructionSetSpec.from_dict(effect["set"])
    if (resolved and spec.target_ref.startswith("$")
            or not resolved and (spec.target_ref != "$target.0" or effect["source"] != "$source")):
        raise ValueError("Relative-power destruction requires the resolving creature target")
    return spec


def select_relative_power_destruction_rows(
    rows: tuple[ObjectQueryResult, ...], spec: RelativePowerDestructionSetSpec, *, actor: str,
) -> tuple[ObjectQueryResult, ...]:
    anchor = next((row for row in rows if row.ref == spec.target_ref), None)
    if anchor is None or (spec.target_must_be_controlled and anchor.controller != actor):
        raise AffectedPermanentSetError("Relative-power destruction requires its current legal creature anchor")
    if any(type(row.effective_power) is not int for row in rows):
        raise AffectedPermanentSetError("Relative-power destruction requires exact current creature power")
    comparison = lt if spec.target_must_be_controlled else gt
    return tuple(row for row in rows if comparison(row.effective_power, anchor.effective_power))


SAME_NAME_ANCHORED_DESTRUCTION_KIND = "same_name_anchored_destruction"
SAME_NAME_ANCHORED_DESTRUCTION_CAPABILITY = "permanent.destroy.same_name_anchored_set"
SAME_NAME_ANCHORED_DESTRUCTION_TEMPLATE = "same-name-anchored-destruction-v1"
SAME_NAME_ANCHORED_DESTRUCTION_DEPENDENCIES = (
    SAME_NAME_ANCHORED_DESTRUCTION_CAPABILITY, "permanent.destroy.fixed_set",
    "target.revalidate_resolution",
)


@dataclass(frozen=True, slots=True, init=False)
class SameNameAnchoredDestructionSetSpec(AffectedPermanentSetSpec):
    target_ref: str
    stack_ref: str

    def __init__(self, target_ref: str, stack_ref: str):
        if any(type(value) is not str or not value or value != value.strip() for value in (target_ref, stack_ref)):
            raise AffectedPermanentSetError("Same-name destruction needs one target and one resolving stack object")
        AffectedPermanentSetSpec.__init__(self, query=ObjectQuerySpec(zones=("battlefield",)))
        object.__setattr__(self, "target_ref", target_ref)
        object.__setattr__(self, "stack_ref", stack_ref)

    def to_dict(self):
        return {"selection_kind": SAME_NAME_ANCHORED_DESTRUCTION_KIND, "schema_version": 1,
                "target_ref": self.target_ref, "stack_ref": self.stack_ref}

    @classmethod
    def from_dict(cls, value):
        if (not is_same_name_anchored_destruction_set(value)
                or set(value) != {"selection_kind", "schema_version", "target_ref", "stack_ref"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise AffectedPermanentSetError("Same-name destruction requires its closed versioned selection")
        return cls(value["target_ref"], value["stack_ref"])


def is_same_name_anchored_destruction_set(value):
    return isinstance(value, Mapping) and value.get("selection_kind") == SAME_NAME_ANCHORED_DESTRUCTION_KIND


def same_name_anchored_destruction_target_schema():
    from ..compiler.direct_target import DirectPermanentTargetSpec

    return DirectPermanentTargetSpec(types_none=("land",)).to_target_schema()


def same_name_anchored_destruction_effect():
    return {"op": "destroy_all", "source": "$source",
            "set": SameNameAnchoredDestructionSetSpec("$target.0", "$stack").to_dict()}


def same_name_anchored_destruction_instruction(effect, *, resolved=False):
    fields = set(effect) - ({"reason", "_replacement_selections"} if resolved else set())
    if fields != {"op", "source", "set"} or effect["op"] != "destroy_all":
        raise ValueError("Same-name destruction requires one closed simultaneous instruction")
    spec = SameNameAnchoredDestructionSetSpec.from_dict(effect["set"])
    if resolved:
        if any(ref.startswith("$") for ref in (spec.target_ref, spec.stack_ref)):
            raise ValueError("Same-name destruction requires its resolved stack and target")
    elif FrozenMap(effect) != FrozenMap(same_name_anchored_destruction_effect()):
        raise ValueError("Same-name destruction requires its original announced target")
    return spec


def same_name_anchored_destruction_node_capabilities(effects, target_schema, mechanics):
    if (len(effects) != 1 or thaw_value(target_schema) != same_name_anchored_destruction_target_schema()
            or type(target_schema["count"]) is not int or "cr-115-targets" not in mechanics):
        return ()
    try:
        same_name_anchored_destruction_instruction(effects[0])
    except (KeyError, TypeError, ValueError):
        return ()
    return SAME_NAME_ANCHORED_DESTRUCTION_DEPENDENCIES


def same_name_anchored_destruction_runtime_dependencies(program):
    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                   if is_same_name_anchored_destruction_set(effect.get("set")))
    if not marked and SAME_NAME_ANCHORED_DESTRUCTION_CAPABILITY not in program.capability_dependencies:
        return ()
    required = same_name_anchored_destruction_node_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or marked != tuple(program.effects) or (program.event, program.active_zone) != ("resolve", "stack")
            or type(program.ability_id) is not str or not program.ability_id.startswith("spell:")
            or program.cost_schema is not None or program.event_condition is not None or program.handlers):
        raise ValueError("Same-name destruction requires its original single resolving spell")
    return required


def select_same_name_anchored_destruction_rows(query, rows, spec, *, actor):
    from ..selection.target_query import target_identity_matches_snapshot
    from .same_name_zone_moves import select_rows_sharing_rules_names

    item = next((row for row in query.state.stack if row.ref == spec.stack_ref), None)
    if (item is None or item.kind not in {"spell", "spell_copy"} or item.controller != actor
            or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True or tuple(item.targets) != (spec.target_ref,)):
        raise AffectedPermanentSetError("Same-name destruction lost its original revalidated resolving target")
    program = query.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not query.semantic_program_is_current_trusted(program)
            or not same_name_anchored_destruction_runtime_dependencies(program)):
        raise AffectedPermanentSetError("Same-name destruction needs its current trusted resolving spell")
    snapshots = item.context.get("target_snapshots")
    snapshot = snapshots.get(spec.target_ref) if isinstance(snapshots, Mapping) else None
    anchor = next((row for row in rows if row.ref == spec.target_ref), None)
    if (anchor is None or "land" in anchor.types or not isinstance(snapshot, Mapping)
            or snapshot.get("object_id") != anchor.object_id or type(snapshot.get("zone_change_counter")) is not int
            or not target_identity_matches_snapshot(query, spec.target_ref, snapshot)):
        raise AffectedPermanentSetError("Same-name destruction requires its original current nonland permanent")
    return select_rows_sharing_rules_names(query, anchor, rows)


SOURCE_INCARNATION_EXCLUSION_FIELD = 'source_incarnation_exclusion_version'
SOURCE_INCARNATION_EXCLUDING_SET = AffectedPermanentSetSpec(
    query=ObjectQuerySpec(zones=('battlefield',)),
    exclude_source=True,
)


def source_incarnation_excluding_destruction(value, *, resolved=False):
    """Validate the entire fixed battlefield set and its original source binding."""
    fields = {'op', 'source', 'set', SOURCE_INCARNATION_EXCLUSION_FIELD}
    actual = set(value)
    if resolved:
        actual -= {'reason', '_replacement_selections'}
    version = value.get(SOURCE_INCARNATION_EXCLUSION_FIELD)
    if actual != fields or value.get('op') != 'destroy_all' or type(version) is not int or version != 1:
        raise ValueError('Source-incarnation destruction requires its exact fixed-set instruction')
    spec = AffectedPermanentSetSpec.from_dict(value['set'])
    if spec != SOURCE_INCARNATION_EXCLUDING_SET:
        raise ValueError('Source-incarnation destruction requires all battlefield permanents')
    source = value['source']
    if not resolved and source != '$source.zone_object':
        raise ValueError('Source-incarnation destruction requires the original battlefield object')
    if resolved and source is None:
        return replace(spec, exclude_source=False)
    if type(source) is not str or not source:
        raise ValueError('Source-incarnation destruction requires a resolved public reference')
    return spec


def qualified_destruction_capabilities(query):
    from ..object_predicate import object_query_capabilities
    from .permanent_predicate_capability_shapes import PUBLIC_PERMANENT_STATE_CAPABILITY

    advanced=(query.numeric_characteristic is not None or query.commander is not None
        or bool(query.colors_none or query.excluded_supertypes or query.any_of)
        or 'aura' in query.excluded_subtypes or uses_enchanted_permanent_state(query)
        or bool(set(query.subtypes_all)&{'aura','equipment'}))
    uses_entry_turn = query.state_predicate is not None and query.state_predicate.entered_this_turn
    return tuple(sorted({*((QUALIFIED_DESTRUCTION_CAPABILITY,) if advanced else ()),
        *(('state_query.commander.designation',) if query.commander is not None else ()),
        *((PUBLIC_PERMANENT_STATE_CAPABILITY,) if uses_entry_turn else ()),
        *object_query_capabilities(query)}))


def qualified_destruction_payload_dependencies(value):
    if value.get('op')!='destroy_all':return ()
    if SOURCE_INCARNATION_EXCLUSION_FIELD in value:
        source_incarnation_excluding_destruction(value)
        return ('permanent.destroy.fixed_set',)
    if is_relative_power_destruction_set(value.get("set")):
        relative_power_destruction_instruction(value)
        return TARGET_RELATIVE_POWER_DESTRUCTION_DEPENDENCIES
    if is_same_name_anchored_destruction_set(value.get("set")):
        same_name_anchored_destruction_instruction(value)
        return SAME_NAME_ANCHORED_DESTRUCTION_DEPENDENCIES
    query = AffectedPermanentSetSpec.from_dict(value['set']).query
    capabilities = qualified_destruction_capabilities(query)
    if value.get('regeneration_prohibited') is True and uses_enchanted_permanent_state(query):
        return (*capabilities, 'permanent.destroy.regeneration_prohibition')
    return capabilities

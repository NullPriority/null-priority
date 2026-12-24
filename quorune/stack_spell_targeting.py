from __future__ import annotations

"""Closed stack predicates for current announced target subjects."""

from collections.abc import Iterable, Mapping
from enum import Enum

from .native_rules import native
from .replacement.immutable import thaw_value


class StackSpellTargetPredicate(str, Enum):
    PLAYER = "spell_targets_player_v1"
    CONTROLLER = "spell_targets_controller_v1"
    CREATURE = "spell_targets_creature_v1"
    ENCHANTMENT = "spell_targets_enchantment_v1"
    CONTROLLED_PERMANENT = "spell_targets_controlled_permanent_v1"
    CONTROLLER_OR_CONTROLLED_PERMANENT = "spell_targets_controller_or_controlled_permanent_v1"
    CONTROLLED_CREATURE = "spell_targets_controlled_creature_v1"
    STACK_CONTROLLER_OR_CONTROLLED_CREATURE = "stack_targets_controller_or_controlled_creature_v1"
    STACK_CREATURE = "stack_targets_creature_v1"
    STACK_CONTROLLED_PERMANENT = "stack_targets_controlled_permanent_v1"
    STACK_CONTROLLED_POWER_SEVEN = "stack_targets_controlled_power_seven_creature_v1"
    CONTROLLED_ARTIFACT_OR_CREATURE = "spell_targets_controlled_artifact_or_creature_v1"
    SOURCE = "spell_targets_current_ability_source_v1"
    INSTANT_OR_AURA_CONTROLLED_PERMANENT = "instant_or_aura_targets_controlled_permanent_v1"

    @property
    def includes_abilities(self) -> bool:
        return native.native_stack_subject_includes_abilities(self.value)

    def accepts_item(self, item: object, category: object, *, stack: Iterable[object]) -> bool:
        """Pair the announced category with a live object in the closed domain."""
        from .object_query import ObjectDomain, is_rules_object, stack_domain

        domain = stack_domain(item)
        if domain is None or domain.value != category or not is_rules_object(item, stack=stack):
            return False
        return domain.value in ObjectDomain.stack_categories(includes_abilities=self.includes_abilities)

    def target_schema(self) -> dict:
        from .object_query import ObjectDomain

        return {
            "zones": ["stack"],
            "categories": list(ObjectDomain.stack_categories(
                includes_abilities=self.includes_abilities,
            )),
            "source_exclusion": True,
            "count": 1,
            "predicate": self.value,
        }


STACK_SPELL_TARGET_PREDICATES = frozenset(value.value for value in StackSpellTargetPredicate)
CURRENT_TARGET_COUNTER = {"op": "counter_stack_target", "stack": "$target.0"}
CURRENT_TARGET_COUNTER_CAPABILITIES = ("stack.counter.effect", "target.revalidate_resolution")


def stack_spell_target_predicate(schema) -> StackSpellTargetPredicate | None:
    if not isinstance(schema, Mapping):
        return None
    predicate = schema.get("predicate")
    if not isinstance(predicate, str) or predicate not in STACK_SPELL_TARGET_PREDICATES:
        return None
    spec = StackSpellTargetPredicate(predicate)
    if type(schema.get("count")) is not int or thaw_value(schema) != spec.target_schema():
        raise ValueError("A stack target subject requires its exact closed target schema")
    return spec


def contains_stack_spell_target_predicate(value) -> bool:
    if isinstance(value, Mapping):
        predicate = value.get("predicate")
        return (isinstance(predicate, str) and predicate in STACK_SPELL_TARGET_PREDICATES
                or any(contains_stack_spell_target_predicate(child) for child in value.values()))
    if isinstance(value, (list, tuple)):
        return any(contains_stack_spell_target_predicate(child) for child in value)
    return False

from __future__ import annotations

"""Descriptor-owned capability minima for paid-color self-entry counters."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..entry_counter_model import (
    DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID, PAID_COLOR_ENTRY_CAPABILITY, PAID_GREEN_PAIRS_ENTRY_CAPABILITY,
    DynamicEntryCounterCalculation, DynamicEntryCounterValueSource,
)
from ..spell_mana_counts import MANA_SPENT_COUNTS_CAPABILITY, SpellManaSpentCounts

PAID_DOUBLE_COLOR_CONDITION_FIELD = "paid_double_color_spent"
PAID_DOUBLE_COLOR_CONDITION_VERSION = 1
PAID_DOUBLE_COLOR_COLORS = ("W", "U", "B", "R", "G")


@dataclass(frozen=True, slots=True)
class DoubleColorSpentCondition:
    """Closed threshold check for 'if {M}{M} was spent to cast it' (CR 608.2b)."""

    color: str
    minimum: int = 2
    schema_version: int = PAID_DOUBLE_COLOR_CONDITION_VERSION

    def __post_init__(self) -> None:
        if type(self.color) is not str or self.color not in PAID_DOUBLE_COLOR_COLORS:
            raise ValueError("Double-color spent condition requires one of W, U, B, R, G")
        if type(self.minimum) is not int or self.minimum < 1:
            raise ValueError("Double-color spent minimum must be a positive integer")
        if type(self.schema_version) is not int or self.schema_version != PAID_DOUBLE_COLOR_CONDITION_VERSION:
            raise ValueError("Unsupported double-color spent condition version")

    def satisfied_by(self, counts: SpellManaSpentCounts | None, card: Any) -> bool:
        """True only when the original cast incarnation paid at least minimum of color.

        Copies, non-cast entries, and wrong incarnations return False.
        Excess mana of the color does not multiply the effect.
        """
        if not isinstance(counts, SpellManaSpentCounts):
            return False
        try:
            return counts.count_for(card, self.color) >= self.minimum
        except ValueError:
            return False

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "kind": PAID_DOUBLE_COLOR_CONDITION_FIELD,
            "color": self.color,
            "minimum": self.minimum,
        }

    @classmethod
    def from_dict(cls, value: Any) -> DoubleColorSpentCondition:
        if (
            not isinstance(value, Mapping)
            or set(value) != {"schema_version", "kind", "color", "minimum"}
            or value.get("kind") != PAID_DOUBLE_COLOR_CONDITION_FIELD
        ):
            raise ValueError("Double-color spent condition uses a closed schema")
        return cls(
            color=value["color"],
            minimum=value["minimum"],
            schema_version=value["schema_version"],
        )


def double_color_condition_from_program(program: Any) -> DoubleColorSpentCondition | None:
    """Validate and return a double-color-spent event_condition if present."""
    condition = getattr(program, "event_condition", None)
    if not isinstance(condition, Mapping) or condition.get("kind") != PAID_DOUBLE_COLOR_CONDITION_FIELD:
        return None
    return DoubleColorSpentCondition.from_dict(condition)


def paid_color_entry_runtime_dependencies(program):
    from ..semantic_runtime.self_entry_counters import DynamicSelfEntryCounterHandler
    handler=DynamicSelfEntryCounterHandler()
    required = set()
    for descriptor in program.handlers:
        if descriptor.get("handler_id") != DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID:
            continue
        node = handler.validate(descriptor)
        if node.amount_spec.mana_color is not None:
            required.update((PAID_COLOR_ENTRY_CAPABILITY, MANA_SPENT_COUNTS_CAPABILITY))
        if node.amount_spec.value_source is DynamicEntryCounterValueSource.MANA_SPENT_TOTAL:
            required.add(MANA_SPENT_COUNTS_CAPABILITY)
        if node.amount_spec.calculation is DynamicEntryCounterCalculation.PAID_GREEN_PAIRS:
            if node.counter_name != "+1/+1" or node.rule_id != "614.1c":
                raise ValueError("Paid green pairs place only +1/+1 entry counters")
            required.add(PAID_GREEN_PAIRS_ENTRY_CAPABILITY)
    declared = getattr(program, "capability_dependencies", ())
    if PAID_GREEN_PAIRS_ENTRY_CAPABILITY in declared and PAID_GREEN_PAIRS_ENTRY_CAPABILITY not in required:
        raise ValueError("Declared green pairs lost their exact self-entry amount")
    required.update(_paid_white_target_dependencies(program, declared))
    double_condition = double_color_condition_from_program(program)
    if double_condition is not None:
        required.update((PAID_COLOR_ENTRY_CAPABILITY, MANA_SPENT_COUNTS_CAPABILITY))
    return tuple(sorted(required))


def _paid_white_target_dependencies(program, declared):
    from collections.abc import Mapping

    from ..card_programs.admission import program_has_declared_complete_source_admission
    from ..source_entry_cast_information import (
        PAID_WHITE_ENTRY_TARGET_CAPABILITY, PAID_WHITE_ENTRY_TARGET_MECHANIC, uses_paid_white_entry_amount,
    )
    from .counter_target_set_shapes import quantified_counter_target_capabilities
    from .effect_shape_walkers import nested_effects

    mentions_amount = any(uses_paid_white_entry_amount(effect.get("amount"))
                          for effect in nested_effects(program.effects))
    if (not mentions_amount and PAID_WHITE_ENTRY_TARGET_MECHANIC not in program.coverage
            and PAID_WHITE_ENTRY_TARGET_CAPABILITY not in declared):
        return ()
    if (not mentions_amount or len(program.effects) != 1
            or not uses_paid_white_entry_amount(program.effects[0].get("amount"))
            or program.event != "permanent.enter.self" or program.active_zone != "battlefield"
            or program.event_condition is not None or not isinstance(program.target_schema, Mapping)
            or program.provenance.get("granted_only") or not program_has_declared_complete_source_admission(program)):
        raise ValueError("Paid white pairs require their complete original self-entry trigger")
    required = quantified_counter_target_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Paid white pairs lost their exact other controlled creature target set")
    return required

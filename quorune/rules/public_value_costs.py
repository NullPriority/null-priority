from __future__ import annotations

"""Descriptor-owned authority for current provider power in cost metrics."""

from collections.abc import Mapping

PUBLIC_SOURCE_POWER_COST_CAPABILITY = 'cost.modification.public_source_power'
EXPERIENCE_CAST_COST_CAPABILITY = "casting.cost.modifier.controller_experience"


def public_value_cost_dependencies(value):
    if isinstance(value, Mapping):
        own = set()
        if "spell_qualification" in value:
            from ..cast_cost_modifiers import PublicCastCostModifierV2Spec

            qualification = PublicCastCostModifierV2Spec.from_dict(value).qualification
            if qualification is None:
                raise ValueError("Missing permanent spell qualification")
            own.add(qualification.capability)
        if "minimum_spell_power" in value:
            from ..cast_cost_modifiers import MINIMUM_SPELL_POWER_COST_CAPABILITY, PublicCastCostModifierV2Spec

            PublicCastCostModifierV2Spec.from_dict(value)
            own.add(MINIMUM_SPELL_POWER_COST_CAPABILITY)
        if "requires_x_cost" in value:
            from ..cast_cost_modifiers import FIRST_X_SPELL_COST_CAPABILITY, PublicCastCostModifierV2Spec

            PublicCastCostModifierV2Spec.from_dict(value)
            own.add(FIRST_X_SPELL_COST_CAPABILITY)
        if value.get('handler_id') == 'modification.activation-cost.public-quantity.v3':
            from ..semantic_runtime.activation_costs import PublicQuantityActivationCostModifierHandler
            spec = PublicQuantityActivationCostModifierHandler().validate(value)
            own.add('activation.mana_cost.public_quantity')
            if spec.ability_scope == 'boast':
                own.add('activation.boast.fixed_restrictions')
        if value.get('kind') == 'source_power':
            from ..self_cast_reductions import CastReductionMetric
            CastReductionMetric.from_dict(value)
            own.add(PUBLIC_SOURCE_POWER_COST_CAPABILITY)
        if value.get("kind") == "controller_experience_count":
            from ..characteristic_fragments import DEFINING_EXPERIENCE_COUNT_CAPABILITY
            from ..self_cast_reductions import CastReductionMetric

            CastReductionMetric.from_dict(value)
            own.update((EXPERIENCE_CAST_COST_CAPABILITY, DEFINING_EXPERIENCE_COUNT_CAPABILITY))
        aggregate = value.get("aggregate")
        if (value.get("kind") == "public_characteristic_aggregate" and isinstance(aggregate, Mapping)
                and aggregate.get("schema_version") == 4):
            from ..self_cast_reductions import CastReductionMetric

            metric = CastReductionMetric.from_dict(value)
            own.update(metric.aggregate.capability_dependencies)
        return tuple(sorted(own | {cap for child in value.values() for cap in public_value_cost_dependencies(child)}))
    if isinstance(value, (list, tuple)):
        return tuple(sorted({cap for child in value for cap in public_value_cost_dependencies(child)}))
    return ()

from __future__ import annotations

"""One resolution grammar dispatcher for ordinary and named counter placements."""

from ..native_rules import native
from ..creature_subtypes import canonical_creature_subtype_surface
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from ..counter_placement_sets import SOURCE_AND_CONTROLLED_SUBTYPE_FIELD, controlled_counter_subtype_subjects
from ..counter_placement_sets import PAIRED_PLANESWALKER_LOYALTY_FIELD, controlled_counter_subjects
from .counter_doubling_templates import named_counter_doubling_effect_template
from .counter_placement_group_templates import fixed_counter_placement_group_effect_template
from .counter_placement_templates import (fixed_counter_placement_batch_effect_template,
    fixed_counter_placement_effect_template, fixed_counter_placement_set_effect_template,
    fixed_counter_placement_target_set_effect_template)


def source_and_controlled_subtype_counter_template(text, card_name):
    parsed = native.source_and_controlled_subtype_counter_parts(text.strip())
    if parsed is None:
        return None
    source, raw_subtype = parsed
    if (source_self_permanent_type(source) is None
            and (not card_name or not SourceReferenceSpec(card_name).matches(source))):
        return None
    subtype = canonical_creature_subtype_surface(raw_subtype)
    if subtype is None:
        return None
    effect = {
        "op": "place_counters_on_set", "source": "$source",
        "set": controlled_counter_subtype_subjects(subtype).to_dict(),
        "counter": "+1/+1", "amount": 1, SOURCE_AND_CONTROLLED_SUBTYPE_FIELD: 1,
    }
    return "fixed-source-and-controlled-subtype-counter-placement-v1", (effect,), None, ("cr-122-counters",)


def chosen_counter_placement_activation_result(ability, text):
    body = " ".join(text.split()).casefold()
    if body != ("choose a counter on target permanent or player. "
                "give that permanent or player another counter of that kind."):
        return None
    from ..rules.chosen_counter_placement import (
        chosen_counter_placement_effect, chosen_counter_placement_price_is_closed, chosen_counter_placement_target_schema,
    )

    if not chosen_counter_placement_price_is_closed(ability):
        return None
    return ("chosen-counter-placement-v1", (chosen_counter_placement_effect(),),
            chosen_counter_placement_target_schema(), ("cr-122-counters", "cr-115-targets"))


def _announced_three_counter_distribution_template(text, *, source_is_permanent):
    if source_is_permanent is not True:
        return None
    if " ".join(text.casefold().split()) != (
        "distribute three +1/+1 counters among one, two, or three target creatures you control."
    ):
        return None
    from ..announced_counter_allocation import (
        ANNOUNCED_COUNTER_MECHANIC, announced_counter_effect, announced_counter_target_schema,
    )
    from ..rules.counter_target_set_shapes import QUANTIFIED_COUNTER_MECHANIC

    return (
        "announced-three-counter-targets-v1",
        (announced_counter_effect(),),
        announced_counter_target_schema(),
        ("cr-122-counters", "cr-115-targets", QUANTIFIED_COUNTER_MECHANIC, ANNOUNCED_COUNTER_MECHANIC),
    )


def counter_resolution_effect_template(text, *, card_name, source_is_permanent, source_attachment_relation):
    announced = _announced_three_counter_distribution_template(text, source_is_permanent=source_is_permanent)
    if announced is not None:
        return announced
    paired_spec = None
    if source_is_permanent:
        folded = " ".join(text.casefold().split())
        spec_fn = getattr(native, "paired_planeswalker_loyalty_spec", None)
        if spec_fn is not None:
            paired_spec = spec_fn(folded)
        else:
            ver = native.paired_planeswalker_loyalty_version(folded)
            paired_spec = (ver, 1) if ver is not None else None
    if paired_spec is not None:
        paired, amount = paired_spec
        effect = {"op": "place_counters_on_set", "source": "$source",
                  "set": controlled_counter_subjects("creature").to_dict(),
                  "counter": "+1/+1", "amount": amount, PAIRED_PLANESWALKER_LOYALTY_FIELD: paired}
        return f"fixed-paired-creature-planeswalker-counter-placement-v{paired}", (effect,), None, ("cr-122-counters",)

    from .all_kind_counter_doubling import all_kind_counter_doubling_template
    all_kinds=all_kind_counter_doubling_template(text)
    if all_kinds is not None:return all_kinds
    fixed_counter_placement_target_set = (
        fixed_counter_placement_target_set_effect_template(text)
    )
    if fixed_counter_placement_target_set is not None:
        return fixed_counter_placement_target_set.compiled()
    fixed_counter_placement_set = fixed_counter_placement_set_effect_template(
        text
    )
    if fixed_counter_placement_set is not None:
        return fixed_counter_placement_set.compiled()
    doubling = named_counter_doubling_effect_template(text, card_name=card_name,
        source_attachment_relation=source_attachment_relation)
    if doubling is not None:
        return doubling
    fixed_counter_placement_group = (
        fixed_counter_placement_group_effect_template(
            text,
            card_name=card_name,
            source_is_permanent=source_is_permanent,
        )
    )
    if fixed_counter_placement_group is not None:
        return fixed_counter_placement_group.compiled()
    fixed_counter_placement_batch = fixed_counter_placement_batch_effect_template(
        text,
        card_name=card_name,
        source_attachment_relation=source_attachment_relation,
    )
    if fixed_counter_placement_batch is not None:
        return fixed_counter_placement_batch.compiled()
    fixed_counter_placement = fixed_counter_placement_effect_template(
        text,
        card_name=card_name,
        source_attachment_relation=source_attachment_relation,
    )
    if fixed_counter_placement is not None:
        return fixed_counter_placement.compiled()
    return None

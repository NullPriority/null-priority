from __future__ import annotations

"""One resolution grammar dispatcher for ordinary and named counter placements."""

from . import regex_working_set as re
from ..creature_subtypes import canonical_creature_subtype_surface
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from ..counter_placement_sets import SOURCE_AND_CONTROLLED_SUBTYPE_FIELD, controlled_counter_subtype_subjects
from ..counter_placement_sets import (
    PAIRED_PLANESWALKER_EXCLUDE_SOURCE,
    PAIRED_PLANESWALKER_INCLUDE_SOURCE,
    PAIRED_PLANESWALKER_LOYALTY_FIELD,
    controlled_counter_subjects,
)
from .counter_doubling_templates import named_counter_doubling_effect_template
from .counter_placement_group_templates import fixed_counter_placement_group_effect_template
from .counter_placement_templates import (fixed_counter_placement_batch_effect_template,
    fixed_counter_placement_effect_template, fixed_counter_placement_set_effect_template,
    fixed_counter_placement_target_set_effect_template)


_PAIRED_PLANESWALKER_LOYALTY = re.compile(
    r"Put (?:a|one) \+1/\+1 counter on each creature you control"
    r" and (?:a|one) loyalty counter on each (?P<other>other )?planeswalker you control\.?",
    re.IGNORECASE,
)


_SOURCE_AND_CONTROLLED_SUBTYPE = re.compile(
    r"Put a \+1/\+1 counter on (?P<source>.+?) and a \+1/\+1 counter on each "
    r"(?P<subtype>.+?) you control\.", re.IGNORECASE,
)


def source_and_controlled_subtype_counter_template(text, card_name):
    match = _SOURCE_AND_CONTROLLED_SUBTYPE.fullmatch(text.strip())
    if match is None:
        return None
    source = match["source"]
    if (source_self_permanent_type(source) is None
            and (not card_name or not SourceReferenceSpec(card_name).matches(source))):
        return None
    subtype = canonical_creature_subtype_surface(match["subtype"])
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


def counter_resolution_effect_template(text, *, card_name, source_is_permanent, source_attachment_relation):
    if source_is_permanent and (paired := _PAIRED_PLANESWALKER_LOYALTY.fullmatch(" ".join(text.split()))):
        version = PAIRED_PLANESWALKER_EXCLUDE_SOURCE if paired["other"] else PAIRED_PLANESWALKER_INCLUDE_SOURCE
        effect = {"op": "place_counters_on_set", "source": "$source",
                  "set": controlled_counter_subjects("creature").to_dict(),
                  "counter": "+1/+1", "amount": 1, PAIRED_PLANESWALKER_LOYALTY_FIELD: version}
        return f"fixed-paired-creature-planeswalker-counter-placement-v{version}", (effect,), None, ("cr-122-counters",)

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

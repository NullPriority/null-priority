"""Compile bounded controlled-entry event subjects with their linked result."""

from . import regex_working_set as re
from ..creature_subtypes import canonical_creature_subtype, canonical_creature_subtype_surface
from ..rules.qualified_entry_effects import (
    ENTRY_COUNTER_HASTE_TEMPLATE, ENTRY_COUNTER_HASTE_VARIANT, entry_counter_haste_capabilities,
    entry_counter_haste_effects, other_controlled_nontoken_entry_condition,
    ENTRY_FLYING_HASTE_VARIANT, ENTRY_SUBTYPE_DAMAGE_VARIANT, controlled_flying_entry_condition,
    ENTRY_SUBTYPE_DAMAGE_TEMPLATE, SOURCE_OR_SUBTYPE_DAMAGE_CAPABILITY, SOURCE_OR_SUBTYPE_DAMAGE_TEMPLATE,
    source_or_controlled_subtype_entry_condition,
    controlled_subtype_entry_condition, entry_subtype_damage_capabilities, entry_subtype_damage_effect,
    ZOMBIE_ENTRY_SHRINK_VARIANT, ZOMBIE_ENTRY_SHRINK_TEMPLATE,
    zombie_entry_shrink_condition, zombie_entry_shrink_effect, zombie_entry_shrink_node_dependencies,
    entry_subtype_damage_target_schema,
    flying_entry_haste_effect, flying_entry_haste_node_capabilities,
)

_ENTRY_FLYING = re.compile(
    r"Whenever a creature you control with flying enters, (?P<body>it gains haste until end of turn\.)", re.I,
)
_ENTRANT_ENDURE = re.compile(
    r"Whenever another nontoken creature you control enters, "
    r"(?P<body>it endures X, where X is the number of counters on this creature\.)",
    re.I,
)
_ENTRY_COUNTER_HASTE = re.compile(
    r"Whenever another nontoken creature you control enters, "
    r"(?P<body>put a \+1/\+1 counter on it\. It gains haste until end of turn\.)",
    re.I,
)
_ENTRY_SUBTYPE = re.compile(
    r"Whenever (?:an?|(?P<source>this creature or another)) (?P<subtype>.+?) you control enters, (?P<body>.+)",
    re.I,
)
_ENTRY_DAMAGE = re.compile(r"It deals X damage to any target, where X is the number of (?P<subtypes>.+?) you control\.", re.I)


def _named_legendary_occurrence_copy(body, *, card_name):
    from ..rules.source_references import SourceReferenceSpec
    from ..token_copy_recipes import NAMED_LEGENDARY_COPY_VERSION, TokenCopyExceptionSpec

    match = re.fullmatch(
        r"You may have (?P<receiver>.+?) become a copy of it until end of turn, "
        r"except its name is (?P<name>.+?) and it['’]s legendary in addition to its other types\.",
        body, re.I,
    )
    if (match is None or not card_name or match["name"] != card_name
            or not SourceReferenceSpec(card_name).matches(match["receiver"])):
        return None
    return TokenCopyExceptionSpec(
        schema_version=NAMED_LEGENDARY_COPY_VERSION, name=card_name, add_supertypes=("legendary",),
    )


def qualified_entry_result_binding(text, *, spec, card_name=None):
    from ..native_rules import native
    from ..rules.entrant_endure import DEPENDENCIES, TEMPLATE, VARIANT

    if body := native.native_source_or_zombie_entry_shrink_body(text):
        return spec(
            "permanent.enter", ZOMBIE_ENTRY_SHRINK_VARIANT, body, ZOMBIE_ENTRY_SHRINK_TEMPLATE,
            "trigger-event-normalized-zone-change", condition=zombie_entry_shrink_condition(),
            capabilities=zombie_entry_shrink_node_dependencies(),
        )
    if match := _ENTRANT_ENDURE.fullmatch(text):
        return spec(
            "creature.enter", VARIANT, match["body"], TEMPLATE, "trigger-event-normalized-zone-change",
            condition=other_controlled_nontoken_entry_condition(), capabilities=DEPENDENCIES,
        )
    if match := _ENTRY_COUNTER_HASTE.fullmatch(text):
        return spec(
            "creature.enter", ENTRY_COUNTER_HASTE_VARIANT, match["body"], ENTRY_COUNTER_HASTE_TEMPLATE,
            "trigger-event-normalized-zone-change", condition=other_controlled_nontoken_entry_condition(),
            capabilities=entry_counter_haste_capabilities(entry_counter_haste_effects(), None),
        )
    if match := _ENTRY_FLYING.fullmatch(text):
        return spec(
            "creature.enter", ENTRY_FLYING_HASTE_VARIANT, match["body"], "controlled-flying-entry-haste-v1",
            "trigger-event-normalized-zone-change", condition=controlled_flying_entry_condition(),
            capabilities=flying_entry_haste_node_capabilities(effects=(flying_entry_haste_effect(),), target_schema=None),
        )
    if match := _ENTRY_SUBTYPE.fullmatch(text):
        subtype = canonical_creature_subtype(match["subtype"])
        if subtype == "dragon" and match["source"] is None and _named_legendary_occurrence_copy(
            match["body"], card_name=card_name,
        ) is not None:
            from ..rules.temporary_occurrence_copy import (
                NAMED_LEGENDARY_OCCURRENCE_COPY_TEMPLATE, NAMED_LEGENDARY_OCCURRENCE_COPY_VARIANT,
            )

            return spec(
                "permanent.enter", NAMED_LEGENDARY_OCCURRENCE_COPY_VARIANT, match["body"],
                NAMED_LEGENDARY_OCCURRENCE_COPY_TEMPLATE, "trigger-event-normalized-zone-change",
                condition=controlled_subtype_entry_condition(subtype),
            )
        damage = _ENTRY_DAMAGE.fullmatch(match["body"])
        if subtype is not None and damage is not None and canonical_creature_subtype_surface(damage["subtypes"]) == subtype:
            includes_source = match["source"] is not None
            capabilities = entry_subtype_damage_capabilities(
                entry_subtype_damage_effect(subtype), entry_subtype_damage_target_schema(),
            )
            return spec(
                "permanent.enter", ENTRY_SUBTYPE_DAMAGE_VARIANT,
                match["body"], SOURCE_OR_SUBTYPE_DAMAGE_TEMPLATE if includes_source else ENTRY_SUBTYPE_DAMAGE_TEMPLATE,
                "trigger-event-normalized-zone-change",
                condition=(source_or_controlled_subtype_entry_condition(subtype) if includes_source
                           else controlled_subtype_entry_condition(subtype)),
                capabilities=(*capabilities, SOURCE_OR_SUBTYPE_DAMAGE_CAPABILITY) if includes_source else capabilities,
            )
    return None


def qualified_entry_result(binding, body, *, card_name=None):
    if body != binding.body:
        return None
    if (binding.variant == ZOMBIE_ENTRY_SHRINK_VARIANT and binding.event.value == "permanent.enter"
            and binding.active_zone == "battlefield" and binding.event_condition == zombie_entry_shrink_condition()):
        return (ZOMBIE_ENTRY_SHRINK_TEMPLATE, (zombie_entry_shrink_effect(),), None,
                ("cr-611-continuous-effects",)), False
    from ..rules.endure_model import ENDURE_MECHANIC
    from ..rules.entrant_endure import TEMPLATE, VARIANT, entrant_endure_instruction

    if (binding.variant == VARIANT and binding.event.value == "creature.enter"
            and binding.active_zone == "battlefield"
            and binding.event_condition == other_controlled_nontoken_entry_condition()):
        return (TEMPLATE, (entrant_endure_instruction(),), None, (ENDURE_MECHANIC,)), False

    from ..rules.temporary_occurrence_copy import (
        NAMED_LEGENDARY_OCCURRENCE_COPY_TEMPLATE, NAMED_LEGENDARY_OCCURRENCE_COPY_VARIANT,
        TEMPORARY_OCCURRENCE_COPY_MECHANIC, temporary_occurrence_copy_effect,
    )

    if binding.variant == NAMED_LEGENDARY_OCCURRENCE_COPY_VARIANT:
        exception = _named_legendary_occurrence_copy(body, card_name=card_name)
        if exception is not None:
            effect = temporary_occurrence_copy_effect(exception=exception)
            return (NAMED_LEGENDARY_OCCURRENCE_COPY_TEMPLATE, (effect,), None, (TEMPORARY_OCCURRENCE_COPY_MECHANIC,)), True
        return None
    if binding.variant == ENTRY_COUNTER_HASTE_VARIANT:
        return (
            ENTRY_COUNTER_HASTE_TEMPLATE, entry_counter_haste_effects(), None,
            ("cr-122-counters", "fixed-entry-event-object-counter", "cr-611-continuous-effects", "haste"),
        ), False
    if binding.variant == ENTRY_FLYING_HASTE_VARIANT and re.fullmatch(r"it gains haste until end of turn\.", body, re.I):
        return (
            "controlled-flying-entry-haste-v1", (flying_entry_haste_effect(),), None,
            ("cr-611-continuous-effects", "haste"),
        ), False
    if binding.variant != ENTRY_SUBTYPE_DAMAGE_VARIANT:
        return None
    match = _ENTRY_DAMAGE.fullmatch(body)
    if match is None:
        return None
    subtype = canonical_creature_subtype_surface(match["subtypes"])
    if subtype is None:
        return None
    includes_source = binding.template_id == SOURCE_OR_SUBTYPE_DAMAGE_TEMPLATE
    condition = (
        source_or_controlled_subtype_entry_condition(subtype) if includes_source
        else controlled_subtype_entry_condition(subtype)
    )
    if binding.event_condition != condition:
        return None
    effect = entry_subtype_damage_effect(subtype)
    targets = entry_subtype_damage_target_schema()
    if not entry_subtype_damage_capabilities(effect, targets):
        return None
    from .public_query_effect_amounts import PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC
    return (SOURCE_OR_SUBTYPE_DAMAGE_TEMPLATE if includes_source else ENTRY_SUBTYPE_DAMAGE_TEMPLATE, (effect,), targets,
            ("cr-120-damage", "cr-115-targets", PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC)), False

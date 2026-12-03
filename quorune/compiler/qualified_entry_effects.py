"""Compile bounded controlled-entry event subjects with their linked result."""

from . import regex_working_set as re
from ..creature_subtypes import canonical_creature_subtype, canonical_creature_subtype_surface
from ..object_predicate import ObjectQuerySpec
from ..rules.qualified_entry_effects import (
    ENTRY_COUNTER_HASTE_TEMPLATE, ENTRY_COUNTER_HASTE_VARIANT, entry_counter_haste_capabilities,
    entry_counter_haste_effects, other_controlled_nontoken_entry_condition,
    ENTRY_FLYING_HASTE_VARIANT, ENTRY_SUBTYPE_DAMAGE_VARIANT, controlled_flying_entry_condition,
    ENTRY_SUBTYPE_DAMAGE_TEMPLATE, SOURCE_OR_SUBTYPE_DAMAGE_CAPABILITY, SOURCE_OR_SUBTYPE_DAMAGE_TEMPLATE,
    source_or_controlled_subtype_entry_condition,
    controlled_subtype_entry_condition, entry_subtype_damage_capabilities, entry_subtype_damage_effect,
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
    from ..rules.entrant_endure import DEPENDENCIES, TEMPLATE, VARIANT

    if " or another " in text.casefold():
        from .qualified_zone_event_bindings import qualified_public_zone_event_binding_spec

        binding = qualified_public_zone_event_binding_spec(text, card_name=card_name)
        if (binding is not None and binding.event == "permanent.enter"
                and _source_or_subtype_entry_shrink(binding.body, binding.condition) is not None):
            return binding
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


_OTHER_SUBTYPE_SHRINK = re.compile(
    r"(?:Until end of turn, (?P<prefix>all non-.+?)|(?P<suffix>all non-.+?) until end of turn)\.",
    re.I,
)
_NONMATCHING_CREATURE_STATS = re.compile(
    r"all non-(?P<subtype>[A-Za-z][A-Za-z'’ -]*?) creatures get "
    r"(?P<power>[-−][1-9][0-9]?)/(?P<toughness>[-−][1-9][0-9]?)",
    re.I,
)


def _source_or_subtype_entry_shrink(body, event_condition):
    duration = _OTHER_SUBTYPE_SHRINK.fullmatch(" ".join(body.split()))
    if duration is None:
        return None
    stats = _NONMATCHING_CREATURE_STATS.fullmatch(duration["prefix"] or duration["suffix"])
    if stats is None:
        return None
    subtype = canonical_creature_subtype(stats["subtype"])
    if subtype is None or event_condition != {"any": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"all": [
            {"field": "subtypes", "op": "contains_any", "value": [subtype]},
            {"field": "card", "op": "ne", "value": "$source.ref"},
        ]},
    ]}:
        return None
    query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), excluded_subtypes=(subtype,))
    effect = {
        "op": "modify_all_matching_permanents_until_end_of_turn",
        "predicate": query.to_dict(),
        "power": -int(stats["power"][1:]),
        "toughness": -int(stats["toughness"][1:]),
    }
    return ("source-or-subtype-entry-nonmatching-stats-v1", (effect,), None, ("cr-611-continuous-effects",)), True


def qualified_entry_result(binding, body, *, card_name=None):
    if body != binding.body:
        return None
    from .qualified_zone_event_bindings import QUALIFIED_ZONE_VARIANT

    if binding.variant == QUALIFIED_ZONE_VARIANT and binding.event.value == "permanent.enter":
        if shrink := _source_or_subtype_entry_shrink(body, binding.event_condition):
            return shrink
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

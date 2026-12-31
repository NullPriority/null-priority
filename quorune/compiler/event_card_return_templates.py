from __future__ import annotations

"""Public event-addressed card movement through the existing zone mutation owners."""

from . import regex_working_set as re

from ..event_card_return import (EVENT_CARD_RETURN_MECHANIC, event_card_return_effect,
    EVENT_BATTLEFIELD_RETURN_MECHANIC, event_battlefield_return_effect,
    EVENT_LIBRARY_MOVE_CAPABILITY, GRAVEYARD_SOURCE_ARRIVAL_CAPABILITY, GRAVEYARD_SOURCE_ARRIVAL_EVENT,
    GRAVEYARD_SOURCE_SHUFFLE_TEMPLATE, GRAVEYARD_SOURCE_OWNER_SHUFFLE_TEMPLATE,
    GRAVEYARD_SOURCE_OWNER_SHUFFLE_VARIANT, GRAVEYARD_SOURCE_LIBRARY_OWNER_SHUFFLE_TEMPLATE,
    graveyard_source_arrival_condition,
    CONTROLLED_CREATURE_DEATH_LIBRARY_TEMPLATE, CONTROLLED_CREATURE_DEATH_LIBRARY_VARIANT,
    controlled_creature_death_library_condition,
    event_library_departure_condition, event_library_move_effect,
    EVENT_HAND_RETURN_CAPABILITY, EVENT_HAND_RETURN_MECHANIC, event_hand_return_effect,
    OTHER_LEGENDARY_HAND_RETURN_VARIANT, OTHER_LEGENDARY_HAND_RETURN_CAPABILITY,
    other_legendary_graveyard_departure_condition)
from ..public_zone_moves import FIXED_OWNER_ZONE_MOVE_MECHANIC
from ..rules.source_references import SourceReferenceSpec


_DEPARTURE_LIBRARY_TRIGGER = re.compile(
    r"(?:When|Whenever) (?P<source>.+?) (?P<departure>"
    r"dies(?: or is put into exile from the battlefield)?|is put into (?:a|your) graveyard from the battlefield), "
    r"(?P<body>.+)", re.I,
)
_LIBRARY_ORDINALS = {"second": 2, "third": 3, "fourth": 4, "fifth": 5}
_ARRIVAL_LIBRARY_TRIGGER = re.compile(
    r"When (?P<source>.+?) is put into a graveyard from anywhere, "
    r"(?P<body>shuffle it into its owner['’]s library\.|its owner shuffles their graveyard into their library\.)", re.I,
)


def _departure_library_instruction(body, *, card_name, scope):
    if scope == "graveyard" and body.casefold() == "its owner shuffles it into their library.":
        return event_library_move_effect(position="top", shuffle=True), False, None
    match = re.fullmatch(r"(?P<optional>you may )?(?P<move>.+?)(?:, then scry (?P<scry>[1-9][0-9]*))?\.", body, re.I)
    if match is None or match["optional"] and match["scry"]:
        return None
    subject = r"(?P<subject>it|him|her|this card|" + SourceReferenceSpec(card_name).regex_pattern + r")"
    owner_reference = r"(?P<possessive>its|his|her) owner['’]s"
    whose = owner_reference + "|your" if scope == "own_graveyard" else owner_reference

    def matches_source_owner(movement):
        if movement is None:
            return False
        possessive = movement["possessive"]
        expected = {"him": "his", "her": "her"}.get(movement["subject"].casefold(), "its")
        return possessive is None or possessive.casefold() == expected

    shuffle = re.fullmatch(rf"shuffle {subject} into (?:{whose}) library", match["move"], re.I)
    if matches_source_owner(shuffle):
        return event_library_move_effect(position="top", shuffle=True), bool(match["optional"]), match["scry"]
    put = re.fullmatch(
        rf"put {subject} (?P<edge>on (?:the )?top of|on (?:the )?bottom of|into) (?:{whose}) library"
        r"(?: (?P<ordinal>second|third|fourth|fifth) from the top)?",
        match["move"], re.I,
    )
    if not matches_source_owner(put):
        return None
    edge = put["edge"].casefold()
    if edge == "into":
        if not put["ordinal"]:
            return None
        position = _LIBRARY_ORDINALS[put["ordinal"].casefold()]
    else:
        if put["ordinal"]:
            return None
        position = "top" if "top" in edge else "bottom"
    return event_library_move_effect(position=position, shuffle=False), bool(match["optional"]), match["scry"]


def source_departure_hand_return_binding(material_line: str, *, card_name: str | None):
    from .fixed_public_event_trigger_bindings import _source_subject, _spec

    legendary = re.fullmatch(
        r"Whenever a legendary permanent other than (?P<source>.+?) is put into a graveyard from the battlefield, "
        r"(?P<body>return that card to its owner['’]s hand[.]?)",
        material_line, re.IGNORECASE,
    )
    if legendary is not None and card_name and SourceReferenceSpec(card_name).matches(legendary["source"]):
        return _spec("permanent.leave", OTHER_LEGENDARY_HAND_RETURN_VARIANT, legendary["body"],
                     "fixed-other-legendary-departure-hand-return-v1", "trigger-event-normalized-zone-change",
                     condition=other_legendary_graveyard_departure_condition(),
                     capabilities=(EVENT_HAND_RETURN_CAPABILITY, OTHER_LEGENDARY_HAND_RETURN_CAPABILITY))

    match = _DEPARTURE_LIBRARY_TRIGGER.fullmatch(material_line)
    if (match is None or not card_name or "exile" not in match["departure"].casefold()
            or not _source_subject(match["source"], card_name=card_name)
            or re.fullmatch(r"return it to its owner['’]s hand[.]?", match["body"], re.I) is None):
        return None
    return _spec("permanent.leave", "source_departure_hand_return", match["body"],
        "fixed-counter-source-departure-hand-return-v1", "trigger-event-normalized-zone-change",
        condition=event_library_departure_condition("graveyard_or_exile"),
        capabilities=(EVENT_HAND_RETURN_CAPABILITY,))


def source_departure_library_binding(material_line: str, *, card_name: str | None):
    from .fixed_public_event_trigger_bindings import _source_subject, _spec

    controlled_death = re.fullmatch(
        r"Whenever a creature you control dies, (?P<body>put it on the bottom of its owner['’]s library[.]?)",
        material_line, re.I,
    )
    if controlled_death is not None:
        return _spec(
            "creature.dies", CONTROLLED_CREATURE_DEATH_LIBRARY_VARIANT, controlled_death["body"],
            CONTROLLED_CREATURE_DEATH_LIBRARY_TEMPLATE, "trigger-event-normalized-zone-change",
            condition=controlled_creature_death_library_condition(),
            capabilities=(EVENT_LIBRARY_MOVE_CAPABILITY,),
        )
    from ..native_rules import native

    if native.native_owner_library_graveyard_shuffle_text(material_line):
        from ..graveyard_recycling_model import ARRIVAL_OWNER_GRAVEYARD_RECYCLING_CAPABILITY

        return _spec(
            GRAVEYARD_SOURCE_ARRIVAL_EVENT, GRAVEYARD_SOURCE_OWNER_SHUFFLE_VARIANT,
            "shuffle your graveyard into your library.",
            GRAVEYARD_SOURCE_LIBRARY_OWNER_SHUFFLE_TEMPLATE, "trigger-event-normalized-zone-change",
            condition=graveyard_source_arrival_condition(from_library=True), active_zone="graveyard",
            capabilities=(GRAVEYARD_SOURCE_ARRIVAL_CAPABILITY, ARRIVAL_OWNER_GRAVEYARD_RECYCLING_CAPABILITY),
        )
    arrival = _ARRIVAL_LIBRARY_TRIGGER.fullmatch(material_line)
    if arrival is not None and card_name and _source_subject(arrival["source"], card_name=card_name):
        if arrival["body"].casefold() == "its owner shuffles their graveyard into their library.":
            from ..graveyard_recycling_model import ARRIVAL_OWNER_GRAVEYARD_RECYCLING_CAPABILITY

            return _spec(
                GRAVEYARD_SOURCE_ARRIVAL_EVENT, GRAVEYARD_SOURCE_OWNER_SHUFFLE_VARIANT, arrival["body"],
                GRAVEYARD_SOURCE_OWNER_SHUFFLE_TEMPLATE, "trigger-event-normalized-zone-change",
                condition=graveyard_source_arrival_condition(), active_zone="graveyard",
                capabilities=(GRAVEYARD_SOURCE_ARRIVAL_CAPABILITY, ARRIVAL_OWNER_GRAVEYARD_RECYCLING_CAPABILITY),
            )
        return _spec(
            GRAVEYARD_SOURCE_ARRIVAL_EVENT, "source_graveyard_arrival_shuffle", arrival["body"],
            GRAVEYARD_SOURCE_SHUFFLE_TEMPLATE, "trigger-event-normalized-zone-change",
            condition=graveyard_source_arrival_condition(), active_zone="graveyard",
            capabilities=(EVENT_LIBRARY_MOVE_CAPABILITY, GRAVEYARD_SOURCE_ARRIVAL_CAPABILITY),
        )
    match = _DEPARTURE_LIBRARY_TRIGGER.fullmatch(material_line)
    if match is None or not card_name:
        return None
    source = match["source"]
    if source.casefold() != "this artifact" and not _source_subject(source, card_name=card_name):
        return None
    departure = match["departure"].casefold()
    if "your graveyard" in departure:
        scope = "own_graveyard"
    else:
        scope = "graveyard_or_exile" if "exile" in departure else "graveyard"
    if _departure_library_instruction(match["body"], card_name=card_name, scope=scope) is None:
        return None
    return _spec("permanent.leave", "source_library_departure", match["body"],
        "fixed-counter-public-zone-trigger-v1", "trigger-event-normalized-zone-change",
        condition=event_library_departure_condition(scope), capabilities=(EVENT_LIBRARY_MOVE_CAPABILITY,))


def event_library_move_template(binding, body, *, card_name, effect_template):
    if binding.variant != "source_library_departure" or body != binding.body:
        return None
    scope = "own_graveyard" if binding.event_condition == event_library_departure_condition("own_graveyard") else "graveyard"
    result = _departure_library_instruction(body, card_name=card_name, scope=scope)
    if result is None:
        return None
    effect, optional, scry = result
    mechanics = (FIXED_OWNER_ZONE_MOVE_MECHANIC,)
    template = "fixed-event-library-move-v1"
    if optional:
        from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate

        return FixedOptionalEffectTemplate(template, (effect,), None, (FIXED_OPTIONAL_EFFECT_MECHANIC, *mechanics)).compiled()
    if scry:
        from .closed_effect_programs import CLOSED_EFFECT_PROGRAM_MECHANIC

        child, instructions, targets, child_mechanics = effect_template(f"Scry {scry}.", card_name=card_name)
        if child is None or targets is not None or len(instructions) != 1 or instructions[0].get("op") != "scry":
            return None
        return (template, (effect, *instructions), None,
                (CLOSED_EFFECT_PROGRAM_MECHANIC, *mechanics, *child_mechanics))
    return template, (effect,), None, mechanics


def _source_death_land_exile_result(body):
    from .target_land_type_templates import fixed_target_land_type_template
    from ..event_card_return import DEATH_LAND_EXILE_MECHANIC, death_source_exile_effect

    first, separator, second = body.strip().partition(". ")
    if not separator or re.fullmatch(r"Exile this card[.]?", second, re.I) is None:
        return None
    compiled = fixed_target_land_type_template(first + ".")
    if compiled is None:
        return None
    _name, effects, schema, mechanics = compiled
    characteristics = effects[0]["characteristics"]
    if (characteristics["duration"] != "zone_object" or characteristics["retain_other_land_types"]
            or characteristics["controller_relation"] != "any"):
        return None
    return ("fixed-death-land-type-and-exile-v1", (*effects, death_source_exile_effect()),
            schema, (*mechanics, DEATH_LAND_EXILE_MECHANIC))


def _source_death_exile_then_owned_return(body):
    from ..event_card_return import DEATH_SOURCE_RETURN_TARGET_FIELD, death_source_exile_effect
    from .return_to_hand_templates import targeted_own_graveyard_return_to_hand_effect_template
    from .reanimation_templates import fixed_target_reanimation_effect_template

    from ..native_rules import native
    if native.death_exile_arrival_batch(" ".join(body.casefold().split())):
        from ..rules.graveyard_arrival_batch import owned_permanent_arrivals
        from .public_zone_move_templates import PublicZoneMoveSetTemplate

        batch = PublicZoneMoveSetTemplate(owned_permanent_arrivals())
        return ("fixed-death-source-exile-then-arrivals-v1",
                (death_source_exile_effect(), *batch.effects), None, (*batch.mechanics, "exile"))

    battlefield = re.fullmatch(
        r"Exile it and (return target creature card from your graveyard to the battlefield\.)", body.strip(), re.I,
    )
    if battlefield is not None:
        result = fixed_target_reanimation_effect_template(battlefield[1])
        if result is not None:
            template, effects, schema, mechanics = result.compiled()
            effect, = effects
            guarded = {**effect, DEATH_SOURCE_RETURN_TARGET_FIELD: 1}
            return (f"death-exile-then-{template}", (death_source_exile_effect(), guarded), schema, (*mechanics, "exile"))

    match = re.fullmatch(
        r"Exile it, then (return another target creature card from your graveyard to your hand\.)", body.strip(), re.I,
    )
    if match is None:
        return None
    result = targeted_own_graveyard_return_to_hand_effect_template(match[1])
    if result is None:
        return None
    return ("fixed-death-source-exile-then-owned-return-v1", (death_source_exile_effect(), *result.effects),
            result.target_schema, (*result.mechanics, "exile"))


def source_death_land_exile_binding(material_line, *, card_name=None):
    from .fixed_public_event_trigger_bindings import _source_subject, _spec
    from ..event_card_return import death_land_exile_condition

    match = re.fullmatch(r"(?:When|Whenever) (?P<source>.+?) dies, (?P<body>.+)", material_line, re.I)
    if match is None or not _source_subject(match["source"], card_name=card_name):
        return None
    from ..native_rules import native
    if native.GraveyardReturnChoiceCompiler.is_optional_death_exile_owned_return_text(" ".join(match["body"].split())):
        return _spec("creature.dies", "source_death_optional_exile_owned_return", match["body"],
                     "fixed-counter-source-death-optional-exile-owned-return-v1",
                     "trigger-event-normalized-zone-change", condition=death_land_exile_condition())
    if _source_death_exile_then_owned_return(match["body"]) is not None:
        return _spec("creature.dies", "source_death_exile_then_owned_return", match["body"],
                     "fixed-counter-source-death-exile-then-owned-return-v1", "trigger-event-normalized-zone-change",
                     condition=death_land_exile_condition())
    if re.fullmatch(r"exile (?:it|this card)\.", match["body"].strip(), re.I):
        return _spec("creature.dies", "source_death_exile", match["body"],
                     "fixed-counter-source-death-exile-v1", "trigger-event-normalized-zone-change",
                     condition=death_land_exile_condition(),
                     capabilities=("card.exile.public_graveyard", "trigger.event.normalized_zone_change", "trigger.placement.apnap"))
    if _source_death_land_exile_result(match["body"]) is None:
        return None
    return _spec("creature.dies", "source_death_land_exile", match["body"],
                 "fixed-counter-source-death-land-exile-v1", "trigger-event-normalized-zone-change",
                 condition=death_land_exile_condition())


def self_death_return_binding(material_line: str, *, card_name: str | None = None):
    from .fixed_public_event_trigger_bindings import _spec
    match = re.fullmatch(r'(?:When|Whenever) (?P<source>this creature|.+?) dies, (?P<body>.+)', material_line, re.I)
    if match is None or not (match['source'].casefold() == 'this creature' or card_name and SourceReferenceSpec(card_name).matches(match['source'])):
        return None
    from ..rules.entry_and_death_characteristics import DEATH_ENCHANTMENT_RETURN_VARIANT
    from ..rules.death_battlefield_return import (
        COUNTERLESS_DEATH_RETURN_CAPABILITY, COUNTERLESS_DEATH_RETURN_VARIANT, counterless_death_return_condition,
    )

    if re.fullmatch(
        r"if it had no counters on it, return it to the battlefield tapped under its owner['’]s control "
        r"with two stun counters on it[.]",
        match["body"], re.I,
    ):
        return _spec(
            "creature.dies.self", COUNTERLESS_DEATH_RETURN_VARIANT, match["body"],
            "fixed-counter-source-counterless-death-stun-return-v1", "trigger-event-normalized-zone-change",
            condition=counterless_death_return_condition(), capabilities=(COUNTERLESS_DEATH_RETURN_CAPABILITY,),
        )
    if re.fullmatch(
        r"if it was a creature, return it to the battlefield under its owner['’]s control\. it['’]s an enchantment\.",
        match["body"], re.I,
    ):
        return _spec("creature.dies.self", DEATH_ENCHANTMENT_RETURN_VARIANT, match["body"],
                     "fixed-source-creature-death-enchantment-return-v1", "trigger-event-normalized-zone-change")
    subject = r"it|this card"
    if card_name:
        subject += "|" + SourceReferenceSpec(card_name).regex_pattern
    if re.fullmatch(r"return (?:" + subject + r") to the battlefield tapped and transformed under its owner['’]s control[.]?",
                    match["body"], re.I):
        from ..event_card_return import EVENT_BATTLEFIELD_RETURN_CAPABILITY, EVENT_TRANSFORMED_RETURN_CAPABILITY

        return _spec("creature.dies.self", "source_death_return", match["body"],
                     "fixed-own-death-tapped-transformed-return-v1", "trigger-event-normalized-zone-change",
                     capabilities=(EVENT_BATTLEFIELD_RETURN_CAPABILITY, EVENT_TRANSFORMED_RETURN_CAPABILITY))
    if not re.fullmatch(r"return (?:" + subject + r") to (?:its owner['’]s hand|the battlefield "
            r"(?:tapped )?under its owner['’]s control(?: with a \+1/\+1 counter on it)?)\.?", match['body'], re.I):
        return None
    battlefield = 'the battlefield' in match['body'].casefold()
    return _spec('creature.dies.self', 'source_death_return', match['body'],
        'fixed-counter-source-death-return-v1', 'trigger-event-normalized-zone-change',
        capabilities=('zone.return.fixed_event_battlefield' if battlefield else 'zone.return.fixed_event_card',))


def _controlled_nonflying_death_return(binding, body):
    from ..rules.death_battlefield_return import (
        DEATH_BATTLEFIELD_RETURN_MECHANIC, controlled_nonflying_death_condition, death_battlefield_return_effect,
    )
    from ..replacement.immutable import FrozenMap

    if (binding.event.value != "creature.dies" or binding.active_zone != "battlefield" or body != binding.body
            or FrozenMap(binding.event_condition or {}) != FrozenMap(controlled_nonflying_death_condition())
            or re.fullmatch(r"return it to the battlefield under its owner['’]s control with a flying counter on it\.?",
                            body, re.I) is None):
        return None
    return ("fixed-controlled-death-battlefield-return-v1", (death_battlefield_return_effect(),),
            None, (DEATH_BATTLEFIELD_RETURN_MECHANIC,))


def entry_creature_pump_binding(material_line, *, card_name=None):
    from .fixed_public_event_trigger_bindings import _spec
    from ..rules.entry_and_death_characteristics import (
        CREATURE_ENTRY_PUMP_VARIANT, creature_entry_pump_condition, creature_entry_pump_controlled_condition,
    )

    from ..rules.entrant_power_branch import (
        ENTRANT_COMPARE_SOURCE_COUNTER_TEMPLATE, ENTRANT_COMPARE_SOURCE_COUNTER_VARIANT,
        ENTRANT_CURRENT_POWER_COUNTERS_TEMPLATE, ENTRANT_CURRENT_POWER_COUNTERS_VARIANT,
        entrant_source_power_counter_condition,
    )

    entry = re.fullmatch(r"Whenever another creature you control enters, (?P<body>.+)", material_line, re.I)
    if entry is not None and card_name:
        from ..native_rules import native as _native_rules_mod
        native_entrant_current_power_counters_text = _native_rules_mod.native_entrant_current_power_counters_text
        native_entrant_power_counter_text = _native_rules_mod.native_entrant_power_counter_text

        if native_entrant_current_power_counters_text(entry["body"]):
            return _spec("creature.enter", ENTRANT_CURRENT_POWER_COUNTERS_VARIANT, entry["body"],
                         ENTRANT_CURRENT_POWER_COUNTERS_TEMPLATE, "trigger-event-normalized-zone-change",
                         condition=entrant_source_power_counter_condition())

        source_ref = SourceReferenceSpec(card_name)
        names = tuple(name for name in (source_ref.full_name, source_ref.shortened_name) if name)
        if native_entrant_power_counter_text(entry["body"], names, re):
            return _spec("creature.enter", ENTRANT_COMPARE_SOURCE_COUNTER_VARIANT, entry["body"],
                         ENTRANT_COMPARE_SOURCE_COUNTER_TEMPLATE, "trigger-event-normalized-zone-change",
                         condition=entrant_source_power_counter_condition())

    pump = re.fullmatch(
        r"Whenever (?P<subject>a|another) creature you control enters, (?P<body>(?:it|that creature) gets "
        r"(?:\+[1-9][0-9]*/\+0 and gains haste|(?!\+0+/\+0+ )\+[0-9]+/\+[0-9]+) until end of turn\.)",
        material_line, re.I,
    )
    if pump is not None:
        condition = (creature_entry_pump_condition() if pump["subject"].casefold() == "another"
                     else creature_entry_pump_controlled_condition())
        return _spec("creature.enter", CREATURE_ENTRY_PUMP_VARIANT, pump["body"],
                     "fixed-other-controlled-entry-creature-pump-v1", "trigger-event-normalized-zone-change",
                     condition=condition)
    from ..rules.entry_and_death_characteristics import (
        creature_entry_pump_self_or_other_condition,
    )
    self_or_other = re.fullmatch(
        r"Whenever (?P<source>.+?) or another creature you control enters, "
        r"(?P<body>that creature gets \+[0-9]+/\+[0-9]+ until end of turn\.)",
        material_line, re.I,
    )
    if self_or_other is not None and (
        self_or_other["source"].casefold() == "this creature"
        or (card_name and SourceReferenceSpec(card_name).matches(self_or_other["source"]))
    ):
        return _spec("permanent.enter", CREATURE_ENTRY_PUMP_VARIANT, self_or_other["body"],
                     "fixed-other-controlled-entry-creature-pump-v1", "trigger-event-normalized-zone-change",
                     condition=creature_entry_pump_self_or_other_condition())
    from ..rules.entry_and_death_characteristics import (
        NONHAND_ENTRY_PUMP_CAPABILITY, NONHAND_ENTRY_PUMP_VARIANT, nonhand_entry_pump_condition,
    )
    nonhand = re.fullmatch(
        r"Whenever (?P<source>.+?) or another creature you control enters, "
        r"if you cast it from anywhere other than your hand, "
        r"(?P<body>it gets \+[1-9][0-9]*/\+0 and gains haste until end of turn\.)",
        material_line, re.I,
    )
    if nonhand is None or not card_name or not SourceReferenceSpec(card_name).matches(nonhand["source"]):
        return None
    return _spec("permanent.enter", NONHAND_ENTRY_PUMP_VARIANT, nonhand["body"],
                 "fixed-nonhand-cast-entry-pump-v1", "trigger-event-normalized-zone-change",
                 condition=nonhand_entry_pump_condition(),
                 capabilities=(NONHAND_ENTRY_PUMP_CAPABILITY, "trigger.condition.source_entry_cast"))


def _paid_death_equipment_return(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.death_battlefield_return import (
        DEATH_EQUIPMENT_RETURN_MECHANIC,
        death_equipment_return_effect,
        own_nontoken_death_condition,
    )

    result = r"return that card to the battlefield and attach this Equipment to it[.]?"
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        != ("creature.dies", "creature_graveyard_owner", "battlefield")
        or FrozenMap(binding.event_condition or {}) != FrozenMap(own_nontoken_death_condition())
        or re.fullmatch(result, body, re.I) is None
        or re.fullmatch(r"You may pay [{]4[}]\. If you do, " + result, binding.body, re.I) is None
    ):
        return None
    return ("fixed-paid-death-equipment-return-v1", (death_equipment_return_effect(),),
            None, (DEATH_EQUIPMENT_RETURN_MECHANIC,))


def _enchanted_creature_dies_template(body: str, *, card_name: str):
    from ..attachment_source_return_model import compile_attachment_source_return_body, MECHANIC
    from ..rules.attachment_source_return import ATTACHMENT_DEATH_TRANSFORM_MECHANIC, attachment_death_transform_effects

    if " ".join(body.split()).casefold() == (
        "return it to the battlefield under your control, "
        "then return this card to the battlefield transformed under your control."
    ):
        return ("attachment-death-return-and-transform-v1", attachment_death_transform_effects(), None,
                (EVENT_BATTLEFIELD_RETURN_MECHANIC, MECHANIC, ATTACHMENT_DEATH_TRANSFORM_MECHANIC))
    from .enchanted_departure_return_templates import attached_death_reattachment_template

    if reattach := attached_death_reattachment_template(body, card_name=card_name):
        return reattach
    spec = compile_attachment_source_return_body(body)
    if spec is not None:
        return ('attachment-source-return-v1', (spec.effect(),), None, (MECHANIC,))
    and_token = re.fullmatch(
        r"(?P<ret>return this card to its owner['’]s hand) and (?:you )?(?P<tok>create .+\.)",
        " ".join(body.split()), re.I,
    )
    if and_token is not None:
        from .token_templates import fixed_token_creation_effect_template
        from .fixed_effect_clause_sequences import FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC

        ret_spec = compile_attachment_source_return_body(and_token["ret"] + ".")
        tok = fixed_token_creation_effect_template(and_token["tok"])
        if (ret_spec is not None and ret_spec.returns_to_owner_hand
                and tok is not None and tok.target_schema is None):
            return ("attachment-source-return-and-token-v1", (ret_spec.effect(), tok.effect), None,
                    (MECHANIC, *tok.mechanics, FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC))
    return None


def _departed_event_return_template(binding, body: str, *, card_name: str, effect_template):
    if binding.variant in {"source_departure_hand_return", OTHER_LEGENDARY_HAND_RETURN_VARIANT} and body == binding.body:
        return (binding.template_id, (event_hand_return_effect(),), None, (EVENT_HAND_RETURN_MECHANIC,))
    if binding.variant == CONTROLLED_CREATURE_DEATH_LIBRARY_VARIANT:
        if body != binding.body:
            return None
        return (binding.template_id, (event_library_move_effect(position="bottom", shuffle=False),),
                None, (FIXED_OWNER_ZONE_MOVE_MECHANIC,))
    if binding.variant == "source_library_departure":
        return event_library_move_template(binding, body, card_name=card_name, effect_template=effect_template)
    attached_graveyard = (binding.event.value == 'permanent.graveyard'
                          and binding.variant == 'enchanted_permanent_graveyard')
    if binding.event.value not in {'creature.dies.self', 'permanent.graveyard.self', 'creature.dies'} and not attached_graveyard:
        return None
    source_event = binding.event.value.endswith('.self') or binding.variant in {'source_creature_dies', 'source_dies'}
    attached = binding.variant in {'enchanted_creature_dies', 'equipped_creature_dies'}
    if not (source_event or attached or attached_graveyard):
        return None
    if (attached_graveyard or attached and body.casefold().startswith('return it ')) and body != binding.body:
        return None
    subject = r'it|this card|' + SourceReferenceSpec(card_name).regex_pattern if source_event else r'it|that card'
    if (source_event and binding.event.value == "creature.dies.self" and re.fullmatch(
            r'return (?:' + subject + r") to the battlefield tapped and transformed under its owner['’]s control[.]?",
            body, re.I)):
        return ("fixed-own-death-tapped-transformed-return-v1",
                (event_battlefield_return_effect(tapped=True, transformed_entry=True),),
                None, (EVENT_BATTLEFIELD_RETURN_MECHANIC,))
    battlefield = re.fullmatch(r'return (?:' + subject + r") to the battlefield "
        r"(?P<tapped>tapped )?under (?P<controller>its owner['’]s|your) control"
        r"(?P<counter> with a \+1/\+1 counter on it)?\.?", body, re.I)
    if battlefield is not None:
        return_to_controller = battlefield['controller'].casefold() == 'your'
        if attached_graveyard or return_to_controller and (not attached or body != binding.body):
            return None
        return ('fixed-departed-event-battlefield-return-v1',
            (event_battlefield_return_effect(tapped=battlefield['tapped'] is not None,
                entry_counter='+1/+1' if battlefield['counter'] else None,
                controller='$controller' if return_to_controller else '$context.owner'),), None,
            (EVENT_BATTLEFIELD_RETURN_MECHANIC,))
    if not re.fullmatch(r'return (?:' + subject + r") to its owner['’]s hand\.?", body, re.I):
        return None
    return ('fixed-departed-event-card-return-v1', (event_card_return_effect(),), None, (EVENT_CARD_RETURN_MECHANIC,))


def event_card_return_template(binding, body: str, *, card_name: str, effect_template):
    if (
        binding.event.value == "step.begin" and binding.variant in {"the end step", "each end step"}
        and binding.active_zone == "battlefield" and body == binding.body
        and re.fullmatch(r"this creature['’]s owner shuffles it into their library[.]",
                         " ".join(body.split()), re.I) is not None
    ):
        from ..rules.owner_library_position_shapes import END_STEP_SOURCE_OWNER_SHUFFLE_MECHANIC, end_step_source_owner_shuffle_effect

        return ("end-step-source-owner-shuffle-v1", (end_step_source_owner_shuffle_effect(),), None,
                (FIXED_OWNER_ZONE_MOVE_MECHANIC, END_STEP_SOURCE_OWNER_SHUFFLE_MECHANIC))
    if paid_return := _paid_death_equipment_return(binding, body):
        return paid_return
    from .discarded_card_exile_templates import discarded_card_exile_template
    from ..rules.entry_and_death_characteristics import (
        CREATURE_ENTRY_PUMP_VARIANT, NONHAND_ENTRY_PUMP_VARIANT, CREATURE_ENTRY_PUMP_MECHANIC, creature_entry_pump_effect,
        DEATH_ENCHANTMENT_RETURN_VARIANT, DEATH_ENCHANTMENT_RETURN_MECHANIC, death_enchantment_return_effect,
    )

    from ..rules.entrant_power_branch import (
        ENTRANT_COMPARE_SOURCE_COUNTER_VARIANT, ENTRANT_CURRENT_POWER_COUNTERS_VARIANT,
        entrant_current_power_counters_effect, entrant_source_power_counter_effect,
    )

    if binding.variant == ENTRANT_CURRENT_POWER_COUNTERS_VARIANT and body == binding.body:
        return (binding.template_id, (entrant_current_power_counters_effect(),), None,
                ("fixed-resolution-public-condition", "cr-122-counters"))
    if binding.variant == ENTRANT_COMPARE_SOURCE_COUNTER_VARIANT and body == binding.body:
        return (binding.template_id, (entrant_source_power_counter_effect(),), None,
                ("fixed-resolution-public-condition", "cr-122-counters"))
    if binding.variant in {CREATURE_ENTRY_PUMP_VARIANT, NONHAND_ENTRY_PUMP_VARIANT} and body == binding.body:
        match = re.search(r"\+([0-9]+)/\+([0-9]+)", body)
        power, toughness = int(match[1]), int(match[2])
        haste = "gains haste" in body.casefold()
        return (binding.template_id, (creature_entry_pump_effect(power, toughness=toughness, haste=haste),),
                None, (CREATURE_ENTRY_PUMP_MECHANIC,))
    from ..rules.death_battlefield_return import (
        COUNTERLESS_DEATH_RETURN_MECHANIC, COUNTERLESS_DEATH_RETURN_VARIANT, counterless_death_return_effect,
    )

    if binding.variant == COUNTERLESS_DEATH_RETURN_VARIANT and body == binding.body:
        return (binding.template_id, (counterless_death_return_effect(),), None,
                (COUNTERLESS_DEATH_RETURN_MECHANIC,))
    if binding.variant == DEATH_ENCHANTMENT_RETURN_VARIANT and body == binding.body:
        return (binding.template_id, (death_enchantment_return_effect(),), None,
                (DEATH_ENCHANTMENT_RETURN_MECHANIC,))
    if discarded := discarded_card_exile_template(binding, body):
        return discarded
    if (binding.event.value == "card.discarded" and binding.active_zone == "battlefield"
            and binding.variant == "controller_discards_madness_card" and body == binding.body):
        untap = re.fullmatch(r"untap (?P<subject>.+)\.", body, re.IGNORECASE)
        if untap is not None:
            subject = untap.group("subject").strip()
            if subject.casefold() == "this creature" or SourceReferenceSpec(card_name).matches(subject):
                return ("fixed-discard-madness-untap-source-v1",
                        ({"op": "untap", "card": "$source.zone_object"},), None, ("tap-and-untap",))
    if (binding.event.value == "card.enter_graveyard" and binding.active_zone == "battlefield"
            and binding.variant == "public_anywhere_graveyard_card" and body == binding.body
            and re.fullmatch(r"exile that card\.", body, re.IGNORECASE) is not None):
        from ..rules.discarded_card_exile import graveyard_arrival_exile_effect

        return ("graveyard-arrival-exile-v1", (graveyard_arrival_exile_effect(),), None, ("exile",))
    from .enchanted_departure_return_templates import enchanted_departure_return_template

    if linked := enchanted_departure_return_template(binding, body):
        return linked
    from .opposing_death_delayed_return_templates import opposing_death_delayed_return_template

    if delayed := opposing_death_delayed_return_template(binding, body):
        return delayed
    controlled = _controlled_nonflying_death_return(binding, body)
    if controlled is not None:
        return controlled
    if binding.variant == GRAVEYARD_SOURCE_OWNER_SHUFFLE_VARIANT and body == binding.body:
        from ..graveyard_recycling_model import arrival_owner_graveyard_recycling_effect

        return (binding.template_id, (arrival_owner_graveyard_recycling_effect(),),
                None, (FIXED_OWNER_ZONE_MOVE_MECHANIC,))
    if binding.variant == "source_graveyard_arrival_shuffle" and body == binding.body:
        return (binding.template_id, (event_library_move_effect(position="top", shuffle=True, version=1),),
                None, (FIXED_OWNER_ZONE_MOVE_MECHANIC,))
    if binding.variant == "source_death_optional_exile_owned_return" and body == binding.body:
        from ..rules.optional_death_exile_return import TEMPLATE, effect, own_graveyard_target

        return (TEMPLATE, (effect(),), own_graveyard_target(),
                ("fixed-optional-effect-choice", "return-to-owner-hand", "cr-115-targets"))
    if binding.variant == "source_death_exile_then_owned_return":
        return _source_death_exile_then_owned_return(body) if body == binding.body else None
    if binding.variant == "source_death_exile" and body == binding.body:
        from ..event_card_return import death_source_exile_effect

        return (binding.template_id, (death_source_exile_effect(),), None, ("exile",))
    if binding.variant == "source_death_land_exile":
        return _source_death_land_exile_result(body) if body == binding.body else None
    if binding.variant == 'enchanted_creature_dies' and body == binding.body:
        if result := _enchanted_creature_dies_template(body, card_name=card_name):
            return result
    return _departed_event_return_template(binding, body, card_name=card_name, effect_template=effect_template)

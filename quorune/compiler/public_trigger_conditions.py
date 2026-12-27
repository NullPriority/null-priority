from __future__ import annotations

"""Typed intervening conditions over an independently compiled occurrence."""

from dataclasses import replace
from . import regex_working_set as re
from ..native_rules import native

from ..continuous_conditions import (
    GREATEST_CREATURE_POWER_FACTS, FixedPublicStateConditionKind, FixedPublicStateConditionSpec,
    FixedPublicStateFact, greatest_artifact_mana_value_condition,
    greatest_artifact_mana_value_condition_dependencies, greatest_creature_power_condition_dependencies,
)
from ..characteristic_fragments import (
    CharacteristicQuantityScope, CharacteristicQuantitySpec, nonowner_control_quantity_capabilities,
)
from ..controller_creature_keyword_absence import (
    ControllerCreatureKeywordAbsence, is_controller_end_step_schedule,
)
from ..creature_subtypes import canonical_creature_subtype
from ..death_keyword_absence import DeathKeywordAbsence
from ..object_predicate import ObjectQuerySpec
from ..rules.named_creature_entry_condition import (
    NAMED_CREATURE_ENTRY_CAPABILITIES, NAMED_CREATURE_ENTRY_TEMPLATE, NamedCreatureEntryCondition,
)
from ..rules.scheduled_player_shapes import SCHEDULED_PLAYER_CAPABILITY, is_upkeep_participant_schedule
from ..rules.attached_greatest_power_condition import (
    ATTACHED_GREATEST_POWER_CAPABILITIES, AttachedGreatestPowerCondition,
)
from ..scheduled_player import UPKEEP_HAND_COUNT_CAPABILITY, UpkeepParticipantHandCondition
from .fixed_public_event_trigger_bindings import creature_graveyard_owner_spec
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from .descriptor_template_common import public_fact_condition
from .public_state_queries import fixed_public_state_condition
from .public_state_fact_queries import greatest_creature_power_control_condition
from .trigger_event_vocabulary import FixedCounterTriggerEvent


FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY = 'trigger.condition.fixed_public_state'
PublicTriggerCondition = (
    FixedPublicStateConditionSpec | UpkeepParticipantHandCondition
    | ControllerCreatureKeywordAbsence | DeathKeywordAbsence | AttachedGreatestPowerCondition
    | NamedCreatureEntryCondition
)
PUBLIC_INTERVENING_IF_TRIGGER = re.compile(
    r'^(?P<prefix>.+?), if (?P<condition>[^,]+), (?P<body>.+)$', re.I,
)
_UPKEEP_HAND_COUNT = re.compile(
    rf'that player has (?P<threshold>{FIXED_COUNT_PATTERN}) or (?P<direction>fewer|more) cards in hand',
    re.I,
)
_CREATURE_TOKEN_ABSENCE = re.compile(
    r"you don['’]t control (?:a|an) (?P<subtype>[A-Za-z][A-Za-z' -]*) creature token", re.I,
)
_OTHER_CONTROLLED_SUBTYPE_DEATH = re.compile(
    r"Whenever another (?P<subtype>[A-Z][A-Za-z'\-]*) you control dies", re.I,
)
_OTHER_NAMED_CREATURE = re.compile(r"you control another creature named (?P<name>[\w’' -]+)", re.I)
_DECLARED_POWER_PREFIX = re.compile(r"(?:Pack tactics\s+[—-]\s+)?Whenever this creature attacks", re.I)
_DECLARED_POWER_CONDITION = re.compile(
    r"you attacked with creatures with total power (?P<minimum>[1-9][0-9]{0,2}) or greater this combat",
    re.I,
)


def upkeep_hand_condition(text: str) -> UpkeepParticipantHandCondition | None:
    if text.casefold() == 'that player has no cards in hand':
        return UpkeepParticipantHandCondition('at_most', 0)
    match = _UPKEEP_HAND_COUNT.fullmatch(text)
    if match is None:
        return None
    comparison = 'at_most' if match['direction'].casefold() == 'fewer' else 'at_least'
    threshold = fixed_number(match['threshold'])
    if threshold == 0 and comparison == 'at_least':
        return None
    return UpkeepParticipantHandCondition(comparison, threshold)


def _each_upkeep_creature_token_absence(prefix: str, text: str) -> FixedPublicStateConditionSpec | None:
    if prefix.casefold() != 'at the beginning of each upkeep':
        return None
    match = _CREATURE_TOKEN_ABSENCE.fullmatch(text)
    subtype = canonical_creature_subtype(match['subtype']) if match else None
    if subtype is None:
        return None
    query = ObjectQuerySpec(zones=('battlefield',), types_all=('creature',),
        subtypes_all=(subtype.casefold(),), token=True)
    quantity = CharacteristicQuantitySpec(scope=CharacteristicQuantityScope.CONTROLLER_ZONE, query=query)
    return FixedPublicStateConditionSpec(FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST,
        amount=0, quantity=quantity, schema_version=2)

def _controller_end_step_creature_keyword_absence(
    prefix: str, text: str,
) -> ControllerCreatureKeywordAbsence | None:
    if (prefix.casefold() == 'at the beginning of your end step'
            and text.casefold() == 'you control no creatures with decayed'):
        return ControllerCreatureKeywordAbsence('decayed')
    return None


def _death_keyword_absence(prefix: str, text: str) -> DeathKeywordAbsence | None:
    if text.casefold().replace("’", "'") != "it didn't have decayed":
        return None
    match = _OTHER_CONTROLLED_SUBTYPE_DEATH.fullmatch(prefix)
    subtype = canonical_creature_subtype(match['subtype']) if match else None
    return DeathKeywordAbsence(subtype) if subtype is not None else None


def _graveyard_source_intervening_binding(match, *, card_name, compile_binding):
    text = f"{match['prefix']}, {match['body']}"
    spec = creature_graveyard_owner_spec(text, active_zone="graveyard")
    if spec is None:
        return None
    base = compile_binding(text, card_name=card_name)
    if base is None or base.variant != spec.variant:
        return None
    condition = FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY,
        schema_version=2,
        predicate=ObjectQuerySpec(zones=("graveyard",)),
    )
    return replace(base, public_active_zone=spec.active_zone, public_condition=spec.condition,
                   public_state_condition=condition)


def _zero_mana_cast_counter_binding(match, *, card_name, compile_binding):
    if (
        match["prefix"].casefold() not in {"whenever a player casts a spell", "whenever an opponent casts a spell"}
        or match["body"].casefold() != "counter that spell."
    ):
        return None
    return _zero_mana_cast_binding(match, card_name=card_name, compile_binding=compile_binding)


def _zero_mana_cast_binding(match, *, card_name, compile_binding):
    base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    if base is None or base.spell_subject is None:
        return None
    subject = replace(base.spell_subject, requires_no_mana_spent=True)
    return replace(base, variant=subject.variant, spell_subject=subject)


def _zero_mana_cast_damage_binding(match, *, card_name, compile_binding):
    if (
        match["prefix"].casefold() != "whenever a player casts a spell"
        or match["body"].casefold() != "this enchantment deals 5 damage to that player."
    ):
        return None
    return _zero_mana_cast_binding(match, card_name=card_name, compile_binding=compile_binding)


def _named_creature_entry_binding(match, *, card_name, compile_source_binding):
    if match["prefix"].casefold() != "when this creature enters" or match["body"].casefold() != "draw a card.":
        return None
    condition = _OTHER_NAMED_CREATURE.fullmatch(match["condition"])
    if condition is None:
        return None
    try:
        named_creature = NamedCreatureEntryCondition(condition["name"])
    except ValueError:
        return None
    base = compile_source_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    if base is None or (base.event.value, base.active_zone) != ("permanent.enter.self", "battlefield"):
        return None
    return replace(base, public_state_condition=named_creature, public_template_id=NAMED_CREATURE_ENTRY_TEMPLATE)


def _attached_greatest_power_trigger_condition(match) -> AttachedGreatestPowerCondition | None:
    if (
        match["prefix"].casefold() == "when this aura enters"
        and match["condition"].casefold()
        == "enchanted permanent is a creature with the greatest power among creatures on the battlefield"
        and match["body"].casefold() == "draw a card."
    ):
        return AttachedGreatestPowerCondition()
    return None


def _kicked_source_cast_binding(match, *, card_name, compile_binding):
    if tuple(match[key].casefold() for key in ("prefix", "condition", "body")) != (
        "when you cast this spell", "it was kicked", "exile target land.",
    ):
        return None
    base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    if base is None or base.spell_subject is None or not base.spell_subject.source_spell:
        return None
    subject = replace(base.spell_subject, requires_kicked=True)
    return replace(base, spell_subject=subject, variant=subject.variant)


def _other_spell_self_cast_binding(match, *, card_name, compile_binding):
    if (match["prefix"].casefold() != "when you cast this spell"
            or match["condition"].casefold().replace("’", "'") != "you've cast another spell this turn"
            or match["body"].casefold() != "copy this spell."):
        return None
    base = compile_binding(f"{match['prefix']}, copy it.", card_name=card_name)
    if base is None or base.spell_subject is None or not base.spell_subject.source_spell:
        return None
    subject = replace(base.spell_subject, caster_spell_number_minimum=2)
    return replace(base, variant=subject.variant, spell_subject=subject)


def _entrant_name_absence_binding(match, *, card_name, compile_binding):
    from ..rules.entrant_name_absence import ENTRANT_NAME_ABSENCE_CAPABILITY, entrant_name_absence_condition

    if tuple(match[field].casefold() for field in ("prefix", "condition", "body")) != (
        "whenever a nontoken creature you control enters",
        "it doesn't have the same name as another creature you control or a creature card in your graveyard",
        "draw a card.",
    ):
        return None
    base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    if base is None or (base.event.value, base.active_zone) != ("creature.enter", "battlefield"):
        return None
    condition = entrant_name_absence_condition(base.event_condition)
    if condition is None:
        return None
    return replace(
        base, public_mechanic="trigger-event-normalized-zone-change", public_condition=condition,
        public_template_id="fixed-entrant-name-absence-trigger-v1", public_active_zone="battlefield",
        public_capabilities=(*base.public_capabilities, "trigger.condition.fixed_public_state",
                             ENTRANT_NAME_ABSENCE_CAPABILITY),
    )


def _combat_damage_entry_binding(match, *, card_name, compile_binding):
    from ..rules.combat_damage_entry_history import COMBAT_DAMAGE_ENTRY_CAPABILITIES, combat_damage_entry_condition

    if (match["prefix"].casefold() != "whenever a creature you control deals combat damage to a player"
            or match["condition"].casefold() != "that creature entered this turn"
            or match["body"].casefold() != "draw a card."):
        return None
    base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    if base is None or base.event.value != "damage.dealt" or base.active_zone != "battlefield":
        return None
    condition = combat_damage_entry_condition(base.event_condition)
    if condition is None:
        return None
    required = tuple(dict.fromkeys((*base.public_capabilities, *COMBAT_DAMAGE_ENTRY_CAPABILITIES)))
    return replace(base, public_condition=condition, public_capabilities=required)


def _second_main_tapped_hand_entry_binding(match, *, card_name, compile_binding):
    if match["prefix"].casefold() != "at the beginning of your second main phase":
        return None
    from ..native_rules import native
    native_survival_hand_entry_body = native.native_survival_hand_entry_body
    from ..rules.second_main_tapped_hand_entry import CAPABILITY, TEMPLATE
    from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
    from ..rules.trigger_source_information import tapped_draw_source_condition

    condition = match["condition"].strip()
    if not condition.casefold().endswith(" is tapped") or not native_survival_hand_entry_body(match["body"]):
        return None
    subject = condition[:-len(" is tapped")]
    if source_self_permanent_type(subject) != "creature" and not SourceReferenceSpec(card_name).matches(subject):
        return None
    base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    if base is None or (base.event.value, base.active_zone, base.variant) != ("step.begin", "battlefield", "your second main phase"):
        return None
    return replace(
        base, public_state_condition=tapped_draw_source_condition(),
        public_mechanic="cr-603-handling-triggered-abilities", public_template_id=TEMPLATE,
        public_active_zone=base.active_zone, public_condition=base.event_condition,
        public_capabilities=(*base.public_capabilities, CAPABILITY),
    )


def _tapped_draw_damage_binding(match, *, card_name, compile_binding):
    if tuple(match[field].casefold() for field in ("prefix", "condition", "body")) != (
        "at the beginning of your draw step", "this artifact is tapped", "it deals 1 damage to you.",
    ):
        return None
    from ..rules.trigger_source_information import (
        TAPPED_DRAW_SOURCE_DAMAGE_CAPABILITY, TAPPED_DRAW_SOURCE_DAMAGE_TEMPLATE,
        tapped_draw_source_condition,
    )

    base = compile_binding(f"{match['prefix']}, This artifact deals 1 damage to you.", card_name=card_name)
    if base is None or (base.event.value, base.active_zone, base.variant) != (
        "step.begin", "battlefield", "your draw step",
    ):
        return None
    return replace(
        base, public_state_condition=tapped_draw_source_condition(),
        public_mechanic="cr-603-handling-triggered-abilities",
        public_template_id=TAPPED_DRAW_SOURCE_DAMAGE_TEMPLATE,
        public_active_zone=base.active_zone, public_condition=base.event_condition,
        public_capabilities=(*base.public_capabilities, TAPPED_DRAW_SOURCE_DAMAGE_CAPABILITY),
    )


def _opponent_damage_untapped_draw_binding(match):
    if (
        match["prefix"].casefold() != "whenever a source an opponent controls deals damage to you"
        or match["condition"].casefold() != "this artifact is untapped"
        or match["body"].casefold() != "you may draw a card."
    ):
        return None
    from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding
    from ..rules.optional_counter_capability_shapes import opponent_damage_to_controller_condition
    from ..rules.trigger_source_information import (
        UNTAPPED_DAMAGE_DRAW_TEMPLATE, UNTAPPED_DAMAGE_DRAW_VARIANT, untapped_damage_source_condition,
    )

    return FixedCounterTriggerBinding(
        event=FixedCounterTriggerEvent.PUBLIC_DEALS_DAMAGE, variant=UNTAPPED_DAMAGE_DRAW_VARIANT,
        body=match["body"], public_active_zone="battlefield",
        public_mechanic="trigger-event-normalized-damage", public_template_id=UNTAPPED_DAMAGE_DRAW_TEMPLATE,
        public_condition=opponent_damage_to_controller_condition(), public_state_condition=untapped_damage_source_condition(),
    )


def _source_counter_upkeep_draw_binding(match, *, card_name, compile_binding):
    if (
        match["prefix"].casefold() != "at the beginning of your upkeep"
        or match["condition"].casefold() != "this creature has one or more +1/+1 counters on it"
        or match["body"].casefold() != "you may remove a +1/+1 counter from it. if you do, draw a card."
    ):
        return None
    from ..rules.fixed_effect_payment_shapes import source_counter_upkeep_draw_condition

    body = "You may remove a +1/+1 counter from this creature. If you do, draw a card."
    base = compile_binding(f"{match['prefix']}, {body}", card_name=card_name)
    if base is None or base.event is not FixedCounterTriggerEvent.STEP_BEGIN or base.active_zone != "battlefield":
        return None
    return replace(base, public_state_condition=source_counter_upkeep_draw_condition())


def is_counter_end_step_blink_binding(binding):
    from ..rules.linked_exile_return_shapes import COUNTER_END_STEP_BLINK_BODY, counter_end_step_blink_condition

    return (binding is not None and binding.event is FixedCounterTriggerEvent.STEP_BEGIN
            and binding.variant == "your end step" and binding.active_zone == "battlefield"
            and binding.body.casefold().replace("’", "'") == COUNTER_END_STEP_BLINK_BODY
            and binding.public_state_condition == counter_end_step_blink_condition())


def _counter_end_step_blink_binding(match, *, card_name, compile_binding):
    from ..rules.linked_exile_return_shapes import (
        COUNTER_END_STEP_BLINK_BODY, counter_end_step_blink_condition,
    )

    if tuple(match[field].casefold().replace("’", "'") for field in ("prefix", "condition", "body")) != (
        "at the beginning of your end step", "this enchantment has four or more quest counters on it",
        COUNTER_END_STEP_BLINK_BODY,
    ):
        return None
    base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    if (base is None or (base.event.value, base.active_zone) != ("step.begin", "battlefield")
            or not is_controller_end_step_schedule(base.event_condition)):
        return None
    return replace(base, public_state_condition=counter_end_step_blink_condition())


def _opponent_death_toughness_binding(match, *, card_name, compile_binding):
    if tuple(match[field].casefold() for field in ("prefix", "condition", "body")) != (
        "whenever a creature an opponent controls dies", "its toughness was less than 1", "draw a card.",
    ):
        return None
    base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    opponent = {"field": "controller", "op": "ne", "value": "$source.controller"}
    if base is None or base.event.value != "creature.dies" or base.active_zone != "battlefield" or base.event_condition != opponent:
        return None
    from .fixed_public_event_trigger_bindings import FixedPublicEventBindingSpec
    from .qualified_zone_event_bindings import public_binding_from_spec

    # The intervening clause reads the same sealed toughness at both checks.
    spec = FixedPublicEventBindingSpec(
        event=base.event.value, variant="opponent_creature_death_low_toughness", body=base.body,
        template_id="fixed-counter-opponent-creature-death-low-toughness-v1",
        mechanic="trigger-event-normalized-zone-change",
        condition={"all": [opponent, {"field": "toughness", "op": "lt", "value": 1}]},
    )
    return public_binding_from_spec(spec, binding_type=type(base), event_type=type(base.event))


def _departure_fact_binding(match, *, card_name, compile_binding):
    from ..native_rules import native
    native_departure_predicate = native.native_departure_predicate
    from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding, FixedCounterTriggerEvent
    from .fixed_public_event_trigger_bindings import FixedPublicEventBindingSpec
    from .qualified_zone_event_bindings import public_binding_from_spec

    condition_text = match["condition"].casefold()
    fact = (
        {"field": "counter_names", "op": "truthy"}
        if condition_text == "it had counters on it"
        else native_departure_predicate(condition_text)
    )
    if not fact:
        return None
    prefix = match["prefix"].casefold()
    if prefix == "when this creature dies":
        event = "creature.dies"
        subject = {"field": "card", "op": "eq", "value": "$source.ref"}
        capabilities = ()
    elif prefix.endswith((
        "creature you control dies",
        "creature you control leaves the battlefield",
        "permanent you control leaves the battlefield",
    )):
        base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
        if (base is None or base.event.value not in {"creature.dies", "permanent.leave"}
                or base.active_zone != "battlefield" or not base.event_condition or base.public_state_condition is not None):
            return None
        event, subject, capabilities = base.event.value, base.event_condition, base.public_capabilities
    else:
        return None
    # Only facts sealed on this exact pre-move object can satisfy both checks.
    spec = FixedPublicEventBindingSpec(
        event=event, variant="filtered_creature_departure", body=match["body"],
        template_id="fixed-counter-filtered-creature-departure-v1", mechanic="trigger-event-normalized-zone-change",
        condition={"all": [*subject.get("all", [subject]), fact]}, capabilities=capabilities,
    )
    return public_binding_from_spec(spec, binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent)


def _creature_death_negative_counter_binding(match, *, card_name, compile_binding):
    if (match["prefix"].casefold(), match["condition"].casefold()) != (
        "whenever a creature dies", "it had a -1/-1 counter on it",
    ):
        return None
    # Both checks of the intervening condition read the same sealed departure fact.
    return compile_binding(
        f"Whenever a creature with a -1/-1 counter on it dies, {match['body']}",
        card_name=card_name,
    )


def _entrant_land_advantage_binding(match, *, card_name, compile_binding):
    if tuple(match[field].casefold() for field in ("prefix", "condition", "body")) != (
        "whenever a land an opponent controls enters",
        "that player controls more lands than you",
        "you may put a land card from your hand onto the battlefield.",
    ):
        return None
    from ..land_entry_condition_model import (
        ENTRANT_LAND_ADVANTAGE_CAPABILITY, entrant_land_advantage_condition,
    )

    base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    if (base is None or (base.event.value, base.active_zone, base.variant)
            != ("land.enter", "battlefield", "opponent_land")):
        return None
    return replace(
        base,
        public_condition=entrant_land_advantage_condition(),
        public_template_id="fixed-counter-opponent-land-entry-current-advantage-v1",
        public_capabilities=(*base.public_capabilities, FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY,
                             ENTRANT_LAND_ADVANTAGE_CAPABILITY),
    )


def _opponent_other_land_arrival_binding(match):
    prefix, condition, body = (match[field].casefold().replace("’", "'") for field in ("prefix", "condition", "body"))
    if condition != "that player had another land enter the battlefield under their control this turn":
        return None
    if (prefix, body) not in (
        ("whenever a land enters under an opponent's control", "this creature deals 3 damage to that player."),
        ("whenever a land an opponent controls enters", "they return a land they control to its owner's hand."),
    ):
        return None
    from ..land_entry_condition_model import (
        OTHER_LAND_ARRIVAL_EVENT, OTHER_LAND_ARRIVAL_VARIANT, opponent_other_land_arrival_condition,
    )
    from ..public_history_query_model import PUBLIC_HISTORY_QUERY_CAPABILITY
    from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding
    from .fixed_public_event_trigger_bindings import FixedPublicEventBindingSpec
    from .qualified_zone_event_bindings import public_binding_from_spec

    spec = FixedPublicEventBindingSpec(
        event=OTHER_LAND_ARRIVAL_EVENT, variant=OTHER_LAND_ARRIVAL_VARIANT, body=match["body"],
        template_id="fixed-counter-opponent-land-entry-history-v1",
        mechanic="trigger-event-normalized-zone-change", condition=opponent_other_land_arrival_condition(),
        capabilities=(PUBLIC_HISTORY_QUERY_CAPABILITY, FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY),
    )
    return public_binding_from_spec(spec, binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent)


def _source_entered_end_step_phase_binding(match, *, card_name, compile_binding, compile_source_binding):
    if (match["prefix"].casefold() != "at the beginning of your end step"
            or match["body"].casefold() not in {"he phases out", "he phases out."}):
        return None
    from ..rules.source_references import SourceReferenceSpec

    entered = re.fullmatch(r"(?P<source>.+?) entered this turn", match["condition"], re.I)
    if entered is None or not SourceReferenceSpec(card_name).matches(entered["source"]):
        return None
    text = f"{match['prefix']}, this planeswalker phases out."
    base = compile_binding(text, card_name=card_name) or compile_source_binding(text, card_name=card_name)
    if (
        base is None or base.event is not FixedCounterTriggerEvent.STEP_BEGIN or base.active_zone != "battlefield"
        or not is_controller_end_step_schedule(base.event_condition)
    ):
        return None
    condition = FixedPublicStateConditionSpec(FixedPublicStateConditionKind.SOURCE_ENTERED_THIS_TURN)
    return replace(base, public_state_condition=condition)


def _older_source_end_step_return_binding(match, *, card_name, compile_binding):
    text = tuple(" ".join(match[field].casefold().replace("’", "'").split()).rstrip(".")
                 for field in ("prefix", "condition", "body"))
    if text != (
        "at the beginning of your end step",
        "this creature didn't enter the battlefield this turn",
        "return it to its owner's hand",
    ):
        return None
    base = compile_binding(f"{match['prefix']}, return this creature to its owner's hand.", card_name=card_name)
    if (base is None or base.event is not FixedCounterTriggerEvent.STEP_BEGIN or base.active_zone != "battlefield"
            or not is_controller_end_step_schedule(base.event_condition)):
        return None
    return replace(base, public_state_condition=FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.SOURCE_ENTERED_BEFORE_THIS_TURN,
    ))


def opponent_threshold_search_body(body):
    from .library_search_templates import fixed_creature_group_library_search_template

    match = re.fullmatch(r"Sacrifice this enchantment, (?P<search>search .+)", " ".join(body.split()), re.I)
    return fixed_creature_group_library_search_template(match["search"]) if match is not None else None


def opponent_creature_threshold_condition(text):
    match = re.fullmatch(rf"an opponent controls (?P<count>{FIXED_COUNT_PATTERN}) or more creatures", text, re.I)
    if match is None:
        return None
    count = fixed_number(match["count"])
    if not 1 <= count <= 10:
        return None
    return public_fact_condition(FixedPublicStateFact.OPPONENT_CREATURE_COUNT_MAXIMUM, amount=count)


def _unpaid_creature_entry_binding(match, *, card_name):
    from ..rules.source_references import SourceReferenceSpec
    from ..rules.unpaid_creature_entry import DEPS, condition
    from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding
    from .fixed_public_event_trigger_bindings import _spec
    from .qualified_zone_event_bindings import public_binding_from_spec

    if (not card_name or match["condition"].casefold() != "none of them were cast or no mana was spent to cast them"
            or match["body"].casefold() != "draw a card."):
        return None
    prefix = re.fullmatch(r"Whenever (?P<source>.+?) and/or one or more other nontoken creatures you control enter",
                          match["prefix"], re.I)
    if prefix is None or not SourceReferenceSpec(card_name).matches(prefix["source"]):
        return None
    spec = _spec("permanent.enter", "unpaid_creature_entry_group", match["body"],
                 "unpaid-creature-entry-group-draw-v1", "trigger-event-normalized-zone-change",
                 condition=condition(), capabilities=DEPS)
    return public_binding_from_spec(spec, binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent)


def _other_ring_bearer_draw_binding(match, *, card_name, compile_binding):
    from .public_event_binding_spec import public_event_source_subject

    source = native.other_ring_bearer_draw_source(match.string)
    if not source or not public_event_source_subject(source, card_name=card_name):
        return None
    # The completed choice is immutable. A later bearer change cannot alter this fact.
    base = compile_binding("Whenever you choose a creature as your Ring-bearer, draw a card.", card_name=card_name)
    if base is None or base.variant != "public_ring_bearer_choice":
        return None
    return replace(base, public_condition={"all": [
        *base.public_condition["all"],
        {"field": "chosen_bearer", "op": "ne", "value": "$source.ref"},
    ]})


def _opponent_off_turn_draw_binding(match, *, card_name, compile_binding):
    fields = tuple(match[key].casefold().replace("’", "'") for key in ("prefix", "condition", "body"))
    if fields != ("whenever an opponent draws a card", "it isn't that player's turn", "create a tapped treasure token."):
        return None
    from ..rules.opponent_off_turn_draw import OFF_TURN_DRAW_CAPABILITY, off_turn_opponent_draw_condition

    base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    if base is None or (base.event.value, base.variant, base.active_zone) != (
        "card.drawn", "opponent_card_draw", "battlefield",
    ):
        return None
    return replace(base, public_condition=off_turn_opponent_draw_condition(),
                   public_capabilities=(*base.public_capabilities, OFF_TURN_DRAW_CAPABILITY))


def _defended_attack_draw_binding(match):
    if native.native_defender_attack_draw(match.string):
        from ..rules.defended_attack_draw import DECLARATION_DRAW_TEMPLATE
        from ..rules.attacking_opponent_library_exile import (
            ATTACKED_PLAYER_OR_WALKER_EVENT, ATTACKED_PLAYER_OR_WALKER_VARIANT, attack_top_exile_condition,
        )
        from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding
        from .fixed_public_event_trigger_bindings import _spec
        from .qualified_zone_event_bindings import public_binding_from_spec

        # The declaration already groups all attacks on this defender and their planeswalkers.
        spec = _spec(
            ATTACKED_PLAYER_OR_WALKER_EVENT, ATTACKED_PLAYER_OR_WALKER_VARIANT, match["body"],
            DECLARATION_DRAW_TEMPLATE, "trigger-event-normalized-public-action",
            condition=attack_top_exile_condition(), capabilities=("trigger.event.normalized_public_action",),
        )
        return public_binding_from_spec(spec, binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent)
    fields = tuple(match[key].casefold() for key in ("prefix", "condition", "body"))
    if fields != (
        "whenever an opponent attacks with creatures",
        "two or more of those creatures are attacking you and/or planeswalkers you control",
        "draw a card.",
    ):
        return None
    from ..rules.defended_attack_draw import (
        DEFENDED_ATTACK_DRAW_CAPABILITY, DEFENDED_ATTACK_DRAW_VARIANT, defended_attack_draw_condition,
    )
    from ..rules.attacking_opponent_library_exile import ATTACKED_PLAYER_OR_WALKER_EVENT
    from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding
    from .fixed_public_event_trigger_bindings import _spec
    from .qualified_zone_event_bindings import public_binding_from_spec

    spec = _spec(
        ATTACKED_PLAYER_OR_WALKER_EVENT, DEFENDED_ATTACK_DRAW_VARIANT, match["body"],
        "fixed-defended-attack-draw-v1", "trigger-event-normalized-public-action",
        condition=defended_attack_draw_condition(), capabilities=(DEFENDED_ATTACK_DRAW_CAPABILITY,),
    )
    return public_binding_from_spec(spec, binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent)


def _controller_monarch_upkeep_binding(match, *, card_name, compile_binding):
    from .fixed_token_production_templates import oracle_reference_token_template
    from ..rules.monarch_capability_shapes import (
        CONTROLLER_MONARCH_UPKEEP_DEPENDENCIES, controller_monarch_upkeep_condition,
    )

    if (match["prefix"].casefold() != "at the beginning of each upkeep"
            or match["condition"].casefold() != "you're the monarch"
            or oracle_reference_token_template(match["body"]) is None):
        return None
    base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    if base is None or (base.event.value, base.active_zone, base.variant) != ("step.begin", "battlefield", "each upkeep"):
        return None
    return replace(
        base, public_condition=controller_monarch_upkeep_condition(),
        public_mechanic="trigger-event-normalized-public-action",
        public_template_id="fixed-controller-monarch-upkeep-oracle-token-v1",
        public_capabilities=(*base.public_capabilities, *CONTROLLER_MONARCH_UPKEEP_DEPENDENCIES),
    )


def _opponent_monarch_upkeep_binding(match, *, card_name, compile_binding):
    from .token_templates import fixed_token_creation_effect_template
    from ..rules.monarch_capability_shapes import (
        OPPONENT_MONARCH_UPKEEP_DEPENDENCIES, opponent_monarch_upkeep_condition,
    )

    if not native.matches_opponent_monarch_upkeep(match["prefix"].casefold(), match["condition"].casefold()):
        return None
    token = fixed_token_creation_effect_template(match["body"])
    if token is None or token.target_schema is not None or not native.single_ordinary_monarch_creature_token(token.effect):
        return None
    base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    if base is None or (base.event.value, base.active_zone, base.variant) != ("step.begin", "battlefield", "your upkeep"):
        return None
    return replace(base, public_condition=opponent_monarch_upkeep_condition(),
                   public_mechanic="trigger-event-normalized-public-action",
                   public_template_id="fixed-counter-opponent-monarch-upkeep-token-v1",
                   public_capabilities=(*base.public_capabilities, *OPPONENT_MONARCH_UPKEEP_DEPENDENCIES))


def _main_phase_source_entry_attack_binding(match, *, card_name, compile_binding, compile_source_binding):
    from ..extra_combat_model import main_phase_extra_combat_condition
    from ..rules.main_phase_combat_model import ENTRY_NEXT_ATTACK_UNTAP_CAPABILITY, MainPhaseCombatInstruction

    body = f"If {match['condition']}, {match['body']}"
    phase = native.main_phase_combat_material_version(" ".join(body.casefold().replace("’", "'").split()))
    if phase != MainPhaseCombatInstruction.ENTRY_COMBAT_THEN_MAIN_NEXT_ATTACK_UNTAP.value:
        return None
    unconditional = f"{match['prefix']}, {match['body']}"
    base = compile_binding(unconditional, card_name=card_name) or compile_source_binding(unconditional, card_name=card_name)
    if base is None or (base.event.value, base.active_zone) not in {
        ("permanent.enter.self", "battlefield"), ("enchantment.enter.self", "battlefield"),
    }:
        return None
    return replace(base, body=body, public_condition=main_phase_extra_combat_condition(),
                   public_mechanic="trigger-event-normalized-zone-change",
                   public_template_id="fixed-counter-own-main-entry-combat-and-next-attack-v1",
                   public_capabilities=(*base.public_capabilities, ENTRY_NEXT_ATTACK_UNTAP_CAPABILITY))


def _main_phase_landfall_combat_binding(match, *, card_name, compile_binding):
    from ..extra_combat_model import MAIN_PHASE_EXTRA_COMBAT_CAPABILITY, main_phase_extra_combat_condition

    prefix = match["prefix"]
    if (
        re.fullmatch(r"(?:Landfall\s+[—-]\s+)?Whenever a land you control enters", prefix, re.I) is None
        or match["condition"].casefold().replace("’", "'") != "it's your main phase"
        or " ".join(match["body"].split()).casefold().replace("’", "'") != (
            "there's an additional combat phase after this phase. "
            "at the beginning of that combat, untap all creatures you control."
        )
    ):
        return None
    base = compile_binding(f"{prefix}, {match['body']}", card_name=card_name)
    if base is None or (base.event.value, base.active_zone) != ("land.enter", "battlefield"):
        return None
    return replace(
        base,
        public_mechanic="trigger-event-normalized-zone-change",
        public_condition=main_phase_extra_combat_condition(),
        public_template_id="own-main-landfall-extra-combat-v1",
        public_active_zone="battlefield",
        public_capabilities=(*base.public_capabilities, MAIN_PHASE_EXTRA_COMBAT_CAPABILITY),
    )


def _madness_discard_binding(match):
    if (match["prefix"].casefold() != "whenever you discard a card"
            or match["condition"].casefold() != "it has madness"):
        return None
    from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding
    from .fixed_public_event_trigger_bindings import _spec, _all_conditions
    from .qualified_zone_event_bindings import public_binding_from_spec

    spec = _spec(
        "card.discarded",
        "controller_discards_madness_card",
        match["body"],
        "fixed-counter-public-zone-trigger-v1",
        "trigger-event-normalized-zone-change",
        condition=_all_conditions(
            {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
            {"field": "keywords", "op": "contains_any", "value": ["madness"]},
        ),
    )
    return public_binding_from_spec(
        spec, binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent,
    )


def _no_colored_mana_cast_binding(match, *, card_name, compile_binding):
    if (match["prefix"].casefold() != "whenever a player casts a spell"
            or match["condition"].casefold() != "no colored mana was spent to cast it"):
        return None
    base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    if base is None or base.event.value != "spell.cast":
        return None
    from ..rules.spell_cast_events import NO_COLORED_MANA_SPENT_FIELD
    from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding
    from .fixed_public_event_trigger_bindings import _spec
    from .qualified_zone_event_bindings import public_binding_from_spec

    spec = _spec(
        "spell.cast",
        "player_casts_no_colored_mana_spell",
        match["body"],
        "fixed-cast-event-counter-v1",
        "trigger-event-normalized-spell-cast",
        condition={"field": NO_COLORED_MANA_SPENT_FIELD, "op": "eq", "value": True},
    )
    return public_binding_from_spec(
        spec, binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent,
    )


def _attachment_death_subtype_binding(match, *, card_name, compile_binding):
    if match["prefix"].casefold() != "when enchanted creature dies":
        return None
    clause = re.fullmatch(
        r"that creature was (?P<article>a|an) (?P<subtype>[A-Za-z][A-Za-z'-]*)",
        match["condition"],
        re.IGNORECASE,
    )
    if clause is None:
        return None
    from ..creature_subtypes import canonical_creature_subtype

    subtype = canonical_creature_subtype(clause["subtype"])
    if subtype is None:
        return None
    expected_article = "an" if subtype[0] in "aeiou" else "a"
    if clause["article"].casefold() != expected_article:
        return None
    base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    if base is None or base.variant != "enchanted_creature_dies" or base.event_condition is None:
        return None
    condition = {
        "all": [
            base.event_condition,
            {"field": "subtypes", "op": "contains_any", "value": [subtype]},
        ]
    }
    return replace(base, public_condition=condition)


def _self_death_return_intervening_binding(match, *, card_name):
    blocking = native.native_death_blocking_draw(match.string)
    if blocking is not None:
        from ..permanent_event_state_model import PERMANENT_EVENT_STATE_PREFIX, STATE_QUALIFIED_ZONE_CAPABILITY
        from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding
        from .fixed_public_event_trigger_bindings import _spec
        from .qualified_zone_event_bindings import public_binding_from_spec

        spec = _spec(
            "creature.dies.self", "source_death_blocking_draw", match["body"],
            "source-death-blocking-draw-v1", "trigger-event-normalized-zone-change",
            condition={"all": [
                {"field": PERMANENT_EVENT_STATE_PREFIX + "version", "op": "eq", "value": 1},
                {"field": PERMANENT_EVENT_STATE_PREFIX + "blocking", "op": "eq", "value": blocking},
            ]},
            capabilities=(STATE_QUALIFIED_ZONE_CAPABILITY,),
        )
        return public_binding_from_spec(spec, binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent)

    from .event_card_return_templates import self_death_return_binding
    from ..rules.death_battlefield_return import COUNTERLESS_DEATH_RETURN_VARIANT
    from ..rules.entry_and_death_characteristics import DEATH_ENCHANTMENT_RETURN_VARIANT

    if match["condition"].casefold() in {"it was a creature", "it had no counters on it"}:
        death = self_death_return_binding(match.string, card_name=card_name)
        if death is not None and death.variant in {DEATH_ENCHANTMENT_RETURN_VARIANT, COUNTERLESS_DEATH_RETURN_VARIANT}:
            from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding
            from .qualified_zone_event_bindings import public_binding_from_spec

            return public_binding_from_spec(death, binding_type=FixedCounterTriggerBinding,
                                            event_type=FixedCounterTriggerEvent)


def _first_most_life_attack_binding(match, *, card_name):
    prefix = re.fullmatch(r"Whenever (?P<source>.+?) attacks for the first time each turn", match["prefix"], re.I)
    if (prefix is None or match["condition"].casefold().replace("’", "'") != (
            "it's attacking the player with the most life or tied for most life"
        ) or " ".join(match["body"].casefold().split()) != (
            "untap all attacking creatures. after this phase, there is an additional combat phase."
        )):
        return None
    from .fixed_public_event_trigger_bindings import _source_subject, _spec

    if not _source_subject(prefix["source"], card_name=card_name):
        return None
    from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding, FixedCounterTriggerEvent
    from .qualified_zone_event_bindings import public_binding_from_spec
    from ..rules.attacked_player_life import (
        MOST_LIFE_ATTACK_BINDING_TEMPLATE, MOST_LIFE_ATTACK_VARIANT, first_most_life_attack_condition,
    )
    from ..rules.qualified_attacks import FIRST_SOURCE_ATTACK_HISTORY_CAPABILITY

    spec = _spec(
        "creature.attacks", MOST_LIFE_ATTACK_VARIANT, match["body"], MOST_LIFE_ATTACK_BINDING_TEMPLATE,
        "trigger-event-normalized-public-action", condition=first_most_life_attack_condition(),
        capabilities=(FIRST_SOURCE_ATTACK_HISTORY_CAPABILITY,),
    )
    return public_binding_from_spec(spec, binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent)


def _grouped_opponent_attack_life_binding(match):
    if tuple(" ".join(match[key].casefold().split()) for key in ("prefix", "condition", "body")) != (
        "whenever a player attacks one of your opponents",
        "that opponent has more life than another of your opponents",
        "that attacking player draws a card and you put two +1/+1 counters on a creature you control.",
    ):
        return None
    from ..rules.attacked_player_life import (
        GROUPED_OPPONENT_ATTACK_LIFE_CAPABILITY, GROUPED_OPPONENT_ATTACK_LIFE_TEMPLATE,
        GROUPED_OPPONENT_ATTACK_LIFE_VARIANT, grouped_opponent_attack_life_condition,
    )
    from ..rules.attacking_opponent_library_exile import ATTACKED_PLAYER_OR_WALKER_EVENT
    from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding
    from .fixed_public_event_trigger_bindings import _spec
    from .qualified_zone_event_bindings import public_binding_from_spec

    spec = _spec(
        ATTACKED_PLAYER_OR_WALKER_EVENT, GROUPED_OPPONENT_ATTACK_LIFE_VARIANT, match["body"],
        GROUPED_OPPONENT_ATTACK_LIFE_TEMPLATE, "trigger-event-normalized-public-action",
        condition=grouped_opponent_attack_life_condition(), capabilities=(GROUPED_OPPONENT_ATTACK_LIFE_CAPABILITY,),
    )
    return public_binding_from_spec(spec, binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent)


def _intervening_attack_binding(match, *, card_name):
    first_attack = _first_most_life_attack_binding(match, card_name=card_name)
    return first_attack or _defended_attack_draw_binding(match) or _grouped_opponent_attack_life_binding(match)


def _counter_movement_intervening_binding(match, *, card_name):
    from .counter_movement_templates import departure_counter_transfer_binding
    if departure := departure_counter_transfer_binding(match.string):
        from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding
        from .qualified_zone_event_bindings import public_binding_from_spec
        return public_binding_from_spec(departure, binding_type=FixedCounterTriggerBinding,
                                        event_type=FixedCounterTriggerEvent)
    from .counter_movement_templates import source_counter_trigger_binding
    from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding

    counter_binding = source_counter_trigger_binding(
        match.string, card_name=card_name, binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent,
    )
    if counter_binding is not None:
        return counter_binding
    return None


def _loyalty_absence_binding(match):
    from .fixed_public_event_trigger_bindings import FixedPublicEventBindingSpec
    from .qualified_zone_event_bindings import public_binding_from_spec
    from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding
    from ..rules.loyalty_permission_programs import (
        LOYALTY_ABSENCE_DEPENDENCIES, LOYALTY_ABSENCE_MECHANIC, loyalty_absence_condition,
    )

    if (match["prefix"].casefold() != "at the beginning of your end step"
            or match["condition"].casefold().replace("’", "'")
            != "you didn't activate a loyalty ability of a planeswalker this turn"
            or match["body"].casefold() != "you lose 2 life."):
        return None
    return public_binding_from_spec(
        FixedPublicEventBindingSpec(
            event="step.begin", variant=LOYALTY_ABSENCE_MECHANIC, body=match["body"],
            template_id="your-end-step-no-planeswalker-loyalty-v1", mechanic="cr-603-handling-triggered-abilities",
            condition=loyalty_absence_condition(), capabilities=LOYALTY_ABSENCE_DEPENDENCIES,
        ),
        binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent,
    )


def _controller_step_hand_refill_binding(match, *, card_name, compile_binding):
    prefix = match["prefix"].casefold()
    if match["body"].casefold() != "draw cards equal to the difference.":
        return None
    from ..rules.controller_step_hand_refill import END_STEP_HAND_REFILL, UPKEEP_HAND_REFILL

    if prefix == "at the beginning of your end step":
        profile = END_STEP_HAND_REFILL
        schedule_ok = is_controller_end_step_schedule
    elif prefix == "at the beginning of your upkeep":
        profile = UPKEEP_HAND_REFILL
        schedule_ok = lambda cond: cond == {"all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "upkeep"},
        ]}
    else:
        return None
    threshold = re.fullmatch(
        rf"you have fewer than (?P<limit>{FIXED_COUNT_PATTERN}) (?P<cards>cards?) in hand",
        match["condition"], re.I,
    )
    if threshold is None:
        return None
    try:
        limit = fixed_number(threshold["limit"])
        condition = profile.hand_condition(limit)
    except ValueError:
        return None
    if (threshold["cards"].casefold() == "card") != (limit == 1):
        return None
    base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    if (base is None or (base.event.value, base.active_zone) != ("step.begin", "battlefield")
            or not schedule_ok(base.event_condition)):
        return None
    return replace(base, public_state_condition=condition)


def bind_public_intervening_trigger(match, *, card_name, compile_binding, compile_source_binding):
    from .attack_event_results import equipped_first_combat_intervening_binding

    if match["prefix"].casefold() == "whenever a creature an opponent controls dies":
        from .fixed_counter_trigger_nodes import _public_binding
        from .source_damage_death_bindings import source_damage_death_binding

        if death := source_damage_death_binding(match.string, card_name=card_name):
            return _public_binding(death)

    if equipped := equipped_first_combat_intervening_binding(match, card_name=card_name, compile_binding=compile_binding):
        return equipped
    if refill := _controller_step_hand_refill_binding(match, card_name=card_name, compile_binding=compile_binding):
        return refill
    if loyalty_absence := _loyalty_absence_binding(match):
        return loyalty_absence
    if attack := _intervening_attack_binding(match, card_name=card_name):
        return attack
    if match["condition"].casefold() == "you cast it from anywhere other than your hand":
        from .fixed_counter_trigger_nodes import _public_trigger_binding

        return _public_trigger_binding(match.string, card_name=card_name)
    if bearer := _other_ring_bearer_draw_binding(match, card_name=card_name, compile_binding=compile_binding):
        return bearer
    if off_turn := _opponent_off_turn_draw_binding(match, card_name=card_name, compile_binding=compile_binding):
        return off_turn
    if monarch := _controller_monarch_upkeep_binding(match, card_name=card_name, compile_binding=compile_binding):
        return monarch
    if opposing_monarch := _opponent_monarch_upkeep_binding(match, card_name=card_name, compile_binding=compile_binding):
        return opposing_monarch
    if entry_combat := _main_phase_source_entry_attack_binding(
        match, card_name=card_name, compile_binding=compile_binding, compile_source_binding=compile_source_binding,
    ):
        return entry_combat
    if land_combat := _main_phase_landfall_combat_binding(match, card_name=card_name, compile_binding=compile_binding):
        return land_combat
    if madness := _madness_discard_binding(match):
        return madness
    if no_colored := _no_colored_mana_cast_binding(match, card_name=card_name, compile_binding=compile_binding):
        return no_colored
    if death := _attachment_death_subtype_binding(match, card_name=card_name, compile_binding=compile_binding):
        return death
    if death := _self_death_return_intervening_binding(match, card_name=card_name):
        return death
    if death := _creature_death_negative_counter_binding(match, card_name=card_name, compile_binding=compile_binding):
        return death
    if counter_binding := _counter_movement_intervening_binding(match, card_name=card_name):
        return counter_binding
    if departure := _departure_fact_binding(match, card_name=card_name, compile_binding=compile_binding):
        return departure
    from .opposing_end_step_advantage_templates import opposing_end_step_advantage_binding
    from .upkeep_other_subtype import upkeep_other_subtype_binding

    if advantage := (opposing_end_step_advantage_binding(match) or upkeep_other_subtype_binding(match)):
        return advantage
    if match["condition"].casefold().replace("’", "'") == "it's attacking":
        from .fixed_counter_trigger_nodes import _public_trigger_binding

        if binding := _public_trigger_binding(match.string, card_name=card_name):
            return binding
    phase = _source_entered_end_step_phase_binding(
        match, card_name=card_name, compile_binding=compile_binding, compile_source_binding=compile_source_binding,
    )
    if phase is not None:
        return phase
    if older := _older_source_end_step_return_binding(match, card_name=card_name, compile_binding=compile_binding):
        return older
    if unpaid := _unpaid_creature_entry_binding(match, card_name=card_name):
        return unpaid
    if land := _opponent_other_land_arrival_binding(match):
        return land
    if advantage := _entrant_land_advantage_binding(match, card_name=card_name, compile_binding=compile_binding):
        return advantage
    if death := _opponent_death_toughness_binding(match, card_name=card_name, compile_binding=compile_binding):
        return death
    if counter_draw := _source_counter_upkeep_draw_binding(match, card_name=card_name, compile_binding=compile_binding):
        return counter_draw
    if blink := _counter_end_step_blink_binding(match, card_name=card_name, compile_binding=compile_binding):
        return blink
    if survival := _second_main_tapped_hand_entry_binding(match, card_name=card_name, compile_binding=compile_binding):
        return survival
    if tapped_draw := _tapped_draw_damage_binding(match, card_name=card_name, compile_binding=compile_binding):
        return tapped_draw
    if untapped_draw := _opponent_damage_untapped_draw_binding(match):
        return untapped_draw
    if entrant_names := _entrant_name_absence_binding(match, card_name=card_name, compile_binding=compile_binding):
        return entrant_names
    if combat_entry := _combat_damage_entry_binding(match, card_name=card_name, compile_binding=compile_binding):
        return combat_entry
    if (match["prefix"].casefold(), match["condition"].casefold(), match["body"].casefold()) == (
            "when you cast this spell", "you have fewer than seven cards in hand",
            "draw cards equal to the difference."):
        from ..rules.cast_hand_refill import CONDITION

        base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
        if base is not None and base.spell_subject is not None and base.spell_subject.source_spell:
            return replace(base, public_state_condition=CONDITION)
    if kicked := _kicked_source_cast_binding(match, card_name=card_name, compile_binding=compile_binding):
        return kicked
    if other_spell := _other_spell_self_cast_binding(match, card_name=card_name, compile_binding=compile_binding):
        return other_spell
    if named_creature := _named_creature_entry_binding(match, card_name=card_name, compile_source_binding=compile_source_binding):
        return named_creature
    attached_maximum = _attached_greatest_power_trigger_condition(match)
    if attached_maximum is not None:
        text = f"{match['prefix']}, {match['body']}"
        base = compile_binding(text, card_name=card_name) or compile_source_binding(text, card_name=card_name)
        if base is None or base.event.value != "permanent.enter.self" or base.active_zone != "battlefield":
            return None
        return replace(base, public_state_condition=attached_maximum)
    if match["condition"].casefold() == "no mana was spent to cast it":
        return _zero_mana_cast_counter_binding(match, card_name=card_name, compile_binding=compile_binding)
    if match["condition"].casefold() == "no mana was spent to cast that spell":
        return _zero_mana_cast_damage_binding(match, card_name=card_name, compile_binding=compile_binding)
    power = _DECLARED_POWER_CONDITION.fullmatch(match["condition"])
    if power is not None and _DECLARED_POWER_PREFIX.fullmatch(match["prefix"]) is not None:
        base = compile_binding(f"Whenever this creature attacks, {match['body']}", card_name=card_name)
        return None if base is None else replace(base, minimum_declared_attack_power=int(power["minimum"]))
    if match["prefix"].casefold() in {"when enchanted creature dies", "whenever equipped creature dies"}:
        subtype_match = re.fullmatch(r"it was (?:a|an) (?P<subtype>[A-Za-z]+)", match["condition"], re.I)
        subtype = canonical_creature_subtype(subtype_match["subtype"]) if subtype_match is not None else None
        if subtype is not None:
            base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
            if base is not None and base.event.value == "creature.dies":
                return replace(
                    base,
                    public_condition={"all": [
                        base.public_condition,
                        {"field": "subtypes", "op": "contains_any", "value": [subtype]},
                    ]},
                )
        return None
    if match["condition"].casefold() == "this card is in your graveyard":
        return _graveyard_source_intervening_binding(match, card_name=card_name, compile_binding=compile_binding)
    if match["prefix"].casefold() == "when enchanted creature dies":
        subtype_match = re.fullmatch(r"that creature was an? (?P<subtype>[A-Za-z][A-Za-z'-]*)", match["condition"], re.I)
        subtype = canonical_creature_subtype(subtype_match["subtype"]) if subtype_match else None
        if subtype is not None:
            from ..attachment_source_return_model import compile_attachment_source_return_body
            from ..rules.attachment_source_return import attachment_death_subtype_condition

            if compile_attachment_source_return_body(match["body"]) is not None:
                base = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
                if base is not None and base.variant == "enchanted_creature_dies":
                    return replace(base, public_condition=attachment_death_subtype_condition(subtype.casefold()))
    return _bind_public_state_trigger(
        match, card_name=card_name, compile_binding=compile_binding, compile_source_binding=compile_source_binding,
    )


def _bind_public_state_trigger(match, *, card_name, compile_binding, compile_source_binding):
    # "it" refers to the turned-face-up permanent, not the trigger source.
    if (match["prefix"].casefold() == "whenever a permanent you control is turned face up"
            and match["condition"].replace("’", "'").casefold() == "it's a creature"):
        return None
    token_absence = _each_upkeep_creature_token_absence(match['prefix'], match['condition'])
    keyword_absence = _controller_end_step_creature_keyword_absence(match['prefix'], match['condition'])
    death_absence = _death_keyword_absence(match['prefix'], match['condition'])
    artifact_maximum = (
        match["prefix"].casefold() == "at the beginning of your upkeep"
        and match["condition"].casefold() ==
        "you control the artifact with the greatest mana value or tied for the greatest mana value"
        and match["body"].casefold().rstrip(".") == "draw a card"
    )
    condition = (
        (greatest_artifact_mana_value_condition() if artifact_maximum else None)
        or upkeep_hand_condition(match['condition']) or token_absence or keyword_absence or death_absence
        or greatest_creature_power_control_condition(match['condition'])
        or opponent_creature_threshold_condition(match["condition"])
        or fixed_public_state_condition(match['condition'], source_name=card_name or 'This source')
    )
    if condition is None:
        return None
    is_counter_flip = (
        isinstance(condition, FixedPublicStateConditionSpec)
        and condition.kind is FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST
        and match["prefix"].casefold() in {"at the beginning of the end step", "at the beginning of each end step"}
        and match["body"].casefold().rstrip(".") == "you may flip it"
    )
    is_zero_counter_return = (
        isinstance(condition, FixedPublicStateConditionSpec)
        and condition.kind is FixedPublicStateConditionKind.SOURCE_COUNTER_AT_MOST
        and condition.amount == 0
        and match["prefix"].casefold() == "at the beginning of your upkeep"
        and re.fullmatch(r"return it to its owner['’]s hand\.?", match["body"], re.I) is not None
    )
    from .optional_effect_templates import is_opposing_graveyard_quest_text

    graveyard_quest = is_opposing_graveyard_quest_text(match, condition)
    if not is_counter_flip and not is_zero_counter_return and not graveyard_quest and isinstance(condition, FixedPublicStateConditionSpec) and any(leaf.kind in {
        FixedPublicStateConditionKind.SOURCE_ENTERED_THIS_TURN,
        FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST,
        FixedPublicStateConditionKind.SOURCE_COUNTER_AT_MOST,
        FixedPublicStateConditionKind.ATTACHED_MATCHES_QUERY,
    } for leaf in condition.leaf_conditions()):
        return None
    body = match["body"]
    if (match["condition"].casefold() == "this permanent is an enchantment"
            and body.casefold().startswith("it becomes a ")):
        body = "This permanent " + body[3:]
    elif (match["condition"].casefold() == "this permanent is a creature"
            and re.fullmatch(r"it becomes an enchantment\.?", body, re.I)):
        body = "This permanent becomes an enchantment."
    elif (isinstance(condition, FixedPublicStateConditionSpec)
            and condition.kind is FixedPublicStateConditionKind.SOURCE_COUNTER_AT_MOST
            and condition.amount == 0
            and re.fullmatch(r"return it to its owner['’]s hand\.?", body, re.I)):
        source_noun = re.match(
            r"this (artifact|battle|creature|enchantment|equipment|land|permanent|planeswalker|token)\b",
            match["condition"], re.I,
        )
        if source_noun is not None:
            body = f"return this {source_noun.group(1).casefold()} to its owner's hand."
    if (
        isinstance(condition, FixedPublicStateConditionSpec)
        and condition.fact is FixedPublicStateFact.CONTROLLER_BELOW_STARTING_LIFE
        and re.fullmatch(r"it becomes equal to your starting life total\.?", body, re.I)
    ):
        body = "Your life total becomes equal to your starting life total."
    text = f"{match['prefix']}, {body}"
    base = compile_binding(text, card_name=card_name) or compile_source_binding(text, card_name=card_name)
    if base is None or base.public_state_condition is not None:
        return None
    if isinstance(condition, FixedPublicStateConditionSpec) and (
        condition.fact in GREATEST_CREATURE_POWER_FACTS and base.active_zone != 'battlefield'
    ):
        return None
    if (isinstance(condition, FixedPublicStateConditionSpec)
            and condition.fact is FixedPublicStateFact.OPPONENT_CREATURE_COUNT_MAXIMUM
            and ((base.active_zone, base.event.value, base.variant) != ("battlefield", "step.begin", "your upkeep")
                 or opponent_threshold_search_body(body) is None)):
        return None
    if token_absence is not None and (base.active_zone != 'battlefield' or base.event is not FixedCounterTriggerEvent.STEP_BEGIN):
        return None
    if isinstance(condition, UpkeepParticipantHandCondition) and (
        base.active_zone != 'battlefield' or base.event is not FixedCounterTriggerEvent.STEP_BEGIN
        or not is_upkeep_participant_schedule(base.event_condition)
    ):
        return None
    if keyword_absence is not None and (
        base.active_zone != 'battlefield' or base.event is not FixedCounterTriggerEvent.STEP_BEGIN
        or not is_controller_end_step_schedule(base.event_condition)
    ):
        return None
    if death_absence is not None and (
        base.active_zone != 'battlefield' or base.event is not FixedCounterTriggerEvent.CREATURE_DIES
        or base.event_condition != death_absence.occurrence_condition()
    ):
        return None
    return replace(base, public_state_condition=condition)


def public_state_source_self_trigger_spec(material_line, *, card_name):
    """Parse source-self zone forms accepted by typed intervening-if."""
    from ..rules.source_references import SourceReferenceSpec
    from .public_event_binding_spec import public_event_binding

    subjects = (
        r"this (?:artifact|Aura|card|creature|enchantment|Equipment|land|permanent)"
    )
    if card_name:
        subjects = rf"(?:{subjects}|{SourceReferenceSpec(card_name).regex_pattern})"
    match = re.fullmatch(
        rf"(?:When|Whenever) {subjects} (?P<event>enters|dies), "
        r"(?P<body>.+)",
        material_line,
        re.IGNORECASE,
    )
    if match is None:
        return None
    event = match.group("event").casefold()
    return public_event_binding(
        (
            FixedCounterTriggerEvent.SOURCE_VEHICLE_DIES.value
            if event == "dies"
            else FixedCounterTriggerEvent.SOURCE_VEHICLE_ENTER.value
        ),
        f"public_state_source_{event}", match.group("body"),
        "fixed-counter-public-state-source-zone-trigger-v1", "trigger-event-normalized-zone-change",
    )


def public_trigger_condition_capabilities(condition: PublicTriggerCondition | None, *, binding=None) -> tuple[str, ...]:
    if condition is None:
        return ()
    from ..rules.linked_exile_return_shapes import COUNTER_END_STEP_BLINK_CAPABILITY

    if is_counter_end_step_blink_binding(binding):
        return FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY, COUNTER_END_STEP_BLINK_CAPABILITY, "target.revalidate_resolution"
    if isinstance(condition, UpkeepParticipantHandCondition):
        return (FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY, SCHEDULED_PLAYER_CAPABILITY, UPKEEP_HAND_COUNT_CAPABILITY)
    if isinstance(condition, AttachedGreatestPowerCondition):
        return ATTACHED_GREATEST_POWER_CAPABILITIES
    if isinstance(condition, NamedCreatureEntryCondition):
        return NAMED_CREATURE_ENTRY_CAPABILITIES
    if isinstance(condition, (ControllerCreatureKeywordAbsence, DeathKeywordAbsence)):
        return (FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY,)
    if condition.fact is FixedPublicStateFact.CONTROLS_A_GREATEST_MANA_VALUE_ARTIFACT:
        return greatest_artifact_mana_value_condition_dependencies(condition.to_dict())
    if condition.fact in GREATEST_CREATURE_POWER_FACTS:
        return (FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY,
                *greatest_creature_power_condition_dependencies(condition.to_dict()))
    if condition.fact is FixedPublicStateFact.UNIQUE_PLAYER_MAXIMUM:
        from ..player_maximum_model import PLAYER_MAXIMUM_CAPABILITY
        return (FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY,PLAYER_MAXIMUM_CAPABILITY)
    if condition.fact is FixedPublicStateFact.OPPONENT_CREATURE_COUNT_MAXIMUM:
        from ..player_maximum_model import OPPONENT_CREATURE_THRESHOLD_CAPABILITY

        return FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY, OPPONENT_CREATURE_THRESHOLD_CAPABILITY
    if condition.fact is FixedPublicStateFact.OPPONENT_HAS_GREATER_METRIC:
        from ..player_maximum_model import OPPONENT_MORE_METRIC_CAPABILITY
        return (FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY,OPPONENT_MORE_METRIC_CAPABILITY)
    if condition.kind is FixedPublicStateConditionKind.CONTROLLER_CREATURE_NUMERIC_EXISTS:
        return (FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY, 'condition.creature.fixed_numeric_exists')
    if condition.kind is FixedPublicStateConditionKind.SOURCE_ENTERED_BEFORE_THIS_TURN:
        from ..rules.event_subscriptions import OLDER_SOURCE_END_STEP_RETURN_CAPABILITY

        return FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY, OLDER_SOURCE_END_STEP_RETURN_CAPABILITY
    from ..initiative_model import dungeon_condition_dependencies
    query_capabilities = {
        capability
        for leaf in condition.leaf_conditions()
        for capability in nonowner_control_quantity_capabilities(leaf.quantity)
    }
    if any(leaf.fact is FixedPublicStateFact.CONTROLLER_CONTROLS_OWN_COMMANDER
           for leaf in condition.leaf_conditions()):
        query_capabilities.add('state_query.commander.designation')
    return (FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY, *dungeon_condition_dependencies(condition),
            *sorted(query_capabilities))

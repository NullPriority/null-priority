from __future__ import annotations

"""Closed public characteristic predicates over normalized zone occurrences."""

from . import regex_working_set as re
from dataclasses import dataclass
from typing import Any, Mapping

from ..rules.source_references import SourceReferenceSpec
from ..target_numeric import TargetNumericCharacteristic, TargetNumericComparison
from .direct_target import DirectPermanentTargetSpec, direct_permanent_target_spec
from .public_event_binding_spec import (
    FixedPublicEventBindingSpec, public_event_binding, public_event_source_subject,
)
from ..object_predicate import PermanentStatePredicateSpec


QUALIFIED_ZONE_CAPABILITY = "trigger.event.qualified_zone_change"
COUNTER_QUALIFIED_ZONE_CAPABILITY = "trigger.event.counter_qualified_zone_change"
QUALIFIED_ZONE_VARIANT = "qualified_public_zone_query"
ATTACHED_PLAYER_CREATURE_ENTRY_VARIANT = "attached_player_controls_entering_creature"
_NONCREATURE_HAND_RETURN = re.compile(
    r"Whenever a noncreature permanent is returned to hand, (?P<body>draw a card\.)", re.IGNORECASE,
)
_BATTLEFIELD_CREATURE_EXILE = re.compile(
    r"Whenever a creature is exiled from the battlefield, (?P<body>.+)", re.IGNORECASE,
)


def noncreature_hand_return_condition():
    return {"all": [
        {"field": "to", "op": "eq", "value": "hand"},
        {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
    ]}


def _noncreature_hand_return_binding(material_line):
    match = _NONCREATURE_HAND_RETURN.fullmatch(material_line)
    if match is None:
        return None
    return FixedPublicEventBindingSpec(
        event="permanent.leave", variant=QUALIFIED_ZONE_VARIANT, body=match["body"],
        template_id="fixed-counter-public-zone-trigger-v1", mechanic="trigger-event-normalized-zone-change",
        condition=noncreature_hand_return_condition(), capabilities=(QUALIFIED_ZONE_CAPABILITY,),
    )


def attached_player_creature_entry_binding_spec(
    material_line: str, *, card_name: str | None = None,
) -> FixedPublicEventBindingSpec | None:
    del card_name
    match = re.fullmatch(
        r"Whenever a creature enchanted player controls enters, (?P<body>.+)",
        material_line, re.IGNORECASE,
    )
    if match is None:
        return None
    return FixedPublicEventBindingSpec(
        event="creature.enter",
        variant=ATTACHED_PLAYER_CREATURE_ENTRY_VARIANT,
        body=match["body"],
        template_id="fixed-counter-public-zone-trigger-v1",
        mechanic="trigger-event-normalized-zone-change",
        condition={"field": "source_attached_player", "op": "eq", "value": "$context.controller"},
        capabilities=("attachment.reference.current_or_lki",),
    )


_ZONE_EVENT = re.compile(
    r"^(?:When|Whenever) (?P<subject>.+?) "
    r"(?P<verb>enters(?: from (?:a|your) graveyard)?|dies|leaves the battlefield|"
    r"is put into (?:a|your) graveyard from the battlefield), (?P<body>.+)$",
    re.IGNORECASE,
)


@dataclass(frozen=True,slots=True)
class QualifiedZoneStateSubject:
    characteristic_subject: DirectPermanentTargetSpec
    state_predicate: PermanentStatePredicateSpec

    def __getattr__(self,name):return getattr(self.characteristic_subject,name)


def _all(conditions: list[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    return conditions[0] if len(conditions) == 1 else {"all": conditions} if conditions else None


def _field(field: str, op: str, value: Any) -> Mapping[str, Any]:
    return {"field": field, "op": op, "value": value}


def _subject_query(target: str,*,allow_event_state=False) -> tuple[DirectPermanentTargetSpec, bool | None] | None:
    """Normalize closed Oracle subject order into the shared query grammar."""

    state_match=re.fullmatch(r'(?P<head>(?:another )?target) (?P<state>equipped|enchanted|modified|attacking|blocking|monstrous) (?P<body>creature.+|creature)',target,re.I) if allow_event_state else None
    if state_match is not None:target=state_match['head']+' '+state_match['body']
    token = re.fullmatch(r"(?P<head>(?:another )?target) (?P<token>nontoken|token) (?P<body>.+)", target, re.IGNORECASE)
    if token is not None:
        target = token.group("head") + " " + token.group("body")
    spec = direct_permanent_target_spec(target)
    if spec is None:
        qualified = re.fullmatch(r"(?P<head>.+?) (?P<relation>you control|you don't control|an opponent controls)(?P<tail> with .+| without .+)", target, re.IGNORECASE)
        if qualified is not None:
            spec = direct_permanent_target_spec(qualified.group("head") + qualified.group("tail") + " " + qualified.group("relation"))
    if spec is not None and token is not None:
        if spec.token is not None:
            return None
    if spec is not None and state_match is not None:
        if spec.state_predicate is not None or spec.combat_state is not None:return None
        spec=QualifiedZoneStateSubject(spec,PermanentStatePredicateSpec(**{state_match['state'].casefold():True}))
    # Nontoken is already a closed normalized-event fact, but is intentionally
    # outside the narrower direct-target schema. Do not widen targeting here.
    return (spec, token.group("token").casefold() == "token" if token is not None else None) if spec is not None else None


def _subject_condition(spec: DirectPermanentTargetSpec) -> Mapping[str, Any] | None:
    conditions: list[Mapping[str, Any]] = []
    for prefix in ("types", "subtypes", "supertypes", "colors", "keywords"):
        any_values = getattr(spec, prefix + "_any", ())
        all_values = getattr(spec, prefix + "_all", ())
        none_values = getattr(spec, prefix + "_none", ())
        if any_values:
            conditions.append(_field(prefix, "contains_any", list(any_values)))
        conditions.extend(_field(prefix, "contains_any", [value]) for value in all_values)
        if none_values:
            conditions.append({"not": _field(prefix, "contains_any", list(none_values))})
    if spec.colorless is not None:
        empty = _field("colors", "eq", [])
        conditions.append(empty if spec.colorless else {"not": empty})
    if spec.token is not None:
        conditions.append(_field("token", "eq", spec.token))
    if spec.controller_relation != "any":
        conditions.append(_field("controller", "eq" if spec.controller_relation == "you" else "ne", "$source.controller"))
    if spec.source_exclusion:
        conditions.append(_field("card", "ne", "$source.ref"))
    if spec.state_predicate is not None:
        state=spec.state_predicate
        if state.counter_name is not None:
            conditions.append(_field("counter_names", "contains_any", [state.counter_name]))
        from ..permanent_event_state_model import PERMANENT_EVENT_STATE_PREFIX
        names=('tapped','attacking','blocking','enchanted','equipped','modified','monstrous')
        if any(getattr(state,name) is not None for name in names):
            conditions.append(_field(PERMANENT_EVENT_STATE_PREFIX+'version','eq',1))
            conditions.extend(_field(PERMANENT_EVENT_STATE_PREFIX+name,'eq',getattr(state,name))
                for name in names if getattr(state,name) is not None)
    for value, op in ((spec.mana_value_min, "gte"), (spec.mana_value_max, "lte"), (spec.mana_value_equal, "eq")):
        if value is not None:
            conditions.append(_field("mana_value", op, value))
    numeric = spec.numeric_characteristic
    if numeric is not None:
        fields = ("power", "toughness") if numeric.characteristic is TargetNumericCharacteristic.POWER_OR_TOUGHNESS else (numeric.characteristic.value,)
        comparisons = [_field(field, "gte" if numeric.comparison is TargetNumericComparison.AT_LEAST else "lte", numeric.value) for field in fields]
        conditions.append({"any": comparisons} if len(comparisons) > 1 else comparisons[0])
    return _all(conditions)


def _source_or_controlled_nontoken_historic_entry_spec(
    material_line: str, *, card_name: str | None,
) -> FixedPublicEventBindingSpec | None:
    match = re.fullmatch(
        r"Whenever (?P<source>.+?) or another nontoken historic permanent you control enters, (?P<body>.+)",
        material_line, re.IGNORECASE,
    )
    if match is None or not public_event_source_subject(match["source"], card_name=card_name):
        return None
    historic = {"any": [
        {"field": "types", "op": "contains_any", "value": ["artifact"]},
        {"field": "supertypes", "op": "contains_any", "value": ["legendary"]},
        {"field": "subtypes", "op": "contains_any", "value": ["saga"]},
    ]}
    condition = {"any": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"all": [
            {"field": "card", "op": "ne", "value": "$source.ref"},
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "token", "op": "eq", "value": False},
            historic,
        ]},
    ]}
    return public_event_binding(
        "permanent.enter", "source_or_controlled_nontoken_historic_entry", match["body"],
        "fixed-counter-permanent-entry-trigger-v1", "trigger-event-normalized-zone-change",
        condition=condition,
    )


def qualified_public_zone_event_binding_spec(
    material_line: str, *, card_name: str | None = None,
) -> FixedPublicEventBindingSpec | None:
    """Compile only single-object public entry/departure subscriptions.

    This is not targeting: the shared characteristic parser supplies predicates,
    while the existing event-condition owner evaluates sealed occurrence facts.
    Existing productions retain precedence and serialized descriptors.
    """

    if historic_entry := _source_or_controlled_nontoken_historic_entry_spec(
        material_line, card_name=card_name,
    ):
        return historic_entry
    if return_to_hand := _noncreature_hand_return_binding(material_line):
        return return_to_hand
    if exile := _BATTLEFIELD_CREATURE_EXILE.fullmatch(material_line):
        return FixedPublicEventBindingSpec(
            event="permanent.leave", variant=QUALIFIED_ZONE_VARIANT, body=exile["body"],
            template_id="fixed-counter-public-zone-trigger-v1", mechanic="trigger-event-normalized-zone-change",
            condition={"all": [_field("types", "contains_any", ["creature"]), _field("to", "eq", "exile")]},
            capabilities=(QUALIFIED_ZONE_CAPABILITY,),
        )
    if controlled_union := _controlled_nontoken_entry_union_spec(material_line):
        return controlled_union
    match = _ZONE_EVENT.fullmatch(material_line)
    if match is None:
        return None
    subject = match.group("subject")
    source_union = False
    union = re.fullmatch(r"(?P<self>.+?) or another (?P<other>.+)", subject, re.IGNORECASE)
    if union is not None:
        self_subject = union.group("self")
        if not (re.fullmatch(r"this (?:artifact|creature|enchantment|land|permanent)", self_subject, re.IGNORECASE)
                or (card_name and SourceReferenceSpec(card_name).matches(self_subject))):
            return None
        subject = "another " + union.group("other")
        source_union = True
    verb = match.group("verb").casefold()
    any_graveyard_entry = verb == "enters from a graveyard"
    if any_graveyard_entry and not (source_union and subject.casefold() == "another permanent"):
        return None
    article = re.fullmatch(r"(?P<article>a|an|another) (?P<query>.+)", subject, re.IGNORECASE)
    if article is None:
        return None
    target = ("another target " if article.group("article").casefold() == "another" else "target ") + article.group("query")
    query = _subject_query(target,allow_event_state=True)
    if query is None:
        return None
    spec, token = query
    state = spec.state_predicate
    if state is not None and (
        state.counter_name is not None and state.minimum_counter_count != 1
        or state.entered_this_turn or state.minimum_total_counter_count is not None
    ):
        return None
    if any((spec.commander, spec.combat_state,
                           spec.damage_history, spec.color_count_min, spec.color_count_equal)):
        return None
    if spec.numeric_characteristic and spec.numeric_characteristic.characteristic is TargetNumericCharacteristic.TOTAL_POWER_AND_TOUGHNESS:
        return None
    condition = _subject_condition(spec)
    if token is not None:
        condition = _all([value for value in (condition, _field("token", "eq", token)) if value is not None])
    if source_union:
        condition = {"any": [_field("card", "eq", "$source.ref"), condition]}
    if "your graveyard" in verb:
        condition = _all([value for value in (condition, _field("owner", "eq", "$source.controller")) if value is not None])
    if any_graveyard_entry or verb == "enters from your graveyard":
        condition = _all([condition, _field("from", "eq", "graveyard")])
    # Retain the established subtype-only dies domain. Explicit noncreature
    # permanent types (for example creature-or-planeswalker) use graveyard facts.
    creature_only = "creature" in spec.types_all or spec.types_any == ("creature",) or (bool(spec.subtypes_any) and not (spec.types_any or spec.types_all))
    event = ("permanent.enter" if verb.startswith("enters") else "permanent.leave" if verb == "leaves the battlefield"
             else "creature.dies" if verb == "dies" and creature_only else "permanent.graveyard")
    return FixedPublicEventBindingSpec(
        event=event, variant=QUALIFIED_ZONE_VARIANT, body=match.group("body"),
        template_id="fixed-counter-public-zone-trigger-v1",
        mechanic="trigger-event-normalized-zone-change", condition=condition,
        capabilities=(QUALIFIED_ZONE_CAPABILITY,
            *((COUNTER_QUALIFIED_ZONE_CAPABILITY,) if state is not None and state.counter_name is not None else ()),
            *(('trigger.event.state_qualified_zone_change',) if state is not None and any(
                getattr(state,name) is not None for name in ('tapped','attacking','blocking','enchanted','equipped','modified','monstrous')) else ())),
    )


def public_binding_from_spec(spec, *, binding_type, event_type):
    """Adapt the one public subscription value to the existing trigger model."""

    if spec is None:
        return None
    return binding_type(
        event=event_type(spec.event), variant=spec.variant, body=spec.body,
        public_condition=spec.condition, public_active_zone=spec.active_zone,
        public_mechanic=spec.mechanic, public_template_id=spec.template_id,
        public_capabilities=spec.capabilities,
    )


_CONTROLLED_NONTOKEN_ENTRY_UNION = re.compile(
    r"Whenever another nontoken artifact creature or Vehicle "
    r"(?:you control enters(?: the battlefield)?|enters(?: the battlefield)? under your control)",
    re.IGNORECASE,
)


def _controlled_nontoken_entry_union_spec(material_line: str) -> FixedPublicEventBindingSpec | None:
    trigger, separator, result = material_line.partition(", ")
    if not separator or _CONTROLLED_NONTOKEN_ENTRY_UNION.fullmatch(trigger) is None or result.casefold() != "draw a card.":
        return None
    condition = {"all": [
        _field("card", "ne", "$source.ref"),
        _field("controller", "eq", "$source.controller"),
        _field("token", "eq", False),
        {"any": [
            {"all": [_field("types", "contains_any", [kind]) for kind in ("artifact", "creature")]},
            _field("subtypes", "contains_any", ["vehicle"]),
        ]},
    ]}
    return public_event_binding(
        "permanent.enter", QUALIFIED_ZONE_VARIANT, result,
        "fixed-counter-public-zone-trigger-v1", "trigger-event-normalized-zone-change",
        condition=condition, capabilities=(QUALIFIED_ZONE_CAPABILITY,),
    )

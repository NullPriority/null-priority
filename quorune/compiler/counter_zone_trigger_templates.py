from __future__ import annotations

"""Recognize closed battlefield entry and departure trigger subjects."""

from . import regex_working_set as re
from .source_self_effect_templates import named_source_union_candidate
from ..rules.source_references import SourceReferenceSpec

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding


_ZONE_CHANGE_TRIGGER = re.compile(
    r"^Whenever "
    r"(?:this (?P<this_kind>artifact|creature|enchantment|permanent) or )?"
    r"(?P<article>another|a|an) "
    r"(?:(?P<token>nontoken|token) )?"
    r"(?P<kind>artifact|creature|enchantment|permanent)"
    r"(?: (?P<relation>you control|an opponent controls|you don't control))? "
    r"(?P<transition>enters|dies)(?P<turn> during your turn)?, (?P<body>.+)$",
    re.IGNORECASE,
)


def _source_graveyard_alias(material_line: str, card_name: str | None) -> FixedCounterTriggerBinding | None:
    """Resolve a self descriptor or a CR 201.5c short name only in the trigger head."""
    from .fixed_public_event_trigger_bindings import _NAMED_SOURCE_GRAVEYARD, _named_source_graveyard_spec
    from .fixed_counter_trigger_nodes import _public_binding, _source_event_trigger_binding

    if _NAMED_SOURCE_GRAVEYARD.fullmatch(material_line) is None:
        return None
    equipment = "When this Equipment "
    if material_line.startswith(equipment):
        return _source_event_trigger_binding("When this artifact " + material_line[len(equipment):])
    if card_name and (short := SourceReferenceSpec(card_name).shortened_name):
        return _public_binding(_named_source_graveyard_spec(material_line, card_name=short))
    return None


def _hand_return_binding(material_line: str) -> FixedCounterTriggerBinding | None:
    match = re.fullmatch(
        r"Whenever (?:(?P<owned>a permanent is returned to your hand)|"
        r"another nonland permanent you control is returned to its owner['’]s hand), (?P<body>.+)",
        material_line, re.IGNORECASE,
    )
    if match is None:
        return None
    from .fixed_counter_trigger_nodes import _public_binding
    from .fixed_public_event_trigger_bindings import _all_conditions, _eq, _has, _ne, _zone_spec
    from .qualified_zone_event_bindings import QUALIFIED_ZONE_CAPABILITY, QUALIFIED_ZONE_VARIANT

    # The destination hand belongs to the owner. Control and types are
    # battlefield facts from immediately before the committed departure.
    subject = (_eq("owner", "$source.controller"),) if match["owned"] else (
        _eq("previous_controller", "$source.controller"),
        _ne("card", "$source.ref"),
        {"not": _has("types", "land")},
    )
    return _public_binding(_zone_spec(
        "permanent.leave", QUALIFIED_ZONE_VARIANT, match["body"],
        condition=_all_conditions(_eq("from", "battlefield"), _eq("to", "hand"), *subject),
        capabilities=(QUALIFIED_ZONE_CAPABILITY,),
    ))


def _zone_change_trigger_binding(
    material_line: str,
    *,
    card_name: str | None = None,
) -> FixedCounterTriggerBinding | None:
    from .fixed_counter_trigger_nodes import (
        FixedCounterTriggerBinding, FixedCounterTriggerEvent, FixedCounterZoneController,
        FixedCounterZoneSubject, _SUBTYPE_ENTRY_TRIGGER, _ZONE_SUBJECT_TYPES,
    )

    if material_line.startswith("When "):
        return _source_graveyard_alias(material_line, card_name)
    if " is returned to " in material_line.casefold() and (returned := _hand_return_binding(material_line)):
        return returned
    normalized_line = material_line
    if card_name and named_source_union_candidate(material_line):
        named_source = re.match(
            rf"^Whenever {re.escape(card_name)} or another "
            r"(?P<subject>[A-Za-z][A-Za-z'-]*)\b",
            material_line,
            re.IGNORECASE,
        )
        if named_source is not None:
            subject = named_source.group("subject")
            source_kind = (
                subject
                if subject.casefold() in _ZONE_SUBJECT_TYPES - {"land"}
                else "permanent"
            )
            normalized_line = (
                f"Whenever this {source_kind} or another {subject}"
                + material_line[named_source.end() :]
            )
    match = _ZONE_CHANGE_TRIGGER.fullmatch(normalized_line)
    if match is None:
        subtype_match = _SUBTYPE_ENTRY_TRIGGER.fullmatch(normalized_line)
        if subtype_match is None:
            return None
        article = subtype_match.group("article").casefold()
        subtype = subtype_match.group("subtype").casefold()
        expected_article = "an" if subtype[0] in "aeiou" else "a"
        if (
            subtype in _ZONE_SUBJECT_TYPES
            or article not in {"another", expected_article}
        ):
            return None
        this_source = subtype_match.group("this_source")
        if this_source is not None and article != "another":
            return None
        relation = str(subtype_match.group("relation") or "").casefold()
        controller = {
            "": FixedCounterZoneController.ANY,
            "you control": FixedCounterZoneController.SOURCE,
            "an opponent controls": FixedCounterZoneController.OPPONENT,
            "you don't control": FixedCounterZoneController.OPPONENT,
        }[relation]
        subject = FixedCounterZoneSubject(
            permanent_type="permanent",
            controller=controller,
            exclude_source=(article == "another" and this_source is None),
            subtype=subtype,
            include_source=this_source is not None,
        )
        return FixedCounterTriggerBinding(
            event=FixedCounterTriggerEvent.PERMANENT_ENTER,
            variant=subject.variant,
            body=subtype_match.group("body"),
            zone_subject=subject,
        )
    article = match.group("article").casefold()
    kind = match.group("kind").casefold()
    expected_article = (
        "an" if kind in {"artifact", "enchantment"} else "a"
    )
    if article not in {"another", expected_article}:
        return None
    this_kind = match.group("this_kind")
    if this_kind is not None and (
        article != "another" or this_kind.casefold() != kind
    ):
        return None
    transition = match.group("transition").casefold()
    if transition == "dies" and kind != "creature":
        return None
    relation = str(match.group("relation") or "").casefold()
    controller = {
        "": FixedCounterZoneController.ANY,
        "you control": FixedCounterZoneController.SOURCE,
        "an opponent controls": FixedCounterZoneController.OPPONENT,
        "you don't control": FixedCounterZoneController.OPPONENT,
    }[relation]
    token_text = match.group("token")
    token = (
        None
        if token_text is None
        else token_text.casefold() == "token"
    )
    subject = FixedCounterZoneSubject(
        permanent_type=kind,
        controller=controller,
        exclude_source=article == "another" and this_kind is None,
        token=token,
    )
    event = (
        FixedCounterTriggerEvent.CREATURE_DIES
        if transition == "dies"
        else {
            "permanent": FixedCounterTriggerEvent.PERMANENT_ENTER,
            "artifact": FixedCounterTriggerEvent.ARTIFACT_ENTER,
            "creature": FixedCounterTriggerEvent.CREATURE_ENTER,
            "enchantment": FixedCounterTriggerEvent.ENCHANTMENT_ENTER,
        }[kind]
    )
    if match.group("turn") is not None:
        if transition != "dies" or subject.controller is not FixedCounterZoneController.ANY or subject.token is not None:
            return None
        from .fixed_public_event_trigger_bindings import _spec, _all_conditions
        from .qualified_zone_event_bindings import public_binding_from_spec

        spec = _spec(
            event.value, f"{subject.variant}_controller_turn", match.group("body"),
            "fixed-counter-public-zone-trigger-v1", "trigger-event-normalized-zone-change",
            condition=_all_conditions(
                {"field": "card", "op": "ne", "value": "$source.ref"} if subject.exclude_source else None,
                {"field": "source_controller_is_active_player", "op": "eq", "value": True},
            ),
        )
        return public_binding_from_spec(
            spec, binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent,
        )
    return FixedCounterTriggerBinding(
        event=event,
        variant=subject.variant,
        body=match.group("body"),
        zone_subject=subject,
    )

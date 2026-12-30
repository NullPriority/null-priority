"""Neutral compiler templates for ETB opposing-hand exile until LTB.

Covers both classic linked two-trigger abilities (CR 607.2a) and modern
single-duration abilities (CR 610.3).
"""

from __future__ import annotations

from ..rules.etb_hand_exile_until_ltb import (
    DEPENDENCIES,
    EtbHandExileMode,
    HandExileQuality,
    MECHANIC,
    PAIR_LINKED_TWO_TRIGGER,
    TEMPLATE_LINKED_EXILE,
    TEMPLATE_LINKED_RETURN,
    TEMPLATE_SINGLE_DURATION,
    etb_hand_exile_effect,
    etb_hand_exile_target_schema,
    ltb_hand_return_effect,
)
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from . import regex_working_set as re
from .dependency_gate import dependency_gate
from .effect_template_result import CompiledEffectTemplate
from .gated_node import build_gated_triggered_node


_QUALITY_GROUP = r"(?P<quality>noncreature,\s*nonland|nonland|noncreature|creature)"
_HAND_POSSESSIVE = r"(?:their|that player's)"
_CHOOSE_JOINER = r"(?:\. | and )you choose"

_SINGLE_DURATION_BODY_RE = re.compile(
    rf"target opponent reveals {_HAND_POSSESSIVE} hand{_CHOOSE_JOINER} "
    rf"a(?:n)? (?:{_QUALITY_GROUP} )?card from it\. "
    rf"exile that card until (?P<departure>.+?) leaves the battlefield\.?",
    re.IGNORECASE,
)
_SINGLE_DURATION_FULL_RE = re.compile(
    rf"when (?P<source>.+?) enters, "
    rf"target opponent reveals {_HAND_POSSESSIVE} hand{_CHOOSE_JOINER} "
    rf"a(?:n)? (?:{_QUALITY_GROUP} )?card from it\. "
    rf"exile that card until (?P<departure>.+?) leaves the battlefield\.?",
    re.IGNORECASE,
)

_LINKED_EXILE_BODY_RE = re.compile(
    rf"target opponent reveals {_HAND_POSSESSIVE} hand{_CHOOSE_JOINER} "
    rf"a(?:n)? (?:{_QUALITY_GROUP} )?card from it\. "
    rf"exile that card\.?",
    re.IGNORECASE,
)
_LINKED_EXILE_FULL_RE = re.compile(
    rf"when (?P<source>.+?) enters, "
    rf"target opponent reveals {_HAND_POSSESSIVE} hand{_CHOOSE_JOINER} "
    rf"a(?:n)? (?:{_QUALITY_GROUP} )?card from it\. "
    rf"exile that card\.?",
    re.IGNORECASE,
)

_LINKED_RETURN_BODY_RE = re.compile(
    r"return the exiled card to its owner's hand\.?",
    re.IGNORECASE,
)
_LINKED_RETURN_FULL_RE = re.compile(
    r"when (?P<source>.+?) leaves the battlefield, "
    r"return the exiled card to its owner's hand\.?",
    re.IGNORECASE,
)

_QUALITY_MAP: dict[str, HandExileQuality] = {
    "": HandExileQuality.ANY_CARD,
    "nonland": HandExileQuality.NONLAND,
    "noncreature, nonland": HandExileQuality.NONCREATURE_NONLAND,
    "noncreature": HandExileQuality.NONCREATURE,
    "creature": HandExileQuality.CREATURE,
}


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _parse_quality(raw: str | None) -> HandExileQuality | None:
    if raw is None:
        return HandExileQuality.ANY_CARD
    normalized = " ".join(raw.casefold().split()).replace(", ", ", ")
    return _QUALITY_MAP.get(normalized)


def _matches_source_ref(raw: str, card_name: str | None) -> bool:
    if source_self_permanent_type(raw) is not None:
        return True
    if card_name:
        return SourceReferenceSpec(card_name).matches(raw)
    return False


def _compiled_etb(mode: EtbHandExileMode, quality: HandExileQuality) -> CompiledEffectTemplate:
    template_id = (
        TEMPLATE_SINGLE_DURATION
        if mode is EtbHandExileMode.SINGLE_DURATION
        else TEMPLATE_LINKED_EXILE
    )
    mechanics = (
        "cr-115-targets",
        "cr-402-hand",
        "cr-603-handling-triggered-abilities",
        "cr-607-linked-abilities" if mode is EtbHandExileMode.LINKED_TWO_TRIGGER else "cr-610-one-shot-effects",
        MECHANIC,
    )
    return (
        template_id,
        (etb_hand_exile_effect(mode=mode, quality=quality),),
        etb_hand_exile_target_schema(),
        mechanics,
    )


def _compiled_ltb_return(ability_pair: str = PAIR_LINKED_TWO_TRIGGER) -> CompiledEffectTemplate:
    return (
        TEMPLATE_LINKED_RETURN,
        (ltb_hand_return_effect(ability_pair=ability_pair),),
        None,
        (
            "cr-400-zones",
            "cr-603-handling-triggered-abilities",
            "cr-607-linked-abilities",
            MECHANIC,
        ),
    )


def etb_hand_exile_until_ltb_body_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
    card_name: str | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the body of a modern single-duration ETB opposing-hand exile trigger."""
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _SINGLE_DURATION_BODY_RE.fullmatch(normalized)
    if match is None:
        return None
    if not _matches_source_ref(match["departure"], card_name):
        return None
    quality = _parse_quality(match["quality"])
    if quality is None:
        return None
    return _compiled_etb(EtbHandExileMode.SINGLE_DURATION, quality)


def etb_hand_exile_until_ltb_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
    card_name: str | None = None,
) -> CompiledEffectTemplate | None:
    """Compile a full modern single-duration ETB opposing-hand exile trigger."""
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _SINGLE_DURATION_FULL_RE.fullmatch(normalized)
    if match is None:
        return None
    src = match["source"]
    dep = match["departure"]
    if not (_matches_source_ref(src, card_name) and _matches_source_ref(dep, card_name)):
        return None
    if src.casefold() != dep.casefold():
        return None
    quality = _parse_quality(match["quality"])
    if quality is None:
        return None
    return _compiled_etb(EtbHandExileMode.SINGLE_DURATION, quality)


def etb_hand_exile_linked_body_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the body of a classic linked ETB opposing-hand exile trigger."""
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _LINKED_EXILE_BODY_RE.fullmatch(normalized)
    if match is None:
        return None
    quality = _parse_quality(match["quality"])
    if quality is None:
        return None
    return _compiled_etb(EtbHandExileMode.LINKED_TWO_TRIGGER, quality)


def etb_hand_exile_linked_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
    card_name: str | None = None,
) -> CompiledEffectTemplate | None:
    """Compile a full classic linked ETB opposing-hand exile trigger."""
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _LINKED_EXILE_FULL_RE.fullmatch(normalized)
    if match is None:
        return None
    if not _matches_source_ref(match["source"], card_name):
        return None
    quality = _parse_quality(match["quality"])
    if quality is None:
        return None
    return _compiled_etb(EtbHandExileMode.LINKED_TWO_TRIGGER, quality)


def ltb_hand_return_linked_body_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the body of a classic linked LTB return-to-owner's-hand trigger."""
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    if _LINKED_RETURN_BODY_RE.fullmatch(normalized) is None:
        return None
    return _compiled_ltb_return()


def ltb_hand_return_linked_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
    card_name: str | None = None,
) -> CompiledEffectTemplate | None:
    """Compile a full classic linked LTB return-to-owner's-hand trigger."""
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _LINKED_RETURN_FULL_RE.fullmatch(normalized)
    if match is None:
        return None
    if not _matches_source_ref(match["source"], card_name):
        return None
    return _compiled_ltb_return()


def etb_hand_exile_until_ltb_trigger_template(
    binding,
    body: str,
    *,
    card_name: str | None = None,
) -> CompiledEffectTemplate | None:
    """Compile a self-entry trigger whose own text defines the exile duration."""
    event = getattr(getattr(binding, "event", None), "value", None)
    active_zone = getattr(binding, "active_zone", None)
    if (event, active_zone) == ("permanent.enter.self", "battlefield"):
        return etb_hand_exile_until_ltb_body_template(
            body, source_is_permanent=True, card_name=card_name
        )
    return None


def linked_hand_exile_triggers(material_rows, *, card_name):
    """Resolve the printed entry and departure to one unambiguous pair on a face."""
    entries = {}
    departures = {}
    for _, text, span in material_rows:
        folded = text.casefold()
        if "exile that card" in folded:
            entry = etb_hand_exile_linked_template(text, source_is_permanent=True, card_name=card_name)
            if entry is not None:
                entries[span.start] = ("permanent.enter.self", entry)
        elif "return the exiled card" in folded:
            departure = ltb_hand_return_linked_template(text, source_is_permanent=True, card_name=card_name)
            if departure is not None:
                departures[span.start] = ("permanent.leave.self", departure)
    return entries | departures if len(entries) == len(departures) == 1 else {}


def hand_exile_trigger_node(*, event, compiled, node_id, line, span,
                            capability_registry, capability_profile, residuals):
    template_id, effects, target_schema, mechanics = compiled
    gate = dependency_gate(
        mechanics=mechanics, effects=effects, target_schema=target_schema,
        trusted_mechanics=frozenset(mechanics), explicit_capabilities=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, residuals=residuals, event=event,
        template_id=template_id, effects=effects, target_schema=target_schema,
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        mechanics=mechanics, runtime_coverage=(), gate=gate,
        reason="ETB hand exile until LTB requires its trusted runtime",
    )


__all__ = [
    "etb_hand_exile_linked_body_template",
    "etb_hand_exile_linked_template",
    "etb_hand_exile_until_ltb_body_template",
    "etb_hand_exile_until_ltb_template",
    "etb_hand_exile_until_ltb_trigger_template",
    "ltb_hand_return_linked_body_template",
    "ltb_hand_return_linked_template",
]

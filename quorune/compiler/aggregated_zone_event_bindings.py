from __future__ import annotations

"""One-or-more public zone predicates over the existing sealed occurrence owner."""

from dataclasses import replace
from . import regex_working_set as re

from .creature_subtypes import canonical_creature_subtype_surface
from .qualified_zone_event_bindings import qualified_public_zone_event_binding_spec
from .public_event_binding_spec import public_event_binding
from ..rules.grouped_graveyard_arrivals import (
    GROUPED_ARRIVAL_CAPABILITY, GROUPED_ARRIVAL_CARD_TYPES, GROUPED_ARRIVAL_EVENT,
    GROUPED_ARRIVAL_VARIANT, first_land_arrival_dependencies, grouped_graveyard_arrival_condition,
    grouped_graveyard_arrival_result,
)

AGGREGATED_ZONE_VARIANT = 'one_or_more_qualified_public_zone_query'
_PATTERN = re.compile(
    r'(?:When|Whenever) one or more (?P<subject>.+?) (?P<verb>enter|die|leave the battlefield)'
    r'(?P<nondeath> without dying)?, (?P<body>.+)', re.I,
)
_TYPES = {'artifacts':'artifact','creatures':'creature','enchantments':'enchantment','lands':'land','permanents':'permanent','tokens':'token'}


def aggregated_public_zone_event_binding_spec(text: str, *, card_name: str | None = None):
    match=_PATTERN.fullmatch(text)
    if match is None:return None
    if re.search(r'\b(?:them|they|those|that (?:creature|artifact|permanent|card))\b',match['body'],re.I):return None
    if match['nondeath'] is not None and (
        match['subject'].casefold() != 'other creatures you control'
        or match['verb'].casefold() != 'leave the battlefield' or match['body'].casefold() != 'draw a card.'
    ):
        return None
    subject=match['subject']
    subject=re.sub(r'\b(artifacts|creatures|enchantments|lands|permanents|tokens)\b',lambda m:_TYPES[m[0].casefold()],subject,flags=re.I)
    head,*tail=subject.split(' ',1)
    another=head.casefold()=='other'
    if another:
        subject=tail[0] if tail else '';head,*tail=subject.split(' ',1)
    singular=_TYPES.get(head.casefold()) or canonical_creature_subtype_surface(head) or (
        head if head.casefold() in {*_TYPES.values(),'legendary','snow','basic','nontoken','token','white','blue','black','red','green'} else None)
    if singular is None:return None
    subject=singular+(' '+tail[0] if tail else '')
    article='another ' if another else 'an ' if singular.startswith(('artifact','enchantment')) else 'a '
    verb={'enter':'enters','die':'dies','leave the battlefield':'leaves the battlefield'}[match['verb'].casefold()]
    compiled=qualified_public_zone_event_binding_spec(f"Whenever {article}{subject} {verb}, {match['body']}",card_name=card_name)
    if compiled is not None and match['nondeath'] is not None:
        from ..rules.event_subscriptions import (
            NONDEATH_DEPARTURE_CAPABILITY, NONDEATH_DEPARTURE_TEMPLATE, grouped_nondeath_departure_condition,
        )

        compiled = replace(
            compiled, template_id=NONDEATH_DEPARTURE_TEMPLATE, condition=grouped_nondeath_departure_condition(),
            capabilities=(*compiled.capabilities, NONDEATH_DEPARTURE_CAPABILITY),
        )
    return replace(compiled,variant=AGGREGATED_ZONE_VARIANT) if compiled else None

def artifact_arrival_damage_result(binding, body):
    from ..replacement.immutable import FrozenMap
    from ..rules.aggregated_arrival_damage import ARTIFACT_ARRIVAL_CONDITION, artifact_arrival_damage_effect

    if (binding.variant != AGGREGATED_ZONE_VARIANT or binding.event.value != "permanent.enter"
            or FrozenMap(binding.event_condition or {}) != ARTIFACT_ARRIVAL_CONDITION
            or " ".join(body.casefold().split()) != "this creature deals that much damage to each opponent."):
        return None
    return "matched-artifact-arrival-damage-v1", (artifact_arrival_damage_effect(),), None, ("cr-120-damage",)


_GROUPED_ARRIVAL = re.compile(
    rf"(?:When|Whenever) one or more (?P<card_type>{'|'.join(GROUPED_ARRIVAL_CARD_TYPES)}) cards "
    r"are put into your graveyard from (?P<origin>anywhere|your library)"
    r"(?:(?P<turn> during your turn)|(?P<first> for the first time each turn))?, (?P<body>.+)",
    re.IGNORECASE,
)


def grouped_owned_graveyard_arrival_binding_spec(material_line, *, graveyard_capability):
    match = _GROUPED_ARRIVAL.fullmatch(material_line)
    if match is None:
        return None
    from .draw_templates import fixed_draw_effect_template
    from .token_templates import _single_fixed_token_creation_effect_template

    card_type = match["card_type"].casefold()
    first = match["first"] is not None
    own_turn = match["turn"] is not None
    library_only = match["origin"].casefold() == "your library"
    if (first and card_type != "land") or (library_only and (first or own_turn)):
        return None
    body = match["body"]
    draw = None if library_only else fixed_draw_effect_template(body)
    token = _single_fixed_token_creation_effect_template(body) if draw is None else None
    if draw is None and token is None:
        return None
    _, effects, targets, _ = draw if draw is not None else token.compiled()
    if not grouped_graveyard_arrival_result(effects, targets):
        return None
    return public_event_binding(
        GROUPED_ARRIVAL_EVENT, GROUPED_ARRIVAL_VARIANT, body,
        "fixed-grouped-owned-graveyard-arrival-v1", "trigger-event-normalized-zone-change",
        condition=grouped_graveyard_arrival_condition(
            card_type, own_turn=own_turn, first_land=first, library_only=library_only,
        ),
        capabilities=(GROUPED_ARRIVAL_CAPABILITY, graveyard_capability,
                      *(first_land_arrival_dependencies() if first else ())),
    )

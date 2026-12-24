from __future__ import annotations

"""One-or-more public zone predicates over the existing sealed occurrence owner."""

from dataclasses import replace
from . import regex_working_set as re

from ..native_rules import native
from ..creature_subtypes import canonical_creature_subtype_surface
from .qualified_zone_event_bindings import qualified_public_zone_event_binding_spec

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
    nondeath_experience = False
    if match['nondeath'] is not None:
        nondeath_experience = (match['subject'].casefold(), match['body'].casefold()) == (
            'creatures you control', 'you get an experience counter.',
        )
        draw = (match['subject'].casefold(), match['body'].casefold()) == (
            'other creatures you control', 'draw a card.',
        )
        if match['verb'].casefold() != 'leave the battlefield' or not (nondeath_experience or draw):
            return None
    subject=match['subject']
    if match['verb'].casefold() == 'enter' and ', and/or ' in subject.casefold():
        union = native.native_grouped_arrival_subtypes(subject, canonical_creature_subtype_surface)
        if union is None:
            return None
        compiled = qualified_public_zone_event_binding_spec(
            f"Whenever {union} enters, {match['body']}", card_name=card_name)
        return replace(compiled, variant=AGGREGATED_ZONE_VARIANT) if compiled else None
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
            NONDEATH_DEPARTURE_CAPABILITY, NONDEATH_DEPARTURE_TEMPLATE,
            NONDEATH_EXPERIENCE_CAPABILITY, NONDEATH_EXPERIENCE_TEMPLATE, grouped_nondeath_departure_condition,
        )

        template_id, capability = (
            (NONDEATH_EXPERIENCE_TEMPLATE, NONDEATH_EXPERIENCE_CAPABILITY) if nondeath_experience
            else (NONDEATH_DEPARTURE_TEMPLATE, NONDEATH_DEPARTURE_CAPABILITY)
        )
        result_capabilities = ("trigger.effect.fixed_event",) if nondeath_experience else ()
        compiled = replace(
            compiled, template_id=template_id,
            condition=grouped_nondeath_departure_condition(excludes_source=not nondeath_experience),
            capabilities=(*compiled.capabilities, capability, *result_capabilities),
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

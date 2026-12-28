"""Lower a complete attacking rider over an existing fixed creature producer."""
from . import regex_working_set as re

from ..rules.attacking_token_results import ATTACKING_TOKEN_MECHANIC, ATTACKING_TOKEN_OPERATION


_ENTRY_COPY_BODY = ("create a token that's a copy of another target attacking creature. "
                    "the token enters tapped and attacking.")


def temporary_attacking_copy_node(*, node_id, line, span, material_line, card_name,
                                  capability_registry, capability_profile, residuals):
    """One declared attacker copies a different controlled permanent with a subtype."""
    from ..rules.attacking_entry_copy import (
        TEMPORARY_COPY_DEPENDENCIES, TEMPORARY_COPY_TEMPLATE, temporary_copy_effect, temporary_copy_target,
    )
    from .gated_node import build_gated_triggered_node
    from .public_event_binding_spec import public_event_source_subject

    head, _, body = " ".join(material_line.replace("’", "'").split()).casefold().partition(" attacks, ")
    if (not head.startswith("whenever ")
            or not public_event_source_subject(head[len("Whenever "):], card_name=card_name)
            or body != (
                "create a tapped and attacking token that's a copy of another target villain you control, "
                "except it isn't legendary and it's an illusion in addition to its other types. "
                "sacrifice that token at the beginning of the next end step."
            )):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, residuals=residuals,
        capability_registry=capability_registry, capability_profile=capability_profile,
        event="creature.attacks", event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        reason="The attacking copy requires a live controlled target, copiable exceptions and delayed sacrifice.",
        template_id=TEMPORARY_COPY_TEMPLATE, dependencies=TEMPORARY_COPY_DEPENDENCIES,
        effects=(temporary_copy_effect(),), target_schema=temporary_copy_target(),
        mechanics=("cr-603-handling-triggered-abilities", ATTACKING_TOKEN_MECHANIC, "cr-111-tokens",
                   "cr-115-targets", "cr-707-copying-objects"),
    )


def attacking_entry_copy_binding(text, *, card_name):
    from ..rules.attacking_entry_copy import CAPABILITY, condition
    from .fixed_public_event_trigger_bindings import _source_subject, _spec

    if not card_name or "if it's attacking" not in text.casefold().replace("’", "'"):
        return None
    match = re.fullmatch(r"When (?P<source>.+?) enters from your hand, if it['’]s attacking, (?P<body>.+)",
                         text, re.I)
    if match is None or not _source_subject(match["source"], card_name=card_name):
        return None
    body = " ".join(match["body"].split()).casefold().replace("’", "'")
    if body != _ENTRY_COPY_BODY:
        return None
    return _spec("permanent.enter", "attacking_entry_copy", match["body"], "attacking-entry-target-copy-v1",
                 "trigger-event-normalized-zone-change", condition=condition(), capabilities=(CAPABILITY,))


def attacking_entry_copy_result(binding, body):
    if binding.variant != "attacking_entry_copy" or body != binding.body:
        return None
    from ..rules.attacking_entry_copy import effect, target_schema

    return (binding.template_id, (effect(),), target_schema(), (ATTACKING_TOKEN_MECHANIC, "cr-111-tokens", "cr-115-targets"))


def fixed_attacking_token_template(text, *, compile_fixed):
    if 'attacking' not in text.casefold():
        return None
    match = re.fullmatch(r"(?P<creation>Create .+? tokens?(?: with .+?)?)(?: that(?:'s| is| are))? "
        r"(?P<tapped>tapped and )?attacking\.?", ' '.join(text.split()), re.I)
    if match is None:
        return None
    token = compile_fixed(match['creation'] + '.')
    if token is None or token.effect.get('op') != 'create_token':
        return None
    effect = dict(token.effect)
    characteristics = effect.get('characteristics')
    if (set(effect) != {'op', 'controller', 'name', 'quantity', 'characteristics'}
            or not isinstance(characteristics, dict)
            or 'creature' not in str(characteristics.get('type_line', '')).casefold().split(' — ')[0].split()):
        return None
    return type(token)(template_id='fixed-attacking-token-result-v1', effect={
        'op': ATTACKING_TOKEN_OPERATION, 'player': '$controller', 'quantity': effect['quantity'],
        'name': effect['name'], 'characteristics': characteristics,
        'tapped': bool(match['tapped']), 'token_entry_version': 1},
        mechanics=(*token.mechanics, ATTACKING_TOKEN_MECHANIC))


def source_counter_attacking_tokens_template(text, *, card_name):
    from ..rules.source_references import SourceReferenceSpec
    from ..rules.source_counter_attacking_tokens import (
        VERSION, original_source_counter_effect, source_counter_attacking_token_amount,
    )
    from .token_templates import fixed_token_creation_effect_template

    match = re.fullmatch(
        r"Put a \+1/\+1 counter on (?P<source>.+?), then create X "
        r"(?P<definition>.+?) tokens that are tapped and attacking, where X is the number of "
        r"\+1/\+1 counters on (?P<quantity_source>.+?)\.",
        " ".join(text.split()), re.I,
    )
    if match is None or not card_name:
        return None
    source = SourceReferenceSpec(card_name)
    if not source.matches(match["source"]) or not source.matches(match["quantity_source"]):
        return None
    token = fixed_token_creation_effect_template(f"Create a {match['definition']} token that's tapped and attacking.")
    if token is None or token.effect.get("op") != ATTACKING_TOKEN_OPERATION:
        return None
    result = {**token.effect, "quantity": source_counter_attacking_token_amount(), "token_entry_version": VERSION}
    return ("source-counter-attacking-tokens-v1", (original_source_counter_effect(), result), None,
            ("cr-122-counters", "scalar-effect-amount", *token.mechanics))


def experience_attacking_tokens_template(text):
    from ..rules.experience_results import EXPERIENCE_AMOUNT, experience_amount
    from ..rules.source_counter_attacking_tokens import original_experience_counter_effect
    from .token_templates import fixed_token_creation_effect_template

    match = re.fullmatch(
        r"You get an experience counter\. Then create a (?P<definition>.+?) token that['’]s tapped and attacking "
        r"for each experience counter you have\.",
        " ".join(text.split()), re.I,
    )
    if match is None:
        return None
    token = fixed_token_creation_effect_template(f"Create a {match['definition']} token that's tapped and attacking.")
    if token is None or token.effect.get("op") != ATTACKING_TOKEN_OPERATION:
        return None
    result = {**token.effect, "quantity": experience_amount(EXPERIENCE_AMOUNT)}
    return ("source-attack-experience-attacking-tokens-v1", (original_experience_counter_effect(), result), None,
            ("cr-122-counters", *token.mechanics))

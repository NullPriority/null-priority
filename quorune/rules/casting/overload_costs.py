from __future__ import annotations

"""Stable Overload entry points over shared fixed text-variant cost ownership."""

from ...spell_text_variants import SpellTextVariantKind
from .fixed_text_variant_costs import (
    fixed_variant_cost_options, normal_variant_program, paid_variant_program,
    select_variant_program, select_variant_proposal_program, validate_variant_commit,
)


def normal_overload_program(host, card, program):
    return normal_variant_program(host, card, program, SpellTextVariantKind.OVERLOAD)


def overload_cost_options(host, seat, card, program, **options):
    return fixed_variant_cost_options(host, seat, card, program, kind=SpellTextVariantKind.OVERLOAD, **options)


def _paid_overload_program(host, normal, spec):
    return paid_variant_program(host, normal, spec, SpellTextVariantKind.OVERLOAD)


def select_overload_cast_program(host, card, program, option):
    return select_variant_program(host, card, program, option, SpellTextVariantKind.OVERLOAD)


def validate_overload_commit(host, card, program, option):
    return validate_variant_commit(host, card, program, option, SpellTextVariantKind.OVERLOAD)


def select_overload_proposal_program(host, card, program, option):
    return select_variant_proposal_program(host, card, program, option, SpellTextVariantKind.OVERLOAD)


def overload_stack_rules_text(host, item) -> str:
    """Read the live fixed variant, including inherited choices on spell copies.

    The semantic key survives replay. Never infer payment from missing targets,
    spent mana or copy context, and never mutate the copiable source.
    """
    from ...compiler.oracle_source_text import without_parenthetical_reminder
    from ...overload_model import OVERLOAD_PAID, overloaded_rules_text

    if item.kind not in {'spell', 'spell_copy'} or not any(entry is item for entry in host.state.stack):
        raise ValueError('Expected a live overload spell')
    card = host.state.cards.get(item.card_object_id)
    if card is None or card.zone != 'stack' or not item.semantic_key:
        raise ValueError('Missing overload stack source')
    program = host.semantics.get(item.semantic_key)
    normal = normal_overload_program(host, card, program)
    if normal is None:
        raise ValueError('No admitted fixed overload source')
    paid = OVERLOAD_PAID in program.coverage
    option = {'id': 'overload', 'overload': normal.cost_schema['overload']} if paid else {}
    validate_overload_commit(host, card, program, option)
    if item.modes or (paid and item.targets):
        raise ValueError('Unexpected choices for fixed overload variant')
    printed = host.card_record(card).oracle_text
    rules = '\n'.join(without_parenthetical_reminder(line) for line in printed.splitlines())
    if not paid:
        return rules
    return overloaded_rules_text(rules)


def projected_overload_text(engine, item) -> dict[str, str]:
    """Only replace the stack display of a current, paid fixed variant."""
    from ...overload_model import OVERLOAD_PAID

    if item.kind not in {'spell', 'spell_copy'} or not item.semantic_key:
        return {}
    program = engine.semantics.get(item.semantic_key)
    if (program is None or SpellTextVariantKind.OVERLOAD.boundary not in program.coverage
            or OVERLOAD_PAID not in program.coverage):
        return {}
    return {'o': overload_stack_rules_text(engine, item)}

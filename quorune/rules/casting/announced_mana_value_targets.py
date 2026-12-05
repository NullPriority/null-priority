"""Price and announce target mana-value limits from the cast's X."""

from __future__ import annotations

from _quorune_rules_native import AnnouncedManaValueQuote
from ..announced_mana_value_target import ANNOUNCED_MANA_VALUE_LIMIT


def bind_announced_target_cost_option(schema, option, response, *, hint, has_mana_x, target_limit=None):
    return AnnouncedManaValueQuote.attach(schema, option, response, hint, has_mana_x, target_limit)


def _quoted_x_max(option):
    return AnnouncedManaValueQuote.maximum(option)


def _required_x(host, reference):
    return AnnouncedManaValueQuote.minimum(host, reference)


def quote_announced_mana_value_target(host, option, schema, *, declared_x=None):
    return AnnouncedManaValueQuote.quote(host, option, schema, declared_x)


def with_announced_target_ranges(host, public_schema, option):
    return AnnouncedManaValueQuote.public(host, public_schema, option)

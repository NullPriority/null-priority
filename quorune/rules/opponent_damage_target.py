"""Native source damage to an opponent or their creature or planeswalker."""

from ..native_rules import native
OpponentDamageTarget = native.OpponentDamageTarget


def opponent_damage_target_schema():
    return OpponentDamageTarget.schema()


def opponent_damage_target_template(text, *, card_name, source_is_permanent):
    return OpponentDamageTarget.compile(text, card_name, source_is_permanent)

"""Bind a declared-X operand to its canonical spell price authority."""

from .context import PackError
from .costs import lower_spell


def require_announced_x(context):
    ability = context.current_ability
    if context.schema_version < 4 or ability is None or ability.event != "resolve" or ability.active_zone != "stack":
        raise PackError("announced X requires its exact resolving spell")
    cost = lower_spell(context, ability)
    if cost is None or type(cost.get("x_units")) is not int or cost["x_units"] <= 0:
        raise PackError("announced X operand lacks its declared spell price")

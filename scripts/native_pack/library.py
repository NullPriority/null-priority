"""Exact source-bound V4 Scry and basic-land search transforms."""

from .context import PackError


def _fixed_basic_tapped_search(effect):
    if set(effect) != {
        "op", "count", "destination", "enters_tapped_override", "selector", "shuffle_after", "zone",
    }:
        return False
    count = effect["count"]
    return (isinstance(count, dict) and set(count) == {"minimum", "maximum"}
            and all(type(value) is int and value == 1 for value in count.values())
            and effect["selector"] == {"supertypes": ["basic"], "types": ["land"]}
            and effect["zone"] == "library" and effect["destination"] == "battlefield"
            and effect["enters_tapped_override"] is True and effect["shuffle_after"] is True)


def _resolving_body(context):
    ability = context.current_ability
    if ability is None:
        raise PackError("library instruction has no checked source body")
    if ability.event == "resolve" and ability.active_zone == "stack":
        return ability
    if ability.event == "activate" and ability.active_zone == "battlefield":
        # Actions checks the linked played ability, cost and stack resolution.
        return ability
    raise PackError("library instruction has no represented spell or activated source frame")


def lower(context, effect, targets):
    """The single instruction producer passes the already-lowered targets."""
    if context is None or context.schema_version < 4:
        return None
    op = effect.get("op")
    if op == "scry":
        _resolving_body(context)
        if (set(effect) != {"op", "player", "count"} or effect["player"] != "$controller"
                or type(effect["count"]) is not int or not 0 < effect["count"] <= 65535):
            raise PackError("Scry requires the checked controller's fixed positive top count")
        # A Scry following an admitted targeted effect still belongs to the
        # parent program. It does not acquire a new target or a new payer.
        return {"op": "library", "instruction": {"kind": "scry", "count": effect["count"]}}
    if op == "search":
        _resolving_body(context)
        if targets or not _fixed_basic_tapped_search(effect):
            raise PackError("search needs the exact controller-owned one-basic-land tapped-shuffle branch")
        return {"op": "library", "instruction": {
            "kind": "search_basic_land", "destination": "battlefield_tapped",
        }}
    return None

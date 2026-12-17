"""Bind a numeric public query to its legal player target through existing owners."""
from ..target_player_query_amount_model import SCOPED_TARGET_PLAYER_QUERY_VERSION, TargetPlayerQueryAmountSpec
from ..query_effect_amount_model import PublicQueryAmountError
from .query_effect_amounts import resolve_public_query_amount


def resolve_target_player_query_amount(host,value,item):
    spec=TargetPlayerQueryAmountSpec.from_dict(value)
    from .values import resolve_semantic_value
    scoped = spec.schema_version == SCOPED_TARGET_PLAYER_QUERY_VERSION
    ref = spec.target_ref if scoped else f"$target.{spec.target_index}"
    try:
        player = resolve_semantic_value(host, ref, item)
    except IndexError as exc:
        raise PublicQueryAmountError("Target public query has no original player target") from exc
    if scoped and player is None and item.context.get("targets_revalidated") is True:
        return 0
    if type(player) is not str or player not in host.state.active_seats():
        raise PublicQueryAmountError('Target public query requires its current legal player target')
    amount = spec.amount
    if spec.schema_version == 3:
        from dataclasses import replace
        amount = replace(amount, schema_version=2, binding_id="declared:target-graveyard-creatures")
    return resolve_public_query_amount(host, amount.to_dict(), item, query_player=player)

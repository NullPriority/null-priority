from __future__ import annotations

"""Current half-life loss through the canonical simultaneous life owner."""

from ..errors import GameRuleError
from ..fractional_quantity_model import HalfQuantitySpec
from ..third_quantity_model import ThirdQuantitySpec,THIRD_QUANTITY_KIND
from ..life_state import LifeChange


def apply_fractional_life_loss(host, effect, *, actor, operation, reason):
    from .life_effects import _commit, _result
    from ..rules.half_life_kicked_gain import FIELD as KICKED_HALF_FIELD, apply_half_life_kicked_gain

    if KICKED_HALF_FIELD in effect:
        return apply_half_life_kicked_gain(host, effect, actor=actor, reason=reason)

    try:
        amount=effect['amount']
        from collections.abc import Mapping
        third=isinstance(amount,Mapping) and amount.get('kind')==THIRD_QUANTITY_KIND
        fraction=ThirdQuantitySpec.from_dict(amount) if third else HalfQuantitySpec.from_dict(amount)
        if third and (fraction.rounding!='up' or effect.get('scope')!='all_active_players' or 'player' in effect):
            raise ValueError('Third-life loss requires the complete all-player rounded-up result')
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if 'scope' in effect:
        if 'player' in effect or effect['scope'] not in {'all_active_players', 'opponents'}:
            raise GameRuleError('Fractional life player domain is contradictory')
        players = tuple(seat for seat in host.active_seats if effect['scope'] == 'all_active_players' or seat != actor)
    else:
        player = effect.get('player')
        if type(player) is not str or player not in host.active_seats:
            raise GameRuleError('Fractional life requires an active represented player')
        players = (player,)
    changes = tuple(LifeChange(seat, -fraction.amount(host.state.players[seat].life)) for seat in players)
    prepared = _commit(host, changes, effect=effect, actor=actor, reason=reason)
    result = _result(prepared)
    host._log(actor, 'effect.life', 'Fractional life loss resolved.',
        {'players': list(players), 'deltas': {seat: result.for_player(seat).delta for seat in players},
         'fraction': fraction.to_dict(), **result.to_dict()}, importance=2, changed_players=list(result.changed_players))
    return sum(result.for_player(seat).resolved_loss for seat in players)


def apply_life_loss(host, effect, *, actor, operation, reason):
    from collections.abc import Mapping
    from .life_effects import _apply_lose_life
    from ..rules.entry_pay_life_counters import (
        FIELD as ENTRY_PAY_LIFE_FIELD, apply_entry_pay_life_counters,
    )

    if ENTRY_PAY_LIFE_FIELD in effect:
        return apply_entry_pay_life_counters(
            host, effect, actor=actor, operation=operation, reason=reason,
        )

    if isinstance(effect.get('amount'),Mapping) and effect['amount'].get('kind')=='bound_per_player_public_query_life_loss_amount':
        return _apply_lose_life(host,effect,actor=actor,operation=operation,reason=reason)
    if isinstance(effect.get('amount'), Mapping):
        return apply_fractional_life_loss(host, effect, actor=actor, operation=operation, reason=reason)
    return _apply_lose_life(host, effect, actor=actor, operation=operation, reason=reason)

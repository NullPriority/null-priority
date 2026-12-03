from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from ..apnap_object_payment import validate_counted_decline_loss
from ..replacement.immutable import FrozenMap, thaw_value
from .intents import LifeChangeIntent


@dataclass(frozen=True, slots=True)
class LifeLossBatchIntent:
    """One simultaneous loss instruction over distinct players."""

    actor: str
    players: tuple[str, ...]
    amount: int | FrozenMap
    reason: str
    source_ref: str | None = None
    replacement_selections: tuple[str | FrozenMap, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.players,tuple) or not self.players or len(set(self.players))!=len(self.players) or any(type(p) is not str or not p for p in self.players):
            raise ValueError('Life loss batch requires distinct player identities')
        amount = self.amount
        if isinstance(amount, Mapping):
            if self.actor in self.players or not self.source_ref:
                raise ValueError("Counted decline loss requires distinct opponents and the resolving source")
            object.__setattr__(self, "amount", FrozenMap(validate_counted_decline_loss(amount, bound=True)))
            amount = 1
        elif type(amount) is not int or amount <= 0:
            raise ValueError('Life loss batch requires a positive fixed amount')
        # Reuse the canonical single-life intent's actor/source/replacement codec.
        validated=LifeChangeIntent(self.actor,self.players[0],-amount,self.reason,self.source_ref,self.replacement_selections)
        object.__setattr__(self,'replacement_selections',validated.replacement_selections)

    def identity(self) -> dict[str,Any]:
        return {'actor':self.actor,'players':list(self.players),'amount':thaw_value(self.amount),'reason':self.reason,'source_ref':self.source_ref}

from __future__ import annotations

"""Read the authoritative cast-commit ledger without maintaining another history."""

from collections.abc import Mapping


def _commander_cast_ledger(state, controller: str) -> Mapping[str, int]:
    if type(controller) is not str or controller not in state.players:
        raise ValueError("Commander cast count requires an existing controller")
    ledger = state.players[controller].commander_casts
    if (not isinstance(ledger, Mapping)
            or any(type(key) is not str or not key or type(value) is not int or value < 0
                   for key, value in ledger.items())):
        raise ValueError("Commander cast ledger requires named nonnegative integer counts")
    return ledger


def controller_commander_cast_count(state, controller: str) -> int:
    return sum(_commander_cast_ledger(state, controller).values())


def commander_cast_count(state, controller: str, oracle_id: str) -> int:
    if type(oracle_id) is not str or not oracle_id:
        raise ValueError("Commander cast count requires a named commander")
    return _commander_cast_ledger(state, controller).get(oracle_id, 0)


def _cast_key(state, controller: str, card) -> str:
    """Keep replay keys for singleton registrations. Split identical partners."""
    oracle = card.oracle_id
    if type(oracle) is not str or not oracle:
        raise ValueError("Missing commander identity")
    ids = getattr(state, "commander_oracle_ids", {}).get(getattr(card, "owner", controller), ())
    if ids.count(oracle) < 2:
        return oracle
    from .commander import commander_designation_id

    designation = getattr(card, "commander_designation_id", None)
    if designation not in {commander_designation_id(card.owner, i)
                           for i, value in enumerate(ids, 1) if value == oracle}:
        raise ValueError("Missing physical commander designation")
    if oracle in _commander_cast_ledger(state, controller):
        raise ValueError("Ambiguous Oracle-only commander history")
    return designation


def physical_cast_count(state, controller: str, card) -> int:
    return commander_cast_count(state, controller, _cast_key(state, controller, card))


def record_commander_cast(state, controller: str, card) -> None:
    key = _cast_key(state, controller, card)
    previous = commander_cast_count(state, controller, key)
    state.players[controller].commander_casts[key] = previous + 1


def command_zone_tax(state, controller: str, card) -> int:
    """Only this actor's prior command-zone casts of this designated card count."""
    if card.zone != "command" or not card.is_commander:
        return 0
    return 2 * physical_cast_count(state, controller, card)

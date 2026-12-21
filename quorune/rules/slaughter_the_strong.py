"""Slaughter the Strong: each player keeps creatures with total power <= limit and sacrifices the rest."""

from __future__ import annotations

from collections.abc import Mapping



CAPABILITY = "sacrifice.mass.each_player_keep_total_power_limit"
OPERATION = "slaughter_the_strong_keep_power"
MECHANIC = "each-player-keep-total-power-sacrifice-rest"
HANDLER_ID = "choice.sacrifice.keep-total-power-limit.v1"
DEPENDENCIES = (
    CAPABILITY,
    "choice.affected_player.fixed_sacrifice",
    "zone.change.destination_replacement",
)


def effect_spec(*, power_limit: int = 4) -> dict[str, object]:
    if type(power_limit) is not int or power_limit < 0:
        raise ValueError("Keeping creatures requires a nonnegative integer power limit")
    return {
        "op": OPERATION, "player": "$controller",
        "schema_version": 1,
        "power_limit": power_limit,
    }


def is_closed_keep_total_power_program(program) -> bool:
    if (len(program.effects) != 1 or program.effects[0].get("op") != OPERATION
            or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.handlers
            or program.target_schema is not None or program.event_condition is not None
            or program.cost_schema is not None or MECHANIC not in program.coverage
            or not set(DEPENDENCIES).issubset(program.capability_dependencies)):
        return False
    effect = program.effects[0]
    limit = effect.get("power_limit")
    return (type(limit) is int and limit >= 0 and type(effect.get("schema_version")) is int
            and effect == effect_spec(power_limit=limit))


def validate_keep_selection(
    keep_refs,
    *,
    creature_powers: Mapping[str, int],
    power_limit: int,
) -> tuple[str, ...]:
    """Validate that kept refs are unique controlled creatures summing to <= power_limit."""
    if type(power_limit) is not int or power_limit < 0 or any(type(p) is not int for p in creature_powers.values()):
        raise ValueError("A keep choice requires exact creature powers and a nonnegative limit")
    if not isinstance(keep_refs, (list, tuple)):
        raise ValueError("Keep selection must be a list of creature references")
    seen: set[str] = set()
    kept: list[str] = []
    total = 0
    for ref in keep_refs:
        if type(ref) is not str or ref not in creature_powers:
            raise ValueError(f"Creature reference {ref!r} is not controlled by the choosing player")
        if ref in seen:
            raise ValueError(f"Duplicate creature reference {ref!r} in keep selection")
        seen.add(ref)
        kept.append(ref)
        total += creature_powers[ref]
    if total > power_limit:
        raise ValueError(f"Total power {total} exceeds limit {power_limit}")
    return tuple(kept)

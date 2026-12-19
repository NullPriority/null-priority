"""Typed runtime rules helpers for Stage A ``sa-44`` (6 newest Commander precon cards).

Cards:
- Lux Artillery (``cbd76b22-d04e-48e7-bcab-c7f5466d67d8``)
- Moxite Refinery (``3fe9367b-def1-4820-9e23-92ce3d7a4afc``)
- Planetary Annihilation (``1d45f248-5b83-4377-a3ba-4eae48e63ca1``)
- Solar Array (``e8e2f273-5e74-4f16-8d49-2e86e9c9f2dc``)
- Soul of Windgrace (``2d73a3bd-f052-4f48-9a72-12db03e27249``)
- Tekuthal, Inquiry Dominus (``4716ab91-30e6-4c63-8389-a9db8f9414d8``)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError

COLORS_FIVE: frozenset[str] = frozenset({"W", "U", "B", "R", "G"})

LUX_ARTILLERY_NAME = "Lux Artillery"
LUX_ARTILLERY_ORACLE_ID = "cbd76b22-d04e-48e7-bcab-c7f5466d67d8"
LUX_ARTILLERY_CAPABILITY = "p2.sa_44.lux_artillery_sunburst_and_end_step_damage"
LUX_ARTILLERY_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            LUX_ARTILLERY_CAPABILITY,
            "counter.producer.sunburst",
            "damage.amount.positive",
            "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap",
        }
    )
)

MOXITE_REFINERY_NAME = "Moxite Refinery"
MOXITE_REFINERY_ORACLE_ID = "3fe9367b-def1-4820-9e23-92ce3d7a4afc"
MOXITE_REFINERY_CAPABILITY = "p2.sa_44.moxite_refinery_remove_x_modal_counters"
MOXITE_REFINERY_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            MOXITE_REFINERY_CAPABILITY,
            "activation.selected_counter_removal.any_kind",
            "choice.modal.fixed_one",
            "counter.producer.fixed_effect",
        }
    )
)

PLANETARY_ANNIHILATION_NAME = "Planetary Annihilation"
PLANETARY_ANNIHILATION_ORACLE_ID = "1d45f248-5b83-4377-a3ba-4eae48e63ca1"
PLANETARY_ANNIHILATION_CAPABILITY = "p2.sa_44.planetary_annihilation_keep_six_lands_and_damage"
PLANETARY_ANNIHILATION_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            PLANETARY_ANNIHILATION_CAPABILITY,
            "choice.affected_player.fixed_sacrifice",
            "damage.amount.positive",
        }
    )
)

SOLAR_ARRAY_NAME = "Solar Array"
SOLAR_ARRAY_ORACLE_ID = "e8e2f273-5e74-4f16-8d49-2e86e9c9f2dc"
SOLAR_ARRAY_CAPABILITY = "p2.sa_44.solar_array_mana_next_artifact_sunburst"
SOLAR_ARRAY_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            SOLAR_ARRAY_CAPABILITY,
            "counter.producer.sunburst",
            "mana.activated.fixed_output",
        }
    )
)

SOUL_OF_WINDGRACE_NAME = "Soul of Windgrace"
SOUL_OF_WINDGRACE_ORACLE_ID = "2d73a3bd-f052-4f48-9a72-12db03e27249"
SOUL_OF_WINDGRACE_CAPABILITY = "p2.sa_44.soul_of_windgrace_etb_or_attack_land_return"
SOUL_OF_WINDGRACE_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            SOUL_OF_WINDGRACE_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.entry.tapped_state",
        }
    )
)

TEKUTHAL_NAME = "Tekuthal, Inquiry Dominus"
TEKUTHAL_ORACLE_ID = "4716ab91-30e6-4c63-8389-a9db8f9414d8"
TEKUTHAL_CAPABILITY = "p2.sa_44.tekuthal_proliferate_twice_and_indestructible"
TEKUTHAL_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            TEKUTHAL_CAPABILITY,
            "activation.selected_counter_removal.any_kind",
            "counter.characteristic.keyword",
            "counter.producer.fixed_effect",
            "counter.producer.proliferate",
            "permanent.indestructible.ordinary",
        }
    )
)

WIRED_CAPABILITIES: tuple[str, ...] = (
    LUX_ARTILLERY_CAPABILITY,
    MOXITE_REFINERY_CAPABILITY,
    PLANETARY_ANNIHILATION_CAPABILITY,
    SOLAR_ARRAY_CAPABILITY,
    SOUL_OF_WINDGRACE_CAPABILITY,
    TEKUTHAL_CAPABILITY,
)


@dataclass(frozen=True, slots=True)
class P2Sa44CardSpec:
    name: str
    oracle_id: str
    mana_cost: str
    type_line: str
    capability: str
    dependencies: tuple[str, ...]


P2_SA_44_CARDS: dict[str, P2Sa44CardSpec] = {
    LUX_ARTILLERY_NAME: P2Sa44CardSpec(
        name=LUX_ARTILLERY_NAME,
        oracle_id=LUX_ARTILLERY_ORACLE_ID,
        mana_cost="{4}",
        type_line="Artifact",
        capability=LUX_ARTILLERY_CAPABILITY,
        dependencies=LUX_ARTILLERY_DEPS,
    ),
    MOXITE_REFINERY_NAME: P2Sa44CardSpec(
        name=MOXITE_REFINERY_NAME,
        oracle_id=MOXITE_REFINERY_ORACLE_ID,
        mana_cost="{2}",
        type_line="Artifact",
        capability=MOXITE_REFINERY_CAPABILITY,
        dependencies=MOXITE_REFINERY_DEPS,
    ),
    PLANETARY_ANNIHILATION_NAME: P2Sa44CardSpec(
        name=PLANETARY_ANNIHILATION_NAME,
        oracle_id=PLANETARY_ANNIHILATION_ORACLE_ID,
        mana_cost="{3}{R}{R}",
        type_line="Sorcery",
        capability=PLANETARY_ANNIHILATION_CAPABILITY,
        dependencies=PLANETARY_ANNIHILATION_DEPS,
    ),
    SOLAR_ARRAY_NAME: P2Sa44CardSpec(
        name=SOLAR_ARRAY_NAME,
        oracle_id=SOLAR_ARRAY_ORACLE_ID,
        mana_cost="{3}",
        type_line="Artifact",
        capability=SOLAR_ARRAY_CAPABILITY,
        dependencies=SOLAR_ARRAY_DEPS,
    ),
    SOUL_OF_WINDGRACE_NAME: P2Sa44CardSpec(
        name=SOUL_OF_WINDGRACE_NAME,
        oracle_id=SOUL_OF_WINDGRACE_ORACLE_ID,
        mana_cost="{1}{B}{R}{G}",
        type_line="Legendary Creature — Cat Avatar",
        capability=SOUL_OF_WINDGRACE_CAPABILITY,
        dependencies=SOUL_OF_WINDGRACE_DEPS,
    ),
    TEKUTHAL_NAME: P2Sa44CardSpec(
        name=TEKUTHAL_NAME,
        oracle_id=TEKUTHAL_ORACLE_ID,
        mana_cost="{2}{U}{U}",
        type_line="Legendary Creature — Phyrexian Horror",
        capability=TEKUTHAL_CAPABILITY,
        dependencies=TEKUTHAL_DEPS,
    ),
}


def _norm_types(types: Iterable[str]) -> frozenset[str]:
    return frozenset(t.strip().casefold() for t in types if isinstance(t, str) and t.strip())


# ---------------------------------------------------------------------------
# Shared Sunburst helpers (CR 702.44, CR 105.1, Lux Artillery & Solar Array)
# ---------------------------------------------------------------------------


def sunburst_color_count(actual_mana_spent: Iterable[str]) -> int:
    """Count distinct colors (W/U/B/R/G) in mana actually spent to cast a spell.

    Colorless ('C') is not a color, and "spend mana as though it were mana of
    any color" does not change the actual colors of mana spent.
    """
    distinct: set[str] = set()
    for symbol in actual_mana_spent:
        token = symbol.strip().upper().strip("{}")
        if token in COLORS_FIVE:
            distinct.add(token)
    return len(distinct)


def apply_sunburst_entry_counters(
    *,
    is_creature: bool,
    sunburst_instances: int,
    actual_mana_spent: Iterable[str],
) -> dict[str, Any]:
    """Compute counters placed on entry from ``sunburst_instances`` instances of sunburst.

    Each instance of sunburst works separately (CR 702.44c): creatures get
    ``+1/+1`` counters, noncreature artifacts get ``charge`` counters.
    """
    if sunburst_instances < 0:
        raise GameRuleError("sunburst_instances must be non-negative")
    colors = sunburst_color_count(actual_mana_spent)
    counter_kind = "+1/+1" if is_creature else "charge"
    total = colors * sunburst_instances
    return {
        "counter_kind": counter_kind,
        "count": total,
        "colors_spent": colors,
        "instances": sunburst_instances,
    }


# ---------------------------------------------------------------------------
# Lux Artillery
# ---------------------------------------------------------------------------


def lux_artillery_cast_trigger(
    *,
    spell_types: Iterable[str],
    existing_sunburst_instances: int = 0,
    lux_copies: int = 1,
) -> int:
    """Return total sunburst instances after Lux Artillery's cast trigger resolves.

    Triggers only on artifact creature spells; each copy of Lux Artillery and
    any preexisting sunburst instance stacks separately.
    """
    if existing_sunburst_instances < 0 or lux_copies < 0:
        raise GameRuleError("counts must be non-negative")
    types = _norm_types(spell_types)
    if "artifact" in types and "creature" in types:
        return existing_sunburst_instances + lux_copies
    return existing_sunburst_instances


def lux_artillery_total_counters(
    permanents: Sequence[Mapping[str, Any]],
    controller: str,
) -> int:
    """Count all counters among artifacts and creatures controlled by ``controller``.

    An artifact creature is counted only once.
    """
    total = 0
    for perm in permanents:
        if perm.get("controller") != controller:
            continue
        types = _norm_types(perm.get("types", ()))
        if "artifact" not in types and "creature" not in types:
            continue
        counters = perm.get("counters", {})
        if isinstance(counters, Mapping):
            total += sum(int(v) for v in counters.values() if int(v) > 0)
    return total


def lux_artillery_end_step_should_trigger(
    permanents: Sequence[Mapping[str, Any]],
    controller: str,
) -> bool:
    """Intervening-if check at beginning of controller's end step (CR 603.4)."""
    return lux_artillery_total_counters(permanents, controller) >= 30


def lux_artillery_end_step_resolve(
    permanents: Sequence[Mapping[str, Any]],
    controller: str,
    opponents: Sequence[str],
) -> dict[str, int]:
    """Intervening-if check again at resolution; deals 10 damage to each opponent if >= 30."""
    if not lux_artillery_end_step_should_trigger(permanents, controller):
        return {}
    return {opp: 10 for opp in opponents if opp != controller}


# ---------------------------------------------------------------------------
# Moxite Refinery
# ---------------------------------------------------------------------------


def moxite_refinery_activate(
    *,
    controller: str,
    is_active_player: bool,
    is_main_phase_empty_stack: bool,
    source_tapped: bool,
    generic_mana_paid: int,
    counter_source_controller: str,
    counter_source_types: Iterable[str],
    counter_source_available: int,
    remove_x: int,
    mode: str,
    target_types: Iterable[str],
) -> dict[str, Any]:
    """Validate and compute Moxite Refinery's modal sorcery-speed activation."""
    if not (is_active_player and is_main_phase_empty_stack):
        raise GameRuleError("Moxite Refinery can be activated only as a sorcery")
    if source_tapped:
        raise GameRuleError("Moxite Refinery is already tapped")
    if generic_mana_paid < 2:
        raise GameRuleError("Moxite Refinery requires {2} mana")
    if counter_source_controller != controller:
        raise GameRuleError("Counters must be removed from a permanent you control")
    src_types = _norm_types(counter_source_types)
    if "artifact" not in src_types and "creature" not in src_types:
        raise GameRuleError("Counters must be removed from an artifact or creature")
    if remove_x < 0 or remove_x > counter_source_available:
        raise GameRuleError("Cannot remove more counters than are on the chosen permanent")

    t_types = _norm_types(target_types)
    if mode == "charge":
        if "artifact" not in t_types:
            raise GameRuleError("Charge counter mode requires target artifact")
        return {"counter_kind": "charge", "count": remove_x, "tapped_source": True}
    if mode == "plus_one":
        if "creature" not in t_types:
            raise GameRuleError("+1/+1 counter mode requires target creature")
        return {"counter_kind": "+1/+1", "count": remove_x, "tapped_source": True}
    raise GameRuleError(f"Unsupported Moxite Refinery mode: {mode!r}")


# ---------------------------------------------------------------------------
# Planetary Annihilation
# ---------------------------------------------------------------------------


def planetary_annihilation_resolve(
    *,
    players_order: Sequence[str],
    lands_by_player: Mapping[str, Sequence[str]],
    chosen_keep_by_player: Mapping[str, Sequence[str]],
    creatures: Sequence[str],
) -> dict[str, Any]:
    """Resolve Planetary Annihilation: each player keeps 6 lands, sacrifices the rest, then 6 damage to each creature."""
    sacrificed: dict[str, tuple[str, ...]] = {}
    kept: dict[str, tuple[str, ...]] = {}
    for player in players_order:
        controlled = list(lands_by_player.get(player, ()))
        required_keep = min(6, len(controlled))
        chosen = list(chosen_keep_by_player.get(player, ()))
        if len(set(chosen)) != len(chosen):
            raise GameRuleError(f"Player {player!r} chose duplicate lands")
        if len(chosen) != required_keep:
            raise GameRuleError(
                f"Player {player!r} must choose exactly {required_keep} land(s) to keep"
            )
        if not set(chosen).issubset(controlled):
            raise GameRuleError(f"Player {player!r} chose a land they do not control")
        chosen_set = set(chosen)
        kept[player] = tuple(chosen)
        sacrificed[player] = tuple(land for land in controlled if land not in chosen_set)
    creature_damage = {creature_id: 6 for creature_id in creatures}
    return {
        "kept_lands": kept,
        "sacrificed_lands": sacrificed,
        "creature_damage": creature_damage,
    }


# ---------------------------------------------------------------------------
# Solar Array
# ---------------------------------------------------------------------------


def solar_array_activate_mana(color_chosen: str) -> dict[str, Any]:
    """Activate Solar Array for one mana of any color plus a pending artifact sunburst grant."""
    color = color_chosen.strip().upper().strip("{}")
    if color not in COLORS_FIVE:
        raise GameRuleError(f"Solar Array must add one mana of a color (W/U/B/R/G), got {color_chosen!r}")
    return {
        "mana_added": color,
        "pending_sunburst_grant": True,
        "tapped_source": True,
    }


def solar_array_consume_on_spell_cast(
    *,
    pending_grants: int,
    spell_types: Iterable[str],
    actual_mana_spent: Iterable[str],
    existing_sunburst_instances: int = 0,
) -> dict[str, Any]:
    """Apply pending Solar Array sunburst grants to the next artifact spell cast this turn.

    Non-artifact spells do not consume pending grants. Multiple Solar Array
    activations stack so each instance applies separately.
    """
    if pending_grants < 0 or existing_sunburst_instances < 0:
        raise GameRuleError("grant counts must be non-negative")
    types = _norm_types(spell_types)
    if "artifact" not in types or pending_grants == 0:
        return {
            "remaining_grants": pending_grants,
            "consumed_grants": 0,
            "entry_counters": None,
        }
    total_instances = existing_sunburst_instances + pending_grants
    entry = apply_sunburst_entry_counters(
        is_creature="creature" in types,
        sunburst_instances=total_instances,
        actual_mana_spent=actual_mana_spent,
    )
    return {
        "remaining_grants": 0,
        "consumed_grants": pending_grants,
        "entry_counters": entry,
    }


# ---------------------------------------------------------------------------
# Soul of Windgrace
# ---------------------------------------------------------------------------


def soul_of_windgrace_trigger_count(*, enters: bool, attacks: bool, entered_attacking: bool = False) -> int:
    """Return how many times Soul of Windgrace's first ability triggers.

    Per Scryfall ruling (2022-09-09): if Soul of Windgrace enters the
    battlefield attacking, its first ability triggers only once that combat.
    """
    if entered_attacking:
        return 1
    return int(bool(enters)) + int(bool(attacks))


def soul_of_windgrace_resolve_land_return(
    *,
    controller: str,
    graveyard_cards: Sequence[Mapping[str, Any]],
    chosen_card_id: str | None = None,
) -> dict[str, Any] | None:
    """Resolve Soul of Windgrace's optional land return from any graveyard (tapped, under controller).

    The land card is chosen on resolution (not targeted).
    """
    if chosen_card_id is None:
        return None
    for card in graveyard_cards:
        if card.get("card_id") != chosen_card_id:
            continue
        if "land" not in _norm_types(card.get("types", ())):
            raise GameRuleError("Soul of Windgrace can only return a land card")
        return {
            "card_id": chosen_card_id,
            "from_owner": card.get("owner"),
            "to_zone": "battlefield",
            "controller": controller,
            "tapped": True,
        }
    raise GameRuleError(f"Chosen land card {chosen_card_id!r} not found in any graveyard")


# ---------------------------------------------------------------------------
# Tekuthal, Inquiry Dominus
# ---------------------------------------------------------------------------


def tekuthal_proliferate_count(base_count: int = 1, *, tekuthal_copies: int = 1) -> int:
    """Apply Tekuthal's replacement effect: proliferate twice instead per copy (CR 614.5)."""
    if base_count < 0 or tekuthal_copies < 0:
        raise GameRuleError("counts must be non-negative")
    return base_count * (2 ** tekuthal_copies)


def tekuthal_proliferate_step(
    *,
    battlefield_permanents: Mapping[str, Mapping[str, int]],
    players: Mapping[str, Mapping[str, int]],
    chosen_permanents: Iterable[str] = (),
    chosen_players: Iterable[str] = (),
) -> dict[str, Any]:
    """Execute one proliferate action with CR 701.34 & CR 704.5q (+1/+1 and -1/-1 cancellation).

    - Only battlefield permanents and players that already have at least one counter may be chosen.
    - Choosing zero permanents and zero players is legal; proliferate triggers still fire.
    - Each chosen permanent/player gets one additional counter of EVERY kind it already has.
    """
    updated_perms: dict[str, dict[str, int]] = {
        pid: dict(counters) for pid, counters in battlefield_permanents.items()
    }
    updated_players: dict[str, dict[str, int]] = {
        pl: dict(counters) for pl, counters in players.items()
    }

    for pid in set(chosen_permanents):
        if pid not in updated_perms:
            raise GameRuleError(f"Cannot proliferate non-battlefield permanent {pid!r}")
        counters = {k: v for k, v in updated_perms[pid].items() if v > 0}
        if not counters:
            raise GameRuleError(f"Permanent {pid!r} has no counters to proliferate")
        for kind in list(counters):
            counters[kind] += 1
        # CR 704.5q: +1/+1 and -1/-1 counters cancel in pairs as a state-based action.
        plus = counters.get("+1/+1", 0)
        minus = counters.get("-1/-1", 0)
        if plus > 0 and minus > 0:
            cancel = min(plus, minus)
            counters["+1/+1"] = plus - cancel
            counters["-1/-1"] = minus - cancel
            if counters["+1/+1"] == 0:
                del counters["+1/+1"]
            if counters["-1/-1"] == 0:
                del counters["-1/-1"]
        updated_perms[pid] = counters

    for pl in set(chosen_players):
        if pl not in updated_players:
            raise GameRuleError(f"Unknown player {pl!r}")
        counters = {k: v for k, v in updated_players[pl].items() if v > 0}
        if not counters:
            raise GameRuleError(f"Player {pl!r} has no counters to proliferate")
        for kind in list(counters):
            counters[kind] += 1
        updated_players[pl] = counters

    return {
        "triggered_proliferate": True,
        "permanents": updated_perms,
        "players": updated_players,
    }


def tekuthal_activate_indestructible(
    *,
    controller: str,
    source_id: str,
    generic_mana_paid: int,
    phyrexian_payments: Sequence[str],
    removals: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Validate Tekuthal's activated ability: {1}{U/P}{U/P}, remove 3 counters from other A/C/PW you control."""
    if generic_mana_paid < 1:
        raise GameRuleError("Tekuthal's ability requires {1} generic mana")
    if len(phyrexian_payments) != 2:
        raise GameRuleError("Tekuthal's ability requires two {U/P} payments")
    life_paid = 0
    blue_paid = 0
    for payment in phyrexian_payments:
        if payment == "U":
            blue_paid += 1
        elif payment == "2_life":
            life_paid += 2
        else:
            raise GameRuleError(f"Invalid Phyrexian blue payment: {payment!r}")

    total_removed = 0
    for entry in removals:
        pid = entry.get("permanent_id")
        if pid == source_id:
            raise GameRuleError("Cannot remove counters from Tekuthal itself")
        if entry.get("controller") != controller:
            raise GameRuleError("Counters must be removed from permanents you control")
        types = _norm_types(entry.get("types", ()))
        if not (types & {"artifact", "creature", "planeswalker"}):
            raise GameRuleError("Counters must be removed from artifacts, creatures, or planeswalkers")
        amount = int(entry.get("amount", 0))
        available = int(entry.get("available", 0))
        if amount <= 0 or amount > available:
            raise GameRuleError("Invalid counter removal amount")
        total_removed += amount

    if total_removed != 3:
        raise GameRuleError(f"Must remove exactly 3 counters, got {total_removed}")

    return {
        "blue_paid": blue_paid,
        "life_paid": life_paid,
        "counters_removed": total_removed,
        "indestructible_counter_added": True,
    }


__all__ = [
    "COLORS_FIVE",
    "LUX_ARTILLERY_CAPABILITY",
    "LUX_ARTILLERY_DEPS",
    "LUX_ARTILLERY_NAME",
    "LUX_ARTILLERY_ORACLE_ID",
    "MOXITE_REFINERY_CAPABILITY",
    "MOXITE_REFINERY_DEPS",
    "MOXITE_REFINERY_NAME",
    "MOXITE_REFINERY_ORACLE_ID",
    "P2_SA_44_CARDS",
    "PLANETARY_ANNIHILATION_CAPABILITY",
    "PLANETARY_ANNIHILATION_DEPS",
    "PLANETARY_ANNIHILATION_NAME",
    "PLANETARY_ANNIHILATION_ORACLE_ID",
    "SOLAR_ARRAY_CAPABILITY",
    "SOLAR_ARRAY_DEPS",
    "SOLAR_ARRAY_NAME",
    "SOLAR_ARRAY_ORACLE_ID",
    "SOUL_OF_WINDGRACE_CAPABILITY",
    "SOUL_OF_WINDGRACE_DEPS",
    "SOUL_OF_WINDGRACE_NAME",
    "SOUL_OF_WINDGRACE_ORACLE_ID",
    "TEKUTHAL_CAPABILITY",
    "TEKUTHAL_DEPS",
    "TEKUTHAL_NAME",
    "TEKUTHAL_ORACLE_ID",
    "WIRED_CAPABILITIES",
    "P2Sa44CardSpec",
    "apply_sunburst_entry_counters",
    "lux_artillery_cast_trigger",
    "lux_artillery_end_step_resolve",
    "lux_artillery_end_step_should_trigger",
    "lux_artillery_total_counters",
    "moxite_refinery_activate",
    "planetary_annihilation_resolve",
    "solar_array_activate_mana",
    "solar_array_consume_on_spell_cast",
    "soul_of_windgrace_resolve_land_return",
    "soul_of_windgrace_trigger_count",
    "sunburst_color_count",
    "tekuthal_activate_indestructible",
    "tekuthal_proliferate_count",
    "tekuthal_proliferate_step",
]

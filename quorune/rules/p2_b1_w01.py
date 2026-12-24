"""Shared-mechanic rule helpers for P2 Batch 1 worker ``p2-w01`` (bundle ``p2-b1-07``).

Cards covered:
- Ruthless Radrat (non-mana ``Squad—Exile four cards from your graveyard`` + Menace)
- Vexing Radgull (combat damage to player -> 2 rad counters if 0, else proliferate + Flying)
- Young Deathclaws (grants scavenge with cost = mana cost to creature cards in graveyard + Menace)
- Erdwal Illuminator (first time you investigate each turn -> investigate an additional time + Flying)
- Eye of Duskmantle (play lands / cast spells from graveyard surveilled this turn, life = MV + Flying, lifelink)
- Feather, Radiant Arbiter (noncreature spell targeting only Feather -> pay {2} per other creature to copy + Flying, lifelink)

No locked engine/compiler/registry shard files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .p2_common import (
    apnap_order,
    is_creature,
    is_land,
    mana_value_from_cost,
    non_empty_str,
    require_nonneg_int,
    split_type_line,
    state_replay_hash,
)

FAMILY_ID = "p2-b1-07-w01"
FAMILY_CARDS = (
    "Ruthless Radrat",
    "Vexing Radgull",
    "Young Deathclaws",
    "Erdwal Illuminator",
    "Eye of Duskmantle",
    "Feather, Radiant Arbiter",
)

RUTHLESS_RADRAT_SQUAD_EXILE_COUNT = 4
VEXING_RADGULL_RAD_AMOUNT = 2
FEATHER_COPY_GENERIC_COST = 2

__all__ = [
    "FAMILY_CARDS",
    "FAMILY_ID",
    "FEATHER_COPY_GENERIC_COST",
    "RUTHLESS_RADRAT_SQUAD_EXILE_COUNT",
    "VEXING_RADGULL_RAD_AMOUNT",
    "can_activate_granted_scavenge",
    "can_cast_or_play_from_surveilled_graveyard",
    "can_feather_trigger",
    "can_pay_ruthless_radrat_squad",
    "erdwal_illuminator_triggers",
    "pay_ruthless_radrat_squad",
    "resolve_erdwal_illuminator_trigger",
    "resolve_eye_of_duskmantle_cast_cost",
    "resolve_feather_copy_trigger",
    "resolve_granted_scavenge",
    "resolve_ruthless_radrat_squad_etb",
    "resolve_vexing_radgull_trigger",
    "vexing_radgull_triggers",
]


def _card_id(card: Mapping[str, Any]) -> str:
    raw = card.get("id") or card.get("object_id") or card.get("card_id") or card.get("name")
    return non_empty_str(raw, field="card id")


def _card_types(card: Mapping[str, Any]) -> frozenset[str]:
    primary, _ = split_type_line(str(card.get("type_line", "")))
    extra = {str(t).strip().casefold() for t in card.get("card_types", ()) if str(t).strip()}
    return primary | extra


def _has_x_cost(mana_cost: str | None) -> bool:
    return bool(mana_cost and "{X}" in mana_cost.upper())


# ---------------------------------------------------------------------------
# 1. Ruthless Radrat ({1}{B}{B} Creature — Rat Mutant, 2/2)
#    Squad—Exile four cards from your graveyard.
#    Menace
# ---------------------------------------------------------------------------


def can_pay_ruthless_radrat_squad(
    graveyard: Sequence[Mapping[str, Any]],
    *,
    times: int,
    chosen_ids: Sequence[str] | None = None,
) -> bool:
    """Return True iff the player can pay Ruthless Radrat's squad cost ``times`` times."""
    n = require_nonneg_int(times, label="times")
    if n == 0:
        return chosen_ids is None or len(chosen_ids) == 0
    needed = n * RUTHLESS_RADRAT_SQUAD_EXILE_COUNT
    gy_ids = [_card_id(c) for c in graveyard]
    if len(gy_ids) < needed:
        return False
    if chosen_ids is None:
        return True
    if len(chosen_ids) != needed or len(set(chosen_ids)) != needed:
        return False
    gy_set = set(gy_ids)
    return all(cid in gy_set for cid in chosen_ids)


def pay_ruthless_radrat_squad(
    graveyard: Sequence[Mapping[str, Any]],
    *,
    times: int,
    chosen_ids: Sequence[str],
) -> dict[str, Any]:
    """Pay Ruthless Radrat's additional squad cost atomically as part of casting.

    Per ruling (2024-03-08), exiling cards from the graveyard is part of casting
    and cannot be responded to with graveyard hate before the cast completes.
    """
    n = require_nonneg_int(times, label="times")
    needed = n * RUTHLESS_RADRAT_SQUAD_EXILE_COUNT
    if not can_pay_ruthless_radrat_squad(graveyard, times=n, chosen_ids=chosen_ids):
        raise ValueError(
            f"Ruthless Radrat squad x{n} requires exactly {needed} distinct cards in graveyard"
        )
    chosen_set = set(chosen_ids)
    exiled = [dict(c) for c in graveyard if _card_id(c) in chosen_set]
    remaining = [dict(c) for c in graveyard if _card_id(c) not in chosen_set]
    return {
        "card": "Ruthless Radrat",
        "times_paid": n,
        "exiled_cards": tuple(exiled),
        "remaining_graveyard": tuple(remaining),
        "exiled_ids": tuple(chosen_ids),
        "atomic_during_cast": True,
        "replay_hash": state_replay_hash(
            {"op": "squad_pay", "times": n, "exiled": sorted(chosen_ids)}
        ),
    }


def resolve_ruthless_radrat_squad_etb(
    *,
    times_paid: int,
    spell_countered: bool = False,
    had_squad_on_battlefield: bool = True,
    source_left_battlefield: bool = False,
    controller: str,
    last_known_snapshot: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve Ruthless Radrat's squad ETB trigger.

    Rulings (2024-03-08):
    - If countered, squad never triggers (0 tokens).
    - If it lost squad before/on battlefield, squad doesn't trigger (0 tokens).
    - If it leaves the battlefield before the trigger resolves, tokens are still created.
    - All tokens enter simultaneously and are not cast.
    """
    ctrl = non_empty_str(controller, field="controller")
    n = require_nonneg_int(times_paid, label="times_paid")
    if spell_countered or not had_squad_on_battlefield or n == 0:
        return {
            "triggered": False,
            "tokens_created": (),
            "simultaneous_entry": True,
            "were_cast": False,
            "source_left_battlefield": bool(source_left_battlefield),
        }
    snapshot = dict(last_known_snapshot or {
        "name": "Ruthless Radrat",
        "mana_cost": "{1}{B}{B}",
        "type_line": "Creature — Rat Mutant",
        "power": 2,
        "toughness": 2,
        "keywords": ("menace", "squad"),
    })
    tokens = tuple(
        {
            **snapshot,
            "controller": ctrl,
            "is_token": True,
            "is_copy": True,
            "was_cast": False,
            "token_index": idx,
        }
        for idx in range(n)
    )
    return {
        "triggered": True,
        "tokens_created": tokens,
        "simultaneous_entry": True,
        "were_cast": False,
        "source_left_battlefield": bool(source_left_battlefield),
        "replay_hash": state_replay_hash(
            {"op": "squad_etb", "controller": ctrl, "count": n, "lki": source_left_battlefield}
        ),
    }


# ---------------------------------------------------------------------------
# 2. Vexing Radgull ({1}{U} Creature — Bird Mutant, 1/2)
#    Flying
#    Whenever this creature deals combat damage to a player, that player gets
#    two rad counters if they don't have any rad counters. Otherwise, proliferate.
# ---------------------------------------------------------------------------


def vexing_radgull_triggers(event: Mapping[str, Any], source_id: str) -> bool:
    """Return True iff ``event`` triggers Vexing Radgull's combat-damage trigger."""
    sid = non_empty_str(source_id, field="source_id")
    if str(event.get("source_id", "")) != sid:
        return False
    if not bool(event.get("combat", False)):
        return False
    if str(event.get("target_kind", "")).casefold() != "player":
        return False
    return require_nonneg_int(event.get("amount", 0), label="amount") > 0


def resolve_vexing_radgull_trigger(
    *,
    damaged_player: str,
    player_counters: Mapping[str, Mapping[str, int]],
    permanent_counters: Mapping[str, Mapping[str, int]] | None = None,
    chosen_players: Iterable[str] = (),
    chosen_permanents: Iterable[str] = (),
) -> dict[str, Any]:
    """Resolve Vexing Radgull's conditional rad/proliferate trigger.

    If ``damaged_player`` has 0 rad counters on resolution, they get 2 rad counters.
    Otherwise, proliferate: each chosen player/permanent (any number, including 0)
    gains one additional counter of each kind already present on it.
    """
    target = non_empty_str(damaged_player, field="damaged_player")
    p_state: dict[str, dict[str, int]] = {
        pid: {k: require_nonneg_int(v, label=f"player[{pid}].{k}") for k, v in cmap.items() if v > 0}
        for pid, cmap in player_counters.items()
    }
    perm_state: dict[str, dict[str, int]] = {
        oid: {k: require_nonneg_int(v, label=f"perm[{oid}].{k}") for k, v in cmap.items() if v > 0}
        for oid, cmap in (permanent_counters or {}).items()
    }
    current_rad = p_state.get(target, {}).get("rad", 0)
    if current_rad == 0:
        p_state.setdefault(target, {})["rad"] = VEXING_RADGULL_RAD_AMOUNT
        return {
            "branch": "add_rad",
            "damaged_player": target,
            "rad_added": VEXING_RADGULL_RAD_AMOUNT,
            "proliferated_players": (),
            "proliferated_permanents": (),
            "player_counters": p_state,
            "permanent_counters": perm_state,
            "replay_hash": state_replay_hash({"op": "radgull_rad", "target": target, "p": p_state}),
        }

    # Otherwise: proliferate. Deduplicate while preserving deterministic order.
    prolif_players: list[str] = []
    seen_p: set[str] = set()
    for pid in chosen_players:
        if pid in seen_p:
            continue
        seen_p.add(pid)
        cmap = p_state.get(pid)
        if cmap:
            for ctype in list(cmap.keys()):
                cmap[ctype] += 1
            prolif_players.append(pid)

    prolif_perms: list[str] = []
    seen_o: set[str] = set()
    for oid in chosen_permanents:
        if oid in seen_o:
            continue
        seen_o.add(oid)
        cmap = perm_state.get(oid)
        if cmap:
            for ctype in list(cmap.keys()):
                cmap[ctype] += 1
            prolif_perms.append(oid)

    return {
        "branch": "proliferate",
        "damaged_player": target,
        "rad_added": 0,
        "proliferated_players": tuple(prolif_players),
        "proliferated_permanents": tuple(prolif_perms),
        "player_counters": p_state,
        "permanent_counters": perm_state,
        "replay_hash": state_replay_hash(
            {
                "op": "radgull_proliferate",
                "target": target,
                "pp": prolif_players,
                "po": prolif_perms,
                "p": p_state,
                "o": perm_state,
            }
        ),
    }


# ---------------------------------------------------------------------------
# 3. Young Deathclaws ({2}{B}{G} Creature — Lizard Mutant, 4/2)
#    Menace
#    Each creature card in your graveyard has scavenge. The scavenge cost is
#    equal to its mana cost.
# ---------------------------------------------------------------------------


def can_activate_granted_scavenge(
    card: Mapping[str, Any],
    *,
    young_deathclaws_on_battlefield: bool,
    zone: str,
    controller: str,
    card_owner: str,
    is_sorcery_timing: bool,
    target_is_creature_on_battlefield: bool,
) -> bool:
    """Return True iff Young Deathclaws grants activatable scavenge to ``card``."""
    if not young_deathclaws_on_battlefield:
        return False
    if str(zone).casefold() != "graveyard":
        return False
    if controller != card_owner:
        return False
    if not is_creature(str(card.get("type_line", ""))):
        return False
    if not is_sorcery_timing:
        return False
    return bool(target_is_creature_on_battlefield)


def resolve_granted_scavenge(
    card: Mapping[str, Any],
    *,
    target_id: str,
    young_deathclaws_on_battlefield: bool,
    zone: str,
    controller: str,
    card_owner: str,
    is_sorcery_timing: bool,
    target_is_creature_on_battlefield: bool,
) -> dict[str, Any]:
    """Compute cost and resolution payload for Young Deathclaws' granted scavenge.

    Rulings (2024-03-08):
    - Cost is the card's exact mana cost (including colored mana) + exile from GY.
    - If mana cost contains ``{X}``, X is 0.
    - Number of +1/+1 counters equals the card's power as it last existed in the GY.
    """
    tid = non_empty_str(target_id, field="target_id")
    if not can_activate_granted_scavenge(
        card,
        young_deathclaws_on_battlefield=young_deathclaws_on_battlefield,
        zone=zone,
        controller=controller,
        card_owner=card_owner,
        is_sorcery_timing=is_sorcery_timing,
        target_is_creature_on_battlefield=target_is_creature_on_battlefield,
    ):
        raise ValueError("Granted scavenge activation is illegal in the current state")
    mana_cost = str(card.get("mana_cost") or "")
    x_forced_zero = _has_x_cost(mana_cost)
    raw_power = card.get("power", 0)
    try:
        power_val = max(0, int(raw_power))
    except (TypeError, ValueError):
        power_val = 0
    return {
        "card_id": _card_id(card),
        "target_id": tid,
        "exile_as_cost": True,
        "scavenge_mana_cost": mana_cost,
        "mana_value_x_zero": mana_value_from_cost(mana_cost) if mana_cost else 0,
        "x_forced_zero": x_forced_zero,
        "plus_one_counters": power_val,
        "replay_hash": state_replay_hash(
            {"op": "granted_scavenge", "card": _card_id(card), "target": tid, "counters": power_val}
        ),
    }


# ---------------------------------------------------------------------------
# 4. Erdwal Illuminator ({1}{U} Creature — Spirit, 1/3)
#    Flying
#    Whenever you investigate for the first time each turn, investigate an
#    additional time.
# ---------------------------------------------------------------------------


def erdwal_illuminator_triggers(
    event: Mapping[str, Any],
    *,
    controller: str,
    investigated_count_this_turn_before: int,
    already_triggered_this_turn: bool,
) -> bool:
    """Return True iff Erdwal Illuminator triggers on this investigate event."""
    if str(event.get("kind", "")).casefold() != "investigate":
        return False
    if str(event.get("player", "")) != controller:
        return False
    if already_triggered_this_turn:
        return False
    return require_nonneg_int(investigated_count_this_turn_before, label="count") == 0


def resolve_erdwal_illuminator_trigger(
    *,
    controller: str,
    clue_token_count: int,
) -> dict[str, Any]:
    """Resolve Erdwal Illuminator's trigger: investigate one additional time."""
    ctrl = non_empty_str(controller, field="controller")
    current = require_nonneg_int(clue_token_count, label="clue_token_count")
    return {
        "controller": ctrl,
        "additional_investigate": 1,
        "clue_token_count_after": current + 1,
        "triggered_this_turn": True,
        "replay_hash": state_replay_hash(
            {"op": "erdwal_investigate", "controller": ctrl, "clues": current + 1}
        ),
    }


# ---------------------------------------------------------------------------
# 5. Eye of Duskmantle ({5}{B}{B} Creature — Eye, 3/8)
#    Flying, lifelink
#    You may play lands and cast spells from among cards in your graveyard
#    you've surveilled this turn. If you cast a spell this way, you pay life
#    equal to its mana value rather than paying its mana cost.
# ---------------------------------------------------------------------------


def can_cast_or_play_from_surveilled_graveyard(
    card: Mapping[str, Any],
    *,
    eye_on_battlefield: bool,
    zone: str,
    controller: str,
    card_owner: str,
    surveilled_into_gy_this_turn_ids: Iterable[str],
    turn_number: int,
    card_surveilled_turn: int | None,
    land_plays_remaining: int = 1,
    has_timing: bool = True,
) -> bool:
    """Return True iff ``card`` may be played or cast via Eye of Duskmantle.

    Rulings (2024-02-02):
    - Must have been put into the graveyard *while surveilling* this turn
      (not left on top and later milled/discarded).
    - Lands still obey normal land-play limits and timing.
    """
    if not eye_on_battlefield:
        return False
    if str(zone).casefold() != "graveyard":
        return False
    if controller != card_owner:
        return False
    cid = _card_id(card)
    if cid not in set(surveilled_into_gy_this_turn_ids):
        return False
    if card_surveilled_turn is None or card_surveilled_turn != turn_number:
        return False
    if not has_timing:
        return False
    if is_land(str(card.get("type_line", ""))):
        return require_nonneg_int(land_plays_remaining, label="land_plays_remaining") > 0
    return True


def resolve_eye_of_duskmantle_cast_cost(
    card: Mapping[str, Any],
    *,
    life_total: int,
    chosen_alternative_cost: str | None = None,
    additional_costs: Sequence[str] = (),
) -> dict[str, Any]:
    """Compute alternative life-payment cost for casting a spell via Eye of Duskmantle.

    Rulings (2024-02-02):
    - Only alternative cost allowed is paying life equal to mana value.
    - If spell has ``{X}`` in its mana cost, X must be 0.
    - Additional costs (e.g. kicker) may still / must be paid normally.
    """
    if chosen_alternative_cost is not None:
        raise ValueError("Cannot use another alternative cost with Eye of Duskmantle")
    if is_land(str(card.get("type_line", ""))):
        raise ValueError("Lands are played, not cast with life cost")
    mana_cost = str(card.get("mana_cost") or "")
    life_cost = mana_value_from_cost(mana_cost) if mana_cost else 0
    if life_total < life_cost:
        raise ValueError(f"Insufficient life ({life_total}) to pay life cost ({life_cost})")
    return {
        "card_id": _card_id(card),
        "alternative_cost_kind": "pay_life_equal_to_mv",
        "life_paid": life_cost,
        "life_after": life_total - life_cost,
        "x_forced_zero": _has_x_cost(mana_cost),
        "additional_costs": tuple(additional_costs),
        "replay_hash": state_replay_hash(
            {"op": "eye_duskmantle_cast", "card": _card_id(card), "life_paid": life_cost}
        ),
    }


# ---------------------------------------------------------------------------
# 6. Feather, Radiant Arbiter ({R}{W}{W} Legendary Creature — Angel, 4/3)
#    Flying, lifelink
#    Whenever you cast a noncreature spell that targets only Feather, you may
#    choose any number of other creatures that spell could target and pay {2}
#    for each of those creatures. If you do, for each of those creatures, copy
#    that spell. The copy targets that creature. (Copies of permanent spells
#    become tokens.)
# ---------------------------------------------------------------------------


def can_feather_trigger(
    spell: Mapping[str, Any],
    *,
    caster: str,
    feather_controller: str,
    feather_id: str,
    target_ids: Sequence[str],
    is_copy: bool = False,
) -> bool:
    """Return True iff casting ``spell`` triggers Feather, Radiant Arbiter.

    Rulings (2024-02-02):
    - Spell copies are not cast and never trigger Feather.
    - Spell must be a noncreature spell cast by Feather's controller.
    - Must have at least one target, and EVERY target must be Feather (no other
      object or player; multiple targets all pointing at Feather DO trigger).
    """
    if is_copy:
        return False
    if caster != feather_controller:
        return False
    if "creature" in _card_types(spell):
        return False
    if not target_ids:
        return False
    return all(tid == feather_id for tid in target_ids)


def resolve_feather_copy_trigger(
    spell: Mapping[str, Any],
    *,
    feather_id: str,
    controller: str,
    chosen_creatures: Sequence[str],
    legal_target_ids: Iterable[str],
    generic_mana_available: int,
    seats: Sequence[str] = (),
    active_seat: str = "",
) -> dict[str, Any]:
    """Resolve Feather, Radiant Arbiter's copy trigger.

    Rulings (2024-02-02):
    - Choose any number (0+) of other creatures the spell could legally target.
    - Pay {2} per chosen creature.
    - Copies are placed on the stack (not cast), keep modes and X value, target
      only the assigned creature, and permanent spell copies become tokens on
      resolution (not "created").
    - Original spell stays beneath the copies and resolves last.
    """
    ctrl = non_empty_str(controller, field="controller")
    legal_set = set(legal_target_ids)
    # Deduplicate while preserving controller's chosen order.
    deduped: list[str] = []
    seen: set[str] = set()
    for cid in chosen_creatures:
        if cid == feather_id:
            raise ValueError("Feather copy trigger may only choose other creatures")
        if cid not in legal_set:
            raise ValueError(f"Chosen creature {cid!r} is not a legal target for the spell")
        if cid not in seen:
            seen.add(cid)
            deduped.append(cid)

    mana_needed = len(deduped) * FEATHER_COPY_GENERIC_COST
    avail = require_nonneg_int(generic_mana_available, label="generic_mana_available")
    if avail < mana_needed:
        raise ValueError(f"Need {mana_needed} generic mana to copy {len(deduped)} time(s), have {avail}")

    types = _card_types(spell)
    is_permanent_spell = bool(types & {"artifact", "battle", "creature", "enchantment", "planeswalker"})
    copies = tuple(
        {
            "source_spell": _card_id(spell),
            "controller": ctrl,
            "is_copy": True,
            "was_cast": False,
            "targets": (cid,),
            "modes": tuple(spell.get("modes", ())),
            "x_value": spell.get("x_value"),
            "becomes_token_on_resolve": is_permanent_spell,
            "counts_as_token_created": False,
        }
        for cid in deduped
    )
    order = apnap_order(seats, active_seat) if seats and active_seat else (ctrl,)
    return {
        "controller": ctrl,
        "copies": copies,
        "copy_count": len(copies),
        "mana_paid": mana_needed,
        "generic_mana_remaining": avail - mana_needed,
        "original_resolves_last": True,
        "turn_order": order,
        "replay_hash": state_replay_hash(
            {"op": "feather_copy", "spell": _card_id(spell), "targets": deduped, "mana": mana_needed}
        ),
    }

"""Shared-mechanic helpers for the ``p2-b25-burn-dmg`` burn/damage family.

Cards covered:
- Terra Ravager (attack trigger: +X/+0 until EOT where X = defending player's lands at resolution)
- Theater of Horrors (upkeep exile top, cast/play during your turn if opponent lost life, {3}{R} ping)
- Wildfire Devils (ETB & upkeep: random player exiles instant/sorcery from GY, copy & free-cast)
- Bitter Feud (ETB choose two players; symmetric damage doubling with player-ordered replacements)
- Enchanter's Bane (end step: target enchantment deals MV damage to controller unless sacrificed)
- Everlasting Torment (no life gain, damage can't be prevented, all damage has wither)
- Flameblast Dragon (flying; attack trigger targets on trigger, pays {X}{R} on resolution for X damage)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import random
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "p2-b25-burn-dmg"

FAMILY_CARDS = (
    "Terra Ravager",
    "Theater of Horrors",
    "Wildfire Devils",
    "Bitter Feud",
    "Enchanter's Bane",
    "Everlasting Torment",
    "Flameblast Dragon",
)

ANY_TARGET_KINDS = frozenset({"player", "creature", "planeswalker", "battle"})


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _has_type(card_or_perm: Mapping[str, Any], type_name: str) -> bool:
    needle = type_name.casefold()
    raw_types = card_or_perm.get("types")
    if isinstance(raw_types, (list, tuple, set, frozenset)):
        if any(str(t).strip().casefold() == needle for t in raw_types):
            return True
    type_line = str(card_or_perm.get("type_line", "")).casefold()
    if type_line:
        tokens = type_line.replace("—", " ").replace("-", " ").split()
        if needle in tokens:
            return True
    return bool(card_or_perm.get(f"is_{needle}", False))


# ---------------------------------------------------------------------------
# Terra Ravager ({2}{R}{R} Creature — Elemental Beast, 0/4)
# ---------------------------------------------------------------------------


def terra_ravager_land_count(
    permanents: Iterable[Mapping[str, Any]],
    defending_player: str,
) -> int:
    """Count lands controlled by ``defending_player`` on the battlefield."""
    if not defending_player:
        raise ValueError("defending_player must be non-empty")
    count = 0
    for perm in permanents:
        zone = str(perm.get("zone", "battlefield")).strip().casefold()
        if zone != "battlefield":
            continue
        if perm.get("phased_out", False):
            continue
        if perm.get("controller") != defending_player:
            continue
        if _has_type(perm, "land"):
            count += 1
    return count


def resolve_terra_ravager_attack_trigger(
    source_ref: str,
    creature: Mapping[str, Any],
    defending_player: str | None,
    permanents_at_resolution: Iterable[Mapping[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Resolve Terra Ravager's attack trigger using the land count at resolution.

    Per ruling (2013-10-17): Count the number of lands the defending player
    controls when the ability resolves to determine the value of X.
    """
    if not defending_player:
        x_value = 0
    else:
        x_value = terra_ravager_land_count(permanents_at_resolution, defending_player)
    updated = dict(creature)
    base_power = int(updated.get("power", 0))
    updated["power"] = base_power + x_value
    eot_mods = list(updated.get("eot_modifiers", ()))
    eot_mods.append({"source_ref": source_ref, "power_delta": x_value, "toughness_delta": 0})
    updated["eot_modifiers"] = eot_mods
    result = {
        "source_ref": source_ref,
        "defending_player": defending_player,
        "x_value": x_value,
        "power_bonus": x_value,
        "toughness_bonus": 0,
        "duration": "end_of_turn",
    }
    return updated, result


# ---------------------------------------------------------------------------
# Theater of Horrors ({1}{B}{R} Enchantment)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TheaterOfHorrorsState:
    """Tracked state for a Theater of Horrors permanent."""

    source_ref: str
    controller: str
    exiled_cards: tuple[dict[str, Any], ...] = ()
    opponent_lost_life_this_turn: bool = False
    active_turn_owner: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_ref": self.source_ref,
            "controller": self.controller,
            "exiled_cards": [dict(c) for c in self.exiled_cards],
            "opponent_lost_life_this_turn": self.opponent_lost_life_this_turn,
            "active_turn_owner": self.active_turn_owner,
        }


def theater_upkeep_exile(
    state: TheaterOfHorrorsState,
    library: Sequence[Mapping[str, Any]],
) -> tuple[tuple[dict[str, Any], ...], TheaterOfHorrorsState, dict[str, Any] | None]:
    """At the beginning of your upkeep, exile the top card of your library."""
    if not library:
        return (), state, None
    top = dict(library[0])
    top["zone"] = "exile"
    top["exiled_with"] = state.source_ref
    remaining = tuple(dict(c) for c in library[1:])
    new_state = TheaterOfHorrorsState(
        source_ref=state.source_ref,
        controller=state.controller,
        exiled_cards=state.exiled_cards + (top,),
        opponent_lost_life_this_turn=state.opponent_lost_life_this_turn,
        active_turn_owner=state.active_turn_owner,
    )
    return remaining, new_state, top


def theater_record_life_loss(
    state: TheaterOfHorrorsState,
    *,
    player: str,
    amount: int,
    opponents: Iterable[str],
) -> TheaterOfHorrorsState:
    """Record life loss; persists even if that opponent later leaves the game."""
    if amount <= 0 or player not in set(opponents):
        return state
    return TheaterOfHorrorsState(
        source_ref=state.source_ref,
        controller=state.controller,
        exiled_cards=state.exiled_cards,
        opponent_lost_life_this_turn=True,
        active_turn_owner=state.active_turn_owner,
    )


def theater_record_damage_to_player(
    state: TheaterOfHorrorsState,
    *,
    player: str,
    damage: int,
    opponents: Iterable[str],
    causes_life_loss: bool = True,
) -> TheaterOfHorrorsState:
    """Damage dealt to a player causes that player to lose that much life."""
    if not causes_life_loss or damage <= 0:
        return state
    return theater_record_life_loss(state, player=player, amount=damage, opponents=opponents)


def theater_end_turn(
    state: TheaterOfHorrorsState,
    *,
    next_turn_owner: str | None = None,
) -> TheaterOfHorrorsState:
    """Clear turn-scoped opponent life-loss flag when the turn ends."""
    return TheaterOfHorrorsState(
        source_ref=state.source_ref,
        controller=state.controller,
        exiled_cards=state.exiled_cards,
        opponent_lost_life_this_turn=False,
        active_turn_owner=next_turn_owner,
    )


def theater_record_player_left(
    state: TheaterOfHorrorsState,
    departed_player: str,
) -> TheaterOfHorrorsState:
    """Per ruling (2019-01-25): if an opponent lost life this turn then left, flag stays True."""
    _ = departed_player
    return state


def can_play_from_theater(
    state: TheaterOfHorrorsState,
    card_id: str,
    *,
    current_turn_owner: str,
    is_main_phase: bool = True,
    stack_empty: bool = True,
    land_plays_remaining: int = 1,
    has_flash: bool = False,
) -> tuple[bool, str | None]:
    """Check whether ``card_id`` may be played/cast from Theater of Horrors exile."""
    if current_turn_owner != state.controller:
        return False, "not_your_turn"
    if not state.opponent_lost_life_this_turn:
        return False, "no_opponent_lost_life_this_turn"
    card = next((c for c in state.exiled_cards if c.get("id") == card_id), None)
    if card is None:
        return False, "not_in_exile"
    if _has_type(card, "land"):
        if not is_main_phase:
            return False, "land_requires_main_phase"
        if not stack_empty:
            return False, "land_requires_empty_stack"
        if land_plays_remaining <= 0:
            return False, "no_land_plays_remaining"
        return True, None
    is_instant = _has_type(card, "instant")
    if not is_instant and not has_flash:
        if not is_main_phase or not stack_empty:
            return False, "illegal_timing"
    return True, None


def play_from_theater(
    state: TheaterOfHorrorsState,
    card_id: str,
    *,
    current_turn_owner: str,
    is_main_phase: bool = True,
    stack_empty: bool = True,
    land_plays_remaining: int = 1,
    has_flash: bool = False,
) -> tuple[TheaterOfHorrorsState, bool, str | None, dict[str, Any] | None]:
    """Play or cast an exiled card, removing it from exile so it cannot be reused."""
    ok, reason = can_play_from_theater(
        state,
        card_id,
        current_turn_owner=current_turn_owner,
        is_main_phase=is_main_phase,
        stack_empty=stack_empty,
        land_plays_remaining=land_plays_remaining,
        has_flash=has_flash,
    )
    if not ok:
        return state, False, reason, None
    played = next(c for c in state.exiled_cards if c.get("id") == card_id)
    remaining = tuple(c for c in state.exiled_cards if c.get("id") != card_id)
    new_state = TheaterOfHorrorsState(
        source_ref=state.source_ref,
        controller=state.controller,
        exiled_cards=remaining,
        opponent_lost_life_this_turn=state.opponent_lost_life_this_turn,
        active_turn_owner=state.active_turn_owner,
    )
    return new_state, True, None, dict(played)


def resolve_theater_activated_damage(
    state: TheaterOfHorrorsState,
    *,
    target: Mapping[str, Any] | None,
    opponents: Iterable[str],
    mana_paid_3r: bool = True,
    damage_prevented: bool = False,
) -> tuple[TheaterOfHorrorsState, dict[str, Any]]:
    """Resolve ``{3}{R}: This enchantment deals 1 damage to target opponent or planeswalker.``"""
    if not mana_paid_3r:
        return state, {"status": "illegal_cost", "damage_dealt": 0}
    if target is None:
        return state, {"status": "fizzled", "reason": "missing_target", "damage_dealt": 0}
    kind = str(target.get("kind", "")).strip().casefold()
    target_id = target.get("id")
    opp_set = set(opponents)
    if kind == "player":
        if target_id not in opp_set:
            return state, {"status": "illegal_target", "reason": "not_opponent", "damage_dealt": 0}
    elif kind != "planeswalker":
        return state, {"status": "illegal_target", "reason": "not_opponent_or_planeswalker", "damage_dealt": 0}

    dealt = 0 if damage_prevented else 1
    new_state = state
    if kind == "player" and dealt > 0:
        new_state = theater_record_damage_to_player(
            state, player=str(target_id), damage=dealt, opponents=opp_set
        )
    return new_state, {
        "status": "resolved",
        "source_ref": state.source_ref,
        "target_id": target_id,
        "target_kind": kind,
        "damage_dealt": dealt,
    }


def theater_public_view(state: TheaterOfHorrorsState, viewer_seat: str) -> dict[str, Any]:
    """Return a privacy-safe view of Theater of Horrors's exiled pile."""
    entries: list[dict[str, Any]] = []
    for card in state.exiled_cards:
        if card.get("face_down", False) and viewer_seat != state.controller:
            entries.append({"id": card.get("id"), "face_down": True})
        else:
            entries.append(dict(card))
    return {
        "source_ref": state.source_ref,
        "controller": state.controller,
        "opponent_lost_life_this_turn": state.opponent_lost_life_this_turn,
        "exiled_cards": entries,
    }


# ---------------------------------------------------------------------------
# Wildfire Devils ({3}{R} Creature — Devil, 4/2)
# ---------------------------------------------------------------------------


def is_instant_or_sorcery(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` has type Instant or Sorcery."""
    return _has_type(card, "instant") or _has_type(card, "sorcery")


def resolve_wildfire_devils_trigger(
    source_ref: str,
    controller: str,
    seats: Sequence[str],
    graveyards: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    choose_card: Callable[[str, tuple[dict[str, Any], ...]], str] | None = None,
    rng: random.Random | None = None,
    want_to_cast: bool = True,
    legal_target_available: bool = True,
    chosen_alternative_cost: str | None = None,
    mandatory_additional_cost_paid: bool = True,
    optional_additional_costs: Sequence[str] = (),
    requested_x: int | None = None,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    """Resolve Wildfire Devils's ETB / upkeep trigger.

    Enforces all 2019-08-23 rulings:
    - Choose a player at random during resolution; do NOT repick if empty.
    - Chosen player chooses which instant/sorcery to exile from their graveyard.
    - Copy is created in exile and cast from exile during resolution (ignores
      sorcery timing and whose turn/phase it is).
    - If declined or uncastable, copy ceases to exist.
    - X must be 0 when casting without paying its mana cost.
    - Cannot pay alternative costs; mandatory additional costs must be paid;
      optional additional costs may be paid.
    """
    if not seats:
        raise ValueError("seats must be non-empty")
    chooser_rng = rng if rng is not None else random.Random(0)
    chosen_player = chooser_rng.choice(list(seats))
    updated_gys: dict[str, list[dict[str, Any]]] = {
        seat: [dict(c) for c in cards] for seat, cards in graveyards.items()
    }
    gy = updated_gys.get(chosen_player, [])
    eligible = tuple(dict(c) for c in gy if is_instant_or_sorcery(c))

    if not eligible:
        return updated_gys, {
            "status": "no_eligible_card",
            "source_ref": source_ref,
            "chosen_player": chosen_player,
            "exiled_card_id": None,
            "cast": False,
            "copy_ceased_to_exist": False,
        }

    if choose_card is not None:
        chosen_id = choose_card(chosen_player, eligible)
        exiled = next((c for c in eligible if c.get("id") == chosen_id), eligible[0])
    else:
        exiled = eligible[0]

    # Remove chosen card from graveyard to exile.
    removed = False
    new_gy: list[dict[str, Any]] = []
    for c in gy:
        if not removed and c.get("id") == exiled.get("id"):
            removed = True
            continue
        new_gy.append(c)
    updated_gys[chosen_player] = new_gy

    has_x = bool(exiled.get("has_x_in_cost", False)) or "{X}" in str(exiled.get("mana_cost", ""))
    effective_x = 0 if has_x else None

    if chosen_alternative_cost is not None:
        return updated_gys, {
            "status": "illegal_alternative_cost",
            "source_ref": source_ref,
            "chosen_player": chosen_player,
            "exiled_card_id": exiled.get("id"),
            "copy_zone": "exile",
            "cast": False,
            "copy_ceased_to_exist": True,
        }

    if not want_to_cast:
        return updated_gys, {
            "status": "declined",
            "source_ref": source_ref,
            "chosen_player": chosen_player,
            "exiled_card_id": exiled.get("id"),
            "copy_zone": "exile",
            "cast": False,
            "copy_ceased_to_exist": True,
        }

    if not legal_target_available:
        return updated_gys, {
            "status": "no_legal_targets",
            "source_ref": source_ref,
            "chosen_player": chosen_player,
            "exiled_card_id": exiled.get("id"),
            "copy_zone": "exile",
            "cast": False,
            "copy_ceased_to_exist": True,
        }

    if not mandatory_additional_cost_paid:
        return updated_gys, {
            "status": "unpaid_mandatory_additional_cost",
            "source_ref": source_ref,
            "chosen_player": chosen_player,
            "exiled_card_id": exiled.get("id"),
            "copy_zone": "exile",
            "cast": False,
            "copy_ceased_to_exist": True,
        }

    _ = requested_x  # Always forced to 0 when casting without paying mana cost.
    return updated_gys, {
        "status": "cast_copy",
        "source_ref": source_ref,
        "caster": controller,
        "chosen_player": chosen_player,
        "exiled_card_id": exiled.get("id"),
        "copy_zone": "exile",
        "cast_from_zone": "exile",
        "without_paying_mana_cost": True,
        "ignores_sorcery_timing": True,
        "cast": True,
        "x_value": effective_x,
        "optional_additional_costs": tuple(optional_additional_costs),
        "copy_ceased_to_exist": False,
    }


# ---------------------------------------------------------------------------
# Bitter Feud ({4}{R} Enchantment)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BitterFeudState:
    """Two-player symmetric damage-doubling state for Bitter Feud."""

    source_ref: str
    player_a: str
    player_b: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_ref": self.source_ref,
            "player_a": self.player_a,
            "player_b": self.player_b,
        }


def create_bitter_feud(
    source_ref: str,
    player_a: str,
    player_b: str,
    seats: Sequence[str] | None = None,
) -> BitterFeudState:
    """Create a Bitter Feud choosing two distinct players."""
    if player_a == player_b:
        raise ValueError("Bitter Feud must choose two distinct players")
    if seats is not None:
        seat_set = set(seats)
        if player_a not in seat_set or player_b not in seat_set:
            raise ValueError("Chosen players must be in the game")
    return BitterFeudState(source_ref=source_ref, player_a=player_a, player_b=player_b)


def bitter_feud_applies(
    feud: BitterFeudState,
    *,
    source_controller: str,
    target_player: str | None = None,
    target_permanent_controller: str | None = None,
) -> bool:
    """Return True if ``feud`` doubles damage from ``source_controller`` to the target."""
    recipient = target_player if target_player is not None else target_permanent_controller
    if recipient is None:
        return False
    return (source_controller == feud.player_a and recipient == feud.player_b) or (
        source_controller == feud.player_b and recipient == feud.player_a
    )


def apply_damage_modifiers_in_order(
    base_damage: int,
    modifiers: Sequence[Mapping[str, Any]],
    *,
    order: Sequence[int] | None = None,
) -> int:
    """Apply damage replacement/prevention modifiers in affected-player-chosen order.

    Supported modifier kinds:
    - ``{"kind": "double", "source_ref": ...}``
    - ``{"kind": "prevent", "amount": n, "source_ref": ...}``
    - ``{"kind": "add", "amount": n, "source_ref": ...}``
    """
    if base_damage <= 0:
        return 0
    indices = list(order) if order is not None else list(range(len(modifiers)))
    if sorted(indices) != list(range(len(modifiers))):
        raise ValueError("order must be a permutation of modifier indices")
    dmg = base_damage
    for idx in indices:
        if dmg <= 0:
            return 0
        mod = modifiers[idx]
        kind = str(mod.get("kind", "")).strip().casefold()
        if kind == "double":
            dmg *= 2
        elif kind == "prevent":
            dmg = max(0, dmg - max(0, int(mod.get("amount", 0))))
        elif kind == "add":
            dmg = max(0, dmg + int(mod.get("amount", 0)))
        else:
            raise ValueError(f"Unknown damage modifier kind: {kind!r}")
    return dmg


# ---------------------------------------------------------------------------
# Enchanter's Bane ({1}{R} Enchantment)
# ---------------------------------------------------------------------------


def legal_enchanters_bane_targets(
    battlefield: Iterable[Mapping[str, Any]],
    *,
    caster_seat: str | None = None,
) -> tuple[dict[str, Any], ...]:
    """Return all legal enchantment targets on the battlefield (respecting shroud/hexproof)."""
    targets: list[dict[str, Any]] = []
    for perm in battlefield:
        if str(perm.get("zone", "battlefield")).strip().casefold() != "battlefield":
            continue
        if not _has_type(perm, "enchantment"):
            continue
        if perm.get("shroud", False):
            continue
        if (
            caster_seat is not None
            and perm.get("hexproof", False)
            and perm.get("controller") != caster_seat
        ):
            continue
        targets.append(dict(perm))
    return tuple(targets)


def must_target_self_enchanters_bane(
    battlefield: Iterable[Mapping[str, Any]],
    source_ref: str,
    *,
    caster_seat: str | None = None,
) -> bool:
    """Per ruling (2018-07-13): if no other legal enchantments exist, must target self."""
    targets = legal_enchanters_bane_targets(battlefield, caster_seat=caster_seat)
    return len(targets) == 1 and targets[0].get("id") == source_ref


def resolve_enchanters_bane_trigger(
    source_ref: str,
    target_enchantment: Mapping[str, Any] | None,
    *,
    controller_sacrifices: bool = False,
) -> dict[str, Any]:
    """Resolve Enchanter's Bane's end-step trigger.

    The target enchantment itself (not Enchanter's Bane) deals damage equal to
    its mana value to its controller unless that player sacrifices it.
    """
    if target_enchantment is None or str(
        target_enchantment.get("zone", "battlefield")
    ).strip().casefold() != "battlefield":
        return {"status": "fizzled", "source_ref": source_ref, "damage_dealt": 0, "sacrificed": False}
    if not _has_type(target_enchantment, "enchantment"):
        return {"status": "fizzled", "source_ref": source_ref, "damage_dealt": 0, "sacrificed": False}

    target_id = target_enchantment.get("id")
    target_controller = target_enchantment.get("controller")
    if controller_sacrifices:
        return {
            "status": "sacrificed",
            "source_ref": source_ref,
            "target_id": target_id,
            "target_controller": target_controller,
            "sacrificed": True,
            "damage_source_id": None,
            "damage_dealt": 0,
        }
    mv = max(0, int(target_enchantment.get("mana_value", 0)))
    return {
        "status": "dealt_damage",
        "source_ref": source_ref,
        "target_id": target_id,
        "target_controller": target_controller,
        "sacrificed": False,
        "damage_source_id": target_id,
        "damage_dealt": mv,
    }


# ---------------------------------------------------------------------------
# Everlasting Torment ({2}{B/R} Enchantment)
# ---------------------------------------------------------------------------


def apply_life_change_under_torment(
    current_life: int,
    delta: int,
    *,
    torment_active: bool = True,
) -> int:
    """Apply a life delta; positive life gain becomes 0 when Everlasting Torment is active."""
    if torment_active and delta > 0:
        return current_life
    return current_life + delta


def set_life_total_under_torment(
    current_life: int,
    target_life: int,
    *,
    torment_active: bool = True,
) -> int:
    """Set life total; increases are blocked, decreases work normally."""
    if torment_active and target_life > current_life:
        return current_life
    return target_life


def can_pay_life_gain_cost(
    amount: int,
    *,
    torment_active: bool = True,
) -> tuple[bool, str | None]:
    """Costs that include life gain (e.g., Invigorate) cannot be paid under torment."""
    if torment_active and amount > 0:
        return False, "cant_gain_life"
    return True, None


def apply_life_gain_replacement_under_torment(
    amount: int,
    *,
    torment_active: bool = True,
) -> dict[str, Any]:
    """Effects replacing gaining life do nothing because players can't gain life."""
    if torment_active and amount > 0:
        return {"life_gained": 0, "replacement_triggered": False}
    return {"life_gained": max(0, amount), "replacement_triggered": amount > 0}


def resolve_damage_under_torment(
    damage: int,
    *,
    target_kind: str,
    prevention_amount: int = 0,
    is_protection_prevention: bool = False,
    redirect_to: str | None = None,
    torment_active: bool = True,
) -> dict[str, Any]:
    """Resolve damage under Everlasting Torment.

    - Damage can't be prevented (overrides all prevention including protection).
    - Redirection/replacement still works normally.
    - All damage is dealt as though its source had wither (-1/-1 counters on creatures).
    """
    _ = is_protection_prevention
    if damage <= 0:
        return {
            "damage_dealt": 0,
            "prevented": 0,
            "minus_one_counters": 0,
            "redirected_to": redirect_to,
            "has_wither": torment_active,
        }
    if torment_active:
        prevented = 0
        final_damage = damage
    else:
        prevented = min(damage, max(0, prevention_amount))
        final_damage = damage - prevented
    minus_one = final_damage if (torment_active and target_kind.casefold() == "creature") else 0
    return {
        "damage_dealt": final_damage,
        "prevented": prevented,
        "minus_one_counters": minus_one,
        "redirected_to": redirect_to,
        "has_wither": torment_active,
    }


# ---------------------------------------------------------------------------
# Flameblast Dragon ({4}{R}{R} Creature — Dragon, 5/5, Flying)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FlameblastTriggerState:
    """Attack trigger state for Flameblast Dragon (target chosen at trigger time)."""

    source_ref: str
    controller: str
    target_id: str
    target_kind: str
    target_chosen_at_trigger: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_ref": self.source_ref,
            "controller": self.controller,
            "target_id": self.target_id,
            "target_kind": self.target_kind,
            "target_chosen_at_trigger": self.target_chosen_at_trigger,
        }


def trigger_flameblast_dragon(
    source_ref: str,
    controller: str,
    target: Mapping[str, Any],
) -> FlameblastTriggerState:
    """Create the attack trigger choosing any legal target when the ability triggers."""
    kind = str(target.get("kind", "")).strip().casefold()
    if kind not in ANY_TARGET_KINDS:
        raise ValueError(f"Invalid Flameblast Dragon target kind: {kind!r}")
    target_id = target.get("id")
    if not target_id:
        raise ValueError("target must have a non-empty id")
    if target.get("shroud", False):
        raise ValueError("target has shroud")
    if target.get("hexproof", False) and target.get("controller") != controller:
        raise ValueError("target has hexproof")
    return FlameblastTriggerState(
        source_ref=source_ref,
        controller=controller,
        target_id=str(target_id),
        target_kind=kind,
    )


def resolve_flameblast_dragon_trigger(
    trigger: FlameblastTriggerState,
    *,
    target_still_legal: bool = True,
    pay_x: int | None = None,
    available_red: int = 0,
    available_generic: int = 0,
) -> dict[str, Any]:
    """Resolve Flameblast Dragon's trigger.

    Per ruling (2008-10-01): X and payment are decided on resolution; once paid,
    no player gets a response window because the ability is already resolving.
    """
    if not target_still_legal:
        return {
            "status": "fizzled",
            "source_ref": trigger.source_ref,
            "target_id": trigger.target_id,
            "damage_dealt": 0,
            "response_window_opened": False,
        }
    if pay_x is None:
        return {
            "status": "declined",
            "source_ref": trigger.source_ref,
            "target_id": trigger.target_id,
            "damage_dealt": 0,
            "response_window_opened": False,
        }
    if pay_x < 0:
        raise ValueError("pay_x must be non-negative")
    if available_red < 1 or (available_red - 1) + available_generic < pay_x:
        return {
            "status": "insufficient_mana",
            "source_ref": trigger.source_ref,
            "target_id": trigger.target_id,
            "damage_dealt": 0,
            "response_window_opened": False,
        }
    return {
        "status": "resolved",
        "source_ref": trigger.source_ref,
        "target_id": trigger.target_id,
        "target_kind": trigger.target_kind,
        "x_paid": pay_x,
        "mana_paid": f"{{{pay_x}}}{{R}}",
        "damage_dealt": pay_x,
        "response_window_opened": False,
    }


# ---------------------------------------------------------------------------
# Combined burn/damage pipeline (Bitter Feud + Everlasting Torment)
# ---------------------------------------------------------------------------


def apply_damage_pipeline(
    base_damage: int,
    *,
    target_kind: str,
    source_controller: str,
    target_player: str | None = None,
    target_permanent_controller: str | None = None,
    feuds: Sequence[BitterFeudState] = (),
    prevention_amount: int = 0,
    torment_active: bool = False,
    modifier_order: Sequence[int] | None = None,
) -> dict[str, Any]:
    """Compose Bitter Feud doubling, prevention, and Everlasting Torment wither."""
    modifiers: list[dict[str, Any]] = []
    if prevention_amount > 0 and not torment_active:
        modifiers.append({"kind": "prevent", "amount": prevention_amount})
    for feud in feuds:
        if bitter_feud_applies(
            feud,
            source_controller=source_controller,
            target_player=target_player,
            target_permanent_controller=target_permanent_controller,
        ):
            modifiers.append({"kind": "double", "source_ref": feud.source_ref})
    final_damage = apply_damage_modifiers_in_order(base_damage, modifiers, order=modifier_order)
    return resolve_damage_under_torment(
        final_damage,
        target_kind=target_kind,
        prevention_amount=0,
        torment_active=torment_active,
    )

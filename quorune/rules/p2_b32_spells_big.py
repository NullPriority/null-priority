"""Shared-mechanic helpers for the ``p2-b32-spells-big`` instant/sorcery family.

Cards covered:
- Clan Defiance ({X}{R}{G} Sorcery — choose one or more X damage modes)
- Cleansing Beam ({4}{R} Instant — Radiance 2 damage to shares-a-color creatures)
- Cloud's Limit Break ({1}{W} Instant — Tiered modal additional costs)
- Collective Voyage ({G} Sorcery — Join forces basic land ramp)
- Commander's Insight ({X}{U}{U}{U} Instant — X + commander-zone cast count draw)
- Divine Reckoning ({2}{W}{W} Sorcery — APNAP keep-one wipe, Flashback {5}{W}{W})
- Heaven // Earth ({X}{G} Instant // {X}{R}{R} Sorcery — split Aftermath X damage)

Reuses existing helpers from ``quorune.rules.p2_b24_spell_util`` (``apnap_order``,
``shares_color``, ``state_replay_hash``) and references existing keyword owners:
- Tiered (CR 702.183a): ``quorune.compiler.spree_templates.fixed_tiered_modal_template``
- Flashback (CR 702.34a): ``quorune.flashback``, ``quorune.compiled_flashback``
- Aftermath (CR 702.127a): ``quorune.cast_lifecycles``

No forbidden engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import random
from typing import Any

from .p2_b24_spell_util import apnap_order, shares_color, state_replay_hash

FAMILY_ID = "p2-b32-spells-big"

FAMILY_CARDS = (
    "Clan Defiance",
    "Cleansing Beam",
    "Cloud's Limit Break",
    "Collective Voyage",
    "Commander's Insight",
    "Divine Reckoning",
    "Heaven // Earth",
)

EXISTING_OWNERS: dict[str, str] = {
    "apnap_order": "quorune.rules.p2_b24_spell_util.apnap_order",
    "shares_color": "quorune.rules.p2_b24_spell_util.shares_color",
    "state_replay_hash": "quorune.rules.p2_b24_spell_util.state_replay_hash",
    "tiered_702_183a": "quorune.compiler.spree_templates.fixed_tiered_modal_template",
    "flashback_702_34a": "quorune.flashback",
    "aftermath_702_127a": "quorune.cast_lifecycles",
}


def _require_nonneg_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer, got {value!r}")
    return value


def _require_seat(seat: Any, name: str) -> str:
    if type(seat) is not str or not seat:
        raise ValueError(f"{name} must be a non-empty string")
    return seat


# ---------------------------------------------------------------------------
# Clan Defiance ({X}{R}{G} Sorcery)
# ---------------------------------------------------------------------------

CLAN_DEFIANCE_MODES = (
    "creature_with_flying",
    "creature_without_flying",
    "player_or_planeswalker",
)


def is_legal_clan_defiance_target(mode: str, candidate: Mapping[str, Any]) -> bool:
    """Return True if ``candidate`` is a legal target for the given Clan Defiance mode."""
    if mode not in CLAN_DEFIANCE_MODES:
        raise ValueError(f"Unknown Clan Defiance mode: {mode!r}")
    if candidate.get("hexproof_or_shroud_blocks", False):
        return False
    if mode == "creature_with_flying":
        return bool(candidate.get("is_creature", False)) and bool(candidate.get("has_flying", False))
    if mode == "creature_without_flying":
        return bool(candidate.get("is_creature", False)) and not bool(candidate.get("has_flying", False))
    return bool(candidate.get("is_player", False)) or bool(candidate.get("is_planeswalker", False))


def resolve_clan_defiance(
    source_ref: str,
    *,
    x_value: int,
    chosen_modes: Sequence[str],
    targets_by_mode: Mapping[str, str],
    candidates: Mapping[str, Mapping[str, Any]],
    legal_target_ids: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Resolve Clan Defiance (choose one or more distinct modes, shared X).

    Per rulings (2013-01-24):
    - X is the same for every chosen mode.
    - Modes are chosen at cast time: 1, 2, or all 3 distinct modes.
    - If some targets become illegal before resolution, remaining legal targets
      still take X damage; if all targets are illegal, the spell fizzles.
    """
    x_val = _require_nonneg_int(x_value, "x_value")
    if not chosen_modes:
        raise ValueError("Clan Defiance requires at least one chosen mode")
    if len(set(chosen_modes)) != len(chosen_modes):
        raise ValueError("Clan Defiance modes must be distinct")
    for mode in chosen_modes:
        if mode not in CLAN_DEFIANCE_MODES:
            raise ValueError(f"Unknown Clan Defiance mode: {mode!r}")
        if mode not in targets_by_mode:
            raise ValueError(f"Missing target for chosen mode {mode!r}")

    legal_override = None if legal_target_ids is None else set(legal_target_ids)
    damage_dealt: dict[str, int] = {}
    illegal_modes: list[str] = []
    legal_modes: list[str] = []

    for mode in chosen_modes:
        tid = targets_by_mode[mode]
        cand = candidates.get(tid)
        is_legal = (
            cand is not None
            and (legal_override is None or tid in legal_override)
            and is_legal_clan_defiance_target(mode, cand)
        )
        if not is_legal:
            illegal_modes.append(mode)
            continue
        legal_modes.append(mode)
        damage_dealt[tid] = damage_dealt.get(tid, 0) + x_val

    status = "fizzled" if not legal_modes else "resolved"
    return {
        "source_ref": source_ref,
        "status": status,
        "x_value": x_val,
        "chosen_modes": tuple(chosen_modes),
        "legal_modes": tuple(legal_modes),
        "illegal_modes": tuple(illegal_modes),
        "damage_dealt": damage_dealt,
    }


# ---------------------------------------------------------------------------
# Cleansing Beam ({4}{R} Instant — Radiance)
# ---------------------------------------------------------------------------


def resolve_cleansing_beam(
    source_ref: str,
    target_id: str,
    creatures: Mapping[str, Mapping[str, Any]],
    *,
    legal_target_ids: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Resolve Cleansing Beam (Radiance — 2 damage to target and color-sharers).

    Per rulings (2005-10-01):
    - Only one creature is targeted; if it is missing/illegal on resolution,
      the entire spell fizzles and no other creatures take damage.
    - Colorless creatures share a color with nothing, not even other colorless
      creatures.
    - Color sharing is checked on resolution and includes the caster's own
      creatures.
    """
    if target_id not in creatures:
        return {
            "source_ref": source_ref,
            "status": "fizzled_target_missing",
            "target_id": target_id,
            "affected_ids": (),
            "damage_dealt": {},
        }
    if legal_target_ids is not None and target_id not in set(legal_target_ids):
        return {
            "source_ref": source_ref,
            "status": "fizzled_target_illegal",
            "target_id": target_id,
            "affected_ids": (),
            "damage_dealt": {},
        }

    target_colors = creatures[target_id].get("colors", ())
    affected: list[str] = []
    damage_dealt: dict[str, int] = {}
    for cid, data in creatures.items():
        if cid == target_id or shares_color(target_colors, data.get("colors", ())):
            affected.append(cid)
            damage_dealt[cid] = 2

    return {
        "source_ref": source_ref,
        "status": "resolved",
        "target_id": target_id,
        "affected_ids": tuple(affected),
        "damage_dealt": damage_dealt,
    }


# ---------------------------------------------------------------------------
# Cloud's Limit Break ({1}{W} Instant — Tiered)
# ---------------------------------------------------------------------------

CLOUDS_LIMIT_BREAK_MANA_COST = "{1}{W}"
CLOUDS_LIMIT_BREAK_MANA_VALUE = 2

CLOUDS_LIMIT_BREAK_MODES: dict[str, dict[str, Any]] = {
    "cross_slash": {
        "label": "Cross-Slash",
        "additional_cost": "{0}",
        "additional_mana_generic": 0,
        "additional_mana_white": 0,
        "targeting": "single_tapped_creature",
    },
    "blade_beam": {
        "label": "Blade Beam",
        "additional_cost": "{1}",
        "additional_mana_generic": 1,
        "additional_mana_white": 0,
        "targeting": "any_number_tapped_creatures_different_controllers",
    },
    "omnislash": {
        "label": "Omnislash",
        "additional_cost": "{3}{W}",
        "additional_mana_generic": 3,
        "additional_mana_white": 1,
        "targeting": "none",
    },
}


def clouds_limit_break_total_cost(
    mode: str,
    *,
    without_paying_mana_cost: bool = False,
) -> dict[str, Any]:
    """Return the cast cost descriptor for Cloud's Limit Break under Tiered (CR 702.183a).

    Per rulings (2025-06-06):
    - Exactly one mode must be chosen and its additional cost paid even if
      casting without paying the spell's mana cost.
    - Mana value is always 2 ({1}{W}) regardless of chosen mode.
    """
    if mode not in CLOUDS_LIMIT_BREAK_MODES:
        raise ValueError(f"Unknown Cloud's Limit Break mode: {mode!r}")
    spec = CLOUDS_LIMIT_BREAK_MODES[mode]
    base_generic = 0 if without_paying_mana_cost else 1
    base_white = 0 if without_paying_mana_cost else 1
    return {
        "mode": mode,
        "label": spec["label"],
        "mana_value": CLOUDS_LIMIT_BREAK_MANA_VALUE,
        "additional_cost": spec["additional_cost"],
        "total_generic": base_generic + spec["additional_mana_generic"],
        "total_white": base_white + spec["additional_mana_white"],
        "without_paying_mana_cost": bool(without_paying_mana_cost),
    }


def resolve_clouds_limit_break(
    source_ref: str,
    *,
    mode: str,
    creatures: Mapping[str, Mapping[str, Any]],
    targets: Sequence[str] = (),
    legal_target_ids: Iterable[str] | None = None,
    is_copy: bool = False,
) -> dict[str, Any]:
    """Resolve Cloud's Limit Break for a previously locked Tiered mode."""
    if mode not in CLOUDS_LIMIT_BREAK_MODES:
        raise ValueError(f"Unknown Cloud's Limit Break mode: {mode!r}")

    legal_override = None if legal_target_ids is None else set(legal_target_ids)
    destroyed: list[str] = []
    indestructible_survived: list[str] = []

    if mode == "cross_slash":
        if len(targets) != 1:
            raise ValueError("Cross-Slash requires exactly one target tapped creature")
        tid = targets[0]
        cand = creatures.get(tid)
        if cand is None or not cand.get("tapped", False) or (legal_override is not None and tid not in legal_override):
            return {
                "source_ref": source_ref,
                "mode": mode,
                "mana_value": CLOUDS_LIMIT_BREAK_MANA_VALUE,
                "is_copy": bool(is_copy),
                "status": "fizzled",
                "destroyed_ids": (),
                "indestructible_survived_ids": (),
            }
        if cand.get("indestructible", False):
            indestructible_survived.append(tid)
        else:
            destroyed.append(tid)
        return {
            "source_ref": source_ref,
            "mode": mode,
            "mana_value": CLOUDS_LIMIT_BREAK_MANA_VALUE,
            "is_copy": bool(is_copy),
            "status": "resolved",
            "destroyed_ids": tuple(destroyed),
            "indestructible_survived_ids": tuple(indestructible_survived),
        }

    if mode == "blade_beam":
        if len(set(targets)) != len(targets):
            raise ValueError("Blade Beam targets must be distinct")
        seen_controllers: set[str] = set()
        for tid in targets:
            cand = creatures.get(tid)
            if cand is None:
                continue
            ctrl = cand.get("controller")
            if ctrl in seen_controllers:
                raise ValueError(f"Blade Beam targets must have different controllers (duplicate {ctrl!r})")
            seen_controllers.add(ctrl)
        if not targets:
            return {
                "source_ref": source_ref,
                "mode": mode,
                "mana_value": CLOUDS_LIMIT_BREAK_MANA_VALUE,
                "is_copy": bool(is_copy),
                "status": "resolved",
                "destroyed_ids": (),
                "indestructible_survived_ids": (),
            }
        remaining = [
            tid
            for tid in targets
            if tid in creatures
            and creatures[tid].get("tapped", False)
            and (legal_override is None or tid in legal_override)
        ]
        if not remaining:
            return {
                "source_ref": source_ref,
                "mode": mode,
                "mana_value": CLOUDS_LIMIT_BREAK_MANA_VALUE,
                "is_copy": bool(is_copy),
                "status": "fizzled",
                "destroyed_ids": (),
                "indestructible_survived_ids": (),
            }
        for tid in remaining:
            if creatures[tid].get("indestructible", False):
                indestructible_survived.append(tid)
            else:
                destroyed.append(tid)
        return {
            "source_ref": source_ref,
            "mode": mode,
            "mana_value": CLOUDS_LIMIT_BREAK_MANA_VALUE,
            "is_copy": bool(is_copy),
            "status": "resolved",
            "destroyed_ids": tuple(destroyed),
            "indestructible_survived_ids": tuple(indestructible_survived),
        }

    # Omnislash: destroy all tapped creatures (no targets).
    for cid, data in creatures.items():
        if not data.get("tapped", False):
            continue
        if data.get("indestructible", False):
            indestructible_survived.append(cid)
        else:
            destroyed.append(cid)
    return {
        "source_ref": source_ref,
        "mode": mode,
        "mana_value": CLOUDS_LIMIT_BREAK_MANA_VALUE,
        "is_copy": bool(is_copy),
        "status": "resolved",
        "destroyed_ids": tuple(destroyed),
        "indestructible_survived_ids": tuple(indestructible_survived),
    }


# ---------------------------------------------------------------------------
# Collective Voyage ({G} Sorcery — Join forces)
# ---------------------------------------------------------------------------


def resolve_collective_voyage(
    source_ref: str,
    seats: Sequence[str],
    caster_seat: str,
    mana_contributions: Mapping[str, int],
    libraries: Mapping[str, Sequence[Mapping[str, Any]]],
    selected_basic_ids: Mapping[str, Sequence[str]],
    *,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve Collective Voyage (Join forces — starting with caster).

    Per ruling (2011-09-22):
    - Starting with the caster, each player in turn order may pay any amount of mana.
    - X is the total mana paid by all players.
    - Each player searches their library for up to X basic land cards (including 0),
      puts them onto the battlefield tapped, then shuffles.
    - Searching and shuffling are mandatory for every player, even if they find 0.
    """
    order = apnap_order(seats, caster_seat)
    contributions: dict[str, int] = {}
    total_x = 0
    for seat in order:
        amt = _require_nonneg_int(mana_contributions.get(seat, 0), f"mana_contributions[{seat!r}]")
        contributions[seat] = amt
        total_x += amt

    shuffler = rng if rng is not None else random.Random(0)
    updated_libraries: dict[str, list[dict[str, Any]]] = {}
    entered_tapped: dict[str, list[dict[str, Any]]] = {}
    shuffled_seats: list[str] = []

    for seat in order:
        lib = [dict(card) for card in libraries.get(seat, ())]
        chosen_ids = list(selected_basic_ids.get(seat, ()))
        if len(chosen_ids) > total_x:
            raise ValueError(f"Seat {seat!r} selected {len(chosen_ids)} lands, exceeding X={total_x}")
        if len(set(chosen_ids)) != len(chosen_ids):
            raise ValueError(f"Seat {seat!r} selected duplicate land ids")

        by_id = {card["id"]: card for card in lib}
        chosen_set = set(chosen_ids)
        moved: list[dict[str, Any]] = []
        for cid in chosen_ids:
            if cid not in by_id:
                raise ValueError(f"Card {cid!r} not found in {seat!r}'s library")
            card = by_id[cid]
            if not card.get("is_basic_land", False):
                raise ValueError(f"Card {cid!r} is not a basic land")
            placed = dict(card)
            placed["tapped"] = True
            moved.append(placed)

        remaining = [card for card in lib if card["id"] not in chosen_set]
        shuffler.shuffle(remaining)
        updated_libraries[seat] = remaining
        entered_tapped[seat] = moved
        shuffled_seats.append(seat)

    return {
        "source_ref": source_ref,
        "payment_order": order,
        "mana_contributions": contributions,
        "total_x": total_x,
        "entered_tapped": entered_tapped,
        "libraries": updated_libraries,
        "shuffled_seats": tuple(shuffled_seats),
    }


# ---------------------------------------------------------------------------
# Commander's Insight ({X}{U}{U}{U} Instant)
# ---------------------------------------------------------------------------


def resolve_commanders_insight(
    source_ref: str,
    target_player: str,
    *,
    x_value: int,
    commander_casts_by_player: Mapping[str, int],
    libraries: Mapping[str, Sequence[Mapping[str, Any]]],
    hands: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    legal_target_players: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Resolve Commander's Insight for ``target_player``.

    Target player draws X plus one additional card for each time *they* have
    cast a commander from the command zone this game.
    """
    _require_seat(target_player, "target_player")
    x_val = _require_nonneg_int(x_value, "x_value")
    if target_player not in libraries:
        return {
            "source_ref": source_ref,
            "status": "fizzled_target_missing",
            "target_player": target_player,
            "draw_requested": 0,
            "cards_drawn": (),
            "drew_from_empty_library": False,
        }
    if legal_target_players is not None and target_player not in set(legal_target_players):
        return {
            "source_ref": source_ref,
            "status": "fizzled_target_illegal",
            "target_player": target_player,
            "draw_requested": 0,
            "cards_drawn": (),
            "drew_from_empty_library": False,
        }

    cmd_casts = _require_nonneg_int(
        commander_casts_by_player.get(target_player, 0),
        f"commander_casts_by_player[{target_player!r}]",
    )
    requested = x_val + cmd_casts
    lib = [dict(c) for c in libraries[target_player]]
    drawn = lib[:requested]
    remaining = lib[requested:]
    drew_from_empty = len(drawn) < requested

    new_hand = [dict(c) for c in (hands.get(target_player, ()) if hands else ())] + drawn
    return {
        "source_ref": source_ref,
        "status": "resolved",
        "target_player": target_player,
        "x_value": x_val,
        "commander_casts": cmd_casts,
        "draw_requested": requested,
        "cards_drawn": tuple(drawn),
        "remaining_library": remaining,
        "updated_hand": new_hand,
        "drew_from_empty_library": drew_from_empty,
    }


# ---------------------------------------------------------------------------
# Divine Reckoning ({2}{W}{W} Sorcery — Flashback {5}{W}{W})
# ---------------------------------------------------------------------------

DIVINE_RECKONING_MANA_COST = "{2}{W}{W}"
DIVINE_RECKONING_MANA_VALUE = 4
DIVINE_RECKONING_FLASHBACK_COST = "{5}{W}{W}"


def divine_reckoning_cast_info(
    *,
    from_zone: str,
    via_flashback: bool,
    leaves_stack_to: str = "graveyard",
) -> dict[str, Any]:
    """Return Flashback lifecycle metadata for Divine Reckoning (CR 702.34a).

    Per rulings (2021-03-19):
    - Mana value is always 4 ({2}{W}{W}) even when cast with Flashback ({5}{W}{W}).
    - If cast via Flashback, it is always exiled whenever it would leave the stack.
    """
    norm_zone = from_zone.strip().casefold()
    if via_flashback and norm_zone != "graveyard":
        raise ValueError("Flashback can only be cast from the graveyard")
    return {
        "from_zone": norm_zone,
        "via_flashback": bool(via_flashback),
        "mana_value": DIVINE_RECKONING_MANA_VALUE,
        "cost_paid": DIVINE_RECKONING_FLASHBACK_COST if via_flashback else DIVINE_RECKONING_MANA_COST,
        "destination_on_leave_stack": "exile" if via_flashback else leaves_stack_to,
        "sorcery_speed_required": True,
    }


def resolve_divine_reckoning(
    source_ref: str,
    seats: Sequence[str],
    active_seat: str,
    creatures: Mapping[str, Mapping[str, Any]],
    choices_by_seat: Mapping[str, str | None],
) -> dict[str, Any]:
    """Resolve Divine Reckoning in APNAP order.

    Per ruling (2011-09-22):
    - Starting with the active player, each player chooses a creature they control.
    - Players know the choices of players who chose before them.
    - All other creatures are destroyed (indestructible creatures survive).
    """
    order = apnap_order(seats, active_seat)
    controlled: dict[str, list[str]] = {seat: [] for seat in order}
    for cid, data in creatures.items():
        ctrl = data.get("controller")
        if ctrl in controlled:
            controlled[ctrl].append(cid)

    choice_transcript: list[tuple[str, str | None]] = []
    chosen_ids: set[str] = set()
    for seat in order:
        own = controlled[seat]
        choice = choices_by_seat.get(seat)
        if not own:
            if choice is not None:
                raise ValueError(f"Seat {seat!r} controls no creatures and cannot choose {choice!r}")
            choice_transcript.append((seat, None))
            continue
        if choice is None or choice not in own:
            raise ValueError(f"Seat {seat!r} must choose one of their own creatures: {own!r}")
        chosen_ids.add(choice)
        choice_transcript.append((seat, choice))

    destroyed: list[str] = []
    kept: list[str] = []
    indestructible_survived: list[str] = []
    for cid, data in creatures.items():
        if cid in chosen_ids:
            kept.append(cid)
        elif data.get("indestructible", False):
            indestructible_survived.append(cid)
        else:
            destroyed.append(cid)

    return {
        "source_ref": source_ref,
        "choice_order": order,
        "choice_transcript": tuple(choice_transcript),
        "kept_ids": tuple(kept),
        "destroyed_ids": tuple(destroyed),
        "indestructible_survived_ids": tuple(indestructible_survived),
    }


# ---------------------------------------------------------------------------
# Heaven // Earth ({X}{G} Instant // {X}{R}{R} Sorcery — Aftermath)
# ---------------------------------------------------------------------------

HEAVEN_EARTH_FACES = ("Heaven", "Earth")


def heaven_earth_characteristics(
    *,
    zone: str,
    active_face: str | None = None,
    x_value: int = 0,
) -> dict[str, Any]:
    """Return Heaven // Earth's characteristics in ``zone``.

    Per rulings (2017-04-18):
    - While not on the stack, characteristics are combined: G/R, Instant Sorcery, MV = 3.
    - While on the stack, only the cast half's characteristics exist.
    """
    norm_zone = zone.strip().casefold()
    x_val = _require_nonneg_int(x_value, "x_value")
    if norm_zone != "stack":
        return {
            "zone": norm_zone,
            "names": HEAVEN_EARTH_FACES,
            "colors": ("G", "R"),
            "card_types": ("Instant", "Sorcery"),
            "mana_value": 3,
        }
    if active_face == "Heaven":
        return {
            "zone": "stack",
            "names": ("Heaven",),
            "colors": ("G",),
            "card_types": ("Instant",),
            "mana_value": 1 + x_val,
        }
    if active_face == "Earth":
        return {
            "zone": "stack",
            "names": ("Earth",),
            "colors": ("R",),
            "card_types": ("Sorcery",),
            "mana_value": 2 + x_val,
        }
    raise ValueError(f"active_face must be 'Heaven' or 'Earth' on the stack, got {active_face!r}")


def can_cast_heaven_earth_face(
    face: str,
    *,
    from_zone: str,
    allow_cast_from_graveyard: bool = False,
) -> tuple[bool, str | None]:
    """Check zone legality for casting Heaven or Earth under Aftermath (CR 702.127a)."""
    if face not in HEAVEN_EARTH_FACES:
        raise ValueError(f"Unknown face: {face!r}")
    norm_zone = from_zone.strip().casefold()
    if face == "Earth":
        if norm_zone != "graveyard":
            return False, "aftermath_only_from_graveyard"
        return True, None
    # Heaven can be cast from hand, or from graveyard only when an effect allows it.
    if norm_zone == "hand":
        return True, None
    if norm_zone == "graveyard" and allow_cast_from_graveyard:
        return True, None
    return False, "heaven_zone_not_castable"


def resolve_heaven_earth(
    source_ref: str,
    *,
    face: str,
    x_value: int,
    creatures: Mapping[str, Mapping[str, Any]],
    from_zone: str | None = None,
) -> dict[str, Any]:
    """Resolve either face of Heaven // Earth.

    - ``Heaven`` deals X damage to each creature with flying.
    - ``Earth`` deals X damage to each creature without flying and is exiled
      whenever it leaves the stack (Aftermath).
    """
    if face not in HEAVEN_EARTH_FACES:
        raise ValueError(f"Unknown face: {face!r}")
    x_val = _require_nonneg_int(x_value, "x_value")
    if from_zone is not None:
        ok, reason = can_cast_heaven_earth_face(
            face,
            from_zone=from_zone,
            allow_cast_from_graveyard=(face == "Heaven" and from_zone.strip().casefold() == "graveyard"),
        )
        if not ok:
            raise ValueError(f"Cannot cast {face} from {from_zone!r}: {reason}")

    want_flying = face == "Heaven"
    damage_dealt: dict[str, int] = {}
    affected: list[str] = []
    for cid, data in creatures.items():
        if bool(data.get("has_flying", False)) == want_flying:
            affected.append(cid)
            damage_dealt[cid] = x_val

    return {
        "source_ref": source_ref,
        "face": face,
        "x_value": x_val,
        "affected_ids": tuple(affected),
        "damage_dealt": damage_dealt,
        "destination_on_leave_stack": "exile" if face == "Earth" else "graveyard",
        "replay_hash": state_replay_hash(
            {"source_ref": source_ref, "face": face, "x": x_val, "affected": affected}
        ),
    }

"""Shared-mechanic rules module for the ``p2-b40`` card family.

Cards covered (7):
- Primordial Mist ({4}{U}, Enchantment — manifest on end step, exile face-down to play this turn)
- Professor Hojo ({1}{G}, Legendary Creature — first targeted activated ability discount, 1/turn draw)
- Progenitor's Icon ({3}, Artifact — choose creature type on entry, mana rock, next-spell flash grant)
- Reaper's Scythe ({2}{B}, Artifact — Equipment — Job select, soul counters on life loss, Assassin anthem)
- Reef Worm ({3}{U}, Creature — 0/1 Worm -> 3/3 Fish -> 6/6 Whale -> 9/9 Kraken death chain)
- Reign of the Pit ({4}{B}{B}, Sorcery — simultaneous sacrifice, X/X Demon from last-known power sum)
- Rejoin the Fight ({5}{B}, Sorcery — mill 3, each opponent chooses distinct creature in GY, return all)

Reuses existing owners from ``attachment_actions``, ``creature_subtypes``, and ``util``
without modifying any locked engine, compiler, or registry files.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
from typing import Any

from ..creature_subtypes import canonical_creature_subtype
from ..util import stable_json_bytes
from .attachment_actions import (
    CREATED_TOKEN_ATTACHMENT_DEPENDENCIES,
    JOB_SELECT_CAPABILITY,
    FixedEquipAbilitySpec,
    fixed_equip_ability_spec,
)

FAMILY_ID = "p2-b40"

FAMILY_CARDS: tuple[str, ...] = (
    "Primordial Mist",
    "Professor Hojo",
    "Progenitor's Icon",
    "Reaper's Scythe",
    "Reef Worm",
    "Reign of the Pit",
    "Rejoin the Fight",
)

FAMILY_ORACLE_IDS: Mapping[str, str] = {
    "Primordial Mist": "afc9e1d3-b012-49e9-8d22-89abbee03c22",
    "Professor Hojo": "4ca66b33-28c2-4d0d-8a44-9d891ab13e18",
    "Progenitor's Icon": "747f6d0f-3c10-4fef-b7ae-f578c8964ab5",
    "Reaper's Scythe": "b0f7c2a9-914a-48c1-871c-6f72946d61d8",
    "Reef Worm": "e3ad5cbc-4245-4e1e-8204-509381fa0c1c",
    "Reign of the Pit": "3e1a6337-bb29-450f-bf29-ff71b357a983",
    "Rejoin the Fight": "d22ea32b-2128-4dcc-8b1c-c4c52f0b2f45",
}

VALID_MANA_COLORS: tuple[str, ...] = ("W", "U", "B", "R", "G")

# ---------------------------------------------------------------------------
# Shared turn-order & replay helpers
# ---------------------------------------------------------------------------


def _require_nonempty_str(value: Any, label: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _require_nonneg_int(value: Any, label: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{label} must be a non-negative integer")
    return value


def turn_order_from(
    seats: Sequence[str],
    start_seat: str,
    *,
    eliminated: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return active seats in turn order starting at ``start_seat``."""
    if not seats:
        raise ValueError("seats must be non-empty")
    if start_seat not in seats:
        raise ValueError(f"start_seat {start_seat!r} is not in seats")
    dead = frozenset(eliminated)
    idx = seats.index(start_seat)
    rotated = tuple(seats[idx:]) + tuple(seats[:idx])
    return tuple(s for s in rotated if s not in dead)


def opponent_turn_order_after(
    seats: Sequence[str],
    seat: str,
    *,
    eliminated: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return opponents in turn order starting with the next opponent after ``seat``."""
    ordered = turn_order_from(seats, seat, eliminated=eliminated)
    return tuple(s for s in ordered if s != seat)


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _parse_mana_cost_tokens(mana_cost: Mapping[str, int]) -> dict[str, int]:
    cleaned: dict[str, int] = {}
    for symbol, amount in mana_cost.items():
        if type(symbol) is not str or not symbol:
            raise ValueError(f"invalid mana symbol: {symbol!r}")
        cleaned[symbol] = _require_nonneg_int(amount, f"mana_cost[{symbol!r}]")
    return cleaned


def _merge_subtypes(existing: Sequence[str], added: Sequence[str]) -> tuple[str, ...]:
    result = list(existing)
    seen = {s.casefold() for s in result}
    for subtype in added:
        canon = canonical_creature_subtype(subtype) or subtype
        if canon.casefold() not in seen:
            result.append(canon)
            seen.add(canon.casefold())
    return tuple(result)


# ---------------------------------------------------------------------------
# 1. Primordial Mist ({4}{U} Enchantment)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ManifestedPermanent:
    """Represents a face-down manifested permanent on the battlefield (CR 701.40, 708.2)."""

    object_id: str
    controller: str
    owner: str
    is_token: bool
    front_name: str
    front_types: tuple[str, ...]
    front_mana_cost: dict[str, int]
    oracle_id: str = ""
    tapped: bool = False
    face_down: bool = True

    def __post_init__(self) -> None:
        _require_nonempty_str(self.object_id, "object_id")
        _require_nonempty_str(self.controller, "controller")
        _require_nonempty_str(self.owner, "owner")
        if type(self.is_token) is not bool:
            raise ValueError("is_token must be a bool")
        if type(self.face_down) is not bool:
            raise ValueError("face_down must be a bool")


@dataclass(frozen=True)
class ExilePlayPermission:
    """Permission created by Primordial Mist's activated ability for the current turn."""

    card_id: str
    controller: str
    owner: str
    turn_number: int
    card_name: str
    card_types: tuple[str, ...]
    mana_cost: dict[str, int]
    can_play: bool
    face_up_in_exile: bool = True


def should_trigger_primordial_mist_end_step(
    *,
    active_seat: str,
    controller_seat: str,
    step: str,
) -> bool:
    """Return True iff Primordial Mist triggers at the beginning of controller's end step."""
    _require_nonempty_str(active_seat, "active_seat")
    _require_nonempty_str(controller_seat, "controller_seat")
    return active_seat == controller_seat and step.strip().casefold() == "end_step"


def resolve_primordial_mist_manifest(
    *,
    controller_seat: str,
    library_top_to_bottom: Sequence[Mapping[str, Any]],
    accept_optional: bool,
) -> tuple[ManifestedPermanent | None, tuple[Mapping[str, Any], ...]]:
    """Resolve Primordial Mist's optional end-step manifest trigger.

    Returns ``(manifested_or_none, remaining_library)``.
    If the library is empty or ``accept_optional`` is False, nothing is manifested.
    """
    _require_nonempty_str(controller_seat, "controller_seat")
    if not accept_optional or not library_top_to_bottom:
        return None, tuple(library_top_to_bottom)
    top = library_top_to_bottom[0]
    remaining = tuple(library_top_to_bottom[1:])
    manifested = ManifestedPermanent(
        object_id=_require_nonempty_str(top["object_id"], "top.object_id"),
        controller=controller_seat,
        owner=str(top.get("owner", controller_seat)),
        is_token=bool(top.get("is_token", False)),
        front_name=str(top.get("name", "")),
        front_types=tuple(str(t) for t in top.get("types", ())),
        front_mana_cost=_parse_mana_cost_tokens(dict(top.get("mana_cost", {}))),
        oracle_id=str(top.get("oracle_id", "")),
        tapped=False,
        face_down=True,
    )
    return manifested, remaining


def project_manifested_permanent(
    perm: ManifestedPermanent,
    viewer_seat: str,
) -> dict[str, Any]:
    """Return privacy-safe projection of a manifested permanent (CR 708.2, 708.5).

    While face down, only its controller may see the front face.
    Opponents see only the anonymous 2/2 colorless creature characteristics.
    """
    _require_nonempty_str(viewer_seat, "viewer_seat")
    if not perm.face_down:
        return {
            "object_id": perm.object_id,
            "controller": perm.controller,
            "face_down": False,
            "name": perm.front_name,
            "types": list(perm.front_types),
            "mana_cost": dict(perm.front_mana_cost),
            "tapped": perm.tapped,
        }
    public: dict[str, Any] = {
        "object_id": perm.object_id,
        "controller": perm.controller,
        "face_down": True,
        "name": "",
        "types": ["Creature"],
        "subtypes": [],
        "colors": [],
        "power": 2,
        "toughness": 2,
        "mana_value": 0,
        "abilities": [],
        "tapped": perm.tapped,
    }
    if viewer_seat == perm.controller:
        public["hidden_front"] = {
            "name": perm.front_name,
            "types": list(perm.front_types),
            "mana_cost": dict(perm.front_mana_cost),
            "oracle_id": perm.oracle_id,
        }
    return public


def can_turn_manifested_face_up(perm: ManifestedPermanent) -> bool:
    """Return True iff a manifested permanent can be turned face up via manifest special action.

    CR 701.40b: Only a manifested creature card can be turned face up this way.
    """
    if not perm.face_down or perm.is_token:
        return False
    return any(t.casefold() == "creature" for t in perm.front_types)


def activate_primordial_mist_exile(
    *,
    activator_seat: str,
    permanent: ManifestedPermanent,
    turn_number: int,
) -> dict[str, Any]:
    """Activate Primordial Mist's second ability: exile a face-down permanent face up.

    Rulings (2018-07-13):
    - Does NOT trigger "when [something] is turned face up" abilities.
    - A face-down token may be exiled as cost, but cannot be cast from exile.
    - Grants play permission for the current turn only; timing rules and costs still apply.
    """
    _require_nonempty_str(activator_seat, "activator_seat")
    _require_nonneg_int(turn_number, "turn_number")
    if not permanent.face_down:
        raise ValueError("Primordial Mist can only exile a face-down permanent")
    if permanent.controller != activator_seat:
        raise ValueError("Primordial Mist can only exile a face-down permanent you control")
    permission = ExilePlayPermission(
        card_id=permanent.object_id,
        controller=activator_seat,
        owner=permanent.owner,
        turn_number=turn_number,
        card_name=permanent.front_name,
        card_types=permanent.front_types,
        mana_cost=dict(permanent.front_mana_cost),
        can_play=not permanent.is_token,
        face_up_in_exile=True,
    )
    return {
        "exiled_object_id": permanent.object_id,
        "exiled_face_up": True,
        "was_token": permanent.is_token,
        "triggers_turned_face_up": False,
        "permission": permission,
    }


def can_play_primordial_mist_exiled_card(
    permission: ExilePlayPermission,
    *,
    player_seat: str,
    current_turn: int,
    timing: str,
    has_land_play: bool = False,
    has_flash: bool = False,
) -> bool:
    """Check whether ``player_seat`` may play the exiled card under normal timing rules."""
    if not permission.can_play:
        return False
    if player_seat != permission.controller:
        return False
    if current_turn != permission.turn_number:
        return False
    norm_timing = timing.strip().casefold()
    types_cf = {t.casefold() for t in permission.card_types}
    if "land" in types_cf:
        return norm_timing == "sorcery" and has_land_play
    if "instant" in types_cf or has_flash:
        return norm_timing in {"sorcery", "instant"}
    return norm_timing == "sorcery"


# ---------------------------------------------------------------------------
# 2. Professor Hojo ({1}{G} Legendary Creature — Human Scientist, 2/2)
# ---------------------------------------------------------------------------


@dataclass
class ProfessorHojoTurnState:
    """Per-turn tracking for both of Professor Hojo's once-per-turn clauses."""

    turn_number: int
    discount_used: bool = False
    draw_trigger_used: bool = False


def professor_hojo_ability_discount(
    state: ProfessorHojoTurnState,
    *,
    controller_seat: str,
    activator_seat: str,
    active_seat: str,
    target_controllers: Sequence[str],
    activation_cost: Mapping[str, int],
) -> tuple[dict[str, int], bool]:
    """Compute the discounted activation cost under Professor Hojo's static ability.

    Applies ONLY to:
    - The first activated ability ``controller_seat`` activates
    - During ``controller_seat``'s own turn (``active_seat == controller_seat``)
    - That targets at least one creature controlled by ``controller_seat``.

    Reduces generic mana only by up to ``{2}`` (ruling 2025-06-06).
    Returns ``(new_cost, discount_applied)``.
    """
    cost = _parse_mana_cost_tokens(activation_cost)
    if state.discount_used:
        return cost, False
    if activator_seat != controller_seat or active_seat != controller_seat:
        return cost, False
    if controller_seat not in target_controllers:
        return cost, False
    generic = cost.get("generic", 0)
    reduction = min(2, generic)
    cost["generic"] = generic - reduction
    state.discount_used = True
    return cost, True


def evaluate_professor_hojo_draw_trigger(
    state: ProfessorHojoTurnState,
    *,
    controller_seat: str,
    is_activated_ability: bool,
    targeted_creature_controllers: Sequence[str],
) -> bool:
    """Return True iff Professor Hojo's draw ability triggers for this targeting event.

    Triggers when one or more creatures ``controller_seat`` controls become the target
    of any activated ability (by any player, on any turn), at most once each turn.
    """
    if state.draw_trigger_used:
        return False
    if not is_activated_ability:
        return False
    if controller_seat not in targeted_creature_controllers:
        return False
    state.draw_trigger_used = True
    return True


def reset_professor_hojo_turn(new_turn_number: int) -> ProfessorHojoTurnState:
    """Return a fresh turn-state tracker for a new turn."""
    _require_nonneg_int(new_turn_number, "new_turn_number")
    return ProfessorHojoTurnState(turn_number=new_turn_number)


# ---------------------------------------------------------------------------
# 3. Progenitor's Icon ({3} Artifact)
# ---------------------------------------------------------------------------


@dataclass
class ProgenitorsIconState:
    """Runtime state for Progenitor's Icon."""

    controller: str
    chosen_type: str | None = None
    tapped: bool = False
    flash_grants_remaining: int = 0
    flash_grants_turn: int | None = None


def choose_progenitors_icon_type(
    controller_seat: str,
    creature_type: str,
) -> ProgenitorsIconState:
    """Create Progenitor's Icon state with its entry-chosen creature type."""
    _require_nonempty_str(controller_seat, "controller_seat")
    _require_nonempty_str(creature_type, "creature_type")
    canon = canonical_creature_subtype(creature_type)
    if not canon:
        raise ValueError(f"invalid creature type: {creature_type!r}")
    return ProgenitorsIconState(controller=controller_seat, chosen_type=canon)


def activate_progenitors_icon_mana(
    state: ProgenitorsIconState,
    color: str,
) -> dict[str, int]:
    """Activate ``{T}: Add one mana of any color.``"""
    if state.tapped:
        raise ValueError("Progenitor's Icon is already tapped")
    norm_color = color.strip().upper()
    if norm_color not in VALID_MANA_COLORS:
        raise ValueError(f"color must be one of {VALID_MANA_COLORS}, got {color!r}")
    state.tapped = True
    return {norm_color: 1}


def activate_progenitors_icon_flash(
    state: ProgenitorsIconState,
    *,
    turn_number: int,
) -> bool:
    """Activate ``{T}: The next spell of the chosen type you cast this turn can be cast as though it had flash.``

    Per ruling (2023-11-10): if on the battlefield without a chosen type, does nothing.
    Returns True if a flash grant was added, False if no type was chosen.
    """
    _require_nonneg_int(turn_number, "turn_number")
    if state.tapped:
        raise ValueError("Progenitor's Icon is already tapped")
    state.tapped = True
    if not state.chosen_type:
        return False
    if state.flash_grants_turn != turn_number:
        state.flash_grants_turn = turn_number
        state.flash_grants_remaining = 0
    state.flash_grants_remaining += 1
    return True


def consume_progenitors_icon_flash_grant(
    state: ProgenitorsIconState,
    *,
    caster_seat: str,
    turn_number: int,
    spell_subtypes: Sequence[str],
    has_changeling: bool = False,
) -> bool:
    """Consume one flash grant if the cast spell matches the chosen creature type.

    Returns True if the spell could be cast as though it had flash and consumed a grant.
    """
    if caster_seat != state.controller:
        return False
    if not state.chosen_type:
        return False
    if state.flash_grants_turn != turn_number or state.flash_grants_remaining <= 0:
        return False
    chosen_cf = state.chosen_type.casefold()
    matches = has_changeling or any(s.casefold() == chosen_cf for s in spell_subtypes)
    if not matches:
        return False
    state.flash_grants_remaining -= 1
    return True


# ---------------------------------------------------------------------------
# 4. Reaper's Scythe ({2}{B} Artifact — Equipment)
# ---------------------------------------------------------------------------

REAPERS_SCYTHE_EQUIP_LINE = "Death Sickle — Equip {2}"
REAPERS_SCYTHE_JOB_SELECT_DEPENDENCIES: tuple[str, ...] = (
    *CREATED_TOKEN_ATTACHMENT_DEPENDENCIES,
    JOB_SELECT_CAPABILITY,
)

REAPERS_SCYTHE_HERO_TOKEN: dict[str, Any] = {
    "name": "Hero",
    "type_line": "Token Creature — Hero",
    "power": 1,
    "toughness": 1,
    "colors": [],
    "subtypes": ["Hero"],
    "keywords": [],
}


def reapers_scythe_equip_spec() -> FixedEquipAbilitySpec:
    """Return the validated fixed Equip ability spec using the shared attachment owner."""
    return fixed_equip_ability_spec(REAPERS_SCYTHE_EQUIP_LINE)


def resolve_reapers_scythe_job_select(
    *,
    equipment_id: str,
    controller_seat: str,
    equipment_on_battlefield: bool,
    token_multiplier: int = 1,
    attach_token_index: int = 0,
) -> dict[str, Any]:
    """Resolve Reaper's Scythe's Job select ETB trigger (CR 702.182a, rulings 2025-06-06).

    - Creates ``token_multiplier`` 1/1 colorless Hero tokens (enters as 1/1 before attaching).
    - If the Equipment is still on the battlefield, attaches to at most ONE Hero token.
    - If the Equipment left the battlefield, creates the Hero token(s) unattached.
    """
    _require_nonempty_str(equipment_id, "equipment_id")
    _require_nonempty_str(controller_seat, "controller_seat")
    if type(token_multiplier) is not int or token_multiplier < 1:
        raise ValueError("token_multiplier must be >= 1")
    if type(attach_token_index) is not int or not (0 <= attach_token_index < token_multiplier):
        raise ValueError("attach_token_index out of range")
    tokens = [
        {
            "token_id": f"{equipment_id}:hero:{i}",
            "controller": controller_seat,
            **REAPERS_SCYTHE_HERO_TOKEN,
            "subtypes": list(REAPERS_SCYTHE_HERO_TOKEN["subtypes"]),
            "colors": list(REAPERS_SCYTHE_HERO_TOKEN["colors"]),
            "keywords": list(REAPERS_SCYTHE_HERO_TOKEN["keywords"]),
        }
        for i in range(token_multiplier)
    ]
    attached_to = tokens[attach_token_index]["token_id"] if equipment_on_battlefield else None
    return {
        "equipment_id": equipment_id,
        "capability": JOB_SELECT_CAPABILITY,
        "tokens_created": tokens,
        "attached_to": attached_to,
        "enters_as_one_one_before_attach": True,
    }


def resolve_reapers_scythe_end_step(
    *,
    active_seat: str,
    controller_seat: str,
    step: str,
    players_who_lost_life_this_turn: Iterable[str],
    current_soul_counters: int,
) -> dict[str, Any]:
    """Resolve Reaper's Scythe's end-step soul-counter trigger.

    Counts distinct players who lost life this turn (including controller if applicable),
    NOT the total amount of life lost.
    """
    _require_nonneg_int(current_soul_counters, "current_soul_counters")
    if active_seat != controller_seat or step.strip().casefold() != "end_step":
        return {"triggered": False, "counters_added": 0, "total_soul_counters": current_soul_counters}
    distinct_players = frozenset(p for p in players_who_lost_life_this_turn if p)
    added = len(distinct_players)
    return {
        "triggered": True,
        "counters_added": added,
        "players_counted": sorted(distinct_players),
        "total_soul_counters": current_soul_counters + added,
    }


def evaluate_reapers_scythe_equipped_static(
    *,
    base_power: int,
    base_toughness: int,
    base_subtypes: Sequence[str],
    soul_counters: int,
    is_equipped: bool,
) -> dict[str, Any]:
    """Compute equipped creature's modified P/T and subtypes from Reaper's Scythe."""
    _require_nonneg_int(soul_counters, "soul_counters")
    if not is_equipped:
        return {
            "power": base_power,
            "toughness": base_toughness,
            "subtypes": tuple(base_subtypes),
        }
    return {
        "power": base_power + soul_counters,
        "toughness": base_toughness + soul_counters,
        "subtypes": _merge_subtypes(base_subtypes, ("Assassin",)),
    }


# ---------------------------------------------------------------------------
# 5. Reef Worm ({3}{U} Creature — Worm, 0/1)
# ---------------------------------------------------------------------------

REEF_WORM_CHAIN: tuple[dict[str, Any] | None, ...] = (
    # Stage 0 (Reef Worm) dies -> creates Fish (stage 1)
    {
        "stage": 1,
        "name": "Fish",
        "type_line": "Token Creature — Fish",
        "subtypes": ("Fish",),
        "power": 3,
        "toughness": 3,
        "colors": ("U",),
        "is_token": True,
        "has_death_trigger": True,
    },
    # Stage 1 (Fish) dies -> creates Whale (stage 2)
    {
        "stage": 2,
        "name": "Whale",
        "type_line": "Token Creature — Whale",
        "subtypes": ("Whale",),
        "power": 6,
        "toughness": 6,
        "colors": ("U",),
        "is_token": True,
        "has_death_trigger": True,
    },
    # Stage 2 (Whale) dies -> creates Kraken (stage 3)
    {
        "stage": 3,
        "name": "Kraken",
        "type_line": "Token Creature — Kraken",
        "subtypes": ("Kraken",),
        "power": 9,
        "toughness": 9,
        "colors": ("U",),
        "is_token": True,
        "has_death_trigger": False,
    },
    # Stage 3 (Kraken) dies -> creates nothing
    None,
)


def resolve_reef_worm_zone_change(
    *,
    stage: int,
    from_zone: str,
    to_zone: str,
    controller_seat: str,
) -> dict[str, Any] | None:
    """Resolve a Reef Worm lineage creature leaving the battlefield (CR 700.4).

    Stages: 0=Reef Worm (0/1), 1=Fish (3/3), 2=Whale (6/6), 3=Kraken (9/9).
    Only battlefield -> graveyard ("dies") triggers token creation.
    Returns the created token dict or None if no trigger fires.
    """
    _require_nonempty_str(controller_seat, "controller_seat")
    if type(stage) is not int or not (0 <= stage < len(REEF_WORM_CHAIN)):
        raise ValueError(f"stage must be in 0..{len(REEF_WORM_CHAIN) - 1}, got {stage!r}")
    if from_zone.strip().casefold() != "battlefield" or to_zone.strip().casefold() != "graveyard":
        return None
    template = REEF_WORM_CHAIN[stage]
    if template is None:
        return None
    return {
        **template,
        "controller": controller_seat,
    }


# ---------------------------------------------------------------------------
# 6. Reign of the Pit ({4}{B}{B} Sorcery)
# ---------------------------------------------------------------------------


def resolve_reign_of_the_pit(
    *,
    seats: Sequence[str],
    caster_seat: str,
    battlefield_creatures: Sequence[Mapping[str, Any]],
    choices_by_seat: Mapping[str, str | None],
    eliminated: Iterable[str] = (),
) -> dict[str, Any]:
    """Resolve Reign of the Pit (rulings 2014-05-29).

    - Starting with ``caster_seat``, each player in turn order chooses a creature
      they control to sacrifice (or None if they control no creatures).
    - All chosen creatures are sacrificed simultaneously.
    - X is the sum of their last-known powers on the battlefield, INCLUDING negative values.
    """
    order = turn_order_from(seats, caster_seat, eliminated=eliminated)
    by_id: dict[str, Mapping[str, Any]] = {str(c["object_id"]): c for c in battlefield_creatures}

    sacrificed: list[dict[str, Any]] = []
    choice_log: list[tuple[str, str | None]] = []

    for seat in order:
        controlled = [c for c in battlefield_creatures if c.get("controller") == seat]
        chosen_id = choices_by_seat.get(seat)
        if not controlled:
            if chosen_id is not None:
                raise ValueError(f"seat {seat!r} controls no creatures and cannot sacrifice {chosen_id!r}")
            choice_log.append((seat, None))
            continue
        if chosen_id is None:
            raise ValueError(f"seat {seat!r} controls a creature and must choose one to sacrifice")
        creature = by_id.get(chosen_id)
        if creature is None or creature.get("controller") != seat:
            raise ValueError(f"seat {seat!r} must choose a creature they control, got {chosen_id!r}")
        power = int(creature["power"])
        sacrificed.append(
            {
                "object_id": chosen_id,
                "controller": seat,
                "last_known_power": power,
            }
        )
        choice_log.append((seat, chosen_id))

    total_power = sum(entry["last_known_power"] for entry in sacrificed)
    token = {
        "name": "Demon",
        "type_line": "Token Creature — Demon",
        "subtypes": ("Demon",),
        "colors": ("B",),
        "keywords": ("flying",),
        "power": total_power,
        "toughness": total_power,
        "controller": caster_seat,
        "is_token": True,
        "dies_to_zero_toughness_sba": total_power <= 0,
    }
    return {
        "choice_order": order,
        "choice_log": tuple(choice_log),
        "sacrificed_simultaneously": tuple(sacrificed),
        "total_power": total_power,
        "token": token,
    }


# ---------------------------------------------------------------------------
# 7. Rejoin the Fight ({5}{B} Sorcery)
# ---------------------------------------------------------------------------


def resolve_rejoin_the_fight(
    *,
    seats: Sequence[str],
    caster_seat: str,
    library_top_to_bottom: Sequence[Mapping[str, Any]],
    existing_graveyard: Sequence[Mapping[str, Any]],
    opponent_choices: Mapping[str, str | None],
    eliminated: Iterable[str] = (),
) -> dict[str, Any]:
    """Resolve Rejoin the Fight.

    1. Mill up to three cards from ``caster_seat``'s library into ``caster_seat``'s graveyard.
    2. Starting with the next opponent in turn order after ``caster_seat``, each opponent
       chooses a creature card in ``caster_seat``'s graveyard that hasn't already been chosen.
    3. Return all chosen cards to the battlefield simultaneously under ``caster_seat``'s control.
    """
    _require_nonempty_str(caster_seat, "caster_seat")
    milled = tuple(library_top_to_bottom[:3])
    remaining_library = tuple(library_top_to_bottom[3:])

    graveyard_after_mill: list[Mapping[str, Any]] = list(existing_graveyard) + list(milled)
    eligible_by_id: dict[str, Mapping[str, Any]] = {}
    for card in graveyard_after_mill:
        types_cf = {str(t).casefold() for t in card.get("types", ())}
        owner = str(card.get("owner", caster_seat))
        if owner == caster_seat and "creature" in types_cf:
            eligible_by_id[str(card["object_id"])] = card

    opponents = opponent_turn_order_after(seats, caster_seat, eliminated=eliminated)
    chosen_ids: set[str] = set()
    chosen_log: list[tuple[str, str | None]] = []

    for opp in opponents:
        remaining_eligible = [cid for cid in eligible_by_id if cid not in chosen_ids]
        pick = opponent_choices.get(opp)
        if not remaining_eligible:
            if pick is not None:
                raise ValueError(f"no unchosen creature cards remain; opponent {opp!r} cannot pick {pick!r}")
            chosen_log.append((opp, None))
            continue
        if pick is None:
            raise ValueError(f"opponent {opp!r} must choose an unchosen creature card in {caster_seat!r}'s graveyard")
        if pick in chosen_ids:
            raise ValueError(f"card {pick!r} has already been chosen")
        if pick not in eligible_by_id:
            raise ValueError(f"card {pick!r} is not an eligible creature card in {caster_seat!r}'s graveyard")
        chosen_ids.add(pick)
        chosen_log.append((opp, pick))

    returned_cards = tuple(
        {
            **dict(eligible_by_id[cid]),
            "zone": "battlefield",
            "controller": caster_seat,
            "face_down": False,
        }
        for _, cid in chosen_log
        if cid is not None
    )
    remaining_graveyard = tuple(
        card for card in graveyard_after_mill if str(card["object_id"]) not in chosen_ids
    )
    return {
        "milled_cards": milled,
        "remaining_library": remaining_library,
        "opponent_order": opponents,
        "choice_log": tuple(chosen_log),
        "returned_to_battlefield": returned_cards,
        "remaining_graveyard": remaining_graveyard,
    }


__all__ = [
    "FAMILY_ID",
    "FAMILY_CARDS",
    "FAMILY_ORACLE_IDS",
    "VALID_MANA_COLORS",
    "turn_order_from",
    "opponent_turn_order_after",
    "state_replay_hash",
    "ManifestedPermanent",
    "ExilePlayPermission",
    "should_trigger_primordial_mist_end_step",
    "resolve_primordial_mist_manifest",
    "project_manifested_permanent",
    "can_turn_manifested_face_up",
    "activate_primordial_mist_exile",
    "can_play_primordial_mist_exiled_card",
    "ProfessorHojoTurnState",
    "professor_hojo_ability_discount",
    "evaluate_professor_hojo_draw_trigger",
    "reset_professor_hojo_turn",
    "ProgenitorsIconState",
    "choose_progenitors_icon_type",
    "activate_progenitors_icon_mana",
    "activate_progenitors_icon_flash",
    "consume_progenitors_icon_flash_grant",
    "REAPERS_SCYTHE_EQUIP_LINE",
    "REAPERS_SCYTHE_JOB_SELECT_DEPENDENCIES",
    "REAPERS_SCYTHE_HERO_TOKEN",
    "reapers_scythe_equip_spec",
    "resolve_reapers_scythe_job_select",
    "resolve_reapers_scythe_end_step",
    "evaluate_reapers_scythe_equipped_static",
    "REEF_WORM_CHAIN",
    "resolve_reef_worm_zone_change",
    "resolve_reign_of_the_pit",
    "resolve_rejoin_the_fight",
]

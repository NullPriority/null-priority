"""Shared-mechanic helpers for the ``p2-b36`` card batch.

Cards covered (oracle texts and rulings verified against ``candidate287``):
- **Kefka, Dancing Mad** (`{5}{B}{R}`, 6/6 Legendary Creature — Human Wizard):
  During your turn Kefka has indestructible. At the beginning of your end step,
  exile a card at random from each opponent's graveyard, optionally cast any
  number of spells from among them without paying their mana costs (ignoring
  type-based timing, X=0, no alternative costs, additional costs allowed/
  mandatory, cast one at a time so last cast resolves first), then each player
  who owns a spell cast this way loses life equal to its mana value.
- **Kirri, Talented Sprout** (`{1}{R}{G}{W}`, 0/3 Legendary Creature — Plant Druid):
  Other Plants and Treefolk you control get +2/+0 (a creature that is both gets
  only +2/+0). At the beginning of each of your postcombat main phases, return
  target Plant, Treefolk, or land card from your graveyard to your hand.
- **Kynaios and Tiro of Meletis** (`{R}{G}{W}{U}`, 2/8 Legendary Creature — Human Soldier):
  At the beginning of your end step, draw a card. Starting with you in turn
  order, each player may choose a land card from their hand (without revealing
  it; the card you just drew may be chosen). All chosen lands are revealed and
  enter the battlefield simultaneously. Then each opponent who didn't put a land
  onto the battlefield draws a card.
- **Lazotep Quarry** (Land — Desert):
  ``{T}: Add {C}.`` / ``{T}, Sacrifice a creature: Add one mana of any color.`` /
  ``{X}{2}, {T}, Sacrifice a Desert: Exile target creature card with mana value X
  from your graveyard. Create a token that's a copy of it, except it's a 4/4
  black Zombie. Activate only as a sorcery.`` (Copiable overrides: 4/4, black
  instead of other colors, Zombie instead of other creature types; X in copied
  mana cost is 0; printed ETB / as-enters abilities preserved; ignores prior
  battlefield modifications.)
- **Legions to Ashes** (`{1}{W}{B}`, Sorcery):
  Exile target nonland permanent an opponent controls and all tokens that
  player controls with the same name as that permanent. Target need not be a
  token; fizzles completely if target is illegal on resolution.
- **Loamcrafter Faun** (`{2}{G}`, 3/3 Creature — Satyr Druid):
  ETB may discard one or more land cards. Reflexive trigger (CR 603.12): when
  you do, return up to that many target nonland permanent cards from your
  graveyard to your hand. Targets are chosen only when the reflexive trigger
  goes on the stack.
- **Loaming Shaman** (`{2}{G}`, 3/2 Creature — Centaur Shaman):
  ETB target player shuffles any number of target cards from their graveyard
  into their library. Targeting 0 cards or having all target cards become
  illegal still shuffles the library; an illegal target player causes the
  ability to have no effect.

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import random
from typing import Any

from ..characteristic_evaluation import render_layered_type_line, type_parts
from ..errors import GameRuleError
from ..util import stable_json_bytes


FAMILY_ID = "p2-b36"
SCHEMA_VERSION = 1

FAMILY_CARDS = (
    "Kefka, Dancing Mad",
    "Kirri, Talented Sprout",
    "Kynaios and Tiro of Meletis",
    "Lazotep Quarry",
    "Legions to Ashes",
    "Loamcrafter Faun",
    "Loaming Shaman",
)

PERMANENT_TYPES = frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})
NONLAND_PERMANENT_TYPES = frozenset({"artifact", "battle", "creature", "enchantment", "planeswalker"})
VALID_MANA_COLORS = ("W", "U", "B", "R", "G")

# Capability IDs scoped to this batch module.
CAPABILITY_KEFKA_END_STEP_GRAVEYARD_CAST = "trigger.end_step.random_opponent_graveyard_free_cast_owner_lifeloss"
CAPABILITY_KIRRI_PLANT_TREEFOLK_LORD_AND_REGROW = "static.tribal_lord_nonstacking_and_postcombat_regrow"
CAPABILITY_KYNAIOS_GROUP_LAND_DROP_DRAW = "trigger.end_step.simultaneous_secret_land_drop_opponent_draw"
CAPABILITY_LAZOTEP_QUARRY_ETERNALIZE = "activated.sorcery.exile_mv_x_creature_create_zombie_copy"
CAPABILITY_LEGIONS_TO_ASHES_EXILE = "spell.exile_target_nonland_and_same_name_tokens"
CAPABILITY_LOAMCRAFTER_REFLEXIVE_REGROW = "trigger.etb.optional_land_discard_reflexive_regrow"
CAPABILITY_LOAMING_SHAMAN_SHUFFLE = "trigger.etb.target_player_shuffle_targeted_graveyard_cards"

P2_B36_SPEC_TABLE: dict[str, dict[str, Any]] = {
    "Kefka, Dancing Mad": {
        "family": FAMILY_ID,
        "mana_cost": "{5}{B}{R}",
        "type_line": "Legendary Creature — Human Wizard",
        "capability_id": CAPABILITY_KEFKA_END_STEP_GRAVEYARD_CAST,
        "reused_owners": (
            "quorune.characteristic_evaluation.type_parts",
            "quorune.errors.GameRuleError",
            "quorune.util.stable_json_bytes",
        ),
        "official_rules": ("107.3b", "118.9", "118.9c", "118.9d", "603.2", "608.2g", "702.12"),
    },
    "Kirri, Talented Sprout": {
        "family": FAMILY_ID,
        "mana_cost": "{1}{R}{G}{W}",
        "type_line": "Legendary Creature — Plant Druid",
        "capability_id": CAPABILITY_KIRRI_PLANT_TREEFOLK_LORD_AND_REGROW,
        "reused_owners": (
            "quorune.characteristic_evaluation.type_parts",
            "quorune.errors.GameRuleError",
            "quorune.util.stable_json_bytes",
        ),
        "official_rules": ("115.1", "505.1", "603.2", "613.4c"),
    },
    "Kynaios and Tiro of Meletis": {
        "family": FAMILY_ID,
        "mana_cost": "{R}{G}{W}{U}",
        "type_line": "Legendary Creature — Human Soldier",
        "capability_id": CAPABILITY_KYNAIOS_GROUP_LAND_DROP_DRAW,
        "reused_owners": (
            "quorune.characteristic_evaluation.type_parts",
            "quorune.errors.GameRuleError",
            "quorune.util.stable_json_bytes",
        ),
        "official_rules": ("101.4", "121.1", "603.2", "608.2f"),
    },
    "Lazotep Quarry": {
        "family": FAMILY_ID,
        "mana_cost": "",
        "type_line": "Land — Desert",
        "capability_id": CAPABILITY_LAZOTEP_QUARRY_ETERNALIZE,
        "reused_owners": (
            "quorune.characteristic_evaluation.type_parts",
            "quorune.characteristic_evaluation.render_layered_type_line",
            "quorune.errors.GameRuleError",
            "quorune.util.stable_json_bytes",
        ),
        "official_rules": ("107.3b", "307.5", "602.2", "707.2", "707.9b", "707.9d"),
    },
    "Legions to Ashes": {
        "family": FAMILY_ID,
        "mana_cost": "{1}{W}{B}",
        "type_line": "Sorcery",
        "capability_id": CAPABILITY_LEGIONS_TO_ASHES_EXILE,
        "reused_owners": (
            "quorune.characteristic_evaluation.type_parts",
            "quorune.errors.GameRuleError",
            "quorune.util.stable_json_bytes",
        ),
        "official_rules": ("111.1", "115.1", "201.2", "608.2b"),
    },
    "Loamcrafter Faun": {
        "family": FAMILY_ID,
        "mana_cost": "{2}{G}",
        "type_line": "Creature — Satyr Druid",
        "capability_id": CAPABILITY_LOAMCRAFTER_REFLEXIVE_REGROW,
        "reused_owners": (
            "quorune.characteristic_evaluation.type_parts",
            "quorune.errors.GameRuleError",
            "quorune.util.stable_json_bytes",
        ),
        "official_rules": ("115.1", "603.12", "608.2b", "701.8"),
    },
    "Loaming Shaman": {
        "family": FAMILY_ID,
        "mana_cost": "{2}{G}",
        "type_line": "Creature — Centaur Shaman",
        "capability_id": CAPABILITY_LOAMING_SHAMAN_SHUFFLE,
        "reused_owners": (
            "quorune.characteristic_evaluation.type_parts",
            "quorune.errors.GameRuleError",
            "quorune.util.stable_json_bytes",
        ),
        "official_rules": ("115.1", "608.2b", "701.20"),
    },
}


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def apnap_order(seats: Sequence[str], active_seat: str) -> tuple[str, ...]:
    """Return player seats in APNAP order starting with ``active_seat``."""
    if not seats:
        raise ValueError("seats must be non-empty")
    if active_seat not in seats:
        raise ValueError(f"active_seat {active_seat!r} is not in seats")
    idx = seats.index(active_seat)
    return tuple(seats[idx:]) + tuple(seats[:idx])


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _card_id(card: Mapping[str, Any]) -> str:
    for key in ("id", "object_id", "card_id"):
        value = card.get(key)
        if value is not None:
            return str(value)
    raise ValueError(f"Card mapping is missing an id field: {card!r}")


def _card_type_parts(card: Mapping[str, Any]) -> tuple[set[str], set[str], set[str]]:
    return type_parts(str(card.get("type_line", "")))


def _is_land(card: Mapping[str, Any]) -> bool:
    types, _, _ = _card_type_parts(card)
    return "land" in types


def _is_creature(card: Mapping[str, Any]) -> bool:
    types, _, _ = _card_type_parts(card)
    return "creature" in types


def _is_nonland_permanent(card: Mapping[str, Any]) -> bool:
    types, _, _ = _card_type_parts(card)
    return bool(types & NONLAND_PERMANENT_TYPES) and "land" not in types


def _is_nonland_permanent_card(card: Mapping[str, Any]) -> bool:
    types, _, _ = _card_type_parts(card)
    return bool(types & NONLAND_PERMANENT_TYPES) and "land" not in types


# ---------------------------------------------------------------------------
# Kefka, Dancing Mad ({5}{B}{R}, 6/6 Legendary Creature — Human Wizard)
# ---------------------------------------------------------------------------


def kefka_has_indestructible(controller_seat: str, active_seat: str) -> bool:
    """Return True if Kefka has indestructible (only during its controller's turn)."""
    return bool(controller_seat) and controller_seat == active_seat


def kefka_exile_random_from_graveyards(
    opponent_graveyards: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    rng_seed: int,
    seat_order: Sequence[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """Exile one card at random from each opponent's non-empty graveyard.

    Returns ``(exiled_entries, remaining_graveyards)``. Each entry in
    ``exiled_entries`` records ``{"owner": seat, "card": dict(card)}``.
    Uses a seeded ``random.Random`` instance for deterministic replay.
    """
    rng = random.Random(rng_seed)
    order = tuple(seat_order) if seat_order is not None else tuple(opponent_graveyards.keys())
    exiled: list[dict[str, Any]] = []
    remaining: dict[str, list[dict[str, Any]]] = {
        seat: [dict(c) for c in gy] for seat, gy in opponent_graveyards.items()
    }
    for seat in order:
        gy = remaining.get(seat)
        if not gy:
            continue
        idx = rng.randrange(len(gy))
        chosen = gy.pop(idx)
        exiled.append({"owner": seat, "card": chosen})
    return exiled, remaining


@dataclass(frozen=True)
class KefkaCastPlan:
    """Validated resolution result for Kefka, Dancing Mad's end-step ability."""

    exiled_cards: tuple[dict[str, Any], ...]
    cast_in_order: tuple[dict[str, Any], ...]
    stack_resolution_order: tuple[dict[str, Any], ...]
    remaining_in_exile: tuple[dict[str, Any], ...]
    owner_life_loss: dict[str, int]
    x_value_forced: int = 0
    alternative_costs_allowed: bool = False
    timing_restrictions_ignored: bool = True


def resolve_kefka_end_step_casts(
    exiled_entries: Sequence[Mapping[str, Any]],
    chosen_cast_ids: Sequence[str],
    *,
    paid_mandatory_additional_costs: Mapping[str, bool] | None = None,
    attempted_alternative_cost_ids: Iterable[str] = (),
) -> KefkaCastPlan:
    """Validate and resolve Kefka's free-cast offer during ability resolution.

    Enforces rulings (2025-06-06):
    - Only cards exiled by this resolution may be cast.
    - Land cards cannot be cast as spells.
    - Casting without paying mana cost forbids alternative costs and forces X=0.
    - Mandatory additional costs must be paid to cast the spell.
    - Spells are cast one at a time in ``chosen_cast_ids`` order, so the last
      spell cast resolves first (LIFO stack order).
    - Cards not chosen (or uncastable) remain in exile.
    - Each player who owns a spell cast this way loses life equal to its mana
      value (summed per owner if multiple spells owned by the same player are
      cast).
    """
    alt_attempted = {str(cid) for cid in attempted_alternative_cost_ids}
    mandatory_paid = paid_mandatory_additional_costs or {}

    by_id: dict[str, dict[str, Any]] = {}
    for entry in exiled_entries:
        card = dict(entry["card"])
        cid = _card_id(card)
        if cid in by_id:
            raise GameRuleError(f"Duplicate exiled card id: {cid}")
        by_id[cid] = {"owner": str(entry["owner"]), "card": card}

    seen: set[str] = set()
    cast_in_order: list[dict[str, Any]] = []
    life_loss: dict[str, int] = {}

    for raw_id in chosen_cast_ids:
        cid = str(raw_id)
        if cid in seen:
            raise GameRuleError(f"Card {cid} cannot be cast more than once")
        if cid not in by_id:
            raise GameRuleError(f"Card {cid} was not exiled by Kefka's ability")
        entry = by_id[cid]
        card = entry["card"]
        if _is_land(card):
            raise GameRuleError(f"Land card {card.get('name', cid)} cannot be cast as a spell")
        if cid in alt_attempted:
            raise GameRuleError(
                f"Cannot choose an alternative cost when casting {card.get('name', cid)} "
                "without paying its mana cost (CR 118.9c)"
            )
        if card.get("has_mandatory_additional_cost") and not mandatory_paid.get(cid, False):
            raise GameRuleError(
                f"Mandatory additional cost for {card.get('name', cid)} must be paid to cast it (CR 118.9d)"
            )
        seen.add(cid)
        mv = int(card.get("mana_value", 0))
        if mv < 0:
            raise GameRuleError(f"Invalid negative mana value for {cid}: {mv}")
        cast_record = {
            "id": cid,
            "owner": entry["owner"],
            "card": card,
            "mana_value": mv,
            "x_value": 0 if card.get("has_x_in_cost") else None,
            "paid_without_mana_cost": True,
        }
        cast_in_order.append(cast_record)
        owner = entry["owner"]
        life_loss[owner] = life_loss.get(owner, 0) + mv

    remaining = [
        {"owner": entry["owner"], "card": entry["card"]}
        for cid, entry in by_id.items()
        if cid not in seen
    ]
    return KefkaCastPlan(
        exiled_cards=tuple({"owner": e["owner"], "card": e["card"]} for e in by_id.values()),
        cast_in_order=tuple(cast_in_order),
        stack_resolution_order=tuple(reversed(cast_in_order)),
        remaining_in_exile=tuple(remaining),
        owner_life_loss=life_loss,
    )


# ---------------------------------------------------------------------------
# Kirri, Talented Sprout ({1}{R}{G}{W}, 0/3 Legendary Creature — Plant Druid)
# ---------------------------------------------------------------------------


def kirri_power_toughness_bonus(
    permanent: Mapping[str, Any],
    *,
    kirri_id: str,
    kirri_controller: str,
) -> tuple[int, int]:
    """Return ``(power_bonus, toughness_bonus)`` from Kirri's static ability.

    Per ruling (2024-04-12):
    - Other Plants and Treefolk you control get +2/+0.
    - A creature that is both a Plant and a Treefolk gets only +2/+0.
    - Kirri itself never gets the bonus ("Other").
    """
    if _card_id(permanent) == str(kirri_id):
        return (0, 0)
    if permanent.get("controller") != kirri_controller:
        return (0, 0)
    types, subtypes, _ = _card_type_parts(permanent)
    if "creature" not in types:
        return (0, 0)
    if "plant" in subtypes or "treefolk" in subtypes:
        return (2, 0)
    return (0, 0)


def is_legal_kirri_regrow_target(
    card: Mapping[str, Any],
    *,
    controller_seat: str,
    card_owner: str,
    zone: str,
) -> bool:
    """Return True if ``card`` is a legal target for Kirri's postcombat trigger."""
    if zone.strip().casefold() != "graveyard":
        return False
    if card_owner != controller_seat:
        return False
    types, subtypes, _ = _card_type_parts(card)
    return "land" in types or "plant" in subtypes or "treefolk" in subtypes


def resolve_kirri_postcombat_regrow(
    graveyard: Sequence[Mapping[str, Any]],
    hand: Sequence[Mapping[str, Any]],
    target_card_id: str,
    *,
    controller_seat: str,
) -> tuple[bool, list[dict[str, Any]], list[dict[str, Any]]]:
    """Resolve Kirri's postcombat main phase trigger.

    Returns ``(returned, new_graveyard, new_hand)``. If the target is no longer
    in ``graveyard`` or is no longer a Plant, Treefolk, or land card, the
    ability fizzles (returns ``False`` with unchanged zones).
    """
    new_gy = [dict(c) for c in graveyard]
    new_hand = [dict(c) for c in hand]
    tid = str(target_card_id)
    for idx, card in enumerate(new_gy):
        if _card_id(card) != tid:
            continue
        owner = str(card.get("owner", controller_seat))
        if not is_legal_kirri_regrow_target(
            card,
            controller_seat=controller_seat,
            card_owner=owner,
            zone="graveyard",
        ):
            return False, new_gy, new_hand
        moved = new_gy.pop(idx)
        new_hand.append(moved)
        return True, new_gy, new_hand
    return False, new_gy, new_hand


# ---------------------------------------------------------------------------
# Kynaios and Tiro of Meletis ({R}{G}{W}{U}, 2/8 Legendary Creature)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class KynaiosResolutionResult:
    """Result of resolving Kynaios and Tiro of Meletis's end-step trigger."""

    controller_seat: str
    choice_order: tuple[str, ...]
    lands_entered_simultaneously: dict[str, dict[str, Any]]
    opponents_who_drew: tuple[str, ...]
    controller_drew_initial: bool
    hands: dict[str, list[dict[str, Any]]]
    libraries: dict[str, list[dict[str, Any]]]


def resolve_kynaios_and_tiro_end_step(
    *,
    controller_seat: str,
    seat_order: Sequence[str],
    libraries: Mapping[str, Sequence[Mapping[str, Any]]],
    hands: Mapping[str, Sequence[Mapping[str, Any]]],
    chosen_land_ids: Mapping[str, str | None],
) -> KynaiosResolutionResult:
    """Resolve Kynaios and Tiro of Meletis's end-step trigger.

    Enforces rulings (2016-11-08):
    1. Controller draws a card first (may choose that newly drawn card if it's a land).
    2. Starting with controller and proceeding in turn order, each player
       secretly chooses a land card from their hand (or None).
    3. All chosen lands are revealed and enter the battlefield simultaneously.
    4. Each *opponent* (not the controller) who didn't put a land onto the
       battlefield draws a card.
    """
    order = apnap_order(seat_order, controller_seat)
    new_libs: dict[str, list[dict[str, Any]]] = {
        s: [dict(c) for c in libraries.get(s, ())] for s in order
    }
    new_hands: dict[str, list[dict[str, Any]]] = {
        s: [dict(c) for c in hands.get(s, ())] for s in order
    }

    # Step 1: Controller draws a card.
    controller_drew = False
    if new_libs[controller_seat]:
        new_hands[controller_seat].append(new_libs[controller_seat].pop(0))
        controller_drew = True

    # Step 2: Validate each player's secret choice before moving any lands.
    chosen_indices: dict[str, int] = {}
    for seat in order:
        raw_choice = chosen_land_ids.get(seat)
        if raw_choice is None:
            continue
        cid = str(raw_choice)
        found_idx: int | None = None
        for idx, card in enumerate(new_hands[seat]):
            if _card_id(card) == cid:
                found_idx = idx
                break
        if found_idx is None:
            raise GameRuleError(f"Seat {seat} cannot choose card {cid}: not in hand")
        if not _is_land(new_hands[seat][found_idx]):
            raise GameRuleError(f"Seat {seat} must choose a land card, got {new_hands[seat][found_idx].get('type_line')!r}")
        chosen_indices[seat] = found_idx

    # Step 3: Reveal and move all chosen lands simultaneously.
    entered: dict[str, dict[str, Any]] = {}
    for seat in order:
        if seat in chosen_indices:
            land_card = new_hands[seat].pop(chosen_indices[seat])
            entered[seat] = land_card

    # Step 4: Each opponent who didn't put a land onto the battlefield draws a card.
    opponents_drew: list[str] = []
    for seat in order:
        if seat == controller_seat:
            continue
        if seat not in entered:
            if new_libs[seat]:
                new_hands[seat].append(new_libs[seat].pop(0))
                opponents_drew.append(seat)

    return KynaiosResolutionResult(
        controller_seat=controller_seat,
        choice_order=order,
        lands_entered_simultaneously=entered,
        opponents_who_drew=tuple(opponents_drew),
        controller_drew_initial=controller_drew,
        hands=new_hands,
        libraries=new_libs,
    )


# ---------------------------------------------------------------------------
# Lazotep Quarry (Land — Desert)
# ---------------------------------------------------------------------------


def lazotep_quarry_colorless_mana() -> str:
    """First ability: ``{T}: Add {C}.``"""
    return "C"


def lazotep_quarry_any_color_mana(color: str) -> str:
    """Second ability: ``{T}, Sacrifice a creature: Add one mana of any color.``"""
    norm = str(color).strip().upper()
    if norm not in VALID_MANA_COLORS:
        raise GameRuleError(f"Invalid mana color {color!r}; expected one of {VALID_MANA_COLORS}")
    return norm


def lazotep_quarry_can_activate_eternalize(
    *,
    is_controllers_turn: bool,
    is_main_phase: bool,
    stack_is_empty: bool,
    source_is_tapped: bool,
    sacrificed_desert: Mapping[str, Any],
    target_graveyard_card: Mapping[str, Any],
    x_value: int,
) -> tuple[bool, str | None]:
    """Validate activation conditions for Lazotep Quarry's third ability.

    Enforces:
    - Sorcery speed (controller's turn, main phase, empty stack).
    - Source must be untapped.
    - Sacrificed permanent must be a Desert (may be Lazotep Quarry itself).
    - Target must be a creature card with mana value exactly X (X >= 0).
    """
    if x_value < 0:
        return False, "X must be non-negative"
    if not (is_controllers_turn and is_main_phase and stack_is_empty):
        return False, "Lazotep Quarry's last ability may only be activated as a sorcery (CR 307.5)"
    if source_is_tapped:
        return False, "Lazotep Quarry must be untapped"
    _, sac_subtypes, _ = _card_type_parts(sacrificed_desert)
    if "desert" not in sac_subtypes:
        return False, "Must sacrifice a Desert"
    if not _is_creature(target_graveyard_card):
        return False, "Target must be a creature card"
    mv = int(target_graveyard_card.get("mana_value", 0))
    if mv != x_value:
        return False, f"Target mana value {mv} does not equal X={x_value}"
    return True, None


def build_lazotep_zombie_copy_token(
    printed_card: Mapping[str, Any],
    *,
    controller_seat: str,
    token_id: str,
) -> dict[str, Any]:
    """Build the copiable Zombie token snapshot for Lazotep Quarry.

    Enforces rulings (2024-06-07):
    - Copies only the printed characteristics of ``printed_card`` (ignores any
      prior battlefield counters/damage/modifications passed as non-printed keys).
    - Overrides power/toughness to 4/4, colors to ``["B"]`` (black instead of
      other colors), and creature subtypes to ``["zombie"]`` (Zombie instead of
      other creature types). Non-creature types (e.g. Artifact, Enchantment) and
      supertypes (e.g. Legendary) are preserved.
    - If the copied card has ``{X}`` in its mana cost, X is 0.
    - Preserves printed oracle text / ETB / as-enters / enters-with abilities.
    """
    types, _, supertypes = _card_type_parts(printed_card)
    types.add("creature")
    rendered_type_line = render_layered_type_line(
        {
            "supertypes": supertypes,
            "card_types": types,
            "subtypes": {"zombie"},
        }
    )
    return {
        "id": str(token_id),
        "is_token": True,
        "controller": controller_seat,
        "owner": controller_seat,
        "name": str(printed_card.get("name", "")),
        "mana_cost": str(printed_card.get("mana_cost", "")),
        "mana_value": int(printed_card.get("mana_value", 0)),
        "type_line": f"Token {rendered_type_line}",
        "colors": ["B"],
        "power": "4",
        "toughness": "4",
        "oracle_text": str(printed_card.get("oracle_text", "")),
        "keywords": list(printed_card.get("keywords", ())),
        "copied_x_value": 0 if printed_card.get("has_x_in_cost") else None,
        "copiable_overrides": {
            "colors": ["B"],
            "power": "4",
            "toughness": "4",
            "creature_types": ["zombie"],
        },
    }


def resolve_lazotep_quarry_eternalize(
    *,
    controller_seat: str,
    graveyard: Sequence[Mapping[str, Any]],
    exile: Sequence[Mapping[str, Any]],
    target_card_id: str,
    x_value: int,
    token_id: str,
) -> tuple[bool, list[dict[str, Any]], list[dict[str, Any]], dict[str, Any] | None]:
    """Resolve Lazotep Quarry's third ability.

    Returns ``(resolved, new_graveyard, new_exile, created_token)``. If the
    target is missing or no longer a creature card with mana value ``x_value``,
    the ability fizzles (no token is created).
    """
    new_gy = [dict(c) for c in graveyard]
    new_exile = [dict(c) for c in exile]
    tid = str(target_card_id)
    for idx, card in enumerate(new_gy):
        if _card_id(card) != tid:
            continue
        if not _is_creature(card) or int(card.get("mana_value", 0)) != x_value:
            return False, new_gy, new_exile, None
        exiled_card = new_gy.pop(idx)
        new_exile.append(exiled_card)
        token = build_lazotep_zombie_copy_token(
            exiled_card,
            controller_seat=controller_seat,
            token_id=token_id,
        )
        return True, new_gy, new_exile, token
    return False, new_gy, new_exile, None


# ---------------------------------------------------------------------------
# Legions to Ashes ({1}{W}{B}, Sorcery)
# ---------------------------------------------------------------------------


def is_legal_legions_to_ashes_target(
    permanent: Mapping[str, Any],
    *,
    caster_seat: str,
) -> bool:
    """Return True if ``permanent`` is a nonland permanent an opponent controls."""
    if permanent.get("controller") == caster_seat:
        return False
    return _is_nonland_permanent(permanent)


def resolve_legions_to_ashes(
    *,
    caster_seat: str,
    battlefield: Sequence[Mapping[str, Any]],
    exile: Sequence[Mapping[str, Any]],
    target_permanent_id: str,
) -> tuple[bool, list[dict[str, Any]], list[dict[str, Any]], tuple[str, ...]]:
    """Resolve Legions to Ashes.

    Enforces rulings (2022-10-14):
    - Target need not be a token.
    - If target is illegal on resolution (missing, controlled by caster, or a
      land), the spell fizzles and exiles nothing—even if matching tokens exist.
    - Exiles the target and all *tokens* controlled by *that target's controller*
      with the exact same name (nontoken permanents with the same name and
      tokens controlled by other players are untouched).

    Returns ``(resolved, new_battlefield, new_exile, exiled_ids)``.
    """
    tid = str(target_permanent_id)
    target: Mapping[str, Any] | None = None
    for perm in battlefield:
        if _card_id(perm) == tid:
            target = perm
            break
    if target is None or not is_legal_legions_to_ashes_target(target, caster_seat=caster_seat):
        return False, [dict(p) for p in battlefield], [dict(c) for c in exile], ()

    target_controller = target.get("controller")
    target_name = str(target.get("name", ""))
    new_bf: list[dict[str, Any]] = []
    new_exile = [dict(c) for c in exile]
    exiled_ids: list[str] = []

    for perm in battlefield:
        pid = _card_id(perm)
        should_exile = pid == tid or (
            bool(perm.get("is_token", False))
            and perm.get("controller") == target_controller
            and bool(target_name)
            and str(perm.get("name", "")) == target_name
        )
        if should_exile:
            new_exile.append(dict(perm))
            exiled_ids.append(pid)
        else:
            new_bf.append(dict(perm))

    return True, new_bf, new_exile, tuple(exiled_ids)


# ---------------------------------------------------------------------------
# Loamcrafter Faun ({2}{G}, 3/3 Creature — Satyr Druid)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LoamcrafterReflexiveTrigger:
    """Reflexive trigger created when Loamcrafter Faun's ETB discards >=1 lands."""

    controller_seat: str
    discarded_land_ids: tuple[str, ...]
    max_targets: int


def resolve_loamcrafter_faun_etb(
    *,
    controller_seat: str,
    hand: Sequence[Mapping[str, Any]],
    graveyard: Sequence[Mapping[str, Any]],
    discard_land_ids: Sequence[str],
) -> tuple[LoamcrafterReflexiveTrigger | None, list[dict[str, Any]], list[dict[str, Any]]]:
    """Resolve Loamcrafter Faun's ETB optional land discard.

    Per ruling (2023-09-01):
    - Targets are NOT chosen here. If 1+ lands are discarded, a reflexive
      triggered ability is returned so targets are chosen when it goes on the
      stack (CR 603.12).
    - If 0 lands are discarded, no reflexive trigger is created.
    """
    new_hand = [dict(c) for c in hand]
    new_gy = [dict(c) for c in graveyard]
    if not discard_land_ids:
        return None, new_hand, new_gy

    discard_set: list[str] = []
    seen: set[str] = set()
    for raw_id in discard_land_ids:
        cid = str(raw_id)
        if cid in seen:
            raise GameRuleError(f"Duplicate discard land id: {cid}")
        seen.add(cid)
        discard_set.append(cid)

    # Validate every chosen card is in hand and is a land before mutating.
    to_remove: list[int] = []
    for cid in discard_set:
        found: int | None = None
        for idx, card in enumerate(new_hand):
            if _card_id(card) == cid:
                found = idx
                break
        if found is None:
            raise GameRuleError(f"Card {cid} is not in {controller_seat}'s hand")
        if not _is_land(new_hand[found]):
            raise GameRuleError(f"Loamcrafter Faun can only discard land cards, got {new_hand[found].get('type_line')!r}")
        to_remove.append(found)

    for idx in sorted(to_remove, reverse=True):
        new_gy.append(new_hand.pop(idx))

    trigger = LoamcrafterReflexiveTrigger(
        controller_seat=controller_seat,
        discarded_land_ids=tuple(discard_set),
        max_targets=len(discard_set),
    )
    return trigger, new_hand, new_gy


def validate_loamcrafter_reflexive_targets(
    trigger: LoamcrafterReflexiveTrigger,
    graveyard: Sequence[Mapping[str, Any]],
    target_ids: Sequence[str],
) -> tuple[str, ...]:
    """Validate targets chosen when Loamcrafter Faun's reflexive trigger is stacked."""
    if len(target_ids) > trigger.max_targets:
        raise GameRuleError(
            f"Too many targets ({len(target_ids)}); at most {trigger.max_targets} allowed"
        )
    by_id = {_card_id(c): c for c in graveyard}
    seen: set[str] = set()
    validated: list[str] = []
    for raw_id in target_ids:
        tid = str(raw_id)
        if tid in seen:
            raise GameRuleError(f"Duplicate target id: {tid}")
        if tid not in by_id:
            raise GameRuleError(f"Target {tid} is not in {trigger.controller_seat}'s graveyard")
        if not _is_nonland_permanent_card(by_id[tid]):
            raise GameRuleError(
                f"Target {tid} ({by_id[tid].get('type_line')!r}) is not a nonland permanent card"
            )
        seen.add(tid)
        validated.append(tid)
    return tuple(validated)


def resolve_loamcrafter_reflexive_trigger(
    *,
    graveyard: Sequence[Mapping[str, Any]],
    hand: Sequence[Mapping[str, Any]],
    target_ids: Sequence[str],
) -> tuple[bool, list[dict[str, Any]], list[dict[str, Any]], tuple[str, ...]]:
    """Resolve Loamcrafter Faun's reflexive triggered ability (CR 608.2b).

    Returns ``(resolved, new_graveyard, new_hand, returned_ids)``.
    If ``target_ids`` was non-empty and all targets became illegal, the
    trigger fizzles (returns ``False``). Partial illegality returns the
    remaining legal targets.
    """
    new_gy = [dict(c) for c in graveyard]
    new_hand = [dict(c) for c in hand]
    if not target_ids:
        return True, new_gy, new_hand, ()

    target_set = {str(tid) for tid in target_ids}
    kept_gy: list[dict[str, Any]] = []
    returned: list[str] = []
    for card in new_gy:
        cid = _card_id(card)
        if cid in target_set and _is_nonland_permanent_card(card):
            new_hand.append(card)
            returned.append(cid)
        else:
            kept_gy.append(card)

    if not returned:
        return False, new_gy, [dict(c) for c in hand], ()
    return True, kept_gy, new_hand, tuple(returned)


# ---------------------------------------------------------------------------
# Loaming Shaman ({2}{G}, 3/2 Creature — Centaur Shaman)
# ---------------------------------------------------------------------------


def validate_loaming_shaman_targets(
    *,
    target_player: str,
    legal_players: Iterable[str],
    target_player_graveyard: Sequence[Mapping[str, Any]],
    target_card_ids: Sequence[str],
) -> tuple[str, tuple[str, ...]]:
    """Validate targets for Loaming Shaman's ETB trigger."""
    if target_player not in set(legal_players):
        raise GameRuleError(f"Target player {target_player!r} is not a legal target")
    gy_ids = {_card_id(c) for c in target_player_graveyard}
    seen: set[str] = set()
    validated: list[str] = []
    for raw_id in target_card_ids:
        cid = str(raw_id)
        if cid in seen:
            raise GameRuleError(f"Duplicate target card id: {cid}")
        if cid not in gy_ids:
            raise GameRuleError(f"Target card {cid} is not in {target_player}'s graveyard")
        seen.add(cid)
        validated.append(cid)
    return target_player, tuple(validated)


def resolve_loaming_shaman_etb(
    *,
    target_player: str,
    legal_players_on_resolution: Iterable[str],
    graveyard: Sequence[Mapping[str, Any]],
    library: Sequence[Mapping[str, Any]],
    target_card_ids: Sequence[str],
    rng_seed: int,
) -> tuple[bool, bool, list[dict[str, Any]], list[dict[str, Any]], tuple[str, ...]]:
    """Resolve Loaming Shaman's ETB trigger.

    Enforces rulings (2019-07-12):
    - If ``target_player`` is illegal on resolution, the ability has no effect
      (does not move cards and does not shuffle).
    - If 0 cards are targeted, or all target cards become illegal, the target
      player still shuffles their library.
    - Otherwise, all still-legal target cards move from graveyard into library
      and the library is shuffled deterministically using ``rng_seed``.

    Returns ``(resolved, shuffled, new_graveyard, new_library, moved_ids)``.
    """
    new_gy = [dict(c) for c in graveyard]
    new_lib = [dict(c) for c in library]
    if target_player not in set(legal_players_on_resolution):
        return False, False, new_gy, new_lib, ()

    target_set = {str(cid) for cid in target_card_ids}
    kept_gy: list[dict[str, Any]] = []
    moved_ids: list[str] = []
    for card in new_gy:
        cid = _card_id(card)
        if cid in target_set:
            new_lib.append(card)
            moved_ids.append(cid)
        else:
            kept_gy.append(card)

    rng = random.Random(rng_seed)
    rng.shuffle(new_lib)
    return True, True, kept_gy, new_lib, tuple(moved_ids)


__all__ = [
    "FAMILY_ID",
    "SCHEMA_VERSION",
    "FAMILY_CARDS",
    "P2_B36_SPEC_TABLE",
    "CAPABILITY_KEFKA_END_STEP_GRAVEYARD_CAST",
    "CAPABILITY_KIRRI_PLANT_TREEFOLK_LORD_AND_REGROW",
    "CAPABILITY_KYNAIOS_GROUP_LAND_DROP_DRAW",
    "CAPABILITY_LAZOTEP_QUARRY_ETERNALIZE",
    "CAPABILITY_LEGIONS_TO_ASHES_EXILE",
    "CAPABILITY_LOAMCRAFTER_REFLEXIVE_REGROW",
    "CAPABILITY_LOAMING_SHAMAN_SHUFFLE",
    "apnap_order",
    "state_replay_hash",
    "kefka_has_indestructible",
    "kefka_exile_random_from_graveyards",
    "KefkaCastPlan",
    "resolve_kefka_end_step_casts",
    "kirri_power_toughness_bonus",
    "is_legal_kirri_regrow_target",
    "resolve_kirri_postcombat_regrow",
    "KynaiosResolutionResult",
    "resolve_kynaios_and_tiro_end_step",
    "lazotep_quarry_colorless_mana",
    "lazotep_quarry_any_color_mana",
    "lazotep_quarry_can_activate_eternalize",
    "build_lazotep_zombie_copy_token",
    "resolve_lazotep_quarry_eternalize",
    "is_legal_legions_to_ashes_target",
    "resolve_legions_to_ashes",
    "LoamcrafterReflexiveTrigger",
    "resolve_loamcrafter_faun_etb",
    "validate_loamcrafter_reflexive_targets",
    "resolve_loamcrafter_reflexive_trigger",
    "validate_loaming_shaman_targets",
    "resolve_loaming_shaman_etb",
]

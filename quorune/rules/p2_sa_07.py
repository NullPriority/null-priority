"""Typed rule helpers for Stage A batch ``sa-07`` (2026-11-13 TRC Commander cards).

Residual cards implemented and wired in ``quorune/compiler/p2_wire_sa_07.py``:
- Lieutenant Nyota Uhura (``d55f0074-2772-48b1-8d60-ca2da52d4c9d``):
  Activated ability — Strange new worlds: {4}, {T}: Target opponent exiles the top X
  cards of their library (X = differently named lands you control, exact English names),
  optional cast of an instant or sorcery spell among them without paying its mana cost
  (no alternative costs, optional additional costs allowed, mandatory additional costs
  required, X must be 0 if {X} is in mana cost), then that player puts the rest on the
  bottom of their library in a random order.
- Lt. Arex, Ever-Adapting (``51a2671b-677e-434c-9f1a-d768fe1190c9``):
  ETB triggered ability (front:n3; front:n1 Trample and front:n2 P/T CDA already exact):
  Draw three cards. You may put up to three land cards from your hand onto the
  battlefield tapped. Also exposes exact-name distinct-land count and all-zones P/T CDA
  projection helper reflecting official Scryfall rulings 26041 and 26042.
- Pavel Chekov, First Posting (``473aba5a-5c87-4294-a556-f8aca0e5fe39``):
  Optional draw-replacement effect: choose land or nonland, reveal cards from top of
  library until revealing a card of that kind, put it into hand, put all other revealed
  cards on the bottom of library in a random order. Handles multi-draw independently
  per draw (ruling 22610), empty library replacement preventing draw loss (ruling 22611),
  and no-match library randomization (ruling 22612).
- Planet Killer (``4c2c8cc6-bb90-468a-867b-db56f4eb7e59``):
  Combat-damage-to-player trigger (front:n3; front:n1 Flying/indestructible and front:n2
  attacks-each-combat already exact): put a +1/+1 counter on it for each land that
  player controls. Also exposes attack-requirement helper reflecting ruling 24117.

Already-exact cards in this batch left untouched:
- Optimization Annex (``9f38914f-7870-44bf-887e-ee893e98989c``): exact in all profiles.
- Own the Day (``4a9bfeb2-b4b3-4c69-9739-a878c2704f46``): exact in ``commander_review``
  (``quantity_expression.opponents_attacked_this_turn`` is commander_review-scoped).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import random
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "sa-07"
SCHEMA_VERSION = 1

WIRED_FAMILY_CARDS = (
    "Lieutenant Nyota Uhura",
    "Lt. Arex, Ever-Adapting",
    "Pavel Chekov, First Posting",
    "Planet Killer",
)

ALREADY_EXACT_CARDS = (
    "Optimization Annex",
    "Own the Day",
)

ALL_BATCH_CARDS = (
    "Lieutenant Nyota Uhura",
    "Lt. Arex, Ever-Adapting",
    "Optimization Annex",
    "Own the Day",
    "Pavel Chekov, First Posting",
    "Planet Killer",
)

P2_SA_07_SPEC_TABLE: dict[str, dict[str, Any]] = {
    "Lieutenant Nyota Uhura": {
        "family": FAMILY_ID,
        "oracle_id": "d55f0074-2772-48b1-8d60-ca2da52d4c9d",
        "mana_cost": "{2}{U}",
        "type_line": "Legendary Creature — Human Officer",
        "official_rules": (
            "107.3b",
            "118.9",
            "118.9a",
            "118.9b",
            "118.9c",
            "118.9d",
            "201.2",
            "602.2",
            "602.2a",
            "602.2b",
            "608.2",
            "701.16a",
        ),
    },
    "Lt. Arex, Ever-Adapting": {
        "family": FAMILY_ID,
        "oracle_id": "51a2671b-677e-434c-9f1a-d768fe1190c9",
        "mana_cost": "{5}{G}{U}",
        "type_line": "Legendary Creature — Edosian Officer",
        "official_rules": ("121.1", "201.2", "603.2", "603.3", "604.3", "608.2"),
    },
    "Pavel Chekov, First Posting": {
        "family": FAMILY_ID,
        "oracle_id": "473aba5a-5c87-4294-a556-f8aca0e5fe39",
        "mana_cost": "{2}{G}{U}",
        "type_line": "Legendary Creature — Human Pilot",
        "official_rules": (
            "121.1",
            "121.4",
            "121.6",
            "614.1",
            "614.1a",
            "614.6",
            "614.11",
            "616.1",
            "701.16a",
        ),
    },
    "Planet Killer": {
        "family": FAMILY_ID,
        "oracle_id": "4c2c8cc6-bb90-468a-867b-db56f4eb7e59",
        "mana_cost": "{8}",
        "type_line": "Artifact Creature — Construct",
        "official_rules": (
            "120.2",
            "122.1",
            "122.1a",
            "508.1d",
            "508.1g",
            "510.2",
            "603.2",
            "603.3",
        ),
    },
}


def _deterministic_rng(seed_payload: Mapping[str, Any]) -> random.Random:
    digest = hashlib.sha256(stable_json_bytes(seed_payload)).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _primary_types(type_line: str) -> frozenset[str]:
    left = str(type_line or "").split("—", 1)[0].split("-", 1)[0]
    return frozenset(tok.strip().casefold() for tok in left.split() if tok.strip())


def _is_land(card: Mapping[str, Any]) -> bool:
    return "land" in _primary_types(str(card.get("type_line") or ""))


def _is_instant_or_sorcery(card: Mapping[str, Any]) -> bool:
    types = _primary_types(str(card.get("type_line") or ""))
    return "land" not in types and bool(types & {"instant", "sorcery"})


def _english_name(card: Mapping[str, Any]) -> str:
    return str(card.get("name") or "").strip()


def count_differently_named_lands(permanents: Sequence[Mapping[str, Any]]) -> int:
    """Count lands with exact distinct English names (rulings 26042 & 67564).

    A land without a name (e.g., face-down) has an empty name and does not match
    any named land. Each distinct non-empty exact English name is counted once.
    """
    names: set[str] = set()
    for perm in permanents:
        if not _is_land(perm):
            continue
        name = _english_name(perm)
        if name:
            names.add(name)
    return len(names)


# ---------------------------------------------------------------------------
# Lieutenant Nyota Uhura
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class UhuraCastDecision:
    """Validated free-cast decision for Lieutenant Nyota Uhura's activated ability."""

    card_id: str | None
    x_value: int = 0
    alternative_cost_chosen: bool = False
    optional_additional_costs: tuple[str, ...] = ()
    mandatory_additional_costs_paid: bool = True


@dataclass(frozen=True, slots=True)
class UhuraResolution:
    """Deterministic resolution result for Lieutenant Nyota Uhura."""

    controller: str
    target_opponent: str
    distinct_land_count: int
    exiled_card_ids: tuple[str, ...]
    cast_card_id: str | None
    cast_x_value: int
    cast_additional_costs: tuple[str, ...]
    bottom_random_order_ids: tuple[str, ...]
    remaining_library_ids: tuple[str, ...]
    mana_cost_paid: bool = False


def validate_uhura_free_cast(
    card: Mapping[str, Any],
    *,
    x_value: int = 0,
    alternative_cost_chosen: bool = False,
    mandatory_additional_costs_paid: bool = True,
) -> tuple[bool, str]:
    """Validate casting a spell without paying its mana cost (rulings 67565 & 67566)."""
    if not _is_instant_or_sorcery(card):
        return (False, "not_instant_or_sorcery")
    if alternative_cost_chosen:
        return (False, "alternative_cost_forbidden_with_free_cast")
    if not mandatory_additional_costs_paid:
        return (False, "mandatory_additional_cost_required")
    mana_cost = str(card.get("mana_cost") or "")
    if "{X}" in mana_cost and x_value != 0:
        return (False, "x_must_be_zero_without_paying_mana_cost")
    if x_value < 0:
        return (False, "negative_x")
    return (True, "ok")


def resolve_uhura_activation(
    *,
    controller: str,
    target_opponent: str,
    controller_permanents: Sequence[Mapping[str, Any]],
    opponent_library: Sequence[Mapping[str, Any]],
    cast_decision: UhuraCastDecision | None = None,
    seed: str = "uhura-default",
) -> UhuraResolution:
    """Resolve Lieutenant Nyota Uhura's activated ability cleanly and deterministically."""
    if not controller or not target_opponent or controller == target_opponent:
        raise ValueError("Uhura requires distinct non-empty controller and target_opponent")

    x_count = count_differently_named_lands(controller_permanents)
    exiled = tuple(opponent_library[:x_count])
    remaining = tuple(opponent_library[x_count:])
    exiled_by_id = {str(c["id"]): c for c in exiled}

    cast_card_id: str | None = None
    cast_x_value = 0
    cast_additional: tuple[str, ...] = ()

    if cast_decision is not None and cast_decision.card_id is not None:
        chosen = exiled_by_id.get(cast_decision.card_id)
        if chosen is None:
            raise ValueError(f"Chosen card {cast_decision.card_id!r} was not exiled by Uhura")
        ok, reason = validate_uhura_free_cast(
            chosen,
            x_value=cast_decision.x_value,
            alternative_cost_chosen=cast_decision.alternative_cost_chosen,
            mandatory_additional_costs_paid=cast_decision.mandatory_additional_costs_paid,
        )
        if not ok:
            raise ValueError(f"Invalid Uhura free cast: {reason}")
        cast_card_id = cast_decision.card_id
        cast_x_value = cast_decision.x_value
        cast_additional = tuple(cast_decision.optional_additional_costs)

    rest_ids = [str(c["id"]) for c in exiled if str(c["id"]) != cast_card_id]
    rng = _deterministic_rng(
        {
            "card": "Lieutenant Nyota Uhura",
            "controller": controller,
            "target_opponent": target_opponent,
            "rest_ids": rest_ids,
            "seed": seed,
        }
    )
    rng.shuffle(rest_ids)
    bottom_ids = tuple(rest_ids)

    return UhuraResolution(
        controller=controller,
        target_opponent=target_opponent,
        distinct_land_count=x_count,
        exiled_card_ids=tuple(str(c["id"]) for c in exiled),
        cast_card_id=cast_card_id,
        cast_x_value=cast_x_value,
        cast_additional_costs=cast_additional,
        bottom_random_order_ids=bottom_ids,
        remaining_library_ids=tuple(str(c["id"]) for c in remaining) + bottom_ids,
        mana_cost_paid=False,
    )


# ---------------------------------------------------------------------------
# Lt. Arex, Ever-Adapting
# ---------------------------------------------------------------------------

AREX_MAX_LANDS_FROM_HAND = 3
AREX_DRAW_COUNT = 3


@dataclass(frozen=True, slots=True)
class ArexEtbResolution:
    """Result of resolving Lt. Arex, Ever-Adapting's ETB trigger."""

    controller: str
    drawn_card_ids: tuple[str, ...]
    lands_put_tapped_ids: tuple[str, ...]
    remaining_hand_ids: tuple[str, ...]
    remaining_library_ids: tuple[str, ...]
    enters_tapped: bool = True


def project_arex_power_toughness(
    controller_permanents: Sequence[Mapping[str, Any]],
    *,
    zone: str = "battlefield",
) -> tuple[int, int]:
    """Compute Lt. Arex's P/T CDA in all zones (rulings 26041 & 26042)."""
    if not zone:
        raise ValueError("zone must be non-empty")
    count = count_differently_named_lands(controller_permanents)
    return (count, count)


def resolve_arex_etb(
    *,
    controller: str,
    library: Sequence[Mapping[str, Any]],
    hand: Sequence[Mapping[str, Any]],
    chosen_land_ids: Iterable[str] = (),
) -> ArexEtbResolution:
    """Resolve Lt. Arex's ETB: draw 3, optionally put up to 3 lands from hand onto battlefield tapped."""
    if not controller:
        raise ValueError("Arex ETB requires non-empty controller")

    drawn = tuple(library[:AREX_DRAW_COUNT])
    remaining_library = tuple(library[AREX_DRAW_COUNT:])
    new_hand = list(hand) + list(drawn)
    hand_by_id = {str(c["id"]): c for c in new_hand}

    chosen_ids = list(chosen_land_ids)
    if len(chosen_ids) > AREX_MAX_LANDS_FROM_HAND:
        raise ValueError(
            f"Lt. Arex allows putting at most {AREX_MAX_LANDS_FROM_HAND} lands, got {len(chosen_ids)}"
        )
    seen: set[str] = set()
    put_ids: list[str] = []
    for cid in chosen_ids:
        if cid in seen:
            raise ValueError(f"Duplicate land id chosen for Lt. Arex: {cid!r}")
        card = hand_by_id.get(cid)
        if card is None:
            raise ValueError(f"Chosen land card {cid!r} is not in hand after drawing")
        if not _is_land(card):
            raise ValueError(f"Chosen card {cid!r} is not a land card")
        seen.add(cid)
        put_ids.append(cid)

    remaining_hand = tuple(str(c["id"]) for c in new_hand if str(c["id"]) not in seen)
    return ArexEtbResolution(
        controller=controller,
        drawn_card_ids=tuple(str(c["id"]) for c in drawn),
        lands_put_tapped_ids=tuple(put_ids),
        remaining_hand_ids=remaining_hand,
        remaining_library_ids=tuple(str(c["id"]) for c in remaining_library),
        enters_tapped=True,
    )


# ---------------------------------------------------------------------------
# Pavel Chekov, First Posting
# ---------------------------------------------------------------------------

CHEKOV_CHOICES = frozenset({"land", "nonland"})


@dataclass(frozen=True, slots=True)
class ChekovDrawOutcome:
    """Single draw replacement outcome for Pavel Chekov, First Posting."""

    replaced: bool
    chosen_kind: str | None
    revealed_ids: tuple[str, ...]
    card_to_hand_id: str | None
    bottom_random_order_ids: tuple[str, ...]
    remaining_library_ids: tuple[str, ...]
    drew_from_empty_library_loss: bool = False
    library_randomized_no_match: bool = False


def _matches_chekov_choice(card: Mapping[str, Any], choice: str) -> bool:
    is_land = _is_land(card)
    return is_land if choice == "land" else not is_land


def resolve_chekov_single_draw(
    *,
    controller: str,
    library: Sequence[Mapping[str, Any]],
    replace: bool,
    choice: str | None = None,
    seed: str = "chekov-default",
) -> ChekovDrawOutcome:
    """Resolve one draw with optional Pavel Chekov replacement (rulings 22610, 22611, 22612)."""
    if not controller:
        raise ValueError("Chekov requires non-empty controller")

    if not replace:
        if not library:
            return ChekovDrawOutcome(
                replaced=False,
                chosen_kind=None,
                revealed_ids=(),
                card_to_hand_id=None,
                bottom_random_order_ids=(),
                remaining_library_ids=(),
                drew_from_empty_library_loss=True,
                library_randomized_no_match=False,
            )
        top = library[0]
        rest = tuple(str(c["id"]) for c in library[1:])
        return ChekovDrawOutcome(
            replaced=False,
            chosen_kind=None,
            revealed_ids=(),
            card_to_hand_id=str(top["id"]),
            bottom_random_order_ids=(),
            remaining_library_ids=rest,
            drew_from_empty_library_loss=False,
            library_randomized_no_match=False,
        )

    if choice not in CHEKOV_CHOICES:
        raise ValueError(f"Chekov replacement choice must be 'land' or 'nonland', got {choice!r}")

    if not library:
        # Ruling 22611: empty library replacement puts no card into hand and avoids draw loss.
        return ChekovDrawOutcome(
            replaced=True,
            chosen_kind=choice,
            revealed_ids=(),
            card_to_hand_id=None,
            bottom_random_order_ids=(),
            remaining_library_ids=(),
            drew_from_empty_library_loss=False,
            library_randomized_no_match=False,
        )

    revealed: list[Mapping[str, Any]] = []
    match_idx: int | None = None
    for idx, card in enumerate(library):
        revealed.append(card)
        if _matches_chekov_choice(card, choice):
            match_idx = idx
            break

    if match_idx is None:
        # Ruling 22612: no card of chosen kind -> no card to hand, randomize library.
        all_ids = [str(c["id"]) for c in revealed]
        rng = _deterministic_rng(
            {
                "card": "Pavel Chekov, First Posting",
                "controller": controller,
                "choice": choice,
                "revealed": all_ids,
                "no_match": True,
                "seed": seed,
            }
        )
        rng.shuffle(all_ids)
        bottom_ids = tuple(all_ids)
        return ChekovDrawOutcome(
            replaced=True,
            chosen_kind=choice,
            revealed_ids=tuple(str(c["id"]) for c in revealed),
            card_to_hand_id=None,
            bottom_random_order_ids=bottom_ids,
            remaining_library_ids=bottom_ids,
            drew_from_empty_library_loss=False,
            library_randomized_no_match=True,
        )

    matched = revealed[match_idx]
    other_ids = [str(c["id"]) for c in revealed[:match_idx]]
    rng = _deterministic_rng(
        {
            "card": "Pavel Chekov, First Posting",
            "controller": controller,
            "choice": choice,
            "others": other_ids,
            "seed": seed,
        }
    )
    rng.shuffle(other_ids)
    bottom_ids = tuple(other_ids)
    remaining_top = tuple(str(c["id"]) for c in library[match_idx + 1 :])

    return ChekovDrawOutcome(
        replaced=True,
        chosen_kind=choice,
        revealed_ids=tuple(str(c["id"]) for c in revealed),
        card_to_hand_id=str(matched["id"]),
        bottom_random_order_ids=bottom_ids,
        remaining_library_ids=remaining_top + bottom_ids,
        drew_from_empty_library_loss=False,
        library_randomized_no_match=False,
    )


def resolve_chekov_multidraw(
    *,
    controller: str,
    library: Sequence[Mapping[str, Any]],
    choices: Sequence[str | None],
    seed: str = "chekov-multi",
) -> tuple[ChekovDrawOutcome, ...]:
    """Resolve multiple draws independently (ruling 22610).

    Each entry in ``choices`` is either ``None`` (do not replace that draw),
    ``"land"``, or ``"nonland"``.
    """
    lib_by_id = {str(c["id"]): c for c in library}
    current_lib = list(library)
    outcomes: list[ChekovDrawOutcome] = []
    for idx, ch in enumerate(choices):
        outcome = resolve_chekov_single_draw(
            controller=controller,
            library=current_lib,
            replace=(ch is not None),
            choice=ch,
            seed=f"{seed}:{idx}",
        )
        outcomes.append(outcome)
        current_lib = [lib_by_id[cid] for cid in outcome.remaining_library_ids]
    return tuple(outcomes)


# ---------------------------------------------------------------------------
# Planet Killer
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PlanetKillerTriggerResult:
    """Result of Planet Killer's combat-damage-to-player trigger."""

    damaged_player: str
    land_count: int
    counters_added: int
    counter_type: str = "+1/+1"


def planet_killer_must_attack(
    *,
    tapped: bool = False,
    summoning_sick: bool = False,
    has_haste: bool = False,
    cant_attack: bool = False,
    requires_attack_cost: bool = False,
    cost_already_paid: bool = False,
) -> bool:
    """Return True if Planet Killer is required to attack this combat (ruling 24117)."""
    if tapped or cant_attack:
        return False
    if summoning_sick and not has_haste:
        return False
    if requires_attack_cost and not cost_already_paid:
        return False
    return True


def resolve_planet_killer_combat_damage_trigger(
    *,
    damaged_player: str,
    damaged_player_permanents: Sequence[Mapping[str, Any]],
) -> PlanetKillerTriggerResult:
    """Compute +1/+1 counters added when Planet Killer deals combat damage to a player."""
    if not damaged_player:
        raise ValueError("damaged_player must be non-empty")
    land_count = sum(1 for perm in damaged_player_permanents if _is_land(perm))
    return PlanetKillerTriggerResult(
        damaged_player=damaged_player,
        land_count=land_count,
        counters_added=land_count,
        counter_type="+1/+1",
    )


__all__ = [
    "ALL_BATCH_CARDS",
    "ALREADY_EXACT_CARDS",
    "AREX_DRAW_COUNT",
    "AREX_MAX_LANDS_FROM_HAND",
    "ArexEtbResolution",
    "CHEKOV_CHOICES",
    "ChekovDrawOutcome",
    "FAMILY_ID",
    "P2_SA_07_SPEC_TABLE",
    "PlanetKillerTriggerResult",
    "SCHEMA_VERSION",
    "UhuraCastDecision",
    "UhuraResolution",
    "WIRED_FAMILY_CARDS",
    "count_differently_named_lands",
    "planet_killer_must_attack",
    "project_arex_power_toughness",
    "resolve_arex_etb",
    "resolve_chekov_multidraw",
    "resolve_chekov_single_draw",
    "resolve_planet_killer_combat_damage_trigger",
    "resolve_uhura_activation",
    "validate_uhura_free_cast",
]

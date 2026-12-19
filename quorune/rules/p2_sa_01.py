"""Typed rules helpers for Stage A ``sa-01`` (2026-11-13 TRC Commander cards).

Cards covered with residual baseline IR (wired via ``quorune.compiler.p2_wire_sa_01``):
- Alexander, Ship's Fool (front:n2 activated reveal-each, draw, max-MV random opponent damage)
- Assimilate the Wounded (front:n1 for each opponent, assimilate creature card that died this turn)
- Assimilation Assessor (front:n2 attack trigger assimilate creature card exiled with it)
- B'Elanna Torres, Scrapper (front:n2 activated Surveil 2, optional reveal artifact draw or 2 +1/+1 counters)
- Battle of Wolf 359 (front:n1 nonartifact creatures get -X/-X until end of turn, X = artifact creatures you control)

Note: ``Amanda Grayson, Logic's Link`` is already ``exact`` in the baseline compiler and is left untouched.
No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import re
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "sa-01"

RESIDUAL_CARDS: tuple[str, ...] = (
    "Alexander, Ship's Fool",
    "Assimilate the Wounded",
    "Assimilation Assessor",
    "B'Elanna Torres, Scrapper",
    "Battle of Wolf 359",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = (
    "Amanda Grayson, Logic's Link",
)

FAMILY_CARDS: tuple[str, ...] = tuple(sorted((*RESIDUAL_CARDS, *ALREADY_EXACT_CARDS)))

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _non_empty_str(value: Any, field: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _normalize_tokens(raw: Iterable[str]) -> tuple[str, ...]:
    seen: list[str] = []
    lower_seen: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            continue
        cleaned = item.strip()
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key not in lower_seen:
            lower_seen.add(key)
            seen.append(cleaned)
    return tuple(seen)


# ---------------------------------------------------------------------------
# 1. Alexander, Ship's Fool ({3}{R}{W})
# ---------------------------------------------------------------------------


def card_mana_value_in_library(card: Mapping[str, Any]) -> int:
    """Compute a card's mana value while in a library (CR 202.3 / 202.3e).

    Per Scryfall ruling (2026-10-07): if a card in a library has ``{X}`` in its
    mana cost, X is 0 for the purpose of determining its mana value.
    """
    mana_cost = card.get("mana_cost")
    if isinstance(mana_cost, str):
        if not mana_cost.strip():
            return 0
        total = 0
        for sym in _MANA_SYMBOL_RE.findall(mana_cost):
            token = sym.strip().upper()
            if token in {"X", "Y", "Z"}:
                continue
            if token.isdigit():
                total += int(token)
            elif "/" in token:
                parts = [p.strip() for p in token.split("/")]
                numeric = [int(p) for p in parts if p.isdigit()]
                if numeric:
                    # Hybrid monocolor/generic (e.g. {2/W}) uses the larger value (CR 202.3f).
                    total += max(numeric)
                else:
                    total += 1
            else:
                total += 1
        return total
    mv = card.get("mana_value")
    if isinstance(mv, int) and not isinstance(mv, bool) and mv >= 0:
        return mv
    raise ValueError("card must provide a string mana_cost or non-negative integer mana_value")


@dataclass(frozen=True, slots=True)
class AlexanderRevealDrawResult:
    revealed_by_player: dict[str, str | None]
    mana_values: dict[str, int]
    drawn_by_player: dict[str, str | None]
    max_mana_value: int
    chosen_opponent: str | None
    damage_dealt: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "revealed_by_player": dict(self.revealed_by_player),
            "mana_values": dict(self.mana_values),
            "drawn_by_player": dict(self.drawn_by_player),
            "max_mana_value": self.max_mana_value,
            "chosen_opponent": self.chosen_opponent,
            "damage_dealt": self.damage_dealt,
        }


def resolve_alexander_ships_fool(
    players: Sequence[Mapping[str, Any]],
    *,
    source_controller: str,
    random_opponent_index: int | None = None,
) -> AlexanderRevealDrawResult:
    """Resolve Alexander, Ship's Fool's ``{T}`` ability.

    ``players`` are ordered in APNAP order. Each player entry contains:
    - ``player_id`` (str)
    - ``library`` (list/tuple of card dicts, top card at index 0)
    - optional ``draw_replaced`` (bool)
    """
    _non_empty_str(source_controller, "source_controller")
    if not players:
        raise ValueError("players must be non-empty")

    revealed: dict[str, str | None] = {}
    mana_values: dict[str, int] = {}
    drawn: dict[str, str | None] = {}
    opponents: list[str] = []

    for entry in players:
        pid = _non_empty_str(entry.get("player_id"), "player_id")
        if pid != source_controller:
            opponents.append(pid)
        library = list(entry.get("library", ()))
        if library:
            top = library[0]
            cid = _non_empty_str(top.get("card_id", top.get("name")), "card_id")
            revealed[pid] = cid
            mana_values[pid] = card_mana_value_in_library(top)
        else:
            revealed[pid] = None
            mana_values[pid] = 0

    for entry in players:
        pid = str(entry["player_id"])
        library = list(entry.get("library", ()))
        if library and not entry.get("draw_replaced", False):
            top = library[0]
            drawn[pid] = _non_empty_str(top.get("card_id", top.get("name")), "card_id")
        else:
            drawn[pid] = None

    max_mv = max(mana_values.values(), default=0)
    if not opponents:
        return AlexanderRevealDrawResult(
            revealed_by_player=revealed,
            mana_values=mana_values,
            drawn_by_player=drawn,
            max_mana_value=max_mv,
            chosen_opponent=None,
            damage_dealt=0,
        )

    if random_opponent_index is None:
        idx = 0
    elif (
        type(random_opponent_index) is not int
        or random_opponent_index < 0
        or random_opponent_index >= len(opponents)
    ):
        raise ValueError(
            f"random_opponent_index must be in range [0, {len(opponents)}), got {random_opponent_index!r}"
        )
    else:
        idx = random_opponent_index

    chosen = opponents[idx]
    return AlexanderRevealDrawResult(
        revealed_by_player=revealed,
        mana_values=mana_values,
        drawn_by_player=drawn,
        max_mana_value=max_mv,
        chosen_opponent=chosen,
        damage_dealt=max_mv,
    )


# ---------------------------------------------------------------------------
# 2 & 3. Assimilate keyword action (CR 701.72)
#        - Assimilate the Wounded ({2}{B} Instant)
#        - Assimilation Assessor ({4}{B} Artifact Creature — Borg)
# ---------------------------------------------------------------------------


def apply_assimilate_type_change(card: Mapping[str, Any], *, controller: str) -> dict[str, Any]:
    """Apply CR 701.72 assimilate transformation to a permanent/card entering the battlefield.

    Per Scryfall ruling (2026-10-07):
    - Put it onto the battlefield under ``controller``'s control with a ``+1/+1`` counter.
    - It's a Borg artifact creature and loses all other creature types.
    - It keeps all other supertypes, card types, and non-creature subtypes (e.g., Dryad Arbor
      becomes ``Artifact Land Creature — Forest Borg``).
    """
    _non_empty_str(controller, "controller")
    supertypes = _normalize_tokens(card.get("supertypes", ()))
    raw_types = _normalize_tokens(card.get("card_types", ()))
    # Keep all non-creature types, ensure Artifact and Creature are present.
    non_creature_types = [t for t in raw_types if t.casefold() not in {"artifact", "creature"}]
    card_types = _normalize_tokens(("Artifact", *non_creature_types, "Creature"))

    # Keep all non-creature subtypes (e.g., Forest), drop all prior creature subtypes, add Borg.
    non_creature_subtypes = _normalize_tokens(card.get("non_creature_subtypes", ()))
    creature_subtypes = ("Borg",)

    existing_counters = dict(card.get("counters", {}))
    existing_counters["+1/+1"] = int(existing_counters.get("+1/+1", 0)) + 1

    return {
        "card_id": card.get("card_id", card.get("name")),
        "name": card.get("name"),
        "zone": "battlefield",
        "controller": controller,
        "supertypes": list(supertypes),
        "card_types": list(card_types),
        "non_creature_subtypes": list(non_creature_subtypes),
        "creature_subtypes": list(creature_subtypes),
        "counters": existing_counters,
    }


def is_assimilate_the_wounded_legal_target(
    card: Mapping[str, Any],
    *,
    owner: str,
    current_turn: int,
) -> bool:
    """Return True iff ``card`` is a legal target for Assimilate the Wounded."""
    if type(current_turn) is not int or current_turn < 0:
        raise ValueError("current_turn must be a non-negative integer")
    if card.get("zone") != "graveyard":
        return False
    if card.get("owner") != owner:
        return False
    card_types = {t.casefold() for t in card.get("card_types", ())}
    if "creature" not in card_types:
        return False
    return card.get("put_into_graveyard_from_battlefield_turn") == current_turn


def resolve_assimilate_the_wounded(
    targets_by_opponent: Mapping[str, Mapping[str, Any] | None],
    *,
    controller: str,
    current_turn: int,
) -> dict[str, Any]:
    """Resolve Assimilate the Wounded across all opponents (CR 608.2b / 701.72).

    Skips opponents with ``None`` (up to one target per opponent) and ignores any
    target that became illegal on resolution without failing the remaining legal targets.
    """
    _non_empty_str(controller, "controller")
    if type(current_turn) is not int or current_turn < 0:
        raise ValueError("current_turn must be a non-negative integer")

    assimilated: list[dict[str, Any]] = []
    skipped_illegal: list[str] = []
    for opponent_id, card in sorted(targets_by_opponent.items()):
        _non_empty_str(opponent_id, "opponent_id")
        if opponent_id == controller:
            raise ValueError("targets_by_opponent cannot include the spell controller")
        if card is None:
            continue
        if not is_assimilate_the_wounded_legal_target(card, owner=opponent_id, current_turn=current_turn):
            skipped_illegal.append(str(card.get("card_id", card.get("name", opponent_id))))
            continue
        assimilated.append(apply_assimilate_type_change(card, controller=controller))

    return {
        "controller": controller,
        "assimilated": assimilated,
        "skipped_illegal": skipped_illegal,
    }


def resolve_assimilation_assessor_attack(
    exiled_cards: Sequence[Mapping[str, Any]],
    *,
    source_incarnation_id: str,
    chosen_card_id: str | None,
    controller: str,
) -> dict[str, Any]:
    """Resolve Assimilation Assessor's attack trigger (CR 607.2a / 701.72).

    Only creature cards exiled *with this incarnation* of Assimilation Assessor are eligible.
    """
    _non_empty_str(source_incarnation_id, "source_incarnation_id")
    _non_empty_str(controller, "controller")

    eligible = [
        card
        for card in exiled_cards
        if card.get("zone") == "exile"
        and card.get("exiled_by_incarnation_id") == source_incarnation_id
        and "creature" in {t.casefold() for t in card.get("card_types", ())}
    ]
    if not eligible:
        return {"assimilated": None, "eligible_count": 0}
    if chosen_card_id is None:
        raise ValueError("chosen_card_id is required when an eligible linked creature card is exiled")
    for card in eligible:
        if card.get("card_id") == chosen_card_id:
            return {
                "assimilated": apply_assimilate_type_change(card, controller=controller),
                "eligible_count": len(eligible),
            }
    raise ValueError(f"card {chosen_card_id!r} is not an eligible creature card exiled with {source_incarnation_id!r}")


# ---------------------------------------------------------------------------
# 4. B'Elanna Torres, Scrapper ({1}{U}{R})
# ---------------------------------------------------------------------------


def resolve_belanna_torres_activation(
    library: Sequence[Mapping[str, Any]],
    *,
    graveyard: Sequence[Mapping[str, Any]] = (),
    surveil_to_graveyard_indices: Sequence[int] = (),
    choose_to_reveal: bool = False,
    top_already_revealed: bool = False,
    draw_replaced: bool = False,
) -> dict[str, Any]:
    """Resolve B'Elanna Torres, Scrapper's ``{2}, {T}`` ability (CR 701.25 / 701.20 / 121.1).

    Per Scryfall ruling (2026-10-07): choosing NOT to reveal the top card while
    ``top_already_revealed=True`` (e.g., Benjamin Sisko, Besieged) does NOT count as
    revealing *this way*, so no card is drawn and two ``+1/+1`` counters are placed.
    """
    lib = [dict(c) for c in library]
    gy = [dict(c) for c in graveyard]

    # Surveil 2: look at up to top 2 cards, move chosen indices to graveyard, keep rest on top.
    surveil_count = min(2, len(lib))
    seen_idx: set[int] = set()
    for idx in surveil_to_graveyard_indices:
        if type(idx) is not int or idx < 0 or idx >= surveil_count:
            raise ValueError(f"surveil index {idx!r} out of range for surveil {surveil_count}")
        if idx in seen_idx:
            raise ValueError(f"duplicate surveil index {idx!r}")
        seen_idx.add(idx)

    looked = lib[:surveil_count]
    remaining_lib = lib[surveil_count:]
    kept_on_top: list[dict[str, Any]] = []
    surveilled_to_gy: list[dict[str, Any]] = []
    for i, card in enumerate(looked):
        if i in seen_idx:
            gy.append(card)
            surveilled_to_gy.append(card)
        else:
            kept_on_top.append(card)
    lib = kept_on_top + remaining_lib

    revealed_this_way: dict[str, Any] | None = None
    drew_card: dict[str, Any] | None = None
    if choose_to_reveal and lib:
        top = lib[0]
        revealed_this_way = top
        card_types = {t.casefold() for t in top.get("card_types", ())}
        if "artifact" in card_types and not draw_replaced:
            drew_card = lib.pop(0)

    counters_added = 0 if drew_card is not None else 2
    return {
        "top_already_revealed": bool(top_already_revealed),
        "choose_to_reveal": bool(choose_to_reveal),
        "surveilled_to_graveyard": [c.get("card_id", c.get("name")) for c in surveilled_to_gy],
        "revealed_this_way": (
            revealed_this_way.get("card_id", revealed_this_way.get("name"))
            if revealed_this_way is not None
            else None
        ),
        "drew_card": drew_card.get("card_id", drew_card.get("name")) if drew_card is not None else None,
        "counters_added": counters_added,
        "library_remaining": [c.get("card_id", c.get("name")) for c in lib],
    }


# ---------------------------------------------------------------------------
# 5. Battle of Wolf 359 ({3}{B}{B} Sorcery)
# ---------------------------------------------------------------------------


def resolve_battle_of_wolf_359(
    battlefield: Sequence[Mapping[str, Any]],
    *,
    controller: str,
) -> dict[str, Any]:
    """Resolve Battle of Wolf 359 (CR 611.2c / 613.4c).

    Per Scryfall ruling (2026-10-07): X is calculated only once, as Battle of Wolf 359 resolves.
    Locks in the set of affected nonartifact creatures and the ``-X/-X`` modifier value.
    """
    _non_empty_str(controller, "controller")
    x_value = sum(
        1
        for perm in battlefield
        if perm.get("controller") == controller
        and perm.get("zone", "battlefield") == "battlefield"
        and "artifact" in {t.casefold() for t in perm.get("card_types", ())}
        and "creature" in {t.casefold() for t in perm.get("card_types", ())}
    )
    affected_ids = sorted(
        str(perm.get("object_id", perm.get("card_id", perm.get("name"))))
        for perm in battlefield
        if perm.get("zone", "battlefield") == "battlefield"
        and "creature" in {t.casefold() for t in perm.get("card_types", ())}
        and "artifact" not in {t.casefold() for t in perm.get("card_types", ())}
    )
    return {
        "controller": controller,
        "x_locked": x_value,
        "power_delta": -x_value,
        "toughness_delta": -x_value,
        "duration": "until_end_of_turn",
        "affected_object_ids": affected_ids,
    }


__all__ = [
    "ALREADY_EXACT_CARDS",
    "AlexanderRevealDrawResult",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "RESIDUAL_CARDS",
    "apply_assimilate_type_change",
    "card_mana_value_in_library",
    "is_assimilate_the_wounded_legal_target",
    "resolve_alexander_ships_fool",
    "resolve_assimilate_the_wounded",
    "resolve_assimilation_assessor_attack",
    "resolve_battle_of_wolf_359",
    "resolve_belanna_torres_activation",
    "state_replay_hash",
]

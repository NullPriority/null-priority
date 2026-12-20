"""Rules helpers for P2 Batch 1 worker ``p2-w04`` (bundle ``p2-b1-10``).

Covers five ``counter.producer`` / Saga cards:
1. Vault 12: The Necropolis (``front:n1`` already exact)
   - Chapter II: Create X 2/2 black Zombie Mutant creature tokens, where X is
     the total number of rad counters among players still in the game.
   - Chapter III: Put two +1/+1 counters on each creature you control that's a
     Zombie or Mutant (exactly two even if both Zombie and Mutant).
2. Vault 13: Dweller's Journey (``front:n2`` already exact)
   - Chapter I: For each player, exile up to one other target enchantment or
     creature that player controls until this Saga leaves the battlefield
     (exiles nothing if Vault 13 leaves before resolution).
   - Chapter III: Return two cards exiled with this Saga to the battlefield
     under their owners' control and put the rest on the bottom of their
     owners' libraries (each owner orders their own bottomed cards).
3. Watchful Radstag (``front:n1:evolve`` already exact)
   - Whenever this creature evolves, create a token that's a copy of it
     (triggers once per evolve resolution that places >= 1 +1/+1 counter; uses
     copiable values / LKI if it left the battlefield).
4. Showdown of the Skalds (``front:n1`` already exact)
   - II, III: Whenever you cast a spell this turn, put a +1/+1 counter on
     target creature you control (turn-scoped delayed trigger, stacks if both
     chapters resolve in the same turn).
5. Danny Pink (``front:n1:mentor`` already exact)
   - Creatures you control have "Whenever one or more counters are put on this
     creature for the first time each turn, draw a card." (per-creature
     per-turn tracking across any counter kind).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from ..rad_counter_model import RAD_COUNTER
from .p2_common import (
    has_subtype,
    is_creature,
    normalize_tokens,
    require_nonneg_int,
    state_replay_hash,
)

FAMILY_CARDS: tuple[str, ...] = (
    "Vault 12: The Necropolis",
    "Vault 13: Dweller's Journey",
    "Watchful Radstag",
    "Showdown of the Skalds",
    "Danny Pink",
)

# New Stage A capability IDs (status: "specified" in local/cap-fragments/p2_b1_w04.json)
CAP_VAULT_12_CH2 = "saga.chapter.tokens_equal_total_player_rad_counters"
CAP_VAULT_12_CH3 = "saga.chapter.plus1_counters_each_controlled_zombie_or_mutant"
CAP_VAULT_13_CH1 = "saga.chapter.per_player_exile_other_enchantment_or_creature_until_leave"
CAP_VAULT_13_CH3 = "saga.chapter.return_two_linked_exiled_rest_bottom_owner_order"
CAP_WATCHFUL_RADSTAG_EVOLVE_COPY = "trigger.evolved.create_token_copy_self"
CAP_SHOWDOWN_DELAYED_CAST_COUNTER = "saga.chapter.multi_delayed_cast_plus1_counter_target"
CAP_DANNY_PINK_COUNTER_DRAW = "static.grant.creatures_first_counter_each_turn_draw"

VAULT_12_CH2_DEPS: tuple[str, ...] = (
    CAP_VAULT_12_CH2,
    "counter.producer.saga_lore",
    "token.creation.fixed_definition",
    "variant.rad.inherent_resolution",
    "trigger.placement.apnap",
)
VAULT_12_CH3_DEPS: tuple[str, ...] = (
    CAP_VAULT_12_CH3,
    "counter.producer.saga_lore",
    "counter.producer.fixed_permanent_set_effect",
    "trigger.placement.apnap",
)
VAULT_13_CH1_DEPS: tuple[str, ...] = (
    CAP_VAULT_13_CH1,
    "counter.producer.saga_lore",
    "zone.move.fixed_public_set",
    "target.revalidate_resolution",
    "trigger.placement.apnap",
)
VAULT_13_CH3_DEPS: tuple[str, ...] = (
    CAP_VAULT_13_CH3,
    "counter.producer.saga_lore",
    "zone.move.fixed_public_set",
    "trigger.placement.apnap",
)
WATCHFUL_RADSTAG_DEPS: tuple[str, ...] = (
    CAP_WATCHFUL_RADSTAG_EVOLVE_COPY,
    "counter.producer.evolve",
    "counter.producer.fixed_effect",
    "trigger.placement.apnap",
)
SHOWDOWN_DEPS: tuple[str, ...] = (
    CAP_SHOWDOWN_DELAYED_CAST_COUNTER,
    "counter.producer.saga_lore",
    "counter.producer.fixed_effect",
    "target.revalidate_resolution",
    "trigger.placement.apnap",
)
DANNY_PINK_DEPS: tuple[str, ...] = (
    CAP_DANNY_PINK_COUNTER_DRAW,
    "library.draw.current_turn_settlement",
    "trigger.placement.apnap",
)


def _is_active_player(player: Mapping[str, Any]) -> bool:
    return bool(player.get("in_game", True)) and not bool(player.get("eliminated", False))


def _is_enchantment_or_creature(perm: Mapping[str, Any]) -> bool:
    type_line = perm.get("type_line")
    if isinstance(type_line, str) and type_line.strip():
        types = normalize_tokens(
            tok for part in type_line.replace("—", " ").split() for tok in (part,)
        )
        return "creature" in types or "enchantment" in types
    raw_types = perm.get("types")
    if raw_types is not None:
        types = normalize_tokens(raw_types)
        return "creature" in types or "enchantment" in types
    return False


# ---------------------------------------------------------------------------
# 1. Vault 12: The Necropolis
# ---------------------------------------------------------------------------


def total_rad_counters_among_players(players: Sequence[Mapping[str, Any]]) -> int:
    """Count total rad counters among all players still in the game (CR 107.1b, 729.1)."""
    total = 0
    for player in players:
        if not _is_active_player(player):
            continue
        counters = player.get("counters")
        if isinstance(counters, Mapping):
            amount = require_nonneg_int(counters.get(RAD_COUNTER, 0), label="rad_counters")
        else:
            amount = require_nonneg_int(player.get("rad_counters", 0), label="rad_counters")
        total += amount
    return total


def make_zombie_mutant_token_spec(controller: str) -> dict[str, Any]:
    """Return the canonical 2/2 black Zombie Mutant token specification."""
    return {
        "name": "Zombie Mutant",
        "controller": controller,
        "colors": ("B",),
        "types": ("Creature",),
        "subtypes": ("Zombie", "Mutant"),
        "power": 2,
        "toughness": 2,
        "is_token": True,
    }


def resolve_vault_12_chapter_2(
    *,
    controller: str,
    players: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Vault 12 chapter II using active players' rad counters at resolution."""
    x = total_rad_counters_among_players(players)
    tokens = tuple(make_zombie_mutant_token_spec(controller) for _ in range(x))
    result = {
        "controller": controller,
        "x_total_rad": x,
        "tokens_created": x,
        "tokens": tokens,
    }
    return {**result, "replay_hash": state_replay_hash(result)}


def resolve_vault_12_chapter_3(
    *,
    controller: str,
    permanents: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Put two +1/+1 counters on each creature you control that's a Zombie or Mutant.

    Per official ruling (2024-03-08), a creature that is both a Zombie and a
    Mutant receives exactly two +1/+1 counters, not four.
    """
    buffed_ids: list[str] = []
    for perm in permanents:
        if not perm.get("on_battlefield", True):
            continue
        if perm.get("controller") != controller:
            continue
        if not is_creature(perm):
            continue
        if has_subtype(perm, "zombie") or has_subtype(perm, "mutant"):
            buffed_ids.append(str(perm["id"]))
    result = {
        "controller": controller,
        "buffed_ids": tuple(buffed_ids),
        "counters_per_creature": 2,
        "counter_type": "+1/+1",
    }
    return {**result, "replay_hash": state_replay_hash(result)}


# ---------------------------------------------------------------------------
# 2. Vault 13: Dweller's Journey
# ---------------------------------------------------------------------------


def validate_vault_13_chapter_1_targets(
    *,
    source_id: str,
    players: Sequence[Mapping[str, Any]],
    permanents: Sequence[Mapping[str, Any]],
    targets_by_player: Mapping[str, str | None],
) -> dict[str, Any]:
    """Validate up to one other target enchantment or creature per active player."""
    active_ids = {str(p["id"]) for p in players if _is_active_player(p)}
    by_id = {str(perm["id"]): perm for perm in permanents}

    accepted: dict[str, str] = {}
    rejected: dict[str, str] = {}
    for player_id, target_id in targets_by_player.items():
        pid = str(player_id)
        if pid not in active_ids:
            if target_id is not None:
                rejected[pid] = "player_not_in_game"
            continue
        if target_id is None:
            continue
        tid = str(target_id)
        if tid == source_id:
            rejected[pid] = "cannot_target_self"
            continue
        perm = by_id.get(tid)
        if perm is None or not perm.get("on_battlefield", True):
            rejected[pid] = "not_on_battlefield"
            continue
        if str(perm.get("controller")) != pid:
            rejected[pid] = "wrong_controller"
            continue
        if not _is_enchantment_or_creature(perm):
            rejected[pid] = "not_enchantment_or_creature"
            continue
        accepted[pid] = tid
    return {"accepted": accepted, "rejected": rejected}


def resolve_vault_13_chapter_1(
    *,
    source_id: str,
    source_on_battlefield: bool,
    players: Sequence[Mapping[str, Any]],
    permanents: Sequence[Mapping[str, Any]],
    targets_by_player: Mapping[str, str | None],
) -> dict[str, Any]:
    """Resolve Vault 13 chapter I (CR 610.3, ruling 2024-03-08).

    If Vault 13 leaves the battlefield before chapter I resolves, none of the
    target permanents are exiled at all.
    """
    if not source_on_battlefield:
        result = {
            "source_id": source_id,
            "exiled_ids": (),
            "skipped_reason": "source_left_battlefield",
            "rejected": {},
        }
        return {**result, "replay_hash": state_replay_hash(result)}

    validation = validate_vault_13_chapter_1_targets(
        source_id=source_id,
        players=players,
        permanents=permanents,
        targets_by_player=targets_by_player,
    )
    exiled_ids = tuple(validation["accepted"].values())
    result = {
        "source_id": source_id,
        "exiled_ids": exiled_ids,
        "skipped_reason": None,
        "rejected": validation["rejected"],
    }
    return {**result, "replay_hash": state_replay_hash(result)}


def resolve_vault_13_chapter_3(
    *,
    exiled_cards: Sequence[Mapping[str, Any]],
    chosen_return_ids: Iterable[str],
    owner_bottom_orders: Mapping[str, Sequence[str]] | None = None,
    active_player_ids: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Resolve Vault 13 chapter III (CR 101.3, 609.3, ruling 2024-03-08).

    Returns two cards (or all remaining if fewer than two) exiled with Vault 13
    to the battlefield under their owners' control, and puts the rest on the
    bottom of their owners' libraries in the order each owner chooses.
    """
    active_set = (
        {str(pid) for pid in active_player_ids}
        if active_player_ids is not None
        else None
    )
    pool: dict[str, Mapping[str, Any]] = {
        str(card["id"]): card
        for card in exiled_cards
        if active_set is None or str(card.get("owner")) in active_set
    }
    required_returns = min(2, len(pool))
    chosen_raw = [str(cid) for cid in chosen_return_ids]
    if len(set(chosen_raw)) != len(chosen_raw):
        raise ValueError("chosen_return_ids must not contain duplicates")
    if any(cid not in pool for cid in chosen_raw):
        raise ValueError("chosen_return_ids contains a card not exiled with this Saga")
    if len(chosen_raw) != required_returns:
        raise ValueError(
            f"Vault 13 chapter III must return {required_returns} card(s), got {len(chosen_raw)}"
        )

    returned_to_battlefield = tuple(
        {"id": cid, "owner": str(pool[cid]["owner"])} for cid in chosen_raw
    )
    chosen_set = set(chosen_raw)

    rest_by_owner: dict[str, list[str]] = {}
    for cid, card in pool.items():
        if cid in chosen_set:
            continue
        owner = str(card["owner"])
        rest_by_owner.setdefault(owner, []).append(cid)

    bottomed_by_owner: dict[str, tuple[str, ...]] = {}
    for owner, default_order in rest_by_owner.items():
        if owner_bottom_orders and owner in owner_bottom_orders:
            requested = [str(cid) for cid in owner_bottom_orders[owner]]
            if len(requested) != len(default_order) or set(requested) != set(default_order):
                raise ValueError(
                    f"owner_bottom_orders[{owner!r}] must be a permutation of {default_order}"
                )
            bottomed_by_owner[owner] = tuple(requested)
        else:
            bottomed_by_owner[owner] = tuple(default_order)

    result = {
        "returned_to_battlefield": returned_to_battlefield,
        "bottomed_by_owner": bottomed_by_owner,
    }
    return {**result, "replay_hash": state_replay_hash(result)}


# ---------------------------------------------------------------------------
# 3. Watchful Radstag
# ---------------------------------------------------------------------------


def watchful_radstag_should_trigger(
    *,
    evolved_from_ability: bool,
    counters_placed: int,
) -> bool:
    """Return True iff Watchful Radstag's evolve-copy trigger fires (CR 702.100b).

    Per official ruling (2024-03-08):
    - Triggers once when its evolve ability resolves and puts >= 1 +1/+1
      counter on it (even if a replacement effect puts multiple counters on it).
    - Does not trigger if 0 counters were placed (e.g. left battlefield first).
    - Does not trigger if a +1/+1 counter is put on it from any other source.
    """
    placed = require_nonneg_int(counters_placed, label="counters_placed")
    return bool(evolved_from_ability) and placed >= 1


_COPIABLE_KEYS: tuple[str, ...] = (
    "name",
    "mana_cost",
    "colors",
    "types",
    "subtypes",
    "supertypes",
    "power",
    "toughness",
    "abilities",
    "oracle_text",
)


def resolve_watchful_radstag_evolve_copy(
    *,
    controller: str,
    source_snapshot: Mapping[str, Any],
    used_lki: bool = False,
) -> dict[str, Any]:
    """Create a token copy of Watchful Radstag using copiable values (CR 707.2).

    Excludes counters, damage marked, and non-copy continuous effects. Copies
    any active copy effects reflected in ``source_snapshot['copiable_values']``
    (or top-level copiable attributes), and still works via LKI if Watchful
    Radstag left the battlefield before this trigger resolved (ruling 2024-03-08).
    """
    base = source_snapshot.get("copiable_values")
    source_map = base if isinstance(base, Mapping) else source_snapshot
    token = {
        key: source_map[key]
        for key in _COPIABLE_KEYS
        if key in source_map
    }
    token["controller"] = controller
    token["is_token"] = True
    token["counters"] = {}
    token["damage"] = 0
    result = {
        "controller": controller,
        "used_lki": bool(used_lki),
        "token": token,
    }
    return {**result, "replay_hash": state_replay_hash(result)}


# ---------------------------------------------------------------------------
# 4. Showdown of the Skalds
# ---------------------------------------------------------------------------


def showdown_chapters_triggered(*, previous_lore: int, new_lore: int) -> tuple[int, ...]:
    """Return triggered chapter numbers for Showdown of the Skalds (CR 714.2b)."""
    prev = require_nonneg_int(previous_lore, label="previous_lore")
    curr = require_nonneg_int(new_lore, label="new_lore")
    if curr <= prev:
        return ()
    return tuple(ch for ch in (2, 3) if prev < ch <= curr)


def create_showdown_delayed_trigger(
    *,
    controller: str,
    turn_number: int,
    chapter: int,
) -> dict[str, Any]:
    """Create a turn-scoped delayed trigger from chapter II or III of Showdown."""
    if chapter not in (2, 3):
        raise ValueError(f"Showdown delayed trigger only applies to chapters 2 or 3, got {chapter}")
    turn = require_nonneg_int(turn_number, label="turn_number")
    return {
        "controller": controller,
        "turn_number": turn,
        "chapter": chapter,
        "counter_type": "+1/+1",
        "amount": 1,
    }


def resolve_showdown_spell_cast_trigger(
    *,
    delayed_triggers: Sequence[Mapping[str, Any]],
    caster: str,
    turn_number: int,
    target_creature: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Evaluate active Showdown delayed triggers when a spell is cast."""
    turn = require_nonneg_int(turn_number, label="turn_number")
    active = [
        dt
        for dt in delayed_triggers
        if dt.get("controller") == caster and dt.get("turn_number") == turn
    ]
    if not active:
        result = {"triggered_count": 0, "resolved": False, "counters_added": 0, "target_id": None}
        return {**result, "replay_hash": state_replay_hash(result)}

    valid_target = (
        target_creature is not None
        and bool(target_creature.get("on_battlefield", True))
        and target_creature.get("controller") == caster
        and is_creature(target_creature)
    )
    if not valid_target:
        result = {
            "triggered_count": len(active),
            "resolved": False,
            "counters_added": 0,
            "target_id": None,
        }
        return {**result, "replay_hash": state_replay_hash(result)}

    result = {
        "triggered_count": len(active),
        "resolved": True,
        "counters_added": len(active),
        "target_id": str(target_creature["id"]),
    }
    return {**result, "replay_hash": state_replay_hash(result)}


# ---------------------------------------------------------------------------
# 5. Danny Pink
# ---------------------------------------------------------------------------


def danny_pink_grants_ability(
    *,
    danny_on_battlefield: bool,
    danny_controller: str,
    creature: Mapping[str, Any],
) -> bool:
    """Return True iff Danny Pink currently grants the counter-draw trigger (CR 613.1f)."""
    return (
        bool(danny_on_battlefield)
        and bool(creature.get("on_battlefield", True))
        and creature.get("controller") == danny_controller
        and is_creature(creature)
    )


def record_danny_pink_counter_event(
    *,
    danny_on_battlefield: bool,
    danny_controller: str,
    creature: Mapping[str, Any],
    counters_added: int,
    turn_number: int,
    triggered_by_creature_turn: Mapping[str, int],
) -> dict[str, Any]:
    """Process one counter-placement event against Danny Pink's granted trigger.

    Per CR 122.6 and CR 603.2c:
    - Any counter kind counts; multiple counters placed at once trigger once.
    - Tracked independently per creature per turn.
    - Returns updated ``triggered_by_creature_turn`` mapping (pure/immutable).
    """
    added = require_nonneg_int(counters_added, label="counters_added")
    turn = require_nonneg_int(turn_number, label="turn_number")
    cid = str(creature["id"])
    updated = dict(triggered_by_creature_turn)

    if added == 0:
        return {"triggered": False, "updated_turn_state": updated, "cards_to_draw": 0}
    if not danny_pink_grants_ability(
        danny_on_battlefield=danny_on_battlefield,
        danny_controller=danny_controller,
        creature=creature,
    ):
        return {"triggered": False, "updated_turn_state": updated, "cards_to_draw": 0}
    if updated.get(cid) == turn:
        return {"triggered": False, "updated_turn_state": updated, "cards_to_draw": 0}

    updated[cid] = turn
    return {"triggered": True, "updated_turn_state": updated, "cards_to_draw": 1}


def resolve_danny_pink_draw_trigger(*, controller: str, draw_count: int = 1) -> dict[str, Any]:
    """Resolve the granted draw trigger (still resolves if Danny Pink leaves)."""
    count = require_nonneg_int(draw_count, label="draw_count")
    return {"controller": controller, "cards_drawn": count}


__all__ = [
    "CAP_DANNY_PINK_COUNTER_DRAW",
    "CAP_SHOWDOWN_DELAYED_CAST_COUNTER",
    "CAP_VAULT_12_CH2",
    "CAP_VAULT_12_CH3",
    "CAP_VAULT_13_CH1",
    "CAP_VAULT_13_CH3",
    "CAP_WATCHFUL_RADSTAG_EVOLVE_COPY",
    "DANNY_PINK_DEPS",
    "FAMILY_CARDS",
    "SHOWDOWN_DEPS",
    "VAULT_12_CH2_DEPS",
    "VAULT_12_CH3_DEPS",
    "VAULT_13_CH1_DEPS",
    "VAULT_13_CH3_DEPS",
    "WATCHFUL_RADSTAG_DEPS",
    "create_showdown_delayed_trigger",
    "danny_pink_grants_ability",
    "make_zombie_mutant_token_spec",
    "record_danny_pink_counter_event",
    "resolve_danny_pink_draw_trigger",
    "resolve_showdown_spell_cast_trigger",
    "resolve_vault_12_chapter_2",
    "resolve_vault_12_chapter_3",
    "resolve_vault_13_chapter_1",
    "resolve_vault_13_chapter_3",
    "resolve_watchful_radstag_evolve_copy",
    "showdown_chapters_triggered",
    "total_rad_counters_among_players",
    "validate_vault_13_chapter_1_targets",
    "watchful_radstag_should_trigger",
]

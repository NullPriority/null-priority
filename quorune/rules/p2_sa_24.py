"""Typed rules helpers for Stage A ``sa-24`` (2026 Commander precon cards).

Cards covered (all 6 have residual baseline IR and are wired via ``quorune.compiler.p2_wire_sa_24``):
- Kimoyo Beads (front:n1..n4 collapsed into modal end-step trigger with Prime Bead blink reset)
- Klaw, Master of Sound (front:n2 play-from-exile indestructible; front:n3 combat-damage face-down exile play;
  front:n1 Deathtouch already exact and preserved)
- Lady Loki, Agent of Chaos (front:n1 first instant/sorcery/Villain cast exile + cascade + difference damage)
- Living Laser (front:n2 attack trigger nonlegendary self-copies per discard + end-step exile;
  front:n1 Haste already exact and preserved)
- Loki, the Deceiver (front:n1 attack trigger nonlegendary Illusion copy of another target Villain + end-step sacrifice;
  front:n2 Villain combat damage draw trigger already exact and preserved)
- Love on the Battlefield (front:n1 attack with exactly two creatures: first strike, draw, delayed +1/+1 counter)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import hashlib
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "sa-24"

RESIDUAL_CARDS: tuple[str, ...] = (
    "Kimoyo Beads",
    "Klaw, Master of Sound",
    "Lady Loki, Agent of Chaos",
    "Living Laser",
    "Loki, the Deceiver",
    "Love on the Battlefield",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ()

FAMILY_CARDS: tuple[str, ...] = tuple(sorted(RESIDUAL_CARDS))

KIMOYO_MODES: tuple[str, ...] = ("av_bead", "communication_bead", "prime_bead")
LADY_LOKI_SPELL_TYPES: frozenset[str] = frozenset({"instant", "sorcery", "villain"})


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _non_empty_str(value: Any, field: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _non_negative_int(value: Any, field: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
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
# 1. Kimoyo Beads ({4} Artifact)
# ---------------------------------------------------------------------------


def resolve_kimoyo_beads_end_step(
    *,
    mode: str,
    chosen_modes: Iterable[str],
    controller: str,
    owner: str,
    incarnation_id: str,
    next_incarnation_id: str | None = None,
) -> dict[str, Any]:
    """Resolve Kimoyo Beads' modal end-step trigger (CR 700.2d / 400.7).

    Tracks which modes have been chosen for the current incarnation. Selecting
    ``prime_bead`` gains 3 life and blinks Kimoyo Beads (exiles it, then returns
    it under its owner's control as a new object with reset ``chosen_modes``).
    """
    _non_empty_str(controller, "controller")
    _non_empty_str(owner, "owner")
    _non_empty_str(incarnation_id, "incarnation_id")

    normalized_mode = _non_empty_str(mode, "mode").strip().casefold()
    if normalized_mode not in KIMOYO_MODES:
        raise ValueError(f"Unknown Kimoyo Beads mode: {mode!r}")

    prior = tuple(m.strip().casefold() for m in chosen_modes if isinstance(m, str) and m.strip())
    if normalized_mode in prior:
        raise ValueError(f"Kimoyo Beads mode {normalized_mode!r} has already been chosen for this incarnation")

    updated_chosen = (*prior, normalized_mode)
    result: dict[str, Any] = {
        "controller": controller,
        "owner": owner,
        "mode": normalized_mode,
        "incarnation_id": incarnation_id,
        "cards_drawn": 0,
        "tokens_created": (),
        "life_gained": 0,
        "blinked": False,
        "returned_under": None,
        "chosen_modes": updated_chosen,
    }

    if normalized_mode == "av_bead":
        result["cards_drawn"] = 1
    elif normalized_mode == "communication_bead":
        result["tokens_created"] = (
            {
                "name": "Soldier",
                "power": 1,
                "toughness": 1,
                "colors": ("white",),
                "card_types": ("Creature",),
                "subtypes": ("Soldier",),
                "controller": controller,
            },
            {
                "name": "Soldier",
                "power": 1,
                "toughness": 1,
                "colors": ("white",),
                "card_types": ("Creature",),
                "subtypes": ("Soldier",),
                "controller": controller,
            },
        )
    else:  # prime_bead
        new_id = _non_empty_str(next_incarnation_id, "next_incarnation_id")
        if new_id == incarnation_id:
            raise ValueError("Prime Bead blink must create a new incarnation_id (CR 400.7)")
        result["life_gained"] = 3
        result["blinked"] = True
        result["returned_under"] = owner
        result["incarnation_id"] = new_id
        result["chosen_modes"] = ()

    return result


# ---------------------------------------------------------------------------
# 2. Klaw, Master of Sound ({2}{B} Legendary Creature — Elemental Rogue Villain)
# ---------------------------------------------------------------------------


def resolve_klaw_play_from_exile(
    *,
    source_controller: str,
    actor: str,
    origin_zone: str,
    card_id: str,
) -> dict[str, Any]:
    """Resolve Klaw's play-from-exile trigger (CR 603.2 / 702.12).

    Only triggers when Klaw's controller plays a card from exile.
    """
    _non_empty_str(source_controller, "source_controller")
    _non_empty_str(actor, "actor")
    _non_empty_str(origin_zone, "origin_zone")
    _non_empty_str(card_id, "card_id")

    triggered = actor == source_controller and origin_zone.strip().casefold() == "exile"
    return {
        "triggered": triggered,
        "card_id": card_id,
        "keyword_granted": "indestructible" if triggered else None,
        "duration": "until_end_of_turn" if triggered else None,
    }


def resolve_klaw_combat_damage_exile(
    *,
    source_controller: str,
    damaged_player: str,
    opponent_library: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Klaw's combat-damage trigger (CR 406.3 / 609.7a / 708.2).

    Looks at the top card of the damaged player's library and exiles it face down.
    Klaw's controller may play it for as long as it remains exiled, and mana of any
    type can be spent to cast a spell this way.
    """
    _non_empty_str(source_controller, "source_controller")
    _non_empty_str(damaged_player, "damaged_player")

    if not opponent_library:
        return {
            "triggered": True,
            "damaged_player": damaged_player,
            "exiled_card_id": None,
            "face_down": True,
            "visible_to": (source_controller,),
            "playable_by": None,
            "play_duration": None,
            "mana_of_any_type": False,
            "library_remaining": [],
        }

    top = dict(opponent_library[0])
    card_id = _non_empty_str(top.get("card_id", top.get("name")), "card_id")
    remaining = [c.get("card_id", c.get("name")) for c in opponent_library[1:]]
    is_land = "land" in {str(t).casefold() for t in top.get("card_types", ())}
    return {
        "triggered": True,
        "damaged_player": damaged_player,
        "exiled_card_id": card_id,
        "face_down": True,
        # Only Klaw's controller looks at the face-down card when exiled (privacy invariant).
        "visible_to": (source_controller,),
        "playable_by": source_controller,
        "play_duration": "as_long_as_exiled",
        "mana_of_any_type": not is_land,
        "library_remaining": remaining,
    }


# ---------------------------------------------------------------------------
# 3. Lady Loki, Agent of Chaos ({5}{R} Legendary Creature — God Sorcerer Villain)
# ---------------------------------------------------------------------------


def _is_lady_loki_spell(spell: Mapping[str, Any]) -> bool:
    types = {str(t).casefold() for t in spell.get("card_types", ())}
    subtypes = {str(s).casefold() for s in spell.get("subtypes", ())}
    return bool((types | subtypes) & LADY_LOKI_SPELL_TYPES)


def resolve_lady_loki_first_spell_trigger(
    *,
    spell: Mapping[str, Any],
    controller: str,
    opponents: Sequence[str],
    library: Sequence[Mapping[str, Any]],
    prior_matching_spells_this_turn: int,
    cast_exiled_card: bool = True,
) -> dict[str, Any]:
    """Resolve Lady Loki, Agent of Chaos's first-spell trigger (CR 202.3 / 603.2 / 118.9).

    Exiles the triggering spell, then exiles cards from the top of controller's
    library until a nonland card is exiled. Deals damage to each opponent equal to
    ``abs(spell_mv - nonland_mv)``, and optionally casts that nonland card without
    paying its mana cost.
    """
    _non_empty_str(controller, "controller")
    _non_negative_int(prior_matching_spells_this_turn, "prior_matching_spells_this_turn")

    spell_id = _non_empty_str(spell.get("card_id", spell.get("name")), "spell.card_id")
    spell_mv = _non_negative_int(spell.get("mana_value"), "spell.mana_value")

    if prior_matching_spells_this_turn > 0 or not _is_lady_loki_spell(spell):
        return {
            "triggered": False,
            "exiled_spell_id": None,
            "exiled_from_library": (),
            "hit_nonland_card_id": None,
            "damage_per_opponent": 0,
            "damage_by_opponent": {},
            "cast_without_paying_mana_cost": False,
            "cast_card_id": None,
            "library_remaining": [c.get("card_id", c.get("name")) for c in library],
        }

    exiled_from_library: list[str] = []
    hit_card: Mapping[str, Any] | None = None
    remaining_index = len(library)

    for idx, card in enumerate(library):
        cid = _non_empty_str(card.get("card_id", card.get("name")), "library.card_id")
        exiled_from_library.append(cid)
        types = {str(t).casefold() for t in card.get("card_types", ())}
        if "land" not in types:
            hit_card = card
            remaining_index = idx + 1
            break

    if hit_card is None:
        damage = 0
        hit_id = None
        did_cast = False
    else:
        hit_mv = _non_negative_int(hit_card.get("mana_value"), "hit_card.mana_value")
        hit_id = _non_empty_str(hit_card.get("card_id", hit_card.get("name")), "hit_card.card_id")
        damage = abs(spell_mv - hit_mv)
        did_cast = bool(cast_exiled_card)

    damage_by_opponent = {
        _non_empty_str(opp, "opponent"): damage
        for opp in opponents
        if opp != controller
    }
    return {
        "triggered": True,
        "exiled_spell_id": spell_id,
        "exiled_from_library": tuple(exiled_from_library),
        "hit_nonland_card_id": hit_id,
        "damage_per_opponent": damage,
        "damage_by_opponent": damage_by_opponent,
        "cast_without_paying_mana_cost": did_cast,
        "cast_card_id": hit_id if did_cast else None,
        "library_remaining": [c.get("card_id", c.get("name")) for c in library[remaining_index:]],
    }


# ---------------------------------------------------------------------------
# 4. Living Laser ({4}{R} Legendary Creature — Elemental Villain)
# ---------------------------------------------------------------------------


def resolve_living_laser_attack(
    *,
    source_id: str,
    controller: str,
    defending_player: str,
    cards_discarded_this_turn: int,
) -> dict[str, Any]:
    """Resolve Living Laser's attack trigger (CR 508.4 / 603.7 / 707.2 / 707.9b).

    Creates one tapped and attacking nonlegendary token copy of Living Laser for
    each card its controller has discarded this turn, and registers a delayed
    trigger to exile those tokens at the beginning of the next end step.
    """
    _non_empty_str(source_id, "source_id")
    _non_empty_str(controller, "controller")
    _non_empty_str(defending_player, "defending_player")
    count = _non_negative_int(cards_discarded_this_turn, "cards_discarded_this_turn")

    tokens = tuple(
        {
            "token_id": f"{source_id}:copy:{idx + 1}",
            "copy_of": source_id,
            "name": "Living Laser",
            "controller": controller,
            "legendary": False,
            "tapped": True,
            "attacking": defending_player,
            "delayed_action": "exile_at_next_end_step",
        }
        for idx in range(count)
    )
    return {
        "source_id": source_id,
        "controller": controller,
        "token_count": count,
        "tokens": tokens,
        "delayed_trigger": (
            {
                "event": "end_step.begin",
                "action": "exile",
                "token_ids": tuple(t["token_id"] for t in tokens),
            }
            if tokens
            else None
        ),
    }


# ---------------------------------------------------------------------------
# 5. Loki, the Deceiver ({1}{U}{B}{R} Legendary Creature — God Sorcerer Villain)
# ---------------------------------------------------------------------------


def resolve_loki_attack(
    *,
    source_id: str,
    controller: str,
    defending_player: str,
    target: Mapping[str, Any],
) -> dict[str, Any]:
    """Resolve Loki, the Deceiver's attack trigger (CR 508.4 / 603.7 / 707.9b / 707.9d).

    Target must be *another* Villain controlled by Loki's controller. Creates a
    tapped and attacking nonlegendary copy that is an Illusion in addition to its
    other types, and registers a delayed trigger to sacrifice it at the next end step.
    """
    _non_empty_str(source_id, "source_id")
    _non_empty_str(controller, "controller")
    _non_empty_str(defending_player, "defending_player")

    target_id = _non_empty_str(target.get("object_id", target.get("card_id", target.get("name"))), "target.object_id")
    if target_id == source_id:
        raise ValueError("Loki, the Deceiver must target another Villain you control, not itself")
    if target.get("controller") != controller:
        raise ValueError("Loki, the Deceiver must target a Villain you control")
    subtypes = _normalize_tokens(target.get("subtypes", ()))
    if "villain" not in {s.casefold() for s in subtypes}:
        raise ValueError("Loki, the Deceiver must target a Villain")

    new_subtypes = _normalize_tokens((*subtypes, "Illusion"))
    supertypes = tuple(
        s for s in _normalize_tokens(target.get("supertypes", ())) if s.casefold() != "legendary"
    )
    token_id = f"{source_id}:illusion:{target_id}"
    return {
        "source_id": source_id,
        "controller": controller,
        "target_id": target_id,
        "token": {
            "token_id": token_id,
            "copy_of": target_id,
            "name": target.get("name", target_id),
            "controller": controller,
            "supertypes": supertypes,
            "legendary": False,
            "subtypes": new_subtypes,
            "tapped": True,
            "attacking": defending_player,
            "delayed_action": "sacrifice_at_next_end_step",
        },
        "delayed_trigger": {
            "event": "end_step.begin",
            "action": "sacrifice",
            "token_ids": (token_id,),
        },
    }


# ---------------------------------------------------------------------------
# 6. Love on the Battlefield ({1}{U}{R} Enchantment)
# ---------------------------------------------------------------------------


def resolve_love_on_the_battlefield_attack(
    *,
    attackers: Sequence[str],
    controller: str,
) -> dict[str, Any]:
    """Resolve Love on the Battlefield's attack trigger (CR 508.1 / 603.2 / 702.7 / 603.7).

    Triggers only when attacking with *exact* count 2 creatures.
    """
    _non_empty_str(controller, "controller")
    unique_attackers = tuple(_non_empty_str(a, "attacker") for a in attackers)
    if len(unique_attackers) != len(set(unique_attackers)):
        raise ValueError("attackers must not contain duplicate object IDs")

    if len(unique_attackers) != 2:
        return {
            "triggered": False,
            "controller": controller,
            "first_strike_granted_to": (),
            "duration": None,
            "cards_drawn": 0,
            "watched_combat_damage_creatures": (),
        }

    return {
        "triggered": True,
        "controller": controller,
        "first_strike_granted_to": unique_attackers,
        "duration": "until_end_of_turn",
        "cards_drawn": 1,
        "watched_combat_damage_creatures": unique_attackers,
    }


def resolve_love_on_the_battlefield_combat_damage(
    *,
    watched_creatures: Sequence[str],
    dealing_creature: str,
    is_combat_damage: bool,
    damaged_is_player: bool,
    same_combat: bool,
) -> dict[str, Any]:
    """Resolve Love on the Battlefield's delayed combat-damage trigger (CR 510.1 / 122.1a)."""
    creature_id = _non_empty_str(dealing_creature, "dealing_creature")
    watched = set(watched_creatures)
    triggered = (
        bool(is_combat_damage)
        and bool(damaged_is_player)
        and bool(same_combat)
        and creature_id in watched
    )
    return {
        "triggered": triggered,
        "creature_id": creature_id,
        "counters_added": {"+1/+1": 1} if triggered else {},
    }


__all__ = [
    "ALREADY_EXACT_CARDS",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "KIMOYO_MODES",
    "LADY_LOKI_SPELL_TYPES",
    "RESIDUAL_CARDS",
    "resolve_kimoyo_beads_end_step",
    "resolve_klaw_combat_damage_exile",
    "resolve_klaw_play_from_exile",
    "resolve_lady_loki_first_spell_trigger",
    "resolve_living_laser_attack",
    "resolve_loki_attack",
    "resolve_love_on_the_battlefield_attack",
    "resolve_love_on_the_battlefield_combat_damage",
    "state_replay_hash",
]

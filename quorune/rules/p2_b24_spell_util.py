"""Shared-mechanic helpers for the ``p2-b24-spell-util`` instant/sorcery precon staple family.

Cards covered:
- Fresh Meat (turn-scoped creature-to-graveyard count -> 3/3 green Beast tokens)
- Illusionist's Gambit (declare-blockers timing, remove/untap attackers, forced additional combat)
- Unexpectedly Absent (nonland permanent tucked beneath top X cards of owner's library)
- Aetherspouts (APNAP owner top/bottom choice for attacking creatures, privacy-safe ordering)
- Animist's Awakening (reveal top X, lands tapped / rest random bottom, spell mastery untap)
- Apex of Power (exile top 7 castable until EOT, +10 mana of one color only if cast from hand)
- Avacyn's Judgment (madness {X}{R}, divided damage keeping original split on partial fizzle)
- Bathe in Light (radiance, single target, shares-a-color protection checked on resolution)
- Benevolent Offering (two non-target opponent choices, tokens then life gain before SBAs)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import random
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "p2-b24-spell-util"

FAMILY_CARDS = (
    "Fresh Meat",
    "Illusionist's Gambit",
    "Unexpectedly Absent",
    "Aetherspouts",
    "Animist's Awakening",
    "Apex of Power",
    "Avacyn's Judgment",
    "Bathe in Light",
    "Benevolent Offering",
)

VALID_MANA_COLORS = ("W", "U", "B", "R", "G")

# ---------------------------------------------------------------------------
# Shared turn-order & replay helpers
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


# ---------------------------------------------------------------------------
# Fresh Meat ({3}{G} Instant)
# ---------------------------------------------------------------------------

FRESH_MEAT_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Beast",
    "characteristics": {
        "type_line": "Token Creature — Beast",
        "power": "3",
        "toughness": "3",
        "colors": ["G"],
        "keywords": [],
    },
}


def fresh_meat_beast_count(
    died_events: Iterable[Mapping[str, Any]],
    caster_seat: str,
) -> int:
    """Count creatures put into ``caster_seat``'s graveyard from the battlefield this turn.

    Per ruling (2011-06-01): includes creature tokens that entered under
    ``caster_seat``'s control and nontoken creatures ``caster_seat`` owned
    even if controlled by another player. Excludes non-creatures, other
    players' graveyards, and moves from zones other than the battlefield.
    """
    if type(caster_seat) is not str or not caster_seat:
        raise ValueError("caster_seat must be a non-empty string")
    count = 0
    for event in died_events:
        if not event.get("is_creature", False):
            continue
        if str(event.get("from_zone", "")).strip().casefold() != "battlefield":
            continue
        if str(event.get("to_zone", "")).strip().casefold() != "graveyard":
            continue
        if event.get("owner") != caster_seat:
            continue
        count += 1
    return count


def resolve_fresh_meat(
    source_ref: str,
    caster_seat: str,
    died_events: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Fresh Meat into a deterministic token-creation payload."""
    quantity = fresh_meat_beast_count(died_events, caster_seat)
    return {
        "source_ref": source_ref,
        "controller": caster_seat,
        "quantity": quantity,
        "token": dict(FRESH_MEAT_TOKEN_DEFINITION),
    }


# ---------------------------------------------------------------------------
# Illusionist's Gambit ({2}{U}{U} Instant)
# ---------------------------------------------------------------------------


def can_cast_illusionists_gambit(
    *,
    step: str,
    active_seat: str,
    caster_seat: str,
) -> tuple[bool, str | None]:
    """Enforce: cast only during the declare blockers step on an opponent's turn."""
    if step.strip().casefold() != "declare_blockers":
        return False, "not_declare_blockers_step"
    if active_seat == caster_seat:
        return False, "not_opponents_turn"
    return True, None


@dataclass(frozen=True, slots=True)
class GambitCombatDirective:
    """Additional combat directive created when Illusionist's Gambit resolves."""

    source_ref: str
    affected_attacker_ids: tuple[str, ...]
    forbidden_player: str
    forbidden_planeswalker_controller: str
    additional_combat_phase: bool = True
    must_attack_if_able: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_ref": self.source_ref,
            "affected_attacker_ids": list(self.affected_attacker_ids),
            "forbidden_player": self.forbidden_player,
            "forbidden_planeswalker_controller": self.forbidden_planeswalker_controller,
            "additional_combat_phase": self.additional_combat_phase,
            "must_attack_if_able": self.must_attack_if_able,
        }


def resolve_illusionists_gambit(
    source_ref: str,
    attacking_creatures: Sequence[Mapping[str, Any]],
    caster_seat: str,
) -> tuple[tuple[dict[str, Any], ...], GambitCombatDirective]:
    """Remove all attacking creatures from combat, untap them, and build directive."""
    updated: list[dict[str, Any]] = []
    affected_ids: list[str] = []
    for creature in attacking_creatures:
        copy = dict(creature)
        if copy.get("attacking", False):
            copy["attacking"] = False
            copy["tapped"] = False
            affected_ids.append(str(copy["id"]))
        updated.append(copy)
    directive = GambitCombatDirective(
        source_ref=source_ref,
        affected_attacker_ids=tuple(affected_ids),
        forbidden_player=caster_seat,
        forbidden_planeswalker_controller=caster_seat,
    )
    return tuple(updated), directive


def can_gambit_creature_attack(
    directive: GambitCombatDirective,
    creature_id: str,
    *,
    defender_seat: str | None = None,
    defending_planeswalker_controller: str | None = None,
) -> bool:
    """Affected creatures cannot attack the caster or planeswalkers they control."""
    if creature_id not in directive.affected_attacker_ids:
        return True
    if defender_seat == directive.forbidden_player:
        return False
    if defending_planeswalker_controller == directive.forbidden_planeswalker_controller:
        return False
    return True


def gambit_attack_required(
    directive: GambitCombatDirective,
    creature_id: str,
    *,
    is_tapped: bool = False,
    has_summoning_sickness: bool = False,
    has_haste: bool = False,
    cant_attack_effect: bool = False,
    has_attack_cost: bool = False,
) -> bool:
    """Return True if ``creature_id`` is forced to attack in the extra combat phase.

    Per rulings (2013-10-17): creatures that didn't attack earlier aren't
    forced, and tapped/sick/prohibited creatures or ones requiring an attack
    cost don't have to attack.
    """
    if creature_id not in directive.affected_attacker_ids:
        return False
    if is_tapped or cant_attack_effect or has_attack_cost:
        return False
    if has_summoning_sickness and not has_haste:
        return False
    return True


# ---------------------------------------------------------------------------
# Unexpectedly Absent ({X}{W}{W} Instant)
# ---------------------------------------------------------------------------


def is_legal_unexpectedly_absent_target(
    permanent: Mapping[str, Any] | None,
    *,
    caster_seat: str | None = None,
) -> tuple[bool, str | None]:
    """Check whether ``permanent`` is a legal target nonland permanent."""
    if permanent is None:
        return False, "missing_target"
    if permanent.get("is_land", False):
        return False, "target_is_land"
    if permanent.get("shroud", False):
        return False, "target_has_shroud"
    if (
        caster_seat is not None
        and permanent.get("hexproof", False)
        and permanent.get("controller") != caster_seat
    ):
        return False, "target_has_hexproof"
    return True, None


def resolve_unexpectedly_absent(
    permanent: Mapping[str, Any],
    libraries: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    x_value: int,
    caster_seat: str | None = None,
) -> tuple[dict[str, tuple[dict[str, Any], ...]], int, str]:
    """Tuck target nonland permanent beneath the top X cards of its owner's library.

    Per rulings (2016-06-08):
    - X = 0 puts the permanent on top (index 0).
    - If fewer than X cards are in the owner's library, puts it on the bottom.
    """
    if isinstance(x_value, bool) or not isinstance(x_value, int) or x_value < 0:
        raise ValueError("x_value must be a non-negative integer")
    ok, reason = is_legal_unexpectedly_absent_target(permanent, caster_seat=caster_seat)
    new_libraries = {
        seat: tuple(dict(card) for card in cards)
        for seat, cards in libraries.items()
    }
    if not ok:
        return new_libraries, -1, f"fizzled:{reason}"
    owner = str(permanent["owner"])
    owner_lib = list(new_libraries.get(owner, ()))
    insert_idx = min(x_value, len(owner_lib))
    owner_lib.insert(insert_idx, dict(permanent))
    new_libraries[owner] = tuple(owner_lib)
    return new_libraries, insert_idx, "tucked"


# ---------------------------------------------------------------------------
# Aetherspouts ({3}{U}{U} Instant)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AetherspoutsEntry:
    """Single attacking creature placement made during Aetherspouts resolution."""

    card_id: str
    owner: str
    destination: str  # "top" or "bottom"
    order_index: int


@dataclass(frozen=True, slots=True)
class AetherspoutsResolution:
    """Immutable result of resolving Aetherspouts."""

    source_ref: str
    entries: tuple[AetherspoutsEntry, ...]


def resolve_aetherspouts(
    source_ref: str,
    seats: Sequence[str],
    active_seat: str,
    attacking_creatures: Sequence[Mapping[str, Any]],
    libraries: Mapping[str, Sequence[Mapping[str, Any]]],
    chooser: Callable[[str, tuple[Mapping[str, Any], ...]], Sequence[tuple[str, str]]],
) -> tuple[dict[str, tuple[dict[str, Any], ...]], AetherspoutsResolution]:
    """Resolve Aetherspouts in APNAP order with owner-chosen top/bottom ordering.

    ``chooser(owner, owned_attackers)`` returns a sequence of
    ``(card_id, destination)`` pairs where ``destination`` is ``"top"`` or
    ``"bottom"``, in the owner's chosen relative order (for ``"top"``, first
    pair becomes the new top card index 0; for ``"bottom"``, last pair becomes
    the new bottom card).
    """
    order = apnap_order(seats, active_seat)
    by_owner: dict[str, list[dict[str, Any]]] = {seat: [] for seat in seats}
    for creature in attacking_creatures:
        if not creature.get("attacking", True):
            continue
        owner = str(creature["owner"])
        if owner not in by_owner:
            raise ValueError(f"Unknown creature owner {owner!r}")
        by_owner[owner].append(dict(creature))

    new_libraries: dict[str, list[dict[str, Any]]] = {
        seat: [dict(c) for c in libraries.get(seat, ())]
        for seat in seats
    }
    entries: list[AetherspoutsEntry] = []

    for seat in order:
        owned = tuple(by_owner[seat])
        if not owned:
            continue
        owned_map = {str(c["id"]): c for c in owned}
        choices = list(chooser(seat, owned))
        chosen_ids = [cid for cid, _ in choices]
        if set(chosen_ids) != set(owned_map) or len(chosen_ids) != len(owned_map):
            raise ValueError(f"Owner {seat!r} must choose destination for every attacking creature they own")

        top_cards: list[dict[str, Any]] = []
        bottom_cards: list[dict[str, Any]] = []
        for cid, dest in choices:
            norm = dest.strip().casefold()
            if norm not in ("top", "bottom"):
                raise ValueError(f"Invalid Aetherspouts destination {dest!r} for {cid!r}")
            card = owned_map[cid]
            if norm == "top":
                entries.append(AetherspoutsEntry(card_id=cid, owner=seat, destination="top", order_index=len(top_cards)))
                top_cards.append(card)
            else:
                entries.append(
                    AetherspoutsEntry(card_id=cid, owner=seat, destination="bottom", order_index=len(bottom_cards))
                )
                bottom_cards.append(card)

        new_libraries[seat] = top_cards + new_libraries[seat] + bottom_cards

    frozen_libs = {seat: tuple(cards) for seat, cards in new_libraries.items()}
    return frozen_libs, AetherspoutsResolution(source_ref=source_ref, entries=tuple(entries))


def aetherspouts_public_view(resolution: AetherspoutsResolution, viewer_seat: str) -> dict[str, Any]:
    """Return a privacy-safe view of Aetherspouts resolution for ``viewer_seat``.

    Per ruling (2014-07-18): a library's owner does not reveal the relative
    order in which multiple cards go on top or bottom of their library.
    """
    visible_entries: list[dict[str, Any]] = []
    for entry in resolution.entries:
        item: dict[str, Any] = {
            "card_id": entry.card_id,
            "owner": entry.owner,
            "destination": entry.destination,
        }
        if entry.owner == viewer_seat:
            item["order_index"] = entry.order_index
        visible_entries.append(item)
    return {
        "source_ref": resolution.source_ref,
        "entries": visible_entries,
    }


# ---------------------------------------------------------------------------
# Animist's Awakening ({X}{G} Sorcery — Spell mastery)
# ---------------------------------------------------------------------------


def is_spell_mastery_active(
    graveyard_cards: Iterable[Mapping[str, Any]],
    *,
    stack_card_id: str | None = None,
) -> bool:
    """Return True if 2+ instant and/or sorcery cards are in graveyard on resolution."""
    count = 0
    for card in graveyard_cards:
        if stack_card_id is not None and card.get("id") == stack_card_id:
            continue
        types = {str(t).strip().casefold() for t in card.get("types", ())}
        if "instant" in types or "sorcery" in types:
            count += 1
            if count >= 2:
                return True
    return False


@dataclass(frozen=True, slots=True)
class AnimistsAwakeningResult:
    """Immutable result of resolving Animist's Awakening."""

    source_ref: str
    revealed_cards: tuple[dict[str, Any], ...]
    lands_entered: tuple[dict[str, Any], ...]
    bottomed_cards: tuple[dict[str, Any], ...]
    remaining_library: tuple[dict[str, Any], ...]
    spell_mastery: bool
    is_shuffle_event: bool = False


def resolve_animists_awakening(
    source_ref: str,
    library: Sequence[Mapping[str, Any]],
    graveyard_cards: Iterable[Mapping[str, Any]],
    *,
    x_value: int,
    stack_card_id: str | None = None,
    rng: random.Random | None = None,
) -> AnimistsAwakeningResult:
    """Reveal top X cards; lands enter tapped (untapped if spell mastery); rest random bottom.

    Per rulings (2015-06-22):
    - Only the lands put onto the battlefield by this spell are untapped.
    - Putting the rest on the bottom in a random order is NOT a shuffle event.
    - Spell itself on the stack does not count toward spell mastery.
    """
    if isinstance(x_value, bool) or not isinstance(x_value, int) or x_value < 0:
        raise ValueError("x_value must be a non-negative integer")
    mastery = is_spell_mastery_active(graveyard_cards, stack_card_id=stack_card_id)
    lib_list = [dict(c) for c in library]
    take = min(x_value, len(lib_list))
    revealed = lib_list[:take]
    untouched = lib_list[take:]

    lands: list[dict[str, Any]] = []
    rest: list[dict[str, Any]] = []
    for card in revealed:
        types = {str(t).strip().casefold() for t in card.get("types", ())}
        if "land" in types:
            entered = dict(card)
            entered["tapped"] = not mastery
            lands.append(entered)
        else:
            rest.append(dict(card))

    shuffler = rng if rng is not None else random.Random(0)
    shuffler.shuffle(rest)

    return AnimistsAwakeningResult(
        source_ref=source_ref,
        revealed_cards=tuple(revealed),
        lands_entered=tuple(lands),
        bottomed_cards=tuple(rest),
        remaining_library=tuple(untouched + rest),
        spell_mastery=mastery,
        is_shuffle_event=False,
    )


# ---------------------------------------------------------------------------
# Apex of Power ({7}{R}{R}{R} Sorcery)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ApexExileWindow:
    """Impulse-cast window and mana result created by Apex of Power."""

    source_ref: str
    controller_seat: str
    exiled_cards: tuple[dict[str, Any], ...]
    castable_card_ids: frozenset[str]
    expires_at: str = "end_of_turn"
    mana_added: int = 0
    mana_color: str | None = None


def resolve_apex_of_power(
    source_ref: str,
    controller_seat: str,
    library: Sequence[Mapping[str, Any]],
    *,
    cast_from_hand: bool,
    chosen_color: str | None = None,
) -> tuple[tuple[dict[str, Any], ...], ApexExileWindow]:
    """Exile top 7 cards castable until EOT; add 10 mana of one color only if cast from hand."""
    if cast_from_hand:
        if chosen_color is None or chosen_color.upper() not in VALID_MANA_COLORS:
            raise ValueError(f"chosen_color must be one of {VALID_MANA_COLORS} when cast from hand")
        mana_color: str | None = chosen_color.upper()
        mana_added = 10
    else:
        mana_color = None
        mana_added = 0

    lib_list = [dict(c) for c in library]
    exiled = tuple(lib_list[:7])
    remaining = tuple(lib_list[7:])
    castable_ids = frozenset(str(c["id"]) for c in exiled)
    window = ApexExileWindow(
        source_ref=source_ref,
        controller_seat=controller_seat,
        exiled_cards=exiled,
        castable_card_ids=castable_ids,
        mana_added=mana_added,
        mana_color=mana_color,
    )
    return remaining, window


def cast_from_apex_window(
    window: ApexExileWindow,
    card_id: str,
    *,
    is_land: bool = False,
    timing_ok: bool = True,
) -> tuple[ApexExileWindow, bool, str | None]:
    """Attempt to cast a card from an Apex of Power exile window."""
    if card_id not in window.castable_card_ids:
        return window, False, "not_in_exile_window"
    if is_land:
        return window, False, "cannot_cast_land"
    if not timing_ok:
        return window, False, "illegal_timing"
    updated = ApexExileWindow(
        source_ref=window.source_ref,
        controller_seat=window.controller_seat,
        exiled_cards=window.exiled_cards,
        castable_card_ids=window.castable_card_ids - {card_id},
        expires_at=window.expires_at,
        mana_added=window.mana_added,
        mana_color=window.mana_color,
    )
    return updated, True, None


# ---------------------------------------------------------------------------
# Avacyn's Judgment ({1}{R} Sorcery — Madness {X}{R})
# ---------------------------------------------------------------------------


def validate_damage_division(
    targets: Sequence[str],
    division: Mapping[str, int],
    total_damage: int,
) -> tuple[bool, str | None]:
    """Validate divided damage announcement (each target gets >= 1, sum == total)."""
    if total_damage < 0:
        return False, "negative_total_damage"
    if total_damage == 0:
        if targets or division:
            return False, "cannot_target_with_zero_damage"
        return True, None
    if not targets:
        return False, "no_targets"
    if set(targets) != set(division.keys()):
        return False, "division_target_mismatch"
    if len(set(targets)) != len(targets):
        return False, "duplicate_target"
    total = 0
    for tid in targets:
        amount = division[tid]
        if isinstance(amount, bool) or not isinstance(amount, int) or amount < 1:
            return False, "target_must_receive_at_least_one"
        total += amount
    if total != total_damage:
        return False, "division_sum_mismatch"
    return True, None


def resolve_avacyns_judgment(
    source_ref: str,
    targets: Sequence[str],
    division: Mapping[str, int],
    *,
    madness_paid: bool = False,
    x_value: int | None = None,
    legal_target_ids: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Resolve Avacyn's Judgment keeping original damage division on partial fizzle."""
    if madness_paid:
        if x_value is None or isinstance(x_value, bool) or not isinstance(x_value, int) or x_value < 0:
            raise ValueError("x_value must be a non-negative integer when madness_paid is True")
        total_damage = x_value
    else:
        total_damage = 2

    ok, reason = validate_damage_division(targets, division, total_damage)
    if not ok:
        raise ValueError(f"Invalid Avacyn's Judgment division: {reason}")

    legal_set = set(targets) if legal_target_ids is None else set(legal_target_ids)
    remaining_targets = [tid for tid in targets if tid in legal_set]
    if targets and not remaining_targets:
        return {
            "source_ref": source_ref,
            "status": "fizzled",
            "total_damage": total_damage,
            "damage_dealt": {},
        }
    return {
        "source_ref": source_ref,
        "status": "resolved",
        "total_damage": total_damage,
        "damage_dealt": {tid: division[tid] for tid in remaining_targets},
    }


def madness_discard_to_exile(card_id: str, owner_seat: str, *, cast_via_madness: bool) -> dict[str, Any]:
    """Model CR 702.35a madness discard replacement (exile -> cast ignoring timing or graveyard)."""
    return {
        "card_id": card_id,
        "owner": owner_seat,
        "counts_as_discarded": True,
        "initial_zone": "exile",
        "ignores_card_type_timing": cast_via_madness,
        "destination": "stack" if cast_via_madness else "graveyard",
    }


# ---------------------------------------------------------------------------
# Bathe in Light ({1}{W} Instant — Radiance)
# ---------------------------------------------------------------------------


def shares_color(colors_a: Iterable[str], colors_b: Iterable[str]) -> bool:
    """Return True if two permanents share at least one color.

    Colorless permanents share a color with nothing, not even each other.
    """
    norm_a = {c.upper() for c in colors_a if c.upper() in VALID_MANA_COLORS}
    norm_b = {c.upper() for c in colors_b if c.upper() in VALID_MANA_COLORS}
    if not norm_a or not norm_b:
        return False
    return bool(norm_a & norm_b)


def resolve_bathe_in_light(
    source_ref: str,
    target_id: str,
    creatures: Mapping[str, Mapping[str, Any]],
    chosen_color: str,
    *,
    legal_target_ids: Iterable[str] | None = None,
) -> tuple[dict[str, dict[str, Any]], str, tuple[str, ...]]:
    """Resolve Bathe in Light granting protection from ``chosen_color`` until EOT."""
    color = chosen_color.upper()
    if color not in VALID_MANA_COLORS:
        raise ValueError(f"chosen_color must be one of {VALID_MANA_COLORS}")
    updated = {cid: dict(data) for cid, data in creatures.items()}
    if target_id not in updated:
        return updated, "fizzled_target_missing", ()
    if legal_target_ids is not None and target_id not in set(legal_target_ids):
        return updated, "fizzled_target_illegal", ()

    target_colors = updated[target_id].get("colors", ())
    affected: list[str] = []
    grant = f"protection_from_{color}"
    for cid, data in updated.items():
        if cid == target_id or shares_color(target_colors, data.get("colors", ())):
            existing = list(data.get("granted_abilities_eot", ()))
            if grant not in existing:
                existing.append(grant)
            data["granted_abilities_eot"] = existing
            affected.append(cid)
    return updated, "resolved", tuple(affected)


# ---------------------------------------------------------------------------
# Benevolent Offering ({3}{W} Instant)
# ---------------------------------------------------------------------------

BENEVOLENT_OFFERING_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Spirit",
    "characteristics": {
        "type_line": "Token Creature — Spirit",
        "power": "1",
        "toughness": "1",
        "colors": ["W"],
        "keywords": ["Flying"],
    },
}


def resolve_benevolent_offering(
    source_ref: str,
    caster_seat: str,
    seats: Sequence[str],
    battlefield_creature_counts: Mapping[str, int],
    *,
    token_opponent: str,
    life_opponent: str,
) -> dict[str, Any]:
    """Resolve Benevolent Offering's two non-target opponent choices in order.

    Per rulings (2014-11-07):
    - Both choices are made on resolution and may be the same or different opponents.
    - Neither opponent is targeted.
    - SBAs do not run between creating the Spirit tokens and counting creatures
      for life gain, so the newly created 3 tokens are included in the counts.
    """
    if caster_seat not in seats:
        raise ValueError(f"Unknown caster_seat {caster_seat!r}")
    for label, opp in (("token_opponent", token_opponent), ("life_opponent", life_opponent)):
        if opp not in seats:
            raise ValueError(f"Unknown {label} {opp!r}")
        if opp == caster_seat:
            raise ValueError(f"{label} must be an opponent, not {caster_seat!r}")

    counts = {seat: int(battlefield_creature_counts.get(seat, 0)) for seat in seats}
    counts[caster_seat] += 3
    counts[token_opponent] += 3

    caster_life_gain = 2 * counts[caster_seat]
    opp_life_gain = 2 * counts[life_opponent]

    return {
        "source_ref": source_ref,
        "targeted_players": (),
        "token_opponent": token_opponent,
        "life_opponent": life_opponent,
        "tokens_created": {
            caster_seat: 3,
            token_opponent: 3,
        },
        "token_definition": dict(BENEVOLENT_OFFERING_TOKEN_DEFINITION),
        "creature_counts_at_life_gain": counts,
        "life_gained": {
            caster_seat: caster_life_gain,
            life_opponent: opp_life_gain,
        },
    }

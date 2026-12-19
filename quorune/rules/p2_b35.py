"""Shared-mechanic helpers for the ``p2-b35`` precon/commander batch family.

Cards covered:
- Incite Rebellion ({4}{R}{R} Sorcery): simultaneous damage to each player and
  each creature they control equal to the number of creatures they control;
  if all players drop to 0 or less life, the game is a draw (CR 104.4a).
- Infernal Offering ({4}{B} Sorcery): two independent non-targeting opponent
  choices made on resolution — mandatory sacrifice + conditional draw 2, then
  sequential non-targeting graveyard creature return (caster first, then chosen
  opponent).
- Intellectual Offering ({4}{U} Instant): two independent non-targeting
  opponent choices made on resolution — both draw 3, then untap all nonland
  permanents controlled by caster and chosen opponent.
- Intet, the Dreamer ({3}{G}{U}{R} Legendary Creature — Dragon 6/6, Flying):
  combat-damage-to-player trigger paying {2}{U} to exile top card face down,
  controller-only look permission persisting after Intet leaves, free play
  permission tied strictly to that Intet battlefield instance (CR 400.7) and
  revoked once cast/played out of exile.
- Ixidron ({3}{U}{U} Creature — Illusion */*): as-enters replacement turning
  all other already-present nontoken creatures face down (2/2 colorless
  featureless, copiable values, no ETB trigger from them for Ixidron's entry),
  leaving simultaneously entering creatures face up; P/T equals number of
  face-down creatures on the battlefield; controller-only peek with stable
  differentiation label (CR 708.6).
- Kaalia of the Vast ({1}{R}{W}{B} Legendary Creature — Human Cleric 2/2,
  Flying): attack-opponent trigger (does not trigger for planeswalker/battle)
  capturing the original defended player; optionally puts an Angel/Demon/Dragon
  creature card from hand onto battlefield tapped and attacking that opponent
  even if restricted by defender/cant_attack, or tapped non-attacking if that
  opponent left the game; never triggers "whenever a creature attacks".
- Keen Duelist ({1}{B} Creature — Human Wizard 2/2): upkeep trigger targeting
  an opponent; each player reveals top card of library (empty library -> 0 MV),
  simultaneously loses life equal to the other player's revealed mana value,
  and puts their own revealed card into hand.

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import re
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "p2-b35"
SCHEMA_VERSION = 1

FAMILY_CARDS = (
    "Incite Rebellion",
    "Infernal Offering",
    "Intellectual Offering",
    "Intet, the Dreamer",
    "Ixidron",
    "Kaalia of the Vast",
    "Keen Duelist",
)

KAALIA_ELIGIBLE_SUBTYPES = frozenset({"Angel", "Demon", "Dragon"})
INTET_PAY_COST = "{2}{U}"

P2_B35_SPEC_TABLE: dict[str, dict[str, Any]] = {
    "Incite Rebellion": {
        "family": FAMILY_ID,
        "mana_cost": "{4}{R}{R}",
        "type_line": "Sorcery",
        "oracle_id": "26bbc473-cf99-4a82-b432-604757a832c4",
        "official_rules": ("104.4a", "120.3", "120.8", "608.2h", "704.5g"),
    },
    "Infernal Offering": {
        "family": FAMILY_ID,
        "mana_cost": "{4}{B}",
        "type_line": "Sorcery",
        "oracle_id": "348201c4-79de-4278-9896-d8b1567cc5cc",
        "official_rules": ("115.1", "608.2c", "608.2d", "701.17a"),
    },
    "Intellectual Offering": {
        "family": FAMILY_ID,
        "mana_cost": "{4}{U}",
        "type_line": "Instant",
        "oracle_id": "73ec7a0b-274a-4a10-a173-ff1625d62fce",
        "official_rules": ("115.1", "608.2c", "608.2d", "701.21b"),
    },
    "Intet, the Dreamer": {
        "family": FAMILY_ID,
        "mana_cost": "{3}{G}{U}{R}",
        "type_line": "Legendary Creature — Dragon",
        "power": "6",
        "toughness": "6",
        "oracle_id": "9518ffbc-bb3d-4f48-a900-f5bad8302a87",
        "official_rules": ("118.9", "400.7", "406.3", "510.2", "603.2"),
    },
    "Ixidron": {
        "family": FAMILY_ID,
        "mana_cost": "{3}{U}{U}",
        "type_line": "Creature — Illusion",
        "power": "*",
        "toughness": "*",
        "oracle_id": "a86587ea-14ec-45db-8bac-10b6b9eaeb25",
        "official_rules": ("614.1c", "614.12", "708.2", "708.6", "708.9"),
    },
    "Kaalia of the Vast": {
        "family": FAMILY_ID,
        "mana_cost": "{1}{R}{W}{B}",
        "type_line": "Legendary Creature — Human Cleric",
        "power": "2",
        "toughness": "2",
        "oracle_id": "cb8d80c9-ed58-4f2d-aa8c-c383370c7f1a",
        "official_rules": ("508.3a", "508.4", "508.4c", "603.2"),
    },
    "Keen Duelist": {
        "family": FAMILY_ID,
        "mana_cost": "{1}{B}",
        "type_line": "Creature — Human Wizard",
        "power": "2",
        "toughness": "2",
        "oracle_id": "b8602f19-6fc2-43c4-b0c4-2cd11d5dbda2",
        "official_rules": ("115.1", "202.3", "503.1", "608.2b", "701.16a"),
    },
}

_TYPE_TOKEN_RE = re.compile(r"[A-Za-z]+")


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def apnap_order(seats: Sequence[str], active_seat: str) -> tuple[str, ...]:
    """Return player seats in APNAP order starting with ``active_seat``."""
    if not seats:
        raise ValueError("seats must be non-empty")
    if active_seat not in seats:
        raise ValueError(f"active_seat {active_seat!r} is not in seats")
    idx = seats.index(active_seat)
    return tuple(seats[idx:]) + tuple(seats[:idx])


def _require_nonempty_str(value: Any, field: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _type_words(card_or_perm: Mapping[str, Any]) -> set[str]:
    """Extract normalized type/subtype words from ``type_line`` / ``types`` / ``subtypes``."""
    words: set[str] = set()
    type_line = card_or_perm.get("type_line")
    if isinstance(type_line, str):
        for tok in _TYPE_TOKEN_RE.findall(type_line):
            words.add(tok)
    for key in ("types", "subtypes", "card_types"):
        raw = card_or_perm.get(key)
        if isinstance(raw, (list, tuple, set, frozenset)):
            for item in raw:
                if isinstance(item, str) and item:
                    words.add(item)
    return words


def _is_creature(obj: Mapping[str, Any], *, default: bool = False) -> bool:
    if "is_creature" in obj:
        return bool(obj["is_creature"])
    words = _type_words(obj)
    if not words:
        return default
    return any(w.casefold() == "creature" for w in words)


def _is_land(obj: Mapping[str, Any]) -> bool:
    if "is_land" in obj:
        return bool(obj["is_land"])
    return any(w.casefold() == "land" for w in _type_words(obj))


def _validate_opponent(
    caster_seat: str,
    opponent: str,
    active_seats: Sequence[str],
    label: str,
) -> None:
    _require_nonempty_str(caster_seat, "caster_seat")
    _require_nonempty_str(opponent, label)
    if caster_seat not in active_seats:
        raise ValueError(f"Unknown caster_seat {caster_seat!r}")
    if opponent not in active_seats:
        raise ValueError(f"Unknown {label} {opponent!r}")
    if opponent == caster_seat:
        raise ValueError(f"{label} must be an opponent, not {caster_seat!r}")


# ---------------------------------------------------------------------------
# Incite Rebellion ({4}{R}{R} Sorcery)
# ---------------------------------------------------------------------------


def resolve_incite_rebellion(
    source_ref: str,
    seats: Sequence[str],
    life_totals: Mapping[str, int],
    battlefield_creatures: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Incite Rebellion with simultaneous damage across all players.

    For each player, Incite Rebellion deals damage to that player and each
    creature that player controls equal to the number of creatures they
    control. Per WotC ruling (2014-11-07), all damage is dealt simultaneously;
    if all players end at 0 or less life, the game is a draw (CR 104.4a).
    Zero damage is not dealt (CR 120.8).
    """
    _require_nonempty_str(source_ref, "source_ref")
    if not seats:
        raise ValueError("seats must be non-empty")

    creatures_by_player: dict[str, list[Mapping[str, Any]]] = {s: [] for s in seats}
    for creature in battlefield_creatures:
        if not _is_creature(creature, default=True):
            continue
        controller = creature.get("controller")
        if controller in creatures_by_player:
            creatures_by_player[controller].append(creature)

    creature_counts: dict[str, int] = {
        seat: len(creatures_by_player[seat]) for seat in seats
    }
    damage_events: list[dict[str, Any]] = []
    updated_life: dict[str, int] = {}
    lethal_creature_ids: list[str] = []

    for seat in seats:
        if seat not in life_totals:
            raise ValueError(f"Missing life total for seat {seat!r}")
        dmg = creature_counts[seat]
        if dmg > 0:
            damage_events.append(
                {
                    "source_ref": source_ref,
                    "target_kind": "player",
                    "target_id": seat,
                    "amount": dmg,
                    "simultaneous": True,
                }
            )
            for creature in creatures_by_player[seat]:
                cid = _require_nonempty_str(creature.get("id"), "creature.id")
                damage_events.append(
                    {
                        "source_ref": source_ref,
                        "target_kind": "creature",
                        "target_id": cid,
                        "controller": seat,
                        "amount": dmg,
                        "simultaneous": True,
                    }
                )
                prior_dmg = int(creature.get("damage_marked", 0))
                toughness = int(creature.get("toughness", 0))
                indestructible = bool(creature.get("indestructible", False))
                if not indestructible and (prior_dmg + dmg) >= toughness:
                    lethal_creature_ids.append(cid)
        updated_life[seat] = int(life_totals[seat]) - dmg

    eliminated = [seat for seat in seats if updated_life[seat] <= 0]
    surviving = [seat for seat in seats if updated_life[seat] > 0]
    if not surviving:
        outcome = "draw"
    elif len(surviving) == 1 and len(seats) > 1:
        outcome = "winner"
    else:
        outcome = "ongoing"

    return {
        "card": "Incite Rebellion",
        "source_ref": source_ref,
        "simultaneous": True,
        "creature_counts": creature_counts,
        "damage_events": damage_events,
        "updated_life_totals": updated_life,
        "lethal_creature_ids": lethal_creature_ids,
        "eliminated_players": eliminated,
        "surviving_players": surviving,
        "outcome": outcome,
    }


# ---------------------------------------------------------------------------
# Infernal Offering ({4}{B} Sorcery)
# ---------------------------------------------------------------------------


def resolve_infernal_offering(
    source_ref: str,
    caster_seat: str,
    active_seats: Sequence[str],
    *,
    sacrifice_opponent: str,
    return_opponent: str,
    battlefield_creatures: Sequence[Mapping[str, Any]],
    graveyards: Mapping[str, Sequence[Mapping[str, Any]]],
    sacrifice_choices: Mapping[str, str | None],
    caster_return_choice: str | None = None,
    opponent_return_choice: str | None = None,
) -> dict[str, Any]:
    """Resolve Infernal Offering with two independent non-targeting opponent choices.

    Per WotC rulings (2014-11-07):
    - Both opponents are chosen as the spell resolves (neither is a target).
    - The same opponent or different opponents may be chosen.
    - Sacrifice is mandatory if a player controls at least one creature; only
      players who sacrificed a creature this way draw two cards.
    - Caster chooses a creature card from their graveyard to return first,
      then ``return_opponent`` chooses a creature card from their graveyard.
      Neither card is a target.
    """
    _require_nonempty_str(source_ref, "source_ref")
    _validate_opponent(caster_seat, sacrifice_opponent, active_seats, "sacrifice_opponent")
    _validate_opponent(caster_seat, return_opponent, active_seats, "return_opponent")

    # Part 1: Mandatory sacrifice, then draw 2 for each player who sacrificed.
    sacrifices: list[dict[str, Any]] = []
    draws: dict[str, int] = {caster_seat: 0}
    draws.setdefault(sacrifice_opponent, 0)

    for seat in (caster_seat, sacrifice_opponent):
        eligible_ids = [
            _require_nonempty_str(c.get("id"), "creature.id")
            for c in battlefield_creatures
            if _is_creature(c, default=True) and c.get("controller") == seat
        ]
        if not eligible_ids:
            sacrifices.append({"seat": seat, "sacrificed_id": None, "drew": 0})
            draws[seat] = 0
            continue
        chosen = sacrifice_choices.get(seat)
        if chosen is None or chosen not in eligible_ids:
            raise ValueError(
                f"Infernal Offering requires {seat!r} to sacrifice one of their creatures: {eligible_ids}"
            )
        sacrifices.append({"seat": seat, "sacrificed_id": chosen, "drew": 2})
        draws[seat] = 2

    # Part 2: Sequential non-targeting graveyard returns (caster first, then return_opponent).
    returns: list[dict[str, Any]] = []
    for order_idx, (seat, chosen_card_id) in enumerate(
        ((caster_seat, caster_return_choice), (return_opponent, opponent_return_choice)),
        start=1,
    ):
        gy = graveyards.get(seat, ())
        eligible_gy = {
            _require_nonempty_str(c.get("id"), "graveyard_card.id"): c
            for c in gy
            if _is_creature(c)
        }
        if not eligible_gy:
            if chosen_card_id is not None:
                raise ValueError(f"{seat!r} has no creature cards in graveyard to return")
            returns.append(
                {
                    "order": order_idx,
                    "seat": seat,
                    "returned_card_id": None,
                    "is_targeted": False,
                }
            )
            continue
        if chosen_card_id is None:
            returns.append(
                {
                    "order": order_idx,
                    "seat": seat,
                    "returned_card_id": None,
                    "is_targeted": False,
                }
            )
            continue
        if chosen_card_id not in eligible_gy:
            raise ValueError(
                f"Card {chosen_card_id!r} is not an eligible creature card in {seat!r}'s graveyard"
            )
        returns.append(
            {
                "order": order_idx,
                "seat": seat,
                "returned_card_id": chosen_card_id,
                "is_targeted": False,
            }
        )

    return {
        "card": "Infernal Offering",
        "source_ref": source_ref,
        "caster": caster_seat,
        "sacrifice_opponent": sacrifice_opponent,
        "return_opponent": return_opponent,
        "same_opponent": sacrifice_opponent == return_opponent,
        "targets": [],
        "sacrifices": sacrifices,
        "draws": draws,
        "returns": returns,
    }


# ---------------------------------------------------------------------------
# Intellectual Offering ({4}{U} Instant)
# ---------------------------------------------------------------------------


def resolve_intellectual_offering(
    source_ref: str,
    caster_seat: str,
    active_seats: Sequence[str],
    *,
    draw_opponent: str,
    untap_opponent: str,
    battlefield_permanents: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Intellectual Offering with two independent non-targeting opponent choices.

    Per WotC rulings (2014-11-07):
    - Opponents are chosen as the spell resolves (none are targets).
    - Same opponent or different opponents may be chosen.
    - Both caster and ``draw_opponent`` draw 3 cards.
    - Untaps all nonland permanents controlled by caster and ``untap_opponent``.
    """
    _require_nonempty_str(source_ref, "source_ref")
    _validate_opponent(caster_seat, draw_opponent, active_seats, "draw_opponent")
    _validate_opponent(caster_seat, untap_opponent, active_seats, "untap_opponent")

    draws = {caster_seat: 3, draw_opponent: 3}
    untap_seats = {caster_seat, untap_opponent}

    eligible_nonland_ids: list[str] = []
    untapped_ids: list[str] = []
    skipped_land_ids: list[str] = []
    for perm in battlefield_permanents:
        pid = _require_nonempty_str(perm.get("id"), "permanent.id")
        if perm.get("controller") not in untap_seats:
            continue
        if _is_land(perm):
            skipped_land_ids.append(pid)
            continue
        eligible_nonland_ids.append(pid)
        if bool(perm.get("tapped", False)):
            untapped_ids.append(pid)

    return {
        "card": "Intellectual Offering",
        "source_ref": source_ref,
        "caster": caster_seat,
        "draw_opponent": draw_opponent,
        "untap_opponent": untap_opponent,
        "same_opponent": draw_opponent == untap_opponent,
        "targets": [],
        "draws": draws,
        "eligible_nonland_ids": eligible_nonland_ids,
        "untapped_ids": untapped_ids,
        "skipped_land_ids": skipped_land_ids,
    }


# ---------------------------------------------------------------------------
# Intet, the Dreamer ({3}{G}{U}{R} Legendary Creature — Dragon 6/6)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class IntetExileLink:
    """State for a card exiled face down by Intet, the Dreamer."""

    card_id: str
    card_name: str
    owner: str
    controller: str
    intet_source_ref: str
    intet_instance_id: str
    zone: str = "exile"
    face_down: bool = True
    is_land: bool = False
    intet_on_battlefield: bool = True
    permission_active: bool = True
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError("IntetExileLink requires schema_version=1")
        _require_nonempty_str(self.card_id, "card_id")
        _require_nonempty_str(self.card_name, "card_name")
        _require_nonempty_str(self.owner, "owner")
        _require_nonempty_str(self.controller, "controller")
        _require_nonempty_str(self.intet_source_ref, "intet_source_ref")
        _require_nonempty_str(self.intet_instance_id, "intet_instance_id")
        if self.zone not in {"exile", "stack", "battlefield", "other"}:
            raise ValueError(f"Invalid IntetExileLink zone {self.zone!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "card_id": self.card_id,
            "card_name": self.card_name,
            "owner": self.owner,
            "controller": self.controller,
            "intet_source_ref": self.intet_source_ref,
            "intet_instance_id": self.intet_instance_id,
            "zone": self.zone,
            "face_down": self.face_down,
            "is_land": self.is_land,
            "intet_on_battlefield": self.intet_on_battlefield,
            "permission_active": self.permission_active,
        }

    @classmethod
    def from_dict(cls, value: Any) -> IntetExileLink:
        expected = {
            "schema_version",
            "card_id",
            "card_name",
            "owner",
            "controller",
            "intet_source_ref",
            "intet_instance_id",
            "zone",
            "face_down",
            "is_land",
            "intet_on_battlefield",
            "permission_active",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("IntetExileLink fields are closed")
        return cls(
            schema_version=int(value["schema_version"]),
            card_id=value["card_id"],
            card_name=value["card_name"],
            owner=value["owner"],
            controller=value["controller"],
            intet_source_ref=value["intet_source_ref"],
            intet_instance_id=value["intet_instance_id"],
            zone=value["zone"],
            face_down=bool(value["face_down"]),
            is_land=bool(value["is_land"]),
            intet_on_battlefield=bool(value["intet_on_battlefield"]),
            permission_active=bool(value["permission_active"]),
        )


def resolve_intet_trigger(
    intet_source_ref: str,
    intet_instance_id: str,
    controller: str,
    *,
    is_combat_damage: bool,
    damaged_target_kind: str,
    paid_mana: bool,
    library_top_card: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Resolve Intet, the Dreamer's combat-damage trigger.

    Triggers only on combat damage to a player. If ``paid_mana`` ({2}{U}) is
    True and the library has a top card, exiles it face down linked to
    ``intet_instance_id``.
    """
    _require_nonempty_str(intet_source_ref, "intet_source_ref")
    _require_nonempty_str(intet_instance_id, "intet_instance_id")
    _require_nonempty_str(controller, "controller")

    if not is_combat_damage or damaged_target_kind != "player":
        return {"triggered": False, "exiled": None, "reason": "not_combat_damage_to_player"}
    if not paid_mana:
        return {"triggered": True, "exiled": None, "reason": "cost_not_paid"}
    if library_top_card is None:
        return {"triggered": True, "exiled": None, "reason": "empty_library"}

    link = IntetExileLink(
        card_id=_require_nonempty_str(library_top_card.get("id"), "library_top_card.id"),
        card_name=_require_nonempty_str(library_top_card.get("name"), "library_top_card.name"),
        owner=str(library_top_card.get("owner") or controller),
        controller=controller,
        intet_source_ref=intet_source_ref,
        intet_instance_id=intet_instance_id,
        zone="exile",
        face_down=True,
        is_land=_is_land(library_top_card),
        intet_on_battlefield=True,
        permission_active=True,
    )
    return {"triggered": True, "exiled": link, "reason": "exiled_face_down"}


def project_intet_exiled_card(link: IntetExileLink, viewer_seat: str) -> dict[str, Any]:
    """Privacy-safe projection of an Intet face-down exiled card.

    Per WotC ruling (2007-02-01), the controller may look at the card for as
    long as it remains exiled — even after Intet leaves the battlefield.
    Other players cannot see its identity.
    """
    can_look = link.zone == "exile" and viewer_seat == link.controller
    return {
        "card_id": link.card_id,
        "owner": link.owner,
        "controller": link.controller,
        "zone": link.zone,
        "face_down": link.face_down,
        "can_look": can_look,
        "card_name": link.card_name if can_look else None,
    }


def mark_intet_left_battlefield(link: IntetExileLink) -> IntetExileLink:
    """Revoke Intet play permission when that Intet leaves the battlefield.

    Controller retains look permission while the card remains in exile.
    """
    return IntetExileLink(
        card_id=link.card_id,
        card_name=link.card_name,
        owner=link.owner,
        controller=link.controller,
        intet_source_ref=link.intet_source_ref,
        intet_instance_id=link.intet_instance_id,
        zone=link.zone,
        face_down=link.face_down,
        is_land=link.is_land,
        intet_on_battlefield=False,
        permission_active=False,
        schema_version=link.schema_version,
    )


def can_play_intet_exiled_card(
    link: IntetExileLink,
    *,
    intet_on_battlefield: bool,
    current_intet_instance_id: str | None,
) -> bool:
    """Return whether ``link`` may currently be played without paying its mana cost."""
    return (
        link.zone == "exile"
        and link.permission_active
        and link.intet_on_battlefield
        and intet_on_battlefield
        and current_intet_instance_id == link.intet_instance_id
    )


def play_intet_exiled_card(
    link: IntetExileLink,
    *,
    intet_on_battlefield: bool,
    current_intet_instance_id: str | None,
) -> dict[str, Any]:
    """Play a card exiled by Intet without paying its mana cost (if permitted).

    Once played, the card leaves exile (to ``battlefield`` for a land, or
    ``stack`` for a spell) and cannot be played again via Intet.
    """
    if not can_play_intet_exiled_card(
        link,
        intet_on_battlefield=intet_on_battlefield,
        current_intet_instance_id=current_intet_instance_id,
    ):
        raise ValueError("Intet exiled card is not currently playable")
    destination = "battlefield" if link.is_land else "stack"
    updated = IntetExileLink(
        card_id=link.card_id,
        card_name=link.card_name,
        owner=link.owner,
        controller=link.controller,
        intet_source_ref=link.intet_source_ref,
        intet_instance_id=link.intet_instance_id,
        zone=destination,
        face_down=False,
        is_land=link.is_land,
        intet_on_battlefield=link.intet_on_battlefield,
        permission_active=False,
        schema_version=link.schema_version,
    )
    return {
        "card_id": link.card_id,
        "card_name": link.card_name,
        "destination": destination,
        "without_paying_mana_cost": not link.is_land,
        "updated_link": updated,
    }


# ---------------------------------------------------------------------------
# Ixidron ({3}{U}{U} Creature — Illusion */*)
# ---------------------------------------------------------------------------

IXIDRON_FACE_DOWN_CHARACTERISTICS: dict[str, Any] = {
    "name": "",
    "mana_cost": "",
    "types": ["Creature"],
    "subtypes": [],
    "colors": [],
    "power": 2,
    "toughness": 2,
    "abilities": [],
    "text": "",
    "expansion_symbol": None,
    "copiable": True,
}


def apply_ixidron_entry(
    ixidron_id: str,
    battlefield_permanents: Sequence[Mapping[str, Any]],
    *,
    entering_same_time_ids: Iterable[str] = (),
) -> dict[str, Any]:
    """Apply Ixidron's as-enters replacement effect.

    Per WotC rulings (2006-09-25, 2018-04-27):
    - Turns all other already-present nontoken creatures face down.
    - Creatures entering at the same time as Ixidron enter face up.
    - Already face-down creatures stay face down with no status change.
    - Turned face-down creatures are 2/2 colorless creatures with no name,
      no subtypes, no mana cost, and no text (copiable values).
    - Because they turn face down *as* Ixidron enters, their "whenever another
      creature enters" abilities do not trigger for Ixidron's entry.
    """
    _require_nonempty_str(ixidron_id, "ixidron_id")
    same_time = set(entering_same_time_ids)

    updated_permanents: list[dict[str, Any]] = []
    turned_face_down_ids: list[str] = []
    unchanged_face_down_ids: list[str] = []
    skipped_token_ids: list[str] = []
    skipped_same_time_ids: list[str] = []

    for perm in battlefield_permanents:
        pid = _require_nonempty_str(perm.get("id"), "permanent.id")
        copy = dict(perm)
        if pid == ixidron_id:
            updated_permanents.append(copy)
            continue
        if pid in same_time:
            skipped_same_time_ids.append(pid)
            updated_permanents.append(copy)
            continue
        if not _is_creature(copy):
            updated_permanents.append(copy)
            continue
        if bool(copy.get("is_token", False)):
            skipped_token_ids.append(pid)
            updated_permanents.append(copy)
            continue
        if bool(copy.get("face_down", False)):
            unchanged_face_down_ids.append(pid)
            updated_permanents.append(copy)
            continue
        copy["face_down"] = True
        copy["face_down_characteristics"] = dict(IXIDRON_FACE_DOWN_CHARACTERISTICS)
        copy["diff_label"] = copy.get("diff_label") or f"face-down:{pid}"
        turned_face_down_ids.append(pid)
        updated_permanents.append(copy)

    pt = ixidron_power_toughness(updated_permanents)
    return {
        "card": "Ixidron",
        "ixidron_id": ixidron_id,
        "turned_face_down_ids": turned_face_down_ids,
        "unchanged_face_down_ids": unchanged_face_down_ids,
        "skipped_token_ids": skipped_token_ids,
        "skipped_same_time_ids": skipped_same_time_ids,
        "etb_suppressed_for_turned_ids": list(turned_face_down_ids),
        "ixidron_power": pt[0],
        "ixidron_toughness": pt[1],
        "updated_permanents": updated_permanents,
    }


def ixidron_power_toughness(battlefield_permanents: Sequence[Mapping[str, Any]]) -> tuple[int, int]:
    """Compute Ixidron's (*/*) P/T as the number of face-down creatures on battlefield."""
    count = sum(
        1
        for perm in battlefield_permanents
        if bool(perm.get("face_down", False)) and _is_creature(perm)
    )
    return (count, count)


def project_ixidron_face_down_permanent(
    perm: Mapping[str, Any],
    viewer_seat: str,
) -> dict[str, Any]:
    """Privacy-safe view of a face-down permanent (CR 708.6 differentiation)."""
    pid = _require_nonempty_str(perm.get("id"), "permanent.id")
    controller = _require_nonempty_str(perm.get("controller"), "permanent.controller")
    is_face_down = bool(perm.get("face_down", False))
    if not is_face_down:
        return {
            "id": pid,
            "controller": controller,
            "face_down": False,
            "name": perm.get("name"),
            "can_look": True,
            "diff_label": perm.get("diff_label") or pid,
        }
    can_look = viewer_seat == controller
    return {
        "id": pid,
        "controller": controller,
        "face_down": True,
        "can_look": can_look,
        "name": perm.get("name") if can_look else "",
        "characteristics": dict(IXIDRON_FACE_DOWN_CHARACTERISTICS),
        "diff_label": perm.get("diff_label") or f"face-down:{pid}",
    }


# ---------------------------------------------------------------------------
# Kaalia of the Vast ({1}{R}{W}{B} Legendary Creature — Human Cleric 2/2)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class KaaliaAttackSnapshot:
    """Snapshot captured when Kaalia of the Vast attacks an opponent."""

    kaalia_id: str
    controller: str
    defended_player: str
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError("KaaliaAttackSnapshot requires schema_version=1")
        _require_nonempty_str(self.kaalia_id, "kaalia_id")
        _require_nonempty_str(self.controller, "controller")
        _require_nonempty_str(self.defended_player, "defended_player")
        if self.defended_player == self.controller:
            raise ValueError("Kaalia must attack an opponent, not its controller")


def kaalia_attack_trigger_snapshot(
    kaalia_id: str,
    controller: str,
    *,
    defender_kind: str,
    defender_id: str,
) -> KaaliaAttackSnapshot | None:
    """Return a trigger snapshot only when Kaalia attacks an opponent player.

    Per WotC ruling (2024-06-07), does NOT trigger when attacking a
    planeswalker or battle.
    """
    if defender_kind != "player" or defender_id == controller:
        return None
    return KaaliaAttackSnapshot(
        kaalia_id=kaalia_id,
        controller=controller,
        defended_player=defender_id,
    )


def is_kaalia_eligible_card(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` is an Angel, Demon, or Dragon creature card."""
    if not _is_creature(card):
        return False
    words = _type_words(card)
    return any(subtype in words for subtype in KAALIA_ELIGIBLE_SUBTYPES)


def resolve_kaalia_trigger(
    snapshot: KaaliaAttackSnapshot,
    hand: Sequence[Mapping[str, Any]],
    *,
    chosen_card_id: str | None,
    active_seats: Sequence[str],
) -> dict[str, Any]:
    """Resolve Kaalia of the Vast's attack trigger.

    Per WotC rulings (2020-08-07):
    - Putting a card onto the battlefield is optional.
    - Uses the original ``snapshot.defended_player`` even if Kaalia later
      changed who/what it is attacking.
    - If that opponent left the game before resolution, the card enters
      tapped and NOT attacking.
    - Effects preventing declaring attacks (defender, Propaganda, etc.) do not
      stop the card from entering attacking.
    - Does not trigger "whenever a creature attacks" abilities.
    """
    if chosen_card_id is None:
        return {"put_onto_battlefield": False, "card_id": None, "reason": "declined"}

    card = next((c for c in hand if c.get("id") == chosen_card_id), None)
    if card is None:
        raise ValueError(f"Card {chosen_card_id!r} is not in {snapshot.controller!r}'s hand")
    if not is_kaalia_eligible_card(card):
        raise ValueError(
            f"Card {chosen_card_id!r} is not an Angel, Demon, or Dragon creature card"
        )

    defender_still_in_game = snapshot.defended_player in active_seats
    return {
        "put_onto_battlefield": True,
        "card_id": chosen_card_id,
        "card_name": card.get("name"),
        "controller": snapshot.controller,
        "tapped": True,
        "is_attacking": defender_still_in_game,
        "attacking_player": snapshot.defended_player if defender_still_in_game else None,
        "declared_as_attacker": False,
        "triggers_attack_declared": False,
        "ignored_cant_attack_restrictions": defender_still_in_game
        and bool(card.get("has_defender") or card.get("cant_attack")),
    }


# ---------------------------------------------------------------------------
# Keen Duelist ({1}{B} Creature — Human Wizard 2/2)
# ---------------------------------------------------------------------------


def resolve_keen_duelist_upkeep(
    source_ref: str,
    controller: str,
    target_opponent: str,
    active_seats: Sequence[str],
    *,
    life_totals: Mapping[str, int],
    libraries: Mapping[str, Sequence[Mapping[str, Any]]],
    target_is_legal: bool = True,
) -> dict[str, Any]:
    """Resolve Keen Duelist's upkeep trigger.

    Each player reveals the top card of their library (if any), simultaneously
    loses life equal to the mana value of the card revealed by the other player
    (0 if that player had an empty library), and puts their revealed card into
    their own hand.
    """
    _require_nonempty_str(source_ref, "source_ref")
    _validate_opponent(controller, target_opponent, active_seats, "target_opponent")

    if not target_is_legal:
        return {
            "card": "Keen Duelist",
            "source_ref": source_ref,
            "fizzled": True,
            "reason": "illegal_target",
        }

    ctrl_lib = list(libraries.get(controller, ()))
    opp_lib = list(libraries.get(target_opponent, ()))

    ctrl_top = dict(ctrl_lib[0]) if ctrl_lib else None
    opp_top = dict(opp_lib[0]) if opp_lib else None

    ctrl_mv = int(ctrl_top.get("mana_value", 0)) if ctrl_top is not None else 0
    opp_mv = int(opp_top.get("mana_value", 0)) if opp_top is not None else 0

    ctrl_loss = opp_mv
    opp_loss = ctrl_mv

    updated_life = dict(life_totals)
    updated_life[controller] = int(life_totals[controller]) - ctrl_loss
    updated_life[target_opponent] = int(life_totals[target_opponent]) - opp_loss

    revealed = {
        controller: {
            "card_id": ctrl_top.get("id") if ctrl_top else None,
            "card_name": ctrl_top.get("name") if ctrl_top else None,
            "mana_value": ctrl_mv,
            "public": True,
        },
        target_opponent: {
            "card_id": opp_top.get("id") if opp_top else None,
            "card_name": opp_top.get("name") if opp_top else None,
            "mana_value": opp_mv,
            "public": True,
        },
    }
    to_hand = {
        controller: ctrl_top.get("id") if ctrl_top else None,
        target_opponent: opp_top.get("id") if opp_top else None,
    }
    life_lost = {
        controller: ctrl_loss,
        target_opponent: opp_loss,
    }

    return {
        "card": "Keen Duelist",
        "source_ref": source_ref,
        "fizzled": False,
        "controller": controller,
        "target_opponent": target_opponent,
        "revealed": revealed,
        "life_lost": life_lost,
        "simultaneous_life_loss": True,
        "updated_life_totals": updated_life,
        "to_hand": to_hand,
    }

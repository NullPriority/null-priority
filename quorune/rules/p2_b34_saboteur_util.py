"""Shared-mechanic helpers for the ``p2-b34-saboteur-util`` card family.

Cards covered:
- Deekah, Fractal Theorist (magecraft instant/sorcery cast or stack copy -> 0/0 Fractal + X +1/+1 counters; {3}{U} token unblockable)
- Fandaniel, Telophoroi Ascian (instant/sorcery cast -> surveil 1; end step APNAP nontoken sacrifice or lose 2 life per instant/sorcery in graveyard)
- Guiltfeeder (fear blocking check; attacks-and-isn't-blocked trigger -> defending player loses life equal to their graveyard size)
- Heidegger, Shinra Executive (beginning of combat locked +X/+0 for Soldiers controlled; end step 1/1 Soldier tokens per opponent with more creatures)
- Hunter's Prowess (+3/+3, trample, and combat-damage-to-player card draw trigger until end of turn)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
import hashlib
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "p2-b34-saboteur-util"

FAMILY_CARDS = (
    "Deekah, Fractal Theorist",
    "Fandaniel, Telophoroi Ascian",
    "Guiltfeeder",
    "Heidegger, Shinra Executive",
    "Hunter's Prowess",
)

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


def opponent_turn_order(seats: Sequence[str], active_seat: str, controller: str) -> tuple[str, ...]:
    """Return opponents of ``controller`` in turn order starting after ``active_seat``."""
    return tuple(seat for seat in apnap_order(seats, active_seat) if seat != controller)


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _is_instant_or_sorcery(card: Mapping[str, Any]) -> bool:
    if card.get("is_instant_or_sorcery") is not None:
        return bool(card["is_instant_or_sorcery"])
    types = {str(t).strip().casefold() for t in card.get("card_types", ())}
    if types & {"instant", "sorcery"}:
        return True
    type_line = str(card.get("type_line", "")).casefold()
    return "instant" in type_line or "sorcery" in type_line


def _is_creature(obj: Mapping[str, Any]) -> bool:
    if obj.get("is_creature") is not None:
        return bool(obj["is_creature"])
    types = {str(t).strip().casefold() for t in obj.get("card_types", ())}
    if "creature" in types:
        return True
    return "creature" in str(obj.get("type_line", "")).casefold()


def _is_soldier(obj: Mapping[str, Any]) -> bool:
    if obj.get("is_soldier") is not None:
        return bool(obj["is_soldier"])
    subtypes = {str(s).strip().casefold() for s in obj.get("subtypes", ())}
    if "soldier" in subtypes:
        return True
    return "soldier" in str(obj.get("type_line", "")).casefold()


def _is_token(obj: Mapping[str, Any]) -> bool:
    if obj.get("is_token") is not None:
        return bool(obj["is_token"])
    return "token" in str(obj.get("type_line", "")).casefold()


# ---------------------------------------------------------------------------
# Deekah, Fractal Theorist ({4}{U} Legendary Creature — Human Wizard, 3/3)
# ---------------------------------------------------------------------------

DEEKAH_FRACTAL_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Fractal",
    "characteristics": {
        "type_line": "Token Creature — Fractal",
        "power": "0",
        "toughness": "0",
        "colors": ["G", "U"],
        "keywords": [],
    },
}


def deekah_magecraft_triggers(event: Mapping[str, Any], controller: str) -> bool:
    """Return True if ``event`` triggers Deekah's magecraft ability.

    Per ruling (2021-04-16):
    - Triggers whenever ``controller`` casts or copies an instant or sorcery spell.
    - Copying an instant or sorcery *card* in a zone other than the stack does NOT
      trigger magecraft; casting that copy DOES trigger it.
    """
    if event.get("controller") != controller:
        return False
    kind = str(event.get("event_kind", "")).strip().casefold()
    if kind not in ("cast_spell", "copy_spell"):
        return False
    if kind == "copy_spell":
        zone = str(event.get("zone", "stack")).strip().casefold()
        if zone != "stack":
            return False
    return _is_instant_or_sorcery(event)


def resolve_deekah_magecraft(
    source_ref: str,
    controller: str,
    event: Mapping[str, Any],
) -> dict[str, Any]:
    """Resolve one Deekah magecraft trigger into a Fractal token + counters payload."""
    if not deekah_magecraft_triggers(event, controller):
        return {
            "source_ref": source_ref,
            "controller": controller,
            "triggered": False,
            "quantity": 0,
            "plus_one_counters": 0,
        }
    mana_value = int(event.get("mana_value", 0))
    if mana_value < 0:
        raise ValueError("mana_value must be non-negative")
    return {
        "source_ref": source_ref,
        "controller": controller,
        "triggered": True,
        "trigger_kind": str(event.get("event_kind", "")).strip().casefold(),
        "spell_ref": event.get("spell_ref"),
        "quantity": 1,
        "token": dict(DEEKAH_FRACTAL_TOKEN_DEFINITION),
        "plus_one_counters": mana_value,
    }


def deekah_magecraft_batch(
    source_ref: str,
    controller: str,
    events: Iterable[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Resolve a sequence of events, returning one payload per triggering cast or copy."""
    results: list[dict[str, Any]] = []
    for event in events:
        if deekah_magecraft_triggers(event, controller):
            results.append(resolve_deekah_magecraft(source_ref, controller, event))
    return results


def is_legal_deekah_unblockable_target(permanent: Mapping[str, Any]) -> tuple[bool, str | None]:
    """Return ``(True, None)`` if ``permanent`` is a legal creature token target."""
    if not _is_creature(permanent):
        return False, "not_a_creature"
    if not _is_token(permanent):
        return False, "not_a_token"
    if permanent.get("hexproof_from_source") or permanent.get("shroud"):
        return False, "untargetable"
    return True, None


def activate_deekah_unblockable(
    source_ref: str,
    target: Mapping[str, Any],
    *,
    mana_paid_ok: bool = True,
) -> dict[str, Any]:
    """Activate Deekah's ``{3}{U}: Target creature token can't be blocked this turn``."""
    if not mana_paid_ok:
        return {
            "source_ref": source_ref,
            "activated": False,
            "reason": "insufficient_mana",
        }
    legal, reason = is_legal_deekah_unblockable_target(target)
    if not legal:
        return {
            "source_ref": source_ref,
            "activated": False,
            "reason": reason,
        }
    return {
        "source_ref": source_ref,
        "activated": True,
        "cost": "{3}{U}",
        "target_id": target.get("id"),
        "cant_be_blocked": True,
        "duration": "until_end_of_turn",
    }


# ---------------------------------------------------------------------------
# Fandaniel, Telophoroi Ascian ({4}{B} Legendary Creature — Elder Wizard, 4/5)
# ---------------------------------------------------------------------------


def fandaniel_surveil_triggers(event: Mapping[str, Any], controller: str) -> bool:
    """Return True if ``event`` triggers Fandaniel's surveil 1 ability.

    Only triggers on casting an instant or sorcery spell (not copying).
    Per ruling (2025-06-06): resolves before the spell and even if countered.
    """
    if event.get("controller") != controller:
        return False
    kind = str(event.get("event_kind", "")).strip().casefold()
    if kind != "cast_spell":
        return False
    return _is_instant_or_sorcery(event)


def resolve_fandaniel_surveil(
    source_ref: str,
    controller: str,
    top_card: Mapping[str, Any] | None,
    *,
    destination: str = "top",
    spell_countered: bool = False,
) -> dict[str, Any]:
    """Resolve Fandaniel's ``surveil 1`` trigger.

    ``destination`` must be ``"top"`` or ``"graveyard"``.
    """
    dest = str(destination).strip().casefold()
    if dest not in ("top", "graveyard"):
        raise ValueError(f"invalid surveil destination: {destination!r}")
    if top_card is None:
        return {
            "source_ref": source_ref,
            "controller": controller,
            "surveil_amount": 1,
            "card_id": None,
            "destination": None,
            "resolves_even_if_countered": True,
            "spell_countered": bool(spell_countered),
        }
    return {
        "source_ref": source_ref,
        "controller": controller,
        "surveil_amount": 1,
        "card_id": top_card.get("id"),
        "destination": dest,
        "resolves_even_if_countered": True,
        "spell_countered": bool(spell_countered),
    }


def fandaniel_life_loss_amount(controller_graveyard: Iterable[Mapping[str, Any]]) -> int:
    """Return life lost by each non-sacrificing opponent (2 per instant/sorcery in graveyard)."""
    count = sum(1 for card in controller_graveyard if _is_instant_or_sorcery(card))
    return 2 * count


def resolve_fandaniel_end_step(
    source_ref: str,
    seats: Sequence[str],
    active_seat: str,
    controller: str,
    battlefields: Mapping[str, Sequence[Mapping[str, Any]]],
    opponent_choices: Mapping[str, str | None],
    controller_graveyard: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Fandaniel's end-step sacrifice-or-lose-life ability.

    Per ruling (2025-06-06):
    - Each opponent in turn order chooses up to one nontoken creature to sacrifice.
    - All chosen creatures are sacrificed simultaneously.
    - Each opponent who didn't sacrifice a creature this way loses 2 life for each
      instant and sorcery card in ``controller``'s graveyard.
    """
    order = opponent_turn_order(seats, active_seat, controller)
    life_loss_each = fandaniel_life_loss_amount(controller_graveyard)

    chosen_by_seat: dict[str, str | None] = {}
    sacrificed_ids: list[str] = []
    for seat in order:
        choice_id = opponent_choices.get(seat)
        if choice_id is None:
            chosen_by_seat[seat] = None
            continue
        seat_permanents = battlefields.get(seat, ())
        matched = next((p for p in seat_permanents if p.get("id") == choice_id), None)
        if matched is not None and _is_creature(matched) and not _is_token(matched):
            chosen_by_seat[seat] = choice_id
            sacrificed_ids.append(choice_id)
        else:
            chosen_by_seat[seat] = None

    life_loss_by_seat: dict[str, int] = {
        seat: (0 if chosen_by_seat[seat] is not None else life_loss_each)
        for seat in order
    }
    return {
        "source_ref": source_ref,
        "controller": controller,
        "choice_order": order,
        "chosen_by_seat": chosen_by_seat,
        "sacrificed_ids": tuple(sacrificed_ids),
        "simultaneous_sacrifice": True,
        "life_loss_amount_each": life_loss_each,
        "life_loss_by_seat": life_loss_by_seat,
    }


# ---------------------------------------------------------------------------
# Guiltfeeder ({3}{B}{B} Creature — Horror, 0/4)
# ---------------------------------------------------------------------------


def can_block_fear(blocker: Mapping[str, Any]) -> bool:
    """Return True if ``blocker`` can legally block a creature with fear.

    Fear: can't be blocked except by artifact creatures and/or black creatures.
    """
    if not _is_creature(blocker):
        return False
    types = {str(t).strip().casefold() for t in blocker.get("card_types", ())}
    type_line = str(blocker.get("type_line", "")).casefold()
    is_artifact = bool(blocker.get("is_artifact", False)) or ("artifact" in types) or ("artifact" in type_line)
    colors = {str(c).strip().upper() for c in blocker.get("colors", ())}
    is_black = "B" in colors or bool(blocker.get("is_black", False))
    return is_artifact or is_black


def guiltfeeder_triggers_unblocked(
    *,
    is_attacking: bool,
    blockers_declared_count: int,
    step: str = "declare_blockers",
) -> bool:
    """Return True if Guiltfeeder's attacks-and-isn't-blocked ability triggers.

    Per ruling (2013-04-15): triggers in declare blockers step after blockers are
    declared if attacking and no creatures were declared to block it (including
    if put onto the battlefield attacking).
    """
    if blockers_declared_count < 0:
        raise ValueError("blockers_declared_count must be non-negative")
    if str(step).strip().casefold() != "declare_blockers":
        return False
    return bool(is_attacking) and blockers_declared_count == 0


def resolve_guiltfeeder_trigger(
    source_ref: str,
    defending_player: str,
    defending_graveyard: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Guiltfeeder's trigger: defending player loses 1 life per card in their graveyard."""
    loss = sum(1 for _ in defending_graveyard)
    return {
        "source_ref": source_ref,
        "defending_player": defending_player,
        "life_loss": loss,
    }


# ---------------------------------------------------------------------------
# Heidegger, Shinra Executive ({3}{W} Legendary Creature — Human Soldier, 3/3)
# ---------------------------------------------------------------------------

HEIDEGGER_SOLDIER_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Soldier",
    "characteristics": {
        "type_line": "Token Creature — Soldier",
        "power": "1",
        "toughness": "1",
        "colors": ["W"],
        "keywords": [],
    },
}


def heidegger_soldier_count(
    permanents: Iterable[Mapping[str, Any]],
    controller: str,
) -> int:
    """Count Soldiers controlled by ``controller``."""
    count = 0
    for perm in permanents:
        if perm.get("controller") != controller:
            continue
        if _is_soldier(perm):
            count += 1
    return count


def is_legal_heidegger_pump_target(
    permanent: Mapping[str, Any],
    controller: str,
) -> tuple[bool, str | None]:
    """Return ``(True, None)`` if ``permanent`` is a creature controlled by ``controller``."""
    if not _is_creature(permanent):
        return False, "not_a_creature"
    if permanent.get("controller") != controller:
        return False, "not_controlled_by_you"
    return True, None


def resolve_heidegger_combat_trigger(
    source_ref: str,
    controller: str,
    target_creature: Mapping[str, Any],
    permanents: Iterable[Mapping[str, Any]],
    *,
    step: str = "beginning_of_combat",
    active_seat: str | None = None,
) -> dict[str, Any]:
    """Resolve Heidegger's beginning-of-combat trigger.

    Per ruling (2025-06-06): X is calculated only once, as this ability resolves.
    """
    if str(step).strip().casefold() != "beginning_of_combat":
        return {"source_ref": source_ref, "triggered": False, "reason": "wrong_step"}
    if active_seat is not None and active_seat != controller:
        return {"source_ref": source_ref, "triggered": False, "reason": "not_your_turn"}
    legal, reason = is_legal_heidegger_pump_target(target_creature, controller)
    if not legal:
        return {"source_ref": source_ref, "triggered": False, "reason": reason}
    x_value = heidegger_soldier_count(permanents, controller)
    return {
        "source_ref": source_ref,
        "triggered": True,
        "controller": controller,
        "target_id": target_creature.get("id"),
        "power_bonus": x_value,
        "toughness_bonus": 0,
        "locked_at_resolution": True,
        "duration": "until_end_of_turn",
    }


def heidegger_end_step_token_count(
    opponents: Iterable[str],
    creature_counts: Mapping[str, int],
    controller: str,
) -> int:
    """Count opponents who control strictly more creatures than ``controller``."""
    own_count = int(creature_counts.get(controller, 0))
    return sum(1 for opp in opponents if int(creature_counts.get(opp, 0)) > own_count)


def resolve_heidegger_end_step(
    source_ref: str,
    controller: str,
    opponents: Iterable[str],
    creature_counts: Mapping[str, int],
    *,
    step: str = "end_step",
    active_seat: str | None = None,
) -> dict[str, Any]:
    """Resolve Heidegger's end-step token creation ability."""
    if str(step).strip().casefold() != "end_step":
        return {"source_ref": source_ref, "triggered": False, "reason": "wrong_step", "quantity": 0}
    if active_seat is not None and active_seat != controller:
        return {"source_ref": source_ref, "triggered": False, "reason": "not_your_turn", "quantity": 0}
    quantity = heidegger_end_step_token_count(opponents, creature_counts, controller)
    return {
        "source_ref": source_ref,
        "triggered": True,
        "controller": controller,
        "quantity": quantity,
        "token": dict(HEIDEGGER_SOLDIER_TOKEN_DEFINITION),
    }


# ---------------------------------------------------------------------------
# Hunter's Prowess ({4}{G} Sorcery)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HuntersProwessGrant:
    """Until-end-of-turn modifier granted by Hunter's Prowess."""

    source_ref: str
    target_id: str
    caster_seat: str
    power_bonus: int = 3
    toughness_bonus: int = 3
    grants_trample: bool = True
    active_until_eot: bool = True


def is_legal_hunters_prowess_target(permanent: Mapping[str, Any]) -> tuple[bool, str | None]:
    """Return ``(True, None)`` if ``permanent`` is a legal creature target."""
    if not _is_creature(permanent):
        return False, "not_a_creature"
    if permanent.get("hexproof_from_source") or permanent.get("shroud"):
        return False, "untargetable"
    return True, None


def resolve_hunters_prowess(
    source_ref: str,
    target_creature: Mapping[str, Any],
    caster_seat: str,
) -> HuntersProwessGrant | None:
    """Resolve Hunter's Prowess, returning its until-EOT grant or None if fizzled."""
    legal, _ = is_legal_hunters_prowess_target(target_creature)
    if not legal:
        return None
    target_id = str(target_creature.get("id", ""))
    if not target_id:
        raise ValueError("target_creature must have a non-empty id")
    return HuntersProwessGrant(
        source_ref=source_ref,
        target_id=target_id,
        caster_seat=caster_seat,
    )


def hunters_prowess_combat_damage_draw(
    grant: HuntersProwessGrant,
    event: Mapping[str, Any],
) -> int:
    """Return cards drawn when the granted creature deals combat damage to a player."""
    if not grant.active_until_eot:
        return 0
    if event.get("source_id") != grant.target_id:
        return 0
    if not event.get("is_combat_damage", False):
        return 0
    if str(event.get("recipient_type", "")).strip().casefold() != "player":
        return 0
    damage = int(event.get("amount", 0))
    return damage if damage > 0 else 0


def expire_hunters_prowess_at_cleanup(grant: HuntersProwessGrant) -> HuntersProwessGrant:
    """Return a copy of ``grant`` marked expired at end-of-turn cleanup."""
    return replace(grant, active_until_eot=False)

"""Typed rules helpers for Stage A ``sa-23`` (newest Commander precon cards).

Cards covered with residual baseline IR (wired via ``quorune.compiler.p2_wire_sa_23``):
- Invisible Woman (front:n2 attack trigger: optional pay {R}{G}{W}{U}, reflexive pump + unblockable)
- Iron Man, Armored Avenger (front:n3 attack trigger: other attacking modified creatures gain flying)
- Iron Monger, Sadistic Tycoon (front:n2 connive trigger: +1/+1 counter on each Villain you control)
- Jocasta, Automaton Avenger (front:n2 commander combat damage trigger; front:n3 graveyard return tapped & attacking)
- Kang Prime (front:n2 enter-or-attack trigger: exile until nonland, 2 time counters, gain suspend)
- Killmonger, Ruthless Usurper (front:n2 attack pump per defending artifact; front:n3 combat damage sac artifact + Treasure)

All already-``exact`` baseline nodes on these cards are preserved untouched.
No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "sa-23"

RESIDUAL_CARDS: tuple[str, ...] = (
    "Invisible Woman",
    "Iron Man, Armored Avenger",
    "Iron Monger, Sadistic Tycoon",
    "Jocasta, Automaton Avenger",
    "Kang Prime",
    "Killmonger, Ruthless Usurper",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ()

FAMILY_CARDS: tuple[str, ...] = RESIDUAL_CARDS

INVISIBLE_WOMAN_PAY_COST: tuple[str, ...] = ("R", "G", "W", "U")


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _non_empty_str(value: Any, field: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _types_lower(card: Mapping[str, Any]) -> frozenset[str]:
    return frozenset(
        str(t).strip().casefold()
        for t in card.get("card_types", ())
        if isinstance(t, str) and t.strip()
    )


def _subtypes_lower(card: Mapping[str, Any]) -> frozenset[str]:
    return frozenset(
        str(t).strip().casefold()
        for t in card.get("subtypes", card.get("creature_subtypes", ()))
        if isinstance(t, str) and t.strip()
    )


# ---------------------------------------------------------------------------
# 1. Invisible Woman ({2}{W}) — front:n2
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class InvisibleWomanResult:
    paid: bool
    reflexive_triggered: bool
    target_id: str | None
    power_bonus: int
    toughness_bonus: int
    cant_be_blocked_this_turn: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "paid": self.paid,
            "reflexive_triggered": self.reflexive_triggered,
            "target_id": self.target_id,
            "power_bonus": self.power_bonus,
            "toughness_bonus": self.toughness_bonus,
            "cant_be_blocked_this_turn": self.cant_be_blocked_this_turn,
        }


def resolve_invisible_woman_attack(
    battlefield: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    pay_cost: bool,
    target_id: str | None = None,
) -> InvisibleWomanResult:
    """Resolve Invisible Woman's attack trigger and CR 603.12 reflexive trigger.

    When ``pay_cost`` is False, the reflexive trigger never goes on the stack and no
    target is chosen. When ``pay_cost`` is True, ``target_id`` must be a legal creature
    on the battlefield; X (the number of creatures ``controller`` controls) is locked
    as the reflexive trigger resolves (CR 611.2c / 613.4c).
    """
    _non_empty_str(controller, "controller")
    if not pay_cost:
        return InvisibleWomanResult(
            paid=False,
            reflexive_triggered=False,
            target_id=None,
            power_bonus=0,
            toughness_bonus=0,
            cant_be_blocked_this_turn=False,
        )
    _non_empty_str(target_id, "target_id")
    target = next(
        (
            perm
            for perm in battlefield
            if perm.get("zone", "battlefield") == "battlefield"
            and perm.get("object_id", perm.get("card_id", perm.get("name"))) == target_id
            and "creature" in _types_lower(perm)
        ),
        None,
    )
    if target is None:
        return InvisibleWomanResult(
            paid=True,
            reflexive_triggered=True,
            target_id=None,
            power_bonus=0,
            toughness_bonus=0,
            cant_be_blocked_this_turn=False,
        )
    creature_count = sum(
        1
        for perm in battlefield
        if perm.get("zone", "battlefield") == "battlefield"
        and perm.get("controller") == controller
        and "creature" in _types_lower(perm)
    )
    return InvisibleWomanResult(
        paid=True,
        reflexive_triggered=True,
        target_id=target_id,
        power_bonus=creature_count,
        toughness_bonus=0,
        cant_be_blocked_this_turn=True,
    )


# ---------------------------------------------------------------------------
# 2. Iron Man, Armored Avenger ({3}{U}) — front:n3
# ---------------------------------------------------------------------------


def is_modified_permanent(
    permanent: Mapping[str, Any],
    *,
    controller: str,
) -> bool:
    """Return True iff ``permanent`` is modified from ``controller``'s perspective (CR 700.9).

    A permanent is modified if it has at least one counter on it, is equipped (by any
    Equipment), or is enchanted by an Aura controlled by ``controller``. An opponent's
    Aura does NOT count as a modification.
    """
    _non_empty_str(controller, "controller")
    counters = permanent.get("counters", {})
    if isinstance(counters, Mapping) and any(int(v) > 0 for v in counters.values()):
        return True
    for att in permanent.get("attachments", ()):
        att_types = _types_lower(att)
        att_subtypes = _subtypes_lower(att)
        if "artifact" in att_types and "equipment" in att_subtypes:
            return True
        if (
            "enchantment" in att_types
            and "aura" in att_subtypes
            and att.get("controller") == controller
        ):
            return True
    return False


def resolve_iron_man_attack(
    battlefield: Sequence[Mapping[str, Any]],
    *,
    source_id: str,
    controller: str,
) -> dict[str, Any]:
    """Resolve Iron Man, Armored Avenger's attack trigger (CR 700.9 / 702.9 / 611.2c)."""
    _non_empty_str(source_id, "source_id")
    _non_empty_str(controller, "controller")
    granted_ids = sorted(
        str(perm.get("object_id", perm.get("card_id", perm.get("name"))))
        for perm in battlefield
        if perm.get("zone", "battlefield") == "battlefield"
        and perm.get("object_id", perm.get("card_id", perm.get("name"))) != source_id
        and perm.get("attacking", False)
        and "creature" in _types_lower(perm)
        and is_modified_permanent(perm, controller=controller)
    )
    return {
        "source_id": source_id,
        "controller": controller,
        "keyword_granted": "flying",
        "duration": "until_end_of_turn",
        "affected_object_ids": granted_ids,
    }


# ---------------------------------------------------------------------------
# 3. Iron Monger, Sadistic Tycoon ({2}{B}) — front:n2
# ---------------------------------------------------------------------------


def resolve_iron_monger_connive(
    battlefield: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    conniving_creature_controller: str,
    discarded_was_nonland: bool = False,
) -> dict[str, Any]:
    """Resolve Iron Monger, Sadistic Tycoon's connive trigger (CR 701.50 / 122.1a).

    Fires whenever a creature ``controller`` controls connives, regardless of whether
    the discarded card was a land or nonland card. Puts one ``+1/+1`` counter on each
    Villain ``controller`` controls on resolution.
    """
    _non_empty_str(controller, "controller")
    _non_empty_str(conniving_creature_controller, "conniving_creature_controller")
    if conniving_creature_controller != controller:
        return {
            "triggered": False,
            "discarded_was_nonland": bool(discarded_was_nonland),
            "villains_buffed": [],
            "counters_added_per_villain": 0,
        }
    villains = sorted(
        str(perm.get("object_id", perm.get("card_id", perm.get("name"))))
        for perm in battlefield
        if perm.get("zone", "battlefield") == "battlefield"
        and perm.get("controller") == controller
        and "villain" in _subtypes_lower(perm)
    )
    return {
        "triggered": True,
        "discarded_was_nonland": bool(discarded_was_nonland),
        "villains_buffed": villains,
        "counters_added_per_villain": 1,
    }


# ---------------------------------------------------------------------------
# 4. Jocasta, Automaton Avenger ({3}) — front:n2 & front:n3
# ---------------------------------------------------------------------------


def resolve_jocasta_commander_damage(
    *,
    jocasta_zone: str,
    damage_source_is_commander: bool,
    damage_source_controller: str,
    controller: str,
    is_combat_damage: bool,
    damaged_target_is_player: bool,
) -> dict[str, Any]:
    """Resolve Jocasta, Automaton Avenger's commander combat-damage trigger (front:n2)."""
    _non_empty_str(jocasta_zone, "jocasta_zone")
    _non_empty_str(damage_source_controller, "damage_source_controller")
    _non_empty_str(controller, "controller")
    triggered = (
        jocasta_zone == "battlefield"
        and damage_source_is_commander
        and damage_source_controller == controller
        and is_combat_damage
        and damaged_target_is_player
    )
    return {
        "triggered": triggered,
        "counters_added": 1 if triggered else 0,
        "counter_type": "+1/+1" if triggered else None,
    }


def resolve_jocasta_commander_attack(
    *,
    jocasta_zone_on_trigger: str,
    jocasta_zone_on_resolution: str,
    attacking_with_commander: bool,
    choose_to_return: bool,
    defending_target: str | None = None,
) -> dict[str, Any]:
    """Resolve Jocasta, Automaton Avenger's graveyard return trigger (front:n3, CR 603.4 / 508.4).

    Intervening-if requires Jocasta to be in the graveyard both when the trigger would
    fire and when it resolves. Returning tapped and attacking does NOT trigger attack
    triggers for Jocasta.
    """
    _non_empty_str(jocasta_zone_on_trigger, "jocasta_zone_on_trigger")
    _non_empty_str(jocasta_zone_on_resolution, "jocasta_zone_on_resolution")
    if not attacking_with_commander or jocasta_zone_on_trigger != "graveyard":
        return {
            "triggered": False,
            "returned": False,
            "tapped": False,
            "attacking": False,
            "fires_attack_triggers": False,
            "defending_target": None,
        }
    if jocasta_zone_on_resolution != "graveyard":
        return {
            "triggered": True,
            "returned": False,
            "tapped": False,
            "attacking": False,
            "fires_attack_triggers": False,
            "defending_target": None,
        }
    if not choose_to_return:
        return {
            "triggered": True,
            "returned": False,
            "tapped": False,
            "attacking": False,
            "fires_attack_triggers": False,
            "defending_target": None,
        }
    _non_empty_str(defending_target, "defending_target")
    return {
        "triggered": True,
        "returned": True,
        "tapped": True,
        "attacking": True,
        "fires_attack_triggers": False,
        "defending_target": defending_target,
    }


# ---------------------------------------------------------------------------
# 5. Kang Prime ({3}{U}{B}) — front:n2
# ---------------------------------------------------------------------------


def resolve_kang_prime_trigger(
    library: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Kang Prime's enter-or-attack trigger (CR 406.2 / 702.62a).

    Exiles cards from the top of the library (index 0) until a nonland card is exiled.
    All exiled land cards remain in exile. The nonland card receives two time counters
    and gains suspend if it does not already have suspend.
    """
    exiled_lands: list[str] = []
    suspended_card_id: str | None = None
    time_counters_added = 0
    gained_suspend = False
    remaining_index = len(library)

    for idx, card in enumerate(library):
        cid = _non_empty_str(card.get("card_id", card.get("name")), "card_id")
        if "land" in _types_lower(card):
            exiled_lands.append(cid)
            continue
        suspended_card_id = cid
        time_counters_added = 2
        already_has_suspend = bool(card.get("has_suspend", False)) or any(
            str(k).strip().casefold() == "suspend" for k in card.get("keywords", ())
        )
        gained_suspend = not already_has_suspend
        remaining_index = idx + 1
        break

    remaining_library = [
        _non_empty_str(c.get("card_id", c.get("name")), "card_id")
        for c in library[remaining_index:]
    ]
    return {
        "exiled_lands": exiled_lands,
        "nonland_exiled": suspended_card_id,
        "time_counters_added": time_counters_added,
        "gained_suspend": gained_suspend,
        "library_remaining": remaining_library,
    }


# ---------------------------------------------------------------------------
# 6. Killmonger, Ruthless Usurper ({2}{R}) — front:n2 & front:n3
# ---------------------------------------------------------------------------


def resolve_killmonger_attack(
    battlefield: Sequence[Mapping[str, Any]],
    *,
    defending_player: str,
) -> dict[str, Any]:
    """Resolve Killmonger, Ruthless Usurper's attack pump trigger (front:n2, CR 611.2c)."""
    _non_empty_str(defending_player, "defending_player")
    artifact_count = sum(
        1
        for perm in battlefield
        if perm.get("zone", "battlefield") == "battlefield"
        and perm.get("controller") == defending_player
        and "artifact" in _types_lower(perm)
    )
    return {
        "defending_player": defending_player,
        "power_bonus": artifact_count,
        "toughness_bonus": 0,
        "duration": "until_end_of_turn",
    }


def resolve_killmonger_combat_damage(
    battlefield: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    damaged_player: str,
    chosen_artifact_id: str | None = None,
) -> dict[str, Any]:
    """Resolve Killmonger, Ruthless Usurper's combat-damage trigger (front:n3).

    Damaged player sacrifices an artifact of their choice if they control any.
    ``controller`` always creates a Treasure token even if no artifact was sacrificed.
    """
    _non_empty_str(controller, "controller")
    _non_empty_str(damaged_player, "damaged_player")
    eligible_artifacts = [
        str(perm.get("object_id", perm.get("card_id", perm.get("name"))))
        for perm in battlefield
        if perm.get("zone", "battlefield") == "battlefield"
        and perm.get("controller") == damaged_player
        and "artifact" in _types_lower(perm)
    ]
    sacrificed_id: str | None = None
    if eligible_artifacts:
        if chosen_artifact_id is not None and chosen_artifact_id in eligible_artifacts:
            sacrificed_id = chosen_artifact_id
        else:
            sacrificed_id = sorted(eligible_artifacts)[0]
    return {
        "controller": controller,
        "damaged_player": damaged_player,
        "sacrificed_artifact_id": sacrificed_id,
        "treasure_tokens_created": 1,
    }


__all__ = [
    "ALREADY_EXACT_CARDS",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "INVISIBLE_WOMAN_PAY_COST",
    "InvisibleWomanResult",
    "RESIDUAL_CARDS",
    "is_modified_permanent",
    "resolve_invisible_woman_attack",
    "resolve_iron_man_attack",
    "resolve_iron_monger_connive",
    "resolve_jocasta_commander_attack",
    "resolve_jocasta_commander_damage",
    "resolve_kang_prime_trigger",
    "resolve_killmonger_attack",
    "resolve_killmonger_combat_damage",
    "state_replay_hash",
]

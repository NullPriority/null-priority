"""Shared-mechanic contract and evaluators for P2 Fixed Equip & Job Select Token Equip.

Family: ``p2-equip-token``
Cards covered:
- Assault Suit (#194)
- Conformer Shuriken
- Psychic Paper
- Astrologian's Planisphere
- Blue Mage's Cane
- Dancer's Chakrams

Reuses the existing Equip and Job select owners from ``attachment_actions`` and
``creature_subtypes`` without duplicating parsing or token-definition logic.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Any, Mapping

from ..creature_subtypes import canonical_creature_subtype
from .attachment_actions import (
    CREATED_TOKEN_ATTACHMENT_DEPENDENCIES,
    FIXED_SOURCE_ATTACHMENT_CAPABILITY,
    JOB_SELECT_CAPABILITY,
    FixedEquipAbilitySpec,
    fixed_equip_ability_spec,
)
from .p2_common import is_creature, normalize_tokens, split_type_line

FAMILY_ID = "p2-equip-token"

# Closed capability identifiers (not registered in capability-registry.json here).
ASSAULT_SUIT_CAPABILITY = "p2.equip_token.assault_suit"
CONFORMER_SHURIKEN_CAPABILITY = "p2.equip_token.conformer_shuriken"
PSYCHIC_PAPER_CAPABILITY = "p2.equip_token.psychic_paper"
PLANISPHERE_CAPABILITY = "p2.equip_token.astrologians_planisphere"
BLUE_MAGES_CANE_CAPABILITY = "p2.equip_token.blue_mages_cane"
DANCERS_CHAKRAMS_CAPABILITY = "p2.equip_token.dancers_chakrams"

JOB_SELECT_TOKEN_PROFILE = {
    "name": "Hero Token",
    "power": "1",
    "toughness": "1",
    "colors": (),
    "types": ("creature",),
    "subtypes": ("Hero",),
}

EQUIP_BASE_DEPENDENCIES = (
    "attachment.equip.fixed_mana",
    FIXED_SOURCE_ATTACHMENT_CAPABILITY,
)
JOB_SELECT_BASE_DEPENDENCIES = (
    JOB_SELECT_CAPABILITY,
    *CREATED_TOKEN_ATTACHMENT_DEPENDENCIES,
    "attachment.equip.fixed_mana",
)

# Exact oracle lines matching candidate287 catalog.
ASSAULT_SUIT_EQUIP_LINE = "Equip {3}"
CONFORMER_SHURIKEN_EQUIP_LINE = "Equip {2}"
PSYCHIC_PAPER_EQUIP_LINE = "Equip {2}"
PLANISPHERE_EQUIP_LINE = "Diana — Equip {2}"
BLUE_MAGES_CANE_EQUIP_LINE = "Spirit of the Whalaqee — Equip {2}"
DANCERS_CHAKRAMS_EQUIP_LINE = "Krishna — Equip {3}"


@dataclass(frozen=True, slots=True)
class EquipTokenCardSpec:
    card_name: str
    capability_id: str
    equip_line: str
    equip_cost: str
    has_job_select: bool
    power_bonus: int
    toughness_bonus: int
    added_subtypes: tuple[str, ...]
    granted_keywords: tuple[str, ...]
    base_dependencies: tuple[str, ...]
    official_rule_ids: tuple[str, ...]
    card_number: str | None = None

    def validate_equip_owner(self) -> FixedEquipAbilitySpec:
        """Delegate Equip parsing and validation to the canonical owner."""
        spec = fixed_equip_ability_spec(self.equip_line)
        if spec is None:
            raise ValueError(f"{self.card_name}: Equip line failed owner parse: {self.equip_line!r}")
        if spec.cost_text != self.equip_cost:
            raise ValueError(
                f"{self.card_name}: expected Equip cost {self.equip_cost!r}, got {spec.cost_text!r}"
            )
        if spec.capability_id not in self.base_dependencies:
            raise ValueError(
                f"{self.card_name}: base dependencies missing owner capability {spec.capability_id!r}"
            )
        if self.has_job_select and JOB_SELECT_CAPABILITY not in self.base_dependencies:
            raise ValueError(
                f"{self.card_name}: Job select card must depend on {JOB_SELECT_CAPABILITY!r}"
            )
        return spec


FAMILY_SPECS: dict[str, EquipTokenCardSpec] = {
    "Assault Suit": EquipTokenCardSpec(
        card_name="Assault Suit",
        card_number="#194",
        capability_id=ASSAULT_SUIT_CAPABILITY,
        equip_line=ASSAULT_SUIT_EQUIP_LINE,
        equip_cost="{3}",
        has_job_select=False,
        power_bonus=2,
        toughness_bonus=2,
        added_subtypes=(),
        granted_keywords=("haste",),
        base_dependencies=EQUIP_BASE_DEPENDENCIES,
        official_rule_ids=("301.5", "508.1c", "603.1", "611.2", "613.4c", "613.6", "701.17a", "702.6a"),
    ),
    "Conformer Shuriken": EquipTokenCardSpec(
        card_name="Conformer Shuriken",
        capability_id=CONFORMER_SHURIKEN_CAPABILITY,
        equip_line=CONFORMER_SHURIKEN_EQUIP_LINE,
        equip_cost="{2}",
        has_job_select=False,
        power_bonus=0,
        toughness_bonus=0,
        added_subtypes=(),
        granted_keywords=(),
        base_dependencies=EQUIP_BASE_DEPENDENCIES,
        official_rule_ids=("122.1a", "301.5", "508.1", "603.1", "701.21a", "702.6a"),
    ),
    "Psychic Paper": EquipTokenCardSpec(
        card_name="Psychic Paper",
        capability_id=PSYCHIC_PAPER_CAPABILITY,
        equip_line=PSYCHIC_PAPER_EQUIP_LINE,
        equip_cost="{2}",
        has_job_select=False,
        power_bonus=0,
        toughness_bonus=0,
        added_subtypes=(),
        granted_keywords=("ward {1}",),
        base_dependencies=EQUIP_BASE_DEPENDENCIES,
        official_rule_ids=("205.3m", "301.5", "509.1b", "613.1d", "614.12", "702.6a", "702.21a"),
    ),
    "Astrologian's Planisphere": EquipTokenCardSpec(
        card_name="Astrologian's Planisphere",
        capability_id=PLANISPHERE_CAPABILITY,
        equip_line=PLANISPHERE_EQUIP_LINE,
        equip_cost="{2}",
        has_job_select=True,
        power_bonus=0,
        toughness_bonus=0,
        added_subtypes=("Wizard",),
        granted_keywords=(),
        base_dependencies=JOB_SELECT_BASE_DEPENDENCIES,
        official_rule_ids=("121.1", "122.1a", "205.3m", "207.2d", "301.5", "603.2", "702.6a", "702.182a"),
    ),
    "Blue Mage's Cane": EquipTokenCardSpec(
        card_name="Blue Mage's Cane",
        capability_id=BLUE_MAGES_CANE_CAPABILITY,
        equip_line=BLUE_MAGES_CANE_EQUIP_LINE,
        equip_cost="{2}",
        has_job_select=True,
        power_bonus=0,
        toughness_bonus=2,
        added_subtypes=("Wizard",),
        granted_keywords=(),
        base_dependencies=JOB_SELECT_BASE_DEPENDENCIES,
        official_rule_ids=("118.9", "205.3m", "207.2d", "301.5", "603.2", "702.6a", "702.182a", "707.10"),
    ),
    "Dancer's Chakrams": EquipTokenCardSpec(
        card_name="Dancer's Chakrams",
        capability_id=DANCERS_CHAKRAMS_CAPABILITY,
        equip_line=DANCERS_CHAKRAMS_EQUIP_LINE,
        equip_cost="{3}",
        has_job_select=True,
        power_bonus=2,
        toughness_bonus=2,
        added_subtypes=("Performer",),
        granted_keywords=("lifelink",),
        base_dependencies=JOB_SELECT_BASE_DEPENDENCIES,
        official_rule_ids=("205.3m", "207.2d", "301.5", "613.4c", "613.6", "702.6a", "702.15a", "702.182a", "903.3"),
    ),
}


def get_family_spec(card_name: str) -> EquipTokenCardSpec:
    try:
        return FAMILY_SPECS[card_name]
    except KeyError as exc:
        raise KeyError(f"Card {card_name!r} is not in family {FAMILY_ID!r}") from exc


def validate_family_equip_owners() -> dict[str, FixedEquipAbilitySpec]:
    """Validate every card in the family through the canonical Equip owner."""
    return {name: spec.validate_equip_owner() for name, spec in FAMILY_SPECS.items()}


def _merge_subtypes(existing: tuple[str, ...] | list[str], added: tuple[str, ...]) -> tuple[str, ...]:
    merged = list(existing)
    seen = {s.casefold() for s in merged}
    for sub in added:
        if sub.casefold() not in seen:
            merged.append(sub)
            seen.add(sub.casefold())
    return tuple(merged)


def can_equip_target(
    target_creature: Mapping[str, Any],
    controller_seat: str,
    *,
    is_sorcery_timing: bool,
) -> tuple[bool, str | None]:
    """Validate standard Equip activation legality (CR 702.6a)."""
    if not is_sorcery_timing:
        return False, "not_sorcery_timing"
    if str(target_creature.get("zone", "battlefield")).strip().casefold() != "battlefield":
        return False, "not_on_battlefield"
    if target_creature.get("controller") != controller_seat:
        return False, "not_controlled_by_player"
    if not is_creature(target_creature):
        return False, "not_a_creature"
    return True, None


def conditional_legendary_equip_cost(
    target_creature: Mapping[str, Any],
    *,
    legendary_cost: str,
    default_cost: str,
) -> str:
    """Return ``legendary_cost`` if ``target_creature`` is legendary, else ``default_cost``."""
    is_legendary = (
        bool(target_creature.get("is_legendary", False))
        or "legendary" in split_type_line(str(target_creature.get("type_line", "")))[0]
    )
    return legendary_cost if is_legendary else default_cost


def _job_select_static_fields(
    spec: EquipTokenCardSpec,
    existing_subtypes: tuple[str, ...] | list[str],
) -> dict[str, Any]:
    return {
        "subtypes": _merge_subtypes(existing_subtypes, spec.added_subtypes),
        "has_job_select": spec.has_job_select,
        "token_profile": JOB_SELECT_TOKEN_PROFILE,
    }


# ---------------------------------------------------------------------------
# 1. Assault Suit (#194)
# ---------------------------------------------------------------------------

def evaluate_assault_suit_static(
    *,
    base_power: int,
    base_toughness: int,
    existing_keywords: tuple[str, ...] = (),
    equipment_controller: str,
    creature_controller: str,
    attack_target_controller: str | None = None,
    attack_target_is_planeswalker: bool = False,
) -> dict[str, Any]:
    """Evaluate Assault Suit's static bonuses, attack restriction, and sacrifice lock."""
    spec = FAMILY_SPECS["Assault Suit"]
    keywords = tuple(dict.fromkeys((*existing_keywords, *spec.granted_keywords)))
    can_attack_target = True
    if attack_target_controller == equipment_controller:
        if attack_target_is_planeswalker or attack_target_controller is not None:
            can_attack_target = False
    return {
        "power": base_power + spec.power_bonus,
        "toughness": base_toughness + spec.toughness_bonus,
        "keywords": keywords,
        "can_be_sacrificed": False,
        "can_attack_target": can_attack_target,
        "protected_seat": equipment_controller,
        "creature_controller": creature_controller,
    }


def evaluate_assault_suit_upkeep_trigger(
    *,
    equipment_controller: str,
    active_player: str,
    equipped_creature_id: str | None,
    equipped_creature_tapped: bool,
    accept_donation: bool,
) -> dict[str, Any]:
    """Evaluate Assault Suit's beginning-of-opponent's-upkeep optional control donation."""
    if not equipped_creature_id:
        return {"triggered": False, "reason": "unattached"}
    if active_player == equipment_controller:
        return {"triggered": False, "reason": "not_opponents_upkeep"}
    if not accept_donation:
        return {
            "triggered": True,
            "donated": False,
            "new_controller": None,
            "duration": None,
            "untap": False,
            "tapped_after": equipped_creature_tapped,
        }
    return {
        "triggered": True,
        "donated": True,
        "new_controller": active_player,
        "duration": "until_end_of_turn",
        "untap": True,
        "tapped_after": False,
        "equipped_creature_id": equipped_creature_id,
    }


# ---------------------------------------------------------------------------
# 2. Conformer Shuriken
# ---------------------------------------------------------------------------

def evaluate_conformer_shuriken_attack(
    *,
    attacker_id: str,
    attacker_power: int,
    defending_player: str,
    target_creature_id: str | None,
    target_controller: str | None,
    target_power: int | None,
) -> dict[str, Any]:
    """Evaluate Conformer Shuriken's granted attack trigger."""
    if target_creature_id is None:
        return {"legal": False, "reason": "missing_target"}
    if target_controller != defending_player:
        return {"legal": False, "reason": "target_not_controlled_by_defending_player"}
    if target_power is None:
        raise ValueError("target_power is required for a legal Conformer Shuriken target")
    diff = target_power - attacker_power
    counters_added = diff if diff > 0 else 0
    return {
        "legal": True,
        "attacker_id": attacker_id,
        "target_creature_id": target_creature_id,
        "tap_target": True,
        "counters_added": counters_added,
        "counter_kind": "+1/+1",
        "new_power": attacker_power + counters_added,
    }


# ---------------------------------------------------------------------------
# 3. Psychic Paper
# ---------------------------------------------------------------------------

def choose_psychic_paper_identity(
    *,
    chosen_card_name: str,
    chosen_creature_type: str,
) -> dict[str, str]:
    """Validate and record Psychic Paper's attach-time name and creature type choice."""
    name = chosen_card_name.strip()
    if not name:
        raise ValueError("Psychic Paper requires a non-empty chosen creature card name")
    canonical_type = canonical_creature_subtype(chosen_creature_type.strip())
    if canonical_type is None:
        raise ValueError(f"Psychic Paper requires a valid creature type, got {chosen_creature_type!r}")
    return {
        "chosen_name": name,
        "chosen_creature_type": canonical_type,
    }


def evaluate_psychic_paper_static(
    *,
    chosen_name: str | None,
    chosen_creature_type: str | None,
    existing_keywords: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Evaluate Psychic Paper's ward {1}, unblockable, and last-chosen name/subtype replacement."""
    spec = FAMILY_SPECS["Psychic Paper"]
    if not chosen_name or not chosen_creature_type:
        raise ValueError("Psychic Paper requires both chosen_name and chosen_creature_type when attached")
    canonical_type = canonical_creature_subtype(chosen_creature_type)
    if canonical_type is None:
        raise ValueError(f"Invalid Psychic Paper creature type: {chosen_creature_type!r}")
    keywords = tuple(dict.fromkeys((*existing_keywords, *spec.granted_keywords)))
    return {
        "keywords": keywords,
        "cant_be_blocked": True,
        "name": chosen_name,
        "creature_types": (canonical_type,),
    }


# ---------------------------------------------------------------------------
# 4. Astrologian's Planisphere (Job select)
# ---------------------------------------------------------------------------

def evaluate_planisphere_static(
    *,
    existing_subtypes: tuple[str, ...] = ("Hero",),
) -> dict[str, Any]:
    """Evaluate Astrologian's Planisphere's Wizard subtype addition."""
    spec = FAMILY_SPECS["Astrologian's Planisphere"]
    return _job_select_static_fields(spec, existing_subtypes)


def evaluate_planisphere_trigger(
    *,
    event_kind: str,
    controller_seat: str,
    actor_seat: str,
    is_creature_spell: bool = False,
    cards_drawn_this_turn: int = 0,
) -> dict[str, Any]:
    """Evaluate Planisphere's noncreature cast OR 3rd card drawn each turn trigger."""
    if actor_seat != controller_seat:
        return {"triggered": False, "counters_added": 0, "reason": "not_controller"}
    if event_kind == "spell.cast":
        if is_creature_spell:
            return {"triggered": False, "counters_added": 0, "reason": "creature_spell"}
        return {"triggered": True, "counters_added": 1, "counter_kind": "+1/+1", "reason": "noncreature_spell"}
    if event_kind == "card.draw":
        if cards_drawn_this_turn == 3:
            return {"triggered": True, "counters_added": 1, "counter_kind": "+1/+1", "reason": "third_draw"}
        return {"triggered": False, "counters_added": 0, "reason": "not_third_draw"}
    return {"triggered": False, "counters_added": 0, "reason": "irrelevant_event"}


# ---------------------------------------------------------------------------
# 5. Blue Mage's Cane (Job select)
# ---------------------------------------------------------------------------

def evaluate_blue_mages_cane_static(
    *,
    base_power: int,
    base_toughness: int,
    existing_subtypes: tuple[str, ...] = ("Hero",),
) -> dict[str, Any]:
    """Evaluate Blue Mage's Cane's +0/+2 and Wizard subtype addition."""
    spec = FAMILY_SPECS["Blue Mage's Cane"]
    return {
        "power": base_power + spec.power_bonus,
        "toughness": base_toughness + spec.toughness_bonus,
        **_job_select_static_fields(spec, existing_subtypes),
    }


def evaluate_blue_mages_cane_attack(
    *,
    defending_player: str,
    target_card_id: str | None,
    target_owner: str | None,
    target_zone: str | None,
    target_types: tuple[str, ...] = (),
    accept_cast_copy: bool = False,
    available_generic_mana: int = 0,
) -> dict[str, Any]:
    """Evaluate Blue Mage's Cane's up-to-one graveyard exile, copy, and {3} cast trigger."""
    if target_card_id is None:
        return {
            "legal": True,
            "exiled": False,
            "copied": False,
            "cast_copy": False,
            "reason": "zero_targets_chosen",
        }
    if target_zone != "graveyard" or target_owner != defending_player:
        return {"legal": False, "reason": "not_in_defending_players_graveyard"}
    if not (normalize_tokens(target_types) & {"instant", "sorcery"}):
        return {"legal": False, "reason": "target_not_instant_or_sorcery"}
    if not accept_cast_copy:
        return {
            "legal": True,
            "exiled": True,
            "exiled_card_id": target_card_id,
            "copied": True,
            "cast_copy": False,
            "alternative_cost": "{3}",
        }
    if available_generic_mana < 3:
        return {
            "legal": True,
            "exiled": True,
            "exiled_card_id": target_card_id,
            "copied": True,
            "cast_copy": False,
            "reason": "insufficient_mana_for_alternative_cost",
            "alternative_cost": "{3}",
        }
    return {
        "legal": True,
        "exiled": True,
        "exiled_card_id": target_card_id,
        "copied": True,
        "cast_copy": True,
        "mana_spent": "{3}",
        "alternative_cost": "{3}",
    }


# ---------------------------------------------------------------------------
# 6. Dancer's Chakrams (Job select)
# ---------------------------------------------------------------------------

def evaluate_dancers_chakrams_static(
    *,
    equipped_id: str,
    equipped_controller: str,
    base_power: int,
    base_toughness: int,
    existing_subtypes: tuple[str, ...] = ("Hero",),
    existing_keywords: tuple[str, ...] = (),
    battlefield_creatures: tuple[Mapping[str, Any], ...] = (),
) -> dict[str, Any]:
    """Evaluate Dancer's Chakrams' equipped bonus and 'other commanders' anthem.

    Per official ruling: the granted anthem applies to other commanders you
    control regardless of whether Dancer's Chakrams is attached to a commander.
    """
    spec = FAMILY_SPECS["Dancer's Chakrams"]
    keywords = tuple(dict.fromkeys((*existing_keywords, *spec.granted_keywords)))
    buffed_commanders: list[str] = []
    for creature in battlefield_creatures:
        cid = str(creature.get("id", ""))
        if (
            cid
            and cid != equipped_id
            and creature.get("controller") == equipped_controller
            and bool(creature.get("is_commander"))
        ):
            buffed_commanders.append(cid)
    return {
        "power": base_power + spec.power_bonus,
        "toughness": base_toughness + spec.toughness_bonus,
        "keywords": keywords,
        "anthem_power_bonus": 2,
        "anthem_toughness_bonus": 2,
        "anthem_keywords": ("lifelink",),
        "buffed_other_commander_ids": tuple(sorted(buffed_commanders)),
        **_job_select_static_fields(spec, existing_subtypes),
    }


# ---------------------------------------------------------------------------
# Multiplayer / Privacy projection & Replay hash helpers
# ---------------------------------------------------------------------------

def project_equip_token_public_state(state: Mapping[str, Any], viewer_seat: str) -> dict[str, Any]:
    """Project state for ``viewer_seat`` without leaking hidden zones of other seats."""
    if not viewer_seat:
        raise ValueError("viewer_seat must be a non-empty seat identifier")
    private_hands = state.get("hands", {})
    public_attachments = state.get("attachments", {})
    return {
        "viewer_seat": viewer_seat,
        "public_attachments": {
            eq_id: dict(info) for eq_id, info in sorted(public_attachments.items())
        },
        "own_hand": list(private_hands.get(viewer_seat, ())),
        "opponent_hand_counts": {
            seat: len(cards)
            for seat, cards in sorted(private_hands.items())
            if seat != viewer_seat
        },
    }


def canonical_state_hash(state: Mapping[str, Any]) -> str:
    """Deterministic SHA-256 digest for replay verification."""
    payload = json.dumps(state, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


__all__ = [
    "ASSAULT_SUIT_CAPABILITY",
    "BLUE_MAGES_CANE_CAPABILITY",
    "CONFORMER_SHURIKEN_CAPABILITY",
    "DANCERS_CHAKRAMS_CAPABILITY",
    "EQUIP_BASE_DEPENDENCIES",
    "EquipTokenCardSpec",
    "FAMILY_ID",
    "FAMILY_SPECS",
    "JOB_SELECT_BASE_DEPENDENCIES",
    "JOB_SELECT_TOKEN_PROFILE",
    "PLANISPHERE_CAPABILITY",
    "PSYCHIC_PAPER_CAPABILITY",
    "can_equip_target",
    "canonical_state_hash",
    "choose_psychic_paper_identity",
    "conditional_legendary_equip_cost",
    "evaluate_assault_suit_static",
    "evaluate_assault_suit_upkeep_trigger",
    "evaluate_blue_mages_cane_attack",
    "evaluate_blue_mages_cane_static",
    "evaluate_conformer_shuriken_attack",
    "evaluate_dancers_chakrams_static",
    "evaluate_planisphere_static",
    "evaluate_planisphere_trigger",
    "evaluate_psychic_paper_static",
    "get_family_spec",
    "project_equip_token_public_state",
    "validate_family_equip_owners",
]

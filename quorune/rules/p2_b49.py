"""Shared-mechanic helpers for the ``p2-b49`` batch.

Cards covered:
- Abandoned Sarcophagus (cast cycling spells from graveyard; exile non-cycled cycling cards)
- Aberrant Return (reanimate 1-3 target creature cards from graveyards with an additional -1/-1 counter)
- Abstract Performance (face-down/face-up 4+4 piles, opponent chooses graveyard pile, free cast from other)
- Ace's Baseball Bat (Equipment +3/+0, attacking first strike & Dalek lure, equip legendary {1} / {3})
- Ace, Fearless Rebel (Nitro-9 optional artifact sac reflexive +1/+1 & fight; Doctor's companion)
- Acolyte Hybrid (Heavy Rock Cutter attack trigger destroy up to 1 artifact, controller draws if destroyed)
- Acorn Catapult ({1}, {T}: 1 damage to any target; original target/controller creates 1/1 Squirrel)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "p2-b49"

FAMILY_CARDS = (
    "Abandoned Sarcophagus",
    "Aberrant Return",
    "Abstract Performance",
    "Ace's Baseball Bat",
    "Ace, Fearless Rebel",
    "Acolyte Hybrid",
    "Acorn Catapult",
)

ACORN_SQUIRREL_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Squirrel",
    "characteristics": {
        "type_line": "Token Creature — Squirrel",
        "power": "1",
        "toughness": "1",
        "colors": ["G"],
        "keywords": [],
    },
}


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _non_empty_str(value: Any, field: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _is_cycling_keyword(keyword: str) -> bool:
    """Return True if ``keyword`` is cycling or a cycling variant (e.g. Wizardcycling)."""
    norm = keyword.strip().casefold()
    if not norm:
        return False
    return norm == "cycling" or norm.endswith("cycling")


# ---------------------------------------------------------------------------
# 1. Abandoned Sarcophagus ({3} Artifact)
# ---------------------------------------------------------------------------


def has_cycling_ability(card: Mapping[str, Any], *, effective: bool = False) -> bool:
    """Return True if ``card`` has cycling or any cycling variant.

    When ``effective`` is True (e.g. a permanent leaving the battlefield),
    ``lost_cycling`` or ``effective_keywords`` overrides printed cycling.
    """
    if effective and card.get("lost_cycling", False):
        return False
    if effective and "effective_keywords" in card:
        keywords = card["effective_keywords"]
    else:
        keywords = card.get("keywords", ())
    if isinstance(keywords, str):
        keywords = (keywords,)
    if any(isinstance(k, str) and _is_cycling_keyword(k) for k in keywords):
        return True
    if not effective and (card.get("has_cycling", False) or card.get("cycling_variant")):
        return True
    return False


def can_cast_from_graveyard_via_sarcophagus(
    card: Mapping[str, Any],
    *,
    controller: str,
    owner: str,
    is_stack_empty: bool = True,
    is_active_turn: bool = True,
    is_main_phase: bool = True,
) -> dict[str, Any]:
    """Check whether ``controller`` may cast ``card`` from graveyard via Abandoned Sarcophagus.

    Grants permission only to *cast* spells with a cycling ability (or cycling
    variant) from your own graveyard — never to activate cycling from the graveyard
    or play lands.
    """
    _non_empty_str(controller, "controller")
    _non_empty_str(owner, "owner")

    if owner != controller:
        return {"can_cast": False, "reason": "not_own_graveyard", "can_cycle_from_graveyard": False}
    if card.get("zone", "graveyard") != "graveyard":
        return {"can_cast": False, "reason": "not_in_graveyard", "can_cycle_from_graveyard": False}
    if card.get("is_land", False) or "land" in str(card.get("type_line", "")).casefold().split():
        return {"can_cast": False, "reason": "lands_cannot_be_cast", "can_cycle_from_graveyard": False}
    if not has_cycling_ability(card, effective=False):
        return {"can_cast": False, "reason": "no_cycling_ability", "can_cycle_from_graveyard": False}

    type_line = str(card.get("type_line", "")).casefold()
    keywords = [str(k).casefold() for k in card.get("keywords", ()) if isinstance(k, str)]
    is_instant_speed = (
        bool(card.get("is_instant", False))
        or "instant" in type_line.split()
        or "flash" in keywords
    )
    if not is_instant_speed and not (is_active_turn and is_main_phase and is_stack_empty):
        return {
            "can_cast": False,
            "reason": "sorcery_speed_timing_required",
            "can_cycle_from_graveyard": False,
        }

    return {
        "can_cast": True,
        "reason": "allowed",
        "is_instant_speed": is_instant_speed,
        "can_cycle_from_graveyard": False,
    }


def sarcophagus_graveyard_replacement(
    card: Mapping[str, Any],
    *,
    controller: str,
    owner: str,
    from_zone: str,
    was_cycled: bool = False,
) -> dict[str, Any]:
    """Evaluate Abandoned Sarcophagus's replacement effect on entering a graveyard.

    Tokens go to the graveyard before ceasing to exist (never exiled).
    Nontoken permanents that lost cycling while on the battlefield go to the graveyard.
    Cards discarded to activate cycling (or a cycling variant) go to the graveyard.
    """
    _non_empty_str(controller, "controller")
    _non_empty_str(owner, "owner")
    zone = _non_empty_str(from_zone, "from_zone").strip().casefold()

    if owner != controller:
        return {"destination": "graveyard", "replaced": False, "reason": "opponent_graveyard"}
    if card.get("is_token", False):
        return {"destination": "graveyard", "replaced": False, "reason": "token_not_a_card"}
    if was_cycled:
        return {"destination": "graveyard", "replaced": False, "reason": "was_cycled"}

    has_cycling = has_cycling_ability(card, effective=(zone == "battlefield"))
    if not has_cycling:
        reason = "lost_cycling_on_battlefield" if zone == "battlefield" and card.get("lost_cycling") else "no_cycling_ability"
        return {"destination": "graveyard", "replaced": False, "reason": reason}

    return {"destination": "exile", "replaced": True, "reason": "not_cycled"}


# ---------------------------------------------------------------------------
# 2. Aberrant Return ({4}{B}{B} Sorcery)
# ---------------------------------------------------------------------------


def validate_aberrant_return_targets(targets: Sequence[Mapping[str, Any]]) -> tuple[dict[str, Any], ...]:
    """Validate 1, 2, or 3 distinct creature cards in graveyards for Aberrant Return."""
    if not (1 <= len(targets) <= 3):
        raise ValueError("Aberrant Return requires 1, 2, or 3 target creature cards")
    seen_refs: set[str] = set()
    validated: list[dict[str, Any]] = []
    for target in targets:
        ref = _non_empty_str(target.get("ref"), "target.ref")
        if ref in seen_refs:
            raise ValueError(f"Duplicate target ref {ref!r}")
        if target.get("is_token", False):
            raise ValueError(f"Target {ref!r} is a token, not a creature card")
        if str(target.get("zone", "")).strip().casefold() != "graveyard":
            raise ValueError(f"Target {ref!r} must be in a graveyard")
        if not target.get("is_creature", False):
            raise ValueError(f"Target {ref!r} must be a creature card")
        seen_refs.add(ref)
        validated.append(dict(target))
    return tuple(validated)


def resolve_aberrant_return(
    source_ref: str,
    controller: str,
    declared_targets: Sequence[Mapping[str, Any]],
    *,
    current_graveyard_refs: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Resolve Aberrant Return, re-checking target legality on resolution."""
    _non_empty_str(source_ref, "source_ref")
    _non_empty_str(controller, "controller")
    validated = validate_aberrant_return_targets(declared_targets)

    returned: list[dict[str, Any]] = []
    illegal_refs: list[str] = []
    for target in validated:
        ref = target["ref"]
        live = current_graveyard_refs.get(ref) if current_graveyard_refs is not None else target
        if (
            live is None
            or live.get("is_token", False)
            or str(live.get("zone", "")).strip().casefold() != "graveyard"
            or not live.get("is_creature", False)
        ):
            illegal_refs.append(ref)
            continue
        base_counters = int(live.get("base_minus_one_counters", 0))
        returned.append(
            {
                "ref": ref,
                "controller": controller,
                "from_owner": live.get("owner", target.get("owner")),
                "additional_minus_one_counters": 1,
                "total_minus_one_counters": base_counters + 1,
            }
        )

    return {
        "source_ref": source_ref,
        "controller": controller,
        "fizzled": len(returned) == 0,
        "returned": returned,
        "illegal_targets": illegal_refs,
    }


# ---------------------------------------------------------------------------
# 3. Abstract Performance ({5}{U} Sorcery)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AbstractPerformanceState:
    """Closed-schema state for Abstract Performance's face-down/face-up exile piles."""

    source_ref: str
    controller: str
    chosen_opponent: str
    face_down_pile: tuple[dict[str, Any], ...]
    face_up_pile: tuple[dict[str, Any], ...]
    chosen_pile: str | None = None
    cast_card_ref: str | None = None
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("AbstractPerformanceState requires schema_version=1")
        _non_empty_str(self.source_ref, "source_ref")
        _non_empty_str(self.controller, "controller")
        _non_empty_str(self.chosen_opponent, "chosen_opponent")
        if self.chosen_opponent == self.controller:
            raise ValueError("Abstract Performance must choose an opponent, not its controller")
        if self.chosen_pile is not None and self.chosen_pile not in ("face_down", "face_up"):
            raise ValueError("chosen_pile must be 'face_down', 'face_up', or None")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_ref": self.source_ref,
            "controller": self.controller,
            "chosen_opponent": self.chosen_opponent,
            "face_down_pile": [dict(c) for c in self.face_down_pile],
            "face_up_pile": [dict(c) for c in self.face_up_pile],
            "chosen_pile": self.chosen_pile,
            "cast_card_ref": self.cast_card_ref,
        }

    @classmethod
    def from_dict(cls, value: Any) -> AbstractPerformanceState:
        expected = {
            "schema_version",
            "source_ref",
            "controller",
            "chosen_opponent",
            "face_down_pile",
            "face_up_pile",
            "chosen_pile",
            "cast_card_ref",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("AbstractPerformanceState fields are closed")
        return cls(
            schema_version=value["schema_version"],
            source_ref=value["source_ref"],
            controller=value["controller"],
            chosen_opponent=value["chosen_opponent"],
            face_down_pile=tuple(dict(c) for c in value["face_down_pile"]),
            face_up_pile=tuple(dict(c) for c in value["face_up_pile"]),
            chosen_pile=value["chosen_pile"],
            cast_card_ref=value["cast_card_ref"],
        )


def split_abstract_performance_piles(
    source_ref: str,
    controller: str,
    seats: Sequence[str],
    chosen_opponent: str,
    library_top_to_bottom: Sequence[Mapping[str, Any]],
) -> AbstractPerformanceState:
    """Split the top up to 8 library cards into face-down (first 4) and face-up (next 4) piles."""
    if controller not in seats:
        raise ValueError(f"Unknown controller {controller!r}")
    if chosen_opponent not in seats:
        raise ValueError(f"Unknown chosen_opponent {chosen_opponent!r}")
    if chosen_opponent == controller:
        raise ValueError("Abstract Performance must choose an opponent, not its controller")

    face_down = tuple(dict(c) for c in library_top_to_bottom[:4])
    face_up = tuple(dict(c) for c in library_top_to_bottom[4:8])
    return AbstractPerformanceState(
        source_ref=source_ref,
        controller=controller,
        chosen_opponent=chosen_opponent,
        face_down_pile=face_down,
        face_up_pile=face_up,
    )


def abstract_performance_public_view(state: AbstractPerformanceState, viewer: str) -> dict[str, Any]:
    """Return a privacy-respecting view of Abstract Performance's piles for ``viewer``.

    Before a pile is chosen, no player (not even the controller) may look at
    the face-down pile. After a pile is chosen, the graveyard pile is public
    (face-up), and only the controller may look at the other pile if it was
    originally face-down.
    """
    _non_empty_str(viewer, "viewer")
    can_see_face_down = (
        state.chosen_pile == "face_down"
        or (state.chosen_pile == "face_up" and viewer == state.controller)
    )
    return {
        "source_ref": state.source_ref,
        "controller": state.controller,
        "chosen_opponent": state.chosen_opponent,
        "chosen_pile": state.chosen_pile,
        "face_down_count": len(state.face_down_pile),
        "face_down_cards": [dict(c) for c in state.face_down_pile] if can_see_face_down else None,
        "face_up_count": len(state.face_up_pile),
        "face_up_cards": [dict(c) for c in state.face_up_pile],
    }


def resolve_abstract_performance(
    state: AbstractPerformanceState,
    *,
    chosen_pile: str,
    cast_card_ref: str | None = None,
    choose_alternative_cost: bool = False,
    chosen_x: int = 0,
    mandatory_additional_cost_paid: bool = True,
) -> dict[str, Any]:
    """Resolve opponent pile choice, graveyard move, optional free cast, and rest to hand."""
    if chosen_pile not in ("face_down", "face_up"):
        raise ValueError("chosen_pile must be 'face_down' or 'face_up'")

    graveyard_pile = state.face_down_pile if chosen_pile == "face_down" else state.face_up_pile
    kept_pile = state.face_up_pile if chosen_pile == "face_down" else state.face_down_pile

    cast_card: dict[str, Any] | None = None
    if cast_card_ref is not None:
        if choose_alternative_cost:
            raise ValueError("Cannot choose an alternative cost when casting without paying mana cost")
        if chosen_x != 0:
            raise ValueError("X must be 0 when casting without paying mana cost")
        if not mandatory_additional_cost_paid:
            raise ValueError("Mandatory additional costs must be paid to cast the spell")
        matches = [c for c in kept_pile if c.get("ref") == cast_card_ref]
        if not matches:
            raise ValueError(f"Card {cast_card_ref!r} is not in the kept pile")
        candidate = matches[0]
        if candidate.get("is_land", False) or "land" in str(candidate.get("type_line", "")).casefold().split():
            raise ValueError(f"Land card {cast_card_ref!r} cannot be cast")
        cast_card = dict(candidate)

    hand_cards = [dict(c) for c in kept_pile if c.get("ref") != cast_card_ref]
    updated_state = AbstractPerformanceState(
        source_ref=state.source_ref,
        controller=state.controller,
        chosen_opponent=state.chosen_opponent,
        face_down_pile=state.face_down_pile,
        face_up_pile=state.face_up_pile,
        chosen_pile=chosen_pile,
        cast_card_ref=cast_card_ref,
    )
    return {
        "source_ref": state.source_ref,
        "controller": state.controller,
        "chosen_opponent": state.chosen_opponent,
        "chosen_pile": chosen_pile,
        "graveyard_cards": [dict(c) for c in graveyard_pile],
        "cast_card": cast_card,
        "cast_without_paying_mana_cost": cast_card is not None,
        "ignores_type_timing": cast_card is not None,
        "resolves_while_source_on_stack": cast_card is not None,
        "hand_cards": hand_cards,
        "state": updated_state.to_dict(),
    }


# ---------------------------------------------------------------------------
# 4. Ace's Baseball Bat ({2} Legendary Artifact — Equipment)
# ---------------------------------------------------------------------------


def aces_bat_equip_cost(target_creature: Mapping[str, Any]) -> str:
    """Return '{1}' for legendary creatures, else '{3}'."""
    is_legendary = (
        bool(target_creature.get("is_legendary", False))
        or "legendary" in str(target_creature.get("type_line", "")).casefold().split()
    )
    return "{1}" if is_legendary else "{3}"


def aces_bat_stats_and_keywords(
    base_power: int,
    base_toughness: int,
    *,
    is_equipped: bool,
    is_attacking: bool,
) -> dict[str, Any]:
    """Compute equipped power/toughness and attacking-only abilities for Ace's Baseball Bat."""
    if not is_equipped:
        return {
            "power": base_power,
            "toughness": base_toughness,
            "granted_keywords": (),
            "requires_dalek_blocker": False,
        }
    return {
        "power": base_power + 3,
        "toughness": base_toughness,
        "granted_keywords": ("first strike",) if is_attacking else (),
        "requires_dalek_blocker": bool(is_attacking),
    }


def _is_able_dalek_blocker(creature: Mapping[str, Any]) -> bool:
    subtypes = {str(s).strip().casefold() for s in creature.get("subtypes", ()) if isinstance(s, str)}
    is_dalek = bool(creature.get("is_dalek", False)) or "dalek" in subtypes
    if not is_dalek:
        return False
    if creature.get("is_tapped", False):
        return False
    if not creature.get("can_block", True):
        return False
    if creature.get("requires_blocking_cost", False):
        return False
    return True


def validate_dalek_block_assignment(
    equipped_attacker_ref: str,
    *,
    bat_count: int = 1,
    defending_creatures: Sequence[Mapping[str, Any]],
    assigned_blockers: Iterable[str],
) -> dict[str, Any]:
    """Validate Ace's Baseball Bat's Dalek blocking requirement.

    Multiple bats on the same attacker still require only ONE able Dalek to block it.
    If every Dalek is tapped, cannot block, or requires a cost to block, none must block.
    """
    _non_empty_str(equipped_attacker_ref, "equipped_attacker_ref")
    if bat_count < 1:
        raise ValueError("bat_count must be >= 1")
    assigned_set = set(assigned_blockers)
    able_daleks = [c["ref"] for c in defending_creatures if _is_able_dalek_blocker(c)]
    required_count = 1 if able_daleks else 0
    matched_daleks = [ref for ref in able_daleks if ref in assigned_set]
    satisfied = len(matched_daleks) >= required_count
    return {
        "attacker_ref": equipped_attacker_ref,
        "bat_count": bat_count,
        "required_dalek_blockers": required_count,
        "able_dalek_refs": able_daleks,
        "blocking_dalek_refs": matched_daleks,
        "satisfied": satisfied,
    }


# ---------------------------------------------------------------------------
# 5. Ace, Fearless Rebel ({3}{G} Legendary Creature — Human Rebel, 2/2)
# ---------------------------------------------------------------------------


def is_valid_doctors_companion_partner(partner: Mapping[str, Any]) -> bool:
    """Return True iff ``partner`` is a legal second commander for Doctor's companion.

    Must be a legendary creature whose creature types are strictly Time Lord and
    Doctor with no other creature types (changelings are ineligible).
    """
    type_line = str(partner.get("type_line", "")).casefold()
    is_legendary = bool(partner.get("is_legendary", False)) or "legendary" in type_line.split()
    is_creature = bool(partner.get("is_creature", False)) or "creature" in type_line.split()
    if not (is_legendary and is_creature):
        return False
    if partner.get("has_changeling", False):
        return False
    raw_subtypes = partner.get("subtypes")
    if raw_subtypes is not None:
        subtypes = {str(s).strip().casefold() for s in raw_subtypes if isinstance(s, str) and s.strip()}
    elif "—" in type_line:
        after_dash = type_line.split("—", 1)[1].strip()
        # Handle "Time Lord" two-word subtype cleanly.
        normalized = after_dash.replace("time lord", "time_lord")
        subtypes = {tok.replace("_", " ") for tok in normalized.split()}
    else:
        return False
    return subtypes == {"time lord", "doctor"}


def resolve_ace_nitro9(
    source_ref: str,
    controller: str,
    defending_player: str,
    *,
    sacrifice_artifact_ref: str | None = None,
    target_creature: Mapping[str, Any] | None = None,
    target_is_legal_on_resolution: bool = True,
    ace_power: int = 2,
    ace_toughness: int = 2,
    ace_plus_one_counters: int = 0,
) -> dict[str, Any]:
    """Resolve Ace, Fearless Rebel's Nitro-9 attack trigger and reflexive fight ability.

    Per ruling (2023-10-13):
    - Choosing no target still puts a +1/+1 counter on Ace (no fight).
    - Choosing a target that becomes illegal before resolution fizzles the
      entire reflexive trigger: no +1/+1 counter is placed and no fight occurs.
    """
    _non_empty_str(source_ref, "source_ref")
    _non_empty_str(controller, "controller")
    _non_empty_str(defending_player, "defending_player")

    if sacrifice_artifact_ref is None:
        return {
            "source_ref": source_ref,
            "sacrificed_artifact_ref": None,
            "reflexive_triggered": False,
            "fizzled": False,
            "counter_added": False,
            "ace_counters_after": ace_plus_one_counters,
            "fought": False,
            "damage_dealt_by_ace": 0,
            "damage_dealt_to_ace": 0,
        }

    _non_empty_str(sacrifice_artifact_ref, "sacrifice_artifact_ref")

    if target_creature is not None:
        if not target_creature.get("is_creature", True):
            raise ValueError("Nitro-9 target must be a creature")
        if target_creature.get("controller") != defending_player:
            raise ValueError("Nitro-9 target must be controlled by the defending player")
        if not target_is_legal_on_resolution:
            return {
                "source_ref": source_ref,
                "sacrificed_artifact_ref": sacrifice_artifact_ref,
                "reflexive_triggered": True,
                "fizzled": True,
                "counter_added": False,
                "ace_counters_after": ace_plus_one_counters,
                "fought": False,
                "damage_dealt_by_ace": 0,
                "damage_dealt_to_ace": 0,
            }

    counters_after = ace_plus_one_counters + 1
    if target_creature is None:
        return {
            "source_ref": source_ref,
            "sacrificed_artifact_ref": sacrifice_artifact_ref,
            "reflexive_triggered": True,
            "fizzled": False,
            "counter_added": True,
            "ace_counters_after": counters_after,
            "fought": False,
            "damage_dealt_by_ace": 0,
            "damage_dealt_to_ace": 0,
        }

    ace_effective_power = max(0, ace_power + counters_after)
    target_power = max(0, int(target_creature.get("power", 0)))
    return {
        "source_ref": source_ref,
        "sacrificed_artifact_ref": sacrifice_artifact_ref,
        "reflexive_triggered": True,
        "fizzled": False,
        "counter_added": True,
        "ace_counters_after": counters_after,
        "fought": True,
        "target_ref": target_creature.get("ref"),
        "damage_dealt_by_ace": ace_effective_power,
        "damage_dealt_to_ace": target_power,
    }


# ---------------------------------------------------------------------------
# 6. Acolyte Hybrid ({2}{R} Creature — Tyranid Human, 2/2)
# ---------------------------------------------------------------------------


def resolve_acolyte_hybrid_attack(
    source_ref: str,
    *,
    target_artifact: Mapping[str, Any] | None = None,
    target_is_legal: bool = True,
    replacement_zone: str | None = None,
) -> dict[str, Any]:
    """Resolve Acolyte Hybrid's Heavy Rock Cutter attack trigger.

    Per ruling (2022-10-07):
    - Indestructible artifacts are not destroyed, so no card is drawn.
    - Artifacts destroyed but moved to a zone other than a graveyard via a
      replacement effect *were* destroyed, so their controller still draws a card.
    """
    _non_empty_str(source_ref, "source_ref")
    if target_artifact is None:
        return {
            "source_ref": source_ref,
            "fizzled": False,
            "destroyed": False,
            "destination_zone": None,
            "draw_player": None,
            "draw_count": 0,
        }
    if not target_is_legal or not target_artifact.get("is_artifact", True):
        return {
            "source_ref": source_ref,
            "fizzled": True,
            "destroyed": False,
            "destination_zone": None,
            "draw_player": None,
            "draw_count": 0,
        }
    if target_artifact.get("indestructible", False):
        return {
            "source_ref": source_ref,
            "fizzled": False,
            "destroyed": False,
            "reason": "indestructible",
            "destination_zone": "battlefield",
            "draw_player": None,
            "draw_count": 0,
        }

    artifact_controller = _non_empty_str(target_artifact.get("controller"), "target_artifact.controller")
    return {
        "source_ref": source_ref,
        "fizzled": False,
        "destroyed": True,
        "target_ref": target_artifact.get("ref"),
        "destination_zone": replacement_zone or "graveyard",
        "draw_player": artifact_controller,
        "draw_count": 1,
    }


# ---------------------------------------------------------------------------
# 7. Acorn Catapult ({4} Artifact)
# ---------------------------------------------------------------------------


def resolve_acorn_catapult(
    source_ref: str,
    *,
    target: Mapping[str, Any],
    target_is_legal: bool = True,
    damage_prevented: bool = False,
    redirected_to_ref: str | None = None,
    damage_multiplier: int = 1,
) -> dict[str, Any]:
    """Resolve Acorn Catapult's '{1}, {T}' activated ability.

    Per rulings (2011-09-22):
    - If damage is prevented or redirected, the *original* targeted player or
      original targeted permanent's controller still creates a 1/1 Squirrel token.
    - If the target is illegal on resolution, the ability fizzles and no Squirrel is created.
    """
    _non_empty_str(source_ref, "source_ref")
    target_ref = _non_empty_str(target.get("ref"), "target.ref")
    target_kind = str(target.get("kind", "")).strip().casefold()
    if target_kind not in ("player", "permanent"):
        raise ValueError("target.kind must be 'player' or 'permanent'")

    if not target_is_legal:
        return {
            "source_ref": source_ref,
            "fizzled": True,
            "damage_dealt": 0,
            "damage_recipient": None,
            "squirrel_recipient": None,
            "squirrel_count": 0,
            "token": None,
        }

    if target_kind == "player":
        squirrel_recipient = target_ref
    else:
        squirrel_recipient = _non_empty_str(target.get("controller"), "target.controller")

    damage_dealt = 0 if damage_prevented else max(0, 1 * damage_multiplier)
    damage_recipient = (redirected_to_ref or target_ref) if damage_dealt > 0 else None

    return {
        "source_ref": source_ref,
        "fizzled": False,
        "damage_dealt": damage_dealt,
        "damage_recipient": damage_recipient,
        "squirrel_recipient": squirrel_recipient,
        "squirrel_count": 1,
        "token": dict(ACORN_SQUIRREL_TOKEN_DEFINITION),
    }


__all__ = [
    "ACORN_SQUIRREL_TOKEN_DEFINITION",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "AbstractPerformanceState",
    "abstract_performance_public_view",
    "aces_bat_equip_cost",
    "aces_bat_stats_and_keywords",
    "can_cast_from_graveyard_via_sarcophagus",
    "has_cycling_ability",
    "is_valid_doctors_companion_partner",
    "resolve_aberrant_return",
    "resolve_abstract_performance",
    "resolve_ace_nitro9",
    "resolve_acolyte_hybrid_attack",
    "resolve_acorn_catapult",
    "sarcophagus_graveyard_replacement",
    "split_abstract_performance_piles",
    "state_replay_hash",
    "validate_aberrant_return_targets",
    "validate_dalek_block_assignment",
]

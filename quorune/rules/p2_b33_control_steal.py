"""Shared-mechanic helpers for the ``p2-b33-control-steal`` family.

Cards covered:
- Vedalken Humiliator (metalcraft intervening-if attack trigger, snapshot layer 6/7b)
- Confiscation Coup (energy gain + optional MV energy payment for control change)
- Disorder in the Court (exile X creatures, investigate X, delayed end-step tapped return)
- Domineering Will (target player gains control of up to 3 nonattacking creatures, untap, must block)
- Dreamborn Muse (each player's upkeep trigger, mill X = current hand size)
- Espers to Magicite (exile opponents' graveyards, reflexive target creature copy as artifact only)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "p2-b33-control-steal"

FAMILY_CARDS = (
    "Vedalken Humiliator",
    "Confiscation Coup",
    "Disorder in the Court",
    "Domineering Will",
    "Dreamborn Muse",
    "Espers to Magicite",
)

CLUE_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Clue",
    "characteristics": {
        "type_line": "Token Artifact — Clue",
        "colors": [],
        "abilities": ['{2}, Sacrifice this token: Draw a card.'],
        "keywords": [],
    },
}


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _is_creature(obj: Mapping[str, Any]) -> bool:
    if obj.get("is_creature") is True:
        return True
    types = obj.get("types")
    if isinstance(types, (list, tuple, set)) and types:
        return any(str(t).strip().casefold() == "creature" for t in types)
    type_line = str(obj.get("type_line", "")).casefold()
    return "creature" in type_line


def _is_artifact(obj: Mapping[str, Any]) -> bool:
    if obj.get("is_artifact") is True:
        return True
    types = obj.get("types")
    if isinstance(types, (list, tuple, set)) and types:
        return any(str(t).strip().casefold() == "artifact" for t in types)
    type_line = str(obj.get("type_line", "")).casefold()
    return "artifact" in type_line


def _is_on_battlefield(obj: Mapping[str, Any]) -> bool:
    zone = str(obj.get("zone", "battlefield")).strip().casefold()
    return zone == "battlefield"


# ---------------------------------------------------------------------------
# Vedalken Humiliator ({3}{U} Creature — Vedalken Wizard, 3/4)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HumiliatorEffect:
    """Snapshot continuous effect created when Vedalken Humiliator resolves."""

    source_ref: str
    controller: str
    affected_creature_ids: tuple[str, ...]
    timestamp: int
    layer_6_lose_all_abilities: bool = True
    layer_7b_base_power: int = 1
    layer_7b_base_toughness: int = 1
    duration: str = "until_end_of_turn"


def count_controlled_artifacts(
    permanents: Iterable[Mapping[str, Any]],
    controller: str,
) -> int:
    """Count artifacts currently on the battlefield controlled by ``controller``."""
    return sum(
        1
        for perm in permanents
        if _is_on_battlefield(perm)
        and perm.get("controller") == controller
        and _is_artifact(perm)
    )


def should_trigger_vedalken_humiliator(
    permanents: Iterable[Mapping[str, Any]],
    controller: str,
) -> bool:
    """Intervening-if check: trigger only if ``controller`` controls >= 3 artifacts."""
    return count_controlled_artifacts(permanents, controller) >= 3


def resolve_vedalken_humiliator(
    source_ref: str,
    controller: str,
    permanents: Iterable[Mapping[str, Any]],
    *,
    timestamp: int = 0,
) -> HumiliatorEffect | None:
    """Resolve Vedalken Humiliator's metalcraft attack trigger.

    Per rulings (2018-07-13):
    - Re-checks metalcraft (>= 3 artifacts) at resolution; if false, no effect.
    - Snapshots ALL creatures controlled by any opponent at resolution time
      (not just the defending player's).
    - Creatures entering or changing control to an opponent later are unaffected.
    - Losing artifacts or Vedalken Humiliator later does not end the effect.
    """
    snapshot = list(permanents)
    if count_controlled_artifacts(snapshot, controller) < 3:
        return None
    affected = tuple(
        str(perm["id"])
        for perm in snapshot
        if _is_on_battlefield(perm)
        and _is_creature(perm)
        and perm.get("controller") != controller
        and perm.get("controller") is not None
    )
    return HumiliatorEffect(
        source_ref=source_ref,
        controller=controller,
        affected_creature_ids=affected,
        timestamp=timestamp,
    )


def apply_humiliator_layer_pt(
    effect: HumiliatorEffect,
    creature_id: str,
    base_power: int,
    base_toughness: int,
    *,
    pt_modifiers: tuple[int, int] = (0, 0),
    counters_pt: tuple[int, int] = (0, 0),
    later_7b_override: tuple[int, int] | None = None,
) -> tuple[int, int]:
    """Compute effective P/T honoring layer 7b ordering and 7c/7d modifiers."""
    if creature_id not in effect.affected_creature_ids:
        p, t = base_power, base_toughness
    elif later_7b_override is not None:
        p, t = later_7b_override
    else:
        p, t = effect.layer_7b_base_power, effect.layer_7b_base_toughness
    return (p + pt_modifiers[0] + counters_pt[0], t + pt_modifiers[1] + counters_pt[1])


# ---------------------------------------------------------------------------
# Confiscation Coup ({3}{U}{U} Sorcery)
# ---------------------------------------------------------------------------


def is_legal_confiscation_coup_target(perm: Mapping[str, Any] | None) -> bool:
    """Legal target for Confiscation Coup is an artifact or creature on the battlefield."""
    if perm is None or not _is_on_battlefield(perm):
        return False
    return _is_artifact(perm) or _is_creature(perm)


def confiscation_coup_energy_cost(perm: Mapping[str, Any]) -> int:
    """Return the energy cost equal to the target permanent's mana value.

    Per rulings (2016-09-20):
    - Non-copy tokens have mana value 0.
    - Copy tokens use the copied object's mana value.
    - {X} in a permanent's mana cost counts as 0.
    """
    if perm.get("is_token") and not perm.get("is_copy"):
        return 0
    mv = int(perm.get("mana_value", 0))
    return max(0, mv)


def resolve_confiscation_coup(
    source_ref: str,
    caster: str,
    target: Mapping[str, Any] | None,
    *,
    starting_energy: int,
    pay_energy: bool = True,
) -> dict[str, Any]:
    """Resolve Confiscation Coup.

    Per rulings:
    - If target is illegal on resolution, fizzle (caster does NOT gain {E}{E}{E}{E}).
    - Otherwise caster gains 4 energy first, then may pay MV energy to gain control.
    - "If you do" (not reflexive): no priority window between payment and control change.
    - MV 0 allows paying 0 energy and gaining control.
    """
    if starting_energy < 0:
        raise ValueError("starting_energy must be non-negative")
    if not is_legal_confiscation_coup_target(target):
        return {
            "source_ref": source_ref,
            "fizzled": True,
            "energy_gained": 0,
            "energy_paid": 0,
            "ending_energy": starting_energy,
            "gained_control": False,
            "target_id": None if target is None else target.get("id"),
            "new_controller": None,
            "reflexive": False,
        }

    assert target is not None
    energy_after_gain = starting_energy + 4
    cost = confiscation_coup_energy_cost(target)
    can_pay = energy_after_gain >= cost
    did_pay = bool(pay_energy and can_pay)
    paid = cost if did_pay else 0
    return {
        "source_ref": source_ref,
        "fizzled": False,
        "energy_gained": 4,
        "energy_paid": paid,
        "ending_energy": energy_after_gain - paid,
        "gained_control": did_pay,
        "target_id": target["id"],
        "new_controller": caster if did_pay else target.get("controller"),
        "owner": target.get("owner"),
        "control_duration": "indefinite" if did_pay else None,
        "reflexive": False,
    }


def handle_multiplayer_departure_control(
    owner: str,
    controller: str,
    departing_player: str,
) -> str:
    """Apply multiplayer leave-game semantics for Confiscation Coup's control change.

    - If the permanent's owner leaves, it leaves the game with them (returns ``"leaves_game"``).
    - If the thief leaves before the owner, the control-change ends (returns ``"revert_to_owner"``).
    """
    if departing_player == owner:
        return "leaves_game"
    if departing_player == controller:
        return "revert_to_owner"
    return "unchanged"


# ---------------------------------------------------------------------------
# Disorder in the Court ({X}{W}{U} Instant)
# ---------------------------------------------------------------------------


def validate_disorder_targets(x_value: int, targets: Sequence[Mapping[str, Any]]) -> tuple[bool, str | None]:
    """Validate announced targets for Disorder in the Court."""
    if x_value < 0:
        return (False, "negative_x")
    if len(targets) != x_value:
        return (False, "target_count_mismatch")
    seen_ids: set[Any] = set()
    for t in targets:
        tid = t.get("id")
        if tid in seen_ids:
            return (False, "duplicate_target")
        seen_ids.add(tid)
        if not (_is_on_battlefield(t) and _is_creature(t)):
            return (False, "illegal_target")
    return (True, None)


def resolve_disorder_in_the_court(
    source_ref: str,
    caster: str,
    x_value: int,
    targets: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Disorder in the Court.

    - If X > 0 and all targets became illegal, spell fizzles (0 exiled, 0 Clues).
    - If at least one target remains legal (or X == 0), exile legal targets,
      create X Clue tokens, and schedule a delayed trigger to return exiled
      nontoken cards tapped under their owners' control at the next end step.
    """
    if x_value < 0:
        raise ValueError("x_value must be non-negative")
    legal = [t for t in targets if _is_on_battlefield(t) and _is_creature(t)]
    if x_value > 0 and not legal:
        return {
            "source_ref": source_ref,
            "fizzled": True,
            "exiled_ids": (),
            "return_at_end_step": (),
            "clues_created": 0,
            "clue_token": None,
        }
    exiled_ids = tuple(str(t["id"]) for t in legal)
    return_entries = tuple(
        {
            "id": str(t["id"]),
            "owner": t["owner"],
            "enters_tapped": True,
        }
        for t in legal
        if not t.get("is_token", False)
    )
    return {
        "source_ref": source_ref,
        "fizzled": False,
        "exiled_ids": exiled_ids,
        "return_at_end_step": return_entries,
        "clues_created": x_value,
        "clue_controller": caster,
        "clue_token": dict(CLUE_TOKEN_DEFINITION) if x_value > 0 else None,
        "delayed_trigger": "beginning_of_next_end_step" if return_entries else None,
    }


def resolve_disorder_end_step_return(
    return_entries: Sequence[Mapping[str, Any]],
    currently_exiled_ids: Iterable[str],
) -> list[dict[str, Any]]:
    """Return still-exiled nontoken cards tapped under their owners' control."""
    exiled_set = set(currently_exiled_ids)
    return [
        {
            "id": str(entry["id"]),
            "zone": "battlefield",
            "controller": entry["owner"],
            "owner": entry["owner"],
            "tapped": True,
        }
        for entry in return_entries
        if str(entry["id"]) in exiled_set
    ]


# ---------------------------------------------------------------------------
# Domineering Will ({3}{U} Instant)
# ---------------------------------------------------------------------------


def is_legal_domineering_creature_target(perm: Mapping[str, Any] | None) -> bool:
    """Legal creature target is a nonattacking creature on the battlefield."""
    if perm is None or not _is_on_battlefield(perm):
        return False
    return _is_creature(perm) and not bool(perm.get("attacking", False))


def resolve_domineering_will(
    source_ref: str,
    target_player: str | None,
    target_creatures: Sequence[Mapping[str, Any]],
    *,
    target_player_legal: bool = True,
) -> dict[str, Any]:
    """Resolve Domineering Will.

    - Up to 3 target nonattacking creatures.
    - Revalidates target player and creatures on resolution.
    - Affected creatures change control until end of turn, untap, and must block
      this turn if able. Does NOT grant haste.
    """
    if len(target_creatures) > 3:
        raise ValueError("Domineering Will targets at most 3 creatures")
    seen: set[Any] = set()
    for c in target_creatures:
        cid = c.get("id")
        if cid in seen:
            raise ValueError(f"Duplicate target creature id: {cid!r}")
        seen.add(cid)

    if not target_player_legal or target_player is None:
        return {
            "source_ref": source_ref,
            "fizzled": True,
            "new_controller": None,
            "affected_creature_ids": (),
            "grants_haste": False,
            "duration": None,
            "must_block_ids": (),
            "untapped_ids": (),
        }

    legal = [c for c in target_creatures if is_legal_domineering_creature_target(c)]
    affected_ids = tuple(str(c["id"]) for c in legal)
    return {
        "source_ref": source_ref,
        "fizzled": False,
        "new_controller": target_player,
        "affected_creature_ids": affected_ids,
        "untapped_ids": affected_ids,
        "must_block_ids": affected_ids,
        "grants_haste": False,
        "duration": "until_end_of_turn",
    }


def can_be_forced_to_block(
    creature: Mapping[str, Any],
    *,
    attackers_targeting_controller_or_pw: int,
    has_blocking_cost: bool = False,
) -> bool:
    """Return True if a creature affected by Domineering Will is able to block.

    Per ruling (2014-11-07): tapped creatures, creatures that can't block,
    creatures facing no attackers against their controller/planeswalkers, or
    creatures with a cost to block are not forced to block.
    """
    if creature.get("tapped", False):
        return False
    if creature.get("cant_block", False):
        return False
    if attackers_targeting_controller_or_pw <= 0:
        return False
    if has_blocking_cost:
        return False
    return True


# ---------------------------------------------------------------------------
# Dreamborn Muse ({2}{U}{U} Creature — Spirit, 2/2)
# ---------------------------------------------------------------------------


def resolve_dreamborn_muse_upkeep(
    source_ref: str,
    active_player: str,
    hand_size: int,
    library: Sequence[str],
) -> dict[str, Any]:
    """Resolve Dreamborn Muse's upkeep trigger for ``active_player``.

    Mills X cards where X is ``active_player``'s hand size at resolution.
    Milling more than the library size mills the remainder without causing a loss.
    """
    if hand_size < 0:
        raise ValueError("hand_size must be non-negative")
    mill_count = min(hand_size, len(library))
    milled = tuple(library[:mill_count])
    remaining = tuple(library[mill_count:])
    return {
        "source_ref": source_ref,
        "player": active_player,
        "requested_mill": hand_size,
        "actual_mill": mill_count,
        "milled_cards": milled,
        "remaining_library": remaining,
        "causes_empty_library_loss": False,
    }


# ---------------------------------------------------------------------------
# Espers to Magicite ({3}{B} Instant)
# ---------------------------------------------------------------------------


def resolve_espers_to_magicite_exile(
    source_ref: str,
    caster: str,
    graveyards: Mapping[str, Sequence[Mapping[str, Any]]],
) -> dict[str, Any]:
    """Step 1: Exile each opponent's graveyard (caster's graveyard is untouched)."""
    exiled: list[dict[str, Any]] = []
    remaining_graveyards: dict[str, list[dict[str, Any]]] = {}
    for seat, cards in graveyards.items():
        if seat == caster:
            remaining_graveyards[seat] = [dict(c) for c in cards]
        else:
            remaining_graveyards[seat] = []
            for card in cards:
                entry = dict(card)
                entry["owner"] = entry.get("owner", seat)
                entry["exiled_by"] = source_ref
                exiled.append(entry)
    return {
        "source_ref": source_ref,
        "caster": caster,
        "exiled_cards": tuple(exiled),
        "remaining_graveyards": remaining_graveyards,
        "reflexive_trigger_pending": True,
    }


def resolve_espers_to_magicite_reflexive(
    source_ref: str,
    caster: str,
    exiled_cards: Sequence[Mapping[str, Any]],
    target_card_id: str | None,
) -> dict[str, Any]:
    """Step 2: Resolve the reflexive trigger targeting up to one exiled creature card.

    Per rulings (2025-06-06):
    - May choose no target (``target_card_id is None``).
    - Target must be a creature card exiled by the first step.
    - Token copies printed values (X in mana cost is 0), EXCEPT its card types
      are strictly ``("Artifact",)`` (losing Creature and all other card types).
    - This type override is a copiable value.
    - Copied ETB / "as enters" / "enters with" abilities still apply.
    """
    if target_card_id is None:
        return {
            "source_ref": source_ref,
            "caster": caster,
            "token_created": False,
            "token": None,
            "fizzled": False,
        }

    chosen = next(
        (
            c
            for c in exiled_cards
            if str(c.get("id")) == str(target_card_id)
            and c.get("exiled_by") == source_ref
            and _is_creature(c)
        ),
        None,
    )
    if chosen is None:
        return {
            "source_ref": source_ref,
            "caster": caster,
            "token_created": False,
            "token": None,
            "fizzled": True,
        }

    # CR 205.3d: a permanent that becomes an artifact and loses all other card types
    # loses subtypes not associated with the Artifact type (e.g. creature subtypes).
    artifact_subtypes = tuple(
        chosen.get("artifact_subtypes", ())
        if "artifact_subtypes" in chosen
        else ()
    )
    supertypes = tuple(chosen.get("supertypes", ()))
    type_line = " ".join((*supertypes, "Token", "Artifact"))
    token = {
        "name": chosen.get("name"),
        "controller": caster,
        "is_token": True,
        "mana_cost": chosen.get("mana_cost", ""),
        "mana_value": max(0, int(chosen.get("mana_value", 0))),
        "types": ("Artifact",),
        "subtypes": artifact_subtypes,
        "supertypes": supertypes,
        "type_line": type_line,
        "colors": list(chosen.get("colors", ())),
        "abilities": list(chosen.get("abilities", ())),
        "keywords": list(chosen.get("keywords", ())),
        "copiable_type_override": ("Artifact",),
        "copies_prior_state": False,
        "copies_etb_abilities": True,
    }
    return {
        "source_ref": source_ref,
        "caster": caster,
        "token_created": True,
        "token": token,
        "fizzled": False,
    }

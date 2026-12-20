"""Isolated P2 shared-mechanic module for combat declaration & strike-step triggers.

Family ``p2-combat-decl`` covers six cards without modifying existing
``attack*.py``, ``block*.py``, ``engine.py``, ``oracle_ir.py``, or
``casting/commit.py`` modules:

1. Goblin Spymaster (ec08df88-3c13-4940-a090-0c502b9b12f1)
   - First strike (CR 702.7 / 510.4 via ``quorune.combat``)
   - End-step trigger on each opponent's end step creating a 1/1 red Goblin
     token with "Creatures you control attack each combat if able." (CR 508.1d)
2. Odric, Master Tactician (ade898df-14a5-460b-94f6-1f3f74d3ff95)
   - First strike (CR 702.7 / 510.4 via ``quorune.combat``)
   - Declare-attackers trigger when Odric and >= 3 other creatures are declared
     attacking together, delegating blocker choice for that combat only
     without adding a forced-block requirement (CR 509.1)
3. Sabin, Master Monk (7234bbf8-b962-4515-bedf-68d111c6137e)
   - Double strike (CR 702.4 / 510.4 via ``quorune.combat``)
   - Blitz—{2}{R}{R}, Discard a card (CR 702.152a): haste, "When this creature
     dies, draw a card.", and delayed next-end-step sacrifice if still present
   - Graveyard cast permission strictly via Blitz (never regular {4}{R})
4. Daxos of Meletis (4cf10cb6-b082-4c0d-89e9-43cd39716201)
   - Power >= 3 blocker evasion (CR 509.1b; dynamic at block declaration only)
   - Combat-damage-to-player trigger: exile top card of damaged player's
     library, gain life equal to its mana value, grant until-EOT cast
     permission (non-land, normal timing, spend mana as any color)
5. Jeskai Infiltrator (39b359c1-48b8-43a7-b972-54764eadd2c7)
   - Solo-attacker evasion ("as long as you control no other creatures")
   - Combat-damage-to-player trigger: exile self (if non-token on battlefield)
     and top card of controller's library into a face-down pile, deterministically
     shuffle, and manifest each card with strict owner/identity privacy
6. Locke, Treasure Hunter (a800bec4-bacc-43f9-a773-dd795959935b)
   - Greater-power blocker evasion (CR 509.1b; dynamic at block declaration only)
   - Mug attack trigger: each active player mills 1 in APNAP order; if >= 1
     land card was milled, create exactly 1 Treasure token; until EOT
     controller may cast at most 1 spell from among the milled cards
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
import hashlib
import json
import random
from typing import Any

from ..combat import (
    DOUBLE_STRIKE,
    FIRST_STRIKE,
    assigns_in_damage_step,
    first_strike_step_required,
    normalized_keywords,
    ordinary_second_step_combatants,
)
from ..combat_constraints import DeclarationRequirement
from ..errors import GameRuleError
from ..manifest import (
    CLOAK_MARKER,
    MANIFEST_MARKER,
    library_face_down_annotations,
    manifest_characteristics,
)

# ---------------------------------------------------------------------------
# Family / Card Metadata Constants
# ---------------------------------------------------------------------------

FAMILY_ID = "p2-combat-decl"

GOBLIN_SPYMASTER_ORACLE_ID = "ec08df88-3c13-4940-a090-0c502b9b12f1"
ODRIC_MASTER_TACTICIAN_ORACLE_ID = "ade898df-14a5-460b-94f6-1f3f74d3ff95"
SABIN_MASTER_MONK_ORACLE_ID = "7234bbf8-b962-4515-bedf-68d111c6137e"
DAXOS_OF_MELETIS_ORACLE_ID = "4cf10cb6-b082-4c0d-89e9-43cd39716201"
JESKAI_INFILTRATOR_ORACLE_ID = "39b359c1-48b8-43a7-b972-54764eadd2c7"
LOCKE_TREASURE_HUNTER_ORACLE_ID = "a800bec4-bacc-43f9-a773-dd795959935b"

CAPABILITY_GOBLIN_SPYMASTER = "combat.declaration.opponent_forced_attack_token_end_step"
CAPABILITY_ODRIC_BLOCK_CHOICE = "combat.declaration.attacker_chooses_blockers_on_four_attackers"
CAPABILITY_SABIN_BLITZ_GY = "casting.alternative_cost.blitz_discard_from_graveyard"
CAPABILITY_DAXOS_HIT_EXILE = "combat.damage.player_exile_lifegain_any_color_cast"
CAPABILITY_JESKAI_MANIFEST_PILE = "combat.damage.player_exile_shuffle_manifest_pile"
CAPABILITY_LOCKE_MUG = "combat.attack.mug_mill_treasure_single_graveyard_cast"

FAMILY_ORACLE_IDS: dict[str, str] = {
    "Goblin Spymaster": GOBLIN_SPYMASTER_ORACLE_ID,
    "Odric, Master Tactician": ODRIC_MASTER_TACTICIAN_ORACLE_ID,
    "Sabin, Master Monk": SABIN_MASTER_MONK_ORACLE_ID,
    "Daxos of Meletis": DAXOS_OF_MELETIS_ORACLE_ID,
    "Jeskai Infiltrator": JESKAI_INFILTRATOR_ORACLE_ID,
    "Locke, Treasure Hunter": LOCKE_TREASURE_HUNTER_ORACLE_ID,
}

GOBLIN_SPYMASTER_TOKEN_NAME = "Goblin"
GOBLIN_SPYMASTER_TOKEN_TEXT = "Creatures you control attack each combat if able."
TREASURE_TOKEN_PROFILE = "tap_sac_any_color_mana_v1"

SABIN_REGULAR_COST = "{4}{R}"
SABIN_BLITZ_COST = "{2}{R}{R}"
SABIN_BLITZ_DISCARD_COUNT = 1

ODRIC_OTHER_ATTACKERS_MIN = 3
DAXOS_BLOCKER_POWER_CEILING = 2  # power 3 or greater cannot block Daxos

# ---------------------------------------------------------------------------
# Canonical Serialization & Replay Hashing
# ---------------------------------------------------------------------------


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def replay_digest(events: Sequence[Mapping[str, Any]], state_snapshot: Mapping[str, Any]) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    payload = _canonical_json({"events": list(events), "state": dict(state_snapshot)})
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _apnap_order(active_seats: Sequence[str], active_player: str, eliminated: Iterable[str] = ()) -> tuple[str, ...]:
    """Return active non-eliminated seats starting at ``active_player`` in turn order."""
    elim = set(eliminated)
    seats = [s for s in active_seats if s not in elim]
    if not seats:
        return ()
    if active_player not in seats:
        return tuple(seats)
    idx = seats.index(active_player)
    return tuple(seats[idx:] + seats[:idx])


def _are_opponents(seat_a: str, seat_b: str, teams: Mapping[str, str] | None = None) -> bool:
    if seat_a == seat_b:
        return False
    if teams is None:
        return True
    team_a = teams.get(seat_a)
    team_b = teams.get(seat_b)
    if team_a is not None and team_b is not None:
        return team_a != team_b
    return True


# ---------------------------------------------------------------------------
# Lightweight Card / Combat State Records
# ---------------------------------------------------------------------------


@dataclass
class CardSnapshot:
    """Minimal self-contained card/permanent snapshot for isolated rules execution."""

    object_id: str
    logical_object_id: str
    name: str
    oracle_id: str
    owner: str
    controller: str
    zone: str
    type_line: str
    mana_cost: str = ""
    mana_value: int = 0
    power: int = 0
    toughness: int = 0
    keywords: tuple[str, ...] = ()
    colors: tuple[str, ...] = ()
    is_token: bool = False
    tapped: bool = False
    summoning_sick: bool = False
    phased_out: bool = False
    cant_attack: bool = False
    cant_block: bool = False
    has_defender: bool = False
    attack_cost_required: bool = False
    block_cost_required: bool = False
    max_block_capacity: int = 1
    face_down: bool = False
    annotations: dict[str, Any] = field(default_factory=dict)
    entered_order: int = 0
    oracle_text: str = ""
    is_copy: bool = False
    capabilities: frozenset[str] = field(default_factory=frozenset)

    def has_capability(self, capability: str) -> bool:
        if capability in self.capabilities:
            return True
        declared = self.annotations.get("semantic_capabilities")
        return isinstance(declared, (tuple, list, set, frozenset)) and capability in declared

    def is_creature(self) -> bool:
        if self.face_down:
            return True
        return "creature" in self.type_line.casefold().split("—")[0].split()

    def is_land(self) -> bool:
        if self.face_down:
            return False
        return "land" in self.type_line.casefold().split("—")[0].split()

    def is_instant_or_sorcery(self) -> bool:
        front = self.type_line.casefold().split("—")[0].split()
        return "instant" in front or "sorcery" in front

    def normalized_kws(self) -> frozenset[str]:
        if self.face_down:
            return frozenset()
        return normalized_keywords(self.keywords)

    def effective_power(self) -> int:
        return 2 if self.face_down else self.power

    def effective_toughness(self) -> int:
        return 2 if self.face_down else self.toughness

    def effective_name(self) -> str:
        return "" if self.face_down else self.name

    def effective_type_line(self) -> str:
        return "Creature" if self.face_down else self.type_line

    def effective_mana_value(self) -> int:
        return 0 if self.face_down else self.mana_value

    def effective_colors(self) -> tuple[str, ...]:
        return () if self.face_down else self.colors

    def has_keyword(self, kw: str) -> bool:
        return kw.casefold() in self.normalized_kws()

    def public_summary(self) -> dict[str, Any]:
        """Privacy-safe public snapshot (hides face-down card identities)."""
        if self.face_down:
            return {
                "object_id": self.object_id,
                "owner": self.owner,
                "controller": self.controller,
                "zone": self.zone,
                "face_down": True,
                "power": 2,
                "toughness": 2,
                "colors": [],
                "type_line": "Creature",
                "name": "",
                "mana_value": 0,
                "manifested": MANIFEST_MARKER in self.annotations,
                "cloaked": CLOAK_MARKER in self.annotations,
                "entered_order": self.entered_order,
                "tapped": self.tapped,
            }
        return {
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
            "name": self.name,
            "oracle_id": self.oracle_id,
            "owner": self.owner,
            "controller": self.controller,
            "zone": self.zone,
            "face_down": False,
            "power": self.power,
            "toughness": self.toughness,
            "colors": list(self.colors),
            "type_line": self.type_line,
            "mana_value": self.mana_value,
            "keywords": sorted(self.normalized_kws()),
            "is_token": self.is_token,
            "tapped": self.tapped,
        }


# ---------------------------------------------------------------------------
# Shared Strike-Step Resolution (CR 510.4 / First Strike / Double Strike)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StrikeStepPlan:
    """Participant split for combat damage steps reusing ``quorune.combat``."""

    first_strike_step_needed: bool
    first_step_attackers: tuple[str, ...]
    second_step_attackers: tuple[str, ...]
    ordinary_second_step_snapshot: frozenset[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "first_strike_step_needed": self.first_strike_step_needed,
            "first_step_attackers": list(self.first_step_attackers),
            "second_step_attackers": list(self.second_step_attackers),
            "ordinary_second_step_snapshot": sorted(self.ordinary_second_step_snapshot),
        }


def plan_strike_steps(
    combatants: Sequence[CardSnapshot],
    *,
    mid_combat_keywords: Mapping[str, frozenset[str]] | None = None,
) -> StrikeStepPlan:
    """Compute CR 510.4 first-strike and regular-strike participants.

    Uses ``quorune.combat`` directly so Goblin Spymaster (first strike),
    Odric (first strike), and Sabin (double strike) obey exact CR 510.4
    semantics including mid-step double-strike gain/loss.
    """
    kw_map = {c.object_id: c.normalized_kws() for c in combatants}
    need_first = first_strike_step_required(kw_map)
    ordinary = ordinary_second_step_combatants(kw_map)
    step1 = tuple(
        sorted(
            oid
            for oid, kws in kw_map.items()
            if assigns_in_damage_step(
                object_id=oid,
                current_keywords=kws,
                step_index=0,
                first_strike_step=need_first,
                ordinary_second_step=ordinary,
            )
        )
    )
    if not need_first:
        return StrikeStepPlan(
            first_strike_step_needed=False,
            first_step_attackers=step1,
            second_step_attackers=(),
            ordinary_second_step_snapshot=ordinary,
        )
    step2_kw_map = mid_combat_keywords if mid_combat_keywords is not None else kw_map
    step2 = tuple(
        sorted(
            oid
            for oid, kws in step2_kw_map.items()
            if assigns_in_damage_step(
                object_id=oid,
                current_keywords=kws,
                step_index=1,
                first_strike_step=need_first,
                ordinary_second_step=ordinary,
            )
        )
    )
    return StrikeStepPlan(
        first_strike_step_needed=True,
        first_step_attackers=step1,
        second_step_attackers=step2,
        ordinary_second_step_snapshot=ordinary,
    )


# ---------------------------------------------------------------------------
# Shared Evasion Check (Daxos, Jeskai Infiltrator, Locke)
# ---------------------------------------------------------------------------


def can_block_pair(
    attacker: CardSnapshot,
    blocker: CardSnapshot,
    *,
    battlefield_cards: Sequence[CardSnapshot],
) -> tuple[bool, str | None]:
    """Check whether ``blocker`` can legally block ``attacker`` at declaration time.

    Enforces:
    - Standard legality (both on battlefield, not phased out, blocker untapped,
      blocker is a creature, blocker has no ``cant_block``).
    - Flying / Reach.
    - Daxos of Meletis: cannot be blocked by creatures with power 3 or greater.
    - Jeskai Infiltrator: cannot be blocked as long as controller controls no
      other creatures.
    - Locke, Treasure Hunter: cannot be blocked by creatures with greater power.

    Note: Evasion is checked strictly when blockers are declared. Subsequent
    power/creature-count changes do not undo an already-declared block.
    """
    if attacker.zone != "battlefield" or attacker.phased_out or not attacker.is_creature():
        return False, "attacker_not_eligible"
    if blocker.zone != "battlefield" or blocker.phased_out or not blocker.is_creature():
        return False, "blocker_not_eligible"
    if blocker.tapped:
        return False, "blocker_tapped"
    if blocker.cant_block:
        return False, "blocker_cant_block"
    if attacker.has_keyword("flying") and not (
        blocker.has_keyword("flying") or blocker.has_keyword("reach")
    ):
        return False, "flying"

    # Face-down permanents have no printed abilities (CR 701.40a).
    if attacker.face_down:
        return True, None

    if attacker.has_capability(CAPABILITY_DAXOS_HIT_EXILE):
        if blocker.effective_power() >= DAXOS_BLOCKER_POWER_CEILING + 1:
            return False, "daxos_power_3_or_greater"

    if attacker.has_capability(CAPABILITY_JESKAI_MANIFEST_PILE):
        other_creatures = sum(
            1
            for card in battlefield_cards
            if card.zone == "battlefield"
            and not card.phased_out
            and card.controller == attacker.controller
            and card.object_id != attacker.object_id
            and card.is_creature()
        )
        if other_creatures == 0:
            return False, "jeskai_infiltrator_solo"

    if attacker.has_capability(CAPABILITY_LOCKE_MUG):
        if blocker.effective_power() > attacker.effective_power():
            return False, "locke_greater_power"

    return True, None


# ---------------------------------------------------------------------------
# 1. Goblin Spymaster
# ---------------------------------------------------------------------------


def goblin_spymaster_token(
    *,
    object_id: str,
    controller: str,
    entered_order: int = 0,
) -> CardSnapshot:
    """Create the 1/1 red Goblin creature token produced by Goblin Spymaster."""
    return CardSnapshot(
        object_id=object_id,
        logical_object_id=f"{object_id}@1",
        name=GOBLIN_SPYMASTER_TOKEN_NAME,
        oracle_id="",
        owner=controller,
        controller=controller,
        zone="battlefield",
        type_line="Token Creature — Goblin",
        mana_cost="",
        mana_value=0,
        power=1,
        toughness=1,
        colors=("R",),
        is_token=True,
        summoning_sick=True,
        entered_order=entered_order,
        oracle_text=GOBLIN_SPYMASTER_TOKEN_TEXT,
        annotations={
            "source_oracle_id": GOBLIN_SPYMASTER_ORACLE_ID,
            "forced_attack_grant": True,
        },
    )


def goblin_spymaster_end_step_trigger(
    spymaster: CardSnapshot,
    *,
    end_step_player: str,
    token_object_id: str,
    eliminated: Iterable[str] = (),
    teams: Mapping[str, str] | None = None,
    entered_order: int = 0,
) -> CardSnapshot | None:
    """Resolve Goblin Spymaster's end-step trigger for ``end_step_player``.

    Only triggers on an *opponent's* end step (never controller's or a
    teammate's in team games) while Spymaster is on the battlefield.
    """
    if spymaster.zone != "battlefield" or spymaster.phased_out or spymaster.face_down:
        return None
    if not spymaster.has_capability(CAPABILITY_GOBLIN_SPYMASTER):
        return None
    if end_step_player in set(eliminated):
        return None
    if not _are_opponents(spymaster.controller, end_step_player, teams):
        return None
    return goblin_spymaster_token(
        object_id=token_object_id,
        controller=end_step_player,
        entered_order=entered_order,
    )


def has_forced_attack_token(
    seat: str,
    battlefield_cards: Sequence[CardSnapshot],
) -> bool:
    """Return True if ``seat`` controls a Goblin Spymaster forced-attack token."""
    return any(
        card.zone == "battlefield"
        and not card.phased_out
        and card.controller == seat
        and not card.face_down
        and bool(card.annotations.get("forced_attack_grant"))
        for card in battlefield_cards
    )


def goblin_spymaster_attack_requirements(
    seat: str,
    battlefield_cards: Sequence[CardSnapshot],
) -> tuple[DeclarationRequirement, ...]:
    """Return CR 508.1d forced-attack requirements created by Spymaster tokens.

    Per ruling 2016-11-08, creatures that are tapped, summoning sick (without
    haste), restricted by "can't attack", have defender, or carry an optional
    attack cost are NOT forced to attack.
    """
    if not has_forced_attack_token(seat, battlefield_cards):
        return ()
    requirements: list[DeclarationRequirement] = []
    for card in sorted(battlefield_cards, key=lambda c: c.object_id):
        if card.zone != "battlefield" or card.phased_out or card.controller != seat:
            continue
        if not card.is_creature():
            continue
        if card.tapped or card.cant_attack or card.has_defender:
            continue
        if card.summoning_sick and not card.has_keyword("haste"):
            continue
        if card.attack_cost_required:
            continue
        requirements.append(
            DeclarationRequirement(
                requirement_id=f"goblin_spymaster:must_attack:{card.logical_object_id}",
                kind="choose",
                variable=card.object_id,
                label=f"{card.effective_name() or card.object_id} attacks this combat if able.",
            )
        )
    return tuple(requirements)


def validate_forced_attack_declaration(
    seat: str,
    declared_attacker_ids: Iterable[str],
    battlefield_cards: Sequence[CardSnapshot],
) -> tuple[bool, tuple[str, ...]]:
    """Verify every required creature under ``seat``'s control is declared attacking."""
    declared = set(declared_attacker_ids)
    reqs = goblin_spymaster_attack_requirements(seat, battlefield_cards)
    missing = tuple(r.variable for r in reqs if r.variable not in declared)
    return (len(missing) == 0, missing)


# ---------------------------------------------------------------------------
# 2. Odric, Master Tactician
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OdricBlockControl:
    """Combat-scoped delegated blocker choice granted by Odric."""

    combat_id: str
    chooser: str
    source_object_id: str
    source_logical_object_id: str
    requires_all_block: bool = False  # Odric does NOT force creatures to block

    def to_dict(self) -> dict[str, Any]:
        return {
            "combat_id": self.combat_id,
            "chooser": self.chooser,
            "source_object_id": self.source_object_id,
            "source_logical_object_id": self.source_logical_object_id,
            "requires_all_block": self.requires_all_block,
        }


@dataclass(frozen=True)
class OdricBlockVerdict:
    """Outcome of validating a block proposal under Odric's control."""

    accepted: bool
    reason: str
    reproposal_required: bool = False
    declined_blockers: tuple[str, ...] = ()
    canonical_blocks: tuple[tuple[str, tuple[str, ...]], ...] = ()


def odric_should_trigger(
    odric: CardSnapshot,
    declared_attackers: Sequence[CardSnapshot],
    *,
    entered_attacking_after_declaration: Iterable[str] = (),
) -> bool:
    """True iff Odric and at least three other creatures are *declared* attacking.

    Creatures put onto the battlefield attacking after declaration do not count
    toward Odric's trigger condition (CR 508.3a / 508.4).
    """
    if odric.zone != "battlefield" or odric.phased_out or odric.face_down:
        return False
    if not odric.has_capability(CAPABILITY_ODRIC_BLOCK_CHOICE):
        return False
    after_ids = set(entered_attacking_after_declaration)
    declared_ids = {
        c.object_id
        for c in declared_attackers
        if c.object_id not in after_ids and c.is_creature()
    }
    if odric.object_id not in declared_ids:
        return False
    other_count = len(declared_ids - {odric.object_id})
    return other_count >= ODRIC_OTHER_ATTACKERS_MIN


def activate_odric_block_control(
    odric: CardSnapshot,
    declared_attackers: Sequence[CardSnapshot],
    *,
    combat_id: str,
    entered_attacking_after_declaration: Iterable[str] = (),
) -> OdricBlockControl | None:
    if not odric_should_trigger(
        odric,
        declared_attackers,
        entered_attacking_after_declaration=entered_attacking_after_declaration,
    ):
        return None
    return OdricBlockControl(
        combat_id=combat_id,
        chooser=odric.controller,
        source_object_id=odric.object_id,
        source_logical_object_id=odric.logical_object_id,
    )


def validate_odric_block_proposal(
    control: OdricBlockControl,
    *,
    combat_id: str,
    proposer: str,
    proposal: Mapping[str, Sequence[str]],
    attackers_by_id: Mapping[str, CardSnapshot],
    attack_defender_by_attacker: Mapping[str, str],
    battlefield_cards: Sequence[CardSnapshot],
    declined_block_cost_ids: Iterable[str] = (),
    teams: Mapping[str, str] | None = None,
) -> OdricBlockVerdict:
    """Validate a block assignment chosen by Odric's controller.

    Rules enforced (ruling 2012-07-01):
    - Only valid during the exact ``combat_id`` where Odric triggered.
    - Only ``control.chooser`` may submit the block proposal.
    - Empty proposal (choosing that no creatures block) is legal.
    - Every proposed pair must be legal (tapped, flying/reach, evasion,
      defender-matching, max block capacity, menace).
    - If a defending controller declines to pay an optional blocking cost for
      a proposed blocker, returns ``reproposal_required=True`` so Odric's
      controller must propose a new set of blocking creatures.
    """
    if combat_id != control.combat_id:
        return OdricBlockVerdict(False, "odric_expired_combat")
    if proposer != control.chooser:
        return OdricBlockVerdict(False, "not_authorized_chooser")

    by_id = {c.object_id: c for c in battlefield_cards}
    declined = set(declined_block_cost_ids)
    refused_here: list[str] = []
    blockers_per_attacker: dict[str, list[str]] = {}
    canonical: list[tuple[str, tuple[str, ...]]] = []

    for blocker_id in sorted(proposal):
        raw_targets = proposal[blocker_id]
        if isinstance(raw_targets, str) or not isinstance(raw_targets, Sequence):
            return OdricBlockVerdict(False, f"malformed_targets:{blocker_id}")
        target_ids = tuple(dict.fromkeys(raw_targets))
        if not target_ids:
            continue
        blocker = by_id.get(blocker_id)
        if blocker is None:
            return OdricBlockVerdict(False, f"unknown_blocker:{blocker_id}")
        if len(target_ids) > blocker.max_block_capacity:
            return OdricBlockVerdict(False, f"exceeds_block_capacity:{blocker_id}")
        for att_id in target_ids:
            attacker = attackers_by_id.get(att_id)
            if attacker is None:
                return OdricBlockVerdict(False, f"unknown_attacker:{att_id}")
            defender = attack_defender_by_attacker.get(att_id)
            if defender is None:
                return OdricBlockVerdict(False, f"attacker_has_no_defender:{att_id}")
            if blocker.controller != defender and (
                teams is None
                or teams.get(blocker.controller) is None
                or teams.get(blocker.controller) != teams.get(defender)
            ):
                return OdricBlockVerdict(False, f"wrong_defending_player:{blocker_id}:{att_id}")
            legal, reason = can_block_pair(attacker, blocker, battlefield_cards=battlefield_cards)
            if not legal:
                return OdricBlockVerdict(False, f"illegal_block:{reason}")
            blockers_per_attacker.setdefault(att_id, []).append(blocker_id)
        if blocker.block_cost_required and blocker_id in declined:
            refused_here.append(blocker_id)
        canonical.append((blocker_id, tuple(sorted(target_ids))))

    # Check menace on all assigned attackers.
    for att_id, assigned in blockers_per_attacker.items():
        attacker = attackers_by_id[att_id]
        if attacker.has_keyword("menace") and len(assigned) == 1:
            return OdricBlockVerdict(False, f"menace_requires_two_blockers:{att_id}")

    if refused_here:
        return OdricBlockVerdict(
            False,
            "block_cost_declined",
            reproposal_required=True,
            declined_blockers=tuple(sorted(refused_here)),
        )

    return OdricBlockVerdict(
        True,
        "accepted",
        canonical_blocks=tuple(canonical),
    )


# ---------------------------------------------------------------------------
# 3. Sabin, Master Monk (Double Strike + Blitz from Hand or Graveyard)
# ---------------------------------------------------------------------------


@dataclass
class SabinBlitzReceipt:
    """Tracks an active Blitz cast/permanent instance (never copied to copies!)."""

    object_id: str
    logical_object_id: str
    controller: str
    origin_zone: str
    discarded_card_id: str
    cast_turn: int
    haste_granted: bool = True
    death_draw_pending: bool = True
    end_step_sacrifice_pending: bool = True
    on_stack: bool = True
    countered: bool = False
    sacrificed: bool = False
    drawn: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
            "controller": self.controller,
            "origin_zone": self.origin_zone,
            "discarded_card_id": self.discarded_card_id,
            "cast_turn": self.cast_turn,
            "haste_granted": self.haste_granted,
            "death_draw_pending": self.death_draw_pending,
            "end_step_sacrifice_pending": self.end_step_sacrifice_pending,
            "on_stack": self.on_stack,
            "countered": self.countered,
            "sacrificed": self.sacrificed,
            "drawn": self.drawn,
        }


def can_cast_sabin(
    card: CardSnapshot,
    *,
    seat: str,
    use_blitz: bool,
    is_main_phase_empty_stack: bool,
    hand_card_ids: Sequence[str],
    discard_choice_id: str | None = None,
    has_flash: bool = False,
) -> tuple[bool, str]:
    """Validate casting Sabin, Master Monk from hand or graveyard."""
    if not card.has_capability(CAPABILITY_SABIN_BLITZ_GY):
        return False, "not_sabin"
    if card.owner != seat and card.controller != seat:
        return False, "not_controller"
    if not (is_main_phase_empty_stack or has_flash):
        return False, "illegal_timing"

    if card.zone == "hand":
        if not use_blitz:
            return True, "ok_regular_from_hand"
    elif card.zone == "graveyard":
        if not use_blitz:
            return False, "graveyard_requires_blitz"
    else:
        return False, f"illegal_zone:{card.zone}"

    # Blitz requires discarding a card other than the spell itself.
    eligible_discards = [cid for cid in hand_card_ids if cid != card.object_id]
    if not eligible_discards:
        return False, "blitz_requires_discard_card"
    if discard_choice_id is not None and discard_choice_id not in eligible_discards:
        return False, "invalid_discard_choice"
    return True, f"ok_blitz_from_{card.zone}"


def cast_sabin_with_blitz(
    card: CardSnapshot,
    *,
    seat: str,
    turn_number: int,
    is_main_phase_empty_stack: bool,
    hand: list[CardSnapshot],
    discard_choice_id: str,
    graveyard: list[CardSnapshot],
    stack: list[CardSnapshot],
    has_flash: bool = False,
) -> SabinBlitzReceipt:
    """Cast Sabin for its Blitz cost ({2}{R}{R}, discard a card) from hand or GY."""
    ok, reason = can_cast_sabin(
        card,
        seat=seat,
        use_blitz=True,
        is_main_phase_empty_stack=is_main_phase_empty_stack,
        hand_card_ids=[c.object_id for c in hand],
        discard_choice_id=discard_choice_id,
        has_flash=has_flash,
    )
    if not ok:
        raise GameRuleError(f"Cannot cast Sabin with Blitz: {reason}")

    origin = card.zone
    # Pay discard additional cost.
    discarded = next(c for c in hand if c.object_id == discard_choice_id)
    hand.remove(discarded)
    discarded.zone = "graveyard"
    graveyard.append(discarded)

    # Remove Sabin from origin zone and put on stack as a new logical incarnation.
    if origin == "hand":
        hand.remove(card)
    else:
        graveyard.remove(card)
    card.zone = "stack"
    card.controller = seat
    card.logical_object_id = _bump_incarnation(card.logical_object_id)
    card.annotations["blitz_cost_paid"] = True
    card.annotations["blitz_origin_zone"] = origin
    stack.append(card)

    return SabinBlitzReceipt(
        object_id=card.object_id,
        logical_object_id=card.logical_object_id,
        controller=seat,
        origin_zone=origin,
        discarded_card_id=discarded.object_id,
        cast_turn=turn_number,
    )


def resolve_sabin_blitz(
    card: CardSnapshot,
    receipt: SabinBlitzReceipt,
    *,
    stack: list[CardSnapshot],
    battlefield: list[CardSnapshot],
) -> None:
    """Resolve blitzed Sabin onto the battlefield with haste and Blitz annotations."""
    if card.object_id != receipt.object_id or card.logical_object_id != receipt.logical_object_id:
        raise GameRuleError("Blitz receipt does not match spell incarnation")
    if card not in stack:
        raise GameRuleError("Sabin is not on the stack")
    stack.remove(card)
    card.zone = "battlefield"
    card.logical_object_id = _bump_incarnation(card.logical_object_id)
    receipt.logical_object_id = card.logical_object_id
    receipt.on_stack = False
    card.summoning_sick = False  # Haste granted by Blitz
    if "haste" not in card.normalized_kws():
        card.keywords = (*card.keywords, "Haste")
    card.annotations["blitz_active_incarnation"] = card.logical_object_id
    battlefield.append(card)


def sabin_blitz_dies_trigger(
    card: CardSnapshot,
    receipt: SabinBlitzReceipt,
    *,
    library: list[CardSnapshot],
    hand: list[CardSnapshot],
) -> CardSnapshot | None:
    """Resolve Blitz death trigger: draw a card privately for controller.

    Does NOT fire for copies (ruling 2025-06-06) or mismatched incarnations.
    """
    if card.is_copy:
        return None
    if receipt.drawn or not receipt.death_draw_pending or receipt.on_stack or receipt.countered:
        return None
    if card.object_id != receipt.object_id or card.logical_object_id != receipt.logical_object_id:
        return None
    if card.zone != "graveyard":
        return None
    receipt.drawn = True
    receipt.death_draw_pending = False
    if not library:
        return None
    drawn = library.pop(0)
    drawn.zone = "hand"
    hand.append(drawn)
    return drawn


def sabin_blitz_end_step_sacrifice(
    receipt: SabinBlitzReceipt,
    *,
    battlefield: list[CardSnapshot],
    graveyard: list[CardSnapshot],
) -> bool:
    """Delayed end-step sacrifice for blitzed Sabin (ruling 2025-06-06).

    Sacrifices only if the exact same permanent incarnation is still on the
    battlefield; otherwise does nothing.
    """
    if receipt.on_stack or receipt.countered or not receipt.end_step_sacrifice_pending:
        return False
    receipt.end_step_sacrifice_pending = False
    target = next(
        (
            c
            for c in battlefield
            if c.object_id == receipt.object_id
            and c.logical_object_id == receipt.logical_object_id
            and not c.is_copy
        ),
        None,
    )
    if target is None:
        return False
    battlefield.remove(target)
    target.zone = "graveyard"
    target.tapped = False
    graveyard.append(target)
    receipt.sacrificed = True
    return True


def make_copy_without_blitz(source: CardSnapshot, *, new_object_id: str, controller: str) -> CardSnapshot:
    """Create a copy of Sabin without inheriting Blitz haste/draw/sacrifice (ruling 2025-06-06)."""
    base_kws = tuple(kw for kw in source.keywords if kw.casefold() != "haste")
    return CardSnapshot(
        object_id=new_object_id,
        logical_object_id=f"{new_object_id}@1",
        name=source.name,
        oracle_id=source.oracle_id,
        owner=controller,
        controller=controller,
        zone="battlefield",
        type_line=source.type_line,
        mana_cost=source.mana_cost,
        mana_value=source.mana_value,
        power=source.power,
        toughness=source.toughness,
        keywords=base_kws,
        colors=source.colors,
        is_token=True,
        summoning_sick=True,
        is_copy=True,
        oracle_text=source.oracle_text,
    )


# ---------------------------------------------------------------------------
# 4. Daxos of Meletis
# ---------------------------------------------------------------------------


@dataclass
class DaxosCastPermission:
    """Until-end-of-turn cast permission created by Daxos's combat-damage trigger."""

    caster: str
    damaged_player: str
    card_object_id: str
    card_logical_object_id: str
    card_name: str
    mana_value: int
    is_land: bool
    turn_number: int
    any_color_mana: bool = True
    allow_land_play: bool = False
    consumed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "caster": self.caster,
            "damaged_player": self.damaged_player,
            "card_object_id": self.card_object_id,
            "card_logical_object_id": self.card_logical_object_id,
            "card_name": self.card_name,
            "mana_value": self.mana_value,
            "is_land": self.is_land,
            "turn_number": self.turn_number,
            "any_color_mana": self.any_color_mana,
            "allow_land_play": self.allow_land_play,
            "consumed": self.consumed,
        }


@dataclass(frozen=True)
class DaxosHitResult:
    triggered: bool
    exiled_card_id: str | None
    life_gained: int
    permission: DaxosCastPermission | None


def daxos_combat_damage_trigger(
    daxos: CardSnapshot,
    *,
    target_kind: str,
    damaged_player: str,
    damage_amount: int,
    is_combat: bool,
    damaged_player_library: list[CardSnapshot],
    exile: list[CardSnapshot],
    life_totals: dict[str, int],
    turn_number: int,
) -> DaxosHitResult:
    """Resolve Daxos of Meletis's combat-damage-to-player trigger."""
    if (
        not daxos.has_capability(CAPABILITY_DAXOS_HIT_EXILE)
        or daxos.face_down
        or not is_combat
        or target_kind != "player"
        or damage_amount <= 0
    ):
        return DaxosHitResult(False, None, 0, None)

    if not damaged_player_library:
        return DaxosHitResult(True, None, 0, None)

    top = damaged_player_library.pop(0)
    top.zone = "exile"
    top.logical_object_id = _bump_incarnation(top.logical_object_id)
    exile.append(top)

    mv = top.mana_value if not top.is_land() else 0
    life_totals[daxos.controller] = life_totals.get(daxos.controller, 0) + mv

    perm = DaxosCastPermission(
        caster=daxos.controller,
        damaged_player=damaged_player,
        card_object_id=top.object_id,
        card_logical_object_id=top.logical_object_id,
        card_name=top.name,
        mana_value=mv,
        is_land=top.is_land(),
        turn_number=turn_number,
    )
    return DaxosHitResult(True, top.object_id, mv, perm)


def can_cast_with_daxos_permission(
    perm: DaxosCastPermission,
    *,
    actor: str,
    current_turn: int,
    exile: Sequence[CardSnapshot],
    is_normal_timing_legal: bool,
) -> tuple[bool, str]:
    """Check Daxos cast permission (ruling 2013-09-15: no land play, normal timing)."""
    if actor != perm.caster:
        return False, "wrong_caster"
    if perm.consumed:
        return False, "permission_already_consumed"
    if current_turn != perm.turn_number:
        return False, "permission_expired"
    if perm.is_land:
        return False, "cannot_play_land_with_daxos"
    if not is_normal_timing_legal:
        return False, "illegal_timing"
    card = next(
        (
            c
            for c in exile
            if c.object_id == perm.card_object_id
            and c.logical_object_id == perm.card_logical_object_id
            and c.zone == "exile"
        ),
        None,
    )
    if card is None:
        return False, "card_no_longer_in_exile"
    return True, "ok_any_color_mana"


# ---------------------------------------------------------------------------
# 5. Jeskai Infiltrator (Manifest Face-Down Pile + Privacy)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class JeskaiManifestResult:
    triggered: bool
    manifested_ids: tuple[str, ...]
    pile_order_seed: str


def jeskai_infiltrator_combat_damage_trigger(
    infiltrator: CardSnapshot,
    *,
    target_kind: str,
    damage_amount: int,
    is_combat: bool,
    battlefield: list[CardSnapshot],
    controller_library: list[CardSnapshot],
    exile: list[CardSnapshot],
    shuffle_seed: str,
    next_entered_order: int = 1,
) -> JeskaiManifestResult:
    """Resolve Jeskai Infiltrator's combat-damage trigger.

    Rulings (2014-11-24):
    - Only triggers on combat damage to a player.
    - If Jeskai Infiltrator left the battlefield before resolution, manifests
      only the top card of controller's library (if non-empty).
    - Tokens exiled cease to exist and are NOT manifested (CR 704.5d).
    - Shuffles the face-down pile deterministically using ``shuffle_seed``.
    - Manifested cards enter face down as 2/2 colorless nameless creatures with
      no abilities/types, reusing ``quorune.manifest`` annotations.
    """
    if (
        not infiltrator.has_capability(CAPABILITY_JESKAI_MANIFEST_PILE)
        or infiltrator.face_down
        or not is_combat
        or target_kind != "player"
        or damage_amount <= 0
    ):
        return JeskaiManifestResult(False, (), shuffle_seed)

    pile: list[CardSnapshot] = []
    # Exile self if still on battlefield.
    if infiltrator in battlefield:
        battlefield.remove(infiltrator)
        infiltrator.zone = "exile"
        infiltrator.tapped = False
        infiltrator.logical_object_id = _bump_incarnation(infiltrator.logical_object_id)
        exile.append(infiltrator)
        if not infiltrator.is_token:
            pile.append(infiltrator)

    # Exile top card of controller's library if non-empty.
    if controller_library:
        top = controller_library.pop(0)
        top.zone = "exile"
        top.logical_object_id = _bump_incarnation(top.logical_object_id)
        exile.append(top)
        pile.append(top)

    if not pile:
        return JeskaiManifestResult(True, (), shuffle_seed)

    rng = random.Random(shuffle_seed)
    rng.shuffle(pile)

    manifested_ids: list[str] = []
    order = next_entered_order
    manifest_ann = library_face_down_annotations(cloaked=False)
    for card in pile:
        exile.remove(card)
        card.zone = "battlefield"
        card.controller = infiltrator.controller
        card.face_down = True
        card.summoning_sick = True
        card.tapped = False
        card.entered_order = order
        order += 1
        card.logical_object_id = _bump_incarnation(card.logical_object_id)
        card.annotations = {
            **manifest_ann,
            "manifest_characteristics": manifest_characteristics(),
            "manifest_pile_seed_hash": hashlib.sha256(shuffle_seed.encode("utf-8")).hexdigest()[:16],
        }
        battlefield.append(card)
        manifested_ids.append(card.object_id)

    return JeskaiManifestResult(True, tuple(manifested_ids), shuffle_seed)


def project_manifested_for_viewer(
    card: CardSnapshot,
    *,
    viewer: str,
) -> dict[str, Any]:
    """Project a manifested permanent for ``viewer`` with strict CR 701.40 privacy.

    Rulings 18407 & 18411:
    - Controller may always look at their own face-down permanents.
    - Owner is always public information, so if an opponent owns one of the
      manifested cards (e.g., stolen Jeskai Infiltrator), that owner knows which
      face-down permanent is theirs.
    - Opponents who neither control nor own the card see only the face-down
      2/2 colorless nameless metadata + public ``owner`` + ``entered_order``
      (never ``name``, ``oracle_id``, ``mana_cost``, ``type_line``, or pile origin).
    """
    public = card.public_summary()
    if viewer == card.controller or (card.face_down and viewer == card.owner):
        return {
            **public,
            "visible_identity": {
                "name": card.name,
                "oracle_id": card.oracle_id,
                "mana_cost": card.mana_cost,
                "type_line": card.type_line,
                "can_turn_face_up_as_creature": card.is_creature() or "creature" in card.type_line.casefold(),
            },
        }
    return public


def can_turn_up_manifested(
    card: CardSnapshot,
    *,
    actor: str,
) -> tuple[bool, str]:
    """Special-action check to turn a manifested card face up (CR 701.40b)."""
    if card.zone != "battlefield" or not card.face_down:
        return False, "not_face_down_on_battlefield"
    if MANIFEST_MARKER not in card.annotations:
        return False, "not_manifested"
    if card.controller != actor:
        return False, "not_controller"
    front_types = card.type_line.casefold().split("—")[0].split()
    if "creature" not in front_types:
        return False, "not_a_creature_card"
    if not card.mana_cost:
        return False, "no_mana_cost"
    return True, "ok_special_action"


def turn_up_manifested(
    card: CardSnapshot,
    *,
    actor: str,
) -> tuple[bool, str]:
    """Turn a manifested creature face up (preserves tapped state, no ETB trigger)."""
    ok, reason = can_turn_up_manifested(card, actor=actor)
    if not ok:
        return False, reason
    card.face_down = False
    card.annotations.pop(MANIFEST_MARKER, None)
    card.annotations.pop("manifest_characteristics", None)
    card.annotations.pop("manifest_pile_seed_hash", None)
    return True, "turned_face_up"


# ---------------------------------------------------------------------------
# 6. Locke, Treasure Hunter (Mug Attack Trigger)
# ---------------------------------------------------------------------------


@dataclass
class LockeMugPermission:
    """Until-end-of-turn permission to cast at most one spell from milled cards."""

    caster: str
    turn_number: int
    milled_targets: dict[str, str]  # object_id -> logical_object_id in graveyard
    remaining_casts: int = 1
    source_lost_control_ok: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "caster": self.caster,
            "turn_number": self.turn_number,
            "milled_targets": dict(sorted(self.milled_targets.items())),
            "remaining_casts": self.remaining_casts,
        }


@dataclass(frozen=True)
class LockeMugResult:
    triggered: bool
    milled_by_player: tuple[tuple[str, str | None], ...]
    lands_milled_count: int
    treasure_created: bool
    treasure_object_id: str | None
    permission: LockeMugPermission | None


def _treasure_token(object_id: str, controller: str, entered_order: int = 0) -> CardSnapshot:
    return CardSnapshot(
        object_id=object_id,
        logical_object_id=f"{object_id}@1",
        name="Treasure Token",
        oracle_id="",
        owner=controller,
        controller=controller,
        zone="battlefield",
        type_line="Token Artifact — Treasure",
        is_token=True,
        entered_order=entered_order,
        annotations={
            "activated_ability_profile": TREASURE_TOKEN_PROFILE,
            "source_oracle_id": LOCKE_TREASURE_HUNTER_ORACLE_ID,
        },
    )


def locke_mug_attack_trigger(
    locke: CardSnapshot,
    *,
    is_declared_attacker: bool,
    active_seats: Sequence[str],
    active_player: str,
    libraries: dict[str, list[CardSnapshot]],
    graveyards: dict[str, list[CardSnapshot]],
    battlefield: list[CardSnapshot],
    turn_number: int,
    treasure_object_id: str,
    eliminated: Iterable[str] = (),
    entered_order: int = 0,
) -> LockeMugResult:
    """Resolve Locke, Treasure Hunter's Mug attack trigger.

    Rulings (2025-06-06):
    - Only triggers when Locke is declared as an attacker.
    - Each active non-eliminated player mills 1 card in APNAP order.
    - Creates AT MOST ONE Treasure token if one or more lands were milled.
    - Grants until-end-of-turn permission to cast at most ONE spell from among
      those milled cards (persists even if Locke leaves play or changes control).
    """
    if (
        not locke.has_capability(CAPABILITY_LOCKE_MUG)
        or locke.face_down
        or not is_declared_attacker
    ):
        return LockeMugResult(False, (), 0, False, None, None)

    order = _apnap_order(active_seats, active_player, eliminated=eliminated)
    milled_pairs: list[tuple[str, str | None]] = []
    milled_targets: dict[str, str] = {}
    lands_milled = 0

    for seat in order:
        lib = libraries.get(seat, [])
        if not lib:
            milled_pairs.append((seat, None))
            continue
        card = lib.pop(0)
        card.zone = "graveyard"
        card.logical_object_id = _bump_incarnation(card.logical_object_id)
        graveyards.setdefault(seat, []).append(card)
        milled_pairs.append((seat, card.object_id))
        milled_targets[card.object_id] = card.logical_object_id
        if card.is_land():
            lands_milled += 1

    treasure_created = False
    created_id: str | None = None
    if lands_milled >= 1:
        token = _treasure_token(treasure_object_id, locke.controller, entered_order=entered_order)
        battlefield.append(token)
        treasure_created = True
        created_id = treasure_object_id

    perm = LockeMugPermission(
        caster=locke.controller,
        turn_number=turn_number,
        milled_targets=milled_targets,
        remaining_casts=1,
    )
    return LockeMugResult(
        triggered=True,
        milled_by_player=tuple(milled_pairs),
        lands_milled_count=lands_milled,
        treasure_created=treasure_created,
        treasure_object_id=created_id,
        permission=perm,
    )


def cast_with_locke_mug(
    perm: LockeMugPermission,
    *,
    actor: str,
    card_object_id: str,
    current_turn: int,
    graveyards: Mapping[str, Sequence[CardSnapshot]],
    is_normal_timing_legal: bool,
    use_locke_permission: bool = True,
) -> tuple[bool, str]:
    """Check/consume Locke's Mug cast-a-spell permission (ruling 2025-06-06).

    - Casting via *another* permission (``use_locke_permission=False``) does NOT
      consume Locke's remaining cast!
    - Lands cannot be played using Locke's cast-a-spell permission.
    - The milled card must still be its exact incarnation in a graveyard.
    """
    if actor != perm.caster:
        return False, "wrong_caster"
    if current_turn != perm.turn_number:
        return False, "permission_expired"
    if not use_locke_permission:
        return True, "ok_external_permission_unconsumed"
    if perm.remaining_casts <= 0:
        return False, "permission_already_consumed"
    expected_incarnation = perm.milled_targets.get(card_object_id)
    if expected_incarnation is None:
        return False, "not_milled_by_locke"
    card = None
    for gy in graveyards.values():
        for c in gy:
            if c.object_id == card_object_id and c.logical_object_id == expected_incarnation:
                card = c
                break
        if card is not None:
            break
    if card is None or card.zone != "graveyard":
        return False, "card_no_longer_in_graveyard"
    if card.is_land():
        return False, "cannot_play_land_with_locke"
    if not is_normal_timing_legal:
        return False, "illegal_timing"

    perm.remaining_casts -= 1
    return True, "ok_cast_from_graveyard"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _bump_incarnation(logical_object_id: str) -> str:
    prefix, sep, suffix = logical_object_id.rpartition("@")
    if sep and suffix.isdecimal():
        return f"{prefix}@{int(suffix) + 1}"
    return f"{logical_object_id}@1"


__all__ = [
    "FAMILY_ID",
    "FAMILY_ORACLE_IDS",
    "GOBLIN_SPYMASTER_ORACLE_ID",
    "ODRIC_MASTER_TACTICIAN_ORACLE_ID",
    "SABIN_MASTER_MONK_ORACLE_ID",
    "DAXOS_OF_MELETIS_ORACLE_ID",
    "JESKAI_INFILTRATOR_ORACLE_ID",
    "LOCKE_TREASURE_HUNTER_ORACLE_ID",
    "CAPABILITY_GOBLIN_SPYMASTER",
    "CAPABILITY_ODRIC_BLOCK_CHOICE",
    "CAPABILITY_SABIN_BLITZ_GY",
    "CAPABILITY_DAXOS_HIT_EXILE",
    "CAPABILITY_JESKAI_MANIFEST_PILE",
    "CAPABILITY_LOCKE_MUG",
    "CardSnapshot",
    "StrikeStepPlan",
    "plan_strike_steps",
    "can_block_pair",
    "replay_digest",
    "goblin_spymaster_token",
    "goblin_spymaster_end_step_trigger",
    "has_forced_attack_token",
    "goblin_spymaster_attack_requirements",
    "validate_forced_attack_declaration",
    "OdricBlockControl",
    "OdricBlockVerdict",
    "odric_should_trigger",
    "activate_odric_block_control",
    "validate_odric_block_proposal",
    "SabinBlitzReceipt",
    "can_cast_sabin",
    "cast_sabin_with_blitz",
    "resolve_sabin_blitz",
    "sabin_blitz_dies_trigger",
    "sabin_blitz_end_step_sacrifice",
    "make_copy_without_blitz",
    "DaxosCastPermission",
    "DaxosHitResult",
    "daxos_combat_damage_trigger",
    "can_cast_with_daxos_permission",
    "JeskaiManifestResult",
    "jeskai_infiltrator_combat_damage_trigger",
    "project_manifested_for_viewer",
    "can_turn_up_manifested",
    "turn_up_manifested",
    "LockeMugPermission",
    "LockeMugResult",
    "locke_mug_attack_trigger",
    "cast_with_locke_mug",
]

"""Shared P2 batch module ``p2-b41`` covering seven candidate287 cards.

Cards covered:
- ``Reyhan, Last of the Abzan``: enters with three +1/+1 counters; dies or put
  into command zone trigger moving its +1/+1 counters (pre-SBA count under
  CR 704.5q / ruling 2020-11-10) onto target creature; Partner.
- ``Rose Room Treasurer``: Alliance trigger counting *resolutions* per source
  per turn; 1st/2nd creates a Treasure token, 3rd+ offers optional ``{X}``
  payment producing a reflexive damage trigger (CR 603.12).
- ``Ruinous Intrusion``: exile target artifact or enchantment, put X +1/+1
  counters on target creature you control where X is the exiled permanent's
  last-known battlefield mana value (CR 608.2b, ruling 2021-09-24).
- ``Scrap Mastery``: three sequential steps — each player exiles all artifact
  cards from their graveyard, sacrifices all artifacts they control, then puts
  only the cards exiled by step 1 onto the battlefield (ruling 2014-11-07).
- ``Sephiroth, Fallen Hero``: Jenova Cells (attack trigger, optional cell
  counter, Layer 7b base P/T 7/5 on modified creatures you control until EOT)
  and The Reunion (graveyard-only ``{3}``, sacrifice a modified creature ->
  return tapped). Enforces CR 700.9 modification rules and rulings 2025-06-06.
- ``Setzer, Wandering Gambler``: ETB creates legendary 3/3 colorless Vehicle
  token ``The Blackjack`` (flying, crew 2); Vehicle combat-damage-to-player
  coin flip; winning any coin flip (excluding heads/tails-only flips per
  ruling 2025-06-06) creates two tapped Treasure tokens.
- ``Seven of Nine, Tertiary Adjunct``: That Is Irrelevant (``{T}`` draw then
  discard; discarding a nonland card triggers a reflexive ability putting two
  charge counters on up to one target artifact; ruling 2026-10-07).

Locked/forbidden files are untouched by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..counter_names import normalized_counter_name

FAMILY_ID = "p2-b41"
SCHEMA_VERSION = 1

P2_B41_CARDS: tuple[str, ...] = (
    "Reyhan, Last of the Abzan",
    "Rose Room Treasurer",
    "Ruinous Intrusion",
    "Scrap Mastery",
    "Sephiroth, Fallen Hero",
    "Setzer, Wandering Gambler",
    "Seven of Nine, Tertiary Adjunct",
)

# Canonical constants.
REYHAN_ENTRY_PLUS_ONE_COUNTERS = 3
SEPHIROTH_BASE_POWER = 7
SEPHIROTH_BASE_TOUGHNESS = 5
SEPHIROTH_REUNION_GENERIC_COST = 3
SEVEN_OF_NINE_CHARGE_COUNTERS = 2
SETZER_TREASURE_COUNT = 2

PLUS_ONE_COUNTER = normalized_counter_name("+1/+1")
MINUS_ONE_COUNTER = normalized_counter_name("-1/-1")
CELL_COUNTER = normalized_counter_name("cell")
CHARGE_COUNTER = normalized_counter_name("charge")

TREASURE_TOKEN_SPEC: dict[str, Any] = {
    "name": "Treasure",
    "characteristics": {
        "type_line": "Token Artifact — Treasure",
        "colors": [],
        "keywords": ["Treasure"],
        "oracle_text": "{T}, Sacrifice this artifact: Add one mana of any color.",
    },
}

THE_BLACKJACK_TOKEN_SPEC: dict[str, Any] = {
    "name": "The Blackjack",
    "characteristics": {
        "type_line": "Token Legendary Artifact — Vehicle",
        "colors": [],
        "power": "3",
        "toughness": "3",
        "keywords": ["flying", "crew 2"],
        "legendary": True,
        "crew_cost": 2,
    },
}

P2_B41_SPEC_TABLE: dict[str, dict[str, Any]] = {
    "Reyhan, Last of the Abzan": {
        "family": FAMILY_ID,
        "oracle_id": "3e7df01c-75af-440d-97fd-1b1b794281b9",
        "capability_id": "counters.zone_change.transfer_plus_one_counters_dies_or_command",
        "official_rules": ("122.1a", "122.6", "603.4", "702.124", "704.5q", "903.9a"),
    },
    "Rose Room Treasurer": {
        "family": FAMILY_ID,
        "oracle_id": "d73f02e0-53fa-4437-ab3a-89a9a1db27c5",
        "capability_id": "trigger.alliance.resolution_count_treasure_or_reflexive_x_damage",
        "official_rules": ("111.10a", "120.2b", "603.12", "608.2h"),
    },
    "Ruinous Intrusion": {
        "family": FAMILY_ID,
        "oracle_id": "4f945baa-40a9-4494-b2f9-f1926f3fec84",
        "capability_id": "removal.exile.artifact_or_enchantment_and_lki_mv_counters",
        "official_rules": ("115.1", "202.3", "608.2b", "608.2h"),
    },
    "Scrap Mastery": {
        "family": FAMILY_ID,
        "oracle_id": "62dac700-49f7-4745-af67-37d2a81dcebc",
        "capability_id": "zone.mass_swap.graveyard_artifacts_exile_sacrifice_return",
        "official_rules": ("101.4", "400.7", "608.2f", "701.17a"),
    },
    "Sephiroth, Fallen Hero": {
        "family": FAMILY_ID,
        "oracle_id": "ca9ab230-51e2-4ef2-a7b9-4e325d9f9657",
        "capability_id": "combat.modified.jenova_base_pt_and_graveyard_reunion",
        "official_rules": ("613.4b", "613.4c", "700.9", "113.6m"),
    },
    "Setzer, Wandering Gambler": {
        "family": FAMILY_ID,
        "oracle_id": "acdd5082-7b3c-4fd3-941b-d19dd72698ec",
        "capability_id": "token.vehicle_blackjack_and_coin_flip_win_treasures",
        "official_rules": ("111.10a", "702.122", "705.1", "705.2"),
    },
    "Seven of Nine, Tertiary Adjunct": {
        "family": FAMILY_ID,
        "oracle_id": "22c3b484-0f96-4051-807c-fc0fcb7cd1a8",
        "capability_id": "activated.loot.reflexive_nonland_discard_charge_counters",
        "official_rules": ("602.1", "603.12", "701.8a", "302.6"),
    },
}


class P2B41Error(ValueError):
    """Raised when a ``p2-b41`` helper receives invalid or illegal input."""


def _require_non_empty_str(value: Any, label: str) -> str:
    if type(value) is not str or not value.strip():
        raise P2B41Error(f"{label} must be a non-empty string")
    return value


def _require_non_negative_int(value: Any, label: str) -> int:
    if type(value) is not int or value < 0:
        raise P2B41Error(f"{label} must be a non-negative integer")
    return value


def _require_bool(value: Any, label: str) -> bool:
    if type(value) is not bool:
        raise P2B41Error(f"{label} must be a bool")
    return value


def _normalize_types(raw_types: Iterable[str] | str) -> frozenset[str]:
    if isinstance(raw_types, str):
        cleaned = raw_types.replace("—", " ").replace("-", " ")
        return frozenset(tok.strip().casefold() for tok in cleaned.split() if tok.strip())
    if isinstance(raw_types, (bytes, bytearray)) or not isinstance(raw_types, Iterable):
        raise P2B41Error("types must be a string or iterable of strings")
    out: set[str] = set()
    for entry in raw_types:
        if type(entry) is not str:
            raise P2B41Error("type entries must be strings")
        stripped = entry.strip().casefold()
        if stripped:
            out.add(stripped)
    return frozenset(out)


def _normalize_counter_map(counters: Mapping[str, int] | None) -> dict[str, int]:
    if counters is None:
        return {}
    if not isinstance(counters, Mapping):
        raise P2B41Error("counters must be a mapping")
    normalized: dict[str, int] = {}
    for raw_name, raw_count in counters.items():
        if type(raw_name) is not str:
            raise P2B41Error("counter names must be strings")
        count = _require_non_negative_int(raw_count, f"counter count for {raw_name!r}")
        if count == 0:
            continue
        name = normalized_counter_name(raw_name)
        normalized[name] = normalized.get(name, 0) + count
    return normalized


# ---------------------------------------------------------------------------
# 1. Reyhan, Last of the Abzan
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ReyhanTransferTrigger:
    source_controller: str
    departed_object_id: str
    departed_logical_object_id: str
    to_zone: str
    amount: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_controller": self.source_controller,
            "departed_object_id": self.departed_object_id,
            "departed_logical_object_id": self.departed_logical_object_id,
            "to_zone": self.to_zone,
            "amount": self.amount,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ReyhanTransferTrigger:
        return cls(
            source_controller=_require_non_empty_str(data.get("source_controller"), "source_controller"),
            departed_object_id=_require_non_empty_str(data.get("departed_object_id"), "departed_object_id"),
            departed_logical_object_id=_require_non_empty_str(
                data.get("departed_logical_object_id"), "departed_logical_object_id"
            ),
            to_zone=_require_non_empty_str(data.get("to_zone"), "to_zone"),
            amount=_require_non_negative_int(data.get("amount"), "amount"),
        )


@dataclass(frozen=True, slots=True)
class ReyhanTransferResult:
    accepted: bool
    fizzled: bool
    target_id: str | None
    counter_name: str
    counters_placed: int


def reyhan_entry_counters() -> dict[str, int]:
    """Reyhan enters with three +1/+1 counters on it."""
    return {PLUS_ONE_COUNTER: REYHAN_ENTRY_PLUS_ONE_COUNTERS}


def has_partner_keyword(keywords: Iterable[str]) -> bool:
    if isinstance(keywords, (str, bytes)) or not isinstance(keywords, Iterable):
        raise P2B41Error("keywords must be an iterable of strings")
    return any(isinstance(k, str) and k.strip().casefold() == "partner" for k in keywords)


def build_reyhan_death_or_command_trigger(
    *,
    reyhan_controller: str,
    departed_object_id: str,
    departed_logical_object_id: str,
    departed_controller: str,
    departed_is_creature: bool,
    from_zone: str,
    to_zone: str,
    plus_one_counters_before_sba: int,
) -> ReyhanTransferTrigger | None:
    """Build Reyhan's triggered ability using pre-SBA +1/+1 counter count.

    Per CR 704.5q and ruling 2020-11-10 (#19966), if simultaneous -1/-1 counters
    reduce toughness to 0 or less, use the number of +1/+1 counters on the
    creature *before* those -1/-1 counters were placed.
    """
    _require_non_empty_str(reyhan_controller, "reyhan_controller")
    _require_non_empty_str(departed_object_id, "departed_object_id")
    _require_non_empty_str(departed_logical_object_id, "departed_logical_object_id")
    _require_non_empty_str(departed_controller, "departed_controller")
    _require_bool(departed_is_creature, "departed_is_creature")
    _require_non_empty_str(from_zone, "from_zone")
    _require_non_empty_str(to_zone, "to_zone")
    amount = _require_non_negative_int(
        plus_one_counters_before_sba, "plus_one_counters_before_sba"
    )

    if from_zone.casefold() != "battlefield":
        return None
    if to_zone.casefold() not in {"graveyard", "command"}:
        return None
    if not departed_is_creature:
        return None
    if departed_controller != reyhan_controller:
        return None
    if amount <= 0:
        return None

    return ReyhanTransferTrigger(
        source_controller=reyhan_controller,
        departed_object_id=departed_object_id,
        departed_logical_object_id=departed_logical_object_id,
        to_zone=to_zone.casefold(),
        amount=amount,
    )


def resolve_reyhan_transfer(
    trigger: ReyhanTransferTrigger,
    *,
    accept: bool,
    target_id: str | None,
    target_logical_object_id: str | None = None,
    target_is_creature: bool = True,
    target_on_battlefield: bool = True,
) -> ReyhanTransferResult:
    """Resolve Reyhan's optional +1/+1 counter transfer trigger."""
    _require_bool(accept, "accept")
    _require_bool(target_is_creature, "target_is_creature")
    _require_bool(target_on_battlefield, "target_on_battlefield")

    if not accept:
        return ReyhanTransferResult(
            accepted=False,
            fizzled=False,
            target_id=target_id,
            counter_name=PLUS_ONE_COUNTER,
            counters_placed=0,
        )
    if not target_id or not target_on_battlefield or not target_is_creature:
        return ReyhanTransferResult(
            accepted=True,
            fizzled=True,
            target_id=target_id,
            counter_name=PLUS_ONE_COUNTER,
            counters_placed=0,
        )
    if (
        target_logical_object_id is not None
        and target_logical_object_id == trigger.departed_logical_object_id
    ):
        return ReyhanTransferResult(
            accepted=True,
            fizzled=True,
            target_id=target_id,
            counter_name=PLUS_ONE_COUNTER,
            counters_placed=0,
        )
    return ReyhanTransferResult(
        accepted=True,
        fizzled=False,
        target_id=target_id,
        counter_name=PLUS_ONE_COUNTER,
        counters_placed=trigger.amount,
    )


# ---------------------------------------------------------------------------
# 2. Rose Room Treasurer
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RoseRoomTurnState:
    turn_number: int
    source_object_id: str
    source_controller: str
    resolved_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "turn_number": self.turn_number,
            "source_object_id": self.source_object_id,
            "source_controller": self.source_controller,
            "resolved_count": self.resolved_count,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RoseRoomTurnState:
        return cls(
            turn_number=_require_non_negative_int(data.get("turn_number"), "turn_number"),
            source_object_id=_require_non_empty_str(data.get("source_object_id"), "source_object_id"),
            source_controller=_require_non_empty_str(data.get("source_controller"), "source_controller"),
            resolved_count=_require_non_negative_int(data.get("resolved_count", 0), "resolved_count"),
        )


@dataclass(frozen=True, slots=True)
class RoseRoomReflexiveDamageTrigger:
    source_object_id: str
    source_controller: str
    amount: int
    target_chosen_on_stack: bool = True


@dataclass(frozen=True, slots=True)
class RoseRoomResolutionResult:
    state: RoseRoomTurnState
    triggered: bool
    created_treasure_count: int
    offered_x_payment: bool
    paid_x: int | None
    reflexive_trigger: RoseRoomReflexiveDamageTrigger | None


@dataclass(frozen=True, slots=True)
class RoseRoomDamageResult:
    fizzled: bool
    source_object_id: str
    source_on_battlefield_used_lki: bool
    target_id: str | None
    damage_dealt: int


def should_trigger_rose_room_alliance(
    state: RoseRoomTurnState,
    *,
    entering_object_id: str,
    entering_controller: str,
    entering_is_creature: bool,
) -> bool:
    """Alliance triggers only when *another* creature you control enters."""
    _require_non_empty_str(entering_object_id, "entering_object_id")
    _require_non_empty_str(entering_controller, "entering_controller")
    _require_bool(entering_is_creature, "entering_is_creature")
    if not entering_is_creature:
        return False
    if entering_controller != state.source_controller:
        return False
    if entering_object_id == state.source_object_id:
        return False
    return True


def record_rose_room_countered_trigger(state: RoseRoomTurnState) -> RoseRoomTurnState:
    """Countered triggers do NOT advance the per-turn *resolution* count."""
    return state


def resolve_rose_room_alliance(
    state: RoseRoomTurnState,
    *,
    entering_object_id: str,
    entering_controller: str,
    entering_is_creature: bool,
    pay_x: int | None = None,
) -> RoseRoomResolutionResult:
    """Resolve one Rose Room Treasurer Alliance trigger."""
    if not should_trigger_rose_room_alliance(
        state,
        entering_object_id=entering_object_id,
        entering_controller=entering_controller,
        entering_is_creature=entering_is_creature,
    ):
        return RoseRoomResolutionResult(
            state=state,
            triggered=False,
            created_treasure_count=0,
            offered_x_payment=False,
            paid_x=None,
            reflexive_trigger=None,
        )

    new_count = state.resolved_count + 1
    new_state = RoseRoomTurnState(
        turn_number=state.turn_number,
        source_object_id=state.source_object_id,
        source_controller=state.source_controller,
        resolved_count=new_count,
    )
    if new_count <= 2:
        return RoseRoomResolutionResult(
            state=new_state,
            triggered=True,
            created_treasure_count=1,
            offered_x_payment=False,
            paid_x=None,
            reflexive_trigger=None,
        )

    if pay_x is None:
        return RoseRoomResolutionResult(
            state=new_state,
            triggered=True,
            created_treasure_count=0,
            offered_x_payment=True,
            paid_x=None,
            reflexive_trigger=None,
        )

    x_val = _require_non_negative_int(pay_x, "pay_x")
    reflexive = RoseRoomReflexiveDamageTrigger(
        source_object_id=state.source_object_id,
        source_controller=state.source_controller,
        amount=x_val,
        target_chosen_on_stack=True,
    )
    return RoseRoomResolutionResult(
        state=new_state,
        triggered=True,
        created_treasure_count=0,
        offered_x_payment=True,
        paid_x=x_val,
        reflexive_trigger=reflexive,
    )


def resolve_rose_room_reflexive_damage(
    trigger: RoseRoomReflexiveDamageTrigger,
    *,
    target_id: str | None,
    target_legal: bool,
    source_still_on_battlefield: bool = True,
) -> RoseRoomDamageResult:
    """Resolve the reflexive damage trigger with LKI source preservation."""
    _require_bool(target_legal, "target_legal")
    _require_bool(source_still_on_battlefield, "source_still_on_battlefield")
    if not target_id or not target_legal:
        return RoseRoomDamageResult(
            fizzled=True,
            source_object_id=trigger.source_object_id,
            source_on_battlefield_used_lki=not source_still_on_battlefield,
            target_id=target_id,
            damage_dealt=0,
        )
    return RoseRoomDamageResult(
        fizzled=False,
        source_object_id=trigger.source_object_id,
        source_on_battlefield_used_lki=not source_still_on_battlefield,
        target_id=target_id,
        damage_dealt=trigger.amount,
    )


# ---------------------------------------------------------------------------
# 3. Ruinous Intrusion
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RuinousIntrusionResult:
    fizzled: bool
    exiled_permanent_id: str | None
    exiled_mana_value_lki: int
    counter_target_id: str | None
    counters_placed: int


def resolve_ruinous_intrusion(
    *,
    caster: str,
    target_permanent_id: str,
    target_permanent_types: Iterable[str] | str,
    target_permanent_legal: bool,
    target_permanent_lki_mana_value: int,
    target_creature_id: str,
    target_creature_controller: str,
    target_creature_legal: bool,
    exiled_this_way: bool = True,
) -> RuinousIntrusionResult:
    """Resolve Ruinous Intrusion with CR 608.2b partial legality and LKI MV."""
    _require_non_empty_str(caster, "caster")
    _require_non_empty_str(target_permanent_id, "target_permanent_id")
    _require_non_empty_str(target_creature_id, "target_creature_id")
    _require_non_empty_str(target_creature_controller, "target_creature_controller")
    _require_bool(target_permanent_legal, "target_permanent_legal")
    _require_bool(target_creature_legal, "target_creature_legal")
    _require_bool(exiled_this_way, "exiled_this_way")
    lki_mv = _require_non_negative_int(
        target_permanent_lki_mana_value, "target_permanent_lki_mana_value"
    )

    types = _normalize_types(target_permanent_types)
    perm_type_ok = bool(types & {"artifact", "enchantment"})
    perm_ok = target_permanent_legal and perm_type_ok
    creature_ok = target_creature_legal and target_creature_controller == caster

    if not perm_ok and not creature_ok:
        return RuinousIntrusionResult(
            fizzled=True,
            exiled_permanent_id=None,
            exiled_mana_value_lki=0,
            counter_target_id=None,
            counters_placed=0,
        )

    exiled_id: str | None = None
    x_value = 0
    if perm_ok and exiled_this_way:
        exiled_id = target_permanent_id
        x_value = lki_mv

    counters_placed = x_value if creature_ok else 0
    return RuinousIntrusionResult(
        fizzled=False,
        exiled_permanent_id=exiled_id,
        exiled_mana_value_lki=x_value,
        counter_target_id=target_creature_id if creature_ok else None,
        counters_placed=counters_placed,
    )


# ---------------------------------------------------------------------------
# 4. Scrap Mastery
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ScrapMasteryResult:
    active_players: tuple[str, ...]
    exiled_from_graveyard: dict[str, tuple[str, ...]]
    sacrificed_artifacts: dict[str, tuple[str, ...]]
    replacement_exiled_on_sacrifice: dict[str, tuple[str, ...]]
    returned_to_battlefield: dict[str, tuple[str, ...]]


def resolve_scrap_mastery(
    *,
    active_players: Sequence[str],
    graveyard_artifacts_by_player: Mapping[str, Sequence[str]],
    battlefield_artifacts_by_player: Mapping[str, Sequence[str]],
    graveyard_exile_blocked_ids: Iterable[str] = (),
    sacrifice_replacement_exiled_ids: Iterable[str] = (),
    removed_from_exile_before_return_ids: Iterable[str] = (),
) -> ScrapMasteryResult:
    """Resolve Scrap Mastery in three strict sequential steps (CR 608.2f).

    Only cards exiled by step 1 are eligible to return in step 3. Artifacts
    sacrificed in step 2 that are exiled by a replacement effect (e.g., Rest
    in Peace) are NOT returned (ruling 2014-11-07 #31273).
    """
    if isinstance(active_players, (str, bytes)) or not active_players:
        raise P2B41Error("active_players must be a non-empty sequence of seats")
    seats = tuple(_require_non_empty_str(s, "active_player") for s in active_players)
    gy_blocked = frozenset(graveyard_exile_blocked_ids)
    sac_replaced = frozenset(sacrifice_replacement_exiled_ids)
    removed_exile = frozenset(removed_from_exile_before_return_ids)

    # Step 1: Each player exiles all artifact cards from their graveyard.
    exiled_from_gy: dict[str, tuple[str, ...]] = {}
    for seat in seats:
        cards = tuple(graveyard_artifacts_by_player.get(seat, ()))
        exiled_from_gy[seat] = tuple(cid for cid in cards if cid not in gy_blocked)

    # Step 2: Each player sacrifices all artifacts they control.
    sacrificed: dict[str, tuple[str, ...]] = {}
    replaced_on_sac: dict[str, tuple[str, ...]] = {}
    for seat in seats:
        arts = tuple(battlefield_artifacts_by_player.get(seat, ()))
        sacrificed[seat] = tuple(cid for cid in arts if cid not in sac_replaced)
        replaced_on_sac[seat] = tuple(cid for cid in arts if cid in sac_replaced)

    # Step 3: Each player puts all cards they exiled *this way* onto the battlefield.
    returned: dict[str, tuple[str, ...]] = {}
    for seat in seats:
        returned[seat] = tuple(
            cid for cid in exiled_from_gy[seat] if cid not in removed_exile
        )

    return ScrapMasteryResult(
        active_players=seats,
        exiled_from_graveyard=exiled_from_gy,
        sacrificed_artifacts=sacrificed,
        replacement_exiled_on_sacrifice=replaced_on_sac,
        returned_to_battlefield=returned,
    )


# ---------------------------------------------------------------------------
# 5. Sephiroth, Fallen Hero
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AttachedPermanentInfo:
    object_id: str
    controller: str
    kind: str  # "aura" or "equipment"


@dataclass(frozen=True, slots=True)
class CreatureModificationState:
    object_id: str
    controller: str
    is_creature: bool = True
    counters: Mapping[str, int] = None  # type: ignore[assignment]
    attached_auras: tuple[AttachedPermanentInfo, ...] = ()
    attached_equipment: tuple[AttachedPermanentInfo, ...] = ()


@dataclass(frozen=True, slots=True)
class JenovaCellsResult:
    counter_target_id: str | None
    cell_counter_placed: bool
    affected_modified_creature_ids: tuple[str, ...]
    base_power: int = SEPHIROTH_BASE_POWER
    base_toughness: int = SEPHIROTH_BASE_TOUGHNESS
    duration: str = "end_of_turn"


@dataclass(frozen=True, slots=True)
class TheReunionResult:
    activated: bool
    reason: str | None
    sacrificed_creature_id: str | None
    returned_object_id: str | None
    returned_tapped: bool
    generic_mana_paid: int


def is_creature_modified(
    *,
    controller: str,
    counters: Mapping[str, int] | None = None,
    attached_auras: Sequence[AttachedPermanentInfo] = (),
    attached_equipment: Sequence[AttachedPermanentInfo] = (),
) -> bool:
    """Evaluate CR 700.9 modified status per Sephiroth rulings 2025-06-06.

    - Any counter of any kind from any player -> modified (#64131).
    - Any Equipment attached regardless of controller -> modified (#64130).
    - An Aura attached ONLY if controlled by ``controller`` -> modified (#64129).
    """
    _require_non_empty_str(controller, "controller")
    norm_counters = _normalize_counter_map(counters)
    if norm_counters:
        return True
    if any(eq.kind.casefold() == "equipment" for eq in attached_equipment):
        return True
    if any(
        aura.kind.casefold() == "aura" and aura.controller == controller
        for aura in attached_auras
    ):
        return True
    return False


def compute_layer7_pt(
    *,
    base_power: int,
    base_toughness: int,
    set_base_pt_effects: Sequence[tuple[int, int]] = (),
    pt_modifiers: Sequence[tuple[int, int]] = (),
    plus_one_counters: int = 0,
    minus_one_counters: int = 0,
) -> tuple[int, int]:
    """Compute P/T showing Layer 7b overwrite vs Layer 7c/counter stacking."""
    power = int(base_power)
    toughness = int(base_toughness)
    for set_p, set_t in set_base_pt_effects:
        power, toughness = int(set_p), int(set_t)
    for mod_p, mod_t in pt_modifiers:
        power += int(mod_p)
        toughness += int(mod_t)
    p1 = _require_non_negative_int(plus_one_counters, "plus_one_counters")
    m1 = _require_non_negative_int(minus_one_counters, "minus_one_counters")
    power += p1 - m1
    toughness += p1 - m1
    return power, toughness


def resolve_jenova_cells_attack_trigger(
    *,
    controller: str,
    creatures: Sequence[CreatureModificationState],
    counter_target_id: str | None = None,
    counter_target_legal: bool = True,
) -> JenovaCellsResult:
    """Resolve Sephiroth's Jenova Cells attack trigger.

    Optional cell counter is applied first; then each modified creature you
    control receives base P/T 7/5 until end of turn.
    """
    _require_non_empty_str(controller, "controller")
    _require_bool(counter_target_legal, "counter_target_legal")

    placed_on: str | None = None
    if counter_target_id is not None and counter_target_legal:
        placed_on = counter_target_id

    affected: list[str] = []
    for c in creatures:
        if not c.is_creature or c.controller != controller:
            continue
        counters = dict(_normalize_counter_map(c.counters))
        if placed_on is not None and c.object_id == placed_on:
            counters[CELL_COUNTER] = counters.get(CELL_COUNTER, 0) + 1
        if is_creature_modified(
            controller=c.controller,
            counters=counters,
            attached_auras=c.attached_auras,
            attached_equipment=c.attached_equipment,
        ):
            affected.append(c.object_id)

    return JenovaCellsResult(
        counter_target_id=counter_target_id,
        cell_counter_placed=placed_on is not None,
        affected_modified_creature_ids=tuple(affected),
    )


def activate_the_reunion(
    *,
    sephiroth_object_id: str,
    sephiroth_zone: str,
    owner: str,
    activator: str,
    sacrifice_creature: CreatureModificationState,
    generic_mana_available: int,
) -> TheReunionResult:
    """Validate and resolve The Reunion activated ability from the graveyard."""
    _require_non_empty_str(sephiroth_object_id, "sephiroth_object_id")
    _require_non_empty_str(sephiroth_zone, "sephiroth_zone")
    _require_non_empty_str(owner, "owner")
    _require_non_empty_str(activator, "activator")
    mana = _require_non_negative_int(generic_mana_available, "generic_mana_available")

    def _deny(reason: str) -> TheReunionResult:
        return TheReunionResult(
            activated=False,
            reason=reason,
            sacrificed_creature_id=None,
            returned_object_id=None,
            returned_tapped=False,
            generic_mana_paid=0,
        )

    if sephiroth_zone.casefold() != "graveyard":
        return _deny("Sephiroth must be in the graveyard to activate The Reunion")
    if activator != owner:
        return _deny("Only Sephiroth's owner may activate The Reunion")
    if mana < SEPHIROTH_REUNION_GENERIC_COST:
        return _deny("Insufficient mana for The Reunion ({3} required)")
    if not sacrifice_creature.is_creature or sacrifice_creature.controller != owner:
        return _deny("Must sacrifice a creature you control")
    if not is_creature_modified(
        controller=sacrifice_creature.controller,
        counters=sacrifice_creature.counters,
        attached_auras=sacrifice_creature.attached_auras,
        attached_equipment=sacrifice_creature.attached_equipment,
    ):
        return _deny("Sacrificed creature must be modified")

    return TheReunionResult(
        activated=True,
        reason=None,
        sacrificed_creature_id=sacrifice_creature.object_id,
        returned_object_id=sephiroth_object_id,
        returned_tapped=True,
        generic_mana_paid=SEPHIROTH_REUNION_GENERIC_COST,
    )


# ---------------------------------------------------------------------------
# 6. Setzer, Wandering Gambler
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SetzerTokenCreation:
    controller: str
    token_spec: dict[str, Any]
    count: int
    tapped: bool


@dataclass(frozen=True, slots=True)
class SetzerCombatFlipResult:
    triggered: bool
    coin_flipped: bool
    won_flip: bool | None
    triggers_treasure_ability: bool


def resolve_setzer_etb(*, controller: str) -> SetzerTokenCreation:
    """When Setzer enters, create The Blackjack (3/3 legendary flying Vehicle, crew 2)."""
    _require_non_empty_str(controller, "controller")
    return SetzerTokenCreation(
        controller=controller,
        token_spec=THE_BLACKJACK_TOKEN_SPEC,
        count=1,
        tapped=False,
    )


def resolve_setzer_vehicle_combat_damage(
    *,
    setzer_controller: str,
    damaging_controller: str,
    damaging_types: Iterable[str] | str,
    damage_amount: int,
    target_is_player: bool,
    flip_outcome: str | None = None,
) -> SetzerCombatFlipResult:
    """Whenever a Vehicle you control deals combat damage to a player, flip a coin."""
    _require_non_empty_str(setzer_controller, "setzer_controller")
    _require_non_empty_str(damaging_controller, "damaging_controller")
    _require_bool(target_is_player, "target_is_player")
    dmg = _require_non_negative_int(damage_amount, "damage_amount")

    types = _normalize_types(damaging_types)
    if (
        damaging_controller != setzer_controller
        or "vehicle" not in types
        or not target_is_player
        or dmg <= 0
    ):
        return SetzerCombatFlipResult(
            triggered=False,
            coin_flipped=False,
            won_flip=None,
            triggers_treasure_ability=False,
        )

    if flip_outcome is None:
        return SetzerCombatFlipResult(
            triggered=True,
            coin_flipped=False,
            won_flip=None,
            triggers_treasure_ability=False,
        )

    norm_outcome = flip_outcome.strip().casefold()
    if norm_outcome not in {"win", "lose"}:
        raise P2B41Error(f"Invalid coin flip outcome: {flip_outcome!r}")
    won = norm_outcome == "win"
    return SetzerCombatFlipResult(
        triggered=True,
        coin_flipped=True,
        won_flip=won,
        triggers_treasure_ability=won,
    )


def resolve_setzer_coin_flip_win(
    *,
    controller: str,
    won: bool,
    flip_has_winner: bool = True,
) -> SetzerTokenCreation | None:
    """Create two tapped Treasure tokens when winning a coin flip.

    Per ruling 2025-06-06 (#54584), heads/tails-only flips do not have a
    winner/loser and do NOT trigger this ability.
    """
    _require_non_empty_str(controller, "controller")
    _require_bool(won, "won")
    _require_bool(flip_has_winner, "flip_has_winner")
    if not flip_has_winner or not won:
        return None
    return SetzerTokenCreation(
        controller=controller,
        token_spec=TREASURE_TOKEN_SPEC,
        count=SETZER_TREASURE_COUNT,
        tapped=True,
    )


# ---------------------------------------------------------------------------
# 7. Seven of Nine, Tertiary Adjunct
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SevenOfNineReflexiveTrigger:
    source_object_id: str
    source_controller: str
    counter_name: str = CHARGE_COUNTER
    amount: int = SEVEN_OF_NINE_CHARGE_COUNTERS
    min_targets: int = 0
    max_targets: int = 1
    target_chosen_on_stack: bool = True


@dataclass(frozen=True, slots=True)
class SevenOfNineLootResult:
    drawn_card_id: str
    discarded_card_id: str
    discarded_is_nonland: bool
    reflexive_trigger: SevenOfNineReflexiveTrigger | None


@dataclass(frozen=True, slots=True)
class SevenOfNineChargeResult:
    fizzled: bool
    target_id: str | None
    counter_name: str
    counters_placed: int


def can_activate_seven_of_nine(
    *,
    on_battlefield: bool,
    tapped: bool,
    summoning_sick: bool,
    has_haste: bool = False,
) -> tuple[bool, str | None]:
    """Check activation legality for Seven of Nine's ``{T}`` ability."""
    _require_bool(on_battlefield, "on_battlefield")
    _require_bool(tapped, "tapped")
    _require_bool(summoning_sick, "summoning_sick")
    _require_bool(has_haste, "has_haste")
    if not on_battlefield:
        return False, "Seven of Nine must be on the battlefield"
    if tapped:
        return False, "Seven of Nine is already tapped"
    if summoning_sick and not has_haste:
        return False, "Seven of Nine has summoning sickness"
    return True, None


def resolve_seven_of_nine_draw_discard(
    *,
    source_object_id: str,
    source_controller: str,
    drawn_card_id: str,
    discarded_card_id: str,
    discarded_card_types: Iterable[str] | str,
) -> SevenOfNineLootResult:
    """Resolve draw then discard; trigger reflexive charge-counter ability on nonland."""
    _require_non_empty_str(source_object_id, "source_object_id")
    _require_non_empty_str(source_controller, "source_controller")
    _require_non_empty_str(drawn_card_id, "drawn_card_id")
    _require_non_empty_str(discarded_card_id, "discarded_card_id")

    types = _normalize_types(discarded_card_types)
    is_nonland = "land" not in types
    reflexive = (
        SevenOfNineReflexiveTrigger(
            source_object_id=source_object_id,
            source_controller=source_controller,
        )
        if is_nonland
        else None
    )
    return SevenOfNineLootResult(
        drawn_card_id=drawn_card_id,
        discarded_card_id=discarded_card_id,
        discarded_is_nonland=is_nonland,
        reflexive_trigger=reflexive,
    )


def resolve_seven_of_nine_reflexive_trigger(
    trigger: SevenOfNineReflexiveTrigger,
    *,
    target_id: str | None,
    target_is_artifact: bool = True,
    target_on_battlefield: bool = True,
) -> SevenOfNineChargeResult:
    """Resolve Seven of Nine's reflexive trigger (up to one target artifact)."""
    _require_bool(target_is_artifact, "target_is_artifact")
    _require_bool(target_on_battlefield, "target_on_battlefield")
    if target_id is None:
        return SevenOfNineChargeResult(
            fizzled=False,
            target_id=None,
            counter_name=trigger.counter_name,
            counters_placed=0,
        )
    if not target_on_battlefield or not target_is_artifact:
        return SevenOfNineChargeResult(
            fizzled=True,
            target_id=target_id,
            counter_name=trigger.counter_name,
            counters_placed=0,
        )
    return SevenOfNineChargeResult(
        fizzled=False,
        target_id=target_id,
        counter_name=trigger.counter_name,
        counters_placed=trigger.amount,
    )


__all__ = [
    "AttachedPermanentInfo",
    "CELL_COUNTER",
    "CHARGE_COUNTER",
    "CreatureModificationState",
    "FAMILY_ID",
    "JenovaCellsResult",
    "MINUS_ONE_COUNTER",
    "P2B41Error",
    "P2_B41_CARDS",
    "P2_B41_SPEC_TABLE",
    "PLUS_ONE_COUNTER",
    "REYHAN_ENTRY_PLUS_ONE_COUNTERS",
    "ReyhanTransferResult",
    "ReyhanTransferTrigger",
    "RoseRoomDamageResult",
    "RoseRoomReflexiveDamageTrigger",
    "RoseRoomResolutionResult",
    "RoseRoomTurnState",
    "RuinousIntrusionResult",
    "SCHEMA_VERSION",
    "SEPHIROTH_BASE_POWER",
    "SEPHIROTH_BASE_TOUGHNESS",
    "SEPHIROTH_REUNION_GENERIC_COST",
    "SETZER_TREASURE_COUNT",
    "SEVEN_OF_NINE_CHARGE_COUNTERS",
    "ScrapMasteryResult",
    "SetzerCombatFlipResult",
    "SetzerTokenCreation",
    "SevenOfNineChargeResult",
    "SevenOfNineLootResult",
    "SevenOfNineReflexiveTrigger",
    "THE_BLACKJACK_TOKEN_SPEC",
    "TREASURE_TOKEN_SPEC",
    "TheReunionResult",
    "activate_the_reunion",
    "build_reyhan_death_or_command_trigger",
    "can_activate_seven_of_nine",
    "compute_layer7_pt",
    "has_partner_keyword",
    "is_creature_modified",
    "record_rose_room_countered_trigger",
    "resolve_jenova_cells_attack_trigger",
    "resolve_reyhan_transfer",
    "resolve_rose_room_alliance",
    "resolve_rose_room_reflexive_damage",
    "resolve_ruinous_intrusion",
    "resolve_scrap_mastery",
    "resolve_setzer_coin_flip_win",
    "resolve_setzer_etb",
    "resolve_setzer_vehicle_combat_damage",
    "resolve_seven_of_nine_draw_discard",
    "resolve_seven_of_nine_reflexive_trigger",
    "reyhan_entry_counters",
    "should_trigger_rose_room_alliance",
]

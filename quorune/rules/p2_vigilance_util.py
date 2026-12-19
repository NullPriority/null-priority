"""Shared-mechanic helpers for the ``p2-vigilance`` precon creature family.

Covers the six ``combat.attack.vigilance`` precon creatures:
- Adarkar Valkyrie (flying, vigilance; {T} delayed dies-this-turn return)
- Ambassador K'Ehleyr (vigilance; Parley beginning-of-combat reveal/draw/+1/+1)
- Kimahri, Valiant Guardian (vigilance; Ronso Rage counter/tap/optional copy)
- Riders of Gavony (vigilance; as-enters creature type choice, Human protection)
- Tariel, Reckoner of Souls (flying, vigilance; {T} random opponent graveyard reanimate)
- Yennett, Cryptic Sovereign (flying, vigilance, menace; attack reveal/odd free-cast/draw)

Pure, deterministic, fail-closed helpers designed to integrate cleanly with
``quorune.tap_state`` without modifying core engine or registry files.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import random
from typing import Any

from ..tap_state import VIGILANCE_KEYWORD

CAPABILITY_ID = "combat.attack.vigilance"
FAMILY_ID = "p2-vigilance"

VIGILANCE_FAMILY_CARDS: tuple[str, ...] = (
    "Adarkar Valkyrie",
    "Ambassador K'Ehleyr",
    "Kimahri, Valiant Guardian",
    "Riders of Gavony",
    "Tariel, Reckoner of Souls",
    "Yennett, Cryptic Sovereign",
)

RONSO_RAGE_ABILITY_TEXT = (
    "Ronso Rage — At the beginning of combat on your turn, put a +1/+1 counter "
    "on Kimahri and tap target creature an opponent controls. Then you may have "
    "Kimahri become a copy of that creature, except its name is Kimahri, Valiant "
    "Guardian and it has vigilance and this ability."
)

# Card types and supertypes that must never be accepted as a chosen creature type
# (CR 205.3m; Riders of Gavony ruling 2012-05-01).
_NON_CREATURE_TYPE_WORDS: frozenset[str] = frozenset(
    {
        "artifact",
        "basic",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "kindred",
        "land",
        "legendary",
        "ongoing",
        "planeswalker",
        "scheme",
        "snow",
        "sorcery",
        "tribal",
        "vanguard",
        "world",
    }
)


class P2VigilanceError(ValueError):
    """Raised when a ``p2-vigilance`` helper receives malformed or illegal input."""


def _require_non_empty_str(value: Any, label: str) -> str:
    if type(value) is not str or not value.strip():
        raise P2VigilanceError(f"{label} must be a non-empty string")
    return value


def _normalize_keywords(keywords: Iterable[str]) -> frozenset[str]:
    if isinstance(keywords, (str, bytes)) or not isinstance(keywords, Iterable):
        raise P2VigilanceError("keywords must be an iterable of strings")
    result: set[str] = set()
    for kw in keywords:
        if type(kw) is not str:
            raise P2VigilanceError("keywords entries must be strings")
        stripped = kw.strip().casefold()
        if stripped:
            result.add(stripped)
    return frozenset(result)


def _normalize_types(raw_types: Iterable[str] | str) -> frozenset[str]:
    if isinstance(raw_types, str):
        # Split on em-dash / hyphen to handle full type lines safely.
        cleaned = raw_types.replace("—", " ").replace("-", " ")
        return frozenset(tok.strip().casefold() for tok in cleaned.split() if tok.strip())
    if isinstance(raw_types, bytes) or not isinstance(raw_types, Iterable):
        raise P2VigilanceError("types must be a string or iterable of strings")
    result: set[str] = set()
    for entry in raw_types:
        if type(entry) is not str:
            raise P2VigilanceError("type entries must be strings")
        stripped = entry.strip().casefold()
        if stripped:
            result.add(stripped)
    return frozenset(result)


def _extract_subtypes(raw_types: Iterable[str] | str) -> frozenset[str]:
    if isinstance(raw_types, str):
        if "—" in raw_types:
            right = raw_types.split("—", 1)[1]
            return _normalize_types(right.split())
        if " - " in raw_types:
            right = raw_types.split(" - ", 1)[1]
            return _normalize_types(right.split())
        return frozenset(t for t in _normalize_types(raw_types) if t not in _NON_CREATURE_TYPE_WORDS)
    return _normalize_types(raw_types)


# ---------------------------------------------------------------------------
# Shared Vigilance Combat / Tap-Ability Helpers (CR 508.1f, 702.20a-c)
# ---------------------------------------------------------------------------

def has_vigilance_keyword(keywords: Iterable[str]) -> bool:
    """Return True when the effective keyword snapshot includes vigilance."""
    return VIGILANCE_KEYWORD in _normalize_keywords(keywords)


def vigilance_can_attack_and_activate_tap(
    keywords: Iterable[str],
    *,
    tapped: bool,
    summoning_sick: bool = False,
) -> bool:
    """Return True if a creature can declare as attacker and still pay a ``{T}`` cost.

    Applies to Adarkar Valkyrie and Tariel, Reckoner of Souls: attacking does not
    tap a creature with vigilance (CR 702.20b), leaving its ``{T}`` ability available
    during the same combat or later in the turn (provided it is not summoning sick).
    """
    if type(tapped) is not bool or type(summoning_sick) is not bool:
        raise P2VigilanceError("tapped and summoning_sick must be booleans")
    if tapped or summoning_sick:
        return False
    return has_vigilance_keyword(keywords)


def is_nonland_card(types_or_line: Iterable[str] | str) -> bool:
    """Return True when the card's types do not include ``land``."""
    return "land" not in _normalize_types(types_or_line)


# ---------------------------------------------------------------------------
# 1. Adarkar Valkyrie (CR 603.7, 700.4, 111.7)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AdarkarDelayedReturnRecord:
    """One-shot delayed trigger created by Adarkar Valkyrie's ``{T}`` ability."""

    controller: str
    source_id: str
    target_object_id: str
    target_logical_object_id: str
    target_is_token: bool
    turn_number: int
    consumed: bool = False
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise P2VigilanceError("AdarkarDelayedReturnRecord requires schema_version=1")
        _require_non_empty_str(self.controller, "controller")
        _require_non_empty_str(self.source_id, "source_id")
        _require_non_empty_str(self.target_object_id, "target_object_id")
        _require_non_empty_str(self.target_logical_object_id, "target_logical_object_id")
        if self.target_object_id == self.source_id:
            raise P2VigilanceError("Adarkar Valkyrie cannot target itself")
        if type(self.target_is_token) is not bool:
            raise P2VigilanceError("target_is_token must be a boolean")
        if type(self.turn_number) is not int or self.turn_number < 0:
            raise P2VigilanceError("turn_number must be a non-negative integer")
        if type(self.consumed) is not bool:
            raise P2VigilanceError("consumed must be a boolean")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "controller": self.controller,
            "source_id": self.source_id,
            "target_object_id": self.target_object_id,
            "target_logical_object_id": self.target_logical_object_id,
            "target_is_token": self.target_is_token,
            "turn_number": self.turn_number,
            "consumed": self.consumed,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AdarkarDelayedReturnRecord:
        expected = {
            "schema_version",
            "controller",
            "source_id",
            "target_object_id",
            "target_logical_object_id",
            "target_is_token",
            "turn_number",
            "consumed",
        }
        if not isinstance(data, Mapping) or set(data) != expected:
            raise P2VigilanceError("Malformed AdarkarDelayedReturnRecord payload")
        return cls(**dict(data))


def create_adarkar_delayed_return(
    *,
    controller: str,
    source_id: str,
    target_object_id: str,
    target_logical_object_id: str,
    target_zone: str,
    target_types: Iterable[str] | str,
    target_is_token: bool,
    turn_number: int,
) -> AdarkarDelayedReturnRecord:
    """Create a validated delayed return record for Adarkar Valkyrie.

    Enforces: target is a creature on the battlefield other than Adarkar Valkyrie.
    Tokens are legal targets (2006-07-15 ruling).
    """
    _require_non_empty_str(target_zone, "target_zone")
    if target_zone.casefold() != "battlefield":
        raise P2VigilanceError("Adarkar Valkyrie target must be on the battlefield")
    if "creature" not in _normalize_types(target_types):
        raise P2VigilanceError("Adarkar Valkyrie target must be a creature")
    return AdarkarDelayedReturnRecord(
        controller=controller,
        source_id=source_id,
        target_object_id=target_object_id,
        target_logical_object_id=target_logical_object_id,
        target_is_token=target_is_token,
        turn_number=turn_number,
    )


def resolve_adarkar_death_event(
    record: AdarkarDelayedReturnRecord,
    *,
    event_turn: int,
    died_logical_object_id: str,
    to_zone: str,
    still_in_graveyard: bool = True,
) -> tuple[AdarkarDelayedReturnRecord, dict[str, Any] | None]:
    """Evaluate a zone-change event against an Adarkar Valkyrie delayed trigger.

    Returns ``(updated_record, return_action_or_none)``.
    Tokens cease to exist in the graveyard (CR 111.7) so the trigger is consumed
    without producing a battlefield return action.
    """
    if record.consumed or event_turn != record.turn_number:
        return record, None
    if to_zone.casefold() != "graveyard":
        return record, None
    if died_logical_object_id != record.target_logical_object_id:
        return record, None

    consumed = AdarkarDelayedReturnRecord(
        controller=record.controller,
        source_id=record.source_id,
        target_object_id=record.target_object_id,
        target_logical_object_id=record.target_logical_object_id,
        target_is_token=record.target_is_token,
        turn_number=record.turn_number,
        consumed=True,
        schema_version=record.schema_version,
    )
    if record.target_is_token or not still_in_graveyard:
        return consumed, None
    action = {
        "op": "return_to_battlefield",
        "card_logical_object_id": record.target_logical_object_id,
        "from_zone": "graveyard",
        "controller": record.controller,
        "source_id": record.source_id,
    }
    return consumed, action


# ---------------------------------------------------------------------------
# 2. Ambassador K'Ehleyr — Parley (CR 507.1, 121.1)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ParleyRevealEntry:
    player: str
    revealed_card_id: str | None
    is_nonland: bool
    drawn: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "player": self.player,
            "revealed_card_id": self.revealed_card_id,
            "is_nonland": self.is_nonland,
            "drawn": self.drawn,
        }


@dataclass(frozen=True, slots=True)
class ParleyResolution:
    controller: str
    source_id: str
    reveals: tuple[ParleyRevealEntry, ...]
    nonland_count: int
    counters_to_add: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "source_id": self.source_id,
            "reveals": [entry.to_dict() for entry in self.reveals],
            "nonland_count": self.nonland_count,
            "counters_to_add": self.counters_to_add,
        }


def resolve_parley_combat_trigger(
    *,
    controller: str,
    source_id: str,
    active_seats: Sequence[str],
    top_cards_by_player: Mapping[str, Mapping[str, Any] | None],
    source_on_battlefield: bool = True,
) -> ParleyResolution:
    """Resolve Ambassador K'Ehleyr's Parley beginning-of-combat trigger.

    Each player in ``active_seats`` reveals the top card of their library (if any),
    then draws a card. Each revealed nonland card adds one +1/+1 counter to K'Ehleyr
    if K'Ehleyr is still on the battlefield.
    """
    _require_non_empty_str(controller, "controller")
    _require_non_empty_str(source_id, "source_id")
    if not active_seats:
        raise P2VigilanceError("active_seats must be non-empty")
    if type(source_on_battlefield) is not bool:
        raise P2VigilanceError("source_on_battlefield must be a boolean")

    entries: list[ParleyRevealEntry] = []
    nonland_count = 0
    for seat in active_seats:
        _require_non_empty_str(seat, "seat")
        top = top_cards_by_player.get(seat)
        if top is None:
            entries.append(
                ParleyRevealEntry(
                    player=seat,
                    revealed_card_id=None,
                    is_nonland=False,
                    drawn=False,
                )
            )
            continue
        card_id = _require_non_empty_str(top.get("card_id"), f"top card_id for {seat}")
        types = top.get("type_line", top.get("types", ()))
        nonland = is_nonland_card(types)
        if nonland:
            nonland_count += 1
        entries.append(
            ParleyRevealEntry(
                player=seat,
                revealed_card_id=card_id,
                is_nonland=nonland,
                drawn=True,
            )
        )

    return ParleyResolution(
        controller=controller,
        source_id=source_id,
        reveals=tuple(entries),
        nonland_count=nonland_count,
        counters_to_add=nonland_count if source_on_battlefield else 0,
    )


# ---------------------------------------------------------------------------
# 3. Kimahri, Valiant Guardian — Ronso Rage (CR 507.1, 608.2b, 707.2, 707.9)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RonsoRageResult:
    resolved: bool
    counters_added: int
    tapped_target_id: str | None
    became_copy: bool
    copy_characteristics: dict[str, Any] | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "resolved": self.resolved,
            "counters_added": self.counters_added,
            "tapped_target_id": self.tapped_target_id,
            "became_copy": self.became_copy,
            "copy_characteristics": (
                dict(self.copy_characteristics) if self.copy_characteristics is not None else None
            ),
        }


def build_kimahri_copy_characteristics(target_copiable_values: Mapping[str, Any]) -> dict[str, Any]:
    """Compute Kimahri's copiable values after Ronso Rage (CR 707.2, 707.9a/b).

    Copies only printed/copiable characteristics (excluding tapped state, counters,
    attached Auras/Equipment, and non-copy modifiers). Forces:
    - name = ``"Kimahri, Valiant Guardian"``
    - keywords includes ``"Vigilance"``
    - abilities includes Ronso Rage
    - X in mana cost treated as 0 (ruling 2025-06-06)
    """
    if not isinstance(target_copiable_values, Mapping):
        raise P2VigilanceError("target_copiable_values must be a mapping")

    raw_keywords = target_copiable_values.get("keywords", ())
    norm_keywords = _normalize_keywords(raw_keywords)
    keywords = sorted(set(str(k).strip() for k in raw_keywords if str(k).strip()))
    if VIGILANCE_KEYWORD not in norm_keywords:
        keywords.append("Vigilance")

    raw_abilities = target_copiable_values.get("abilities", ())
    if isinstance(raw_abilities, (str, bytes)) or not isinstance(raw_abilities, Iterable):
        raise P2VigilanceError("abilities must be an iterable of strings")
    abilities = [str(a) for a in raw_abilities]
    if RONSO_RAGE_ABILITY_TEXT not in abilities:
        abilities.append(RONSO_RAGE_ABILITY_TEXT)

    # Copy only copiable keys; drop transient battlefield state if caller passed extras.
    mana_cost = str(target_copiable_values.get("mana_cost", ""))
    mana_value = target_copiable_values.get("mana_value", 0)
    if type(mana_value) is bool or not isinstance(mana_value, (int, float)):
        raise P2VigilanceError("mana_value must be numeric")

    return {
        "name": "Kimahri, Valiant Guardian",
        "mana_cost": mana_cost,
        "mana_value": int(mana_value),
        "x_value": 0 if "{X}" in mana_cost.upper() else None,
        "type_line": str(target_copiable_values.get("type_line", "")),
        "colors": list(target_copiable_values.get("colors", ())),
        "power": target_copiable_values.get("power"),
        "toughness": target_copiable_values.get("toughness"),
        "keywords": keywords,
        "abilities": abilities,
        "is_token": False,
    }


def resolve_ronso_rage_trigger(
    *,
    controller: str,
    source_on_battlefield: bool,
    target_id: str,
    target_controller: str,
    target_on_battlefield: bool,
    target_types: Iterable[str] | str,
    target_copiable_values: Mapping[str, Any],
    choose_to_copy: bool,
) -> RonsoRageResult:
    """Resolve Kimahri's Ronso Rage trigger.

    Ruling 2025-06-06: If the target is illegal on resolution (not on battlefield,
    not a creature, or not controlled by an opponent), the entire ability fizzles:
    no +1/+1 counter is added and Kimahri does not become a copy.
    """
    _require_non_empty_str(controller, "controller")
    _require_non_empty_str(target_id, "target_id")
    _require_non_empty_str(target_controller, "target_controller")
    if type(choose_to_copy) is not bool:
        raise P2VigilanceError("choose_to_copy must be a boolean")

    target_is_legal = (
        target_on_battlefield
        and target_controller != controller
        and "creature" in _normalize_types(target_types)
    )
    if not target_is_legal:
        return RonsoRageResult(
            resolved=False,
            counters_added=0,
            tapped_target_id=None,
            became_copy=False,
            copy_characteristics=None,
        )

    copy_chars = (
        build_kimahri_copy_characteristics(target_copiable_values)
        if (choose_to_copy and source_on_battlefield)
        else None
    )
    return RonsoRageResult(
        resolved=True,
        counters_added=1 if source_on_battlefield else 0,
        tapped_target_id=target_id,
        became_copy=copy_chars is not None,
        copy_characteristics=copy_chars,
    )


# ---------------------------------------------------------------------------
# 4. Riders of Gavony (CR 614.12, 702.16)
# ---------------------------------------------------------------------------

def is_valid_creature_type(
    chosen_type: Any,
    known_creature_types: Iterable[str] | None = None,
) -> bool:
    """Return True if ``chosen_type`` is a valid creature type name.

    Rejects blank strings and non-creature card types/supertypes (ruling 2012-05-01).
    When ``known_creature_types`` is provided, checks exact case-insensitive membership.
    """
    if type(chosen_type) is not str:
        return False
    normalized = chosen_type.strip().casefold()
    if not normalized or " " in normalized or normalized in _NON_CREATURE_TYPE_WORDS:
        return False
    if known_creature_types is not None:
        allowed = {t.strip().casefold() for t in known_creature_types if isinstance(t, str) and t.strip()}
        return normalized in allowed
    return True


@dataclass(frozen=True, slots=True)
class RidersOfGavonyProtection:
    """State snapshot for Riders of Gavony's as-enters choice and static grant."""

    controller: str
    source_id: str
    chosen_creature_type: str
    active: bool = True

    def __post_init__(self) -> None:
        _require_non_empty_str(self.controller, "controller")
        _require_non_empty_str(self.source_id, "source_id")
        if not is_valid_creature_type(self.chosen_creature_type):
            raise P2VigilanceError(
                f"Riders of Gavony requires a valid creature type, got {self.chosen_creature_type!r}"
            )
        if type(self.active) is not bool:
            raise P2VigilanceError("active must be a boolean")

    @property
    def normalized_chosen_type(self) -> str:
        return self.chosen_creature_type.strip().casefold()


def has_protection_from_source(
    *,
    protected_controller: str,
    protected_types: Iterable[str] | str,
    source_types: Iterable[str] | str,
    riders: RidersOfGavonyProtection,
) -> bool:
    """Return True when Riders of Gavony grants protection against ``source``.

    Applies only while Riders is active on the battlefield, the protected permanent
    is a Human creature controlled by Riders' controller, AND the source is a creature
    bearing the chosen creature type (non-creature Kindred spells are NOT covered).
    """
    if not riders.active or protected_controller != riders.controller:
        return False
    def_types = _normalize_types(protected_types)
    def_subtypes = _extract_subtypes(protected_types)
    if "creature" not in def_types or "human" not in def_subtypes:
        return False
    src_types = _normalize_types(source_types)
    if "creature" not in src_types:
        return False
    src_subtypes = _extract_subtypes(source_types)
    return riders.normalized_chosen_type in src_subtypes


def can_block_with_riders_protection(
    *,
    attacker_controller: str,
    attacker_types: Iterable[str] | str,
    blocker_types: Iterable[str] | str,
    riders: RidersOfGavonyProtection,
) -> bool:
    """CR 702.16f: returns False if the blocker is a creature of the chosen type."""
    return not has_protection_from_source(
        protected_controller=attacker_controller,
        protected_types=attacker_types,
        source_types=blocker_types,
        riders=riders,
    )


def prevents_damage_with_riders_protection(
    *,
    recipient_controller: str,
    recipient_types: Iterable[str] | str,
    damage_source_types: Iterable[str] | str,
    riders: RidersOfGavonyProtection,
) -> bool:
    """CR 702.16e: returns True if damage from a creature of the chosen type is prevented."""
    return has_protection_from_source(
        protected_controller=recipient_controller,
        protected_types=recipient_types,
        source_types=damage_source_types,
        riders=riders,
    )


def can_target_with_riders_protection(
    *,
    target_controller: str,
    target_types: Iterable[str] | str,
    source_types: Iterable[str] | str,
    riders: RidersOfGavonyProtection,
) -> bool:
    """CR 702.16b: returns False if a creature ability of the chosen type targets a protected Human."""
    return not has_protection_from_source(
        protected_controller=target_controller,
        protected_types=target_types,
        source_types=source_types,
        riders=riders,
    )


# ---------------------------------------------------------------------------
# 5. Tariel, Reckoner of Souls (ruling 2011-09-22)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TarielReanimationResult:
    controller: str
    target_opponent: str
    chosen_card_id: str | None
    chosen_index: int | None
    candidate_count: int
    put_onto_battlefield: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "target_opponent": self.target_opponent,
            "chosen_card_id": self.chosen_card_id,
            "chosen_index": self.chosen_index,
            "candidate_count": self.candidate_count,
            "put_onto_battlefield": self.put_onto_battlefield,
        }


def resolve_tariel_ability(
    *,
    controller: str,
    target_opponent: str,
    active_seats: Sequence[str],
    graveyard_cards: Sequence[Mapping[str, Any]],
    seed: int | str | None = None,
    chosen_index: int | None = None,
) -> TarielReanimationResult:
    """Resolve Tariel, Reckoner of Souls's ``{T}`` ability deterministically.

    Ruling 2011-09-22: The only target is the opponent; the creature card is
    chosen at random from among creature cards in that opponent's graveyard upon
    resolution. Provide ``seed`` for deterministic replay or ``chosen_index`` when
    replaying a recorded choice.
    """
    _require_non_empty_str(controller, "controller")
    _require_non_empty_str(target_opponent, "target_opponent")
    if target_opponent == controller:
        raise P2VigilanceError("Tariel must target an opponent, not its controller")
    if target_opponent not in active_seats:
        raise P2VigilanceError(f"Tariel target opponent {target_opponent!r} is not an active seat")

    creatures = [
        card
        for card in graveyard_cards
        if "creature" in _normalize_types(card.get("type_line", card.get("types", ())))
    ]
    if not creatures:
        return TarielReanimationResult(
            controller=controller,
            target_opponent=target_opponent,
            chosen_card_id=None,
            chosen_index=None,
            candidate_count=0,
            put_onto_battlefield=False,
        )

    if chosen_index is not None:
        if type(chosen_index) is not int or not (0 <= chosen_index < len(creatures)):
            raise P2VigilanceError("chosen_index out of range for creature candidates")
        idx = chosen_index
    else:
        rng = random.Random(seed)
        idx = rng.randrange(len(creatures))

    card_id = _require_non_empty_str(creatures[idx].get("card_id"), "chosen graveyard card_id")
    return TarielReanimationResult(
        controller=controller,
        target_opponent=target_opponent,
        chosen_card_id=card_id,
        chosen_index=idx,
        candidate_count=len(creatures),
        put_onto_battlefield=True,
    )


# ---------------------------------------------------------------------------
# 6. Yennett, Cryptic Sovereign (CR 118.9, 107.3b, 305.9, ruling 2018-07-13)
# ---------------------------------------------------------------------------

def is_odd_mana_value(mana_value: Any) -> bool:
    """Return True iff ``mana_value`` is a non-negative odd integer."""
    if type(mana_value) is bool:
        raise P2VigilanceError("mana_value must not be a boolean")
    if isinstance(mana_value, float) and mana_value.is_integer():
        mana_value = int(mana_value)
    if type(mana_value) is not int or mana_value < 0:
        raise P2VigilanceError(f"mana_value must be a non-negative integer, got {mana_value!r}")
    return mana_value % 2 == 1


@dataclass(frozen=True, slots=True)
class YennettTriggerResult:
    revealed_card_id: str | None
    mana_value: int | None
    eligible_for_free_cast: bool
    cast_without_paying: bool
    drew_card: bool
    x_value: int | None
    allow_alternative_cost: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "revealed_card_id": self.revealed_card_id,
            "mana_value": self.mana_value,
            "eligible_for_free_cast": self.eligible_for_free_cast,
            "cast_without_paying": self.cast_without_paying,
            "drew_card": self.drew_card,
            "x_value": self.x_value,
            "allow_alternative_cost": self.allow_alternative_cost,
        }


def resolve_yennett_attack_trigger(
    *,
    top_card: Mapping[str, Any] | None,
    choose_to_cast: bool,
) -> YennettTriggerResult:
    """Resolve Yennett, Cryptic Sovereign's attack trigger.

    Ruling 2018-07-13:
    - Reveals top card without changing zones.
    - May cast it without paying its mana cost if its mana value is odd and it is
      not a land (CR 305.9).
    - If cast without paying its mana cost: X must be 0 (CR 107.3b) and no
      alternative costs may be chosen.
    - If not cast (even MV, land, declined, or empty library): draw a card.
    """
    if type(choose_to_cast) is not bool:
        raise P2VigilanceError("choose_to_cast must be a boolean")

    if top_card is None:
        return YennettTriggerResult(
            revealed_card_id=None,
            mana_value=None,
            eligible_for_free_cast=False,
            cast_without_paying=False,
            drew_card=True,
            x_value=None,
            allow_alternative_cost=False,
        )

    card_id = _require_non_empty_str(top_card.get("card_id"), "revealed card_id")
    raw_mv = top_card.get("mana_value", 0)
    odd = is_odd_mana_value(raw_mv)
    mv_int = int(raw_mv)
    types = top_card.get("type_line", top_card.get("types", ()))
    is_land = not is_nonland_card(types)
    eligible = odd and not is_land
    mana_cost = str(top_card.get("mana_cost", ""))

    if eligible and choose_to_cast:
        return YennettTriggerResult(
            revealed_card_id=card_id,
            mana_value=mv_int,
            eligible_for_free_cast=True,
            cast_without_paying=True,
            drew_card=False,
            x_value=0 if "{X}" in mana_cost.upper() else None,
            allow_alternative_cost=False,
        )

    return YennettTriggerResult(
        revealed_card_id=card_id,
        mana_value=mv_int,
        eligible_for_free_cast=eligible,
        cast_without_paying=False,
        drew_card=True,
        x_value=None,
        allow_alternative_cost=False,
    )

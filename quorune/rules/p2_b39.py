"""Shared-mechanic helpers for the ``p2-b39`` card batch.

Cards covered:
- Oona, Queen of the Fae (X hybrid activated mill-exile with resolution-time color choice + Faerie Rogue tokens)
- Oros, the Avenger (combat damage trigger, optional {2}{W} pay -> 3 damage to each nonwhite creature)
- Parapet Thrasher (Dragon combat-damage modal trigger, per-turn unique mode tracking, max 3/turn)
- Parting Thoughts (destroy target creature, count post-SBA counters, draw X and lose X life)
- Patron of the Nezumi (Rat offering cost reduction, permanent-to-opponent-graveyard life-loss trigger)
- Praetor's Counsel (return graveyard to hand, self-exile, timestamped no-max-hand-size modifier)
- Predators' Hour (EOT snapshot grant of menace + face-down impulse exile with any-color mana spending)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
from typing import Any

from .p2_common import non_empty_str, require_nonneg_int

FAMILY_ID = "p2-b39"

FAMILY_CARDS = (
    "Oona, Queen of the Fae",
    "Oros, the Avenger",
    "Parapet Thrasher",
    "Parting Thoughts",
    "Patron of the Nezumi",
    "Praetor's Counsel",
    "Predators' Hour",
)

VALID_COLORS = ("W", "U", "B", "R", "G")


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _normalize_colors(raw_colors: Iterable[str] | None) -> tuple[str, ...]:
    if not raw_colors:
        return ()
    seen: set[str] = set()
    ordered: list[str] = []
    for c in raw_colors:
        norm = str(c).strip().upper()
        if norm in VALID_COLORS and norm not in seen:
            seen.add(norm)
            ordered.append(norm)
    return tuple(ordered)


# ---------------------------------------------------------------------------
# Oona, Queen of the Fae ({3}{U/B}{U/B}{U/B}, 5/5 Legendary Creature — Faerie Wizard)
# ---------------------------------------------------------------------------

OONA_FAERIE_ROGUE_TOKEN: dict[str, Any] = {
    "name": "Faerie Rogue",
    "type_line": "Token Creature — Faerie Rogue",
    "power": 1,
    "toughness": 1,
    "colors": ("U", "B"),
    "keywords": ("Flying",),
}


def validate_oona_activation(
    controller: str,
    target_opponent: str | None,
    seats: Sequence[str],
    x_value: int,
    *,
    target_has_shroud: bool = False,
    target_has_hexproof: bool = False,
) -> tuple[bool, str | None]:
    """Validate targeting and X value when activating Oona's ``{X}{U/B}`` ability.

    Per 2008-05-01 ruling, the opponent is targeted at activation, while the color
    is not chosen until the ability resolves.
    """
    if controller not in seats:
        return False, "unknown_controller"
    if isinstance(x_value, bool) or not isinstance(x_value, int) or x_value < 0:
        return False, "invalid_x_value"
    if not target_opponent or target_opponent not in seats:
        return False, "unknown_target_opponent"
    if target_opponent == controller:
        return False, "target_must_be_opponent"
    if target_has_shroud:
        return False, "target_has_shroud"
    if target_has_hexproof:
        return False, "target_has_hexproof"
    return True, None


def resolve_oona_ability(
    source_ref: str,
    controller: str,
    target_opponent: str,
    x_value: int,
    target_library: Sequence[Mapping[str, Any]],
    chosen_color: str,
) -> tuple[bool, str | None, dict[str, Any]]:
    """Resolve Oona, Queen of the Fae's activated ability.

    Index 0 of ``target_library`` is the top card. A multicolor card matching
    ``chosen_color`` counts once. Tokens enter under ``controller``'s control.
    """
    color = str(chosen_color).strip().upper()
    if color not in VALID_COLORS:
        return False, "invalid_chosen_color", {}
    if isinstance(x_value, bool) or not isinstance(x_value, int) or x_value < 0:
        return False, "invalid_x_value", {}

    exile_count = min(x_value, len(target_library))
    exiled_cards = [dict(card) for card in target_library[:exile_count]]
    remaining_library = [dict(card) for card in target_library[exile_count:]]

    matched = sum(
        1 for card in exiled_cards if color in _normalize_colors(card.get("colors"))
    )
    tokens = [
        {**dict(OONA_FAERIE_ROGUE_TOKEN), "controller": controller, "source_ref": source_ref}
        for _ in range(matched)
    ]
    return True, "resolved", {
        "source_ref": source_ref,
        "controller": controller,
        "target_opponent": target_opponent,
        "chosen_color": color,
        "exiled_cards": exiled_cards,
        "remaining_library": remaining_library,
        "matching_count": matched,
        "tokens_created": tokens,
    }


# ---------------------------------------------------------------------------
# Oros, the Avenger ({3}{R}{W}{B}, 6/6 Legendary Creature — Dragon)
# ---------------------------------------------------------------------------


def oros_trigger_fires(event: Mapping[str, Any]) -> bool:
    """Return True if ``event`` represents Oros dealing combat damage to a player."""
    return (
        bool(event.get("is_combat_damage", False))
        and str(event.get("target_type", "")).strip().casefold() == "player"
        and int(event.get("amount", 0)) > 0
    )


def resolve_oros_trigger(
    source_ref: str,
    controller: str,
    creatures: Sequence[Mapping[str, Any]],
    *,
    paid_cost: bool = False,
    oros_has_deathtouch: bool = False,
    oros_has_lifelink: bool = False,
) -> dict[str, Any]:
    """Resolve Oros, the Avenger's optional ``{2}{W}`` combat-damage trigger.

    Deals 3 damage to each nonwhite creature on the battlefield (white and
    multicolor-white creatures, including Oros itself, are spared).
    """
    if not paid_cost:
        return {
            "source_ref": source_ref,
            "controller": controller,
            "status": "declined",
            "damage_events": [],
            "life_gain": 0,
        }

    damage_events: list[dict[str, Any]] = []
    total_dealt = 0
    for creature in creatures:
        if not creature.get("is_creature", True):
            continue
        colors = _normalize_colors(creature.get("colors"))
        if "W" in colors:
            continue
        if creature.get("damage_prevented", False):
            continue
        amount = 3
        total_dealt += amount
        damage_events.append(
            {
                "source_ref": source_ref,
                "target_id": creature["id"],
                "amount": amount,
                "is_combat_damage": False,
                "deathtouch": bool(oros_has_deathtouch),
            }
        )

    return {
        "source_ref": source_ref,
        "controller": controller,
        "status": "resolved",
        "damage_events": damage_events,
        "life_gain": total_dealt if oros_has_lifelink else 0,
    }


# ---------------------------------------------------------------------------
# Parapet Thrasher ({2}{R}{R}, 4/3 Creature — Dragon)
# ---------------------------------------------------------------------------

DRAGON_MODES_CAPABILITY = "trigger.combat_damage.dragon_modal_once_per_turn_three_modes"
DRAGON_MODES_VERSION = 4
DRAGON_MODES_MECHANIC = "controlled-dragon-combat-damage-modes"
DRAGON_MODES_DEPENDENCIES = (
    DRAGON_MODES_CAPABILITY, "choice.modal.fixed_nonrepeating", "choice.modal.distinct_trigger_modes_this_turn",
    "trigger.event.normalized_damage", "trigger.event.normalized_public_action", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "target.revalidate_resolution", "permanent.destroy.effect",
    "damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki",
    "zone.impulse_access.fixed", "zone.change.destination_replacement",
)


def dragon_combat_modes():
    from .modal_selection import DISTINCT_TURN_TRIGGER_MODES_FIELD

    return {
        "mode_count": 1, "min_modes": 1, "max_modes": 1,
        DISTINCT_TURN_TRIGGER_MODES_FIELD: DRAGON_MODES_VERSION,
        "modes": {
            "mode_1": {
                "groups": [{"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                            "types_any": ["artifact"], "id": "mode_1_target_1",
                            "controller_seat": "$context.target"}],
                "effects": [{"op": "destroy", "card": "$target.0"}],
                "mechanics": ["cr-115-targets", "destroy-permanent"],
            },
            "mode_2": {
                "groups": [],
                "effects": [{"op": "damage_each_opponent", "source": "$source", "amount": 4,
                             "exclude_original_damaged_player": True, "_original_damaged_player": "$context.target"}],
                "mechanics": ["cr-120-damage"],
            },
            "mode_3": {
                "groups": [],
                "effects": [{"op": "fixed_impulse_access", "player": "$controller", "count": 1,
                             "duration": "until_end_of_turn"}],
                "mechanics": ["fixed-impulse-access"],
            },
        },
    }


def uses_dragon_combat_modes(schema):
    from .modal_selection import DISTINCT_TURN_TRIGGER_MODES_FIELD

    return isinstance(schema, Mapping) and schema.get(DISTINCT_TURN_TRIGGER_MODES_FIELD) == DRAGON_MODES_VERSION


def exact_dragon_combat_modes(schema):
    from ..replacement.immutable import FrozenMap

    if not uses_dragon_combat_modes(schema) or FrozenMap(schema) != FrozenMap(dragon_combat_modes()):
        return False
    modes = schema["modes"]
    damage = modes["mode_2"]["effects"][0]
    return (type(modes["mode_1"]["groups"][0]["count"]) is int
            and type(damage["amount"]) is int and damage["exclude_original_damaged_player"] is True
            and type(modes["mode_3"]["effects"][0]["count"]) is int)


def dragon_mode_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import FrozenMap
    from .controlled_subtype_damage_batch import COMBAT_EVENT, opposing_subtype_combat_condition

    if ((program.event, program.active_zone) != (COMBAT_EVENT, "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(opposing_subtype_combat_condition("dragon"))
            or not exact_dragon_combat_modes(program.target_schema)
            or not {DRAGON_MODES_MECHANIC, CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or program.effects or program.handlers or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError("The three modes require the original controlled Dragon combat damage occurrence")
    return DRAGON_MODES_DEPENDENCIES


PARAPET_THRASHER_MODES = (
    "destroy_artifact",
    "damage_other_opponents",
    "impulse_exile",
)


@dataclass(frozen=True, slots=True)
class ParapetThrasherTurnState:
    """Per-source, per-turn chosen-mode state for Parapet Thrasher."""

    source_ref: str
    controller: str
    turn_number: int
    chosen_modes: tuple[str, ...] = ()
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("ParapetThrasherTurnState requires schema_version=1")
        non_empty_str(self.source_ref, "source_ref", strip=False)
        non_empty_str(self.controller, "controller", strip=False)
        require_nonneg_int(self.turn_number, "turn_number")
        if len(set(self.chosen_modes)) != len(self.chosen_modes):
            raise ValueError("chosen_modes cannot contain duplicates")
        for mode in self.chosen_modes:
            if mode not in PARAPET_THRASHER_MODES:
                raise ValueError(f"Unknown mode {mode!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_ref": self.source_ref,
            "controller": self.controller,
            "turn_number": self.turn_number,
            "chosen_modes": list(self.chosen_modes),
        }

    @classmethod
    def from_dict(cls, value: Any) -> ParapetThrasherTurnState:
        expected = {
            "schema_version",
            "source_ref",
            "controller",
            "turn_number",
            "chosen_modes",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("ParapetThrasherTurnState fields are closed")
        return cls(
            schema_version=value["schema_version"],
            source_ref=value["source_ref"],
            controller=value["controller"],
            turn_number=value["turn_number"],
            chosen_modes=tuple(value["chosen_modes"]),
        )


def parapet_thrasher_trigger_batches(
    combat_damage_events: Sequence[Mapping[str, Any]],
    controller: str,
    seats: Sequence[str],
) -> tuple[str, ...]:
    """Return damaged opponents that trigger Parapet Thrasher (one trigger per opponent).

    Matches: 'Whenever one or more Dragons you control deal combat damage to an opponent'.
    """
    opponents = {s for s in seats if s != controller}
    damaged: list[str] = []
    seen: set[str] = set()
    for event in combat_damage_events:
        if not event.get("is_combat_damage", False):
            continue
        if int(event.get("amount", 0)) <= 0:
            continue
        if event.get("source_controller") != controller:
            continue
        subtypes = {str(s).strip().casefold() for s in event.get("source_subtypes", ())}
        if "dragon" not in subtypes:
            continue
        target = event.get("target_player")
        if target in opponents and target not in seen:
            seen.add(target)
            damaged.append(target)
    return tuple(damaged)


def available_parapet_thrasher_modes(state: ParapetThrasherTurnState) -> tuple[str, ...]:
    """Return modes that have not yet been chosen this turn."""
    return tuple(m for m in PARAPET_THRASHER_MODES if m not in state.chosen_modes)


def resolve_parapet_thrasher_trigger(
    state: ParapetThrasherTurnState,
    *,
    damaged_opponent: str,
    seats: Sequence[str],
    chosen_mode: str | None = None,
    target_artifact: Mapping[str, Any] | None = None,
    controller_library: Sequence[Mapping[str, Any]] = (),
) -> tuple[ParapetThrasherTurnState, str, dict[str, Any]]:
    """Resolve one instance of Parapet Thrasher's modal trigger.

    Per 2025-04-04 ruling: if all three modes have already been chosen this turn,
    no mode can be chosen and the instance is removed from the stack doing nothing.
    """
    remaining = available_parapet_thrasher_modes(state)
    if not remaining:
        return state, "no_modes_available", {"removed_from_stack": True}

    if chosen_mode not in PARAPET_THRASHER_MODES:
        return state, "invalid_mode", {}
    if chosen_mode not in remaining:
        return state, "mode_already_chosen_this_turn", {}

    new_state = ParapetThrasherTurnState(
        source_ref=state.source_ref,
        controller=state.controller,
        turn_number=state.turn_number,
        chosen_modes=state.chosen_modes + (chosen_mode,),
    )

    if chosen_mode == "destroy_artifact":
        if target_artifact is None:
            return state, "missing_target_artifact", {}
        if not target_artifact.get("is_artifact", False):
            return state, "target_not_artifact", {}
        if target_artifact.get("controller") != damaged_opponent:
            return state, "target_wrong_controller", {}
        if target_artifact.get("shroud", False):
            return state, "target_has_shroud", {}
        if target_artifact.get("hexproof", False) and target_artifact.get("controller") != state.controller:
            return state, "target_has_hexproof", {}
        destroyed = not bool(target_artifact.get("indestructible", False))
        return new_state, "resolved", {
            "mode": chosen_mode,
            "target_id": target_artifact.get("id"),
            "destroyed": destroyed,
        }

    if chosen_mode == "damage_other_opponents":
        other_opponents = [
            seat for seat in seats if seat != state.controller and seat != damaged_opponent
        ]
        damage_events = [
            {
                "source_ref": state.source_ref,
                "target_player": opp,
                "amount": 4,
                "is_combat_damage": False,
            }
            for opp in other_opponents
        ]
        return new_state, "resolved", {
            "mode": chosen_mode,
            "damage_events": damage_events,
        }

    # impulse_exile
    if not controller_library:
        return new_state, "resolved", {
            "mode": chosen_mode,
            "exiled_card": None,
            "play_grant": None,
        }
    top_card = dict(controller_library[0])
    remaining_library = [dict(c) for c in controller_library[1:]]
    return new_state, "resolved", {
        "mode": chosen_mode,
        "exiled_card": top_card,
        "remaining_library": remaining_library,
        "play_grant": {
            "controller": state.controller,
            "card_id": top_card.get("id"),
            "expires_turn": state.turn_number,
            "respects_timing_rules": True,
            "pays_all_costs": True,
        },
    }


# ---------------------------------------------------------------------------
# Parting Thoughts ({2}{B}, Sorcery)
# ---------------------------------------------------------------------------


def parting_thoughts_counter_count(creature: Mapping[str, Any]) -> int:
    """Count all counters on ``creature`` after +1/+1 and -1/-1 SBA cancellation.

    Per 2016-11-08 rulings: counts every kind of counter, ignores non-counter
    buffs/Auras/Equipment, and cancels equal numbers of +1/+1 and -1/-1 counters.
    """
    raw = creature.get("counters", {})
    if not isinstance(raw, Mapping):
        return 0
    counts: dict[str, int] = {}
    for k, v in raw.items():
        n = int(v)
        if n > 0:
            counts[str(k)] = n

    plus = counts.get("+1/+1", 0)
    minus = counts.get("-1/-1", 0)
    cancel = min(plus, minus)
    if cancel > 0:
        counts["+1/+1"] = plus - cancel
        counts["-1/-1"] = minus - cancel

    return sum(v for v in counts.values() if v > 0)


def validate_parting_thoughts_target(
    creature: Mapping[str, Any] | None,
    caster_seat: str,
) -> tuple[bool, str | None]:
    """Check whether ``creature`` is a legal target for Parting Thoughts."""
    if creature is None:
        return False, "missing_target"
    if not creature.get("is_creature", True):
        return False, "target_not_creature"
    if creature.get("shroud", False):
        return False, "target_has_shroud"
    if creature.get("hexproof", False) and creature.get("controller") != caster_seat:
        return False, "target_has_hexproof"
    return True, None


def resolve_parting_thoughts(
    source_ref: str,
    caster_seat: str,
    creature: Mapping[str, Any] | None,
) -> tuple[bool, str | None, dict[str, Any]]:
    """Resolve Parting Thoughts: destroy target creature, draw X, lose X life."""
    ok, reason = validate_parting_thoughts_target(creature, caster_seat)
    if not ok:
        return False, reason, {}
    assert creature is not None
    x = parting_thoughts_counter_count(creature)
    indestructible = bool(creature.get("indestructible", False))
    return True, "resolved", {
        "source_ref": source_ref,
        "caster": caster_seat,
        "target_id": creature.get("id"),
        "destroyed": not indestructible,
        "indestructible": indestructible,
        "counter_count": x,
        "draw_cards": x,
        "lose_life": x,
    }


# ---------------------------------------------------------------------------
# Patron of the Nezumi ({5}{B}{B}, 6/6 Legendary Creature — Spirit)
# ---------------------------------------------------------------------------

PATRON_OF_THE_NEZUMI_MANA_COST: dict[str, int] = {
    "generic": 5,
    "W": 0,
    "U": 0,
    "B": 2,
    "R": 0,
    "G": 0,
}


def compute_rat_offering_cost(rat_mana_cost: Mapping[str, int]) -> dict[str, int]:
    """Compute Patron of the Nezumi's cost when offering a Rat (CR 702.48a).

    Matching colored mana pips reduce Patron's ``{B}`` pips first; generic mana
    and any unmatched/excess colored pips reduce Patron's generic cost.
    """
    patron_b = PATRON_OF_THE_NEZUMI_MANA_COST["B"]
    patron_generic = PATRON_OF_THE_NEZUMI_MANA_COST["generic"]

    rat_b = max(0, int(rat_mana_cost.get("B", 0)))
    b_cancelled = min(patron_b, rat_b)
    remaining_b = patron_b - b_cancelled
    excess_b = rat_b - b_cancelled

    other_pips = sum(
        max(0, int(rat_mana_cost.get(c, 0))) for c in ("W", "U", "R", "G", "C")
    )
    rat_generic = max(0, int(rat_mana_cost.get("generic", 0)))

    total_generic_reduction = rat_generic + other_pips + excess_b
    remaining_generic = max(0, patron_generic - total_generic_reduction)

    return {"generic": remaining_generic, "B": remaining_b}


def can_cast_patron_with_offering(
    sacrificed_permanent: Mapping[str, Any] | None,
    *,
    has_priority: bool = True,
) -> tuple[bool, str | None]:
    """Check whether Patron of the Nezumi can be cast via Rat offering."""
    if not has_priority:
        return False, "no_priority"
    if sacrificed_permanent is None:
        return False, "missing_sacrificed_rat"
    subtypes = {str(s).strip().casefold() for s in sacrificed_permanent.get("subtypes", ())}
    type_line = str(sacrificed_permanent.get("type_line", "")).casefold()
    if "rat" not in subtypes and "rat" not in type_line.split():
        return False, "not_a_rat"
    return True, None


def resolve_patron_nezumi_triggers(
    controller: str,
    graveyard_events: Sequence[Mapping[str, Any]],
    *,
    source_id: str | None = None,
) -> dict[str, Any]:
    """Resolve Patron of the Nezumi's triggered ability for a batch of zone moves.

    Per 2005-02-01 ruling: triggers even if Patron itself (``source_id``) is put
    into a graveyard simultaneously with other permanents.
    """
    life_loss: dict[str, int] = {}
    trigger_count = 0
    patron_died_in_batch = False

    for event in graveyard_events:
        if source_id is not None and event.get("id") == source_id:
            patron_died_in_batch = True
        if str(event.get("from_zone", "")).strip().casefold() != "battlefield":
            continue
        if str(event.get("to_zone", "")).strip().casefold() != "graveyard":
            continue
        if not event.get("is_permanent", True):
            continue
        owner = event.get("owner")
        if not owner or owner == controller:
            continue
        life_loss[str(owner)] = life_loss.get(str(owner), 0) + 1
        trigger_count += 1

    return {
        "controller": controller,
        "trigger_count": trigger_count,
        "life_loss_by_opponent": life_loss,
        "patron_died_in_batch": patron_died_in_batch,
    }


# ---------------------------------------------------------------------------
# Praetor's Counsel ({5}{G}{G}{G}, Sorcery)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HandSizeModifier:
    """Timestamped maximum-hand-size modifier (CR 613 / 2011-06-01 ruling)."""

    source_ref: str
    kind: str  # "no_max" | "set" | "delta"
    value: int | None
    timestamp: int
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("HandSizeModifier requires schema_version=1")
        if self.kind not in ("no_max", "set", "delta"):
            raise ValueError(f"Invalid HandSizeModifier kind {self.kind!r}")
        if self.kind == "no_max" and self.value is not None:
            raise ValueError("no_max modifier must have value=None")
        if self.kind in ("set", "delta") and (
            isinstance(self.value, bool) or not isinstance(self.value, int)
        ):
            raise ValueError(f"{self.kind} modifier requires an integer value")
        if isinstance(self.timestamp, bool) or not isinstance(self.timestamp, int):
            raise ValueError("timestamp must be an integer")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_ref": self.source_ref,
            "kind": self.kind,
            "value": self.value,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, value: Any) -> HandSizeModifier:
        expected = {"schema_version", "source_ref", "kind", "value", "timestamp"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("HandSizeModifier fields are closed")
        return cls(
            schema_version=value["schema_version"],
            source_ref=value["source_ref"],
            kind=value["kind"],
            value=value["value"],
            timestamp=value["timestamp"],
        )


def resolve_praetors_counsel(
    source_ref: str,
    caster_seat: str,
    graveyard: Sequence[Mapping[str, Any]],
    hand: Sequence[Mapping[str, Any]],
    *,
    timestamp: int,
) -> dict[str, Any]:
    """Resolve Praetor's Counsel: return all graveyard cards, exile self, grant no max hand size."""
    returned = [dict(card) for card in graveyard]
    new_hand = [dict(card) for card in hand] + returned
    modifier = HandSizeModifier(
        source_ref=source_ref,
        kind="no_max",
        value=None,
        timestamp=timestamp,
    )
    return {
        "source_ref": source_ref,
        "caster": caster_seat,
        "returned_cards": returned,
        "new_graveyard": [],
        "new_hand": new_hand,
        "exiled_self": True,
        "hand_size_modifier": modifier,
    }


def compute_effective_max_hand_size(
    modifiers: Sequence[HandSizeModifier],
    *,
    base: int = 7,
) -> int | None:
    """Apply hand-size modifiers in timestamp order.

    Returns ``None`` when there is no maximum hand size. Per 2011-06-01 rulings,
    delta modifiers after a ``no_max`` effect have no effect, whereas a later
    ``set`` modifier overrides ``no_max``.
    """
    current: int | None = base
    for mod in sorted(modifiers, key=lambda m: (m.timestamp, m.source_ref)):
        if mod.kind == "no_max":
            current = None
        elif mod.kind == "set":
            assert mod.value is not None
            current = mod.value
        elif mod.kind == "delta":
            if current is not None:
                assert mod.value is not None
                current = max(0, current + mod.value)
    return current


# ---------------------------------------------------------------------------
# Predators' Hour ({1}{B}, Sorcery)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PredatorsHourExiledCard:
    """Face-down exiled card granted by Predators' Hour."""

    card_id: str
    owner: str
    controller_permission: str
    face_down: bool = True
    any_color_mana_to_cast: bool = True
    exiled_by_source_ref: str = ""
    schema_version: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "card_id": self.card_id,
            "owner": self.owner,
            "controller_permission": self.controller_permission,
            "face_down": self.face_down,
            "any_color_mana_to_cast": self.any_color_mana_to_cast,
            "exiled_by_source_ref": self.exiled_by_source_ref,
        }

    @classmethod
    def from_dict(cls, value: Any) -> PredatorsHourExiledCard:
        expected = {
            "schema_version",
            "card_id",
            "owner",
            "controller_permission",
            "face_down",
            "any_color_mana_to_cast",
            "exiled_by_source_ref",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("PredatorsHourExiledCard fields are closed")
        return cls(
            schema_version=value["schema_version"],
            card_id=value["card_id"],
            owner=value["owner"],
            controller_permission=value["controller_permission"],
            face_down=bool(value["face_down"]),
            any_color_mana_to_cast=bool(value["any_color_mana_to_cast"]),
            exiled_by_source_ref=str(value["exiled_by_source_ref"]),
        )


def apply_predators_hour_grant(
    source_ref: str,
    controller: str,
    creatures: Sequence[Mapping[str, Any]],
    *,
    turn_number: int,
) -> dict[str, Any]:
    """Snapshot creatures controlled by ``controller`` at resolution and grant menace + exile trigger."""
    affected_ids = tuple(
        str(c["id"])
        for c in creatures
        if c.get("is_creature", True) and c.get("controller") == controller
    )
    return {
        "source_ref": source_ref,
        "controller": controller,
        "affected_creature_ids": affected_ids,
        "granted_keyword": "Menace",
        "expires_turn": turn_number,
    }


def resolve_predators_hour_combat_damage(
    grant: Mapping[str, Any],
    attacker_id: str,
    damaged_player: str,
    target_library: Sequence[Mapping[str, Any]],
    *,
    event_source_ref: str = "",
) -> tuple[PredatorsHourExiledCard | None, list[dict[str, Any]]]:
    """Exile the top card of ``damaged_player``'s library face down if ``attacker_id`` has the grant."""
    if attacker_id not in grant.get("affected_creature_ids", ()):
        return None, [dict(c) for c in target_library]
    if not target_library:
        return None, []
    top = target_library[0]
    remaining = [dict(c) for c in target_library[1:]]
    exiled = PredatorsHourExiledCard(
        card_id=str(top["id"]),
        owner=damaged_player,
        controller_permission=str(grant["controller"]),
        face_down=True,
        any_color_mana_to_cast=True,
        exiled_by_source_ref=event_source_ref or str(grant.get("source_ref", "")),
    )
    return exiled, remaining


def predators_hour_public_view(
    exiled: PredatorsHourExiledCard,
    viewer_seat: str,
    card_info: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Privacy-safe view of a card exiled face down by Predators' Hour."""
    can_view = viewer_seat == exiled.controller_permission
    return {
        "card_id": exiled.card_id if can_view else None,
        "owner": exiled.owner,
        "controller_permission": exiled.controller_permission,
        "face_down": exiled.face_down,
        "visible_to_viewer": can_view,
        "card_info": dict(card_info) if (can_view and card_info is not None) else None,
    }


def can_play_predators_hour_exiled_card(
    exiled: PredatorsHourExiledCard,
    player_seat: str,
    *,
    is_land: bool = False,
    is_active_player: bool = False,
    is_main_phase: bool = False,
    stack_empty: bool = False,
    land_plays_remaining: int = 0,
    has_instant_timing: bool = False,
    mana_available: int = 0,
    mana_cost_total: int = 0,
) -> tuple[bool, str | None]:
    """Enforce normal timing permissions and costs when playing a Predators' Hour exiled card."""
    if player_seat != exiled.controller_permission:
        return False, "not_permitted_player"
    if is_land:
        if not (is_active_player and is_main_phase and stack_empty):
            return False, "illegal_land_timing"
        if land_plays_remaining <= 0:
            return False, "no_land_plays_remaining"
        return True, None
    if not has_instant_timing and not (is_active_player and is_main_phase and stack_empty):
        return False, "illegal_spell_timing"
    if mana_available < mana_cost_total:
        return False, "insufficient_mana"
    return True, None

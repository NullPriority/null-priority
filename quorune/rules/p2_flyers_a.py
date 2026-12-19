"""Shared-mechanic helpers for the ``p2-flyers-a`` flying precon threat family.

Cards covered:
- Angelic Sleuth (already exact in oracle IR; documented & tested as baseline)
- Archangel of Strife (linked APNAP war/peace enters choice + static P/T grant)
- Combat Calligrapher (reuses ``attacker_declared_defender_token`` + Inkling restriction)
- Conundrum Sphinx (APNAP card-name choice + simultaneous top-card reveal, privacy-safe)
- Djinn of Infinite Deceits (non-combat ``{T}`` exchange control of two nonlegendary creatures)
- Dragon Whelp (``{R}`` +1/+0 until EOT; 4th+ activation schedules delayed end-step sacrifice)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
from typing import Any

from ..util import stable_json_bytes
from . import attacker_declared_defender_token as _addt

FAMILY_ID = "p2-flyers-a"

FAMILY_CARDS = (
    "Angelic Sleuth",
    "Archangel of Strife",
    "Combat Calligrapher",
    "Conundrum Sphinx",
    "Djinn of Infinite Deceits",
    "Dragon Whelp",
)

ALREADY_EXACT_CARDS = ("Angelic Sleuth",)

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


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


# ---------------------------------------------------------------------------
# Archangel of Strife (linked enters choice: war -> +3/+0, peace -> +0/+3)
# ---------------------------------------------------------------------------

ARCHANGEL_OF_STRIFE_CHOICES = ("war", "peace")
WAR_BONUS: tuple[int, int] = (3, 0)
PEACE_BONUS: tuple[int, int] = (0, 3)


@dataclass(frozen=True, slots=True)
class ArchangelChoiceState:
    """Linked per-instance choices made as an Archangel of Strife enters."""

    source_ref: str
    choices: tuple[tuple[str, str], ...]
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("ArchangelChoiceState requires schema_version=1")
        if type(self.source_ref) is not str or not self.source_ref:
            raise ValueError("ArchangelChoiceState requires a non-empty source_ref")
        seen: set[str] = set()
        for seat, choice in self.choices:
            if type(seat) is not str or not seat:
                raise ValueError("ArchangelChoiceState seat must be a non-empty string")
            if seat in seen:
                raise ValueError(f"Duplicate seat {seat!r} in ArchangelChoiceState")
            if choice not in ARCHANGEL_OF_STRIFE_CHOICES:
                raise ValueError(f"Invalid Archangel of Strife choice {choice!r}")
            seen.add(seat)

    def choice_for(self, seat: str) -> str | None:
        for s, c in self.choices:
            if s == seat:
                return c
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_ref": self.source_ref,
            "choices": [[s, c] for s, c in self.choices],
        }

    @classmethod
    def from_dict(cls, value: Any) -> ArchangelChoiceState:
        expected = {"schema_version", "source_ref", "choices"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("ArchangelChoiceState fields are closed")
        raw_choices = value["choices"]
        if not isinstance(raw_choices, (list, tuple)):
            raise ValueError("ArchangelChoiceState choices must be a sequence")
        parsed: list[tuple[str, str]] = []
        for entry in raw_choices:
            if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                raise ValueError("ArchangelChoiceState choice entry must be a 2-tuple")
            parsed.append((entry[0], entry[1]))
        return cls(
            schema_version=value["schema_version"],
            source_ref=value["source_ref"],
            choices=tuple(parsed),
        )


def record_archangel_entry_choices(
    source_ref: str,
    seats: Sequence[str],
    active_seat: str,
    chooser: Callable[[str, tuple[tuple[str, str], ...]], str],
) -> ArchangelChoiceState:
    """Collect war/peace choices in APNAP order; later players see earlier choices."""
    order = apnap_order(seats, active_seat)
    recorded: list[tuple[str, str]] = []
    for seat in order:
        raw = chooser(seat, tuple(recorded))
        if not isinstance(raw, str):
            raise ValueError(f"Choice for {seat!r} must be a string")
        normalized = raw.strip().casefold()
        if normalized not in ARCHANGEL_OF_STRIFE_CHOICES:
            raise ValueError(f"Player {seat!r} must choose 'war' or 'peace', got {raw!r}")
        recorded.append((seat, normalized))
    return ArchangelChoiceState(source_ref=source_ref, choices=tuple(recorded))


def archangel_pt_bonus(state: ArchangelChoiceState, controller_seat: str) -> tuple[int, int]:
    """Return the P/T bonus granted by one Archangel instance to ``controller_seat``."""
    choice = state.choice_for(controller_seat)
    if choice == "war":
        return WAR_BONUS
    if choice == "peace":
        return PEACE_BONUS
    return (0, 0)


def combined_archangel_pt_bonus(
    states: Iterable[ArchangelChoiceState],
    controller_seat: str,
) -> tuple[int, int]:
    """Sum linked P/T bonuses across all Archangel of Strife instances on the battlefield."""
    power = 0
    toughness = 0
    for state in states:
        dp, dt = archangel_pt_bonus(state, controller_seat)
        power += dp
        toughness += dt
    return (power, toughness)


def remove_archangel_instance(
    states: Iterable[ArchangelChoiceState],
    source_ref: str,
) -> tuple[ArchangelChoiceState, ...]:
    """Remove an Archangel's choice state immediately when it leaves the battlefield."""
    return tuple(state for state in states if state.source_ref != source_ref)


# ---------------------------------------------------------------------------
# Combat Calligrapher (reuses attacker_declared_defender_token)
# ---------------------------------------------------------------------------

COMBAT_CALLIGRAPHER_TOKEN_DEFINITION: dict[str, Any] = {
    "quantity": 1,
    "name": "Inkling",
    "characteristics": {
        "type_line": "Token Creature — Inkling",
        "power": "2",
        "toughness": "1",
        "colors": ["W", "B"],
        "keywords": ["Flying"],
    },
}


def combat_calligrapher_token_effect() -> dict[str, Any]:
    """Return the exact token-creation effect reusing ``attacker_declared_defender_token``."""
    return _addt.token_effect(COMBAT_CALLIGRAPHER_TOKEN_DEFINITION)


def combat_calligrapher_triggers(
    calligrapher_controller: str,
    seats: Sequence[str],
    attacking_player: str,
    attacked_players: Sequence[str],
) -> tuple[dict[str, Any], ...]:
    """Return one typed trigger payload per opponent of ``calligrapher_controller`` attacked."""
    if calligrapher_controller not in seats:
        raise ValueError(f"Unknown calligrapher_controller {calligrapher_controller!r}")
    if attacking_player not in seats:
        raise ValueError(f"Unknown attacking_player {attacking_player!r}")
    triggers: list[dict[str, Any]] = []
    seen_defenders: set[str] = set()
    for defender in attacked_players:
        if defender not in seats:
            raise ValueError(f"Unknown attacked player {defender!r}")
        if defender == attacking_player:
            raise ValueError("A player cannot attack themselves")
        if defender == calligrapher_controller or defender in seen_defenders:
            continue
        seen_defenders.add(defender)
        triggers.append(
            {
                "event": _addt.DIRECT_PLAYER_ATTACK_EVENT,
                "source_controller": calligrapher_controller,
                "token_controller": attacking_player,
                "defending_player": defender,
                "tapped": True,
                "attacking": True,
                "effect": combat_calligrapher_token_effect(),
            }
        )
    return tuple(triggers)


def combat_calligrapher_can_attack(
    calligrapher_controller: str,
    attacker_subtypes: Iterable[str],
    *,
    defender_seat: str | None = None,
    defending_planeswalker_controller: str | None = None,
) -> bool:
    """Enforce ``Inklings can't attack you or planeswalkers you control.``"""
    normalized = {s.strip().casefold() for s in attacker_subtypes if isinstance(s, str)}
    if "inkling" not in normalized:
        return True
    if defender_seat == calligrapher_controller:
        return False
    if defending_planeswalker_controller == calligrapher_controller:
        return False
    return True


# ---------------------------------------------------------------------------
# Conundrum Sphinx (APNAP card-name choice + simultaneous reveal, privacy-safe)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ConundrumRevealOutcome:
    """Public outcome for one player resolving Conundrum Sphinx's attack trigger."""

    seat: str
    chosen_name: str
    revealed_card_id: str | None
    revealed_card_name: str | None
    destination: str
    matched: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "seat": self.seat,
            "chosen_name": self.chosen_name,
            "revealed_card_id": self.revealed_card_id,
            "revealed_card_name": self.revealed_card_name,
            "destination": self.destination,
            "matched": self.matched,
        }


@dataclass(frozen=True, slots=True)
class ConundrumResolution:
    """Immutable result of resolving Conundrum Sphinx's attack trigger."""

    source_ref: str
    outcomes: tuple[ConundrumRevealOutcome, ...]
    public_reveals: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_ref": self.source_ref,
            "outcomes": [o.to_dict() for o in self.outcomes],
            "public_reveals": [dict(r) for r in self.public_reveals],
        }


def resolve_conundrum_sphinx_trigger(
    source_ref: str,
    seats: Sequence[str],
    active_seat: str,
    libraries: Mapping[str, Sequence[Mapping[str, str]]],
    hands: Mapping[str, Sequence[Mapping[str, str]]],
    chooser: Callable[[str, tuple[tuple[str, str], ...]], str],
) -> tuple[dict[str, tuple[dict[str, str], ...]], dict[str, tuple[dict[str, str], ...]], ConundrumResolution]:
    """Resolve Conundrum Sphinx's trigger without exposing hidden library cards during naming.

    Each player names a card in APNAP order knowing only earlier players' chosen names.
    Then each player simultaneously reveals the top card of their library (index 0).
    If it matches *that player's own* chosen name (case-insensitive), it moves to their hand;
    otherwise it moves to the bottom of their library.
    """
    order = apnap_order(seats, active_seat)
    chosen: list[tuple[str, str]] = []
    for seat in order:
        raw_name = chooser(seat, tuple(chosen))
        if type(raw_name) is not str or not raw_name.strip():
            raise ValueError(f"Player {seat!r} must choose a non-empty card name")
        chosen.append((seat, raw_name.strip()))

    chosen_by_seat = dict(chosen)
    new_libraries: dict[str, tuple[dict[str, str], ...]] = {
        seat: tuple(dict(card) for card in libraries.get(seat, ()))
        for seat in seats
    }
    new_hands: dict[str, tuple[dict[str, str], ...]] = {
        seat: tuple(dict(card) for card in hands.get(seat, ()))
        for seat in seats
    }

    # Simultaneous peek before mutating any zone.
    revealed_tops: dict[str, dict[str, str] | None] = {
        seat: (dict(new_libraries[seat][0]) if new_libraries[seat] else None)
        for seat in order
    }

    outcomes: list[ConundrumRevealOutcome] = []
    public_reveals: list[dict[str, Any]] = []
    for seat in order:
        target_name = chosen_by_seat[seat]
        top = revealed_tops[seat]
        if top is None:
            outcomes.append(
                ConundrumRevealOutcome(
                    seat=seat,
                    chosen_name=target_name,
                    revealed_card_id=None,
                    revealed_card_name=None,
                    destination="none",
                    matched=False,
                )
            )
            continue
        card_id = top["id"]
        card_name = top["name"]
        matched = card_name.strip().casefold() == target_name.casefold()
        rest = new_libraries[seat][1:]
        if matched:
            new_libraries[seat] = rest
            new_hands[seat] = new_hands[seat] + (top,)
            destination = "hand"
        else:
            new_libraries[seat] = rest + (top,)
            destination = "bottom"
        outcomes.append(
            ConundrumRevealOutcome(
                seat=seat,
                chosen_name=target_name,
                revealed_card_id=card_id,
                revealed_card_name=card_name,
                destination=destination,
                matched=matched,
            )
        )
        public_reveals.append(
            {
                "seat": seat,
                "card_id": card_id,
                "card_name": card_name,
                "destination": destination,
            }
        )

    resolution = ConundrumResolution(
        source_ref=source_ref,
        outcomes=tuple(outcomes),
        public_reveals=tuple(public_reveals),
    )
    return new_libraries, new_hands, resolution


def conundrum_public_view(resolution: ConundrumResolution, viewer_seat: str) -> dict[str, Any]:
    """Return a privacy-safe view of a Conundrum Sphinx resolution for ``viewer_seat``."""
    del viewer_seat  # All revealed cards and chosen names are public once resolved.
    return resolution.to_dict()


# ---------------------------------------------------------------------------
# Djinn of Infinite Deceits (non-combat {T}: exchange two nonlegendary creatures)
# ---------------------------------------------------------------------------

COMBAT_STEPS = frozenset(
    {
        "beginning_of_combat",
        "declare_attackers",
        "declare_blockers",
        "combat_damage",
        "end_of_combat",
    }
)


def can_activate_djinn_exchange(
    *,
    phase: str,
    step: str,
    tapped: bool,
    has_summoning_sickness: bool,
    has_haste: bool = False,
) -> tuple[bool, str | None]:
    """Check timing, tap cost, and summoning sickness for Djinn of Infinite Deceits."""
    if phase.strip().casefold() == "combat" or step.strip().casefold() in COMBAT_STEPS:
        return False, "cannot_activate_during_combat"
    if tapped:
        return False, "already_tapped"
    if has_summoning_sickness and not has_haste:
        return False, "summoning_sickness"
    return True, None


def _is_legal_djinn_target(
    creature: Mapping[str, Any] | None,
    *,
    activator: str | None = None,
) -> tuple[bool, str | None]:
    if creature is None:
        return False, "missing_target"
    if not creature.get("is_creature", True):
        return False, "not_a_creature"
    if creature.get("legendary", False):
        return False, "target_is_legendary"
    if creature.get("shroud", False):
        return False, "target_has_shroud"
    if activator is not None and creature.get("hexproof", False) and creature.get("controller") != activator:
        return False, "target_has_hexproof"
    return True, None


def validate_djinn_targets(
    creatures: Mapping[str, Mapping[str, Any]],
    target_a: str,
    target_b: str,
    activator: str,
) -> tuple[bool, str | None]:
    """Validate two distinct nonlegendary creature targets (activator need not control either)."""
    if target_a == target_b:
        return False, "targets_must_be_distinct"
    for tid in (target_a, target_b):
        ok, reason = _is_legal_djinn_target(creatures.get(tid), activator=activator)
        if not ok:
            return False, reason
    return True, None


def resolve_djinn_exchange(
    creatures: Mapping[str, Mapping[str, Any]],
    target_a: str,
    target_b: str,
    *,
    activator: str | None = None,
) -> tuple[dict[str, dict[str, Any]], str]:
    """Resolve CR 701.10 exchange of control between two nonlegendary creatures."""
    updated = {ref: dict(data) for ref, data in creatures.items()}
    ok_a, _ = _is_legal_djinn_target(updated.get(target_a), activator=activator)
    ok_b, _ = _is_legal_djinn_target(updated.get(target_b), activator=activator)
    if not ok_a and not ok_b:
        return updated, "fizzled_both_illegal"
    if not ok_a or not ok_b:
        return updated, "fizzled_one_illegal"
    ctrl_a = updated[target_a]["controller"]
    ctrl_b = updated[target_b]["controller"]
    if ctrl_a == ctrl_b:
        return updated, "same_controller"
    updated[target_a]["controller"] = ctrl_b
    updated[target_b]["controller"] = ctrl_a
    return updated, "exchanged"


# ---------------------------------------------------------------------------
# Dragon Whelp ({R}: +1/+0 until EOT; 4th+ activation -> delayed end-step sac)
# ---------------------------------------------------------------------------

DRAGON_WHELP_THRESHOLD = 4


@dataclass(frozen=True, slots=True)
class DragonWhelpTurnState:
    """Per-instance, per-turn activation counter & delayed end-step sacrifice queue."""

    source_ref: str
    activations_this_turn: int = 0
    power_bonus: int = 0
    pending_sacrifice_triggers: tuple[dict[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_ref": self.source_ref,
            "activations_this_turn": self.activations_this_turn,
            "power_bonus": self.power_bonus,
            "pending_sacrifice_triggers": [dict(t) for t in self.pending_sacrifice_triggers],
        }


def activate_dragon_whelp(
    state: DragonWhelpTurnState,
    *,
    turn_number: int,
    current_step: str,
    red_mana_available: int,
) -> tuple[DragonWhelpTurnState, bool, str | None]:
    """Activate Dragon Whelp's ``{R}`` ability; 4th+ activation schedules a delayed trigger."""
    if red_mana_available < 1:
        return state, False, "insufficient_red_mana"
    new_count = state.activations_this_turn + 1
    new_bonus = state.power_bonus + 1
    triggers = list(state.pending_sacrifice_triggers)
    if new_count >= DRAGON_WHELP_THRESHOLD:
        # Per WotC ruling: if activated during end step, waits until next turn's end step.
        trigger_turn = turn_number + 1 if current_step.strip().casefold() == "end_step" else turn_number
        triggers.append(
            {
                "source_ref": state.source_ref,
                "activation_index": new_count,
                "trigger_turn": trigger_turn,
                "trigger_step": "end_step",
                "action": "sacrifice_source",
            }
        )
    updated = DragonWhelpTurnState(
        source_ref=state.source_ref,
        activations_this_turn=new_count,
        power_bonus=new_bonus,
        pending_sacrifice_triggers=tuple(triggers),
    )
    return updated, True, None


def resolve_end_step_sacrifices(
    state: DragonWhelpTurnState,
    *,
    turn_number: int,
    on_battlefield: bool,
) -> tuple[DragonWhelpTurnState, int, bool]:
    """Resolve all delayed sacrifice triggers due at the beginning of ``turn_number``'s end step."""
    due = [t for t in state.pending_sacrifice_triggers if t["trigger_turn"] <= turn_number]
    remaining = tuple(t for t in state.pending_sacrifice_triggers if t["trigger_turn"] > turn_number)
    sacrificed = bool(due) and on_battlefield
    updated = DragonWhelpTurnState(
        source_ref=state.source_ref,
        activations_this_turn=state.activations_this_turn,
        power_bonus=state.power_bonus,
        pending_sacrifice_triggers=remaining,
    )
    return updated, len(due), sacrificed


def cleanup_dragon_whelp_turn(state: DragonWhelpTurnState) -> DragonWhelpTurnState:
    """Reset per-turn activation count and +1/+0 bonus during cleanup; keep future triggers."""
    return DragonWhelpTurnState(
        source_ref=state.source_ref,
        activations_this_turn=0,
        power_bonus=0,
        pending_sacrifice_triggers=state.pending_sacrifice_triggers,
    )

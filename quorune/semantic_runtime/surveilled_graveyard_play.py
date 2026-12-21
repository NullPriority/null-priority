"""Live Stage B runtime for playing lands and casting spells from cards surveilled into your graveyard this turn.

Implements the continuous static permission and per-turn surveil-to-graveyard tracking
required by ``static.graveyard.play_cast_surveilled_this_turn_pay_life`` (CR 701.25,
CR 118.9, CR 107.3b, CR 305.1, CR 400.7, CR 601.2).

Privacy and identity guarantees:
- Only cards whose post-replacement destination during ``commit_surveil_arrangement`` is
  ``"graveyard"`` (face-up, owned by the surveilling player, real card objects) are recorded.
- Cards left on top of the library or redirected to exile by replacement effects are never
  recorded or exposed.
- Records pin ``(object_id, logical_object_id, owner, turn_sequence)`` so CR 400.7 zone
  changes invalidate prior surveil eligibility and earlier turns expire cleanly.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
import re
from typing import Any

from ..entity_models import CardInstance

SURVEILLED_GRAVEYARD_PLAY_CAPABILITY = "static.graveyard.play_cast_surveilled_this_turn_pay_life"
SURVEILLED_GRAVEYARD_PLAY_STATS_FIELD = "surveilled_graveyard_entries"
SURVEILLED_GRAVEYARD_PLAY_OP = "p2_b1_w01_play_and_cast_surveilled_gy"
SURVEILLED_GRAVEYARD_PLAY_HANDLER_ID = "permission.action.surveilled-graveyard-play-pay-life.v1"
SURVEILLED_GRAVEYARD_PLAY_ALTERNATIVE_COST = "pay_life_equal_to_mv"
SURVEILLED_GRAVEYARD_PLAY_RULE_REFERENCES: tuple[str, ...] = (
    "107.3b",
    "118.9",
    "305.1",
    "400.7",
    "601.2",
    "701.25",
)
SURVEILLED_GRAVEYARD_PLAY_DEPENDENCIES: tuple[str, ...] = (
    "library.surveil.fixed_controller",
)

_ENTRY_FIELDS = frozenset({"schema_version", "object_id", "logical_object_id", "owner", "turn_sequence"})
_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


def _canonical_json_hash(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _mana_cost_has_x(mana_cost: str) -> bool:
    return any(sym.strip().upper() == "X" for sym in _MANA_SYMBOL_RE.findall(mana_cost))


def _mana_value_x_zero(mana_cost: str) -> int:
    total = 0
    for raw in _MANA_SYMBOL_RE.findall(mana_cost):
        sym = raw.strip().upper()
        if sym in {"X", "Y", "Z"}:
            continue
        if sym.isdigit():
            total += int(sym)
        elif "/" in sym:
            parts = sym.split("/")
            numeric = [int(p) for p in parts if p.isdigit()]
            total += max(numeric) if numeric else 1
        elif sym in {"W", "U", "B", "R", "G", "C", "S"}:
            total += 1
        elif sym:
            total += 1
    return total


def _is_land_type_line(type_line: str) -> bool:
    left = type_line.split("—", 1)[0].split("--", 1)[0]
    tokens = {tok.strip().casefold() for tok in left.split() if tok.strip()}
    return "land" in tokens


def _effective_card_data(host: Any, card: CardInstance | Any) -> Mapping[str, Any]:
    if hasattr(host, "_effective_card_data"):
        data = host._effective_card_data(card)
        if isinstance(data, Mapping):
            return data
    if hasattr(host, "card_record"):
        record = host.card_record(card)
        if record is not None:
            return {
                "name": getattr(record, "name", ""),
                "mana_cost": getattr(record, "mana_cost", "") or "",
                "type_line": getattr(record, "type_line", "") or "",
            }
    return {
        "name": getattr(card, "name", ""),
        "mana_cost": getattr(card, "mana_cost", "") or "",
        "type_line": getattr(card, "type_line", "") or "",
    }


@dataclass(frozen=True, slots=True)
class SurveilledGraveyardEntry:
    """One incarnation-pinned card put into a player's graveyard while surveilling."""

    object_id: str
    logical_object_id: str
    owner: str
    turn_sequence: int

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.object_id, self.logical_object_id, self.owner)):
            raise ValueError("Surveilled graveyard entry identities must be non-empty strings")
        if type(self.turn_sequence) is not int or self.turn_sequence < 0:
            raise ValueError("Surveilled graveyard entry turn_sequence must be a non-negative integer")

    def key(self) -> tuple[str, str, str, int]:
        return (self.object_id, self.logical_object_id, self.owner, self.turn_sequence)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
            "owner": self.owner,
            "turn_sequence": self.turn_sequence,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> SurveilledGraveyardEntry:
        if not isinstance(value, Mapping) or set(value) != _ENTRY_FIELDS:
            raise ValueError("Surveilled graveyard entry fields are malformed")
        if type(value["schema_version"]) is not int or value["schema_version"] != 1:
            raise ValueError("Surveilled graveyard entry schema_version must be 1")
        return cls(
            object_id=value["object_id"],
            logical_object_id=value["logical_object_id"],
            owner=value["owner"],
            turn_sequence=value["turn_sequence"],
        )


@dataclass(frozen=True, slots=True)
class SurveilledGraveyardActionPlan:
    """Validated plan for playing a land or casting a spell via Eye of Duskmantle."""

    object_id: str
    logical_object_id: str
    controller: str
    action_kind: str
    alternative_cost_kind: str | None
    life_cost: int
    x_forced_zero: bool
    additional_costs: tuple[str, ...]
    turn_sequence: int
    replay_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
            "controller": self.controller,
            "action_kind": self.action_kind,
            "alternative_cost_kind": self.alternative_cost_kind,
            "life_cost": self.life_cost,
            "x_forced_zero": self.x_forced_zero,
            "additional_costs": list(self.additional_costs),
            "turn_sequence": self.turn_sequence,
            "replay_hash": self.replay_hash,
        }


def _read_entries_raw(stats: Mapping[str, Any]) -> list[SurveilledGraveyardEntry]:
    raw = stats.get(SURVEILLED_GRAVEYARD_PLAY_STATS_FIELD)
    if raw is None:
        return []
    if not isinstance(raw, (list, tuple)):
        raise ValueError("Surveilled graveyard stats must be a list of entry objects")
    return [SurveilledGraveyardEntry.from_dict(item) for item in raw]


def record_surveilled_graveyard_entries(
    host: Any,
    *,
    player: str,
    cards: Sequence[Any],
) -> tuple[SurveilledGraveyardEntry, ...]:
    """Record cards that actually reached ``player``'s graveyard during surveil.

    Skips cards redirected elsewhere (e.g. exile via replacement effect), face-down
    cards, tokens/copies, and cards owned by other players. Automatically prunes
    entries from prior turns.
    """
    state = host.state
    state_player = state.players.get(player)
    if state_player is None or not state_player.in_game:
        return ()
    turn = state.turn_sequence
    if type(turn) is not int or turn < 0:
        raise ValueError("Game state turn_sequence must be a non-negative integer")

    kept = [entry for entry in _read_entries_raw(state_player.stats) if entry.turn_sequence == turn and entry.owner == player]
    seen = {entry.key() for entry in kept}
    added: list[SurveilledGraveyardEntry] = []

    for result in cards:
        if getattr(result, "destination", None) != "graveyard":
            continue
        identity = getattr(result, "identity", None)
        object_id = getattr(identity, "object_id", None) if identity is not None else getattr(result, "object_id", None)
        dest_logical = getattr(result, "destination_logical_object_id", None)
        if type(object_id) is not str or not object_id:
            continue
        card = state.cards.get(object_id)
        if (
            card is None
            or card.zone != "graveyard"
            or card.owner != player
            or not card.is_card_object
            or card.face_down
        ):
            continue
        logical_id = dest_logical if type(dest_logical) is str and dest_logical else card.logical_object_id
        if logical_id != card.logical_object_id:
            continue
        entry = SurveilledGraveyardEntry(
            object_id=card.object_id,
            logical_object_id=card.logical_object_id,
            owner=player,
            turn_sequence=turn,
        )
        if entry.key() not in seen:
            seen.add(entry.key())
            kept.append(entry)
            added.append(entry)

    state_player.stats[SURVEILLED_GRAVEYARD_PLAY_STATS_FIELD] = [entry.to_dict() for entry in kept]
    return tuple(added)


def current_turn_surveilled_graveyard_entries(
    host: Any,
    player: str,
) -> tuple[SurveilledGraveyardEntry, ...]:
    """Return validated surveil-to-graveyard entries for ``player`` in the current turn."""
    state = host.state
    state_player = state.players.get(player)
    if state_player is None or not state_player.in_game:
        return ()
    turn = state.turn_sequence
    return tuple(
        entry
        for entry in _read_entries_raw(state_player.stats)
        if entry.turn_sequence == turn and entry.owner == player
    )


def is_card_surveilled_into_graveyard_this_turn(
    host: Any,
    player: str,
    card: CardInstance | Any,
) -> bool:
    """Return True iff ``card`` is the exact incarnation surveilled into ``player``'s GY this turn."""
    state = host.state
    state_player = state.players.get(player)
    if state_player is None or not state_player.in_game or card is None:
        return False
    if (
        card.zone != "graveyard"
        or card.owner != player
        or not card.is_card_object
        or card.face_down
    ):
        return False
    target_key = (card.object_id, card.logical_object_id, player, state.turn_sequence)
    return any(entry.key() == target_key for entry in current_turn_surveilled_graveyard_entries(host, player))


def _program_grants_surveilled_gy_play(program: Any) -> bool:
    if program is None:
        return False
    deps = getattr(program, "capability_dependencies", ()) or ()
    if SURVEILLED_GRAVEYARD_PLAY_CAPABILITY in deps:
        return True
    effects = getattr(program, "effects", ()) or ()
    return any(
        isinstance(eff, Mapping) and eff.get("op") == SURVEILLED_GRAVEYARD_PLAY_OP
        for eff in effects
    )


def player_has_surveilled_graveyard_play_permission(host: Any, player: str) -> bool:
    """Return True iff ``player`` controls an active battlefield source granting this permission."""
    state = host.state
    state_player = state.players.get(player)
    if state_player is None or not state_player.in_game:
        return False
    battlefield = state_player.zones.get("battlefield", ())
    semantics = getattr(host, "semantics", None)
    if not battlefield or not semantics:
        return False
    for object_id in battlefield:
        card = state.cards.get(object_id)
        if (
            card is None
            or card.zone != "battlefield"
            or card.controller != player
            or card.phased_out
            or card.face_down
        ):
            continue
        semantic_keys = getattr(card, "semantic_keys", ()) or ()
        if not semantic_keys:
            single = getattr(card, "semantic_key", None)
            semantic_keys = (single,) if single else ()
        for key in semantic_keys:
            program = semantics.get(key)
            if program is None:
                continue
            if hasattr(host, "semantic_program_is_current_trusted"):
                if not host.semantic_program_is_current_trusted(program):
                    continue
            if _program_grants_surveilled_gy_play(program):
                return True
    return False


def _available_land_plays(host: Any, player: str, override: int | None) -> int:
    if override is not None:
        if type(override) is not int or override < 0:
            raise ValueError("land_plays_remaining must be a non-negative integer")
        return override
    state_player = host.state.players[player]
    for attr in ("land_plays_remaining", "remaining_land_plays"):
        val = getattr(state_player, attr, None)
        if type(val) is int:
            return max(0, val)
    return 0


def _available_life(host: Any, player: str, override: int | None) -> int:
    if override is not None:
        if type(override) is not int:
            raise ValueError("life_total must be an integer")
        return override
    return int(host.state.players[player].life)


def can_play_or_cast_surveilled_graveyard_card(
    host: Any,
    *,
    player: str,
    card: CardInstance | Any,
    has_timing: bool = True,
    land_plays_remaining: int | None = None,
    chosen_alternative_cost: str | None = None,
    life_total: int | None = None,
) -> bool:
    """Return True iff ``player`` may legally play or cast ``card`` via this permission."""
    if not has_timing:
        return False
    if not player_has_surveilled_graveyard_play_permission(host, player):
        return False
    if not is_card_surveilled_into_graveyard_this_turn(host, player, card):
        return False
    data = _effective_card_data(host, card)
    type_line = str(data.get("type_line") or "")
    if _is_land_type_line(type_line):
        if chosen_alternative_cost is not None:
            return False
        return _available_land_plays(host, player, land_plays_remaining) > 0
    if chosen_alternative_cost is not None:
        return False
    mana_cost = str(data.get("mana_cost") or "")
    life_cost = _mana_value_x_zero(mana_cost) if mana_cost else 0
    return _available_life(host, player, life_total) >= life_cost


def plan_surveilled_graveyard_action(
    host: Any,
    *,
    player: str,
    card: CardInstance | Any,
    has_timing: bool = True,
    land_plays_remaining: int | None = None,
    chosen_alternative_cost: str | None = None,
    additional_costs: Sequence[str] = (),
    life_total: int | None = None,
) -> SurveilledGraveyardActionPlan:
    """Validate and build a deterministic action plan for a surveilled graveyard card."""
    if not can_play_or_cast_surveilled_graveyard_card(
        host,
        player=player,
        card=card,
        has_timing=has_timing,
        land_plays_remaining=land_plays_remaining,
        chosen_alternative_cost=chosen_alternative_cost,
        life_total=life_total,
    ):
        raise ValueError("Card is not legally playable or castable via surveilled graveyard permission")
    data = _effective_card_data(host, card)
    type_line = str(data.get("type_line") or "")
    turn = host.state.turn_sequence
    costs = tuple(str(c) for c in additional_costs)
    if _is_land_type_line(type_line):
        payload = {
            "op": "surveilled_gy_play_land",
            "player": player,
            "object_id": card.object_id,
            "logical_object_id": card.logical_object_id,
            "turn": turn,
        }
        return SurveilledGraveyardActionPlan(
            object_id=card.object_id,
            logical_object_id=card.logical_object_id,
            controller=player,
            action_kind="play_land",
            alternative_cost_kind=None,
            life_cost=0,
            x_forced_zero=False,
            additional_costs=(),
            turn_sequence=turn,
            replay_hash=_canonical_json_hash(payload),
        )
    mana_cost = str(data.get("mana_cost") or "")
    life_cost = _mana_value_x_zero(mana_cost) if mana_cost else 0
    x_forced_zero = _mana_cost_has_x(mana_cost)
    payload = {
        "op": "surveilled_gy_cast_spell",
        "player": player,
        "object_id": card.object_id,
        "logical_object_id": card.logical_object_id,
        "life_cost": life_cost,
        "x_forced_zero": x_forced_zero,
        "additional_costs": list(costs),
        "turn": turn,
    }
    return SurveilledGraveyardActionPlan(
        object_id=card.object_id,
        logical_object_id=card.logical_object_id,
        controller=player,
        action_kind="cast_spell",
        alternative_cost_kind=SURVEILLED_GRAVEYARD_PLAY_ALTERNATIVE_COST,
        life_cost=life_cost,
        x_forced_zero=x_forced_zero,
        additional_costs=costs,
        turn_sequence=turn,
        replay_hash=_canonical_json_hash(payload),
    )


def execute_surveilled_graveyard_life_payment(
    host: Any,
    *,
    player: str,
    plan: SurveilledGraveyardActionPlan,
) -> int:
    """Apply the validated life payment for a surveilled graveyard cast plan."""
    if plan.controller != player:
        raise ValueError("Surveilled graveyard action plan belongs to a different player")
    if plan.turn_sequence != host.state.turn_sequence:
        raise ValueError("Surveilled graveyard action plan is from a different turn")
    card = host.state.cards.get(plan.object_id)
    if (
        card is None
        or card.logical_object_id != plan.logical_object_id
        or not is_card_surveilled_into_graveyard_this_turn(host, player, card)
    ):
        raise ValueError("Surveilled graveyard card incarnation is no longer eligible")
    state_player = host.state.players[player]
    if plan.action_kind == "play_land":
        return int(state_player.life)
    if plan.action_kind != "cast_spell" or plan.alternative_cost_kind != SURVEILLED_GRAVEYARD_PLAY_ALTERNATIVE_COST:
        raise ValueError("Malformed surveilled graveyard action plan")
    if type(plan.life_cost) is not int or plan.life_cost < 0:
        raise ValueError("Surveilled graveyard life_cost must be a non-negative integer")
    if state_player.life < plan.life_cost:
        raise ValueError(f"Insufficient life ({state_player.life}) to pay life cost ({plan.life_cost})")
    state_player.life -= plan.life_cost
    if hasattr(host, "_log"):
        host._log(
            player,
            "cost.life_paid",
            f"{player} paid {plan.life_cost} life to cast a surveilled card from their graveyard.",
            {
                "player": player,
                "object_id": plan.object_id,
                "life_paid": plan.life_cost,
                "life_after": state_player.life,
            },
            importance=1,
            changed_players=[player],
        )
    return int(state_player.life)


def surveilled_graveyard_state_hash(host: Any, player: str) -> str:
    """Return deterministic SHA-256 hash of ``player``'s current-turn surveil-to-GY records."""
    entries = current_turn_surveilled_graveyard_entries(host, player)
    return _canonical_json_hash(
        {
            "player": player,
            "turn": host.state.turn_sequence,
            "entries": [entry.to_dict() for entry in sorted(entries, key=lambda e: e.key())],
        }
    )


__all__ = [
    "SURVEILLED_GRAVEYARD_PLAY_ALTERNATIVE_COST",
    "SURVEILLED_GRAVEYARD_PLAY_CAPABILITY",
    "SURVEILLED_GRAVEYARD_PLAY_DEPENDENCIES",
    "SURVEILLED_GRAVEYARD_PLAY_HANDLER_ID",
    "SURVEILLED_GRAVEYARD_PLAY_OP",
    "SURVEILLED_GRAVEYARD_PLAY_RULE_REFERENCES",
    "SURVEILLED_GRAVEYARD_PLAY_STATS_FIELD",
    "SurveilledGraveyardActionPlan",
    "SurveilledGraveyardEntry",
    "can_play_or_cast_surveilled_graveyard_card",
    "current_turn_surveilled_graveyard_entries",
    "execute_surveilled_graveyard_life_payment",
    "is_card_surveilled_into_graveyard_this_turn",
    "plan_surveilled_graveyard_action",
    "player_has_surveilled_graveyard_play_permission",
    "record_surveilled_graveyard_entries",
    "surveilled_graveyard_state_hash",
]

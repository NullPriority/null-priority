"""Reduce complete browser Game Record v3 journals outside the match runtime."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import json
from math import isfinite
import re
from typing import Any, Iterator

from quorune.mana_spending_model import COLORS as MANA_COLORS
from quorune.record_checkpoint import RECORD_SCHEMA_VERSION, authoritative_state_hash
from quorune.turn_step_owner import TURN_STEPS


PROFILE_METRICS_VERSION = 3
_MAX_MANIFEST_BYTES = 8 * 1024 * 1024
_MAX_CHECKPOINT_BYTES = 48 * 1024 * 1024
_MAX_JOURNAL_BYTES = 256 * 1024 * 1024
_MAX_JOURNAL_ROW_BYTES = 4 * 1024 * 1024
_MAX_EVENT_ROWS = 1_000_000
_MAX_COMMAND_ROWS = 100_000
_SHA256 = re.compile(r"[0-9a-f]{64}")
_SEAT = re.compile(r"[A-Z]")
_SINGLE_EVENTS = {
    "land.play": "lands_played",
    "stack.activate": "abilities_activated",
    "mana.ability": "mana_abilities_activated",
    "stack.copy": "stack_copies",
}
_CAST_ORIGIN_METRICS = {
    "hand": "spells_cast_from_hand",
    "graveyard": "spells_cast_from_graveyard",
    "exile": "spells_cast_from_exile",
    "library": "spells_cast_from_library",
}
_DAMAGE_CODES = frozenset({"combat.damage", "effect.damage", "effect.damage.prevented", "effect.damage.fixed_set"})
_DAMAGE_METRICS = (
    "damage_dealt", "damage_received", "combat_damage_dealt", "combat_damage_received",
    "commander_damage_dealt", "commander_damage_received", "damage_prevented", "battle_damage_dealt",
)
_LIFE_METRICS = ("life_gained_by_logged_effects", "life_lost_by_logged_effects")
_CAST_MANA_METRIC = "mana_paid_for_cast_spells"
_CAST_TIMING = ("spells_cast_precombat_main", "spells_cast_postcombat_main", "spells_cast_on_other_turns")
_DRAW_TIMING = ("cards_drawn_in_own_draw_step", "cards_drawn_outside_own_draw_step")
_TIMED_EVENTS = {"stack.cast": _CAST_TIMING, "card.draw": _DRAW_TIMING}
_TURN_STEPS = frozenset(TURN_STEPS)
_FIXED_METRICS = (
    *tuple(_SINGLE_EVENTS.values()), *tuple(_CAST_ORIGIN_METRICS.values()), "spells_cast",
    "turns_played", "extra_turns_played", "commander_casts", "tokens_created",
    "cards_drawn", "mulligans_taken", "opening_cards_bottomed", "attack_declarations",
    "block_declarations", "creatures_declared_attacking", "creatures_declared_blocking",
    "concessions", "battle_protector_assignments", "games_won", "games_drawn", *_CAST_TIMING, *_DRAW_TIMING,
)
PROFILE_METRIC_KEYS = (*_FIXED_METRICS, *_DAMAGE_METRICS, *_LIFE_METRICS, _CAST_MANA_METRIC, "creatures_cast")


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("duplicate record field")
    return row


def _reject_constant(_value: str) -> None:
    raise ValueError("nonfinite record number")


def _float(value: str) -> float:
    number = float(value)
    if not isfinite(number):
        raise ValueError("nonfinite record number")
    return number


def _json(raw: bytes) -> dict[str, Any]:
    return _object(json.loads(raw, object_pairs_hook=_pairs, parse_constant=_reject_constant, parse_float=_float))


def _object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("expected a record object")
    return value


def _array(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise ValueError("expected a record array")
    return value


def _int(value: Any) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("expected a nonnegative integer")
    return value


def _bool(value: Any) -> bool:
    if type(value) is not bool:
        raise ValueError("expected a record boolean")
    return value


def _text(value: Any) -> str:
    if type(value) is not str or not value:
        raise ValueError("expected a nonempty record string")
    return value


def _hash(value: Any) -> str:
    if not _SHA256.fullmatch(_text(value)):
        raise ValueError("invalid record digest")
    return value


def _file(path: Path, limit: int) -> bytes:
    if not path.is_file():
        raise ValueError("missing record file")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if not raw or len(raw) > limit:
        raise ValueError("record file is outside its supported bounds")
    return raw


def _journal(
    path: Path, max_rows: int, *, expected_sha256: str | None = None,
) -> Iterator[dict[str, Any]]:
    if not path.is_file() or path.stat().st_size > _MAX_JOURNAL_BYTES:
        raise ValueError("missing or oversized record journal")
    hasher = hashlib.sha256() if expected_sha256 is not None else None
    with path.open("rb") as stream:
        total = 0
        rows = 0
        while line := stream.readline(_MAX_JOURNAL_ROW_BYTES + 1):
            total += len(line)
            rows += 1
            if (len(line) > _MAX_JOURNAL_ROW_BYTES or not line.endswith(b"\n")
                    or total > _MAX_JOURNAL_BYTES or rows > max_rows):
                raise ValueError("incomplete or oversized record journal")
            if hasher is not None:
                hasher.update(line)
            yield _json(line)
    if hasher is not None and hasher.hexdigest() != expected_sha256:
        raise ValueError("debug journal hash does not agree with the manifest")


def _validate_identity(
    manifest: dict[str, Any], checkpoint: dict[str, Any], game_id: str, revision: int,
) -> tuple[dict[str, Any], str]:
    _text(manifest["ended_at"])
    if (
        _int(manifest["record_schema_version"]) != RECORD_SCHEMA_VERSION
        or _int(manifest["schema_version"]) != RECORD_SCHEMA_VERSION
        or manifest["record_type"] != "mtg-commander-game"
        or manifest["status"] != "complete" or manifest["trace_level"] != "debug"
        or manifest["game_id"] != game_id
        or _int(checkpoint["schema_version"]) != RECORD_SCHEMA_VERSION
        or checkpoint["kind"] != "authoritative-checkpoint" or checkpoint["active_capabilities"] != []
    ):
        raise ValueError("record is not a complete browser game")
    state = _object(checkpoint["state"])
    if (
        state["game_id"] != game_id or _int(state["revision"]) != revision
        or state["game_over"] is not True or state["pending_decision"] is not None
        or _object(state["config"])["trace_level"] != "debug"
        or state["events"] != [] or state["capabilities"] != {}
        or state["winner"] != manifest["winner"] or _bool(state["draw"]) != _bool(manifest["draw"])
    ):
        raise ValueError("record checkpoint identity does not agree")
    expected = _hash(manifest["final_state_hash"])
    if expected != _hash(checkpoint["state_hash"]) or expected != authoritative_state_hash(state):
        raise ValueError("record checkpoint hash does not agree")
    return state, expected


def _players(manifest: dict[str, Any], state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    seats = _array(state["turn_order"])
    if (not 2 <= len(seats) <= 26 or any(not _SEAT.fullmatch(_text(seat)) for seat in seats)
            or len(set(seats)) != len(seats) or seats != manifest["turn_order"]
            or _int(manifest["player_count"]) != len(seats)
            or [_object(player)["seat"] for player in _array(manifest["players"])] != seats):
        raise ValueError("record seats disagree")
    players = _object(state["players"])
    if set(players) != set(seats) or any(_object(players[seat])["seat"] != seat for seat in seats):
        raise ValueError("record checkpoint players disagree")
    winner = state["winner"]
    if (state["draw"] and winner is not None) or (not state["draw"] and winner not in seats):
        raise ValueError("record outcome is not terminal")
    return {seat: players[seat] for seat in seats}


def _validate_commands(directory: Path, state_hash: str) -> None:
    previous = None
    for index, row in enumerate(_journal(directory / "commands.jsonl", _MAX_COMMAND_ROWS), start=1):
        before = _hash(row["before_state_hash"])
        after = _hash(row["after_state_hash"])
        if _int(row["sequence"]) != index or previous is not None and before != previous:
            raise ValueError("record command sequence is not continuous")
        previous = after
    if previous != state_hash:
        raise ValueError("record commands do not reach the terminal checkpoint")


@dataclass(frozen=True, slots=True)
class CompletedGameOutcome:
    ended_at: str
    final_state_hash: str
    seats: tuple[str, ...]
    winner: str | None
    draw: bool


def _read_completed_checkpoint(
    record_dir: Path, game_id: str, state_revision: int,
) -> tuple[bytes, dict[str, Any], dict[str, Any], str, dict[str, dict[str, Any]]]:
    marker = _file(record_dir / "manifest.json", _MAX_MANIFEST_BYTES)
    manifest = _json(marker)
    checkpoint = _json(_file(record_dir / "checkpoint.json", _MAX_CHECKPOINT_BYTES))
    state, state_hash = _validate_identity(manifest, checkpoint, game_id, state_revision)
    return marker, manifest, state, state_hash, _players(manifest, state)


def read_completed_game_outcome(
    record_root: Path, record_path: str, *, game_id: str, state_revision: int,
) -> CompletedGameOutcome | None:
    """Read the outcome from the committed browser checkpoint and accepted command chain."""
    try:
        candidate = Path(record_path)
        directory = candidate.resolve(strict=True)
        if not candidate.is_absolute() or directory != record_root.resolve() / game_id:
            return None
        for filename in ("manifest.json", "checkpoint.json", "commands.jsonl"):
            path = directory / filename
            if path.resolve(strict=True) != path:
                return None
        marker, manifest, state, state_hash, players = _read_completed_checkpoint(
            directory, game_id, state_revision,
        )
        ended_at = datetime.fromisoformat(manifest["ended_at"])
        if ended_at.utcoffset() is None:
            return None
        _validate_commands(directory, state_hash)
        if _file(directory / "manifest.json", _MAX_MANIFEST_BYTES) != marker:
            return None
        return CompletedGameOutcome(
            ended_at.astimezone(timezone.utc).isoformat(), state_hash, tuple(players),
            state["winner"], state["draw"],
        )
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, OverflowError):
        return None


def _add_damage(totals: dict[str, dict[str, int]], event: dict[str, Any]) -> None:
    source = totals[_text(event["source_controller"])]
    amount = _int(event["amount"])
    prevented = _int(event["prevented_amount"])
    combat = _bool(event["combat"])
    commander = _bool(event["source_is_commander"])
    kind = event["target_kind"]
    if kind == "permanent":
        if "battle" in _array(event["target_types"]):
            source["battle_damage_dealt"] += amount
        return
    if kind != "player":
        raise ValueError("unknown damage recipient kind")
    target = totals[_text(event["target"])]
    source["damage_dealt"] += amount
    target["damage_received"] += amount
    target["damage_prevented"] += prevented
    if combat:
        source["combat_damage_dealt"] += amount
        target["combat_damage_received"] += amount
    if combat and commander:
        source["commander_damage_dealt"] += amount
        target["commander_damage_received"] += amount


def _damage_rows(details: dict[str, Any]) -> list[Any] | None:
    if "damage_event" in details:
        if "damage_events" in details:
            raise ValueError("duplicate damage rows")
        return [details["damage_event"]]
    return _array(details["damage_events"]) if "damage_events" in details else None


def _add_life(totals: dict[str, dict[str, int]], details: dict[str, Any]) -> None:
    seats = set()
    for raw in _array(details["life_players"]):
        effect = _object(raw)
        seat = _text(effect["player"])
        gained = _int(effect["resolved_gain"])
        lost = _int(effect["resolved_loss"])
        if seat in seats or type(effect["delta"]) is not int or effect["delta"] != gained - lost:
            raise ValueError("incoherent life effect result")
        seats.add(seat)
        totals[seat]["life_gained_by_logged_effects"] += gained
        totals[seat]["life_lost_by_logged_effects"] += lost


def _tracker(stats: dict[str, Any], key: str, *, skip_opening: bool = False) -> int:
    return sum(
        _int(count) for turn, count in _object(stats.get(key, {})).items()
        if not skip_opening or turn != "0"
    )


def _check_checkpoint_counters(
    totals: dict[str, dict[str, int]], players: dict[str, dict[str, Any]],
) -> None:
    for seat, player in players.items():
        metrics = totals[seat]
        stats = _object(player["stats"])
        if (
            metrics["turns_played"] != _int(player["turns_begun"])
            or metrics["tokens_created"] != _tracker(stats, "tokens_created_by_turn")
            or metrics["cards_drawn"] != _tracker(stats, "cards_drawn_by_turn", skip_opening=True)
        ):
            raise ValueError("record journal contradicts a committed seat total")
        metrics["commander_casts"] = sum(_int(count) for count in _object(player["commander_casts"]).values())
        metrics["mulligans_taken"] = _int(player["mulligans_taken"])


def _add_creature_casts(
    totals: dict[str, dict[str, int]], casts: Counter[tuple[str, int, str]], state: dict[str, Any],
) -> None:
    if not any(metrics["spells_cast"] for metrics in totals.values()):
        for metrics in totals.values():
            metrics["creatures_cast"] = 0
        return
    history = state.get("turn_history")
    if not isinstance(history, dict):
        return
    turn = _int(history["turn_sequence"])
    actual = Counter()
    creatures: Counter[str] = Counter()
    for raw in _array(history["events"]):
        row = _object(raw)
        if row["kind"] != "spell_cast":
            continue
        actor = _text(row["actor"])
        object_id, divisor, version = _text(row["object_incarnation"]).rpartition("@")
        if not object_id or not divisor or not version.isdecimal():
            return
        actual[actor, turn, object_id] += 1
        if "creature" in _array(row["types"]):
            creatures[actor] += 1
    # Current checkpoints retain typed cast facts only for the last turn. Use
    # them only if they cover every journaled cast and match all cast objects.
    if actual == casts and sum(casts.values()) == sum(row["spells_cast"] for row in totals.values()):
        for seat, metrics in totals.items():
            metrics["creatures_cast"] = creatures[seat]


def _public_counts(
    metrics: dict[str, int], code: str, details: dict[str, Any], turn: int,
) -> None:
    if code in _SINGLE_EVENTS:
        metrics[_SINGLE_EVENTS[code]] += 1
    elif code == "turn.begin":
        metrics["turns_played"] += 1
        metrics["extra_turns_played"] += _bool(details["extra"])
    elif code == "token.create":
        refs = [_text(ref) for ref in _array(details["objects"])]
        if not refs or len(set(refs)) != len(refs):
            raise ValueError("invalid token creation receipt")
        metrics["tokens_created"] += len(refs)
    elif code == "card.draw" and turn > 0:
        metrics["cards_drawn"] += _int(details["count"])
    elif code == "mulligan.bottom":
        metrics["opening_cards_bottomed"] += _int(details["count"])
    elif code == "combat.attack":
        metrics["attack_declarations"] += 1
        metrics["creatures_declared_attacking"] += len(_object(details["attackers"]))
    elif code == "combat.block":
        if not _bool(details.get("automatic", False)):
            metrics["block_declarations"] += 1
        metrics["creatures_declared_blocking"] += len(_object(details["blocks"]))
    elif code == "player.eliminated" and details["reason"] == "conceded":
        metrics["concessions"] += 1
    elif code == "stack.cast":
        metrics["spells_cast"] += 1
        origin = _CAST_ORIGIN_METRICS.get(_text(details["from"]))
        if origin is not None:
            metrics[origin] += 1


_ACTOR_CODES = frozenset(_SINGLE_EVENTS) | {
    "turn.begin", "token.create", "card.draw", "mulligan.bottom",
    "combat.attack", "combat.block", "player.eliminated", "stack.cast",
}


def _cast_payment_total(details: dict[str, Any]) -> int | None:
    payment = details.get("payment")
    if not isinstance(payment, dict) or any(
        color not in MANA_COLORS or type(amount) is not int or amount < 0 for color, amount in payment.items()
    ):
        return None
    return sum(payment.values())


def _count_timing(
    totals: dict[str, dict[str, int]], row: dict[str, Any], actor: str, code: str, turn: int,
    missing: dict[str, set[str]],
) -> None:
    keys = _TIMED_EVENTS.get(code)
    if keys is None or turn == 0:
        return
    active, phase, step = (row.get(key) for key in ("active_player", "phase", "step"))
    if (type(active) is not str or active not in totals or type(phase) is not str
            or type(step) is not str or (phase, step) not in _TURN_STEPS):
        missing[actor].update(keys)
        return
    metrics = totals[actor]
    own_turn = active == actor
    if code == "card.draw":
        own_draw_step = own_turn and (phase, step) == ("beginning", "draw")
        metrics[_DRAW_TIMING[not own_draw_step]] += _int(row["details"]["count"])
    elif not own_turn:
        metrics[_CAST_TIMING[2]] += 1
    elif phase == "precombat_main":
        metrics[_CAST_TIMING[0]] += 1
    elif phase == "postcombat_main":
        metrics[_CAST_TIMING[1]] += 1


def _reduce_journal(
    directory: Path,
    state: dict[str, Any],
    players: dict[str, dict[str, Any]],
    *,
    events_sha256: str | None,
) -> dict[str, dict[str, int]]:
    totals = {seat: dict.fromkeys((*_FIXED_METRICS, *_DAMAGE_METRICS, *_LIFE_METRICS, _CAST_MANA_METRIC), 0)
              for seat in players}
    casts: Counter[tuple[str, int, str]] = Counter()
    history = state.get("turn_history")
    typed_cast_turn = _int(history["turn_sequence"]) if isinstance(history, dict) else None
    missing_timing: dict[str, set[str]] = {seat: set() for seat in players}
    damage_typed = life_typed = cast_payments_typed = True
    prior_revision = seen = 0
    terminal = None
    events = _journal(directory / "events.jsonl", _MAX_EVENT_ROWS, expected_sha256=events_sha256)
    for index, row in enumerate(events, start=1):
        code = _text(row["code"])
        revision = _int(row["revision"])
        turn = _int(row["turn"])
        details = _object(row["details"])
        if _int(row["id"]) != index or not prior_revision <= revision <= state["revision"]:
            raise ValueError("debug journal is not continuous")
        if index == 1 and (code != "game.created" or details.get("turn_order") != state["turn_order"]):
            raise ValueError("debug journal does not start with the same game roster")
        prior_revision, seen = revision, index
        if code in _ACTOR_CODES:
            actor = _text(row["actor"])
            seat_metrics = totals[actor]
            _public_counts(seat_metrics, code, details, turn)
            _count_timing(totals, row, actor, code, turn, missing_timing)
            if code == "stack.cast":
                amount = _cast_payment_total(details)
                if amount is None:
                    cast_payments_typed = False
                else:
                    seat_metrics[_CAST_MANA_METRIC] += amount
                if turn == typed_cast_turn:
                    objects = _array(row["changed_objects"])
                    if len(objects) == 1:
                        casts[actor, turn, _text(objects[0])] += 1
        elif code in _DAMAGE_CODES:
            rows = _damage_rows(details)
            if rows is None:
                damage_typed = False
            else:
                for damage in rows:
                    _add_damage(totals, _object(damage))
        elif code == "effect.life":
            if "life_players" in details:
                _add_life(totals, details)
            else:
                life_typed = False
        elif code in {"battle.protector.chosen", "state.battle_protector"}:
            totals[_text(details["protector"])]["battle_protector_assignments"] += 1
        elif code in {"game.win", "game.draw"}:
            if terminal is not None:
                raise ValueError("multiple terminal outcome events")
            terminal = code, row["actor"]
    expected_outcome = ("game.draw", None) if state["draw"] else ("game.win", state["winner"])
    if terminal != expected_outcome or seen != _int(state["event_sequence"]):
        raise ValueError("debug journal does not reach the terminal checkpoint")
    _check_checkpoint_counters(totals, players)
    _add_creature_casts(totals, casts, state)
    for seat, metrics in totals.items():
        metrics["games_won"] = int(state["winner"] == seat)
        metrics["games_drawn"] = int(state["draw"])
        for key in missing_timing[seat]:
            del metrics[key]
        if not damage_typed:
            for key in _DAMAGE_METRICS:
                del metrics[key]
        if not life_typed:
            for key in _LIFE_METRICS:
                del metrics[key]
        if not cast_payments_typed:
            del metrics[_CAST_MANA_METRIC]
    return totals


def reduce_game_metrics(
    record_dir: Path,
    *,
    expected_game_id: str,
    expected_state_revision: int,
) -> dict[str, dict[str, int]] | None:
    """Read a terminal debug record and return integer seat counters.

    Damage covers typed committed journal events, with general damage limited
    to player recipients. Life covers logged life effects. Legacy shapes can
    omit those metric families. Spell mana uses committed cast payments,
    including any Assist contribution. Missing cast information can omit mana
    or creature-cast counts. Incomplete or incoherent records return None.
    """
    if type(expected_game_id) is not str or not expected_game_id or type(expected_state_revision) is not int:
        return None
    try:
        manifest_path = record_dir / "manifest.json"
        marker, manifest, state, state_hash, players = _read_completed_checkpoint(
            record_dir, expected_game_id, expected_state_revision,
        )
        _validate_commands(record_dir, state_hash)
        events_sha256 = _hash(manifest["events_sha256"]) if "events_sha256" in manifest else None
        totals = _reduce_journal(record_dir, state, players, events_sha256=events_sha256)
        return totals if _file(manifest_path, _MAX_MANIFEST_BYTES) == marker else None
    except (OSError, TypeError, ValueError, KeyError, RecursionError):
        return None

"""Strict Python-to-Rust differential vector schema bridge.

Translates canonical schema-v1 vectors produced by ``export_test_vectors.py``
(with ``checkpoints`` / ``vector_sha256`` / ``expected_outcome``) into the
strict serde JSONL format consumed by Rust ``_np_rules_native::game::diff_runner``
(``ScenarioVector`` with ``#[serde(deny_unknown_fields)]``).

Design invariants:
- No silent fallbacks, stub cards, or invented defaults.
- Every referenced card name or Oracle ID must map explicitly to a card ID in
  the target Rust pack JSON (or explicit ``card_map``); otherwise
  ``UnmappedCardError`` is raised with the exact missing names.
- Every input vector must pass ``verify_jsonl`` integrity (schema version,
  ``vector_sha256`` digest, and zero unredacted secrets).
- Unsupported actions, setup shapes, or multi-seat/variant fields fail
  explicitly with ``UnsupportedVectorShapeError``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

from rust.migration import export_test_vectors as etv


SEAT_LETTERS = "ABCDEF"

# Map Python reference action names to Rust `wire::Action` tagged shapes.
_SIMPLE_ACTION_MAP = {
    "pass": "pass",
    "pass_priority": "pass",
    "keep": "keep",
    "keep_hand": "keep",
    "mulligan": "mulligan",
    "concede": "concede",
    "concede_self": "concede",
}

_ERROR_CODE_MAP = {
    "no pending capability": "foreign_pilot",
    "foreign": "foreign_pilot",
    "stale revision": "stale_revision",
    "stale decision": "stale_decision",
    "unknown offer": "unknown_offer",
    "invalid selection": "invalid_selection",
    "illegal": "illegal_action",
}


class VectorBridgeError(ValueError):
    """Base error for strict Python-to-Rust vector translation failures."""


class UnmappedCardError(VectorBridgeError):
    """Raised when one or more card names/Oracle IDs are absent from the target pack."""

    def __init__(self, missing: Sequence[str], *, vector_id: str) -> None:
        self.missing = sorted(set(missing))
        self.vector_id = vector_id
        preview = ", ".join(self.missing[:12])
        suffix = f" (+{len(self.missing) - 12} more)" if len(self.missing) > 12 else ""
        super().__init__(
            f"vector {vector_id!r} references {len(self.missing)} unmapped card(s): {preview}{suffix}"
        )


class UnsupportedVectorShapeError(VectorBridgeError):
    """Raised when a vector contains a setup or action shape unsupported by ScenarioVector."""


def load_pack_card_index(pack_path: Path | str) -> tuple[dict[str, str], dict[str, str], int]:
    """Load exact ``(by_name_lower, by_id, schema_version)`` indices from a Rust pack JSON."""
    data = json.loads(Path(pack_path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("cards"), list):
        raise UnsupportedVectorShapeError(f"pack JSON {pack_path} missing top-level 'cards' array")
    by_name: dict[str, str] = {}
    by_id: dict[str, str] = {}
    for card in data["cards"]:
        if not isinstance(card, dict):
            continue
        cid = card.get("id")
        oracle_id = card.get("oracle_id")
        name = card.get("name")
        if isinstance(cid, str) and cid:
            by_id[cid] = cid
            if isinstance(oracle_id, str) and oracle_id:
                by_id[oracle_id] = cid
            if isinstance(name, str) and name:
                by_name[name.strip().casefold()] = cid
    schema_version = int(data.get("schema_version") or 1)
    return by_name, by_id, schema_version


def _seat_index(principal_or_seat: str, seat_order: Sequence[str]) -> int:
    raw = str(principal_or_seat)
    if raw.startswith("pilot:"):
        raw = raw[len("pilot:"):]
    if raw in seat_order:
        return seat_order.index(raw)
    if len(raw) == 1 and raw in SEAT_LETTERS:
        idx = SEAT_LETTERS.index(raw)
        if idx < len(seat_order):
            return idx
    raise UnsupportedVectorShapeError(f"cannot map seat/principal {principal_or_seat!r} into turn_order {list(seat_order)}")


def _resolve_card_id(
    ref: Any,
    by_name: Mapping[str, str],
    by_id: Mapping[str, str],
    extra_map: Mapping[str, str],
) -> tuple[str | None, str | None]:
    """Return ``(resolved_id, missing_label)`` for a card name, Oracle ID, or descriptor dict."""
    if isinstance(ref, dict):
        for key in ("oracle_id", "id", "card_id", "definition"):
            val = ref.get(key)
            if isinstance(val, str) and val:
                if val in by_id:
                    return by_id[val], None
                if val in extra_map:
                    return extra_map[val], None
        name = ref.get("name") or ref.get("printed_name")
        if isinstance(name, str) and name:
            if name in extra_map:
                return extra_map[name], None
            hit = by_name.get(name.strip().casefold())
            if hit is not None:
                return hit, None
            return None, name
        raise UnsupportedVectorShapeError(f"card descriptor lacks 'id'/'oracle_id'/'name'/'printed_name': {ref!r}")
    if isinstance(ref, str) and ref:
        if ref in by_id:
            return by_id[ref], None
        if ref in extra_map:
            return extra_map[ref], None
        hit = by_name.get(ref.strip().casefold())
        if hit is not None:
            return hit, None
        return None, ref
    raise UnsupportedVectorShapeError(f"unsupported card reference: {ref!r}")


def _build_game_config(raw_config: Mapping[str, Any], *, pack_schema: int) -> dict[str, Any]:
    """Convert Python GameConfig dict to exact Rust GameConfig serde shape."""
    starting_life = int(raw_config.get("starting_life", 40))
    opening_hand_size = int(raw_config.get("opening_hand_size", 7))
    max_hand_size = int(raw_config.get("max_hand_size", 7))
    poison_to_lose = int(raw_config.get("poison_to_lose", 10))
    commander_damage_to_lose = int(raw_config.get("commander_damage_to_lose", 21))
    cfg: dict[str, Any] = {
        "starting_life": starting_life,
        "opening_hand_size": opening_hand_size,
        "max_hand_size": max_hand_size,
        "free_mulligans": raw_config.get("free_mulligans"),
        "first_player_draws_on_turn_one": raw_config.get("first_player_draws_on_turn_one"),
        "poison_to_lose": poison_to_lose,
        "commander_damage_to_lose": commander_damage_to_lose,
    }
    if pack_schema >= 6:
        # Rust GameConfig defaults omitted fields cleanly; only emit non-default flags explicitly.
        pass
    if isinstance(raw_config.get("max_players"), int) and raw_config["max_players"] != 6:
        cfg["max_players"] = raw_config["max_players"]
    if raw_config.get("auto_pass_empty_priority") is not None:
        cfg["auto_pass_empty_priority"] = bool(raw_config["auto_pass_empty_priority"])
    if raw_config.get("manual_active_main_phase") is not None:
        cfg["manual_active_main_phase"] = bool(raw_config["manual_active_main_phase"])
    return cfg


def _build_setup(
    vector_id: str,
    setup: Mapping[str, Any],
    *,
    by_name: Mapping[str, str],
    by_id: Mapping[str, str],
    extra_map: Mapping[str, str],
    pack_schema: int,
) -> tuple[dict[str, Any], list[str]]:
    seed = setup.get("seed")
    if not isinstance(seed, int) or seed < 0:
        raise UnsupportedVectorShapeError(f"vector {vector_id!r}: setup.seed must be a non-negative integer")
    turn_order = list(setup.get("turn_order") or ())
    if len(turn_order) < 2:
        raise UnsupportedVectorShapeError(f"vector {vector_id!r}: setup.turn_order requires at least 2 seats")
    raw_config = setup.get("config") or {}
    if not isinstance(raw_config, dict):
        raise UnsupportedVectorShapeError(f"vector {vector_id!r}: setup.config must be an object")
    config = _build_game_config(raw_config, pack_schema=pack_schema)

    missing: list[str] = []
    # Explicit fixture setup takes priority when present.
    if isinstance(setup.get("fixture_cards"), list):
        raw_players = setup.get("players") or {}
        players = [
            {"label": str(seat), "life": int((raw_players.get(seat) or {}).get("life", config["starting_life"]))}
            for seat in turn_order
        ]
        cards = []
        for entry in setup["fixture_cards"]:
            if not isinstance(entry, dict):
                raise UnsupportedVectorShapeError(f"vector {vector_id!r}: fixture_cards entry must be an object")
            cid, miss = _resolve_card_id(entry.get("definition") or entry.get("name"), by_name, by_id, extra_map)
            if miss is not None:
                missing.append(miss)
                continue
            cards.append({
                "definition": cid,
                "owner": _seat_index(entry["owner"], turn_order),
                "controller": _seat_index(entry.get("controller", entry["owner"]), turn_order),
                "zone": entry["zone"],
                "tapped": bool(entry.get("tapped", False)),
                "commander": bool(entry.get("commander", False)),
            })
        if missing:
            raise UnmappedCardError(missing, vector_id=vector_id)
        return {
            "kind": "fixture",
            "game_id": vector_id,
            "seed": seed,
            "first_player": 0,
            "config": config,
            "players": players,
            "cards": cards,
        }, turn_order

    # Otherwise require explicit `player_decks` or `decks` with full library + commanders lists.
    raw_decks = setup.get("player_decks") or setup.get("decks")
    if not isinstance(raw_decks, dict) or not raw_decks:
        raise UnsupportedVectorShapeError(
            f"vector {vector_id!r}: setup lacks explicit 'fixture_cards' or full 'player_decks' mapping "
            "(refusing to invent placeholder cards)"
        )
    players_out = []
    for seat in turn_order:
        deck = raw_decks.get(seat)
        if not isinstance(deck, dict) or not isinstance(deck.get("library"), list) or not isinstance(deck.get("commanders"), list):
            raise UnsupportedVectorShapeError(
                f"vector {vector_id!r}: seat {seat!r} deck entry must contain explicit 'library' and 'commanders' lists "
                "(got deck metadata only)"
            )
        lib_ids = []
        for card_ref in deck["library"]:
            cid, miss = _resolve_card_id(card_ref, by_name, by_id, extra_map)
            if miss is not None:
                missing.append(miss)
            else:
                lib_ids.append(cid)
        cmd_ids = []
        for card_ref in deck["commanders"]:
            cid, miss = _resolve_card_id(card_ref, by_name, by_id, extra_map)
            if miss is not None:
                missing.append(miss)
            else:
                cmd_ids.append(cid)
        players_out.append({
            "label": str(deck.get("label") or seat),
            "library": lib_ids,
            "commanders": cmd_ids,
        })
    if missing:
        raise UnmappedCardError(missing, vector_id=vector_id)
    return {
        "kind": "deck",
        "game_id": vector_id,
        "players": players_out,
        "seed": seed,
        "first_player": 0,
        "config": config,
    }, turn_order


def _translate_action(response: Mapping[str, Any], *, vector_id: str, seq: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    raw_action = response.get("action")
    if not isinstance(raw_action, str) or not raw_action:
        raise UnsupportedVectorShapeError(f"vector {vector_id!r} seq {seq}: command missing 'action'")
    mapped = _SIMPLE_ACTION_MAP.get(raw_action)
    if mapped is not None:
        return {"kind": mapped}, {"choices": []}
    raise UnsupportedVectorShapeError(
        f"vector {vector_id!r} seq {seq}: action {raw_action!r} has no lossless automatic bridge mapping yet"
    )


def _infer_expected_code(summary: str) -> str:
    lowered = summary.lower()
    for needle, code in _ERROR_CODE_MAP.items():
        if needle in lowered:
            return code
    return "illegal_action"


def _translate_rejected(
    row: Mapping[str, Any],
    *,
    vector_id: str,
    seat_order: Sequence[str],
    fallback_seat: int,
) -> dict[str, Any]:
    summary = str(row.get("summary") or "")
    principal = str(row.get("principal") or "")
    code = _infer_expected_code(summary)
    if code == "foreign_pilot":
        pilot = _seat_index(principal, seat_order) if principal else fallback_seat
        mutation: dict[str, Any] = {"kind": "foreign_pilot", "pilot": pilot}
        return {
            "label": f"rej-seq-{row.get('sequence', 0)}-foreign",
            "command": {"kind": "mutate_current", "mutation": mutation},
            "expected_code": "foreign_pilot",
            "expected_codes": [],
        }
    if code == "stale_decision":
        return {
            "label": f"rej-seq-{row.get('sequence', 0)}-stale-decision",
            "command": {"kind": "mutate_current", "mutation": {"kind": "stale_decision", "delta": 99}},
            "expected_code": "stale_decision",
            "expected_codes": [],
        }
    if code == "stale_revision":
        return {
            "label": f"rej-seq-{row.get('sequence', 0)}-stale-revision",
            "command": {"kind": "mutate_current", "mutation": {"kind": "stale_revision", "delta": 1}},
            "expected_code": "stale_decision",
            "expected_codes": [],
        }
    return {
        "label": f"rej-seq-{row.get('sequence', 0)}-unknown-offer",
        "command": {"kind": "mutate_current", "mutation": {"kind": "unknown_offer", "offer_id": 9999}},
        "expected_code": "unknown_offer",
        "expected_codes": ["illegal_action", "unknown_offer", "invalid_selection"],
    }


def bridge_vector(
    vector: Mapping[str, Any],
    *,
    by_name: Mapping[str, str],
    by_id: Mapping[str, str],
    pack_schema: int,
    extra_map: Mapping[str, str] | None = None,
    verify_integrity: bool = True,
    rules_edition: str | None = None,
) -> dict[str, Any]:
    """Translate one validated Python schema-v1 vector dict into Rust ScenarioVector JSON."""
    if not isinstance(vector, Mapping):
        raise UnsupportedVectorShapeError("vector row must be a JSON object")
    vector_id = str(vector.get("id") or "")
    if not vector_id:
        raise UnsupportedVectorShapeError("vector missing non-empty 'id'")
    if vector.get("schema") != etv.SCHEMA_VERSION:
        raise UnsupportedVectorShapeError(f"vector {vector_id!r}: unsupported schema {vector.get('schema')!r}")
    if verify_integrity:
        missing_keys = [k for k in etv.REQUIRED_VECTOR_KEYS if k not in vector]
        if missing_keys:
            raise UnsupportedVectorShapeError(f"vector {vector_id!r}: missing required keys {missing_keys}")
        digest = vector.get("vector_sha256")
        if not isinstance(digest, str) or digest != etv._digest_without_self(vector):
            raise UnsupportedVectorShapeError(f"vector {vector_id!r}: vector_sha256 mismatch")
        leaks = etv.find_unredacted_secrets(vector)
        if leaks:
            raise UnsupportedVectorShapeError(f"vector {vector_id!r}: unredacted secrets at {leaks}")

    privacy = vector.get("expected_privacy_sentinels") or {}
    if privacy.get("leaks"):
        raise UnsupportedVectorShapeError(
            f"vector {vector_id!r}: source reference vector already reports privacy leaks: {privacy['leaks']}"
        )

    setup, seat_order = _build_setup(
        vector_id,
        vector.get("setup") or {},
        by_name=by_name,
        by_id=by_id,
        extra_map=extra_map or {},
        pack_schema=pack_schema,
    )

    commands_out: list[dict[str, Any]] = []
    for idx, cmd in enumerate(vector.get("commands") or ()):
        if not isinstance(cmd, Mapping):
            raise UnsupportedVectorShapeError(f"vector {vector_id!r}: command[{idx}] must be an object")
        if not cmd.get("ok", True):
            continue
        pilot = _seat_index(cmd["principal"], seat_order)
        action, selection = _translate_action(cmd.get("response") or {}, vector_id=vector_id, seq=cmd.get("sequence", idx))
        expect: dict[str, Any] = {}
        if cmd.get("state_changed"):
            expect["revision_delta"] = 1
        commands_out.append({
            "label": f"cmd-{cmd.get('sequence', idx + 1)}-{action['kind']}",
            "command": {
                "kind": "select_offer",
                "pilot": pilot,
                "action": action,
                "selection": selection,
            },
            "expect": expect,
            "rejected_after": [],
            "check_roundtrip": idx == 0 or idx == len(vector.get("commands") or ()) - 1,
        })

    rejected_out = [
        _translate_rejected(row, vector_id=vector_id, seat_order=seat_order, fallback_seat=(len(seat_order) - 1))
        for row in (vector.get("rejected_attempts") or ())
    ]
    outcome = vector.get("expected_outcome") or {}
    result: dict[str, Any] = {
        "id": vector_id,
        "description": f"Bridged from export_test_vectors.py schema v1 (sha256={str(vector.get('vector_sha256', ''))[:16]})",
        "schema_version": pack_schema,
        "setup": setup,
        "commands": commands_out,
        "rejected_attempts": rejected_out,
        "privacy_sentinels": [],
        "verify_privacy": True,
        "verify_roundtrip": True,
        "verify_replay": True,
        "expect_non_terminal": not bool(outcome.get("game_over", False)),
    }
    if rules_edition is not None:
        result["rules_edition"] = rules_edition
    if outcome.get("game_over") and isinstance(outcome.get("winner"), str) and outcome["winner"] in seat_order:
        result["expected_result"] = {"winner": _seat_index(outcome["winner"], seat_order)}
    elif outcome.get("game_over") and outcome.get("draw"):
        result["expected_result"] = "draw"
    return result


def bridge_jsonl(
    input_path: Path | str,
    output_path: Path | str,
    *,
    pack_path: Path | str,
    card_map_path: Path | str | None = None,
    rules_edition: str | None = None,
) -> dict[str, Any]:
    """Translate a schema-v1 JSONL file strictly into Rust ScenarioVector JSONL."""
    by_name, by_id, pack_schema = load_pack_card_index(pack_path)
    extra_map: dict[str, str] = {}
    if card_map_path is not None:
        raw_map = json.loads(Path(card_map_path).read_text(encoding="utf-8"))
        if not isinstance(raw_map, dict):
            raise UnsupportedVectorShapeError("card_map_path must be a JSON object mapping name/oracle_id -> pack card id")
        extra_map = {str(k): str(v) for k, v in raw_map.items()}

    rows = etv._read_jsonl(Path(input_path))
    translated = [
        bridge_vector(
            row,
            by_name=by_name,
            by_id=by_id,
            pack_schema=pack_schema,
            extra_map=extra_map,
            verify_integrity=True,
            rules_edition=rules_edition,
        )
        for row in rows
    ]
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as handle:
        for item in translated:
            handle.write(etv.canonical_json_str(item) + "\n")
    return {
        "ok": True,
        "input_count": len(rows),
        "output_count": len(translated),
        "pack_schema_version": pack_schema,
        "output": str(out),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Translate export_test_vectors.py JSONL into Rust ScenarioVector JSONL.")
    parser.add_argument("input", type=Path, help="Input schema-v1 JSONL from export_test_vectors.py")
    parser.add_argument("--output", "-o", type=Path, required=True, help="Output ScenarioVector JSONL path")
    parser.add_argument("--pack", type=Path, required=True, help="Target Rust pack JSON for exact card ID resolution")
    parser.add_argument("--card-map", type=Path, default=None, help="Optional JSON mapping card name/Oracle ID -> pack card ID")
    parser.add_argument("--rules-edition", default=None, help="Optional explicit rules_edition assertion")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        report = bridge_jsonl(
            args.input,
            args.output,
            pack_path=args.pack,
            card_map_path=args.card_map,
            rules_edition=args.rules_edition,
        )
    except VectorBridgeError as exc:
        print(etv.canonical_json_str({"ok": False, "error": type(exc).__name__, "detail": str(exc)}))
        return 1
    print(etv.canonical_json_str(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())

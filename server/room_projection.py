from __future__ import annotations

"""Viewer-scoped room and deck metadata from SQLite rows."""

import json
import sqlite3
from typing import Any

from quorune.deck import DeckDefinition

from .codex_seat_config import LOCAL_AI_MODEL, local_ai_difficulty
from .deck_readiness import compact_deck_preflight
from .lobby_lifecycle import RoomRuleZero, removal_token
from .personal_seats import PERSONAL_MODEL, PersonalSeat


_READ_ONLY_DECK_SOURCES = {
    "followed_deck": "followed", "liked_deck": "liked",
    "discovered_deck": "discovered", "precon_source_id": "precon",
}


def room_deck_editor_source(
    connection: sqlite3.Connection, room_id: str, guest_id: str,
) -> tuple[str | None, DeckDefinition] | None:
    row = connection.execute(
        """SELECT d.deck_id, d.definition_json, d.preflight_json FROM room_seats s
           JOIN decks d ON d.deck_id = s.deck_id AND d.owner_guest_id = s.guest_id
           WHERE s.room_id = ? AND s.guest_id = ?""",
        (room_id, guest_id),
    ).fetchone()
    if row is None:
        return None
    preflight = json.loads(row["preflight_json"] or "{}")
    if any(preflight.get(key) for key in _READ_ONLY_DECK_SOURCES):
        return None
    return (
        None if preflight.get("session_only") else preflight.get("primer_source_deck_id") or row["deck_id"],
        DeckDefinition.from_dict(json.loads(row["definition_json"])),
    )


def room_projection_row(connection: sqlite3.Connection, room_id: str) -> sqlite3.Row | None:
    return connection.execute(
        """
        SELECT room.*, terrain.environment AS table_map, owner.is_system_account AS system_owner, EXISTS(SELECT 1 FROM release_handoff WHERE expires_at > unixepoch()) AS restarting,
               owner.revoked_at IS NOT NULL AND owner.is_system_account = 0 AS owner_deleted,
               lease.expires_at AS lobby_expires, checklist.room_id AS rule_zero_room_id,
               checklist.bracket, checklist.proxy_policy, checklist.house_rules, checklist.expected_minutes,
               delay.delay_seconds AS spectator_delay_seconds
        FROM rooms room JOIN guest_sessions owner ON owner.guest_id = room.owner_guest_id
        LEFT JOIN room_table_maps terrain ON terrain.room_id = room.room_id
        LEFT JOIN room_lobby_leases lease ON lease.room_id = room.room_id
        LEFT JOIN room_rule_zero checklist ON checklist.room_id = room.room_id
        LEFT JOIN room_spectator_delay delay ON delay.room_id = room.room_id AND room.visibility = 'public'
        WHERE room.room_id = ?
        """,
        (room_id,),
    ).fetchone()


def _rule_zero(row: sqlite3.Row) -> RoomRuleZero:
    return {
        "bracket": row["bracket"],
        "proxy_policy": row["proxy_policy"],
        "house_rules": row["house_rules"],
        "expected_minutes": row["expected_minutes"],
    }


def room_seat_rows(connection: sqlite3.Connection, room_id: str) -> list[sqlite3.Row]:
    return connection.execute(
        """
        SELECT s.seat, s.ready, s.guest_id, g.display_name, g.is_system_account,
               g.revoked_at IS NOT NULL AND g.is_system_account = 0 AS deleted,
               d.deck_id, d.name AS deck_name,
               d.deck_list_fingerprint, d.preflight_json, a.seat AS codex_seat,
               a.model, a.reasoning_effort, a.ultrafast, a.ultrafast_available,
               b.bot_id = s.guest_id AS replaceable, m.joined_at, reentry.seat_token
        FROM room_seats s
        LEFT JOIN guest_sessions g ON g.guest_id = s.guest_id
        LEFT JOIN decks d ON d.deck_id = s.deck_id
        LEFT JOIN room_codex_seats a ON a.room_id = s.room_id AND a.seat = s.seat
        LEFT JOIN room_codex_backfills b ON b.room_id = s.room_id AND b.seat = s.seat
        LEFT JOIN room_members m ON m.room_id = s.room_id AND m.guest_id = s.guest_id
        LEFT JOIN room_guest_admission reentry ON reentry.room_id = s.room_id AND reentry.guest_id = s.guest_id
        WHERE s.room_id = ? ORDER BY s.seat
        """,
        (room_id,),
    ).fetchall()


def project_room(
    room_id: str, room: sqlite3.Row, seats: list[sqlite3.Row], guest_id: str,
    *, spectator: bool, is_owner: bool, expired: bool, requests: list[dict[str, Any]] | None,
    pilots: dict[str, PersonalSeat],
) -> dict[str, Any]:
    redact_spectator = spectator and not is_owner
    seat_payloads: list[dict[str, Any]] = []
    needs_replacement = False
    for row in seats:
        personal = row["model"] == PERSONAL_MODEL
        local_ai = row["model"] == LOCAL_AI_MODEL
        mine = not personal and not spectator and row["guest_id"] == guest_id
        pilot = pilots.get(row["seat"]) if personal else None
        if pilot and (pilot.room != room_id or pilot.seat != row["seat"] or
                      pilot.participant != row["guest_id"] or pilot.submitted != row["deck_id"]):
            pilot = None
        controls_pilot = bool(pilot and pilot.owner == guest_id)
        # Preserve occupancy and game controls without publishing a service identity.
        anonymous = bool(row["is_system_account"]) and not mine
        deck_payload = None
        if (row["deck_id"] is not None and (not redact_spectator or controls_pilot)
                and (not personal or pilot is not None) and not row["deleted"]):
            try:
                preflight = json.loads(str(row["preflight_json"] or "{}"))
            except json.JSONDecodeError:
                preflight = {}
            format_legality = preflight.get("format_legality") or {}
            legality_issues = format_legality.get("issues") or []
            deck_payload = {
                "deck_id": row["deck_id"],
                "name": row["deck_name"],
                "format_legality": {
                    "status": str(format_legality.get("status") or "unknown"),
                    "issue_count": len(legality_issues),
                    # Card names in an unrevealed deck remain visible only
                    # to its owner; other room members receive the public
                    # override state and count.
                    "issues": legality_issues if mine else [],
                },
            }
            if mine or controls_pilot or (row["codex_seat"] and row["model"] != PERSONAL_MODEL and is_owner):
                deck_payload["deck_list_fingerprint"] = row["deck_list_fingerprint"]
            if is_owner and "trusted_only_ready" in preflight:
                # Only the submitting player may see the actual cards.
                checks = compact_deck_preflight(preflight)
                if not row["ready"] and not checks["data_integrity_issue"]:
                    needs_replacement = True
                deck_payload["coverage_complete"] = bool(
                    preflight.get("card_rules_ready", checks["trusted_only_ready"]) and not checks["data_integrity_issue"]
                    and not checks["affected_card_count"]
                )
            if mine and "trusted_only_ready" in preflight:
                deck_payload["preflight"] = compact_deck_preflight(preflight)
            if mine:
                for source, marker in _READ_ONLY_DECK_SOURCES.items():
                    if preflight.get(source):
                        deck_payload[marker] = True
        seat_payloads.append(
            {
                "seat": str(row["seat"]),
                "guest_id": None if anonymous or redact_spectator or row["codex_seat"] or row["deleted"] else row["guest_id"],
                "display_name": (f"Local AI {row['seat']}" if local_ai else
                                 f"Personal pilot {row['seat']}" if personal else
                                 f"Codex {row['seat']}" if row["codex_seat"] else
                                 f"Seat {row['seat']}" if anonymous else row["display_name"]),
                "ready": bool(row["ready"]),
                "deck": deck_payload,
                "mine": mine,
                **({"removal_token": removal_token(room_id, row["guest_id"], row["joined_at"], row["seat_token"])}
                   if requests is not None and row["guest_id"] is not None and not mine else {}),
                **({"codex": True} if row["codex_seat"] else {}),
                **({"local_ai": True, "local_ai_difficulty": local_ai_difficulty(row["reasoning_effort"])}
                   if local_ai else {}),
                **({"personal_pilot": True} if personal else {}),
                **({"personal_mine": True} if controls_pilot else {}),
                **({"personal_delegated": True} if pilot and pilot.replaced else {}),
                **({"codex_replaceable": True} if row["replaceable"] and room["status"] == "open" else {}),
                **({"codex_speed": {
                    "ultrafast": bool(row["ultrafast"]),
                    "ultrafast_available": bool(row["ultrafast_available"]),
                }} if row["codex_seat"] and not (personal or local_ai) and is_owner else {}),
            }
        )
    show_rule_zero = bool(
        room["rule_zero_room_id"] and room["status"] == "open" and room["game_id"] is None
        and not expired and (is_owner or any(seat["mine"] for seat in seat_payloads))
    )
    return {
        "room_id": room_id,
        **({"table_map": room["table_map"]} if room["table_map"] else {}),
        "owner_guest_id": "" if redact_spectator or room["owner_deleted"] or (room["system_owner"] and not is_owner) else str(room["owner_guest_id"]),
        "visibility": str(room["visibility"]),
        **({"restarting": True} if room["restarting"] and room["status"] == "open" else {}),
        "status": "closed" if expired else str(room["status"]),
        "format_profile": str(room["format_profile"]),
        "seat_count": int(room["seat_count"]),
        "game_id": room["game_id"],
        "spectator": spectator,
        "seats": seat_payloads,
        **({"needs_deck_repair": True} if is_owner and needs_replacement else {}),
        **({"join_requests": requests} if requests is not None else {}),
        **({"rule_zero": _rule_zero(room)} if show_rule_zero else {}),
        **({"spectator_delay_seconds": room["spectator_delay_seconds"]} if room["spectator_delay_seconds"] else {}),
    }

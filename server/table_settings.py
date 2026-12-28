from __future__ import annotations

"""Authenticated table settings are a small, versioned control-plane resource."""

import json
import sqlite3
from typing import Annotated, Any, Literal, TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from quorune.turn_priority_model import PRIORITY_STOP_IDS, PriorityWindowHolds

if TYPE_CHECKING:
    from .store import ServerStore


Seat = Literal["A", "B", "C", "D"]
Zone = Literal["hand", "battlefield", "command", "graveyard", "exile", "library", "stack"]
Lane = Literal["creatures", "planeswalkers", "lands", "support"]
RailPanel = Literal["stack", "activity", "card"]
Scale = Annotated[float, Field(ge=0.6, le=1.6, allow_inf_nan=False)]
OpponentWidth = Annotated[float, Field(ge=50, le=200, allow_inf_nan=False)]
StopList = Annotated[list[str], Field(max_length=len(PRIORITY_STOP_IDS))]
HexColor = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


def _check_stops(stops: list[str], *, seat_scoped: bool = False) -> None:
    if len(stops) != len(set(stops)) or any(
        stop not in PRIORITY_STOP_IDS or (seat_scoped and stop == "before_my_turn")
        for stop in stops
    ):
        raise ValueError("Priority stops must be distinct represented steps")


class TableLayoutFields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    handPanelHeight: float | None = Field(default=None, ge=100, le=650)
    handWidth: float | None = Field(default=None, ge=35, le=76)
    handArtFocused: bool | None = None
    opponentWidths: dict[Seat, OpponentWidth] | None = None
    handAutoCollapse: bool | None = None
    cardScale: Scale | None = None
    zoneCardScale: dict[Zone, Scale] | None = None
    battlefieldLaneScale: dict[Lane, Scale] | None = None
    opponentView: Literal["all", "A", "B", "C", "D"] | None = None
    rightRailWidth: float | None = Field(default=None, ge=260, le=520)
    rightRailOrder: list[RailPanel] | None = Field(default=None, min_length=3, max_length=3)
    inspectorCollapsed: bool | None = None
    boardDensity: Literal["comfortable", "compact"] | None = None
    compactPhaseRail: bool | None = None
    activityVisible: bool | None = None
    seatPatterns: bool | None = None

    @field_validator("rightRailOrder")
    @classmethod
    def valid_panels(cls, values: list[RailPanel] | None) -> list[RailPanel] | None:
        if values is not None and len(set(values)) != 3:
            raise ValueError("Table rail order must contain each panel once")
        return values


class SystemColors(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    main: HexColor
    accent: HexColor
    active: HexColor
    inactive: HexColor
    hover: HexColor
    focus: HexColor

    @field_validator("*")
    @classmethod
    def normalize_hex_color(cls, color: str) -> str:
        return color.lower()


class TablePreferencesPatch(TableLayoutFields):
    systemColors: SystemColors | None = None
    autoMana: bool | None = None
    autoPass: bool | None = None
    holdNewStack: bool | None = None
    holdNewSpells: bool | None = None
    holdNewAbilities: bool | None = None
    holdTargetedCreatures: bool | None = None
    holdOpponentAttacks: bool | None = None
    holdCounterableSpells: bool | None = None
    holdGraveyard: bool | None = None
    passWithOptionalActivations: bool | None = None
    priorityStops: StopList | None = None
    seatPriorityStops: dict[Seat, StopList] | None = None
    laptopLayout: TableLayoutFields | None = None
    phoneLayout: TableLayoutFields | None = None
    spectatorLayout: TableLayoutFields | None = None

    @field_validator("priorityStops")
    @classmethod
    def valid_global_stops(cls, stops: StopList | None) -> StopList | None:
        if stops is not None:
            _check_stops(stops)
        return stops

    @field_validator("seatPriorityStops")
    @classmethod
    def valid_seat_stops(cls, values: dict[Seat, StopList] | None) -> dict[Seat, StopList] | None:
        for stops in (values or {}).values():
            _check_stops(stops, seat_scoped=True)
        return values

class TableColors(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    accent: HexColor
    background: HexColor

    @field_validator("accent", "background")
    @classmethod
    def normalize_hex_color(cls, color: str) -> str:
        return color.lower()


class TableSettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    guest_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    preferences: TablePreferencesPatch | None = None
    colors: TableColors | None = None

    @model_validator(mode="after")
    def require_changes(self) -> TableSettingsPatch:
        if not self.preference_changes() and self.colors is None:
            raise ValueError("Choose at least one table setting to save")
        return self

    def preference_changes(self) -> dict[str, Any]:
        return self.preferences.model_dump(exclude_none=True) if self.preferences is not None else {}


def read_table_settings(connection: sqlite3.Connection, guest_id: str) -> dict[str, Any]:
    entry = connection.execute(
        "SELECT preferences_json, colors_json FROM guest_table_settings WHERE guest_id = ?",
        (guest_id,),
    ).fetchone()
    return {
        "guest_id": guest_id,
        "preferences": json.loads(entry["preferences_json"]) if entry and entry["preferences_json"] else None,
        "colors": json.loads(entry["colors_json"]) if entry and entry["colors_json"] else None,
    }


def write_table_settings(
    connection: sqlite3.Connection,
    guest_id: str,
    patch: TableSettingsPatch,
) -> dict[str, Any]:
    current = read_table_settings(connection, guest_id)
    preferences = current["preferences"]
    updates = patch.preference_changes()
    if updates:
        preferences = {**(preferences or {}), **updates}
    colors = patch.colors.model_dump() if patch.colors is not None else current["colors"]
    connection.execute(
        """
        INSERT INTO guest_table_settings(guest_id, preferences_json, colors_json)
        VALUES (?, ?, ?)
        ON CONFLICT(guest_id) DO UPDATE SET
            preferences_json = excluded.preferences_json,
            colors_json = excluded.colors_json,
            updated_at = CURRENT_TIMESTAMP
        """,
        (
            guest_id,
            json.dumps(preferences, separators=(",", ":")) if preferences is not None else None,
            json.dumps(colors, separators=(",", ":")) if colors is not None else None,
        ),
    )
    return {"guest_id": guest_id, "preferences": preferences, "colors": colors}


def account_priority_defaults(preferences: dict[str, Any] | None) -> PriorityWindowHolds:
    hold_keys = (
        "holdNewStack", "holdNewSpells", "holdNewAbilities", "holdTargetedCreatures", "holdOpponentAttacks", "holdGraveyard",
    )
    keys = ("priorityStops", "seatPriorityStops", "autoPass", *hold_keys)
    settings = preferences or {}
    try:
        validated = TablePreferencesPatch.model_validate({key: settings[key] for key in keys if key in settings})
    except ValidationError:
        return PriorityWindowHolds((), True)
    return PriorityWindowHolds(
        tuple(validated.priorityStops or ()),
        validated.autoPass is False or any(getattr(validated, key) for key in hold_keys),
        seat_steps=tuple((seat, tuple(steps)) for seat, steps in (validated.seatPriorityStops or {}).items()),
    )


class MatchPrioritySettings:
    """Store negotiated phase holds independently from transient passing consent."""

    def __init__(self, store: ServerStore) -> None:
        self.store = store
        with store._connection(write=True) as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS match_priority_settings (
                    game_id TEXT NOT NULL REFERENCES games(game_id) ON DELETE CASCADE,
                    seat TEXT NOT NULL,
                    guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
                    timeline TEXT,
                    holds_json TEXT NOT NULL,
                    PRIMARY KEY (game_id, seat)
                )
            """)

    def save(
        self, game_id: str, seat: str, guest_id: str, timeline: str | None, holds: PriorityWindowHolds,
        *, negotiated: bool,
    ) -> None:
        durable = PriorityWindowHolds(holds.steps, holds.preserve_empty, seat_steps=holds.seat_steps)
        with self.store._connection(write=True) as connection:
            if not negotiated and connection.execute("""
                SELECT 1 FROM match_priority_settings WHERE game_id = ? AND seat = ? AND guest_id = ?
            """, (game_id, seat, guest_id)).fetchone() is None:
                return
            saved = connection.execute("""
                INSERT INTO match_priority_settings (game_id, seat, guest_id, timeline, holds_json)
                SELECT g.game_id, s.seat, s.guest_id, ?, ? FROM games g
                JOIN room_seats s ON s.room_id = g.room_id
                WHERE g.game_id = ? AND s.seat = ? AND s.guest_id = ?
                ON CONFLICT (game_id, seat) DO UPDATE SET
                    guest_id = excluded.guest_id, timeline = excluded.timeline, holds_json = excluded.holds_json
            """, (timeline, json.dumps(durable.to_dict()), game_id, seat, guest_id))
            if saved.rowcount != 1:
                from .store import StoreForbidden

                raise StoreForbidden("The game seat changed")

    def _saved_rows(self, game_id: str) -> list[sqlite3.Row]:
        with self.store._connection() as connection:
            return connection.execute("""
                SELECT p.seat, p.guest_id, s.guest_id AS current_guest_id, p.timeline, p.holds_json
                FROM match_priority_settings p
                JOIN games g ON g.game_id = p.game_id
                JOIN room_seats s ON s.room_id = g.room_id AND s.seat = p.seat
                WHERE p.game_id = ?
            """, (game_id,)).fetchall()

    def restore(self, game_id: str, timeline: str | None) -> dict[str, PriorityWindowHolds]:
        return {
            row["seat"]: (PriorityWindowHolds.from_dict(json.loads(row["holds_json"]))
                          if row["timeline"] == timeline and row["guest_id"] == row["current_guest_id"]
                          else PriorityWindowHolds((), True))
            for row in self._saved_rows(game_id)
        }

    def read(self, game_id: str, seat: str, guest_id: str, timeline: str | None) -> PriorityWindowHolds | None:
        for row in self._saved_rows(game_id):
            if row["seat"] == seat and row["guest_id"] == row["current_guest_id"] == guest_id and row["timeline"] == timeline:
                return PriorityWindowHolds.from_dict(json.loads(row["holds_json"]))
        return None

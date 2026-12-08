from __future__ import annotations

"""Authenticated table settings are a small, versioned control-plane resource."""

import json
import sqlite3
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from quorune.turn_priority_model import PRIORITY_STOP_IDS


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


class TablePreferencesPatch(TableLayoutFields):
    autoMana: bool | None = None
    autoPass: bool | None = None
    holdNewStack: bool | None = None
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

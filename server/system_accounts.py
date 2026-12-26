from __future__ import annotations

"""Operator-managed classification of non-player accounts."""

import hmac
import sqlite3
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Path, Query
from pydantic import Field

from .request_auth import HEX_ID_32_PATTERN, RequestRuntime, StrictModel, _csrf, _guest, _runtime


class _SystemAccountUpdate(StrictModel):
    system_account: bool = Field(strict=True)


def _can_manage(connection: sqlite3.Connection, actor: str, operator_id: str | None) -> bool:
    if operator_id is None or not hmac.compare_digest(actor, operator_id):
        return False
    return connection.execute(
        """
        SELECT 1 FROM guest_sessions g
        JOIN guest_discord_identities linked ON linked.guest_id = g.guest_id
        WHERE g.guest_id = ? AND g.revoked_at IS NULL AND g.is_system_account = 0
        """,
        (actor,),
    ).fetchone() is not None


def _system_accounts(connection: sqlite3.Connection, actor: str, query: str) -> list[dict[str, Any]]:
    query = query.strip()
    prefix = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    rows = connection.execute(
        """
        SELECT guest_id AS id, display_name, is_system_account AS system_account
        FROM guest_sessions
        WHERE revoked_at IS NULL AND guest_id != ?
          AND ((? = '' AND is_system_account = 1) OR (? != '' AND display_name LIKE ? ESCAPE '\\'))
        ORDER BY display_name COLLATE NOCASE, guest_id LIMIT 40
        """,
        (actor, query, query, prefix),
    ).fetchall()
    return [{**dict(row), "system_account": bool(row["system_account"])} for row in rows]


def register_system_account_routes(app: FastAPI, operator_id: str | None) -> None:
    @app.get("/api/v1/me/system-accounts")
    def list_system_accounts(
        guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
        query: Annotated[str, Query(max_length=40)] = "",
    ) -> dict[str, Any]:
        actor = guest["guest_id"]
        with runtime.store._connection() as connection:
            connection.execute("BEGIN")
            if not _can_manage(connection, actor, operator_id):
                return {"can_manage": False}
            return {"can_manage": True, "accounts": _system_accounts(connection, actor, query)}

    @app.put("/api/v1/me/system-accounts/{account_id}", dependencies=[Depends(_csrf)])
    def update_system_account(
        account_id: Annotated[str, Path(pattern=HEX_ID_32_PATTERN)],
        body: _SystemAccountUpdate,
        guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
    ) -> dict[str, bool]:
        actor = guest["guest_id"]
        with runtime.store._connection(write=True) as connection:
            if not _can_manage(connection, actor, operator_id):
                raise HTTPException(403, "Only the configured account manager can do this.")
            if account_id == actor:
                raise HTTPException(409, "The account manager must remain a player account.")
            updated = connection.execute(
                "UPDATE guest_sessions SET is_system_account = ? WHERE guest_id = ? AND revoked_at IS NULL",
                (int(body.system_account), account_id),
            )
            if not updated.rowcount:
                raise HTTPException(404, "Account not found.")
            if body.system_account:
                connection.execute("DELETE FROM room_player_presence WHERE guest_id = ?", (account_id,))
        return {"system_account": body.system_account}

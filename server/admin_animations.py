"""Private animation review. Only fixed spectator examples and the public card catalog are read."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import sqlite3
from typing import Protocol

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from quorune.carddb import CardDatabase

from .request_auth import RequestRuntime, StrictModel, _csrf, _guest, _runtime, private_json
from .store import utc_now


class _Runtime(RequestRuntime, Protocol):
    card_db: CardDatabase


class ReviewEdit(StrictModel):
    scene_id: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,127}$")
    text: str = Field(max_length=4000)
    revision: int = Field(strict=True, ge=0, lt=2**63 - 1)
    map: str = Field(max_length=64, pattern=r"^[^\x00-\x1f\x7f]*$")
    view: str = Field(max_length=64, pattern=r"^[^\x00-\x1f\x7f]*$")


def initialize(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS admin_animation_notes (
        scene_id TEXT PRIMARY KEY NOT NULL CHECK(length(scene_id) BETWEEN 1 AND 128),
        text TEXT NOT NULL CHECK(length(text)<=4000),
        revision INTEGER NOT NULL CHECK(typeof(revision)='integer' AND revision>0),
        map TEXT NOT NULL, view TEXT NOT NULL, updated_at TEXT NOT NULL)""")


def _authorize(db, request: Request, runtime: RequestRuntime, guest: dict) -> None:
    from .user_admin import _require
    _require(db, runtime.store, guest["guest_id"], "admin.manage_roles", request, also=("account.read",))


@lru_cache(maxsize=1)
def _cases() -> dict:
    # Generated only from independent seeded fixtures. No endpoint accepts a
    # saved game ID, request principal, client-provided state, or decklist.
    data = json.loads(Path(__file__).with_name("animation_cases.json").read_bytes())
    if data["version"] != 1:
        raise ValueError("Unknown animation example format")
    return data


def _catalog(db: CardDatabase) -> dict:
    cards = {}
    for entry in json.loads(Path(__file__).with_name("animation_cards.json").read_bytes()):
        # Token names can describe several different prints. An example may
        # pin one public definition. The browser never supplies this selection.
        name = entry if isinstance(entry, str) else entry["name"]
        try:
            card = db.lookup(name, fuzzy=False) if isinstance(entry, str) else db.by_oracle_id(entry["oracle_id"])
        except KeyError:
            # Small fixture installs can lack optional examples.
            continue
        if card.name != name:
            raise ValueError("Animation example definition does not match its printed name")
        row = dict(cid=card.oracle_id[:8], n=card.name, m=card.mana_cost, mv=card.mana_value,
                   t=card.type_line, colors=list(card.colors))
        if card.power is not None:
            row.update(p=card.power, q=card.toughness)
        if card.keywords:
            row["k"] = list(card.keywords)
        if card.produced_mana:
            row["produced_mana"] = list(card.produced_mana)
        cards[name] = row
    return {"version": 1, "cases": _cases()["cases"], "cards": cards}


def _require_table(db: sqlite3.Connection) -> None:
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='admin_animation_notes'").fetchone():
        raise HTTPException(409, "Upgrade the server database before saving animation notes.")


def register_animation_routes(router: APIRouter) -> None:
    @router.get("/animations/scenes")
    def scenes(request: Request, guest: dict = Depends(_guest), runtime: _Runtime = Depends(_runtime)):
        with runtime.store._connection() as db:
            db.execute("BEGIN")
            _authorize(db, request, runtime, guest)
        return private_json(_catalog(runtime.card_db))

    @router.get("/animations/notes")
    def notes(request: Request, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        with runtime.store._connection() as db:
            db.execute("BEGIN")
            _authorize(db, request, runtime, guest)
            _require_table(db)
            rows = db.execute("""SELECT scene_id,text,revision,map,view,updated_at
                                 FROM admin_animation_notes ORDER BY scene_id""")
            return private_json({"notes": [dict(row) for row in rows]})

    @router.put("/animations/notes", dependencies=[Depends(_csrf)])
    def edit(body: ReviewEdit, request: Request, guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        if "\x00" in body.text:
            raise HTTPException(422, "Please use plain text.")
        with runtime.store._connection(write=True) as db:
            _authorize(db, request, runtime, guest)
            _require_table(db)
            row = db.execute("SELECT revision FROM admin_animation_notes WHERE scene_id=?", (body.scene_id,)).fetchone()
            if body.revision != (row["revision"] if row else 0):
                raise HTTPException(409, "This note has changed. Reload it before saving.")
            # Keep a revision even when clearing text to prevent resurrection
            # by an old tab. The binding is data, never executable markup.
            result = db.execute("""
                INSERT INTO admin_animation_notes(scene_id,text,revision,map,view,updated_at) VALUES(?,?,?,?,?,?)
                ON CONFLICT(scene_id) DO UPDATE SET text=excluded.text, revision=excluded.revision,
                    map=excluded.map, view=excluded.view, updated_at=excluded.updated_at
                RETURNING scene_id,text,revision,map,view,updated_at
            """, (body.scene_id, body.text, body.revision + 1, body.map, body.view, utc_now())).fetchone()
        return private_json(dict(result))

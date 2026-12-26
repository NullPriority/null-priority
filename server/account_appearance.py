"""Personal profile sources stay scoped to the existing server-owned player."""
from __future__ import annotations

import sqlite3
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import Field

from .profile_media import decode_upload, provider_image
from .request_auth import RequestRuntime, StrictModel, _bearer, _csrf, _guest, _runtime, no_store
from .store_errors import StoreForbidden


Source = Literal["custom", "discord", "google", "apple"]
Media = Literal["avatar", "banner"]
_FIELDS = ("display_name", "avatar", "banner")


class Choices(StrictModel):
    display_name: Source
    avatar: Source
    banner: Source


class AppearanceChange(StrictModel):
    revision: int = Field(ge=0, strict=True)
    sources: Choices
    display_name: str | None = Field(default=None, max_length=40)
    avatar_data: str | None = Field(default=None, repr=False)
    banner_data: str | None = Field(default=None, repr=False)


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS guest_appearance(
        guest_id TEXT PRIMARY KEY REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
        revision INTEGER NOT NULL DEFAULT 0, name_source TEXT NOT NULL DEFAULT 'custom',
        avatar_source TEXT NOT NULL DEFAULT 'custom', banner_source TEXT NOT NULL DEFAULT 'custom')""")
    db.execute("""CREATE TABLE IF NOT EXISTS guest_appearance_values(
        guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
        source TEXT NOT NULL CHECK(source IN ('custom','discord','google','apple')),
        display_name TEXT, avatar BLOB, banner BLOB, PRIMARY KEY(guest_id,source))""")


def _name(value):
    if not isinstance(value, str) or not value.isprintable() or not value.strip() or len(value) > 40:
        raise ValueError("Use a display name of 1 to 40 visible characters.")
    return value.strip()


def _read(db, guest):
    account = db.execute("SELECT * FROM guest_appearance WHERE guest_id=?", (guest,)).fetchone()
    rev = account["revision"] if account else 0
    sources = dict(zip(_FIELDS, (account[k] for k in ("name_source", "avatar_source", "banner_source")))) if account else dict.fromkeys(_FIELDS, "custom")
    rows = db.execute("""SELECT source, display_name, avatar IS NOT NULL AS avatar, banner IS NOT NULL AS banner
                         FROM guest_appearance_values WHERE guest_id=?""", (guest,))
    values = {}
    for row in rows:
        src = row["source"]
        items = {"display_name": row["display_name"]}
        for field in ("avatar", "banner"):
            items[field + "_url"] = f"/api/v1/me/appearance/media/{src}/{field}?v={rev}" if row[field] else None
        values[src] = items
    if "custom" not in values:
        name = db.execute("SELECT display_name FROM guest_sessions WHERE guest_id=?", (guest,)).fetchone()[0]
        values["custom"] = dict(display_name=name, avatar_url=None, banner_url=None)
    return dict(guest_id=guest, revision=rev, sources=sources,
                display_name=values[sources["display_name"]]["display_name"],
                avatar_url=values[sources["avatar"]]["avatar_url"],
                banner_url=values[sources["banner"]]["banner_url"],
                custom=values["custom"], providers={k: v for k, v in values.items() if k != "custom"})


def _ensure(db, guest):
    db.execute("INSERT OR IGNORE INTO guest_appearance(guest_id) VALUES(?)", (guest,))
    db.execute("""INSERT OR IGNORE INTO guest_appearance_values(guest_id, source, display_name)
                  SELECT guest_id, 'custom', display_name FROM guest_sessions WHERE guest_id=?""", (guest,))


def _apply(db, guest, choices):
    values = _read(db, guest)
    for field, src in choices.items():
        key = field if field == "display_name" else field + "_url"
        if src != "custom" and not values["providers"].get(src, {}).get(key):
            raise ValueError("This provider has no current value for that field.")
    db.execute("""UPDATE guest_appearance SET revision=revision+1, name_source=?, avatar_source=?,
                  banner_source=? WHERE guest_id=?""", (*(choices[key] for key in _FIELDS), guest))
    result = _read(db, guest)
    db.execute("UPDATE guest_sessions SET display_name=? WHERE guest_id=?", (result["display_name"], guest))
    return result


def _update_row(db, guest, src, changes):
    db.execute("INSERT OR IGNORE INTO guest_appearance_values(guest_id,source) VALUES(?,?)", (guest, src))
    for key, value in changes.items():
        if key not in _FIELDS:
            raise ValueError("Invalid profile field")
        db.execute(f"UPDATE guest_appearance_values SET {key}=? WHERE guest_id=? AND source=?",
                   (value, guest, src))


def _session_owner(db, credential):
    from .store import _active_session, token_hash
    return _active_session(db, token_hash(credential))["guest_id"]


def sync_identity(store, token, provider, identity):
    """Called only with an authenticated callback result. No user-supplied URLs."""
    if provider not in ("discord", "google", "apple"):
        return
    changes = {}
    name = getattr(identity, "display_name", None)
    if name:
        try:
            changes["display_name"] = _name(name[:40])
        except ValueError:
            pass
    for field in ("avatar", "banner"):
        url = getattr(identity, field + "_url", None)
        if url:
            try:
                changes[field] = provider_image(provider, url, field)
            except ValueError:
                # A temporarily unavailable image must not break sign-in or erase the last good one.
                pass
    if not changes:
        return
    try:
        with store._connection(write=True) as db:
            guest = _session_owner(db, token)
            if provider == "discord":
                linked = db.execute("SELECT 1 FROM guest_discord_identities WHERE guest_id=? AND provider_id=?",
                                    (guest, identity.provider_id)).fetchone()
            else:
                from .account_identities import _identity_hash
                subject = _identity_hash({"provider": provider}, identity.issuer, identity.subject)
                linked = db.execute("""SELECT 1 FROM guest_account_identities
                                       WHERE guest_id=? AND provider=? AND subject_hash=?""",
                                    (guest, provider, subject)).fetchone()
            if not linked:
                return
            _ensure(db, guest)
            choices = _read(db, guest)["sources"]
            _update_row(db, guest, provider, changes)
            _apply(db, guest, choices)
    except (StoreForbidden, sqlite3.OperationalError):
        # Logout, revocation, or contention may have occurred during the bounded image fetch.
        return


def guest_fields(store, guest):
    with store._connection() as db:
        values = _read(db, guest)
    return {key: values[key] for key in ("display_name", "avatar_url", "banner_url")}


def _save(store, guest, credential, body):
    updates = {}
    if "display_name" in body.model_fields_set:
        updates["display_name"] = _name(body.display_name)
    for field in ("avatar", "banner"):
        key = field + "_data"
        if key in body.model_fields_set:
            value = getattr(body, key)
            updates[field] = None if value is None else decode_upload(value, field)
    with store._connection(write=True) as db:
        if _session_owner(db, credential) != guest:
            raise StoreForbidden("The current player changed.")
        _ensure(db, guest)
        if _read(db, guest)["revision"] != body.revision:
            raise HTTPException(409, "Profile changed. Reload before saving.")
        _update_row(db, guest, "custom", updates)
        return _apply(db, guest, body.sources.model_dump())


def register_routes(app: FastAPI):
    @app.get("/api/v1/me/appearance")
    def get_appearance(response: Response, guest=Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        no_store(response)
        with runtime.store._connection() as db:
            return _read(db, guest["guest_id"])

    @app.patch("/api/v1/me/appearance", dependencies=[Depends(_csrf)])
    def patch_appearance(body: AppearanceChange, request: Request, response: Response,
                         guest=Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        no_store(response)
        try:
            return _save(runtime.store, guest["guest_id"], _bearer(request) or "", body)
        except StoreForbidden as exc:
            raise HTTPException(403, "Sign in again to update the profile.") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/v1/me/appearance/media/{source}/{field}")
    def media(source: Source, field: Media, v: int, guest=Depends(_guest), runtime: RequestRuntime = Depends(_runtime)):
        with runtime.store._connection() as db:
            row = db.execute(f"""SELECT v.{field} AS pixels FROM guest_appearance_values v
                JOIN guest_appearance p ON v.guest_id=p.guest_id
                WHERE v.guest_id=? AND v.source=? AND p.revision=?""", (guest["guest_id"], source, v)).fetchone()
            if row is None or not row["pixels"]:
                raise HTTPException(404, "Profile image unavailable.")
            response = Response(row["pixels"], media_type="image/webp", headers={"X-Content-Type-Options": "nosniff"})
        no_store(response)
        return response

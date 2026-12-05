"""Generate the Rust admission queries and exercise the pinned browser identity contract."""

import ast
from contextlib import closing
from datetime import timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from textwrap import dedent

from verify_record_save import source_at


def queries(source):
    tree = ast.parse(source)
    session = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_active_session")
    store = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "ServerStore")
    access = next(node for node in store.body if isinstance(node, ast.FunctionDef) and node.name == "game_access")

    def selects(owner):
        calls = sorted(
            (node for node in ast.walk(owner) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute) and node.func.attr == "execute"),
            key=lambda call: call.lineno,
        )
        return [dedent(ast.literal_eval(call.args[0])).strip() for call in calls]

    primary, extra = selects(session)
    seat, = selects(access)
    sql = {"PRIMARY_SESSION": primary, "EXTRA_SESSION": extra, "GAME_SEAT": seat}
    return "// Generated from server/store.py's session and game-access queries.\n" + "".join(
        f"pub(super) const {name}: &str = r#\"\n{query}\n\"#;\n"
        for name, query in sql.items()
    )


def check_queries(repo, revision, *, write):
    owners = {}
    for name in ("server/store.py", "server/request_auth.py", "server/app.py", "quorune/persistence.py"):
        source = source_at(repo, revision, name)
        if (repo / name).read_bytes().replace(b"\r\n", b"\n") != source.replace(b"\r\n", b"\n"):
            raise ValueError(f"Browser auth reference changed in {name}")
        owners[name] = source
    destination = repo / "rust/game-api/src/browser_auth_queries.rs"
    generated = queries(owners["server/store.py"])
    if write:
        destination.write_text(generated, encoding="utf-8", newline="\n")
    if destination.read_text(encoding="utf-8") != generated:
        raise ValueError("Rust browser admission queries differ from the pinned store")
    return {name: sha256(source).hexdigest() for name, source in owners.items()}


def build_fixture(repo, output):
    namespace = "4888"
    os.environ["MTG_COOKIE_NAMESPACE"] = namespace
    sys.path.insert(0, str(repo))
    from fastapi import HTTPException
    from starlette.requests import Request
    from server.request_auth import COOKIE_NAME, CSRF_COOKIE_NAME, _bearer, _csrf
    from server.store import ServerStore, StoreForbidden, token_hash, utc_now

    from tempfile import TemporaryDirectory

    with TemporaryDirectory(prefix="command-auth-", dir=output) as temporary:
        store = ServerStore(Path(temporary) / "server.sqlite3")
        game = "test-priority-1"
        guests, tokens = {}, {}
        for name in ("A", "B", "D", "spectator", "expired", "revoked"):
            guest, token = store.create_guest(name, ttl=timedelta(days=-1 if name == "expired" else 1))
            guests[name], tokens[name] = guest["guest_id"], token
        room, invite = store.create_room(guests["A"], seed=19, player_count=4)
        store.join_room(guests["B"], invite_code=invite, seat="B")
        store.join_room(guests["D"], invite_code=invite, seat="D")
        store.join_spectator(guests["spectator"], invite_code=invite)
        now = utc_now()
        oauth = "synthetic-oauth-command-fixture"
        with store._connection(write=True) as connection:
            connection.execute(
                "INSERT INTO games(game_id, room_id, status, record_path, state_revision, created_at, updated_at)"
                " VALUES (?, ?, 'active', 'test-only', 0, ?, ?)", (game, room["room_id"], now, now),
            )
            connection.execute("UPDATE guest_sessions SET revoked_at=? WHERE guest_id=?", (now, guests["revoked"]))
            connection.execute("INSERT INTO guest_discord_identities VALUES ('fixture-discord-id', ?)", (guests["B"],))
            connection.execute(
                "INSERT INTO guest_extra_sessions VALUES (?, ?, (SELECT expires_at FROM guest_sessions WHERE guest_id=?))",
                (token_hash(oauth), guests["B"], guests["B"]),
            )

        def authenticate(headers):
            request = Request({"type": "http", "headers": [(key.lower().encode(), val.encode()) for key, val in headers]})
            try:
                _csrf(request, request.headers.get("x-csrf-token"))
                try:
                    guest = store.authenticate(_bearer(request) or "")
                except StoreForbidden as error:
                    return 401, str(error)
                try:
                    _, seat = store.game_access(game, guest["guest_id"])
                except StoreForbidden as error:
                    return 403, str(error)
            except HTTPException as error:
                return error.status_code, error.detail
            return 200, f"pilot:{seat}"

        def bearer(token):
            return [("Authorization", f"Bearer {token}")]

        csrf = [("X-CSRF-Token", "synthetic-csrf-command-fixture")]
        cookie = f"{CSRF_COOKIE_NAME}=synthetic-csrf-command-fixture"
        tab = "0123456789abcdef" * 2
        legacy = f"{COOKIE_NAME}={tokens['A']}"
        selector = [("X-Commander-Tab", tab.upper())]
        tab_cookie = f'{COOKIE_NAME}_tab_{tab}="{tokens["A"]}"'
        passes = {
            "A": [*selector, *csrf, ("Cookie", f"{cookie}; {COOKIE_NAME}={tokens['spectator']}; {tab_cookie}")],
            "B": bearer(oauth),
            "D": bearer(tokens["D"]),
            "legacy": [*csrf, ("Cookie", f"{cookie}; {legacy}")],
        }
        for mode, seat in (("A", "A"), ("B", "B"), ("D", "D"), ("legacy", "A")):
            assert authenticate(passes[mode]) == (200, f"pilot:{seat}")
        negative = [
            [("Cookie", f"{cookie}; {legacy}")],
            [("X-CSRF-Token", "wrong"), ("Cookie", f"{cookie}; {legacy}")],
            [*csrf, ("Cookie", cookie)],
            [*selector, *csrf, ("Cookie", f"{cookie}; {legacy}")],
            [*bearer("invalid"), *csrf, ("Cookie", f"{cookie}; {legacy}")],
            bearer(tokens["spectator"]),
            bearer(tokens["B"]),
            bearer(tokens["expired"]),
            bearer(tokens["revoked"]),
        ]
        expected = [(headers, *authenticate(headers)) for headers in negative]
        assert all(status in {401, 403} for _, status, _ in expected)
        database = output / "synthetic-command-auth.sqlite3"
        import sqlite3
        with closing(sqlite3.connect(database)) as target, closing(sqlite3.connect(store.path)) as source:
            source.backup(target)
        fixture = output / "synthetic-command-auth.json"
        fixture.write_text(json.dumps(dict(database=database.name, namespace=int(namespace), passed=passes,
                                           rejected=expected, seat_move_guest=guests["A"]), indent=2) + "\n",
                           encoding="utf-8")
    return fixture

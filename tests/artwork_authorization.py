"""Shared server-generation grant for explicitly entitled test accounts."""

from uuid import uuid4


def grant_artwork(store, owner: str) -> None:
    role = uuid4().hex
    with store._connection(write=True) as db:
        db.execute("INSERT INTO access_roles VALUES (?, ?, ?)", (
            role, "Artwork fixture " + role, '["deck.codex_artwork"]',
        ))
        db.execute("INSERT INTO access_grants (guest_id, role_id) VALUES (?, ?)", (owner, role))

"""Owner-scoped matching of active deck imports, independent of the library page size."""

import json
from collections import Counter

from quorune.deck import DeckDefinition, extract_moxfield_id, is_moxfield_source
from quorune.deck_imports import public_deck_source


def source_identity(source: str | None) -> tuple[str, str] | None:
    if not source or source in {"browser-editor", "browser-upload"}:
        return None
    try:
        if is_moxfield_source(source):
            return "moxfield", extract_moxfield_id(source)
        return public_deck_source(source)
    except ValueError:
        return None


def _list_key(entries):
    counts = Counter()
    for row in entries:
        counts[row["name"].casefold(), row.get("board", "mainboard"), row.get("token_oracle_id")] += row["quantity"]
    return counts


def matching_imports(store, owner: str, *, source: str | None = None, deck: DeckDefinition | None = None) -> list[dict]:
    identity = source_identity(source)
    if not identity and (source or not deck or not deck.entries):
        return []
    entries = None if identity else _list_key(entry.to_dict() for entry in deck.entries)
    matches = []
    with store._connection() as db:
        # Include direct room imports. Ignore archived revisions, snapshots of saved
        # or followed lists, and previous room imports already revised in the editor.
        rows = db.execute("""
            SELECT d.deck_id, d.name, json_extract(d.definition_json, '$.source') AS source,
                   json_extract(d.preflight_json, '$.library_draft.revision') AS revision,
                   CASE WHEN ? THEN json_extract(d.definition_json, '$.entries') END AS entries
            FROM decks d
            WHERE d.owner_guest_id = ? AND d.library_removed_at IS NULL
              AND json_extract(d.preflight_json, '$.primer_followed_deck_id') IS NULL
              AND json_extract(d.preflight_json, '$.primer_source_deck_id') IS NULL
              AND d.deck_id NOT IN (
                SELECT json_extract(s.preflight_json, '$.library_draft.previous_id')
                FROM decks s WHERE s.owner_guest_id = ?
                  AND json_extract(s.preflight_json, '$.library_draft.previous_id') IS NOT NULL
              )
            ORDER BY d.created_at DESC, d.deck_id DESC
        """, (identity is None, owner, owner))
        for row in rows:
            if identity:
                if source_identity(row["source"]) != identity:
                    continue
            elif _list_key(json.loads(row["entries"])) != entries:
                continue
            matches.append({"id": row["deck_id"], "name": row["name"], "revision": row["revision"],
                            "provider": identity[0] if identity else None})
    return matches

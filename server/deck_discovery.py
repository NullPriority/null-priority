"""Queries and allowlisted deck data for the library and public deck browser."""

import json
import sqlite3
from typing import Any, Literal, TypedDict

from quorune import DeckDefinition
from quorune.card_printing import CardPrinting
from quorune.commander_pairing_model import pairing_fields
from quorune.deck import DeckEntry

from .review_brackets import saved_game_changers


PUBLIC_DECK_PAGE_SIZE = 24
PUBLIC_DECK_MAX_PAGE = 10_000
PORTABLE_DECK_MAX_BYTES = 2_000_000
PUBLICATION_NOTE_LIMIT = 500
DeckPublicationKind = Literal["curated", "challenge"]


class DeckPublicationEdit(TypedDict):
    kind: DeckPublicationKind | None
    note: str

_ACTIVE_PUBLIC_DRAFT = """
    library_public = 1 AND library_removed_at IS NULL
    AND json_type(preflight_json, '$.library_draft') = 'object'
"""
_PUBLIC_PRINTING_FIELDS = ("scryfall_id", "set_code", "collector_number", "language", "finish")


def library_publication(preflight: dict[str, Any]) -> DeckPublicationEdit | None:
    publication = preflight.get("library_publication")
    if not isinstance(publication, dict) or publication.get("kind") not in ("curated", "challenge"):
        return None
    note = publication.get("note", "")
    return {"kind": publication["kind"], "note": note[:PUBLICATION_NOTE_LIMIT] if isinstance(note, str) else ""}


def library_deck_summary(row: sqlite3.Row, *, owner_list: bool = False) -> dict[str, Any]:
    preflight = json.loads(row["preflight_json"])
    definition = json.loads(row["definition_json"])
    changes = saved_game_changers(definition.get("entries", [])) if owner_list else []
    draft = preflight.get("library_draft")
    publication = library_publication(preflight) if draft is not None else None
    precon_source = (definition.get("metadata") or {}).get("precon_source")
    return {
        "id": row["deck_id"], "name": row["name"],
        "commanders": definition.get("commanders", []),
        **({"format": value} if isinstance(value := (definition.get("metadata") or {}).get("format"), str) else {}),
        "public": bool(row["library_public"]),
        **({"game_changers": changes} if changes else {}),
        **({"bracket": preflight["library_bracket"]} if "library_bracket" in preflight else {}),
        **({"draft": draft} if draft is not None else {}),
        **({"publication": publication} if publication is not None else {}),
        **({"precon_source": precon_source} if isinstance(precon_source, dict) else {}),
    }


def library_draft_metadata(
    previous: sqlite3.Row | None, publication: DeckPublicationEdit | None,
) -> tuple[dict[str, Any] | None, DeckPublicationEdit | None]:
    preflight = json.loads(previous["preflight_json"]) if previous is not None else {}
    prior_draft = preflight.get("library_draft")
    listing = library_publication(preflight) if prior_draft is not None else None
    if publication is not None:
        listing = publication if publication["kind"] is not None else None
    return prior_draft, listing


def update_library_publication(
    connection: sqlite3.Connection, row: sqlite3.Row, visible: bool, listing: DeckPublicationEdit | None,
    bracket: int | None,
) -> dict[str, Any]:
    summary = library_deck_summary(row)
    preflight = json.loads(row["preflight_json"])
    if summary.get("publication") != listing:
        if listing is None:
            preflight.pop("library_publication", None)
        else:
            preflight["library_publication"] = listing
    if bracket != summary.get("bracket"):
        if bracket is None:
            preflight.pop("library_bracket", None)
            summary.pop("bracket", None)
        else:
            preflight["library_bracket"] = bracket
            summary["bracket"] = bracket
    preflight_json = json.dumps(preflight)
    if visible != summary["public"] or preflight_json != row["preflight_json"]:
        connection.execute("UPDATE decks SET library_public=?, preflight_json=? WHERE deck_id=?",
                           (visible, preflight_json, row["deck_id"]))
    summary["public"] = visible
    if listing is None:
        summary.pop("publication", None)
    else:
        summary["publication"] = listing
    return summary


# Follow the indexed successor links once. Public search reads only likes.
# Private summaries use the owner index and never aggregate other players' views.
_REVISION_CHAIN = """
    WITH RECURSIVE lineages(deck_id, owner, revision, root, likes) AS (
        {roots}
        UNION ALL
        SELECT child.deck_id, parent.owner, parent.revision + 1, parent.root, parent.likes
        FROM lineages parent JOIN decks child
          ON child.owner_guest_id = parent.owner
         AND json_extract(child.preflight_json, '$.library_draft.previous_id') = parent.deck_id
         AND json_extract(child.preflight_json, '$.library_draft.revision') = parent.revision + 1
    )
"""
_LIKED_LINEAGES = _REVISION_CHAIN.format(roots="""
    SELECT d.deck_id, d.owner_guest_id, 1, d.deck_id, COUNT(*)
    FROM public_deck_likes l JOIN guest_sessions g USING (guest_id)
    JOIN decks d ON d.deck_id = l.lineage_id
    WHERE g.revoked_at IS NULL AND g.is_system_account = 0
    GROUP BY d.deck_id
""")


def owner_deck_counts(connection: sqlite3.Connection, guest_id: str) -> dict[str, dict[str, int]]:
    roots = """
        SELECT d.deck_id, d.owner_guest_id, 1, d.deck_id, 0
        FROM decks d WHERE d.owner_guest_id = ?
          AND json_extract(d.preflight_json, '$.library_draft.revision') = 1
    """
    return {row["deck_id"]: {"like_count": row["likes"], "viewer_count": row["views"], "follower_count": row["follows"]}
            for row in connection.execute(_REVISION_CHAIN.format(roots=roots) + """
                SELECT l.deck_id,
                  (SELECT COUNT(*) FROM public_deck_likes JOIN guest_sessions g USING (guest_id)
                   WHERE lineage_id=l.root AND g.revoked_at IS NULL AND g.is_system_account=0) AS likes,
                  (SELECT COUNT(*) FROM public_deck_follows JOIN guest_sessions g USING (guest_id)
                   WHERE lineage_id=l.root AND g.revoked_at IS NULL AND g.is_system_account=0) AS follows,
                  (SELECT COUNT(*) FROM public_deck_views JOIN guest_sessions g USING (guest_id)
                   WHERE lineage_id=l.root AND g.revoked_at IS NULL AND g.is_system_account=0) AS views
                FROM lineages l JOIN decks d ON d.deck_id=l.deck_id WHERE d.library_removed_at IS NULL
            """, (guest_id,)) if row["likes"] or row["views"] or row["follows"]}


# A single-owner list can build this exclusion set once, even with many
# duplicate room imports. Cross-owner reports still correlate it by owner.
_LIBRARY_MEMBERSHIP_SQL = """
d.library_removed_at IS NULL
AND (
    json_type(d.preflight_json, '$.library_draft') = 'object'
    OR (
        json_extract(d.preflight_json, '$.primer_followed_deck_id') IS NULL
        AND d.definition_json NOT IN (
            SELECT original.definition_json FROM decks successor JOIN decks original
              ON original.deck_id = json_extract(successor.preflight_json, '$.library_draft.previous_id')
            WHERE successor.owner_guest_id = {owner}
              AND original.owner_guest_id = successor.owner_guest_id
        )
        AND NOT EXISTS (
            SELECT 1 FROM decks source
            WHERE source.deck_id = json_extract(d.preflight_json, '$.primer_source_deck_id')
              AND source.owner_guest_id = d.owner_guest_id
        )
    )
)
"""
LIBRARY_MEMBERSHIP_SQL = _LIBRARY_MEMBERSHIP_SQL.format(owner="d.owner_guest_id")
_OWNER_MEMBERSHIP_SQL = _LIBRARY_MEMBERSHIP_SQL.format(owner=":owner")


def list_library_decks(connection: sqlite3.Connection, guest_id: str) -> list[dict[str, Any]]:
    # A submitted revision belongs to its existing library deck or follow.
    # Keep unlinked table imports available as library fallback entries.
    rows = connection.execute(
        f"""
        WITH library AS (
            SELECT deck_id,
                   MAX(created_at) OVER (PARTITION BY definition_json) AS latest,
                   ROW_NUMBER() OVER (
                       PARTITION BY definition_json
                       ORDER BY (json_type(preflight_json, '$.library_draft') = 'object') DESC,
                                created_at DESC, deck_id DESC
                   ) AS position
            FROM decks d WHERE d.owner_guest_id = :owner AND {_OWNER_MEMBERSHIP_SQL}
        )
        SELECT deck_id, name, definition_json, preflight_json, library_public
        FROM library JOIN decks USING (deck_id)
        WHERE position = 1 ORDER BY latest DESC, deck_id DESC
        """,
        {"owner": guest_id},
    )
    counts = owner_deck_counts(connection, guest_id)
    return [{**library_deck_summary(row, owner_list=True), **counts.get(row["deck_id"], {})} for row in rows]


def list_public_decks(
    connection: sqlite3.Connection, query: str, page: int, *,
    bracket: int | None = None, creator: str = "", facets: bool = False,
    commander: str = "", alphabetical: bool = False, most_liked: bool = False,
) -> dict[str, Any]:
    connection.create_function("unicode_casefold", 1, str.casefold, deterministic=True)
    query = query.strip().casefold()
    rows = connection.execute(
        f"""
        {_LIKED_LINEAGES}
        SELECT decks.deck_id, name, COALESCE(r.likes, 0) AS like_count,
               json_extract(definition_json, '$.commanders') AS commanders,
               json_extract(definition_json, '$.metadata.format') AS format,
               json_extract(preflight_json, '$.library_publication.kind') AS publication_kind,
               json_extract(preflight_json, '$.library_bracket') AS bracket,
               g.display_name AS creator
        FROM decks JOIN guest_sessions g ON g.guest_id = decks.owner_guest_id
        LEFT JOIN lineages r ON r.deck_id = decks.deck_id
        WHERE {_ACTIVE_PUBLIC_DRAFT} AND g.is_system_account = 0 AND g.revoked_at IS NULL
        AND (? IS NULL OR json_extract(preflight_json, '$.library_bracket') = ?)
        AND (? = '' OR g.display_name = ?)
        AND (? = '' OR EXISTS (
            SELECT 1 FROM json_each(definition_json, '$.commanders') lead
            WHERE unicode_casefold(lead.value) = ?
        ))
        AND (
            ? = '' OR instr(unicode_casefold(name), ?) > 0 OR EXISTS (
                SELECT 1 FROM json_each(definition_json, '$.commanders') AS commander
                WHERE instr(unicode_casefold(commander.value), ?) > 0
            )
        )
        ORDER BY CASE WHEN ? THEN COALESCE(r.likes, 0) END DESC,
                 CASE WHEN ? THEN unicode_casefold(name) END, decks.created_at DESC, decks.deck_id DESC LIMIT ? OFFSET ?
        """,
        (bracket, bracket, creator, creator, commander, commander.strip().casefold(), query, query, query, most_liked, alphabetical,
         PUBLIC_DECK_PAGE_SIZE + 1, (page - 1) * PUBLIC_DECK_PAGE_SIZE),
    ).fetchall()
    result = {
        "decks": [
            {
                "id": row["deck_id"], "name": row["name"], "commanders": json.loads(row["commanders"])[:4],
                "creator": row["creator"], "bracket": row["bracket"],
                **({"like_count": row["like_count"]} if row["like_count"] or most_liked else {}),
                **({"format": row["format"]} if isinstance(row["format"], str) else {}),
                **({"publication_kind": row["publication_kind"]}
                   if row["publication_kind"] in ("curated", "challenge") else {}),
            }
            for row in rows[:PUBLIC_DECK_PAGE_SIZE]
        ],
        "has_more": page < PUBLIC_DECK_MAX_PAGE and len(rows) > PUBLIC_DECK_PAGE_SIZE,
    }
    if facets:
        directory = connection.execute(f"""
            SELECT DISTINCT g.display_name AS creator, json_extract(preflight_json, '$.library_bracket') AS bracket,
                            json_extract(definition_json, '$.commanders') AS commanders
            FROM decks JOIN guest_sessions g ON g.guest_id = decks.owner_guest_id WHERE {_ACTIVE_PUBLIC_DRAFT} AND g.is_system_account = 0 AND g.revoked_at IS NULL
        """)
        creators, brackets, commanders = set(), set(), set()
        for row in directory:
            creators.add(row["creator"])
            commanders.update(json.loads(row["commanders"] or "[]"))
            if row["bracket"] is not None:
                brackets.add(row["bracket"])
        result["filters"] = {"creators": sorted(creators, key=str.casefold), "brackets": sorted(brackets),
                             "commanders": sorted(commanders, key=str.casefold)}
    return result


def add_commander_art(decks: list[dict[str, Any]], card_db) -> None:
    """Attach public catalog references once per commander in this response."""
    by_name: dict[str, str | None] = {}
    for deck in decks:
        art = []
        for name in deck["commanders"][:2]:
            if name not in by_name:
                try:
                    by_name[name] = card_db.lookup(name, fuzzy=False).oracle_id[:8]
                except KeyError:
                    by_name[name] = None
            if cid := by_name[name]:
                art.append({"name": name, "cid": cid})
        if art:
            deck["commander_art"] = art


def public_deck_row(connection: sqlite3.Connection, deck_id: str) -> sqlite3.Row | None:
    return connection.execute(
        f"""SELECT deck_id, owner_guest_id, definition_json, preflight_json, created_at
            FROM decks WHERE deck_id = ? AND {_ACTIVE_PUBLIC_DRAFT}
            AND EXISTS (SELECT 1 FROM guest_sessions g WHERE g.guest_id = decks.owner_guest_id
                        AND g.is_system_account = 0 AND g.revoked_at IS NULL)""",
        (deck_id,),
    ).fetchone()


def _public_printing(printing: CardPrinting | None) -> dict[str, Any]:
    details = printing.to_dict() if printing else {}
    return {field: details[field] for field in _PUBLIC_PRINTING_FIELDS if field in details}


def public_deck_definition(row: sqlite3.Row) -> DeckDefinition:
    original = DeckDefinition.from_dict(json.loads(row["definition_json"]))
    entries = [
        DeckEntry(entry.name, entry.quantity, entry.board,
                  printing=CardPrinting.from_dict(_public_printing(entry.printing)),
                  token_oracle_id=entry.token_oracle_id)
        for entry in original.entries
    ]
    format_name = original.metadata.get("format")
    return DeckDefinition(original.name, entries, list(original.commanders),
                          commander_pairing=original.commander_pairing,
                          metadata={"format": format_name} if isinstance(format_name, str) else {})


def public_deck_details(row: sqlite3.Row) -> dict[str, Any]:
    deck = public_deck_definition(row)
    publication = library_publication(json.loads(row["preflight_json"]))
    return {
        "id": row["deck_id"],
        "name": deck.name,
        "commanders": deck.commanders,
        **pairing_fields(deck.commander_pairing),
        **deck.metadata,
        "saved_at": row["created_at"],
        **({"publication": publication} if publication is not None else {}),
        "entries": [
            {
                "name": entry.name, "quantity": entry.quantity, "board": entry.board,
                **({"printing": _public_printing(entry.printing)} if entry.printing else {}),
                **({"token_oracle_id": entry.token_oracle_id} if entry.token_oracle_id else {}),
            }
            for entry in deck.entries
        ],
    }


def export_public_deck(connection: sqlite3.Connection, deck_id: str) -> bytes | None:
    row = public_deck_row(connection, deck_id)
    if row is None:
        return None
    deck = public_deck_definition(row)
    payload = {
        "format": "quorune-deck",
        "version": 1,
        "revision": {"id": row["deck_id"], "saved_at": row["created_at"]},
        "deck": {
            "name": deck.name,
            "commanders": deck.commanders,
            "entries": [entry.to_dict() for entry in deck.entries],
            **pairing_fields(deck.commander_pairing),
            **({"metadata": deck.metadata} if deck.metadata else {}),
        },
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "backslashreplace") + b"\n"

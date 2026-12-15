"""Public Commander name suggestions independent of game state and private libraries."""

from typing import Literal

from fastapi import Depends
from pydantic import Field

from quorune.carddb import CardDatabase
from quorune.util import normalize_card_name

from .request_auth import StrictModel, _guest, _runtime


class CardNameQuery(StrictModel):
    query: str = Field(min_length=2, max_length=200)
    scope: Literal["any", "land", "nonland"] = "any"


def suggest_card_names(
    body: CardNameQuery, _guest_session=Depends(_guest), runtime=Depends(_runtime),
):
    return {"names": commander_name_suggestions(runtime.card_db, body.query, scope=body.scope)}


def commander_name_suggestions(database: CardDatabase, query: str, *, scope: str) -> list[str]:
    """Search public printed names, applying Commander and face filters before the limit."""
    name = normalize_card_name(query)
    if len(name) < 2:
        return []
    rows = database.connection.execute(
        """
        WITH candidates AS (
            SELECT a.alias, a.normalized_alias,
                   CASE WHEN json_array_length(c.faces_json) = 0 THEN c.type_line
                        ELSE json_extract(f.value, '$.type_line') END AS types
            FROM aliases a JOIN cards c ON c.oracle_id = a.oracle_id
            LEFT JOIN json_each(c.faces_json) f ON json_extract(f.value, '$.name') = a.alias
            WHERE instr(a.normalized_alias, :name) > 0
              AND json_extract(c.legalities_json, '$.commander') = 'legal'
              AND c.layout NOT IN ('token', 'double_faced_token', 'emblem', 'art_series')
              AND (f.value IS NOT NULL OR (json_array_length(c.faces_json) = 0 AND a.alias = c.name))
        )
        SELECT DISTINCT alias, normalized_alias FROM candidates
        WHERE :scope = 'any' OR
              (instr(' ' || types || ' ', ' Land ') > 0) = (:scope = 'land')
        ORDER BY CASE WHEN normalized_alias = :name THEN 0
                      WHEN instr(normalized_alias, :name) = 1 THEN 1 ELSE 2 END,
                 normalized_alias, alias
        LIMIT 16
        """,
        {"name": name, "scope": scope},
    )
    return [row["alias"] for row in rows]

"""Index the public Commander Spellbook export against a pinned card census."""

import argparse
import gzip
import json
from pathlib import Path
import re
import sqlite3

if __package__:
    from scripts.tooling_io import sha256_file as digest
else:
    from pathlib import Path as _ToolingPath
    import sys as _tooling_sys
    _tooling_dir = str(_ToolingPath(__file__).resolve().parent)
    if _tooling_dir not in _tooling_sys.path:
        _tooling_sys.path.insert(0, _tooling_dir)
    from tooling_io import sha256_file as digest


# Outcome labels are editorial and nonexclusive. They support triage only.
OUTCOMES = {
    "mana": r"\bmana\b|\btreasures?\b",
    "tokens_and_copies": r"\btokens?\b|\bcopies\b|\bcopy\b",
    "damage_and_life": r"\bdamage\b|\blifeloss\b|\blifegain\b|\blife\b|\bdrain\b",
    "zone_events_and_recursion": r"\betb\b|\bltb\b|\bblink\b|\bdeath\b|\bsacrific\w*\b|\brecurs\w*\b|\bexil\w*\b|\bcast\w*\b",
    "library_and_hand": r"\bdraw\w*\b|\bmill\w*\b|\bscry\b|\bsurveil\b|\bdiscard\w*\b|\btutor\w*\b",
    "counters_and_characteristics": r"\bcounters?\b|\blarge\b|\bpower\b|\btoughness\b",
    "turns_and_combat": r"\bturns\b|\bcombat\b|\bphases\b",
    "tap_and_untap": r"\b(?:un)?tap\w*\b",
    "wins_and_locks": r"\bwins?\b|\block\b|\blose\w*\b",
    "spell_and_ability_triggers": r"\bstorm\b|\bmagecraft\b|\btriggers?\b",
}
PATTERNS = {name: re.compile(pattern, re.IGNORECASE) for name, pattern in OUTCOMES.items()}
REPEAT = re.compile(r"\b(?:(?:near-|pseudo-)?infinite(?:ly)?|arbitrarily many)\b", re.IGNORECASE)

SCHEMA = """
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE variant (
    id TEXT PRIMARY KEY, source_status TEXT NOT NULL, commander_legal INTEGER NOT NULL,
    popularity INTEGER NOT NULL, card_status TEXT NOT NULL, repeat_label INTEGER NOT NULL,
    source_url TEXT NOT NULL
);
CREATE TABLE card (
    id INTEGER PRIMARY KEY, oracle_id TEXT, name TEXT NOT NULL, program_status TEXT NOT NULL
);
CREATE TABLE variant_card (
    variant TEXT NOT NULL REFERENCES variant, card INTEGER NOT NULL REFERENCES card,
    quantity INTEGER NOT NULL, starting_zones TEXT NOT NULL, must_be_commander INTEGER NOT NULL,
    PRIMARY KEY (variant, card)
);
CREATE TABLE card_blocker (card INTEGER NOT NULL REFERENCES card, piece TEXT NOT NULL, PRIMARY KEY (card, piece));
CREATE TABLE variant_template (
    variant TEXT NOT NULL REFERENCES variant, template INTEGER NOT NULL,
    name TEXT NOT NULL, quantity INTEGER NOT NULL, PRIMARY KEY (variant, template)
);
CREATE TABLE variant_outcome (
    variant TEXT NOT NULL REFERENCES variant, feature INTEGER NOT NULL,
    label TEXT NOT NULL, quantity INTEGER NOT NULL, PRIMARY KEY (variant, feature)
);
CREATE TABLE variant_family (
    variant TEXT NOT NULL REFERENCES variant, family TEXT NOT NULL, PRIMARY KEY (variant, family)
);
CREATE TABLE variant_origin (
    variant TEXT NOT NULL REFERENCES variant, origin INTEGER NOT NULL,
    relationship TEXT NOT NULL, PRIMARY KEY (variant, origin, relationship)
);
CREATE TABLE alias (id TEXT PRIMARY KEY, variant TEXT REFERENCES variant);
"""


def read_export(path):
    with gzip.open(path, "rt", encoding="utf-8") as source:
        return json.load(source)


def import_variants(db, export, census):
    programs = {card["oracle_id"]: card for card in census["cards"]}
    seen_cards = set()
    for entry in export["variants"]:
        key = entry["id"]
        cards = []
        for use in entry["uses"]:
            card = use["card"]
            program = programs.get(card["oracleId"], {})
            status = program.get("card_program_status", "absent_from_census")
            card_id = card["id"]
            if card_id not in seen_cards:
                db.execute("INSERT INTO card VALUES (?,?,?,?)", (card_id, card["oracleId"], card["name"], status))
                db.executemany("INSERT INTO card_blocker VALUES (?,?)", (
                    (card_id, piece) for piece in program.get("minimum_blocker_piece_ids", ())
                ))
                seen_cards.add(card_id)
            cards.append((card_id, status, use))
        statuses = {status for _, status, _ in cards}
        if "absent_from_census" in statuses:
            card_status = "missing_census_card"
        elif statuses - {"trusted"}:
            card_status = "card_program_gap"
        elif entry["requires"]:
            card_status = "requires_card_templates"
        elif cards:
            card_status = "all_listed_cards_trusted"
        else:
            card_status = "no_listed_cards"

        outcomes = [result["feature"]["name"] for result in entry["produces"]]
        families = {
            name for name, pattern in PATTERNS.items() if any(pattern.search(outcome) for outcome in outcomes)
        } or {"other"}
        db.execute("INSERT INTO variant VALUES (?,?,?,?,?,?,?)", (
            key, entry["status"], entry["legalities"]["commander"], entry["popularity"] or 0,
            card_status, any(REPEAT.search(outcome) for outcome in outcomes),
            f"https://commanderspellbook.com/combo/{key}/",
        ))
        db.executemany("INSERT INTO variant_card VALUES (?,?,?,?,?)", (
            (key, card_id, use["quantity"], ",".join(use["zoneLocations"]), use["mustBeCommander"])
            for card_id, _, use in cards
        ))
        db.executemany("INSERT INTO variant_template VALUES (?,?,?,?)", (
            (key, row["template"]["id"], row["template"]["name"], row["quantity"]) for row in entry["requires"]
        ))
        db.executemany("INSERT INTO variant_outcome VALUES (?,?,?,?)", (
            (key, row["feature"]["id"], row["feature"]["name"], row["quantity"]) for row in entry["produces"]
        ))
        db.executemany("INSERT INTO variant_family VALUES (?,?)", ((key, name) for name in sorted(families)))
        db.executemany("INSERT INTO variant_origin VALUES (?,?,?)", (
            (key, row["id"], field) for field in ("of", "includes") for row in entry[field]
        ))
    db.executemany("INSERT INTO alias VALUES (?,?)", (
        (row["id"], row["variant"]) for row in export["aliases"]
    ))


def benchmark_candidates(db):
    """Shortlist covered two- and three-card examples from distinct editorial combos."""
    return [dict(row) for row in db.execute("""
        WITH concrete AS (
            SELECT v.id, v.popularity, v.source_url, COUNT(*) AS card_count,
                   COALESCE(
                       (SELECT CAST(MIN(origin) AS TEXT) FROM variant_origin
                        WHERE variant = v.id AND relationship = 'of'),
                       v.id
                   ) AS combo
            FROM variant v JOIN variant_card vc ON vc.variant = v.id
            WHERE v.commander_legal AND v.repeat_label
              AND v.card_status = 'all_listed_cards_trusted'
            GROUP BY v.id HAVING COUNT(*) BETWEEN 2 AND 3
        ), ranked AS (
            SELECT vf.family, c.*,
                   ROW_NUMBER() OVER (
                       PARTITION BY vf.family, c.combo
                       ORDER BY c.card_count, c.popularity DESC, c.id
                   ) AS within_combo
            FROM concrete c JOIN variant_family vf ON vf.variant = c.id
        ), shortlist AS (
            SELECT *, ROW_NUMBER() OVER (
                PARTITION BY family ORDER BY card_count, popularity DESC, id
            ) AS family_rank
            FROM ranked WHERE within_combo = 1
        )
        SELECT family, id, source_url, popularity, card_count,
               (SELECT GROUP_CONCAT(name, ' + ') FROM (
                   SELECT card.name FROM variant_card vc JOIN card ON card.id = vc.card
                   WHERE vc.variant = shortlist.id ORDER BY card.name
               )) AS cards
        FROM shortlist WHERE family_rank <= 5 ORDER BY family, family_rank
    """)]


def summary(db):
    return {
        "metadata": dict(db.execute("SELECT key, value FROM metadata")),
        "variants": db.execute("SELECT COUNT(*) FROM variant").fetchone()[0],
        "aliases": db.execute("SELECT COUNT(*) FROM alias").fetchone()[0],
        "cards": db.execute("SELECT COUNT(*) FROM card").fetchone()[0],
        "commander_legal_by_card_status": dict(db.execute(
            "SELECT card_status, COUNT(*) FROM variant WHERE commander_legal GROUP BY card_status"
        )),
        "commander_legal_families": [dict(row) for row in db.execute("""
            SELECT family, COUNT(*) AS variants, SUM(repeat_label) AS repeat_labeled,
                   SUM(card_status = 'all_listed_cards_trusted') AS all_listed_cards_trusted
            FROM variant_family JOIN variant ON variant_family.variant = variant.id
            WHERE commander_legal GROUP BY family ORDER BY variants DESC, family
        """)],
        "benchmark_candidates": benchmark_candidates(db),
        "priority_card_gaps": [dict(row) for row in db.execute("""
            WITH gaps AS (
                SELECT vc.variant, MIN(c.id) AS card, COUNT(*) AS gap_count
                FROM variant_card vc JOIN card c ON c.id = vc.card
                JOIN variant v ON v.id = vc.variant
                WHERE v.commander_legal AND c.program_status != 'trusted'
                GROUP BY vc.variant
            )
            SELECT c.name, c.oracle_id, c.program_status, COUNT(*) AS otherwise_trusted_variants,
                   SUM(v.popularity) AS summed_popularity
            FROM gaps g JOIN variant v ON v.id = g.variant JOIN card c ON c.id = g.card
            WHERE g.gap_count = 1
              AND NOT EXISTS (SELECT 1 FROM variant_template WHERE variant = v.id)
            GROUP BY c.id
            ORDER BY summed_popularity DESC, otherwise_trusted_variants DESC, c.name LIMIT 20
        """)],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="Commander Spellbook variants.json.gz")
    parser.add_argument("output", type=Path, help="New SQLite file")
    parser.add_argument("--card-index", type=Path, default=Path("coverage/reusable-piece-card-index.json.gz"))
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    export, census = read_export(args.export), read_export(args.card_index)
    db = sqlite3.connect(args.output)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA)
        with db:
            db.executemany("INSERT INTO metadata VALUES (?,?)", {
                "source": "https://json.commanderspellbook.com/variants.json.gz",
                "source_timestamp": export["timestamp"], "source_version": export["version"],
                "source_sha256": digest(args.export), "card_index_fingerprint": census["fingerprint"],
                "card_index_profile": census["profile"],
            }.items())
            import_variants(db, export, census)
            db.execute("CREATE INDEX variant_card_by_card ON variant_card (card, variant)")
            db.execute("CREATE INDEX variant_family_by_family ON variant_family (family, variant)")
        print(json.dumps(summary(db), ensure_ascii=True, indent=2))
    except BaseException:
        db.close()
        args.output.unlink()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()

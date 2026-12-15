---
title: "Local card database"
status: "current"
authoritative_source: "managed Scryfall data service and card database schema"
verified: "2026-12-01"
audience: "local operators and data-layer contributors"
maintenance: "hand-maintained"
---

# Local card database

[Project README](../README.md) · [Local operations](../docs/operations/local-app.md#managed-card-data)

The simulator reads a local SQLite database built from Scryfall's Oracle-card
and rulings bulk files. Databases are ignored local artifacts and are not
committed to the public repository.

For deterministic tests, rebuild the compact test database from the pinned
[CI fixture manifest](../tests/fixtures/compact-ci-fixtures.json).

```powershell
.\.venv\Scripts\python.exe scripts/build_test_database.py build-ci --output data/test-ci.sqlite3
```

For the complete local corpus, start the application normally or run the managed
bulk-data refresh explicitly:

```powershell
.\.venv\Scripts\python.exe scripts\bootstrap_data.py `
  --refresh-from-scryfall `
  --output data/scryfall-current.sqlite3
```

The active runtime path is:

```text
data/scryfall-current.sqlite3
```

Managed snapshots, compressed bulk files and card images are local cache data.
They are ignored by Git and are not packaged in the wheel.

Projected Oracle prefixes use the existing card-image index for local art
lookups. Matching is case-insensitive, and ambiguous prefixes fail closed.
Catalogs created before the image table was introduced still return no local
image references.

Exact deck name lookup prefers starting-deck card layouts to tokens and
accessories, then full names to face aliases. Among equally ranked card
aliases, Oracle records recognized in any format take precedence. Banned and
restricted statuses count as format recognition. Release date and Oracle ID
break remaining ties. Commander legality is checked after resolving identity.
In-game card naming and historical token creation use their own lookup
behavior. Explicit Oracle ID and token art queries address those records
directly.

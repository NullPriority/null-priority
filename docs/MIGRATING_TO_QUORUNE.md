---
title: "Migrating to Null Priority"
status: "current"
authoritative_source: "repository metadata, pyproject.toml, launcher entry points, and durable protocol identifiers"
verified: "2026-11-28"
audience: "users, operators, contributors, and release engineers"
maintenance: "hand-maintained"
concern: "namespace-migration"
---

# Migrating to Null Priority

Null Priority is the product name previously shown as Quorune. This guide
covers the repository URL, new launcher names, and existing local data.

## Repository

GitHub redirects the previous `NullPriority/quorune` URL. In an existing
checkout with `origin` pointing to that repository, update it to the current
URL:

```powershell
git remote set-url origin https://github.com/NullPriority/null-priority.git
git fetch origin
```

Keep the checkout at its current filesystem path. For a GitHub source ZIP
installation, use the current updater from the [local operations guide](operations/local-app.md).
GitHub now returns a `null-priority-<commit>` root even when it follows the old
URL. The current updater accepts that prefix and the previous
`quorune-<commit>` prefix.

## Commands and imports

Run the normal [bootstrap](operations/local-app.md#start-and-stop) to install
the new commands. `null-priority` runs the rules and replay CLI, and
`null-priority-server` starts the local server. Existing environments can
continue using `quorune`, `simctl`, and `quorune-server`.

The Python distribution remains `quorune` and imports use the existing path:

```python
from quorune import CommanderSession, GameConfig
```

## Existing browser and runtime data

Continue using the same local or Tailnet URL to access browser data and guest
sign-in for that origin. Keep the same installed app path, data directories,
launch flags, ports, environment settings, and HTTPS configuration. The
Windows setup retains the `QuorunePlay/app` default for existing installs.

Saved Game Record v3 data still uses its recorded rules and card-data build.
Deck export files retain the version 1 `quorune-deck` format and can be opened
through the Null Priority deck editor. See the [compatibility inventory](REBRAND_STATUS.md)
for protocol and storage identifiers.

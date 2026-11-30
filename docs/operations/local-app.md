---
title: "Local application operations"
status: "current"
authoritative_source: "server launcher, settings, managed data service, and browser build"
verified: "2026-08-07"
audience: "local users and contributors"
maintenance: "hand-maintained"
concern: "local-operations"
---

# Local application operations

## Start and stop

From the repository root in PowerShell:

```powershell
.\scripts\bootstrap_windows.ps1
.\.venv\Scripts\null-priority-server.exe
```

Null Priority requires CPython 3.12.x. Bootstrap creates a local environment,
installs project and browser dependencies, and validates the runtime without
changing global `PATH`, elevating, or removing another Python. The server builds
the browser when needed, prepares card data, serves same-origin HTTP/WebSocket
and static assets, and prints the local URL.

The `quorune-server` executable remains an alias for existing launchers.
The default never opens or focuses a browser. Open the printed URL yourself or
use `--open` as an explicit opt-in. Stop with `Ctrl+C`. Do not run two servers
against the same data root; on Windows an older process can keep the active
SQLite snapshot locked.

## Useful modes

```powershell
.\.venv\Scripts\null-priority-server.exe --open
.\.venv\Scripts\null-priority-server.exe --offline
$env:MTG_CARD_DB = "data/test-ci.sqlite3"
.\.venv\Scripts\null-priority-server.exe --offline
```

`--offline` requires an existing usable database. `--no-build-browser` skips
the production client build. The legacy `--no-open` flag is a compatibility
alias for the safe default.

New games advance through empty priority windows automatically. Start with
`--full-priority-windows` when a local diagnostic needs to observe each
window. Individual players can also use the table's priority stops.

## Managed card data

Without `MTG_CARD_DB`, startup checks the Scryfall Oracle and rulings bulk
manifest, downloads the required archives to ignored storage, builds a pending
SQLite database, and activates it before the runtime becomes ready. A later
refresh never replaces the database underneath an active game. Records pin the
snapshot metadata hash; referenced old databases remain in the ignored snapshot
directory until no local record needs them.

Deck review can compare the active database with retained snapshots. For a
reviewed snapshot that the host maintains separately, store the unchanged
SQLite file under `data/card-snapshots/reviewed/<metadata-hash>.sqlite3` or under
`reviewed` in the configured `MTG_CARD_SNAPSHOT_DIR`. Use the snapshot's Game
Record metadata hash for its filename. Keep that file available for games that
use it. Managed refresh leaves this directory in place.

A network failure falls back to a usable existing database with a warning. A
first-run failure remains visible while the managed update loop waits for its
next attempt. When Windows locks an activation target, stop other server
processes and restart. If no current database exists, activation fails closed.

To retry immediately, the operator can restart the server or enable the manual
refresh API. Set `MTG_SYSTEM_REFRESH_TOKEN` in the server's secret configuration
before startup. Generate a separate random value with
`secrets.token_urlsafe(32)` and keep it out of browser configuration and logs.
With managed updates enabled, send `POST /api/v1/system/refresh` using the
operator token as an `Authorization: Bearer` credential over direct loopback or
verified HTTPS. The server returns `202` when it queues the refresh. The browser
reports readiness and progress. Scheduled checks run independently of this
credential.

The browser receives projected card fields and constrained image routes, never
the bulk export. Archives, databases, retained snapshots, images, records, and
caches are local runtime data and must not be committed.

### Verify the staged catalog before a playtest deployment

Run this check from the release checkout before stopping the live app. Pass the
SQLite database and the Scryfall **All Cards** gzip archive staged for this
deployment.

```powershell
$quoruneStagedDb = Read-Host 'Enter the staged Scryfall SQLite path'
$quoruneAllCards = Read-Host 'Enter the staged All Cards gzip path'
.\.venv\Scripts\python.exe scripts\verify_playtest_catalog.py `
  --db $quoruneStagedDb --all-cards $quoruneAllCards
```

The command fetches the live bulk manifest and reads the two staged files.
It checks the Oracle and rulings timestamps and exact source URLs in SQLite,
then checks the all-language archive's name, byte count, and gzip signature.
The JSON result records the archive's SHA-256. Pass `--all-cards-sha256` with
the digest from the trusted download receipt to verify it during the check.
A nonzero exit identifies the stale or unreadable inputs. Refresh them in
staging and rerun the check before deployment.

## Environment settings

| Setting | Purpose |
| --- | --- |
| `MTG_SERVER_DATA` | Control-plane database and Game Record root |
| `QUORUNE_ARTWORK_PROVIDER` | Alternate-art generation provider. Defaults to `off`. Select either `codex` or `openai`. |
| `QUORUNE_ARTWORK_OPENAI_API_KEY` | Server process secret used when the artwork provider is set to `openai`. |
| `QUORUNE_ARTWORK_CODEX_BINARY` | Absolute local path to the Codex executable used in `codex` mode. |
| `QUORUNE_ARTWORK_CODEX_PAIRING_CODE_FILE` | Absolute local path to a private text file containing one random browser pairing code. |
| `MTG_CARD_DB` | Use an explicit existing card database |
| `MTG_DATA_ROOT` | Managed card-data root |
| `MTG_BULK_DIR` | Managed bulk-download directory |
| `MTG_CARD_SNAPSHOT_DIR` | Record-pinned database retention directory |
| `MTG_IMAGE_CACHE` | Local image-cache directory |
| `MTG_CARD_IMAGE_DB` | Optional fallback SQLite catalog for card artwork when using compact card data |
| `MTG_WEB_DIST` | Built browser asset directory |
| `MTG_AUTO_UPDATE_CARDS` | Enable or disable managed refresh |
| `MTG_CARD_UPDATE_SECONDS` | Manifest-check interval |
| `MTG_SYSTEM_REFRESH_TOKEN` | Optional operator-only credential for manual refresh. Unset disables manual refresh. |
| `MTG_SYSTEM_ACCOUNT_OPERATOR` | Durable guest ID of one active Discord-linked account allowed to manage system accounts. Unset hides the manager controls. |
| `MTG_ALLOWED_ORIGINS` | Additional development/deployment browser origins |
| `MTG_SECURE_COOKIES` | Require secure cookies behind HTTPS |
| `MTG_COOKIE_NAMESPACE` | Public port for an additional listener on the same hostname |

The server's own HTTP origin is accepted automatically for WebSocket upgrades;
do not repeat it in `MTG_ALLOWED_ORIGINS`. Restrict additional origins exactly.

### Enable alternate artwork generation

PNG import works with the default provider setting. Generation uses the saved
theme and optional illustration description to produce a PNG candidate for
review. The server limits each prompt field to 400 characters and the review
pipeline accepts PNGs up to 5 MiB. Restart Null Priority after changing the
provider setting. Use `off` for import-only operation. Saved artwork stays selectable.

For generation using a signed-in ChatGPT account, run Null Priority under the
local operator account with access to the signed-in Codex executable. Set
`QUORUNE_ARTWORK_PROVIDER=codex` and the two Codex file settings above. Generate
the pairing code from at least 32 random bytes encoded as URL-safe Base64 and
save it outside the checkout and static asset directories. Restrict the file
to the operator account using the filesystem ACL or owner-only permissions.
Enter the code in **Alternate artwork** for an owned deck to connect that
browser. The server sets a private session cookie tied to the current Null
Priority identity. On a hosted instance, pair over HTTPS with
`MTG_SECURE_COOKIES=1`. Generation uses the operator's ChatGPT allowance and
adds the prompt to that operator's Codex session history. Artwork chats use
the `Null Priority Artwork` project beside the pairing code file. Each image
uses a new chat in that project. Share the pairing
code only with creators authorized to use that allowance. To revoke all
artwork pairings, replace the code and restart the server. Codex mode uses the
signed-in client and does not require a platform API key.

For direct generation with API credits, configure
`QUORUNE_ARTWORK_PROVIDER=openai` and supply `QUORUNE_ARTWORK_OPENAI_API_KEY`
through server secret configuration. Confirm the project's spending limits
before enabling it. The key stays in the server process. The Images endpoint
receives the artwork prompt and fixed image settings. This mode allows two
concurrent attempts per process with a 120-second timeout each. Manual retry
starts a new provider request.
[OpenAI Images API reference](https://developers.openai.com/api/reference/resources/images/methods/generate)

## Inspect and recover

The setup panel reports readiness, warnings, and pending activation. Room and
game pages expose seat-safe lifecycle inspection. An owner administrative stop
is restart-safe and resumes the same pending decision. A rules, semantic,
fidelity, corruption, abort, or terminal boundary cannot be cleared through the
browser; update the implementation or create a compatible new game.

If an accepted request loses its response, retry the byte-equivalent command
with the same client command ID. If an actor fails during ambiguous persistence,
restart and let durable recovery recreate it. Do not edit checkpoints, SQLite
rows, journals, or manifests by hand.

## Update a Windows source ZIP installation

Stop the Null Priority console with `Ctrl+C`. From a directory outside the installed
app, run the release's `scripts/update_playtest_windows.ps1` and pass its full
merged commit. Use the current updater from the repository for this upgrade so it recognizes
archives from either repository name. It keeps the existing
install as a rollback sibling, copies its runtime data, and builds the
environment and browser assets at the original path. Leave any configured
external directories and launch environment settings in place.

```powershell
$quoruneCommit = Read-Host 'Enter the full merged Null Priority commit'
& .\update_playtest_windows.ps1 -Commit $quoruneCommit
Set-Location (Join-Path $env:LOCALAPPDATA 'QuorunePlay/app')
.\.venv\Scripts\null-priority-server.exe --host 127.0.0.1 --port 8765
```

For a comparison using a retained usable database, start with `--offline`.
Use the same launch environment and Tailscale Serve origin. From another
terminal, check `(Invoke-RestMethod 'http://127.0.0.1:8765/api/v1/health')`
for an `ok` status and the expected build. Open **Game menu → About Null Priority**
to compare the browser and server builds. Keep the browser's site data and
start a fresh game for the first playtest. Saved games still require their
compatible Oracle and rulings snapshot.

To roll back, stop the new server with `Ctrl+C`, move the current `app`
directory to an unused sibling to retain any new records, and rename the
reported `app.rollback-*` directory to `app`. Restart it using the original
settings and port.

## Validate browser changes

Use the repository's generated types and headless checks:

```powershell
npm ci --prefix web
npm run generate:types --prefix web
npm run typecheck --prefix web
npm run build --prefix web
npx playwright install chromium --with-deps
npm run e2e --prefix web
```

Automation must keep browsers isolated and headless and must stop processes it
starts. See the [CI guide](../development/ci-pipeline.md) for exact-head
certification and [hosted boundary](hosted.md) before considering deployment.

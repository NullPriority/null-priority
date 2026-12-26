---
title: "Local application operations"
status: "current"
authoritative_source: "server launcher, settings, managed data service, and browser build"
verified: "2026-12-01"
audience: "local users and contributors"
maintenance: "hand-maintained"
concern: "local-operations"
---

# Local application operations

## Start and stop

On Windows, first complete the [Codex instruction check](#codex-deck-and-player-instructions)
for the account that runs the server. Repeat it for each restart and cutover.

From the repository root in PowerShell:

```powershell
.\scripts\bootstrap_windows.ps1
.\.venv\Scripts\null-priority-server.exe
```

Null Priority requires CPython 3.12.x. Bootstrap creates a local environment,
installs the Python dependencies, and validates the runtime. Install Node.js
24 with npm to build the browser. The server installs browser dependencies and
builds when needed, prepares card data, and serves same-origin HTTP, WebSocket,
and static assets. It prints the local URL.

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

The packaged browser uses Meridian at `/` and accepts the existing `/tabletop`
link. The normal build keeps the Classic renderer out of the application controls.
For Classic-only verification, set `VITE_TABLETOP_ENABLED=0` before rebuilding.
The browser test harness sets `VITE_TABLETOP_DUAL_RENDERER=1` to exercise both
renderers in the same development build.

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
| `QUORUNE_ARTWORK_CODEX_WORKERS` | Simultaneous Codex artwork renders, including deck-wide recipe runs. Default is 2. Valid values are 1–500. Each active render starts a local Codex process. Size the pool for available memory and provider quotas. The normal per-user limit remains five. |
| `QUORUNE_ARTWORK_CODEX_PAIRING_CODE_FILE` | Absolute path to the server's private Codex artwork pairing file. |
| `QUORUNE_CODEX_PILOT_EXECUTABLE` | Absolute local path to the Codex executable for seats, deck reviews, and primers. |
| `QUORUNE_CODEX_PILOT_AGENTS_SHA256` | Lowercase SHA-256 of the reviewed global Codex instructions. See the [launcher check](#codex-deck-and-player-instructions). |
| `QUORUNE_CODEX_PILOT_PAIRING_CODE_FILE` | Absolute path to the server's private Codex pilot pairing file. |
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
| `MTG_ADMIN_GUEST_ID` | Durable guest ID of the active, Discord-linked bootstrap administrator. Defaults to the configured system account operator. |
| `MTG_SYSTEM_ACCOUNT_OPERATOR` | Durable guest ID of one active Discord-linked account allowed to manage system accounts. Unset hides those classification controls. |
| `MTG_ALLOWED_ORIGINS` | Additional development/deployment browser origins |
| `MTG_SECURE_COOKIES` | Require secure cookies behind HTTPS |
| `MTG_COOKIE_NAMESPACE` | Public port for an additional listener on the same hostname |

The server's own HTTP origin is accepted automatically for WebSocket upgrades;
do not repeat it in `MTG_ALLOWED_ORIGINS`. Restrict additional origins exactly.

### Configure administration and Codex

Set `MTG_ADMIN_GUEST_ID` to the intended administrator's existing guest ID.
The account must be active, linked to Discord, and classified as a player.
On installations with a configured system account operator, use that
identity by leaving the override unset. Sign in as that account and use
[Administration](../product/browser.md#account-and-match-administration) to
create and grant roles.

For optional Codex features, run the server under an operator account with
access to the signed-in local Codex executable. Configure the pilot file
settings for seats, deck reviews, or primers. Configure the artwork file
settings separately for alternate artwork. Generate each pairing code from
at least 32 random bytes encoded as URL-safe Base64 and keep its file outside
the checkout and static assets with operator-only access. The server reads
those files locally. Users sign in normally and access Codex according to
their granted permissions.

| Permission | Allows |
| --- | --- |
| `match.codex` | Configure and run Codex seats in tables the user hosts. |
| `deck.codex_review` | Request a Codex deck review. |
| `deck.codex_primer` | Request a Codex primer draft. |
| `deck.codex_artwork` | Generate or revise artwork with Codex. |

Revoke the relevant role or permission in **Administration** to stop further
Codex use. The operator's Codex account supplies the service allowance. A
provider request already sent cannot be recalled.

Deck advice uses a separate bounded response stream for full reports and
primers. Set the model and thought level separately in **Codex deck tools**.
The default uses the first available model and Medium when it supports that
level. The browser starts each job in a separate Codex session and polls for
the owner-only result. An account can run one review and one primer concurrently.
Results are retained temporarily, so a long response can finish after the initial
HTTP request closes. If a provider request fails,
the local server warning records the failure stage and category without
logging the deck prompt or the provider reply.

### Enable alternate artwork generation

PNG import works with the default provider setting. Generation uses the saved
theme and optional illustration description to produce a PNG candidate for
review. The server limits each prompt field to 400 characters and the review
pipeline accepts PNGs up to 5 MiB. Restart Null Priority after changing the
provider setting. Use `off` for import-only operation. Saved artwork stays selectable.

Set `QUORUNE_ARTWORK_PROVIDER=codex` to use the configured signed-in Codex
client. Artwork uses the default model listed for that signed-in account.
Each image starts a chat in the `Null Priority Artwork` project
beside the pairing file, and its prompt appears in the operator's Codex
session history.

For direct generation with API credits, configure
`QUORUNE_ARTWORK_PROVIDER=openai` and supply `QUORUNE_ARTWORK_OPENAI_API_KEY`
through server secret configuration. Confirm the project's spending limits
before enabling it. The key stays in the server process. The Images endpoint
receives the artwork prompt and fixed image settings. This mode allows two
concurrent attempts per process with a 120-second timeout each. Manual retry
starts a new provider request.
[OpenAI Images API reference](https://developers.openai.com/api/reference/resources/images/methods/generate)

Artwork retention runs once a day. Unapproved ready or failed candidates are
eligible after 90 days without a generation, approval, or retention change.
Existing candidates receive a full grace period when retention first starts.
Kept candidates, batch entries, saved artwork revisions, and live references
are protected. Artifact bytes released by cleanup are reusable SQLite space.
Confirmed removal through the owner interface immediately removes eligible
unused candidates. Unreferenced assets with no candidate are aged separately.

The owner can download a self-contained ZIP. Its paths are
`<username>--<owner-prefix>/<deck-name>--<deck-id>/images/<sha256>.png`
with a manifest alongside the images. The app continues to address shared
and match-pinned images through its transactional artwork store.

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

Check the [Codex instructions](#codex-deck-and-player-instructions) in the
candidate's real launcher environment before starting it. Repeat the check on
rollback, even when the previous release files are unchanged.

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

## Codex deck and player instructions

Before every Windows launch, managed restart or cutover, check the effective
environment of the server account. Include the standby and rollback launchers.
Run the following from the selected release after its launcher has loaded its
private settings. A separate interactive shell may use a different Codex home.

```powershell
$python = (Get-Item -LiteralPath .\.venv\Scripts\python.exe).FullName
$codexHome = & $python -B -c "import os, pathlib as p; print(p.Path(os.getenv('CODEX_HOME') or p.Path.home() / '.codex').resolve(strict=True))"
if ($LASTEXITCODE -ne 0) { throw 'Cannot resolve the server Codex home' }
$instructions = Join-Path $codexHome 'AGENTS.md'
$pin = $env:QUORUNE_CODEX_PILOT_AGENTS_SHA256
if (Test-Path -LiteralPath $instructions -ErrorAction Stop) {
    $file = Get-Item -LiteralPath $instructions -Force -ErrorAction Stop
    if ($file.PSIsContainer -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $file.Length -gt 32768) {
        throw 'Expected a regular global AGENTS.md of at most 32 KiB'
    }
    $observed = (Get-FileHash -LiteralPath $instructions -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant()
    if ($pin -cne $observed) {
        throw 'Review the global instructions before changing the launcher pin'
    }
} elseif ($pin) {
    throw 'The pinned global instructions are missing'
}
```

If the file is new or changed, read it in full and review the difference from
the previously approved copy. Stop if it is unexpected. Only after approval,
record the lowercase digest of those exact bytes (`$observed`) in the private configuration
that supplies `QUORUNE_CODEX_PILOT_AGENTS_SHA256` to the real launch command.
Never automatically trust the hash found at startup. Keep machine paths,
instruction contents and pins out of Git. If the installation deliberately
uses no global file, confirm the file is absent and the pin is unset.

Run the check again after loading the approved settings. Make sure the
supervisor, each replacement worker and any standalone launcher use the same
`CODEX_HOME` and approved pin. Restart an environment-inheriting supervisor
under the new settings if restarting only the worker would reuse stale values.
For a release launcher that reloads settings, verify its selected configuration
for each generation.

Verify the selected release's provider in this environment before switching
traffic. For a pinned file this read-only probe must succeed.

```powershell
if ($pin) {
    & $python -B -c "import sys; from pathlib import Path; from server.codex_pilot_provider import _approved_instructions; h = Path(sys.argv[1]); sys.exit(0 if _approved_instructions(h) == h / 'AGENTS.md' else 1)" $codexHome
    if ($LASTEXITCODE -ne 0) { throw 'The deck pilot rejected the launch environment' }
}
```

After an authorized launch, use an approved test deck to start a fresh
**Codex deck review** and confirm it returns a result. Check the provider's
failure stage if it cannot open the thread. A healthy HTTP endpoint alone
does not exercise this check. The provider must still reject project
instructions, overrides, extra sources and changed bytes on start and resume.
Do not broaden the allowlist to fix a mismatch. The optional arena harness
does not verify the server's deck pilot.

## Prioritize coverage requests

The editor records distinct card identifiers in `coverage-requests.sqlite3` beside the server database.
Keep this file and generated rankings private. Refresh the work list after checks or rules changes.

```powershell
.\.venv\Scripts\python.exe scripts/deck_priority.py --store $store --db $catalog --ranking $edhrec --output $freshPrivatePath
```

The command rechecks Commander support against the supplied catalog, merges saved deck demand
with editor requests, and appends remaining EDHREC entries. Repeated checks do not add votes.

## Graceful operator restart

Complete the [Codex instruction check](#codex-deck-and-player-instructions)
before requesting a restart or promoting a standby release.

Run the supervisor with the supported Python interpreter for the installed application. Provision `MTG_SERVER_RESTART_TOKEN` as a private operator credential containing 32–128 URL-safe characters. The normal unsupervised launcher keeps the restart routes disabled.

```powershell
.\.venv\Scripts\python.exe -m server.managed_restart -- --host 127.0.0.1 --port 8000 --offline --no-open
```

For a release with its own trusted Python launcher, invoke the supervisor from that release's application directory and pass the operator-selected launcher. Each generation starts a fresh interpreter, reruns the same launcher and reloads its on-disk settings. The launcher keeps responsibility for verifying and selecting its release. Use the usual release cutover procedure to select a different installation.

```powershell
.\.venv\Scripts\python.exe -m server.managed_restart --launcher ..\run-product-release.py -- live
```

Allow writes and room starts to finish. Active matches can stay open. Read the generation tag, then request a restart with the same tag. A `202` acknowledges acceptance. Poll the health endpoint for the expected build and read the restart endpoint again for a new generation.

```powershell
$restartUrl = 'http://127.0.0.1:8000/api/v1/system/restart'
$headers = @{ Authorization = "Bearer $env:MTG_SERVER_RESTART_TOKEN" }
$worker = Invoke-WebRequest -Uri $restartUrl -Headers $headers
$headers['If-Match'] = [string]::Join('', $worker.Headers['ETag'])
Invoke-WebRequest -Method Post -Uri $restartUrl -Headers $headers
```

The endpoint accepts an empty POST. The operator's configured launcher determines the executable and its arguments. A stale generation returns `412`, and pending room starts or in-flight writes return `409`. Once accepted, new writes receive `503` with a retry hint. Uvicorn drains accepted requests, closes WebSockets and runs the normal application shutdown before the supervisor starts another worker. Clients reconnect through the ordinary session and projection paths.

The supervisor exits on an ordinary shutdown or a failed worker. It reserves the worker's standard input for a private shutdown pipe, so use a noninteractive launcher. Loss of the supervisor also asks the worker to drain. If a new build fails to start, use the retained release and its normal startup procedure. Keep the single-writer deployment model and keep the credential out of URLs, logs and browser storage.

For a prewarmed local release, use `serve_local_release` in the trusted launcher with a private operator directory. Start the candidate with `NULL_PRIORITY_STANDBY=1` and wait for its `standby-<pid>` file before touching `drain-<old-pid>` in the incumbent directory. Wait for both `drained-<old-pid>` and process exit before creating `activate-<pid>` for the candidate. Standby expires after 180 seconds. Verify health and build before updating the current release pointer. If activation fails, stop the candidate before restarting the retained release. Never start a second writer. Connected tables show the restart notice until the next projection arrives.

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


## Direct deck printing on Windows

The local print profile names one Windows printer queue and the installed
SumatraPDF executable. Put the configuration in
`%LOCALAPPDATA%/NullPriority/local-print.json` with the following fields.

- `executable` is the absolute path to `SumatraPDF.exe`.
- `printer` is the exact Windows queue name.
- `tray` is the driver paper source's numeric `RawKind`.
- `port` is the local app port, which defaults to 8000.

The print controls appear on that loopback port. A session starts after the
player explicitly authorizes the queue and ends when the player closes the
session. Each button submits one side on US Letter at Actual Size. The
remaining sheets require a confirmed test sheet. The selected queue's
Windows Printing Preferences control media, quality, and color management.
Remove the local profile file to disable direct printing.

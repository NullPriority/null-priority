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

## Local Commander demo

From a checkout with the [local environment](../development/agent-workflow.md#local-environment)
and an installed card database, run in PowerShell from the repository root.
Set `MTG_CARD_DB` to the database path if it is outside
`data/scryfall-current.sqlite3`. Build the browser once and after UI changes.

```powershell
npm --prefix web ci
npm --prefix web run build
.\.venv\Scripts\python.exe -m scripts.start_local_ai --port 8131
```

Open [Play a bot](http://127.0.0.1:8131/duel) to playtest a saved, shared or
imported deck. This entry uses Navigator, a two-seat private room and 40
starting life. To check the exact featured lists against the selected
catalog, run `python -m scripts.duel_deck_audit --db <catalog>`. Add
`--report <new-json-path>` for itemized results and `--manifest <new-json-path>`
to export the same lineup for `scripts.local_ai_eval`. Card-level readiness
and full-format certification are separate report fields.

Open [Commander with Local AI](http://127.0.0.1:8131/#/local-ai) for the default
Strategist or [start with Navigator selected](http://127.0.0.1:8131/#/local-ai/navigator).
The local pilots use the same deck admission checks and run without
a learned-model download, provider account or training step.
The launcher binds to loopback, uses the existing card database offline and
keeps games in `local/commander-ai-8131`. It deliberately uses a dedicated
provider home without global instructions or a pin, checks that condition
before launch and disables paired pilots and generated artwork in its process.
It leaves normal installation settings alone. The launcher checks the
shipped public decks in the background. A first click may still wait
for review. Reuse requires a matching ordered list, card database and rule
inputs. Private submissions reuse successful checks within their own account.
An eviction, server restart or changed input triggers a fresh review. To serve a
separately built client directory, pass `--client` followed by its path. Images and public deck imports
can still use their ordinary network services. Use **Paste list** for local
deck input. Stop this server with Ctrl+C. Do not run two instances on the
same data root.

See [playing with Local AI](../product/browser.md#play-with-local-ai) and
[offline trials](../testing/strategy.md#local-ai-evaluation).

### Measure private print loading

With HTTPS or loopback and Web Crypto available, seated tabletop players
can receive full-detail encrypted previews for opposing submissions in the
lobby. Leave `MTG_SEALED_PRINTS` unset for this behavior. Set it to `0` on
the server and restart to compare with on-demand delivery. A local bot list
submitted by its host already uses that host's authorized preview queue.
Neither setting changes AI observations or deck legality.

To exercise real opponents, use the isolated headless runner with a pinned
catalog. Set `MTG_LOCAL_AI_LIVE=1` and run
`npm --prefix web run e2e -- duel-loading.spec.ts --workers=1`. Set
`MTG_E2E_SLOW_FACES=1` to delay selected original image requests by 900 ms.
`MTG_E2E_PACK_CHECK=1` requires actual encrypted delivery and the expected
per-face openings. The timing cases use `MTG_E2E_PACK_BENCH=1` with the two
featured lists already cached at the server. Set `MTG_E2E_START_IMMEDIATELY=1`
for a run without the benchmark's wait for pack completion. Use an isolated
test data directory and keep the manual server on a separate port.

## Commander Campaign

Set `MTG_SHOW_CAMPAIGN=1` before starting the server to show the campaign
in navigation and on the home screen. Unset it or use `0` and restart to
hide the invitation. No browser rebuild is needed for the switch. It controls
discovery only. The direct URL and the authenticated save routes stay available.

Open [The Ember March](http://127.0.0.1:8131/campaign) on the same
[local server](#local-commander-demo). Use a CPython 3.12 environment
with the [current native extension](../../CONTRIBUTING.md) and pinned card
data. Rebuild the extension in a separate installation after changes to
Rust. Do not replace a loaded module under running games.

The browser build includes the map, editor and Three.js pack. The
application serves the UI and runs the authoritative game and local
pilot on the server CPU. The guest's browser stores the session, while
the server stores the campaign. A loopback URL is private to this machine.
To share a deployed game, use the approved host's `/campaign` path. No
guest identifier, session or save link is needed.

This release adds the `campaign_saves` and `campaign_encounters` tables.
The ordinary application initializes them on a development store. A managed
release does not run ad hoc schema changes at startup. Treat an earlier
installation as a [storage change](#one-time-offline-migration-from-a-legacy-installation).
Rehearse backup, initialization and rollback on an isolated copy. Verify
the app, catalog, record readers and storage contract before the approved
migration and cutover. An image-only or browser-only refresh cannot
install the match or settlement logic.

### Author and verify a chapter

Keep the chapter file and the card descriptors together under
[`server/campaign_data`](../../server/campaign_data/). The chapter maps
player starts, available allies, enemy libraries, town roles, environment
names and signatures. A starter describes the commander separately from
the library. Card descriptors map each exact printed name to a canonical
Oracle ID, one primary role and an acquisition tier. Resolve new names
against the pinned catalog. Check both color identity and copy limits.
Reserve cards must be different from the starter's existing nonbasic cards.
A new commander available only through an alliance belongs in the leader
catalog with allowed origins, outside `initial_starters`.

Assign each occupation its own three original slots and replacements.
Keep the garrison playable without a doctrine. Check the union of packages,
including every boss combination, before playtesting. The script below
checks actual compositions and emits a local evidence file. Choose a fresh
path for each run. Do not add private lists to source control.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m scripts.campaign_content_audit --db $env:MTG_CARD_DB --report local/chapter-audit.json
& $py -m scripts.campaign_balance --db $env:MTG_CARD_DB --samples 16
```

The structural trial uses assumed duel probabilities to compare routes.
The campaign playthrough exercises actual game outcomes. Review both
before changing the reward schedule. When modifying live content, preserve
prior IDs and saved offers, and test recovery from a committed encounter.
Breaking changes require a version change and a migration rehearsal.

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

The lobby and table use Meridian at both `/` and `/tabletop`.
The host advertises native game support after verifying the Rust extension,
pack, and card database. Supported rooms and local duels default to Rust.
An unsupported deck must be corrected or the player must explicitly select
the reference rules. Existing games keep their assigned backend.

For an isolated native browser check, set `MTG_CARD_DB`, `MTG_NATIVE_GAME_PACK`
and `NP_VERIFIED_NATIVE_APP_ADAPTER` to absolute paths for the matching pin,
pack and installed `_np_rules_native` extension built from `np-python` with
`native-game`. Use a pack whose first two decks are suitable for a duel.
Run `npm run e2e:rust` in `web`. The runner checks the loaded extension and
requires the browser cases to execute. The Python host handles authentication,
rooms and transport. The Rust engine owns native game decisions and commands.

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

### Refresh cards and Commander precons

Choose a new staging path outside the installed release, source tree and
managed cache. The import downloads the current Scryfall Oracle, rulings
and All Cards exports. It builds a fresh database and checks the MTGJSON
Commander index against the deck archive. Keep the printed receipt digest.

~~~powershell
& $python -I -B scripts/refresh_playtest_data.py stage --output $staging
~~~

Place the verified `catalog.sqlite3` and `bulk` from this stage in the new
release before sealing it. Keep saved games and their required snapshots
separate. Never overwrite a database held by the running application.
Use the staged `precons` when building badges. Rebuild the snapshot from
the stamped candidate application directory with its actual runtime.

~~~powershell
& $releasePython -B -m server.precon_snapshot $catalog $stagedPrecons --workers 2
~~~

With cache readers and writers stopped, install the verified precons
into the managed data root used by the release. Pass the parent of the
`precons` directory and the exact receipt digest.

~~~powershell
& $python -I -B scripts/refresh_playtest_data.py replace-precons --stage $staging --receipt-sha256 $receiptDigest --managed-root $managedRoot
~~~

The installer verifies the replacement and removes the retired managed
list and deck files. It refuses unexpected files. Check the active list,
badges and print lookups after the managed restart. Player-saved decks,
game records and unrelated files are outside this replacement.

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

### Local match operator

The optional **Codex** service identity can list, inspect, pause, resume and
abandon matches. It receives the public board and names of seated players.
It has no ordinary login, account management, seat or role grants. Its last
512 authorized requests are recorded in `match_operator_events` with time,
operation, match ID and response status. The feature is disabled by default.

Use a trusted Windows login. Other programs running as that user can also
use its Windows data protection keys. Run the following once with the
approved interpreter from the released application directory.

~~~powershell
$python = (Resolve-Path ./.venv/Scripts/python.exe).Path
& $python -I -S -B scripts/match_operator.py init
if ($LASTEXITCODE) { throw 'The operator key was not initialized' }
$verifier = & $python -I -S -B scripts/match_operator.py fingerprint
if ($LASTEXITCODE -or $verifier -cnotmatch '^[0-9a-f]{64}$') { throw 'Invalid verifier' }
~~~

The client saves only a Windows DPAPI CurrentUser protected value under
`%LOCALAPPDATA%/NullPriority/MatchOperator/codex.dpapi` and refuses to replace
an existing file. Set `MTG_MATCH_OPERATOR_SHA256` to the fingerprint in
the private server launcher. Never copy the protected bytes or raw key to
the app, environment, browser, chat, arguments, logs or source control.
Use direct loopback. Forwarding and browser headers are rejected. Exclude
`/api/v1/operator/` from external routing. Before using the client, verify
that the approved app owns the only listener on `127.0.0.1:8000`. The local
HTTP connection cannot verify the identity of a replacement service.

~~~powershell
& $python -I -S -B scripts/match_operator.py list
& $python -I -S -B scripts/match_operator.py show $gameId
& $python -I -S -B scripts/match_operator.py spectate $gameId
~~~

Use `stop` to pause and `resume` to restore the specified game. Abandonment
ends the attempt permanently and requires `abandon $gameId --confirm $gameId`.
Inspect the current result before retrying a command that timed out. To revoke
the identity, remove the verifier from the launcher and restart through the
managed procedure. Check that the old key no longer works. For rotation,
retire the previous local protected file after revocation, initialize a fresh
credential and configure the new fingerprint.

### Configure administration and Codex

Set `MTG_ADMIN_GUEST_ID` to the intended administrator's existing guest ID.
The account must be active, linked to Discord, and classified as a player.
On installations with a configured system account operator, use that
identity by leaving the override unset. Sign in as that account and use
[Administration](../product/browser.md#account-and-match-administration) to
create and grant roles.

**Administration → Configuration** saves the lobby and game idle intervals
to the `idle_policy` singleton. Local startup initializes it. For a managed
installation, follow the [offline migration procedure](#one-time-offline-migration-from-a-legacy-installation)
to initialize the table on the durable store. Until then the new settings
endpoint returns HTTP 409 and only the existing short presence lease runs.
After migration, expect both idle settings to start at 60 minutes. The action
timer for an already open lobby starts at installation. Restarts preserve
that timestamp and the existing attendance lease still applies. Editing
the settings does not require a restart.

For **Administration → Animations**, include `admin_animation_notes` in
the backed-up schema upgrade. Start with no notes. Verify that existing
records are unchanged and a second startup preserves saved notes and
revision numbers. The scenes and notes endpoints require both global
`account.read` and `admin.manage_roles`. A missing table returns HTTP 409
for notes. Restrict exported review files to the same audience.

An ordinary compatible restart drains writes and recovers active games
from their durable decisions. A paused game stays paused. A release that
changes the schema needs a separately reviewed backup and migration.
Check the actual game status before maintenance and preserve player
pauses when the service comes back.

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

## Guest accounts, recovery and lobby profiles

Select **Continue as guest** to create a player. The browser can restore a valid
session after a restart. The account owns the decks and preferences. A browser
cookie alone cannot recover them after the session expires or the user signs out.
Link a sign-in method in Account settings first. An unlinked guest can choose
to sign out after a warning. Signing out revokes that session and preserves data.
Use the same verified identity to return to the account on another device.

Link from the account you want to keep. Each provider subject can belong to one
account. A provider's contact address, including an Apple relay, never links two
players automatically. A conflicting link leaves the existing owner intact.
Verified email uses a short-lived, single-use code in the requesting browser.
Keep the exact local part of the mailbox, including any alias.

Each of display name, picture and lobby banner has its own source. Choose Custom
to retain an edit across sign-ins, or choose a linked source offering that field.
Discord can supply all three. Google can supply a name and picture. The Apple
flow does not supply profile images or a trusted display name. Sign-in refreshes
available linked fields and preserves the last good image if retrieval fails.
Upload a still JPEG, PNG or WebP up to 2 MiB and 12 megapixels. The server stores
normalized images. Inspect both lobby and settings after changes.

### Migration and recovery

For an account migration or incompatible release, stop writes and make a
consistent backup of the
account database and related durable data. Check that a copy opens, passes
SQLite integrity checks and contains the expected guest, Discord and deck rows.
Install the server dependencies from the same release, including PyJWT with
cryptography. Startup adds identity, pending attempt, limit and appearance tables
and indexes idempotently. Existing player keys, Discord links and deck owners stay
in place. The session lifetime is seven days for new linked sessions.

Check two browser profiles against a test database. Create a private deck and
preference, restart, link and sign back in, then confirm that the other account
cannot read or change either. Check that a signed-out credential fails on reuse.
The older application cannot interpret new links and may handle sessions
differently. For rollback, drain traffic, preserve the upgraded database and
restore the previous application with its matching backup. Reconcile intervening
writes before reopening. Keep previously revoked sessions invalid, including
sessions restored from a backup. Never drop identity tables as a logout remedy.
For a verified, storage-compatible change, follow
[stable local releases](#stable-local-releases-on-windows).

### Provider setup

Configure server-only values in the environment of the actual launcher.
Restart with that configuration and verify which options appear on the entry
screen. Keep secrets, codes and tokens out of logs, traces and browser storage.
Use an HTTPS origin shared by the app and API. Never substitute a callback
host based on an incoming request. Existing Discord installations retain
`QUORUNE_DISCORD_CLIENT_ID`, `QUORUNE_DISCORD_CALLBACK`,
`QUORUNE_DISCORD_TOKEN_AUTH` and, for basic client authentication,
`QUORUNE_DISCORD_CLIENT_SECRET`. Register the exact path
`/api/v1/auth/discord/callback`.

For email, set `NULLPRIORITY_EMAIL_ORIGIN` to the HTTPS origin without a trailing
slash. Supply `NULLPRIORITY_EMAIL_SENDER`, `NULLPRIORITY_EMAIL_HOST`,
`NULLPRIORITY_EMAIL_PORT`, `NULLPRIORITY_EMAIL_USERNAME` and
`NULLPRIORITY_EMAIL_PASSWORD`. Use port 465 for implicit TLS or port 587 for
STARTTLS. Confirm delivery to a controlled inbox before relying on recovery.

### Google

Create an OAuth client of type Web application in the intended Google Cloud project. Configure the consent screen and any required test users. Add the exact authorized redirect URI. Set `QUORUNE_GOOGLE_CLIENT_ID`, `QUORUNE_GOOGLE_CLIENT_SECRET` and `QUORUNE_GOOGLE_CALLBACK`. The callback is the browser-facing origin followed by `/api/v1/auth/google/callback`. Production uses HTTPS. Plain HTTP is limited to exact loopback hosts for local Google development. Keep the configured host, scheme, port and path identical to the registered return URL.

The web client requests an authorization code with `openid email profile`, state, nonce and S256 PKCE. The token service receives the verifier and confidential client credentials in the form body. The provider module returns the canonical Google issuer even for the documented bare issuer spelling. See [Google OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect) and [OAuth for web-server applications](https://developers.google.com/identity/protocols/oauth2/web-server).

### Sign in with Apple

Enable Sign in with Apple on the intended primary App ID. Associate a Services ID for the web client with that app, configure the domain and register the exact HTTPS return URL. Use the Services ID as `QUORUNE_APPLE_CLIENT_ID`, the developer Team ID as `QUORUNE_APPLE_TEAM_ID`, and the Sign in with Apple Key ID as `QUORUNE_APPLE_KEY_ID`. Set `QUORUNE_APPLE_PRIVATE_KEY` to the corresponding unencrypted P-256 private PEM from the downloaded .p8 key, using literal newlines or escaped newline sequences. Set `QUORUNE_APPLE_CALLBACK` to the registered HTTPS origin plus `/api/v1/auth/apple/callback`. Apple requires a domain name and does not accept localhost or an IP address. See [web setup](https://developer.apple.com/help/account/capabilities/configure-sign-in-with-apple-for-the-web) and [creating the private key](https://developer.apple.com/help/account/capabilities/create-a-sign-in-with-apple-private-key).

The authorization request asks for a code and email using `form_post`. Only the returned code and the previously issued state are meaningful inputs to the callback. Client-supplied profile data is ignored. The token request sends the same return URI, Services ID and a fresh five-minute ES256 client secret signed by the app. The Team ID is the issuer, the Services ID is the subject, the audience is `https://appleid.apple.com` and the header identifies the key. For email delivery to relay addresses, register and authenticate authorized outbound senders with Apple’s Private Email Relay Service. See [web authorization](https://developer.apple.com/documentation/signinwithapple/incorporating-sign-in-with-apple-into-other-platforms), [token validation](https://developer.apple.com/documentation/signinwithapplerestapi/generate-and-validate-tokens), [identity claims](https://developer.apple.com/documentation/signinwithapplejs/authorizationi/id_token), and [relay setup](https://developer.apple.com/documentation/signinwithapple/configuring-your-environment-for-sign-in-with-apple).

The local provider tests use signed fixtures and intercepted exchanges. Verify
the registered clients, callbacks, relay senders and delivery on a controlled
account before enabling each integration for users.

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
Keep a private, versioned copy of the approved file and its digest for use
by both promotion and recovery. Reuse that approval on every restart or
release when the actual bytes and selected home still match. Routine changes
to application code require no new instruction review. Never automatically
trust the hash found at startup. Keep machine paths,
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

## Stable local releases on Windows

This opt-in controller serves one local listener and switches compatible
application builds. Install the reviewed copies of `scripts/local_release.py`,
`release_slots.py`, `release_adoption.py`, `release_contract.py` and `release_worker.py` together
under the stable installation's `start` directory. Keep the scheduled
task's approved interpreter, working directory and command fixed. The
service account needs read access to sealed apps and write access to
`control`, the pointer and durable storage. Restrict the launcher, private
configuration and operator commands to trusted accounts. Use local NTFS
with no links, network shares or redirection. Retain the established public
host, loopback port, allowed origins, authentication, private pilot project,
logging and proxy configuration. Disable any competing supervisor before
adoption. Preserve the operator maintenance flags while recovery is pending.

The installation contains the following directories.

- `releases/<slot>/app` holds one immutable export, interpreter environment,
  pinned native module and tested browser distribution. Keep the sealed
  `verified-release-candidate.json` beside the app. Export reviewed Git blobs
  only. Exclude Cargo targets, source checkout caches and managed data.
- `server-data` is the fixed home for all four SQLite stores, game trees,
  rewinds, artwork and auxiliary player files. Keep the catalog, bulk inputs,
  snapshots, images and enrolled precons in the existing managed data area
  outside every app. The private `private/settings.py` supplies
  `configure(root, package)` to load the reviewed service settings into
  the worker environment without starting the server or writing data. Use
  absolute managed paths and the approved pilot home, executable and pin.
  The worker enforces the durable store and exact browser and build paths.
- `current.json` holds the selected receipt, compatible rollback receipt,
  private adapter digest, port, store identities and compatibility evidence.
  `control` contains private kernel lock files, single-use worker commands
  and the interrupted transition journal. Preserve `recovery` independently
  of the three application slots. Never infer a process owner from an old
  pointer PID or use a stale previous-release path to select rollback.

### First handoff with an existing data directory

The legacy worker has no transferable writer or artwork lock. Its existing
supervisor and the stable controller cannot safely manage one live process.
An existing installation can keep the exact durable path for rollback. This
mode retires the application around that data once and treats the remaining
directory as a permanent data anchor. Use this route instead of moving the
directory during a release. The existing service remains available through
preparation, then the legacy owner must drain it once.

1. Complete step 1 of the offline procedure below. If the inactive oldest
   app contains the shared data, retire its verified app files using the
   digest-bound retirement commands. The retained directory must have
   its controller-generated retirement marker. Keep the current and
   previous application directories. Reserve the candidate slot. Never
   create a second `server-data` path or a link to a release. Use
   `& $python -I -B $ctl $root legacy-contract $owner` to obtain the
   observed identities and schema for comparison with candidate evidence.
   Seal the candidate against this exact original `durable_store`.
2. Independently confirm the actual loopback owner, command, process tree,
   standard-user token, listener PID and launch account. Ignore historical
   pointer PIDs. Preserve the pilot environment, local credentials, public
   host and proxy in the reviewed private settings adapter. Confirm that
   catalog, snapshots, images, bulk data and enrolled precons are outside
   the releases and match their reviewed hashes. No data refresh occurs
   during adoption. Require idle legacy games, lobbies and artwork. Do not
   cancel renders, clear leases or unpause unrelated matches.
3. Have the existing operator produce an unapproved observation record
   using the sealed candidate, current listener PID, loopback port and a
   signed JavaScript path from the active distribution. This is a local
   read of the selected packages and storage. It never grants approval.

```powershell
& $python -I -B $ctl $root adoption-plan $slot $receiptDigest $listenerPid $port $legacyAsset
```

4. Compare the full observed `legacy.browser` inventory digest with the
   independently reviewed distribution, including any approved hotfix.
   Compare all other app files with the original legacy receipt. Check
   the full candidate identity, compatibility, real pilot, standard user
   and restore rehearsal. Require separate reviewer and operator approval.
   Prearrange one high-entropy operator lease value for both existing
   maintenance markers. Put only its SHA-256 in `lease_sha256`. The legacy
   operator disables its automatic relaunch and owns both markers. Persist
   the reviewed record as `control/adoption.json` with each confirmed gate
   true and an explicit cutover authorization. Never promote observed values
   automatically. The stable controller runs under the reviewed service
   account from its permanent start directory.

```powershell
& $python -I -B $ctl $root adopt-in-place $approvalDigest
```

5. The command holds the supervisor and change locks. It verifies both
   packages, actual old responses, the data anchor and the Windows process
   creation time. It imports the new worker without creating the application
   or starting any provider. Wait for a fresh `control/adopting.json` with
   the exact approval digest and PID. Only then have the independent legacy
   operator reconfirm listener ownership and all idle gates and execute the
   existing graceful drain. This command never signals the old PID. The
   controller requires a fresh drained receipt, that exact process's clean
   exit, an unoccupied loopback port, matching leases and intact storage
   before permitting a new writer. It probes the new build, index and assets
   before committing the pointer. The previously reviewed asset directory
   remains available to old tabs without a copy or directory swap.
6. Check `control/adopted.json`, current pointer, public and local identities,
   stored records, deck pilot and user sessions. The stable supervisor
   continues in this same process. The original operator retains both
   maintenance markers until the checks pass. On error preserve the journal
   and holds. Confirm the candidate stopped and all writer locks are free
   before using the original verified legacy launcher and byte-exact
   `recovery/legacy-current.json`. The original store path is unchanged.
   Never invoke `undo-adoption` for an in-place transition. Resolve the
   journal explicitly with the operator before a retry. Automatic compatible
   rollback becomes available after a second stable release.

### One-time offline migration from a legacy installation

Use a separately authorized migration window with a tested restore point.
Rehearse the entire procedure on a disposable installation first. Create
the empty private control and recovery directories. In these examples
`$python` is the approved CPython 3.12 interpreter, `$root` is the absolute
installation directory and `$ctl` is the absolute installed
`start/local_release.py` path. The commands operate on local files only.
Use independent reviewed lowercase digests for all receipt arguments.

1. Confirm the real listener, supervisor, running build, previous compatible
   build, pilot settings, public host and durable directory against both
   sealed receipts. Preserve the exact legacy pointer in
   `recovery/legacy-current.json`. Record its SHA-256 as `pointer` in
   `control/legacy.json` alongside `active`, `rollback`, `workers_checked`
   and `rollback_tested`. Each build reference contains the exact directory
   name as `slot`, the full Git commit as `build` and the approved receipt
   SHA-256 as `receipt`. Both checks must be true.
2. When three builds already exist and the oldest contains the live data
   directory, use the retirement commands below on that inactive app only.
   The operation removes sealed app files, leaves its directory and all
   other contents in place, and marks the empty app slot retired. The two
   verified legacy builds remain available. Reserve the newly freed slot
   and prepare the first compatible application before stopping the service.
3. Verify both launch environments and the existing backup, wait for legacy
   renderers and pending starts, drain the legacy worker, stop its supervisor
   and verify that no listener or data writer remains. Keep
   `maintenance.pause` present. Clear an inherited handoff marker only by
   completing its original recovery procedure. Bind each offline operation
   in a separately reviewed `control/maintenance.json` with `action`,
   `owner` (the legacy data directory's parent slot), the current pointer
   digest as `pointer`, and true `workers_stopped` and `restore_tested` checks.
   Verify permissions on both parent directories. Run
   `& $python -I -B $ctl $root adopt-store $owner $approvalDigest`.
   A same-volume directory rename preserves all files together. Unresolved
   journals, an existing destination or a different volume stop adoption.
4. Use `& $python -I -B $ctl $root contract` to compare the installed schema
   and identities to the independent compatibility rehearsal. For
   `select-initial`, include the approved `candidate` reference, `port`,
   `settings` adapter SHA-256, `catalog` SHA-256, `precons` inventory digest,
   `storage` contract and `compatibility` digest in the new authorization.
   Run `& $python -I -B $ctl $root select-initial $owner $approvalDigest`.
   Release maintenance only after verifying the converted pointer and
   preserving the previous application. Start the single stable supervisor
   with `& $python -I -B $ctl $root serve`. Check health, the browser,
   saved sessions and an actual Codex deck review.
5. Until a second compatible build is accepted the prior legacy application
   is the offline recovery path. Stop the stable supervisor and verify
   both writer locks are free. Under maintenance, use a fresh authorization
   for `undo-adoption`, run `& $python -I -B $ctl $root undo-adoption $owner $approvalDigest`,
   and restore the verified legacy pointer, launcher and settings before
   starting the previous app. Keep intervening writes in the same store.
   If data compatibility has changed, use supervised restore and
   reconciliation instead. Never restore over new player data automatically.

### Build and promote a compatible update

Count every active, rollback, staging and retiring application against a
maximum of three. Reserve before exporting. When all slots are occupied,
first inspect one inactive build and obtain separate approval for the exact
retirement plan. Protected, busy and unsealed apps are refused. Only
app files whose complete path and byte inventory matches the approved
receipt can be removed. Other legacy files remain under recovery. Resume
an interrupted prune with the same reviewed arguments. Investigate unknown
files or changed identities before continuing.

```powershell
& $python -I -B $ctl $root retirement $slot $receiptDigest
& $python -I -B $ctl $root prune $slot $receiptDigest $planDigest
& $python -I -B $ctl $root reserve $head
```

Use `reserve $head --suffix web` for a separately reviewed browser build of
the same commit. Use the clean frozen checkout's interpreter for the
following production browser command. Supply a fresh external output
directory, a disposable test fixture and a dedicated loopback test port.

```powershell
& $buildPython -I -B scripts/release_browser.py $head $tree $output $fixture --port $testPort
```

This sets `VITE_GUEST_RETURN=1` and the full commit in `QUORUNE_BUILD_ID`. It runs
the isolated headless `@browser-production-root` journey against the actual
distribution. Preserve
the report and bind `production-browser.json` as `production_browser` in
the independent receipt. Run the normal package, data, session, native ABI,
pilot, browser and rollback checks before authorizing the exact candidate.

The release approver seals the app inventory as `file_checks` entries
with `path` relative to the slot and `sha256` of each file. Include the
build stamp, native module, environment, readiness snapshot and distribution.
Use `release_slots.key` over the path-to-digest map for
`verification.manifest`. Use the same encoding over the precon directory's
inventory for `precons_sha256`. The receipt includes `verified`,
`source_commit`, `build`, `source_tree`, `previous_live`, `durable_store`,
`catalog_sha256`, `native_sha256`, `browser_probes` (served asset paths),
`storage`, `compatibility` and the exact external
`verification.approval_sha256`. See `scripts/release_contract.py` for
required checks. A compatibility digest binds the independently reviewed
read/write contracts for saved games, sessions, lobbies, artwork and
providers in both directions. Compare the schema against a separately
prepared fixture for the candidate. A digest copied from the incumbent
alone cannot establish compatibility. Existing recovery evidence must be
valid and restore-tested. Schedule backups separately from compatible
releases. Changes to the managed catalog or precons, schema migrations
and incompatible stores require their own approved operation.

```powershell
& $python -I -B $ctl $root promote $slot $receiptDigest $head $expectedRunningHead
& $python -I -B $ctl $root status
```

Submission returns a request digest. Match it to `control/result.json`
and verify the actual listener, current pointer, public host, browser
bytes, saved state and pilot. The controller verifies compatibility and
prewarms both the candidate and its fallback while the incumbent serves.
Pending writes and first room checkpoints return busy. Re-submit after
they finish. Active games use their existing durable reconnect path.
Short-lived lobby leases are renewed only for still-open lobbies.
After gameplay shutdown releases the writer lock the candidate runs its
lifespan with admission closed until health, browser and store checks
pass. A single atomic pointer replacement commits the switch.
A same-build refresh with identical non-browser files changes the browser
roots without draining gameplay. Retained assets cover the previous
distribution's lazy imports. Older tabs may require a reload.

Accepted background artwork tasks keep the original provider, authorization
checks, catalog and artwork lock until they settle. The retired process has
no gameplay listener or gameplay write access. The next process can read
artwork while new artwork writes wait or return retryable errors. Synchronous
provider requests still count as in-flight writes. Hard process loss requires
the existing renderer recovery procedure. Never clear a lease to speed up
the transition.

A failed pre-commit candidate must relinquish ownership before the warmed
fallback can activate. After supervisor loss wait for the old gameplay
worker to drain. A normal supervisor launch checks the interrupted journal
against the last atomic pointer and revalidates ownership. Preserve evidence
and stop on a mismatched journal or an occupied writer lock. To request
a verified compatible rollback use the following command.

```powershell
& $python -I -B $ctl $root rollback $expectedRunningHead
```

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
session. Each button submits one side at Actual Size on the paper selected
for the session (US Letter by default, or A4). The remaining sheets require
a confirmed test sheet. The selected queue's Windows Printing Preferences
control media, quality, and color management.
Remove the local profile file to disable direct printing.

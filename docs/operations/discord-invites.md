---
title: "Discord membership and game invitations"
status: "current"
authoritative_source: "server/discord_invites.py, server/discord_private_threads.py and server/discord_notice_lifecycle.py"
verified: "2026-12-27"
audience: "server operators"
maintenance: "hand-maintained"
---

# Configure Discord membership and game invitations

Use the installed bot in the Null Priority server. REST notifications need
no privileged intents. Keep the existing [Discord sign-in](../architecture/server-runtime.md#optional-discord-sign-in)
scope, `identify`. A verified sign-in supplies the recipient ID. Browser
requests cannot supply a Discord ID, destination or message.

## Before enabling delivery

Use a single approved game service with the existing bot worker. The server
owner should verify the bot and the test recipient can view the parent text
channel. The bot needs **Create Private Threads** and **Send Messages in
Threads**. An inherited grant is sufficient if it is effective at the channel.
Do not grant Administrator or Manage Threads for routine delivery.
[Discord thread permissions](https://docs.discord.com/developers/topics/threads#permissions)
allow moderators with Manage Threads to see private threads. A thread member
with permission to send can reply.

Set these values privately in the server's launcher. Never put a bot token in
the application repository, client bundle, logs, user interface or service
arguments. The application does not provision credentials or permissions.

| Server setting | Function |
| --- | --- |
| `MTG_DISCORD_BOT_TOKEN` | Existing server-side bot credential supplied in memory by the trusted launcher. |
| `MTG_DISCORD_GUILD_ID` | Verified server ID as a decimal string. |
| `MTG_DISCORD_CHANNEL_ID` | Verified ID of the regular text channel **#looking-for-game**. |
| `MTG_DISCORD_LOBBY_URL` | Trusted HTTPS origin, normally `https://nullpriority.com`, without a port, path, query or fragment. |
| `MTG_DISCORD_PRIVATE_THREADS` | Set to `1` only after validating the private-only release. Omit to disable the worker. |
| `MTG_DISCORD_PRESENCE` | Leave unset until approved for the Gateway presence feature below. |
| `MTG_DISCORD_NOTICE_TTL_SECONDS` | Positive decimal seconds from creation, default 604800 (seven days). Earlier application expiry wins. |

**Keep the channel ID unset on older builds that can post publicly.** For a
membership-only trial, supply only the guild and the token after approval.
The lookup reads one verified member via Discord REST. An explicit Unknown
Member (404, code 10007) proves absence. Other failures remain unknown.
Membership results are short-lived and scoped to the linked identity and
server. The lobby header’s **Discord** link opens **#looking-for-game** for
confirmed members and the public community invite for everyone else. An
unlinked player can use the invite without a membership check. Keep the
public invite and channel in `web/src/LobbyNavigation.tsx` pointed at the
same community as the configured bot. If you rotate the invite, check both
destinations. Players link an identity separately in **Account settings**.

## Delivery and access

Each eligible in-app or Discord-only invitation and each friend request opens
a fresh private, non-invitable thread under the configured parent. The worker
verifies the exact guild, member, roles, channel and permission overwrites for
View Channel, adds only the intended member, then verifies their membership
and the resulting private thread. It never posts a notice in the parent,
sends a direct message, reuses a thread or needs a slash command.
`allowed_mentions` permits only the verified recipient. The thread name is
generic. Never put a room code or credential in a message.

**Send me Discord notifications** is on by default for linked accounts.
Players can mute all notices or change the online invitation and friend
request choices separately. Recorded choices survive a restart. A mute
cancels queued notices even if delivery is unavailable. Changing notification
preferences does not change lobby access. The separate **Let friends invite
me when I’m online on Discord** control applies only when away from the app.
It defaults on. Only accepted friends with both accounts linked and current
guild membership qualify for that route. A confirmed recipient's Online
status must still be fresh when the server issues the invitation. Friend
requests also verify the linked requester. In-app hosts need only the
normal rights to invite an available player.

### Optional availability on Discord

To enable Discord status, obtain approval for the bot's [Presence Intent](https://docs.discord.com/developers/events/gateway#privileged-intents)
in the Developer Portal first. This is a separate privileged bot feature.
Keep it off until approved. It requires no change to sign-in scopes. Keep
Server Members and Message Content off. After separate authorization, use
`MTG_DISCORD_PRESENCE=1` with the bot credential and guild ID on one
active instance. It uses GUILDS and GUILD_PRESENCES and requests
[presence for specific linked friends](https://docs.discord.com/developers/events/gateway-events#request-guild-members).
The server discards unknown, stale, invisible, idle and Do Not Disturb states.
A person unavailable on both services is absent from the picker. A stale
picker submission is refused. Test turning off Discord availability and
notifications independently, including while an invitation is pending.

Links with `#/invitations/<id>` or `#/friend-requests/<id>` open the same
recipient-bound prompt as the Inbox. A link cannot admit someone or accept
on their behalf. Use a different profile to verify that copied links do
not confer access. A recipient must approve the action in the app.

Transient errors before creation share the bot cooldown. Retry up to five
attempts within two minutes, respecting Retry-After and the notice deadline.
The worker reserves the irreversible creation before sending it. A timeout
after reservation can leave an empty thread or a missed notice. The worker
does not create another thread for that event. A lost creation response
cannot be tracked without a thread ID. The in-game Inbox remains available.

## Lifecycle and tests

The application saves the returned thread, parent, creator, event identity
and deadline before adding the recipient. The worker checks pending notices
after restarts. Once a request is answered, withdrawn or expires, or the
underlying invitation ceases to be valid, the worker verifies the original
private thread and archives it. The earlier of seven days (configurable)
and application expiry is the latest scheduled cleanup time. Processing can
lag while the server is offline or rate limited. An invalid deadline setting
uses the default. Changing it affects future notices. This process never
changes a friend request, grants a seat or deletes a thread.

Discord's inactivity timer is independent. An archived thread may remain
readable and can reopen. The app does not lock it or continuously rearchive
it. A locked thread, permission refusal, or mismatched creator can prevent
cleanup. See [Discord's editing and deletion rules](https://docs.discord.com/developers/topics/threads#editing-deleting-threads).
Leave deletion disabled. It would require additional permission.

Exercise the mocked tests in `tests/test_discord_invites.py`,
`tests/test_discord_invite_sender.py`, `tests/test_discord_private_threads.py`
and `tests/test_discord_notice_lifecycle.py`. Verify the browser settings
and recipient-only routes in `web/tests/discord-invites.spec.ts`.
Before a separately authorized live check, use an isolated app instance
with test accounts only. Confirm a non-invited ordinary observer sees no
notice and cannot act on the copied link. Check a muted recipient, one of
each notice type, distinct thread IDs, the parent channel, and archiving.
Keep production delivery disabled throughout a controlled trial.

## Windows service credentials

A separately approved and protected Windows launcher may call
`server.discord_windows.configure_live()` before starting the game. The
service login must have the generic credential `NullPriority_Discord_Bot`
with username `bot`. Leave Discord environment settings unset on this route.
The existing bot token stays in the server process. The launcher must
keep delivery off if the credential is unavailable. Presence requires a
separate approval and remains off by default. Never enter a token in chat,
a command line, a settings file or a browser build.

The isolated test launcher instead calls `configure_test(settings, recipient)`
using the test origin and a separate test store. Its credential name is
`NullPriority_Discord_PrivateTest`. Only the verified recipient can receive
test notices. No Windows credential is accessed on import.

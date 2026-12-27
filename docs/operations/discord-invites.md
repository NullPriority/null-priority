---
title: "Discord membership and game invitations"
status: "current"
authoritative_source: "server/room_presence.py, server/discord_invites.py and server/discord_invite_sender.py"
verified: "2026-12-27"
audience: "server operators"
maintenance: "hand-maintained"
---

# Configure Discord membership and game invitations

Use the installed Null Priority bot with **View Channel** and **Send Messages**
in **#looking-for-game**. Keep privileged gateway intents off. The worker
uses the REST API and the existing [Discord sign-in](../architecture/server-runtime.md#optional-discord-sign-in)
identity with the `identify` scope. It needs no additional user permissions.

Configure the game server's private runtime environment. Never put these values
in a browser build, a tracked file or a screenshot.

| Variable | Value |
| --- | --- |
| `MTG_DISCORD_BOT_TOKEN` | Existing bot credential from the server's secret store |
| `MTG_DISCORD_GUILD_ID` | Numeric ID copied from the Null Priority **server** for membership checks |
| `MTG_DISCORD_CHANNEL_ID` | Numeric ID copied from Null Priority's **#looking-for-game** channel |
| `MTG_DISCORD_LOBBY_URL` | Trusted public HTTPS site origin, for example `https://nullpriority.com` |

Verify the server ID, channel ID and origin before activation. In Discord
with Developer Mode enabled, use **Copy Server ID** on Null Priority for
the guild and **Copy Channel ID** on **#looking-for-game** for the channel.
The bot cannot infer either from a name. Changes take effect at server startup.

Membership checks use just the server ID and bot token. They look up one
linked Discord identity with `GET /guilds/{guild}/members/{user}` on API v10.
No member list, new permissions, privileged intent or additional OAuth scope
is needed. A verified member suppresses the join prompt. Only an explicit
Unknown Member response (HTTP 404, Discord code 10007) establishes absence.
Missing configuration, access errors, timeouts and other inconclusive replies
hide the join prompt. The server caches answers in memory for up to 30 seconds
and transient failures for five seconds. Membership checks and invitations
share one bot cooldown. Linking Discord does not opt a player into mentions.

Notification delivery separately requires the bot token, channel ID and
lobby origin. Missing or malformed delivery settings disable new posts.
Use the synthetic tests in `tests/test_discord_invites.py` and
`tests/test_discord_invite_sender.py` to verify behavior without contacting Discord.

A linked player can opt in under **Account settings**. The separate lobby
availability switch controls who can be invited. A new seat or watch invitation
queues a public mention and a link to the invited player's inbox. The channel
can see the mention and link. The link contains no room credentials. It grants
no access and requires the invited account to accept before the five-minute
deadline. Server membership, channel access and personal Discord notification
settings may prevent a player from seeing a post.

The worker rechecks consent, identity and the private inbox before sending.
It spaces successful posts for a recipient by 30 seconds, honors Discord's
cooldown across the channel and retries transient failures up to five total
attempts within two minutes of the first attempt. Delivery is best effort.
Discord checks a stable nonce for recent duplicate posts. A timeout can still
leave delivery uncertain. Opting out cancels queued work but cannot recall an
in-flight request or delete earlier posts. Game invitations work independently
of message delivery.

## Optional private threads

Leave `MTG_DISCORD_PRIVATE_THREADS` unset to disable this delivery path.
With `1`, the configured text channel serves as the parent for one new
private, non-invitable thread per eligible notification. The bot needs
access to the parent, permission to create private threads and permission
to send messages in threads. The recipient needs access to the parent.
The application never changes grants. Discord moderators with Manage Threads
can view private threads. There is no direct message or public fallback.

Offline invitations require the linked recipient to opt in. Friend request
notifications require the recipient's separate opt-in. The worker checks
both guild memberships and validates the active inbox entry before delivery.
It reserves creation durably before requesting a thread. A timeout after
reservation can leave an empty thread or a missed notification. The worker
does not create another thread for that event. Check the in-game inbox.

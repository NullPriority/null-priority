---
title: "Visibility and projection"
status: "current"
authoritative_source: "StateProjector, protocol schemas, public-log filtering, and privacy tests"
verified: "2026-08-25"
audience: "client, server, pilot, and security contributors"
maintenance: "hand-maintained"
---

# Visibility and projection

Authoritative state is never a client payload. `StateProjector` derives a full
view for one transport-authenticated principal; delta delivery compares only
projected views. A checkpoint may contain every hidden zone and pending rules
fact, so access to the record is categorically different from client
observation.

## Principal views

- A player sees their legally known private cards and choices plus public game
  information and their current capability.
- An opponent sees public objects and counts unless a rule explicitly makes
  private information known to that seat.
- A spectator sees the public table and public history with no decision or
  command capability.
- A coordinator receives only the bounded public/control context needed for
  lifecycle or scoped rules work.
- An analyst is an out-of-band postgame role and does not share a live client
  route.

Authentication fixes the principal before projection. Request content cannot
promote a spectator, select another seat, or request an analyst view.

During a delegated priority decision, the controlling principal receives the
controlled player's ordinary priority actions. The controlled player's own
principal receives a capability for their own concession in that window. The
concession-only capability exposes the confirmation form. The offer catalog
and command authorization enforce the same scope, including after restore.

A live turn controller can see the controlled player's available information
throughout the active control window, including during other players' priority.
When the controller leaves the game, the controlled pilot regains their own
decisions and the former controller loses both delegated actions and private
visibility. Reissued capabilities use the same live controller check. A compensated
turn-control effect binds to the affected player's next turn they actually
take. The newest live grant controls their decisions through cleanup, while
each compensated grant schedules its own extra turn through the normal
queue. A compensation turn begins with its own ordinary decision scope.

## Projection invariants

Action explanations obey the same hidden-library boundary as card views. A top
library land receives an explanation only when that seat already knows the
card or a current library-top visibility grant applies. A land face, library
ownership or unavailable play permission alone does not reveal its reference.
Explanations remain descriptive and never grant a playable action.

Persistent hand visibility uses the existing trusted action-permission collector.
Its typed all-player or source-opponent scope is evaluated from current phased-in
battlefield sources, controllers, faces and abilities. Projected known hands,
choice-query knowledge and card inspection consume this same authority. The
grant applies to newly arrived hand cards and ends when its source ceases to
apply; it does not alter remembered reveal or private-inspection facts. Public
hands use the existing card view and known-hand field, including for spectators,
and do not expose library order or another player's decision capability.

The fixed-mana Miracle boundary derives its source-specific hand disclosure from
the exact hand incarnation and original live or pending trigger. A copied
trigger does not extend that original disclosure. Projection also exposes the
currently revealed card to spectators, while the original drawer alone receives
the preceding private reveal choice. Ending the original scope does not change
another reveal or erase remembered knowledge.

- Projection occurs before transport serialization, hashing, or patch
  generation.
- Raw capabilities, physical card IDs, incarnation/timestamp internals,
  authoritative continuations, hidden event details, private provider memory,
  and analyst artifacts do not enter another principal's view.
- Reconnect begins with a full projection and independent connection cursor.
- A delta applies only to its exact projected base hash.
- Private choice candidates appear only in the chooser's decision form.
  Library card previews preserve the offered order across replay and reconnect.
- A public hand reveal marks every current card in that hand known to all live
  seats, while a look at a hand marks those identities known only to the
  resolving controller. The resulting selection form remains controller-only
  in both cases.
- A face-down card in exile is visible to seats with an explicit look or
  reveal grant. For face-down objects in other public zones, the controller
  and any explicitly authorized seats can see the identity.
  Without a look or reveal grant, the exiled identity and its movement history
  remain redacted in player and spectator views.
- Public exile is projected as a stable unordered set for live principals.
  Its presentation order is independent of the order cards left a hidden
  library; graveyard order remains authoritative because rules can use it.
- Public fields such as battlefield objects, commander damage, terminal result,
  and lifecycle status are consistent across permitted principals.

## Public history and images

Live event tails are bounded transport context. Complete public history is read
through the game actor and filtered with spectator visibility. The response
contains a fixed compact event shape; raw event details, checkpoints,
capabilities, record paths, private draws/searches, and analyst files are never
returned.

`quorune.permissions.is_public_visibility` defines the public audience for journal
events and their stack sources. An empty audience, an explicit spectator
scope, or an audience containing every table seat is public. A proper subset
of seats remains private. Live `StateProjector.event_page` uses the table seats
in current state. Saved `server.replay_chapters._public_events` gets the seats
from the record manifest, validates the raw audience, and uses only events
bound to a recorded command. See
[test_replay_chapters.py](../../tests/test_replay_chapters.py) for saved chapter
filtering and reuse, and [test_server_app.py](../../tests/test_server_app.py)
for the live spectator log and restart.

Projected cards carry only the short identity needed for presentation. An
ambiguous or unresolved short Oracle key receives a definition row containing
only the key.
This clears any cached definition for that key on the client. Catalog
ambiguity is independent of deck contents and visibility. The same-origin
image route resolves short identities against local metadata. Because opposing
hidden cards never enter a view, they also never enter another seat's DOM or
image-request working set.

Artwork warming uses frozen deck definitions before shuffling. The server
can populate its own image cache for all ready seats. A browser can receive
originals for a list it submitted and local bot decks that viewer supplied
while hosting. Spectators who did not supply those lists have no such access.
Public-source availability is rechecked. A coordinator or analyst has no
additional artwork permission through these endpoints. A warm image never
changes a game observation or exposes a library position to a pilot.

## Extension rule

Every new state field, choice, event, zone, semantic node, protocol schema, or
server endpoint must declare visibility for owner, controller, opponent,
spectator, coordinator, and analyst contexts. Add positive and negative tests
for full projection, delta projection, reconnect, public history, persistence,
and malformed/forged identity where applicable.

Do not solve a client feature by exposing a checkpoint, broadening analyst
access, returning raw event details, or copying private information into a
public substitute field. See the [privacy testing guide](../testing/privacy.md),
[protocol reference](../reference/protocol.md), and
[threat model](../THREAT_MODEL.md).

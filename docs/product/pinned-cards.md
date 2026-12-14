---
title: "Pinned cards and queued responses"
status: "target"
authoritative_source: "Proposed Null Priority browser experience and engine integration, subject to review"
verified: "2026-12-14"
audience: "Browser and rules contributors"
maintenance: "hand-maintained"
---

# Pinned cards and queued responses

**Design for review.** The [browser guide](browser.md) describes the current product.
This proposal replaces Meridian's separate ability picker with the live card itself.
The player reads in the viewer, prepares an action in the bottom right, and commits
only with an explicit action. A queue reserves a chance to respond. It never plays
a spell, taps a permanent, or spends a resource on the player's behalf.

## What the player sees

Hover or focus previews a card. Click, tap, or press Enter on a permanent to pin
that exact object. Hovering across the board leaves the pin in place. Selecting a
different permanent replaces the pin. Escape or Unpin restores preview and returns
focus to the source when available. During targeting, payment, or combat selection,
board clicks retain their current meaning. An explicit Inspect control still pins.

Build one responsive card from visible data for creatures, planeswalkers, lands,
artifacts, enchantments, tokens, and other card types. Reuse the same reader for
hand cards and read-only inspection. Show the name, mana cost, art when available,
type line, complete current rules in order, and applicable live stats, counters,
loyalty and changes. Keep passive text, triggers, restrictions, continuation lines,
and mode bullets in place. Printed text is a separately labeled reference when
authorized. It never supplies action controls. A scan alone cannot show live changes.
In card-only mode, pinning opens the constructed face with readable rules without
changing the saved preference. Allow scrolling with a sticky title and visible focus.

Illustrative card and action corner at desktop width, with the middle row focused.

~~~text
┌─ Pinned ──────────────────────┐       ┌─ Bottom right ───────────────────┐
│ Vale Archivist       {2}{U}   │       │ Vale Archivist  ·  Activate       │
│ [art]             Planeswalker│       │ −2 loyalty   4 → 2               │
│ Whenever you draw your second │       │ Return target creature to its    │
│ card each turn, gain 1 life.  │       │ owner's hand.                    │
│ +1   Scry 1.                  │       │ Choose a creature   0 of 1       │
│▸−2   Return target creature to│       │ [Show list]                      │
│      its owner's hand.        │       │ [Cancel]    [Activate, disabled] │
│ −7   Draw seven cards. Locked │       └──────────────────────────────────┘
│ Loyalty 4             [Unpin] │
└───────────────────────────────┘
~~~

Render each activation as one inline control including its full cost and effect.
Use loyalty badges, mana symbols and tap icons with spoken names. Hover or focus
highlights the whole block and shows its current price, source of a grant and any
safe reason for unavailability. No action on hover. Distinguish **Available**,
**Queue**, **Unavailable**, and **Read only** with text and shape. Keep unavailable
rows focusable for explanations. Touch shows the same details on selection.
Use Enter or Space to select, announce updates, and keep Escape scoped to the
innermost choice. Compact screens use the same reader above a bottom sheet that
can minimize during targeting. A detached viewer forwards selections to the main
controller, which rechecks the current projection. It holds no independent draft.

## From selection to commitment

- **Ordinary activation.** Select the row to open the existing bottom-right action
  area. Keep source, cost, effect, and current step visible. Show modified costs,
  loyalty changes, modes, X, targets, payments, sacrifices and other choices as
  applicable, driven by the issued form. Highlight eligible objects and offer a
  list. Review the complete payment and target summary before **Activate**.
  Cancel discards unsubmitted choices. Clearly distinguish any already submitted
  payment actions. Cancel cannot roll those back.
- **Simple mana.** The permanent click always pins. Only an explicit mana row
  click can use the fast path, and only for a current, unambiguous, engine-approved
  tap for fixed mana with no other consequence, choice or extra cost. Route every
  other case through the corner, including a mana ability that sacrifices its
  source. Preserve dedicated mana selection inside an existing payment flow.
- **No priority.** Selecting an eligible ability or choosing Cast on an eligible
  hand card opens a preview with **Queue for next legal priority** and **Cancel**.
  The preview offers no commitment. Show a tentative visible target only if the
  server supports that preview. Otherwise ask for targets when priority arrives.
  The player can inspect other cards without losing the queue.

~~~text
Opponent has priority        Your priority                  After review
┌────────────────────────┐   ┌─────────────────────────┐    ┌─────────────────────┐
│ Queued · until turn end│   │ Ready · review removal  │    │ Removal spell {1}{B}│
│ Removal spell   {1}{B} │ → │ Stack changed since pin │ →  │ Target · Wolf #2    │
│ Intended · Wolf #2     │   │ [Review] [Cancel queue] │    │ [Cancel] [Cast]     │
│ [Cancel queue]         │   └─────────────────────────┘    └─────────────────────┘
└────────────────────────┘
~~~

If the Wolf leaves and returns, the new Wolf needs a new selection. If the
spell still has legal targets, pause for **Choose another target** or **Cancel**.
If the source leaves, loses the ability or changes controller, clear the intent
and say why when visible. Never silently switch to an identical card or ability.
An activation queued this way always goes through review, including simple mana.

## How a rules paragraph finds its activation

[Inline activations](../../web/src/table/inspection/InlineActivation.tsx) associate
a descriptor with a current offer by ability ID and source. The full Oracle line
controls placement only. [GameSessionHost](../../web/src/GameSessionHost.tsx)
routes the selection through the existing command owner and form renderer.
[Private activation explanations](../../quorune/rules/action_explanations.py)
use the same read-only proposal checks as the legal action catalog.

Proposed fields below describe a versioned projection extension. They are design
names and carry no authority to act.

| Owner | Proposed data and invariant |
| --- | --- |
| Semantic compiler | For each pinned face, emit ordered rules blocks with an exact source range, cost and effect ranges, continuation ranges, and semantic ability ID where proven. Validate against the pinned Oracle digest before slicing. Preserve original Unicode and line breaks. |
| Live rules evaluation | Bind each surviving ability to the current object incarnation, face, semantic ID and distinct grant or copy occurrence. Assign an opaque per-view ability reference stable across ordinary revisions. Revoke it on removal or replacement. |
| Inspection projection | Emit ordered visible blocks with text runs, kind, optional ability reference, provenance label, availability and safe explanation. Include an optional private queue candidate reference for eligible actions. |
| Current decision | Each issued activation offer carries the same source and ability references plus its current cost summary and form. Multiple variants of one ability open a labeled choice in the corner. An empty offer list never authorizes activation. |
| Queue service | A private intent identifies the source incarnation, cast face or ability reference, optional visible target hints, expiration boundary and intent revision. Store no saved command, payment plan or capability. |

Start in the [activation catalog](../../quorune/compiler/activated_ability_catalog.py)
and [compiled descriptors](../../quorune/compiled_activated_abilities.py). Use
face and program provenance to bind source ranges during compilation. A line
number alone cannot distinguish two activations on one line. Slice on the server
and send text runs to avoid browser indexing differences. Quoted grants, reminder
text, colons, identical costs and duplicate effects must never create bindings by
heuristic. Where no exact binding exists, show readable text and separately list
any verified live offers **inside the viewer** under "Other available actions".
Do not infer a queue candidate from prose.

Extend [card inspection](../../quorune/card_inspection_projection.py) after
effective characteristics are evaluated. A granted activation has its own block
and visible attribution. After a wipe, only surviving or later grants can act.
A prohibition keeps the text with an unavailable reason. A changed cost preserves
the printed wording and displays the actual offered price beside it. Recompute
on copies, face changes, control changes and layer updates. Respect override and
unavailable text modes from [visible card rules](../../web/src/table/inspection/visibleCardRules.ts).
If current text cannot be reconstructed reliably, label it unavailable and keep
verified offers separate. On visibility loss purge prior text, art and bindings
from both windows. Spectators see only public inspection. Never expose hidden
face details, private target options, or the existence of another seat's queue.

## Priority and cancellation contract

Recommend **one private intent per seat, expiring at turn end** for the first
release. Replacing it requires explicit confirmation. Accept only engine-supported
cast or activation candidates that can be planned from the authorized view.
Include instant-speed removal and activated abilities. Let the rules owner decide
timing, including flash permissions and loyalty restrictions. A queue cannot
manufacture a priority window or interrupt resolution.

1. **Requesting.** Authenticate the seat and serialize create, replace and cancel
   with match decisions. Use idempotent request IDs, expected intent revision and
   the observed game boundary. Acknowledge the actual effective boundary. Display
   "Requesting stop" until accepted. If priority already arrived, inspect the live
   decision immediately. Never claim a stop for a window already passed.
2. **Waiting.** The server checks the intent against fresh offers before any
   automatic pass at that seat's priority. A matching offer suspends yields and
   auto-pass on server and client before delivery. Suppress stale client passes
   using the decision and policy revision. Existing [hold receipts](../../web/src/table/session/priorityHoldPolicy.ts)
   cover empty windows only. This needs a distinct server contract and integration
   with every enabled priority owner. Keep normal meaningful-action stops intact.
   If temporarily illegal, keep waiting within the stated lifetime and show a
   safe reason. Do not pass an unrelated decision on the player's behalf.
3. **Ready.** Hold the current decision for review. A changed stack, price or
   target requires visible review. Rebuild from the latest scoped offer and
   validate every choice. Clear incompatible values. On submission the match
   rechecks authority, timing, cost and targets transactionally. A stale rejection
   refreshes the view without automatic retry. Consume the intent on success.
4. **Canceled or expired.** Cancel remains visible while waiting or ready. If
   acceptance races cancellation, reconcile by request ID and revision. Acknowledge
   removal before showing it gone. Canceling a ready action leaves priority with
   the player for an explicit next choice. Passing while ready explicitly clears
   the intent. Restore prior automation for subsequent decisions. Expire on turn
   end, game end, or permanent invalidation. Reconnect and other tabs reconcile
   with the seat's current state. Apply normal match timeout rules.

Keep intent metadata outside public history and gameplay hashes. Journal actual
game decisions through the existing replay path. Ensure recovery restores or
explicitly clears pending holds before resuming automation. If the server cannot
guarantee a stop, disable queuing with an explanation. A local reminder alone
cannot protect a window.

## Delivery and review gates

1. **Read and bind.** Prototype the shared [viewer](../../web/src/TableCardViewer.tsx)
   with static fixtures. Test full text round trips, repeated costs and effects,
   Unicode, multiline modes, split faces, tokens, quoted grants, copied abilities,
   wipe then grant, and missing provenance. Verify a single reference reaches
   only its intended offer. Compare each seat's projection and spectator output.
2. **Act now.** Connect the viewer to [public drafts](../../web/src/PublicActionDraft.tsx)
   and existing payment and confirmation paths. Headless tests cover single and
   multiple abilities, loyalty X, modified costs, simple mana, sacrifice, keyboard,
   compact touch, detached viewer, grouped permanents, combat and targeting.
   Assert zero commands on pin, hover and ordinary row selection. Retire the
   flyout after parity and fallback tests pass.
3. **Queue safely.** Enable only with negotiated server support. Simulate queued
   removal and a granted activation through multiplayer priority, auto-pass,
   temporary illegality, a lost target, a returning source, cancellation races,
   stale tabs, reconnect, expiration and rollback. Assert the first eligible
   window stops, no default target is substituted, one explicit confirmation
   yields one command, and replay hashes agree. Check private metadata never
   appears in public events or another seat's response.

Review the single-slot limit, turn-end expiration and explicit mana-row shortcut
in playtests. Measure accidental activations, missed response windows and time
to find an ability on a dense card before expanding the queue.

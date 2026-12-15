---
title: "Browser instructions"
status: "current"
authoritative_source: "scoped browser contribution and verification policy"
verified: "2026-12-01"
audience: "coding agents"
maintenance: "hand-maintained"
---

# Browser instructions

Use the [browser guide](../docs/product/browser.md) and
[protocol reference](../docs/reference/protocol.md) for user-visible behavior.
The UI renders principal-scoped state and submits existing server-issued
actions. Read [visibility](../docs/architecture/visibility.md) before changing
hidden information, reconnect, or replay presentation.

Every visible browser is user-owned. Run automated checks in isolated
headless Playwright contexts. Keep Vite `open: false` and HTML reporters
at `open: "never"`. Probe HTTP endpoints with a CLI client and stop helper
processes after checks.

## Null Priority narration

Use the same narrator for gameplay lessons and demo voiceovers. The approved ElevenCreative voice is **Melanie - Soothing Bedtime Storyteller** (voice ID `D0obDczYiGCSgZpNN4XU`), with ElevenLabs `eleven_v4`. Verify the exact ID in the English voice list before rendering. Several voices share the first name. If unavailable, ask before substituting.

Match the British delivery in `web/public/meridian-audio/guide/inspect.mp3` and `web/public/meridian-audio/guide/tap.mp3`. Start with the existing “Welcome to Null Priority” recording when a demo needs an introduction. Keep the tone warm, quietly magical and engaged. Use natural emphasis on the choice or result. Keep directions short, with pauses for the player. Avoid whispered delivery, a singsong cadence and trailer-announcer intensity.

Use sparse v4 cues such as `[warmly]`, `[guiding]` or `[brightly]`. Keep each sentence useful on its own. For a short demo, record the approved lines together in one take, then separate them at the pauses. Keep clean voice stems, check the word boundaries and match the existing volume. Time highlights to the spoken words. Never speak the internal UI codename. Identify AI narration in the credits.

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

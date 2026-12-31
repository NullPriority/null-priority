---
version: "0.1.2"
level: auto
processes:
  design: copilot
  implementation: auto
  testing: auto
  documentation: auto
  review: auto
  deployment: copilot
---

# AI use in Null Priority

This declaration follows [AI-DECLARATION.md v0.1.2](https://ai-declaration.md/en/0.1.2/).

## Notes

The maintainer sets product goals, defines how the game should behave,
playtests changes, and decides what ships.

OpenAI Codex agents can take a feature or bug report through implementation,
testing, and documentation. This includes work on the rules engine, server,
and browser client. Separate agents also review changes, reproduce failures,
and check fixes. The maintainer authorizes publication and live releases.

Some game audio uses Suno for music and ElevenLabs for narration and sound
effects.

The levels describe how independently AI can work on a task. They do not
measure the percentage of code written by AI or imply that a person has
reviewed every change.

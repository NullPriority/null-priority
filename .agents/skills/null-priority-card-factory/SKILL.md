---
name: null-priority-card-factory
description: Start, refill, verify or pause continuous Null Priority card implementation. Use for overnight card runs, recovery, or measured throughput tuning.
---

# Null Priority card factory

Maximize net newly accepted Oracle IDs per elapsed hour. The main chat coordinates. Preparation alone authorizes no card changes, tests or publication.

1. Read the [operator procedure](references/operator.md), check `status` and reconcile current work before dispatch. Reuse the verified Machine selection, controller lease, clocks, seals, snapshots and worker pins. A paused run stays paused until the user authorizes more intake.
2. **Fill the first qualified author lane immediately.** Start remaining lanes as their own packets become ready. Print [effective roles and limits](references/roles.md). A target of 16 children means ten authors initially. Count only observed productive turns, separately from support and reservations.
3. **Refill before routine coordinator work.** Run a dispatch pass after every completion, acknowledgement, failure, unblock or capacity change. Act on approved requests as they arrive. Never leave an admitted action in an unread file. A queued message does not wake a finished worker. Verify native starts and signed scoped progress.
4. Follow the [overnight operating loop](references/overnight.md) for cold start, queue preparation, bounded waits, memory pressure and recovery. Keep only a bounded successor behind a frozen candidate. Give shared prerequisites a single owner and keep independent authors moving.
5. Follow the [consolidation workflow](../null-priority-card-family-consolidation/SKILL.md) and [acceptance contract](../null-priority-card-throughput/references/acceptance.md). Keep verification, independent review and publication separate. Never count a screen, registration or a private commit as acceptance.
6. Report [hourly deltas](../null-priority-card-throughput/references/throughput-tuning.md#measure-and-act), actual unused capacity, first-pass failures and net gains from the original clocks. On a stop request, pause new intake, preserve in-flight work and leave a verified private handoff.

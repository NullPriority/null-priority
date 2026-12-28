import { useMemo, useState } from "react";
import { actionTitle } from "../../tablePresentation";
import { AdaptiveDecisionSurface } from "../../AdaptiveDecisionSurface";
import { ContextualDecision } from "../../ContextualDecision";
import type { CommandEnvelope } from "../../generated/protocol";
import { OutcomeTray } from "../../OutcomeTray";
import { useDecisionInteraction } from "../../useDecisionInteraction";
import { fixtures, projectFixture, sizes, type Fixture, type Phase } from "./interactionFixtures";
import "../meridianFrame.module.css";
import styles from "./interactionLab.module.css";

export function Sample({ id, phase, spectator, reduced, size, project = projectFixture, formOnly, title }: {
  project?: typeof projectFixture; formOnly?: boolean; title?: string;
  size: typeof sizes[number];
  id: Fixture; phase: Phase; spectator: boolean; reduced: boolean;
}) {
  const [notice, setNotice] = useState("");
  const [attempts, setAttempts] = useState<CommandEnvelope[]>([]);
  const [accepted, setAccepted] = useState(false);
  const { view, results, labelFor } = useMemo(() => project(id, phase, spectator, size), [id, phase, spectator, size, project]);
  const interaction = useDecisionInteraction({
    view, enabled: !!view.decision && !accepted, gameId: "local-preview", onNotice: setNotice,
    command: async (_, envelope) => {
      setAttempts(previous => [...previous, structuredClone(envelope)]);
      if (!attempts.length && phase === "Reconnect") throw new Error("Simulated disconnect");
      const ok = phase !== "Rejected";
      setAccepted(ok);
      return { receipt: {
        ok, code: ok ? "ok" : "invalid_choice", summary: ok ? "Accepted" : "Choice rejected. Review and try again.",
        game_id: envelope.game_id, decision_id: envelope.decision_id, command_id: envelope.command_id,
        state_revision: view.viewRevision, state_changed: false, event_ids: [], replayed: phase === "Reconnect",
      } };
    },
  });
  const decision = view.decision;
  return <>
    <div className={`game-shell ${styles.stage}`} data-tabletop="" data-testid="lab-stage">
      {results.length ? <OutcomeTray results={results} reducedMotion={reduced} catchUp={phase === "Reconnect"} /> :
        interaction.pendingRetry ? <div role="alert">Connection lost. Acceptance unknown.{" "}
          <button onClick={interaction.retry}>Retry original command</button>
        </div> :
        decision && !accepted ? <AdaptiveDecisionSurface meridian decisionKey={decision.id} mode="choice" label={title ?? fixtures[id]}>
          {presentation => <section className="decision-panel" data-testid="decision-panel">
            {decision.legal_actions[0]?.form ? <ContextualDecision autoPass={false} view={view} action={decision.legal_actions[0]} presentation={presentation}
              disabled={interaction.submitting} submitting={interaction.submitting} labelFor={labelFor}
              onInspect={() => undefined} onSubmit={interaction.act} /> :
              decision.legal_actions.map(action => <button key={action.id} disabled={interaction.submitting}
                onClick={() => interaction.act(action)}>{actionTitle(action)}</button>)}
          </section>}
        </AdaptiveDecisionSurface> :
        <p role="status">{phase === "Empty" ? "No decision or result in this snapshot." :
          phase === "Waiting" || (id === "secret" && accepted) ? "Waiting for the remaining players." :
          accepted || phase === "Completed" ? "Decision complete." : "Watching the table. No decision for this viewer."}</p>}
      {notice && <p role="alert">{notice}</p>}
    </div>
    {!formOnly && <aside className={styles.inspector}>
      <h2>{results.length ? "Result identity" : "Command preview"}</h2>
      {decision && <p>{view.principal} · revision {view.viewRevision}<br/>{String(decision.ctx.operation)}</p>}
      {results.length ? <p>Revision {results[0].revision} · {results.length} {results.length === 1 ? "event" : "events"}<br/>
        Groups · {[...new Set(results.map(result => result.group))].join(", ")}</p> :
        !attempts.length ? <p>{decision ? "Confirm a choice to inspect the local envelope." : "No command issued."}</p> :
        attempts.map((attempt, i) => <details key={i} open={i === attempts.length - 1}>
          <summary>Attempt {i + 1}</summary>
          <pre>{JSON.stringify(attempt, null, 2)}</pre>
        </details>)}
    </aside>}
  </>;
}

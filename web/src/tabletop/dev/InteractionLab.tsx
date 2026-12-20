import { useMemo, useState } from "react";
import { InteractionCatalogue } from "./InteractionCatalogue";
import { AdaptiveDecisionSurface } from "../../AdaptiveDecisionSurface";
import { ContextualDecision } from "../../ContextualDecision";
import type { CommandEnvelope } from "../../generated/protocol";
import { OutcomeTray } from "../../OutcomeTray";
import { useDecisionInteraction } from "../../useDecisionInteraction";
import { adjustable, fixtures, phases, projectFixture, sizes, type Fixture, type Phase } from "./interactionFixtures";
import "../meridianFrame.module.css";
import styles from "./interactionLab.module.css";

function Sample({ id, phase, spectator, reduced, size }: {
  size: typeof sizes[number];
  id: Fixture; phase: Phase; spectator: boolean; reduced: boolean;
}) {
  const [notice, setNotice] = useState("");
  const [attempts, setAttempts] = useState<CommandEnvelope[]>([]);
  const [accepted, setAccepted] = useState(false);
  const { view, results, labelFor } = useMemo(() => projectFixture(id, phase, spectator, size), [id, phase, spectator, size]);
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
        decision && !accepted ? <AdaptiveDecisionSurface meridian decisionKey={decision.id} mode="choice" label={fixtures[id]}>
          {presentation => <section className="decision-panel" data-testid="decision-panel">
            <ContextualDecision autoPass={false} view={view} action={decision.legal_actions[0]} presentation={presentation}
              disabled={interaction.submitting} submitting={interaction.submitting} labelFor={labelFor}
              onInspect={() => undefined} onSubmit={interaction.act} />
          </section>}
        </AdaptiveDecisionSurface> :
        <p role="status">{phase === "Empty" ? "No decision or result in this snapshot." :
          phase === "Waiting" || (id === "secret" && accepted) ? "Waiting for the remaining players." :
          accepted || phase === "Completed" ? "Decision complete." : "Watching the table. No decision for this viewer."}</p>}
      {notice && <p role="alert">{notice}</p>}
    </div>
    <aside className={styles.inspector}>
      <h2>{results.length ? "Result identity" : "Command preview"}</h2>
      {decision && <p>{view.principal} · revision {view.viewRevision}<br/>{String(decision.ctx.operation)}</p>}
      {results.length ? <p>Revision {results[0].revision} · {results.length} {results.length === 1 ? "event" : "events"}<br/>
        Groups · {[...new Set(results.map(result => result.group))].join(", ")}</p> :
        !attempts.length ? <p>{decision ? "Confirm a choice to inspect the local envelope." : "No command issued."}</p> :
        attempts.map((attempt, i) => <details key={i} open={i === attempts.length - 1}>
          <summary>Attempt {i + 1}</summary>
          <pre>{JSON.stringify(attempt, null, 2)}</pre>
        </details>)}
    </aside>
  </>;
}

export default function InteractionLab() {
  const [id, select] = useState<Fixture>("targets");
  const [phase, change] = useState<Phase>("Normal");
  const [viewer, perspective] = useState("Actor");
  const [viewport, resize] = useState("Fit");
  const [motion, animate] = useState("System");
  const [size, setSize] = useState<typeof sizes[number]>(65);
  const [nonce, reset] = useState(0);
  return <main className={styles.lab}>
    <header><div><small>Null Priority · Development</small>
      <h1>Interaction lab</h1></div>
      <p>Synthetic snapshots · No network commands</p>
      <InteractionCatalogue load={fixture => {
        select(fixture); perspective("Actor"); change("Normal"); reset(previous => previous + 1);
      }} />
    </header>
    <div className={styles.controls}>
      <label>Fixture<select value={id} onChange={event => select(event.target.value as Fixture)}>
        {Object.entries(fixtures).map(([key, title]) => <option key={key} value={key}>{title}</option>)}
      </select></label>
      <label>Lifecycle<select value={phase} onChange={event => change(event.target.value as Phase)}>
        {phases.map(item => <option key={item}>{item}</option>)}
      </select></label>
      {phase === "Overflow" && adjustable.has(id) && <label>Items<select value={size}
        onChange={event => setSize(sizes[event.target.selectedIndex])}>
        {sizes.map(n => <option key={n}>{n}</option>)}
      </select></label>}
      <label>Perspective<select value={viewer} onChange={event => perspective(event.target.value)}>
        <option>Actor</option><option>Spectator</option>
      </select></label>
      <label>Viewport<select value={viewport} onChange={event => resize(event.target.value)}>
        <option>Fit</option><option>Compact</option><option>Short</option>
      </select></label>
      <label>Motion<select value={motion} onChange={event => animate(event.target.value)}>
        <option>System</option><option>Reduced</option>
      </select></label>
      <button onClick={() => reset(nonce + 1)}>Reset</button>
    </div>
    <div className={styles.workspace} data-viewport={viewport}>
      <Sample key={[id, phase, viewer, nonce, size].join("/")} size={size} id={id} spectator={viewer === "Spectator"}
        phase={phase} reduced={motion === "Reduced"} />
    </div>
  </main>;
}

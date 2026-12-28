import { useState } from "react";
import { InteractionAudit } from "./InteractionAudit";
import { InteractionCatalogue } from "./InteractionCatalogue";
import { Sample } from "./InteractionSample";
import { adjustable, fixtures, phases, sizes, type Fixture, type Phase } from "./interactionFixtures";
import styles from "./interactionLab.module.css";

export default function InteractionLab() {
  if (new URLSearchParams(location.search).get("audit") === "1") return <InteractionAudit />;
  return <Lab />;
}

function Lab() {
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
      <a href="?showcase=1&lab=1&audit=1">Visual audit</a>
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

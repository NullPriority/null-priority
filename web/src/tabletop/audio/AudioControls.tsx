import { useEffect, useId, useRef, useSyncExternalStore } from "react";
import { channels, defaults, getMix, labels, preview, setMix, subscribeMix, type Channel, type Mix } from "./mix";
import styles from "./audio.module.css";

function Speaker({ quiet }: { quiet: boolean }) {
  return <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d="M3 9h4l5-4v14l-5-4H3z"/>
    <path d={quiet ? "m16 10 5 5m0-5-5 5" : "M16 8.5a5 5 0 0 1 0 7M19 5a9 9 0 0 1 0 14"}/>
  </svg>;
}
const quiet = (mix: Mix) => mix.muted || !mix.master;
function Mute({ mix }: { mix: Mix }) {
  const title = quiet(mix) ? "Unmute game audio" : "Mute game audio";
  return <button type="button" title={title} aria-label={title} onClick={() =>
    setMix(quiet(mix) ? { muted: false, master: mix.master || defaults.master } : { muted: true })}>
    <Speaker quiet={quiet(mix)}/>
  </button>;
}

function Level({ mix, channel, mini }: { mix: Mix; channel: Channel | "master"; mini?: boolean }) {
  const master = channel === "master";
  const label = master ? "Master" : labels[channel];
  const value = mix[channel];
  return <label className={styles.level}>
    {!mini && <span>{label}</span>}
    <input type="range" min={0} max={100} step={1} value={value}
      aria-label={label + " volume"} aria-valuetext={value + "%" + (master && mix.muted ? " (muted)" : "")}
      onChange={event => setMix({ [channel]: event.currentTarget.valueAsNumber, ...(master ? { muted: false } : {}) })}/>
    <span aria-hidden="true">{value}%</span>
  </label>;
}

export function MasterVolume() {
  const mix = useSyncExternalStore(subscribeMix, getMix);
  const id = useId();
  const panel = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const hover = useRef(false);
  const closing = useRef<number>(0);
  const stay = () => window.clearTimeout(closing.current);
  function position() {
    const box = trigger.current?.getBoundingClientRect();
    const node = panel.current;
    if (!box || !node) return;
    if (!box.width) { node.hidePopover(); return; }
    // Stay in the phase row if there is room. Covering the next row
    // traps the pointer over the slider when moving to a seat or the log.
    const room = node.offsetWidth + 8;
    const beside = box.left >= room || box.right + room <= innerWidth;
    const left = box.left >= room ? box.left - node.offsetWidth + 1
      : beside ? box.right - 1 : Math.max(8, Math.min(innerWidth - room, box.left + (box.width - node.offsetWidth) / 2));
    node.style.left = left + "px";
    node.style.top = Math.max(0, Math.min(innerHeight - node.offsetHeight - 8, beside ? box.top : box.bottom - 1)) + "px";
  }
  useEffect(() => {
    const resized = () => { if (panel.current?.matches(":popover-open")) position(); };
    window.addEventListener("resize", resized);
    return () => { stay(); window.removeEventListener("resize", resized); };
  }, []);
  return <div className={styles.master} data-meridian-volume data-muted={quiet(mix) || undefined}
    role="group" aria-label="Game audio" onKeyDown={e => e.stopPropagation()}
    onPointerEnter={stay}
    onPointerLeave={() => {
      stay();
      if (hover.current) closing.current = window.setTimeout(() => {
        if (hover.current && !panel.current?.matches(":hover, :focus-within")) panel.current?.hidePopover();
      }, 230);
    }}>
    <div className={styles.inline}>
      <Mute mix={mix}/><Level channel="master" mix={mix} mini/>
    </div>
    <button ref={trigger} className={styles.compact} type="button" popoverTarget={id}
      onPointerEnter={event => {
        const node = panel.current;
        if (event.pointerType !== "mouse" || event.buttons || !node || node.matches(":popover-open")) return;
        hover.current = true;
        node.showPopover();
        position();
      }}
      onClick={event => {
        if (hover.current && panel.current?.matches(":popover-open")) {
          event.preventDefault();
          hover.current = false;
          panel.current.querySelector("input")?.focus({ preventScroll: true });
        }
      }}
      aria-label={"Game volume, " + (quiet(mix) ? "muted" : mix.master + "%")}>
      <Speaker quiet={quiet(mix)}/>
    </button>
    <div ref={panel} popover="auto" id={id} className={styles.popup}
      onBeforeToggle={e => { if (e.newState === "closed") hover.current = false; }}
      onToggle={e => {
        if (e.newState !== "open") return;
        position();
        if (!hover.current) panel.current?.querySelector("input")?.focus({ preventScroll: true });
      }}>
      <Mute mix={mix}/><Level channel="master" mix={mix} mini/>
    </div>
  </div>;
}

function ResetMix({ mix }: { mix: Mix }) {
  return <button type="button" onClick={() => setMix({ ...defaults, muted: quiet(mix) })}>Reset mix</button>;
}

export function AccountAudio({ expanded = false }: { expanded?: boolean }) {
  const mix = useSyncExternalStore(subscribeMix, getMix);
  return <section className="account-audio" aria-label="Game audio">
    <h3>Game audio <span>{quiet(mix) ? "Muted" : "Saved on this device"}</span></h3>
    <div><Level channel="master" mix={mix}/><Mute mix={mix}/></div>
    <details open={expanded}>
      <summary>Music and effects</summary>
      <div className="account-channels">
        {channels.map(channel => <Level key={channel} channel={channel} mix={mix}/>)}
      </div>
      <ResetMix mix={mix}/>
    </details>
  </section>;
}

export function AudioSettings() {
  const mix = useSyncExternalStore(subscribeMix, getMix);
  return <details className={styles.settings}>
    <summary>Audio <span>{quiet(mix) ? "Muted" : mix.master + "%"}</span></summary>
    <div className={styles.bank}>
      <div><Level channel="master" mix={mix}/><Mute mix={mix}/></div>
      {channels.map(c => <Level channel={c} key={c} mix={mix}/>)}
      <section className={styles.preview} aria-label="Sound previews">
        <small>Only you hear these previews</small>
        {(["voices", "spells", "combat", "cards"] as const).map(c =>
          <button type="button" key={c} disabled={quiet(mix) || !mix[c]} aria-label={"Preview " + labels[c]}
            onClick={event => { if (event.isTrusted) preview(c); }}>
            <svg aria-hidden="true" viewBox="0 0 12 12" fill="currentColor"><path d="M2 1v10l9-5Z"/></svg>
            {labels[c]}
          </button>)}
      </section>
      <footer>
        <small>Saved on this device · Audio continues in the background</small>
        <ResetMix mix={mix}/>
      </footer>
    </div>
  </details>;
}

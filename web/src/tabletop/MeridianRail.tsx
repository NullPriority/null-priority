import { useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { cardName, CardArtworkThumbnail } from "../CardSurface";
import { ManaText } from "../ManaText";
import type { JsonValue } from "../generated/protocol";
import type { ProjectedView } from "../protocol";
import type { useLoopPlayback } from "../useLoopPlayback";
import { TableResizeHandle } from "../TableResizeHandle";
import styles from "./meridianRail.module.css";
import "./railReading.css";

// During loop playback the final inspection and activity already
// contain the outcome. Show only the proven steps reached on this clock.
export function LoopRail({ playback, source, feeder, view }: {
  playback: NonNullable<ReturnType<typeof useLoopPlayback>>;
  source?: JsonValue; feeder?: JsonValue; view: ProjectedView;
}) {
  const { volley, played, total, steps, step, lives, tokenCount, manaGain, turnGain, counterGain, millProgress } = playback;
  if (!volley) return <section className={styles.volley} aria-label="Loop sequence">
    <h2>{played === total ? "Repeats complete" : `Repeat ${played + 1} of ${total}`}</h2>
    {steps?.map((description, index) => <div key={index} aria-current={index === step ? "step" : undefined}>
      <span>{index + 1}. <ManaText text={description} /></span>
    </div>)}
    <progress aria-label="Completed repeats" value={played} max={total} />
    {[...lives].map(([seat, life]) => <div key={seat}><span>Seat {seat}</span><strong>{life} life</strong></div>)}
    {tokenCount !== undefined && <div><span>Tokens created</span><strong>{tokenCount}</strong></div>}
    {counterGain && <p>{counterGain.target} gained {played} {counterGain.counter} {played === 1 ? "counter" : "counters"}</p>}
    {manaGain && <p>Seat {manaGain.seat} gained <ManaText text={manaGain.text} /></p>}
    {turnGain && <p>Seat {turnGain.seat} {turnGain.advances ? "completed" : "queued"} {turnGain.count} extra {turnGain.count === 1 ? "turn" : "turns"}</p>}
    {millProgress && <p>Seat {millProgress.seat} · Library {millProgress.library} · Graveyard {millProgress.graveyard}</p>}
  </section>;
  const targets = new Map<string, { total: number; done: number }>();
  volley.hits.forEach(({ seat }, index) => {
    const group = targets.get(seat) ?? { total: 0, done: 0 };
    group.total++;
    if (index < played) group.done++;
    targets.set(seat, group);
  });
  const active = volley.hits[Math.max(0, played - 1)]?.seat;
  return <section className={styles.volley} aria-label="Damage sequence">
    {source && <CardArtworkThumbnail value={source} view={view} size="normal" />}
    <h2>{source ? cardName(source) : "Damage"}</h2>
    {source && feeder && <p>{cardName(feeder)} sacrifices {cardName(source)}. Undying returns it with a +1/+1 counter. Its ability deals 1 damage.</p>}
    {[...targets].map(([seat, row]) => <div key={seat} aria-current={active === seat ? "step" : undefined}>
      <span>Seat {seat}</span>
      <strong>{row.done} / {row.total}</strong>
      <progress value={row.done} max={row.total} aria-label={`Damage dealt to Seat ${seat}`} />
    </div>)}
  </section>;
}

export function MeridianRail({ viewer, activity, stack, stackDepth }: {
  viewer: ReactNode; activity: ReactNode; stack: ReactNode; stackDepth: number;
}) {
  const surface = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(0);
  const [size, setSize] = useState<number>();
  useLayoutEffect(() => {
    const node = surface.current;
    if (!node) return;
    const actions = node.closest(".game-shell")?.querySelector<HTMLElement>(":scope > .table-bottom-dock");
    const measure = () => {
      if (actions) {
        const inset = Math.max(0, node.parentElement!.getBoundingClientRect().bottom - actions.getBoundingClientRect().top);
        node.style.setProperty("--meridian-dock-height", Math.ceil(inset) + "px");
      }
      setHeight(node.clientHeight);
    };
    const resize = new ResizeObserver(measure);
    resize.observe(node);
    if (actions) resize.observe(actions);
    measure();
    return () => resize.disconnect();
  }, []);

  const available = Math.max(0, height - 8);
  const minimum = Math.min(108, Math.round(available * .28));
  const maximum = Math.max(minimum, available - Math.min(148, Math.round(available * .32)));
  // Don't resize on hover or for every spell. Reserve space for a pair
  // of wrapped rows, a medium stack, or ten compact rows on a deep stack.
  const depth = stack ? stackDepth : 0;
  const short = depth > 0 && depth <= 2;
  const auto = short ? available * .71 : depth > 2 && depth <= 5 ? available * .55 : available * .40 + 24;
  const reset = Math.max(minimum, Math.min(maximum, Math.round(auto)));
  const viewerHeight = Math.max(minimum, Math.min(maximum, size ?? reset));
  return <div className={styles.split} ref={surface} data-short-stack={short && size == null || undefined}
    data-default-split={size == null && !stack || undefined}
    style={{ "--meridian-viewer-height": viewerHeight + "px" } as CSSProperties}>
    <div className={styles.viewer} data-meridian-viewer-slot>{viewer}</div>
    <TableResizeHandle label="Resize card viewer and activity" axis="y" value={viewerHeight} minimum={minimum} maximum={maximum}
      reset={reset} property="--meridian-live-viewer-height" measureFrom="[data-meridian-viewer-slot]" onResize={next => setSize(next === reset ? undefined : next)} />
    <div id="meridian-stack-activity" tabIndex={-1} role="group" aria-label={stack ? "Stack" : "Activity"}
      className={styles.lower} data-meridian-activity-slot>
      <div hidden={Boolean(stack)}>{activity}</div>
      {stack && <div>{stack}</div>}
    </div>
  </div>;
}

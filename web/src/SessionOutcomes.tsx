import { useEffect, useMemo, useRef, useState } from "react";
import type { ProjectedView } from "./protocol";
import type { usePublicEventHistory } from "./usePublicEventHistory";
import { OutcomeTray } from "./OutcomeTray";
import { readOutcomes } from "./outcomes";
import "./session-outcomes.css";

type Props = {
  view: ProjectedView;
  history: ReturnType<typeof usePublicEventHistory>;
  motion: boolean;
  pending: boolean;
};

export function SessionOutcomes({ view, history, motion, pending }: Props) {
  const results = useMemo(() => readOutcomes(history.events, view.events), [history.events, view.events]);
  const latest = results.at(-1)?.event_id;
  const boundary = history.events.at(-1);
  const oldest = useMemo(() => boundary && readOutcomes([boundary])[0], [boundary]);
  const missingStart = oldest?.kind === "die" && oldest.first_event_id !== undefined &&
    oldest.event_id !== oldest.first_event_id;
  // Only complete the interrupted group. A user can page again for a very
  // large batch. Each read still uses the shared authorized history cursor.
  const backfill = useRef<{ start: number; pages: number } | null>(null);
  const first = useRef(view.packetNumber);
  const panel = useRef<HTMLElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [live, setLive] = useState<number>();
  const seen = useRef(latest);
  const toggle = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (latest === undefined || latest === seen.current) return;
    seen.current = latest;
    if (view.packetNumber === first.current || view.fullSnapshot ||
      !view.events.some(row => row.id === latest) || document.hidden) return;
    setLive(latest);
    setExpanded(!pending);
  }, [latest, view, pending]);
  useEffect(() => {
    if (pending) setExpanded(false);
  }, [pending]);
  useEffect(() => {
    if (!live || !expanded) return;
    const timer = window.setTimeout(() => {
      if (!panel.current?.matches(":hover, :focus-within")) setExpanded(false);
    }, 5500);
    return () => window.clearTimeout(timer);
  }, [expanded, live]);
  useEffect(() => {
    if (!expanded) { backfill.current = null; return; }
    if (!missingStart || !history.hasOlder || history.loading || history.problem || !oldest?.first_event_id) return;
    backfill.current ??= { start: oldest.first_event_id, pages: 0 };
    if (backfill.current.start !== oldest.first_event_id || backfill.current.pages >= 3) return;
    backfill.current.pages++;
    history.loadOlder();
  }, [expanded, history.hasOlder, history.loading, history.problem, history.loadOlder, missingStart, oldest]);
  if (!latest && !expanded && !history.problem) return null;
  return <aside ref={panel} className="session-outcomes" data-open={expanded} aria-label="Game outcomes"
    onKeyDown={event => {
      event.stopPropagation();
      if (event.key === "Escape") { setExpanded(false); toggle.current?.focus(); }
    }}
    onPointerDown={event => event.stopPropagation()} onWheel={event => event.stopPropagation()}
    onClick={event => event.stopPropagation()}>
    <button type="button" className="outcome-toggle secondary-button" ref={toggle} aria-expanded={expanded}
      aria-label={expanded ? "Hide results" : undefined}
      onClick={() => { setExpanded(!expanded); setLive(undefined); }}>
      {expanded ? "×" : history.problem ? "Results unavailable" : "Results · " + results.length}
    </button>
    {expanded && <>
      {history.problem && <p role="alert">Some activity could not be loaded.</p>}
      <OutcomeTray key={live} results={results} reducedMotion={!motion} decisionPending={pending} catchUp={live !== latest} />
      {(history.hasOlder || history.problem) && <button type="button" disabled={!!history.loading}
        onClick={history.problem ? history.retryOlder : history.loadOlder}>
        {history.problem ? "Retry history" : history.loading ? "Loading…" : missingStart ? "Load earlier rolls" : "Load earlier activity"}
      </button>}
    </>}
  </aside>;
}

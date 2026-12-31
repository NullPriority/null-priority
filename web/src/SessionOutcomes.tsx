import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ProjectedView } from "./protocol";
import { usePublicEventHistory } from "./usePublicEventHistory";
import { OutcomeTray } from "./OutcomeTray";
import { readOutcomes } from "./outcomes";
import "./session-outcomes.css";

export function useResultPanel(scope: string, gameId: string, activityOpen: boolean, timeline?: string, principal?: string, offline = false) {
  const [openScope, setOpenScope] = useState<string>();
  const setOpen = useCallback((open: boolean) => setOpenScope(open ? scope : undefined), [scope]);
  const expanded = openScope === scope;
  const history = usePublicEventHistory(gameId, !offline && (expanded || activityOpen), timeline, principal);
  return { expanded, setExpanded: setOpen, history };
}

type Props = {
  view: ProjectedView;
  history: ReturnType<typeof usePublicEventHistory>;
  expanded: boolean;
  setExpanded: (open: boolean) => void;
  motion: boolean;
  pending: boolean;
};

export function SessionOutcomes({ view, history, motion, pending, expanded, setExpanded }: Props) {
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
  const [live, setLive] = useState<number>();
  const seen = useRef(latest);
  const toggle = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (latest === undefined || latest <= (seen.current ?? 0)) return;
    seen.current = latest;
    if (pending || view.packetNumber === first.current || view.fullSnapshot ||
      !view.events.some(row => row.id === latest) || document.hidden) return;
    setLive(latest);
    setExpanded(true);
  }, [latest, view, pending, setExpanded]);
  useEffect(() => {
    if (pending) {
      setLive(undefined);
      setExpanded(false);
    }
  }, [pending, setExpanded]);
  useEffect(() => {
    if (!live || !expanded) return;
    const timer = window.setTimeout(() => {
      if (!panel.current?.matches(":hover, :focus-within")) {
        setLive(undefined);
        setExpanded(false);
      }
    }, 5500);
    return () => window.clearTimeout(timer);
  }, [expanded, live, setExpanded]);
  useEffect(() => {
    if (!expanded) { backfill.current = null; return; }
    if (!missingStart || !history.hasOlder || history.loading || history.problem || !oldest?.first_event_id) return;
    backfill.current ??= { start: oldest.first_event_id, pages: 0 };
    if (backfill.current.start !== oldest.first_event_id || backfill.current.pages >= 3) return;
    backfill.current.pages++;
    history.loadOlder();
  }, [expanded, history.hasOlder, history.loading, history.problem, history.loadOlder, missingStart, oldest]);
  if (!latest && !expanded && !history.problem) return null;
  function close() {
    setLive(undefined);
    setExpanded(false);
    if (readOutcomes(view.events).length || document.querySelector(".game-menu") === null) toggle.current?.focus();
    else document.querySelector<HTMLElement>(".game-menu > summary")?.focus();
  }
  return <aside ref={panel} className="session-outcomes" data-open={expanded} aria-label="Game outcomes"
    onKeyDown={event => {
      event.stopPropagation();
      if (event.key === "Escape") close();
    }}
    onPointerDown={event => event.stopPropagation()} onWheel={event => event.stopPropagation()}
    onClick={event => event.stopPropagation()}>
    <button type="button" className="outcome-toggle secondary-button" ref={toggle} aria-expanded={expanded}
      aria-label={expanded ? "Hide results" : undefined}
      onClick={() => expanded ? close() : setExpanded(true)}>
      {expanded ? "×" : history.problem ? "Results unavailable" : "Results · " + results.length}
    </button>
    {expanded && <>
      {history.problem && <p role="alert">Some activity could not be loaded.</p>}
      {!latest && !history.problem && <p role="status">{!history.ready || history.loading
        ? "Loading results…" : history.hasOlder ? "No results in this activity." : "No results yet."}</p>}
      <OutcomeTray key={live} results={results} reducedMotion={!motion} decisionPending={pending} catchUp={live !== latest} />
      {(history.hasOlder || history.problem) && <button type="button" disabled={!!history.loading}
        onClick={history.problem ? history.retryOlder : history.loadOlder}>
        {history.problem ? "Retry history" : history.loading ? "Loading…" : missingStart ? "Load earlier rolls" : "Load earlier activity"}
      </button>}
    </>}
  </aside>;
}

import { type RefObject, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

import { api, type PublicGameEvent } from "./api";

type Load = "latest" | "older" | "newer";

type HistoryBuffer = {
  gameId: string;
  timeline?: string;
  principal?: string;
  abort: AbortController;
  events: PublicGameEvent[];
  before: number | null;
  after: number;
  hasOlder: boolean;
  ready: boolean;
  pending: boolean;
  refreshQueued: boolean;
  olderProblem: string;
};

type HistoryView = {
  gameId: string;
  timeline?: string;
  principal?: string;
  events: PublicGameEvent[];
  ready: boolean;
  hasOlder: boolean;
  loading: Load | null;
  problem: string;
};

const PAGE_SIZE = 100;
const empty: HistoryView = { gameId: "", events: [], ready: false, hasOlder: false, loading: null, problem: "" };

function mergeEvents(first: PublicGameEvent[], second: PublicGameEvent[]) {
  return [...new Map([...first, ...second].map((event) => [event.id, event])).values()]
    .sort((left, right) => right.id - left.id);
}

async function loadHistory(buffer: HistoryBuffer, mode: Load) {
  const { gameId, abort } = buffer;
  if (mode === "newer") {
    let after = buffer.after;
    const events: PublicGameEvent[] = [];
    while (true) {
      const page = await api.events(gameId, after, PAGE_SIZE, abort.signal);
      events.push(...page.events);
      if (page.next_after <= after && page.has_more) throw new Error("The event log did not advance.");
      after = page.next_after;
      if (!page.has_more) break;
    }
    buffer.after = after;
    buffer.events = mergeEvents(buffer.events, events);
    return;
  }

  const before = mode === "older" ? buffer.before : null;
  const page = await api.eventHistory(gameId, before, PAGE_SIZE, abort.signal);
  if (page.has_more && (page.next_before === null || (before !== null && page.next_before >= before))) {
    throw new Error("The event log did not advance to earlier entries.");
  }
  buffer.before = page.next_before;
  buffer.hasOlder = page.has_more;
  buffer.events = mergeEvents(mode === "latest" ? [] : buffer.events, page.events);
  if (mode === "latest") buffer.after = buffer.events[0]?.id ?? 0;
  buffer.ready = true;
}

export function usePublicEventHistory(gameId: string, open: boolean, timeline?: string, principal?: string) {
  const [view, setView] = useState<HistoryView>(empty);
  const current = useRef<HistoryBuffer | null>(null);

  const load = useCallback(function start(mode: Load, retryOlder = false) {
    const buffer = current.current;
    if (!buffer) return;
    if (buffer.pending) {
      if (mode === "newer") buffer.refreshQueued = true;
      return;
    }
    if (buffer.ready && mode === "older" && (!buffer.hasOlder || (buffer.olderProblem && !retryOlder))) return;
    const requested = buffer.ready ? mode : "latest";
    buffer.pending = true;
    if (requested === "older") buffer.olderProblem = "";
    setView((previous) => ({ ...previous, loading: requested, problem: buffer.olderProblem }));
    void loadHistory(buffer, requested).then(() => {
      if (current.current !== buffer) return;
      setView({
        gameId: buffer.gameId, timeline: buffer.timeline, principal: buffer.principal, events: buffer.events, ready: buffer.ready, hasOlder: buffer.hasOlder,
        loading: null, problem: buffer.olderProblem,
      });
    }).catch((error: unknown) => {
      if (current.current === buffer && !buffer.abort.signal.aborted) {
        // A reconnect may have requested a refresh while this read was
        // in flight. Let finally drain it even when the read failed.
        const problem = error instanceof Error ? error.message : "Couldn’t load the game log.";
        if (requested === "older") buffer.olderProblem = problem;
        setView((previous) => ({
          ...previous, loading: null,
          problem: buffer.olderProblem || problem,
        }));
      }
    }).finally(() => {
      buffer.pending = false;
      if (current.current === buffer && buffer.refreshQueued) {
        buffer.refreshQueued = false;
        start("newer");
      }
    });
  }, []);

  useEffect(() => {
    if (!open) return;
    const buffer: HistoryBuffer = {
      gameId, timeline, principal, abort: new AbortController(), events: [], before: null, after: 0,
      hasOlder: false, ready: false, pending: false, refreshQueued: false, olderProblem: "",
    };
    current.current = buffer;
    setView({ ...empty, gameId, timeline, principal });
    load("latest");
    return () => {
      current.current = null;
      buffer.abort.abort();
    };
  }, [gameId, load, open, timeline, principal]);

  const refresh = useCallback(() => load("newer"), [load]);
  const loadOlder = useCallback(() => load("older"), [load]);
  const retryOlder = useCallback(() => {
    const buffer = current.current;
    if (buffer?.olderProblem) load("older", true);
    else load("newer");
  }, [load]);
  return { ...(view.gameId === gameId && view.timeline === timeline && view.principal === principal && open ? view : empty), refresh, loadOlder, retryOlder };
}

export function nearOlderLogEntries(scroller: HTMLElement) {
  return scroller.scrollTop > 0 && scroller.scrollHeight - scroller.clientHeight - scroller.scrollTop < 160;
}

export function useOlderLogFooter(
  list: RefObject<HTMLOListElement | null>, enabled: boolean, loadOlder: (() => void) | undefined,
) {
  const footer = useRef<HTMLLIElement>(null);
  useEffect(() => {
    const scroller = list.current;
    const end = footer.current;
    const Observer = scroller?.ownerDocument.defaultView?.IntersectionObserver;
    if (!enabled || !loadOlder || !scroller || !end || !Observer) return;
    const observer = new Observer((entries) => {
      if (entries.some((entry) => entry.isIntersecting) && scroller.scrollTop > 0) loadOlder();
    }, { root: scroller, rootMargin: "0px 0px 160px" });
    observer.observe(end);
    return () => observer.disconnect();
  }, [list, enabled, loadOlder]);
  return footer;
}

export function useLogScrollAnchor(list: RefObject<HTMLOListElement | null>, events: readonly PublicGameEvent[]) {
  const saved = useRef<{ row: HTMLElement; offset: number } | undefined>(undefined);
  useLayoutEffect(() => {
    const scroller = list.current;
    const anchor = saved.current;
    if (!scroller || !anchor || !scroller.contains(anchor.row)) return;
    const offset = anchor.row.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
    scroller.scrollTop += offset - anchor.offset;
  }, [events, list]);

  return {
    remember(scroller: HTMLOListElement) {
      saved.current = undefined;
      if (scroller.scrollTop <= 0) return;
      const top = scroller.getBoundingClientRect().top;
      for (const row of scroller.querySelectorAll<HTMLElement>("[data-event-id]")) {
        const position = row.getBoundingClientRect();
        if (position.bottom <= top) continue;
        saved.current = { row, offset: position.top - top };
        break;
      }
    },
    reset() {
      saved.current = undefined;
    },
  };
}

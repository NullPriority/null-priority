import { useEffect, type RefObject } from "react";
import { request } from "../api";
import type { ArtworkCandidate, ArtworkWorkspace } from "../deckArtworkWorkspace";
import { isPending, updateJob, type Job, type LocalWork } from "./model";

export function useArtworkRailPolling({
  path,
  deckRevision,
  activeJobs,
  discardingAll,
  queueActive,
  cache,
  setCandidateRows,
  update,
}: {
  path: string;
  deckRevision: string;
  activeJobs: number;
  discardingAll: boolean;
  queueActive: boolean;
  cache: RefObject<LocalWork>;
  setCandidateRows: (rows: ArtworkCandidate[]) => void;
  update: (apply: (old: LocalWork) => LocalWork) => void;
}) {
  useEffect(() => {
    if (discardingAll) return;
    const controller = new AbortController();
    let polling = false;
    async function tick() {
      if (polling) return;
      polling = true;
      try {
        const latest = await request<ArtworkWorkspace>(path, { signal: controller.signal, cache: "no-store" });
        if (controller.signal.aborted || latest.deck_revision !== deckRevision) return;
        setCandidateRows(latest.candidates);
        const statusById = new Map(latest.candidates.map(row => [row.id, row]));
        const changed = Object.entries(cache.current.cards).flatMap<readonly [string, Job]>(([key, { job }]) => {
          if (!job || !isPending(job)) return [];
          const next = statusById.get(job.id);
          if (next) {
            const updated = updateJob(job, next);
            if (updated.status !== job.status || updated.phase !== job.phase || updated.started !== job.started
              || updated.renderStarted !== job.renderStarted) return [[key, updated] as const];
          }
          if (!next && Date.now() - job.started > 20000) {
            return [[key, { ...job, status: "failed", failure: "The request could not be confirmed. Generate again to retry." }] as const];
          }
          return [];
        });
        if (changed.length) update(old => {
          const cards = { ...old.cards };
          for (const [key, job] of changed) if (cards[key]?.job?.id === job.id && isPending(cards[key].job)) cards[key] = { ...cards[key], job };
          return { ...old, cards };
        });
      } catch {
        // A lost status response must not discard jobs that may still be running.
      } finally { polling = false; }
    }
    // A fresh editor snapshot already holds all idle drafts. Poll immediately
    // only while reconciling live submissions or finishing a run.
    if (activeJobs || queueActive) void tick();
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible" || activeJobs) void tick();
    }, activeJobs || queueActive ? 2000 : 12000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, [path, activeJobs, discardingAll, queueActive]);
}

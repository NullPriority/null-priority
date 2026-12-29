import { useEffect } from "react";

type Priority = "background" | "nearby" | "intent";
type Job = { sources: Map<symbol, Priority> };
const priorities = { intent: 2, nearby: 1, background: 0 };
const pending = new Map<string, Job>();
const active = new Map<string, Job & { rank: number; image: HTMLImageElement }>();
const warmed = new Map<string, number>();
const retryAfter = new Map<string, number>();
const concurrency = 4;
const pendingLimit = 1024;
const warmLifetime = 2 * 60_000;
// Retain decoded ordinary faces briefly. Bound by decoded bytes, so a
// large deck cannot keep hundreds of high resolution bitmaps alive.
const recent = new Map<string, { image: HTMLImageElement; timer: number }>();
let retainedBytes = 0;
function keepDecoded(url: string, image: HTMLImageElement) {
  const bytes = (item: HTMLImageElement) => item.naturalWidth * item.naturalHeight * 4;
  function evict(key: string) {
    const old = recent.get(key);
    if (!old) return;
    window.clearTimeout(old.timer);
    retainedBytes -= bytes(old.image);
    recent.delete(key);
  }
  evict(url);
  recent.set(url, { image, timer: window.setTimeout(() => evict(url), warmLifetime) });
  retainedBytes += bytes(image);
  while (recent.size && retainedBytes > 48 * 1024 * 1024) evict(recent.keys().next().value!);
}
let scheduled = false;

function pump() {
  scheduled = false;
  while (active.size < concurrency && pending.size) {
    let next = "";
    let rank = -1;
    const backgroundActive = [...active.values()].filter(job => job.rank === priorities.background).length;
    for (const [url, job] of pending) {
      const priority = Math.max(...Array.from(job.sources.values(), (level) => priorities[level]));
      if (priority === priorities.background && backgroundActive >= 2) continue;
      if (priority > rank) { next = url; rank = priority; }
      if (rank === priorities.intent) break;
    }
    if (!next) return;
    const job = pending.get(next)!;
    pending.delete(next);
    const image = new Image();
    active.set(next, { ...job, rank, image });
    image.fetchPriority = rank === priorities.intent ? "auto" : "low";
    image.src = next;
    const url = next;
    const timeout = window.setTimeout(() => {
      if (active.get(url)?.image !== image) return;
      active.delete(url);
      image.removeAttribute("src");
      schedule();
    }, 20_000);
    void image.decode().then(() => {
      if (!job.sources.size || active.get(url)?.image !== image) return;
      keepDecoded(url, image);
      warmed.delete(url);
      warmed.set(url, Date.now() + warmLifetime);
      if (warmed.size > pendingLimit) warmed.delete(warmed.keys().next().value!);
    }).catch(() => {
      if (!job.sources.size) return;
      // Only delay speculative retry. A visible image gets its ordinary fallback.
      retryAfter.set(url, Date.now() + 15_000);
      if (retryAfter.size > 128) retryAfter.delete(retryAfter.keys().next().value!);
    }).finally(() => {
      window.clearTimeout(timeout);
      if (active.get(url)?.image === image) active.delete(url);
      schedule();
    });
  }
}

function schedule() {
  if (scheduled) return;
  scheduled = true;
  // Start after all mounted views have submitted their priorities.
  window.setTimeout(pump, 0);
}

export function queueArtwork(urls: readonly (string | undefined)[], priority: Priority = "background") {
  const source = Symbol();
  const requested: string[] = [];
  for (const url of new Set(urls)) {
    if (!url || (warmed.get(url) ?? 0) > Date.now()) continue;
    const inFlight = active.get(url);
    if (inFlight) {
      inFlight.sources.set(source, priority);
      requested.push(url);
      continue;
    }
    if (priority !== "intent" && (retryAfter.get(url) ?? 0) > Date.now()) continue;
    const existing = pending.get(url);
    if (!existing && pending.size >= pendingLimit) {
      const displaced = [...pending].reverse().find(([, job]) =>
        [...job.sources.values()].every((level) => priorities[level] < priorities[priority]));
      if (!displaced) break;
      pending.delete(displaced[0]);
    }
    const job = existing ?? { sources: new Map() };
    job.sources.set(source, priority);
    pending.set(url, job);
    requested.push(url);
  }
  if (requested.length) schedule();
  return () => {
    for (const url of requested) {
      const queued = pending.get(url);
      queued?.sources.delete(source);
      if (queued && !queued.sources.size) pending.delete(url);
      const loading = active.get(url);
      if (!loading) continue;
      loading.sources.delete(source);
      // A different mounted owner can claim the same image this commit.
      if (!loading.sources.size) queueMicrotask(() => {
        if (loading.sources.size || active.get(url) !== loading) return;
        active.delete(url);
        loading.image.removeAttribute("src");
        schedule();
      });
    }
  };
}

export function useArtworkPreload(urls: readonly (string | undefined)[], priority: Priority = "background") {
  const key = JSON.stringify([...new Set(urls.filter(Boolean))]);
  useEffect(() => queueArtwork(JSON.parse(key) as string[], priority), [key, priority]);
}

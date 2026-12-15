import { useEffect } from "react";

type Priority = "background" | "nearby" | "intent";
type Job = { sources: Map<symbol, Priority> };
const priorities = { intent: 2, nearby: 1, background: 0 };
const pending = new Map<string, Job>();
const active = new Map<string, number>();
const warmed = new Map<string, number>();
const retryAfter = new Map<string, number>();
const concurrency = 4;
const pendingLimit = 1024;
const warmLifetime = 2 * 60_000;
// Retain decoded ordinary faces briefly. Bound by decoded bytes, so a
// large deck cannot keep hundreds of high resolution bitmaps alive.
const recent = new Map<string, HTMLImageElement>();
let retainedBytes = 0;
function keepDecoded(url: string, image: HTMLImageElement) {
  const bytes = (item: HTMLImageElement) => item.naturalWidth * item.naturalHeight * 4;
  const previous = recent.get(url);
  if (previous) { retainedBytes -= bytes(previous); recent.delete(url); }
  recent.set(url, image);
  retainedBytes += bytes(image);
  while (recent.size && retainedBytes > 48 * 1024 * 1024) {
    const [first, old] = recent.entries().next().value!;
    retainedBytes -= bytes(old);
    recent.delete(first);
  }
}
let scheduled = false;

function pump() {
  scheduled = false;
  while (active.size < concurrency && pending.size) {
    let next = "";
    let rank = -1;
    const backgroundActive = [...active.values()].filter((priority) => priority === priorities.background).length;
    for (const [url, job] of pending) {
      const priority = Math.max(...Array.from(job.sources.values(), (level) => priorities[level]));
      if (priority === priorities.background && backgroundActive >= 2) continue;
      if (priority > rank) { next = url; rank = priority; }
      if (rank === priorities.intent) break;
    }
    if (!next) return;
    pending.delete(next);
    active.set(next, rank);
    const image = new Image();
    image.fetchPriority = rank === priorities.intent ? "auto" : "low";
    image.src = next;
    const url = next;
    void image.decode().then(() => {
      keepDecoded(url, image);
      warmed.delete(url);
      warmed.set(url, Date.now() + warmLifetime);
      if (warmed.size > pendingLimit) warmed.delete(warmed.keys().next().value!);
    }).catch(() => {
      // Only delay speculative retry. A visible image gets its ordinary fallback.
      retryAfter.set(url, Date.now() + 15_000);
      if (retryAfter.size > 128) retryAfter.delete(retryAfter.keys().next().value!);
    }).finally(() => {
      active.delete(url);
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
    if (!url || active.has(url) || (warmed.get(url) ?? 0) > Date.now()) continue;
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
      const job = pending.get(url);
      job?.sources.delete(source);
      if (!job?.sources.size) pending.delete(url);
    }
  };
}

export function useArtworkPreload(urls: readonly (string | undefined)[], priority: Priority = "background") {
  const key = JSON.stringify([...new Set(urls.filter(Boolean))]);
  useEffect(() => queueArtwork(JSON.parse(key) as string[], priority), [key, priority]);
}

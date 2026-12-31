// Static-file review only. The regular client always uses its own asset URL.
declare const __NP_LOCAL_MUSIC__: Record<string, string>;
declare global {
  interface Window { __tableTracks?: Map<string, string[]> }
}
const pending = new Map<string, Promise<void>>();
export async function fromReviewCache(url: string | URL, init?: RequestInit) {
  if (typeof __NP_LOCAL_MUSIC__ === "undefined") return;
  const match = /^\/assets\/score\/([a-z]+\/[0-9a-f]{16})\/(\d+)\.mp3$/.exec(String(url));
  if (!match) return;
  const [, key, part] = match;
  const src = __NP_LOCAL_MUSIC__[key];
  if (!src) throw Error("The local score is missing");
  const tracks = window.__tableTracks ??= new Map<string, string[]>();
  if (!tracks.has(key) && !pending.has(key)) pending.set(key, new Promise<void>((done, fail) => {
    const tag = document.createElement("script");
    tag.src = src;
    tag.onload = () => { tag.remove(); pending.delete(key); done(); };
    tag.onerror = () => { tag.remove(); pending.delete(key); fail(Error("Could not read local score")); };
    document.head.append(tag);
  }));
  await pending.get(key);
  if (init?.signal?.aborted) throw new DOMException("Audio cancelled", "AbortError");
  const data = tracks.get(key)?.[Number(part)];
  if (!data) throw Error("Missing score segment");
  for (const prior of tracks.keys()) if (prior !== key && tracks.size > 2) tracks.delete(prior);
  return Uint8Array.from(atob(data), ch => ch.charCodeAt(0)).buffer;
}

import { requestSealedPack } from "../api/client.ts";
import type { ProjectedView } from "../protocol.ts";
import { computeVisibleFaces } from "./visibleFaces.ts";

type BufferEntry = { controller: AbortController; data?: Blob; received: number; references: number; timer?: number };
type Unlock = [string, number, number, string];
type OpenFace = { source: string; oracle: string; face: number; printing?: string };
type LocalPrint = { src: string; last: number };

const packs = new Map<string, BufferEntry>();
const handlePattern = /^[0-9a-f]{32}$/;
const supportsPacks = () => typeof crypto !== "undefined" && !!crypto.subtle && typeof URL.createObjectURL === "function";

export function previewHeaders(tabletop: boolean): Record<string, string> {
  return tabletop && supportsPacks() ? { "X-Commander-Preload": "sealed-v1" } : {};
}

async function download(path: string, handle: string, entry: BufferEntry) {
  const response = await requestSealedPack(path, handle, entry.controller.signal);
  const count = Number(response.headers.get("content-length"));
  if (!response.body || !Number.isSafeInteger(count) || count <= 0) throw Error("Unavailable print pack");
  // Let the browser retain the binary download, spilling to disk as needed.
  // Never allocate an entire pack on the JS heap from a Content-Length.
  const data = await response.blob();
  if (data.size !== count || entry.controller.signal.aborted) throw Error("Incomplete print pack");
  entry.data = data;
  entry.received = count;
}

// Only encrypted bytes survive the lobby handoff. An opaque handle is
// unique to a particular room, seat and immutable submitted list.
export function retainPacks(path: string, handles: readonly string[] | undefined) {
  const release: (() => void)[] = [];
  if (supportsPacks()) for (const id of new Set(handles)) {
    if (!handlePattern.test(id)) continue;
    const entry: BufferEntry = packs.get(id) ?? { controller: new AbortController(), received: 0, references: 0 };
    if (!packs.has(id)) {
      packs.set(id, entry);
      void download(path, id, entry).catch(() => {
        if (packs.get(id) === entry) packs.delete(id);
        entry.data = undefined;
      });
    }
    window.clearTimeout(entry.timer);
    entry.references++;
    release.push(() => {
      if (--entry.references || packs.get(id) !== entry) return;
      entry.timer = window.setTimeout(() => {
        if (entry.references || packs.get(id) !== entry) return;
        packs.delete(id);
        entry.controller.abort();
        entry.data = undefined;
      }, 15_000);
    });
  }
  return () => { for (const drop of release.splice(0)) drop(); };
}

async function openPrint(grant: Unlock, entry: BufferEntry) {
  const [handle, offset, length, encodedKey] = grant;
  const data = new Uint8Array(await entry.data!.slice(offset, offset + length).arrayBuffer());
  const key = await crypto.subtle.importKey("raw", Uint8Array.from(atob(encodedKey), c => c.charCodeAt(0)),
    "AES-GCM", false, ["decrypt"]);
  const bytes = await crypto.subtle.decrypt({
    name: "AES-GCM", iv: data.subarray(0, 12),
    additionalData: new TextEncoder().encode("np1:" + handle + ":" + offset),
  }, key, data.subarray(12));
  const size = new DataView(bytes).getUint32(0);
  if (!size || size > bytes.byteLength - 4) throw Error("Invalid print length");
  return new Blob([new Uint8Array(bytes, 4, size)], { type: "image/webp" });
}

function usable(payload: unknown): payload is Unlock {
  return Array.isArray(payload) && payload.length === 4 && typeof payload[0] === "string" && handlePattern.test(payload[0])
    && Number.isSafeInteger(payload[1]) && payload[1] >= 0 && Number.isSafeInteger(payload[2]) && payload[2] > 32
    && typeof payload[3] === "string" && payload[3].length === 44;
}

// Only the active, verified stream may use these URLs. No keys, decrypted
// blobs or replay hints are written to a save, log or persistent web store.
export class VisiblePrints {
  private opened = new Map<string, LocalPrint>();
  private grants: Record<string, unknown> = {};
  private sequence = 0;

  clear() {
    this.sequence++;
    for (const item of this.opened.values()) URL.revokeObjectURL(item.src);
    this.opened.clear();
    this.grants = {};
  }

  async apply(view: ProjectedView, incoming: Record<string, unknown> | undefined) {
    if (!view.principal.startsWith("pilot:") || (incoming && !Object.keys(incoming).length)) {
      this.clear();
      return;
    }
    const sequence = ++this.sequence;
    if (incoming !== undefined) this.grants = incoming;
    if (!this.opened.size && (!packs.size || !Object.keys(this.grants).length)) return;
    const now = performance.now();
    const visible = computeVisibleFaces(view, true);
    const result = new Map<string, OpenFace>();
    const pending = new Map<string, Promise<void>>();
    const publish = () => {
      for (const [ref, face] of visible) {
        const grant = this.grants[ref];
        if (!usable(grant)) continue;
        const id = grant[0] + "/" + grant[1];
        const cached = this.opened.get(id);
        if (cached) {
          cached.last = now;
          result.set(ref, { source: cached.src, oracle: face.oracle, face: face.face, printing: face.printing });
        }
      }
    };
    for (const ref of visible.keys()) {
      const grant = this.grants[ref];
      if (!usable(grant)) continue;
      const [handle, offset, length] = grant;
      const entry = packs.get(handle);
      const id = handle + "/" + offset;
      if (!entry?.data || entry.received < offset + length || this.opened.has(id) || pending.has(id)) continue;
      pending.set(id, openPrint(grant, entry).then(blob => {
        if (sequence === this.sequence) this.opened.set(id, { src: URL.createObjectURL(blob), last: now });
      }).catch(() => { /* A cache miss always keeps the original artwork URL. */ }));
    }
    if (pending.size) {
      // No network wait on the game stream. Yield a slow local decrypt to
      // the normal URL path rather than delaying the next decision.
      let timer = 0;
      await Promise.race([Promise.all(pending.values()), new Promise<void>(resolve => {
        timer = window.setTimeout(resolve, 24);
      })]);
      window.clearTimeout(timer);
      if (sequence !== this.sequence) return;
      this.sequence++; // Retire opens that lost the bounded race.
    }
    publish();
    for (const [id, item] of this.opened) if (now - item.last > 10_000) {
      URL.revokeObjectURL(item.src);
      this.opened.delete(id);
    }
    if (result.size) view.localPrints = result;
  }
}

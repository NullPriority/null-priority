import type { World } from "./worlds";

// This cache contains procedural surface colours only. It deliberately
// cannot accept a GPU framebuffer, art URLs, game ids or player data.
export type Pigment = {world: World; width: number; bytes: ArrayBuffer};
let retained: Pigment | undefined;
const jobs = new Map<string, {worker: Worker; clients: Set<(paint: Pigment) => void>}>();

export function materialWidth(width: number) {
  return width < 650 ? 960 : width > 2020 ? 2304 : 1536;
}

export function cachedPigment(world?: World) {
  return retained?.world === world ? retained : undefined;
}

export function requestPigment(world: World, width: number, deliver: (paint: Pigment) => void) {
  if (retained?.world === world && retained.width === width) {
    deliver(retained);
    return;
  }
  if (typeof Worker === "undefined") return;
  const key = world + ":" + width;
  let job = jobs.get(key);
  if (!job) {
    let worker: Worker;
    try { worker = new Worker(new URL("./environment.worker.ts", import.meta.url), {type: "module"}); }
    catch { return; }
    const clients = new Set<(paint: Pigment) => void>();
    const close = () => {
      worker.terminate();
      if (jobs.get(key)?.worker === worker) jobs.delete(key);
    };
    worker.onmessage = ({data}: MessageEvent<{bytes:ArrayBuffer}>) => {
      close();
      if (!clients.size || data.bytes?.byteLength !== width * Math.round(width / 1.6) * 4) return;
      const paint = retained = {world, width, bytes:data.bytes};
      for (const receive of clients) receive(paint);
      clients.clear();
    };
    worker.onerror = close;
    job = {worker, clients};
    jobs.set(key, job);
    worker.postMessage({world,width});
  }
  const current = job;
  current.clients.add(deliver);
  return () => {
    current.clients.delete(deliver);
    if (!current.clients.size && jobs.get(key) === current) {
      current.worker.terminate();
      jobs.delete(key);
    }
  };
}

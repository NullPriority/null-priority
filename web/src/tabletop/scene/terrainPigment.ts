import type { World } from "./worlds";

// This cache contains procedural surface colours only. It deliberately
// cannot accept a GPU framebuffer, art URLs, game ids or player data.
export type Pigment = {world: World; width: number; bytes: ArrayBuffer};
let retained: Pigment | undefined;
type Client = { deliver: (paint: Pigment) => void; unavailable?: () => void };
const jobs = new Map<string, {worker: Worker; clients: Set<Client>}>();

export function materialWidth(width: number) {
  return width < 650 ? 960 : width > 2020 ? 2304 : 1536;
}

export function discardOtherTerrain(world?: World) {
  if (retained?.world !== world) retained = undefined;
}

export function cachedPigment(world?: World) {
  return retained?.world === world ? retained : undefined;
}

export function requestPigment(world: World, width: number, deliver: Client["deliver"], unavailable?: () => void) {
  if (retained?.world === world && retained.width === width) {
    deliver(retained);
    return;
  }
  if (typeof Worker === "undefined") { unavailable?.(); return; }
  const key = world + ":" + width;
  let job = jobs.get(key);
  if (!job) {
    let worker: Worker;
    try { worker = new Worker(new URL("./environment.worker.ts", import.meta.url), {type: "module"}); }
    catch { unavailable?.(); return; }
    const clients = new Set<Client>();
    const close = () => {
      worker.terminate();
      if (jobs.get(key)?.worker === worker) jobs.delete(key);
    };
    const fail = () => {
      close();
      for (const client of clients) client.unavailable?.();
      clients.clear();
    };
    worker.onmessage = ({data}: MessageEvent<{bytes:ArrayBuffer}>) => {
      if (data?.bytes?.byteLength !== width * Math.round(width / 1.6) * 4) return fail();
      close();
      if (!clients.size) return;
      const paint = retained = {world, width, bytes:data.bytes};
      for (const client of clients) client.deliver(paint);
      clients.clear();
    };
    worker.onerror = worker.onmessageerror = fail;
    job = {worker, clients};
    jobs.set(key, job);
    worker.postMessage({world,width});
  }
  const current = job;
  const client = { deliver, unavailable };
  current.clients.add(client);
  return () => {
    current.clients.delete(client);
    // Allow the game to subscribe in the same commit as the lobby unmount.
    queueMicrotask(() => {
      if (!current.clients.size && jobs.get(key) === current) {
        current.worker.terminate();
        jobs.delete(key);
      }
    });
  };
}

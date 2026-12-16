import { useEffect, useState } from "react";
import { request } from "./api";

export function useAdminSnapshot<T>(path: string) {
  const [data, setData] = useState<{path: string; snapshot: T}>();
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState(true);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let pending = false;
    async function load() {
      if (pending || document.hidden) return;
      pending = true;
      setBusy(true);
      try {
        const snapshot = await request<T>(path, { signal: controller.signal, cache: "no-store" });
        if (!controller.signal.aborted) { setData({path, snapshot}); setError(false); }
      } catch {
        if (!controller.signal.aborted) { setData(undefined); setError(true); }
      } finally {
        pending = false;
        if (!controller.signal.aborted) setBusy(false);
      }
    }
    void load();
    const interval = window.setInterval(load, 30000);
    document.addEventListener("visibilitychange", load);
    return () => {
      controller.abort();
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", load);
    };
  }, [refresh, path]);

  return { data: data?.path === path ? data.snapshot : undefined, busy, error, refresh: () => setRefresh(n => n + 1) };
}

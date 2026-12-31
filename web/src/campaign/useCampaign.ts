import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, beginGuestSession, errorMessage, type Guest } from "../api";
import { campaignApi } from "./api";
import type { Action, Apply, CampaignSave, Catalog } from "./types";

const empty: CampaignSave = {
  revision: 0, campaign_id: null, state: null, game_id: null, status: "new", issue: null,
};

async function loadSave(signal: AbortSignal) {
  const saved = await campaignApi.read(signal);
  if (!saved.game_id && !saved.state?.active) return saved;
  try {
    return await campaignApi.change(saved, { op: "sync" }, signal);
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 409) throw error;
    // Another tab can settle the game between the read and the sync.
    const latest = await campaignApi.read(signal);
    if (latest.revision === saved.revision && latest.campaign_id === saved.campaign_id) throw error;
    return latest;
  }
}

export function useCampaign(guest: Guest | null, onGuest?: (player: Guest) => void) {
  const owner = useRef(guest);
  const connection = useRef<AbortController | null>(null);
  const [catalog, setCatalog] = useState<Catalog>();
  const [retained, setRetained] = useState<Catalog>();
  const [save, setSave] = useState<CampaignSave>();
  const [problem, setProblem] = useState("");
  const [pending, setPending] = useState<Action["op"] | "load">("load");
  const [busy, setBusy] = useState(true);

  const refresh = useCallback(async () => {
    if (connection.current) return;
    const controller = connection.current = new AbortController();
    const { signal } = controller;
    setBusy(true);
    setPending("load");
    setProblem("");
    try {
      const [book, current] = await Promise.all([
        campaignApi.catalog(signal), owner.current ? loadSave(signal) : Promise.resolve(empty),
      ]);
      if (signal.aborted) return;
      const version = current.state?.content_version;
      const prior = version && version !== book.version ? await campaignApi.catalog(signal, version) : undefined;
      if (signal.aborted) return;
      setRetained(prior);
      setCatalog(book);
      setSave(current);
    } catch (error) {
      if (!signal.aborted) setProblem(errorMessage(error, "Couldn’t open your campaign. Please reconnect and retry."));
    } finally {
      if (!signal.aborted) {
        connection.current = null;
        setBusy(false);
      }
    }
  }, []);

  useEffect(() => {
    void refresh();
    return () => {
      connection.current?.abort();
      connection.current = null;
    };
  }, [refresh]);

  const apply: Apply = async (action, guestName) => {
    if (!save || connection.current) return null;
    const controller = connection.current = new AbortController();
    const { signal } = controller;
    setProblem("");
    setBusy(true);
    setPending(action.op);
    try {
      if (!owner.current) {
        if (action.op !== "new" || !guestName?.trim()) throw new Error("Enter a guest name to begin.");
        beginGuestSession();
        const result = await api.guest(guestName.trim());
        if (signal.aborted) return null;
        owner.current = result.guest;
        onGuest?.(result.guest);
      }
      const current = await campaignApi.change(save, action, signal);
      if (signal.aborted) return null;
      setSave(current);
      return current;
    } catch (error) {
      if (signal.aborted) return null;
      let message = errorMessage(error, "Connection interrupted. Refresh your save before trying again.");
      // A stale action, including a purchase, must never be replayed against a later revision.
      if (error instanceof ApiError && error.status === 409) {
        try {
          const current = await campaignApi.read(signal);
          if (signal.aborted) return null;
          if (current.revision !== save.revision || current.campaign_id !== save.campaign_id) {
            setSave(current);
            message = "Your campaign changed elsewhere. The latest save is shown. Please review it before continuing.";
          }
        } catch { message = "Couldn’t refresh your save. Reconnect before trying again."; }
      }
      if (!signal.aborted) setProblem(message);
      return null;
    } finally {
      if (!signal.aborted) {
        connection.current = null;
        setBusy(false);
      }
    }
  };
  return { catalog, retained, save, pending, busy, problem, refresh, apply };
}

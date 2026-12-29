import { request, requestJson } from "../api/client";
import type { Action, CampaignSave, Catalog } from "./types";

const path = "/api/v1/campaign";
export const campaignApi = {
  catalog: (signal: AbortSignal, version?: string) =>
    request<Catalog>(path + "/catalog" + (version ? "?version=" + encodeURIComponent(version) : ""), { signal }),
  read: (signal: AbortSignal) => request<CampaignSave>(path, { signal, cache: "no-store" }),
  change: ({ revision, campaign_id }: CampaignSave, action: Action, signal: AbortSignal) =>
    requestJson<CampaignSave>(path, "POST", { revision, campaign_id, action }, { signal }),
};

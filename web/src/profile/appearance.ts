import { request, requestJson } from "../api/client.ts";
import type { Guest } from "../api";
import { linkedMethods, type IdentityProvider } from "../account/auth";

export type Field = "display_name" | "avatar" | "banner";
export type Media = Exclude<Field, "display_name">;
export type Source = "custom" | IdentityProvider;
export type Sources = Record<Field, Source>;
type Values = { display_name: string; avatar_url: string | null; banner_url: string | null };
type ProviderValues = Omit<Values, "display_name"> & { display_name: string | null };
export type Appearance = Values & {
  guest_id: string;
  revision: number;
  sources: Sources;
  custom: Values;
  providers: Partial<Record<IdentityProvider, ProviderValues>>;
};
export type Draft = {
  sources: Sources;
  name: string;
  avatar?: File | null;
  banner?: File | null;
};

const path = "/api/v1/me/appearance";

export function mediaPath(value: unknown, field: Media, provider?: Source) {
  if (typeof value !== "string") return null;
  const match = /^\/api\/v1\/me\/appearance\/media\/(custom|discord|google|apple)\/(avatar|banner)\?v=[a-zA-Z0-9_-]+$/.exec(value);
  return match && value === match[0] && match[2] === field && (!provider || match[1] === provider) ? value : null;
}

export function providerValue(row: Appearance, provider: IdentityProvider, field: Field) {
  const data = row.providers[provider];
  if (!data) return null;
  if (field === "display_name") return data.display_name?.trim() || null;
  return mediaPath(field === "avatar" ? data.avatar_url : data.banner_url, field, provider);
}

export function sourcesFor(row: Appearance, guest: Guest, field: Field): IdentityProvider[] {
  return linkedMethods(guest).filter((key): key is IdentityProvider =>
    key !== "email" && Boolean(providerValue(row, key, field)));
}

export function preview(row: Appearance, draft: Draft) {
  function media(field: Media) {
    const source = draft.sources[field];
    const key = field === "avatar" ? "avatar_url" : "banner_url";
    if (source === "custom") {
      return draft[field] === undefined ? mediaPath(row.custom[key], field, "custom") : draft[field];
    }
    return providerValue(row, source, field) ?? (row.sources[field] === source ? mediaPath(row[key], field) : null);
  }
  const source = draft.sources.display_name;
  const name = source === "custom" ? draft.name.trim() : providerValue(row, source, "display_name") || row.display_name;
  return { name, avatar: media("avatar"), banner: media("banner") };
}

function checked(owner: string, row: Appearance) {
  if (row.guest_id !== owner || !Number.isSafeInteger(row.revision) || row.revision < 0 ||
      !row.sources || !row.providers || !row.custom || typeof row.custom.display_name !== "string" ||
      typeof row.display_name !== "string") throw new Error("Profile unavailable");
  return row;
}

export async function readAppearance(owner: string, signal: AbortSignal) {
  return checked(owner, await request<Appearance>(path, { signal, cache: "no-store" }));
}

function imageData(file: File | null | undefined): Promise<string | null | undefined> {
  if (!file) return Promise.resolve(file);
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => typeof reader.result === "string" ? resolve(reader.result) : reject();
    reader.onerror = reader.onabort = () => reject();
    reader.readAsDataURL(file);
  });
}

export async function saveAppearance(row: Appearance, draft: Draft) {
  const { sources } = draft;
  const body = {
    revision: row.revision, sources,
    display_name: sources.display_name === "custom" && draft.name.trim() !== row.custom.display_name
      ? draft.name.trim() : undefined,
    avatar_data: sources.avatar === "custom" ? await imageData(draft.avatar) : undefined,
    banner_data: sources.banner === "custom" ? await imageData(draft.banner) : undefined,
  };
  return checked(row.guest_id, await requestJson<Appearance>(path, "PATCH", body, { cache: "no-store" }));
}

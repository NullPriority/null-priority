import { request } from "../api.ts";
import { errorMessage } from "../browserUtils.ts";
import { type AdministrationSection } from "../lobbyRoutes.ts";

export type Permission = { key: string; label: string; match_scope: boolean; player?: boolean };
export type Role = { role_id: string; name: string; permissions: string[]; implicit?: boolean };
export type Account = { guest_id: string; display_name: string; discord_linked: boolean; bootstrap: boolean };
export type Grant = { role_id: string; game_id: string | null };
export type Access = { permissions: string[]; has_match_roles: boolean };
export type Directory = { permissions: Permission[]; accounts: Account[]; roles: Role[] };
export type Match = { game_id: string; status: string };
export type MatchDetail = { game: Match; permissions: string[] };
export type Notice = { kind: "success" | "error"; text: string };
export type AccountAction = "revoke-sessions" | "delete";

export const artworkControl = "artwork.manage_templates";
export const admin = "/api/v1/admin";
export const accessPath = "/api/v1/me/permissions";
export const blankRole: Role = { role_id: "new", name: "", permissions: [] };
export const matchControls = ["match.pause", "match.resume", "match.abandon"];
export const accountControls = ["account.read", "account.credentials", "account.delete", "admin.manage_roles"];
export const sectionLabels: Record<AdministrationSection, string> = {
  accounts: "Accounts", roles: "Roles", permissions: "Permissions", matches: "Matches", artwork: "Artwork templates",
  performance: "Game performance", dashboard: "Dashboard", analytics: "Analytics", tokens: "Token usage",
  animations: "Animations", configuration: "Configuration",
};

export const destinations: { name: string; pages: AdministrationSection[] }[] = [
  { name: "Overview", pages: ["dashboard", "analytics", "tokens"] },
  { name: "People", pages: ["accounts", "roles", "permissions"] },
  { name: "Games", pages: ["matches", "performance"] },
  { name: "Animations", pages: ["animations"] },
  { name: "Artwork", pages: ["artwork"] },
  { name: "Configuration", pages: ["configuration"] },
];

export function send<T>(path: string, method: string, body?: unknown) {
  return request<T>(path, { method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
}

export function errorText(error: unknown) {
  return errorMessage(error, String(error));
}

export function getDirectory(query = "", signal?: AbortSignal, profile?: string) {
  const params = new URLSearchParams({ query });
  if (profile) params.set("profile", profile);
  return request<Directory>(admin + "?" + params, { signal, cache: "no-store" });
}

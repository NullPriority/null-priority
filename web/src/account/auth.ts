import { api, ApiError, type Guest } from "../api";
import { requestJson } from "../api/client.ts";
import { clearDiscordReturn, storeDiscordReturn } from "../tabletop/discordReturn";

export const providers = ["discord", "google", "apple", "email"] as const;
export type Provider = typeof providers[number];
export type IdentityProvider = Exclude<Provider, "email">;
export type Availability = Partial<Record<Provider, boolean>>;
export const names = { discord: "Discord", google: "Google", apple: "Apple", email: "Email" };

export function linkedMethods(guest: Guest) {
  return providers.filter(key => guest.linked_methods?.includes(key) || (key === "discord" && guest.discord_linked));
}

export function accountLabel(guest: Guest) {
  const methods = linkedMethods(guest);
  return methods.length === 0 ? "Guest" : methods.length === 1 ? names[methods[0]] + " linked" : "Linked account";
}

const conflict = "This sign-in method belongs to a different account. Both accounts are unchanged. " +
  "Choose another method here, or sign out first to open the other account.";

export function problemText(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 409) return conflict;
    if (error.status === 429) return "Too many attempts. Wait a little before trying again.";
    if (error.status === 503) return "This method is unavailable. Try another way to sign in.";
  }
  return "Couldn’t complete that request. Try again or choose a different method.";
}

export function callbackMessage(): string {
  const query = new URLSearchParams(window.location.search);
  const discord = query.get("discord_error");
  const code = discord || query.get("auth_error");
  if (!code) return "";
  switch (code) {
    case "conflict": return conflict;
    case "account": return "That account couldn’t be used. Try a different account or sign in separately.";
    case "expired": return "This sign-in expired. Please start again.";
    case "canceled": return discord ? "Discord sign-in was canceled. Try again or continue as a guest."
      : "Sign-in was canceled. Your account hasn’t changed.";
    case "unavailable": return "That sign-in method is unavailable. Choose a different method.";
    default: return "We couldn’t verify that sign-in. Please try again.";
  }
}

export function clearCallbackMessage() {
  const url = new URL(window.location.href);
  if (!url.searchParams.has("auth_error") && !url.searchParams.has("discord_error")) return;
  url.searchParams.delete("auth_error");
  url.searchParams.delete("discord_error");
  window.history.replaceState(window.history.state, "", url.pathname + url.search + url.hash);
}

export function isConflict(message: string) { return message === conflict; }

export async function openProvider(provider: IdentityProvider, link: boolean) {
  clearDiscordReturn();
  const response = provider === "discord" ? await api.beginDiscordSignIn(link)
    : await requestJson<{ authorization_url: string }>("/api/v1/auth/" + provider + "/start",
      "POST", { link_current: link });
  if (!response.authorization_url) throw new Error("Missing redirect");
  const url = new URL(response.authorization_url, window.location.origin);
  if (url.username || url.password || (url.protocol !== "https:" && !(url.protocol === "http:" &&
      url.origin === window.location.origin))) throw new Error("Unsafe redirect");
  storeDiscordReturn();
  window.location.assign(url.href);
}

export async function requestCode(email: string, link: boolean) {
  const sent = await requestJson<{ sent: boolean }>("/api/v1/auth/email/start", "POST",
    { email, link_current: link }, { cache: "no-store" });
  if (!sent.sent) throw new Error("Email unavailable");
}

export async function verifyCode(code: string, owner?: string) {
  const result = await requestJson<{ verified: boolean }>("/api/v1/auth/email/verify", "POST",
    { code }, { cache: "no-store" });
  if (!result.verified) throw new Error("Email verification failed");
  const { guest } = await api.me();
  if (owner && guest.guest_id !== owner) {
    // Fail closed on a stale response and clear the prior profile during bootstrap.
    window.location.replace(window.location.pathname + "?auth_error=account");
    return;
  }
  if (!linkedMethods(guest).includes("email")) throw new Error("Email method not verified");
  window.location.reload();
}

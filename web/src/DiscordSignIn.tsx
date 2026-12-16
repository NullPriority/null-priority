import { useEffect, useState } from "react";
import { api } from "./api";
import { clearDiscordReturn, storeDiscordReturn } from "./tabletop/discordReturn";

const callbackProblems: Readonly<Record<string, string>> = {
  unavailable: "Discord sign-in is unavailable. You can continue as a guest.",
  invalid: "Discord returned an invalid sign-in response. Try again.",
  expired: "This Discord sign-in has expired. Start a new sign-in.",
  canceled: "Discord sign-in was canceled. Try again or continue as a guest.",
  provider: "Discord couldn’t complete sign-in. Try again in a moment.",
  account: "Couldn’t use that Discord account. Try again with the account you want to use.",
};

export function DiscordSignIn({ linkCurrent = false, showButton = true, disabled, onOpeningChange }: {
  linkCurrent?: boolean;
  showButton?: boolean;
  disabled?: boolean;
  onOpeningChange?: (opening: boolean) => void;
}) {
  const [available, setAvailable] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState(() => {
    const code = new URLSearchParams(window.location.search).get("discord_error");
    return code && Object.hasOwn(callbackProblems, code) ? callbackProblems[code] : "";
  });
  useEffect(() => {
    const url = new URL(window.location.href);
    const failure = url.searchParams.get("discord_error");
    if (failure === null) return;
    url.searchParams.delete("discord_error");
    window.history.replaceState(window.history.state, "", url.pathname + url.search + url.hash);
  }, []);
  useEffect(() => {
    if (!showButton) return;
    let current = true;
    void api.authenticationProviders().then((providers) => {
      if (current) setAvailable(providers.discord);
    }).catch(() => undefined);
    return () => { current = false; };
  }, [showButton]);
  if (!available && !problem) return null;

  async function start() {
    if (busy || disabled) return;
    setBusy(true);
    onOpeningChange?.(true);
    setProblem("");
    clearDiscordReturn();
    try {
      const result = await api.beginDiscordSignIn(linkCurrent);
      storeDiscordReturn();
      window.location.assign(result.authorization_url);
    } catch (caught) {
      clearDiscordReturn();
      setProblem(caught instanceof Error ? caught.message : "Couldn’t open Discord sign-in.");
      setBusy(false);
      onOpeningChange?.(false);
    }
  }

  return <div className={linkCurrent ? undefined : "discord-entry"}>
    {available && showButton && <>
      {!linkCurrent && <>
        <h2>Discord account <small>Recommended</small></h2>
        <p>Access your saved decks and settings across devices.</p>
      </>}
      <button type="button" className={linkCurrent ? "quiet-button" : "discord-primary"} disabled={busy || disabled} onClick={() => void start()}>
        {busy ? "Opening Discord…" : linkCurrent ? "Link Discord account" : "Sign in with Discord"}
      </button>
    </>}
    {problem && <p role="alert">{problem}</p>}
  </div>;
}

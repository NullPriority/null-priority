import { useEffect, useRef, useState } from "react";
import { api, type Guest } from "./api";
import {
  callbackMessage, clearCallbackMessage, isConflict, linkedMethods, names, openProvider, problemText, providers,
  type Availability, type IdentityProvider,
} from "./account/auth";
import { EmailVerification } from "./account/EmailVerification";

export function useSignInMethods() {
  const [available, setAvailable] = useState<Availability | null>(null);
  const [problem, setProblem] = useState(callbackMessage);
  const [opening, setOpening] = useState<IdentityProvider | null>(null);
  const [emailBusy, setEmailBusy] = useState(false);
  const pending = useRef(false);

  useEffect(() => {
    clearCallbackMessage();
    let current = true;
    void api.authenticationProviders().then(
      methods => { if (current) setAvailable(methods); },
      () => { if (current) setAvailable({}); },
    );
    return () => { current = false; };
  }, []);

  async function start(key: IdentityProvider, link: boolean) {
    if (pending.current || emailBusy || !available?.[key]) return;
    pending.current = true;
    setOpening(key);
    setProblem("");
    try {
      await openProvider(key, link);
    } catch (caught) {
      pending.current = false;
      setOpening(null);
      setProblem(problemText(caught));
    }
  }

  return { available, problem, setProblem, opening, busy: emailBusy || Boolean(opening), setEmailBusy, start };
}

type Methods = ReturnType<typeof useSignInMethods>;

export function DiscordSignIn({ methods, disabled }: { methods: Methods; disabled: boolean }) {
  if (!methods.available?.discord) return null;
  return <button type="button" className="quiet-button" disabled={disabled || methods.busy}
    onClick={() => void methods.start("discord", true)}>Link Discord account</button>;
}

export function SignInMethods({ methods, guest, disabled = false }: {
  methods: Methods;
  guest?: Guest;
  disabled?: boolean;
}) {
  const [email, setEmail] = useState(false);
  const { available, opening, problem, busy } = methods;
  const linked = guest ? linkedMethods(guest) : [];
  const connected = Boolean(guest);
  const enabled = providers.filter(key => available?.[key] === true);
  const discordOnly = !guest && enabled.length === 1 && enabled[0] === "discord";

  if (email) return <EmailVerification owner={guest?.guest_id} busy={busy || disabled}
    onBusy={methods.setEmailBusy} onCancel={() => setEmail(false)} />;

  return <section className={guest ? "account-methods" : "account-methods discord-entry"}
    aria-label={guest ? "Sign-in methods" : "Sign in"}>
    {!guest && <><h2>{discordOnly ? "Discord account" : "Sign in"}</h2>
      {available?.discord
        ? <p>Sign in with Discord to get started or pick up where you left off on any device.</p>
        : enabled.length > 0 && <p>Use a linked method to return to your decks and settings.</p>}</>}
    {problem && <p className="account-problem" role="alert"
      data-testid={isConflict(problem) ? "account-conflict" : undefined}>{problem}</p>}
    {!available ? <p role="status">Checking sign-in methods…</p>
      : !guest && !enabled.length ? <p>You can play as a guest while sign-in is unavailable.</p>
        : <div className="account-options">
          {providers.map(key => {
            const name = names[key];
            const active = linked.includes(key);
            const ready = available[key] === true;
            if (!guest && !ready) return null;
            if (active) return <div key={key} className="account-linked" data-testid={"linked-" + key}>
              <strong>{name}</strong><span>{ready ? "Linked" : "Linked · unavailable"}</span>
            </div>;
            const label = guest
              ? key === "email" ? "Link verified email" : "Link " + name + " account"
              : key === "email" ? "Sign in with email" : "Sign in with " + name;
            return <button type="button" key={key} data-testid={(guest ? "link-" : "signin-") + key}
              disabled={disabled || busy || !ready} className={!guest && key === "discord" ? "discord-primary" : "secondary-button"}
              onClick={() => {
                if (key === "email") { methods.setProblem(""); setEmail(true); }
                else void methods.start(key, connected);
              }}>
              {opening === key ? "Opening " + name + "…" : ready ? label : name + " unavailable"}
            </button>;
          })}
        </div>}
    {guest && available?.apple && !linked.includes("apple") && <p>Apple’s Hide My Email works too. Use the same Apple Account next time.</p>}
  </section>;
}

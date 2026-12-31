import { type FormEvent, useRef, useState } from "react";
import { ApiError } from "../api";
import { isConflict, problemText, requestCode, verifyCode } from "./auth";

type Props = {
  owner?: string;
  busy: boolean;
  onBusy: (value: boolean) => void;
  onCancel: () => void;
};

export function EmailVerification({ owner, busy, onBusy, onCancel }: Props) {
  const [sent, setSent] = useState(false);
  const [error, setError] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const pending = useRef(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    const field = input.current;
    if (!field || pending.current || busy) return;
    const value = field.value.trim();
    if (!value || (sent && !/^[A-Za-z0-9_-]{43}$/.test(value))) {
      setError(sent ? "Paste the complete code from your email." : "Enter your email address.");
      field.focus();
      return;
    }
    pending.current = true;
    onBusy(true);
    setError("");
    if (sent) field.value = "";
    try {
      if (sent) {
        await verifyCode(value, owner);
        return;
      }
      await requestCode(value, Boolean(owner));
      field.value = "";
      setSent(true);
    } catch (caught) {
      setError(sent && caught instanceof ApiError && [400, 401, 403, 410, 422].includes(caught.status)
        ? "This code couldn’t be verified. Request a new code in this tab."
        : problemText(caught));
    } finally {
      pending.current = false;
      onBusy(false);
    }
  }

  return <form className="account-email" onSubmit={submit} autoComplete="off">
    <h3>{owner ? "Link verified email" : "Sign in or recover by email"}</h3>
    <p id="email-instructions" role="status">{sent
      ? "If a code can be sent, look for it in your inbox. Paste the one-time code in this tab."
      : owner ? "Verify an address you control to keep access to this account."
        : "Use the address linked to your account to recover its decks and settings."}</p>
    <label>{sent ? "One-time code" : "Email address"}
      <input key={sent ? "code" : "email"} ref={input} type={sent ? "password" : "email"}
        data-testid={sent ? "account-code" : "account-email"} autoComplete={sent ? "one-time-code" : "email"}
        autoCorrect="off" autoCapitalize="none" spellCheck={false} disabled={busy} required
        aria-describedby="email-instructions" maxLength={sent ? 128 : 254} autoFocus />
    </label>
    {error && <p role="alert" data-testid={isConflict(error) ? "account-conflict" : undefined}>{error}</p>}
    <button type="submit" disabled={busy} data-testid={sent ? "verify-email-code" : "send-email-code"}>
      {busy ? "Please wait…" : sent ? owner ? "Verify and link email" : "Verify and sign in" : "Send code"}
    </button>
    <div className="account-actions">
      {sent && <button type="button" className="quiet-button" disabled={busy}
        onClick={() => { setSent(false); setError(""); }}>Request a new code</button>}
      <button type="button" className="quiet-button" disabled={busy} onClick={onCancel}>Cancel</button>
    </div>
  </form>;
}

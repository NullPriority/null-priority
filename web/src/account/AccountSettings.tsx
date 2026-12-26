import { useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { Guest } from "../api";
import { DiscordSignIn, SignInMethods, useSignInMethods } from "../DiscordSignIn";
import { isConflict, linkedMethods } from "./auth";
import { useProfileEditor } from "../profile/ProfileHost";
import "./account.css";

type Props = {
  guest: Guest;
  meridian: boolean;
  disabled: boolean;
  signingOut: boolean;
  onSignOut: () => void;
};

export function AccountSettings({ guest, meridian, disabled, signingOut, onSignOut }: Props) {
  const methods = useSignInMethods();
  const { edit } = useProfileEditor();
  const [open, setOpen] = useState(Boolean(methods.problem));
  const [warning, setWarning] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const linked = linkedMethods(guest);
  const busy = disabled || methods.busy || signingOut;

  useLayoutEffect(() => {
    if (open) {
      if (!dialog.current?.open) dialog.current?.showModal();
      title.current?.focus();
    }
  }, [open, warning]);

  function close() {
    dialog.current?.close();
    setOpen(false);
    setWarning(false);
    methods.setProblem("");
    const menu = opener.current?.closest("details");
    if (menu && !menu.open) menu.querySelector("summary")?.focus();
    else opener.current?.focus();
  }

  function signOut() {
    if (busy) return;
    if (!linked.length && !warning) {
      setWarning(true);
      return;
    }
    close();
    onSignOut();
  }

  return <>
    {!open && methods.problem && <p role="alert" data-testid={isConflict(methods.problem) ? "account-conflict" : undefined}>{methods.problem}</p>}
    <button type="button" className="secondary-button" ref={opener} data-testid="account-settings"
      aria-haspopup="dialog" disabled={busy} onClick={() => setOpen(true)}>Account settings</button>
    {!open && !linked.length && <DiscordSignIn methods={methods} disabled={busy} />}
    {!open && linked.length > 0 && <button type="button" className="secondary-button"
      disabled={busy} onClick={signOut}>{signingOut ? "Signing out…" : "Sign out"}</button>}
    {open && createPortal(
      <dialog ref={dialog} className="account-panel" data-testid="account-dialog" aria-labelledby="account-title"
        data-meridian-lobby={meridian || undefined} onCancel={event => {
          event.preventDefault();
          if (!busy) close();
        }}>
        <header>
          <div>
            <p className="account-eyebrow">{guest.display_name}</p>
            <h2 ref={title} tabIndex={-1} id="account-title">{warning ? "Sign out of this guest account?" : "Account settings"}</h2>
          </div>
          <button type="button" className="quiet-button account-close" disabled={busy}
            onClick={close} aria-label="Close account settings">×</button>
        </header>
        {warning ? <div data-testid="guest-logout-warning" className="account-warning">
          <p><strong>You have no way to sign back in.</strong> Your decks and settings will stay saved,
            but your display name can’t recover them. Link a sign-in method before you leave.</p>
          <button type="button" data-testid="keep-guest" onClick={() => setWarning(false)}>
            {Object.values(methods.available ?? {}).some(Boolean) ? "Link a sign-in method" : "Review sign-in options"}
          </button>
          <button type="button" className="quiet-button account-exit" data-testid="confirm-guest-logout"
            onClick={signOut}>Sign out anyway</button>
        </div> : <>
          <button className="secondary-button" type="button" disabled={busy} data-testid="account-edit-profile"
            aria-haspopup="dialog" onClick={() => { close(); edit(); }}>Edit profile</button>
          <div className="account-summary">
            <h3>{linked.length ? "Sign-in methods" : "Keep your guest account"}</h3>
            <p>{linked.length
              ? "Use any linked method to sign back in on another device. Linking another one keeps this account and its decks."
              : "Link a method to recover your decks and settings after signing out, clearing cookies or changing devices."}</p>
          </div>
          <SignInMethods methods={methods} guest={guest} disabled={disabled || signingOut} />
          <footer>
            <p>To switch accounts, sign out first. Your saved decks stay with this account.
              Signing out clears local drafts on this browser.</p>
            <button type="button" className="secondary-button account-exit" data-testid="sign-out" disabled={busy}
              onClick={signOut}>Sign out</button>
          </footer>
        </>}
      </dialog>, document.body)}
  </>;
}

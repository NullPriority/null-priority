import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, type Guest } from "../api";
import { PersonalModelSettings } from "../PersonalModels";
import { SignInMethods, type useSignInMethods } from "../DiscordSignIn";
import { isConflict, linkedMethods } from "./auth";
import { useProfileEditor } from "../profile/ProfileHost";
import { AccountAudio } from "../tabletop/audio/AudioControls";
import "./account.css";
import { SystemColorSettings, type ColorSettingsAccount } from "./SystemColorSettings";

type Props = {
  account: ColorSettingsAccount;
  methods: ReturnType<typeof useSignInMethods>;
  guest: Guest;
  returnSlot?: HTMLDivElement | null;
  dismissReturn?: () => void;
  meridian: boolean;
  disabled: boolean;
  signingOut: boolean;
  onSignOut: () => void;
};

function DiscordSocial({ disabled }: { disabled: boolean }) {
  const [value, setValue] = useState<Awaited<ReturnType<typeof api.discordSocial>>>();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api.discordSocial().then(result => { if (active) setValue(result); })
      .catch(() => { if (active) setError("Couldn’t load Discord notification settings."); });
    return () => { active = false; };
  }, []);

  async function change(update: Parameters<typeof api.setDiscordSocial>[0]) {
    setSaving(true);
    setError("");
    try {
      setValue(await api.setDiscordSocial(update));
    } catch {
      setError("Couldn’t confirm your Discord settings. Reopen account settings to check.");
    } finally {
      setSaving(false);
    }
  }

  return <section className="account-summary account-discord" aria-label="Private Discord notifications">
    <h3>Private Discord notifications</h3>
    {value && typeof value.notifications_enabled === "boolean" && <>
      <label>
        <input type="checkbox" checked={value.notifications_enabled} disabled={disabled || saving}
          onChange={e => void change({ notifications_enabled: e.currentTarget.checked })} />
        Send me Discord notifications
      </label>
      {!value.notifications_enabled && <p role="status">Discord notifications are muted. Your choices below are saved.
        You can still check invitations and friend requests in the lobby.</p>}
    </>}
    {value && !value.private_notices && <p>Private threads are currently unavailable.
      You can still mute notifications.</p>}
    {error && <p role="alert">{error}</p>}
    <DiscordInvites disabled={disabled} />
    {value && <label>
      <input type="checkbox" checked={value.friend_requests} disabled={disabled || saving}
        onChange={e => void change({ friend_requests: e.currentTarget.checked })} />
      Notify me about friend requests
    </label>}
    <p>Each notice opens a private thread for eligible Null Priority server members. Members of the thread
      can reply. Server administrators and people with Manage Threads permission can also see it.</p>
    <details>
      <summary>When threads close</summary>
      <p>The app archives a thread when the request or invitation is resolved, becomes invalid,
        or reaches the server’s time limit. The default is seven days from creation.
        Game invitations can expire sooner.</p>
    </details>
    {value && <>
      <h3>Discord availability</h3>
      <label>
        <input type="checkbox" checked={value.offline_invites}
          disabled={disabled || saving}
          onChange={e => void change({ offline_invites: e.currentTarget.checked })} />
        Let friends invite me when I’m online on Discord
      </label>
      <p>When you’re away from the app, friends can invite you if Discord shows you as Online.
        You both need linked accounts and Null Priority server membership.
        Idle, Do Not Disturb and Invisible don’t count. In-app availability and notifications are separate.</p>
      {!value.available && <p className="account-status">Discord status checks are unavailable. You can still change this preference.</p>}
    </>}
  </section>;
}

function DiscordInvites({ disabled }: { disabled: boolean }) {
  const [setting, setSetting] = useState<{ enabled: boolean; available: boolean }>();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api.discordInvites().then(value => { if (active) setSetting(value); })
      .catch(() => { if (active) setError("Couldn’t load Discord invitation settings."); });
    return () => { active = false; };
  }, []);

  async function update(enabled: boolean) {
    setSaving(true);
    setError("");
    try {
      setSetting(await api.setDiscordInvites(enabled));
    } catch {
      setError("Couldn’t confirm this change. Reopen account settings to check.");
    } finally {
      setSaving(false);
    }
  }

  if (!setting && !error) return null;
  return <>
    {setting && <label>
      <input type="checkbox" disabled={disabled || saving} checked={setting.enabled}
        onChange={event => void update(event.currentTarget.checked)} />
      Notify me about online game invitations
    </label>}
    {error && <p role="alert">{error}</p>}
  </>;
}

export function AccountSettings({ account, methods, guest, returnSlot, dismissReturn,
  meridian, disabled, signingOut, onSignOut }: Props) {
  const { edit } = useProfileEditor();
  const [open, setOpen] = useState(Boolean(methods.problem));
  const [warning, setWarning] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const linked = linkedMethods(guest);
  const discord = linked.includes("discord");
  const busy = disabled || methods.busy || signingOut;

  useLayoutEffect(() => {
    if (open) {
      if (!dialog.current?.open) dialog.current?.showModal();
      title.current?.focus();
    }
  }, [open, warning]);

  function focusAccount() {
    const menu = opener.current?.closest("details");
    if (menu && !menu.open) menu.querySelector("summary")?.focus();
    else opener.current?.focus();
  }

  function close() {
    dialog.current?.close();
    setOpen(false);
    setWarning(false);
    methods.setProblem("");
    focusAccount();
  }

  function signOut() {
    if (busy) return;
    if (!linked.length && !warning) {
      setOpen(true);
      setWarning(true);
      return;
    }
    close();
    onSignOut();
  }

  const canLink = Object.values(methods.available ?? {}).some(Boolean);
  const expiry = new Date(guest.expires_at);
  return <>
    {returnSlot && dismissReturn && !linked.length && !open && !methods.problem && methods.available &&
      expiry.getTime() > Date.now() && createPortal(
      <aside className="guest-return" aria-label="Returning guest" data-testid="guest-return">
        <p><strong>Welcome back!</strong> {methods.available.discord
          ? "Link Discord to keep playing on any device."
          : canLink ? "Link a sign-in method to keep access to your decks and games."
            : "You’re signed in as a guest on this browser."}</p>
        <div>
          {canLink && <button type="button" disabled={busy} aria-haspopup="dialog"
            onClick={() => { dismissReturn(); setOpen(true); }}>Link a sign-in method</button>}
          <button type="button" className="secondary-button" disabled={busy}
            onClick={() => { dismissReturn(); focusAccount(); }}>Not now</button>
          <button type="button" className="quiet-button" disabled={busy} aria-haspopup="dialog"
            onClick={() => { dismissReturn(); setWarning(true); setOpen(true); }}>Not you?</button>
        </div>
      </aside>, returnSlot)}
    {!open && methods.problem && <p role="alert" data-testid={isConflict(methods.problem) ? "account-conflict" : undefined}>{methods.problem}</p>}
    <button type="button" className="secondary-button" ref={opener} data-testid="account-settings"
      aria-haspopup="dialog" disabled={busy} onClick={() => setOpen(true)}>Account settings</button>
    {!open && <button type="button" className="secondary-button" data-testid="menu-sign-out"
      aria-haspopup={!linked.length ? "dialog" : undefined} disabled={busy} onClick={signOut}>{signingOut ? "Signing out…" : "Sign out"}</button>}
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
          {!warning && <button className="secondary-button account-edit" type="button" disabled={busy}
            data-testid="account-edit-profile" aria-haspopup="dialog" onClick={() => { close(); edit(); }}>Edit profile</button>}
          <button type="button" className="quiet-button account-close" disabled={busy}
            onClick={close} aria-label="Close account settings">×</button>
        </header>
        {warning ? <div data-testid="guest-logout-warning" className="account-warning">
          <p><strong>You won’t be able to sign back in to this guest account.</strong> You’ll lose access to its
            decks, games and campaign. Your display name can’t restore them.</p>
          {methods.available?.discord && <>
            <p>Link Discord to keep this guest. If you already have a different Discord-linked account,
              sign out and sign in to that account instead.</p>
            <button type="button" disabled={busy} onClick={() => { setWarning(false); void methods.start("discord", true); }}>
              Link Discord account
            </button>
          </>}
          <button type="button" className="secondary-button" data-testid="keep-guest" disabled={busy} onClick={() => setWarning(false)}>
            {methods.available?.discord ? "Review account settings" : canLink ? "Link a sign-in method" : "Review sign-in options"}
          </button>
          <div className="account-warning-actions">
            <button type="button" className="secondary-button" disabled={busy} onClick={close}>Cancel</button>
            <button type="button" className="quiet-button account-exit" data-testid="confirm-guest-logout"
              disabled={busy} onClick={signOut}>Sign out anyway</button>
          </div>
        </div> : <>
          <div className="account-columns">
            <div className="account-summary">
              <h3>{linked.length ? "Sign-in methods" : "Keep your guest account"}</h3>
              <p>{linked.length
                ? "Use any linked method on another device. Linking a new one keeps this account and its decks."
                : "Link a method to recover your decks and settings after signing out, clearing cookies or changing devices."}</p>
              <SignInMethods methods={methods} guest={guest} disabled={disabled || signingOut} />
              <SystemColorSettings account={account} disabled={busy} />
              {discord && <PersonalModelSettings />}
              {discord && <AccountAudio />}
            </div>
            {discord ? <DiscordSocial key={guest.guest_id} disabled={busy} /> : <AccountAudio expanded />}
          </div>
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

import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";
import { ApiError, type Guest } from "../api";
import { linkedMethods, names } from "../account/auth";
import {
  preview, readAppearance, saveAppearance, sourcesFor,
  type Appearance, type Draft, type Field, type Media, type Source,
} from "./appearance";
import { ProfileBanner } from "./ProfileBanner";
import { checkImage } from "./profileImage";
import "./profile-editor.css";

const fields = ["display_name", "avatar", "banner"] as const;
const labels = { display_name: "Display name", avatar: "Profile image", banner: "Lobby banner" };
const sizes = { avatar: "384 × 384", banner: "1600 × 480" };

type Props = {
  guest: Guest;
  meridian: boolean;
  onClose: () => void;
  onSave: (value: Appearance) => void;
};

export function ProfileEditor({ guest, meridian, onClose, onSave }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [row, setRow] = useState<Appearance | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState("");
  const [conflict, setConflict] = useState(false);
  const [busy, setBusy] = useState<Media | "save" | null>(null);

  useLayoutEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setError("");
    setConflict(false);
    setRow(null);
    setDraft(null);
    void readAppearance(guest.guest_id, controller.signal).then(value => {
      if (controller.signal.aborted) return;
      setRow(value);
      setDraft({ sources: value.sources, name: value.custom.display_name });
    }).catch(() => {
      if (!controller.signal.aborted) setError("Couldn’t load your profile. Try again.");
    });
    return () => controller.abort();
  }, [attempt, guest.guest_id]);

  function setSource(field: Field, source: Source) {
    if (!draft || busy) return;
    setError("");
    setDraft({ ...draft, sources: { ...draft.sources, [field]: source } });
  }

  async function choose(field: Media, file: File) {
    if (!draft || busy) return;
    setBusy(field);
    setError("");
    try {
      await checkImage(file);
      setDraft({ ...draft, [field]: file });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn’t load this image.");
    } finally {
      setBusy(null);
    }
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!draft || !row || busy || conflict) return;
    if (draft.sources.display_name === "custom" && !draft.name.trim()) {
      setError("Enter a display name.");
      return;
    }
    setBusy("save");
    setError("");
    try {
      onSave(await saveAppearance(row, draft));
    } catch (caught) {
      const stale = caught instanceof ApiError && caught.status === 409;
      setConflict(stale);
      setError(stale ? "Your profile changed elsewhere. Reload to review the newer version before editing again."
        : caught instanceof ApiError && [400, 413, 422].includes(caught.status)
          ? "Check the name and image requirements. Nothing was saved."
          : "Couldn’t save your profile. Check your connection and try again.");
    } finally {
      setBusy(null);
    }
  }

  const shown = row && draft && preview(row, draft);
  const dirty = row && draft && fields.some(field =>
    row.sources[field] !== draft.sources[field] || (draft.sources[field] === "custom" &&
      (field === "display_name" ? draft.name.trim() !== row.custom.display_name : draft[field] !== undefined)));
  const linked = linkedMethods(guest);
  const locked = busy !== null;

  return createPortal(
    <dialog ref={dialog} className="profile-editor" data-testid="profile-editor"
      data-meridian-lobby={meridian || undefined} aria-labelledby="profile-editor-title"
      onCancel={event => { event.preventDefault(); if (!locked) onClose(); }}>
      <form onSubmit={save}>
        <header>
          <h2 id="profile-editor-title">Edit profile</h2>
          <button className="quiet-button" type="button" onClick={onClose}
            disabled={locked} aria-label="Close profile editor">×</button>
        </header>
        <div className="profile-editor-body">
          {!row && !error && <p role="status">Loading profile…</p>}
          {row && draft && shown && <>
            <ProfileBanner {...shown} />
            <p>{linked.length
              ? "Choose a source for each field. Synced fields refresh when you sign in with that provider. Your own choices stay saved."
              : "Set your own profile, or link a provider in Account settings to use its name or photos."}</p>
            <p className="profile-size-note">Still JPEG, PNG or WebP · Up to 2 MiB and 12 megapixels each. Images are cropped from the center.</p>
            {fields.map(field => {
              const selected = draft.sources[field];
              const choices = sourcesFor(row, guest, field);
              const unavailable = selected !== "custom" && !choices.includes(selected);
              const missing = linked.filter(p => p !== "email" && !choices.includes(p)).map(p => names[p]);
              return <div key={field} className="profile-field">
                <div className="profile-field-heading">
                  <h3>{labels[field]}</h3>
                  <select aria-label={labels[field] + " source"} data-testid={"source-" + field}
                    value={selected} disabled={locked || (choices.length === 0 && !unavailable)}
                    onChange={event => setSource(field, event.currentTarget.value as Source)}>
                    <option value="custom">{field === "display_name" ? "My own name" : "My own image"}</option>
                    {unavailable && <option value={selected} disabled>{selected} unavailable</option>}
                    {choices.map(provider => <option value={provider} key={provider}>Sync with {names[provider]}</option>)}
                  </select>
                </div>
                {selected === "custom" && (field === "display_name" ?
                  <input value={draft.name} aria-label="Display name" autoComplete="nickname" required
                    data-testid="profile-name" maxLength={40} disabled={locked}
                    onChange={event => { setDraft({ ...draft, name: event.currentTarget.value }); setError(""); }} />
                  : <div className="profile-upload">
                    <label className="profile-file">
                      {busy === field ? "Checking image…" : shown[field] ? "Replace image" : "Upload image"}
                      <input type="file" data-testid={"upload-" + field} aria-label={"Upload " + labels[field].toLowerCase()}
                        accept="image/jpeg,image/png,image/webp" disabled={locked}
                        onChange={event => {
                          const file = event.currentTarget.files?.[0];
                          event.currentTarget.value = "";
                          if (file) void choose(field, file);
                        }} />
                    </label>
                    <small>{sizes[field]} px</small>
                    {shown[field] && <button type="button" className="quiet-button" disabled={locked}
                      data-testid={"remove-" + field} aria-label={"Remove " + labels[field].toLowerCase()}
                      onClick={() => { setDraft({ ...draft, [field]: null }); setError(""); }}>Remove</button>}
                  </div>)}
                {unavailable && <p>That provider no longer supplies this field. Choose your own value or another source.</p>}
                {!unavailable && missing.length > 0 && <p>
                  No {labels[field].toLowerCase()} from {missing.join(" or ")}.
                </p>}
              </div>;
            })}
          </>}
        </div>
        <footer>
          {error && <p role="alert">{error}</p>}
          <div>
            <button className="quiet-button" type="button" onClick={onClose} disabled={locked}>Cancel</button>
            {conflict || (!row && error)
              ? <button type="button" disabled={locked} onClick={() => setAttempt(value => value + 1)}>Reload profile</button>
              : <button type="submit" data-testid="save-profile" disabled={locked || !dirty}>
                {busy === "save" ? "Saving…" : "Save changes"}
              </button>}
          </div>
        </footer>
      </form>
    </dialog>, document.body,
  );
}

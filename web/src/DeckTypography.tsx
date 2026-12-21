import { defaultTypography } from "./artworkTemplates";
import { useEffect, useRef, useState } from "react";
import { request } from "./api";
import type { ArtworkGenerationStatus } from "./artworkGeneration";
import "./deck-typography.css";

export type Profile = {
  mode: "auto" | "strict" | "balanced" | "expressive";
  family: "serif" | "sans" | "mono";
  title_case: "canonical" | "upper" | "small_caps";
  title_size: number; type_size: number; rules_size: number; stats_size: number;
  weight: number; line_height: number; max_reduction: number;
};
type Settings = { profile: Profile; reference_url: string };
const sizes = [
  ["title_size", "Title", 48, 96], ["type_size", "Type line", 32, 64],
  ["rules_size", "Rules", 32, 60], ["stats_size", "Stats", 44, 88],
  ["line_height", "Line height", 1, 1.5], ["max_reduction", "Max shrink (%)", 0, 25],
] as const;
const modes = { auto: "Auto", strict: "Strict", balanced: "Balanced", expressive: "Expressive" };
const families = { serif: "Serif", sans: "Sans serif", mono: "Monospace" };
const cases = { canonical: "As printed", upper: "Uppercase", small_caps: "Small caps" };

export function TypographyResult({ check }: { check: ArtworkGenerationStatus["typography_check"] }) {
  if (!check) return null;
  return <div className="type-result" role="status">
    <strong>Typography · {check.mode} · {check.status === "pass" ? "Passed" :
      check.status === "review" ? "Review needed" : "Unverified"}</strong>
    {check.warnings.map((note, index) => <div key={index}>{note}</div>)}
  </div>;
}

export type TypographyDeck = { path: string; revision: string; onSaved: () => void };
export function DeckTypography({ deck, value, onChange, disabled }: {
  deck?: TypographyDeck; value?: Profile; onChange: (profile?: Profile) => void; disabled: boolean;
}) {
  const [saved, setSaved] = useState<Settings>();
  const [open, setOpen] = useState(false);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [updated, setUpdated] = useState(false);
  const [preview, setPreview] = useState<Settings>();
  const fields = useRef<HTMLFieldSetElement>(null);
  const draft = value ?? saved?.profile ?? defaultTypography;
  const dirty = JSON.stringify(saved?.profile) !== JSON.stringify(draft);
  async function sync(profile?: Profile) {
    if (!deck || working) return;
    setWorking(true);
    setError("");
    try {
      const result = await request<Settings>(deck.path + "/typography", profile
        ? { method: "PUT", body: JSON.stringify({ deck_revision: deck.revision, profile }) }
        : { cache: "no-store" });
      setSaved(result);
      setUpdated(Boolean(profile));
      if (profile) deck.onSaved();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load deck typography.");
    } finally { setWorking(false); }
  }
  useEffect(() => {
    setPreview(undefined);
    if (!deck || !open || !saved || !dirty || fields.current?.querySelector(":invalid")) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      void request<Settings>(deck.path + "/typography/preview", {
        method:"POST", signal:controller.signal, body:JSON.stringify({deck_revision:deck.revision, profile:draft}),
      }).then(result => { if (!controller.signal.aborted) setPreview(result); })
        .catch(() => { if (!controller.signal.aborted) setError("Could not preview this typography."); });
    }, 350);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [open, saved, dirty, deck?.path, deck?.revision, JSON.stringify(draft)]);
  function setDraft(next: Profile) {
    setUpdated(false);
    setError("");
    onChange(next);
  }
  function choice(field: "mode" | "family" | "title_case", label: string, options: Record<string, string>) {
    return draft && <label>{label}<select value={draft[field]}
      onChange={e => setDraft({ ...draft, [field]: e.currentTarget.value })}>
      {Object.entries(options).map(([key, text]) => <option key={key} value={key}>{text}</option>)}
    </select></label>;
  }

  return <details className="deck-typography" onToggle={event => {
    setOpen(event.currentTarget.open);
    if (deck && event.currentTarget.open && !saved && !working) void sync();
  }}>
    <summary>Typography · {value ? modes[value.mode] : deck ? "Deck default" : "Auto"}</summary>
    {error && <p className="error-banner" role="alert">{error}</p>}
    {deck && !saved && (working ? <p role="status">Loading typography…</p> :
      <button type="button" onClick={() => void sync()}>Retry</button>)}
    {(!deck || saved) && <div className="type-layout">
      <fieldset ref={fields} disabled={disabled || working}>
        <legend>Recipe typography</legend>
        <p>Auto uses Strict for integrated lettering and Balanced otherwise. Sizes are targets in pixels on a 1008 × 1408 card. Generated lettering can vary.</p>
        <div className="type-fields">
          {choice("mode", "Consistency", modes)}
          {choice("family", "Font family", families)}
          {choice("title_case", "Title case", cases)}
          <label>Title weight<select value={draft.weight} onChange={e => setDraft({ ...draft, weight: Number(e.currentTarget.value) })}>
            {[400, 500, 600, 700, 800].map(weight => <option key={weight}>{weight}</option>)}
          </select></label>
          {sizes.map(([key, label, min, max]) => <label key={key}>{label}
            <input type="number" required min={min} max={max} step={key === "line_height" ? .01 : 1}
              value={Number.isFinite(draft[key]) ? draft[key] : ""}
              onChange={e => setDraft({ ...draft, [key]: e.currentTarget.valueAsNumber })} />
          </label>)}
        </div>
        <div className="deck-artwork-actions">
          {deck && <button type="button" disabled={!dirty} onClick={() => {
            if (!fields.current?.querySelector(":invalid")) void sync(draft);
          }}>Save deck typography</button>}
          <button type="button" className="quiet-button" disabled={!value}
            onClick={() => { setUpdated(false); onChange(undefined); }}>{deck ? "Use deck default" : "Use template default"}</button>
        </div>
        {deck && <small role="status">{working ? "Saving…" : updated ? "Saved for future renders. Existing artwork is unchanged."
          : "Edits apply to this recipe. Save as the deck default to use these settings in other recipes."}</small>}
      </fieldset>
      {deck && <figure>
        <figcaption>Typography reference</figcaption>
        {(dirty ? preview : saved) && <img src={(dirty ? preview : saved)?.reference_url} alt="Shared visual reference for deck lettering" />}
      </figure>}
    </div>}
  </details>;
}

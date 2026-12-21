import { useState } from "react";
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

export function DeckTypography({ path, revision, disabled, onSaved }: { path: string; revision: string; disabled: boolean; onSaved: () => void }) {
  const [saved, setSaved] = useState<Settings>();
  const [draft, setDraft] = useState<Profile>();
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [updated, setUpdated] = useState(false);
  const dirty = JSON.stringify(saved?.profile) !== JSON.stringify(draft);
  async function sync(profile?: Profile) {
    if (working) return;
    setWorking(true);
    setError("");
    try {
      const result = await request<Settings>(path + "/typography", profile
        ? { method: "PUT", body: JSON.stringify({ deck_revision: revision, profile }) }
        : { cache: "no-store" });
      setSaved(result);
      setDraft(result.profile);
      setUpdated(Boolean(profile));
      if (profile) onSaved();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load deck typography.");
    } finally { setWorking(false); }
  }
  function choice(field: "mode" | "family" | "title_case", label: string, options: Record<string, string>) {
    return draft && <label>{label}<select value={draft[field]}
      onChange={e => setDraft({ ...draft, [field]: e.currentTarget.value })}>
      {Object.entries(options).map(([key, text]) => <option key={key} value={key}>{text}</option>)}
    </select></label>;
  }

  return <details className="deck-typography" onToggle={event => {
    if (event.currentTarget.open && !saved && !working) void sync();
  }}>
    <summary>Deck typography {dirty ? "· Unsaved" : saved && "· " + modes[saved.profile.mode]}</summary>
    {error && <p className="error-banner" role="alert">{error}</p>}
    {!draft && (working ? <p role="status">Loading typography…</p> :
      <button type="button" onClick={() => void sync()}>Retry</button>)}
    {draft && saved && <form onSubmit={event => {
      event.preventDefault();
      if (dirty && !disabled) void sync(draft);
    }}>
      <fieldset disabled={disabled || working}>
        <legend>New single cards and deck runs</legend>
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
          <button type="submit" disabled={!dirty}>Save deck typography</button>
          <button type="button" className="quiet-button" disabled={!dirty} onClick={() => setDraft(saved.profile)}>Revert</button>
        </div>
        <small role="status">{working ? "Saving…" : dirty ? "Save before generating to use your changes."
          : updated ? "Saved for future renders. Existing artwork is unchanged." : "Changes apply to future renders only."}</small>
      </fieldset>
      <figure>
        <figcaption>Saved reference</figcaption>
        <img src={saved.reference_url} alt="Shared visual reference for deck lettering" />
      </figure>
    </form>}
  </details>;
}

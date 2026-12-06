import { useEffect, useState, type FormEvent } from "react";
import { request } from "./api";

export const studioFocusLabels = {
  effects: "Effects and depth", foreground: "Foreground layer", style: "Illustration style",
  frame: "Frame and rules panel", lighting: "Lighting and palette", composition: "Composition",
  lettering: "Lettering",
} as const;
export type StudioFocus = keyof typeof studioFocusLabels;
export type StudioAdjustment = {
  focus: StudioFocus; note: string; useRecipe: boolean;
  placement?: { opacity: number; horizontal: number; vertical: number };
};

const suggestions: Record<StudioFocus, Array<[string, string]>> = {
  effects: [
    ["Push beyond the rail", "Extend one existing form across the nearest rail. Preserve its anatomy and light, and keep the artwork continuous at the crossing."],
    ["Move glow behind the subject", "Put the main glow behind the subject and frame. Keep the front plane clear except for the existing solid silhouette."],
    ["Remove stray swipes", "Remove detached flashes and extra arcs. Keep only effects visibly connected to their source."],
  ],
  foreground: [
    ["Bring one feature forward", "Make one connected crossing reach farther past the rail. Keep other crossings at their existing strength."],
    ["Rebalance the crossing", "Reduce the brightness and size of the front effect while preserving its location, trajectory and natural taper."],
    ["Clear the foreground", "Remove the foreground effect layer. The illustration and frame should remain intact."],
  ],
  style: [["Blend more subtly", "Make the secondary style a restrained accent. Keep the primary picture structure dominant."]],
  frame: [["Frost the rules panel", "Show a faint, even impression of the artwork through the panel. Keep a crisp border and strong text contrast."]],
  lighting: [["Separate the silhouette", "Create a subtle rim light that follows the existing light direction and separates the focal form from its background."]],
  composition: [["Pull the subject forward", "Increase the subject's scale slightly while preserving anatomy and keeping the entire focal feature readable at card size."]],
  lettering: [["Improve card-size readability", "Increase the text contrast and clean up spacing. Preserve the exact names, cost, type, rules, and stats."]],
};

export function ArtworkDraftAdjustments({ disabled, editableLayers, hasRecipe, onApply, onEditRecipe }: {
  disabled: boolean; editableLayers: boolean; hasRecipe: boolean; onApply: (adjustment: StudioAdjustment) => void;
  onEditRecipe: () => void;
}) {
  const [focus, setFocus] = useState<StudioFocus>("effects");
  const [note, setNote] = useState("");
  const [useRecipe, setUseRecipe] = useState(true);
  const [placeLayer, setPlaceLayer] = useState(false);
  const [placement, setPlacement] = useState({ opacity: 100, horizontal: 0, vertical: 0 });
  const placementOnly = focus === "foreground" && placeLayer;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled) return;
    if (placementOnly) onApply({ focus, note: "Apply the selected position and opacity to the existing foreground.",
      useRecipe: false, placement });
    else if (note.trim()) onApply({ focus, note: note.trim(), useRecipe: hasRecipe && useRecipe });
  }

  return <form className="artwork-draft-adjustments" aria-label="Refine this draft" onSubmit={submit}>
    <h4>Refine this draft</h4>
    <label>Adjustment focus<select disabled={disabled} value={focus}
      onChange={(event) => { setFocus(event.target.value as StudioFocus); setNote(""); }}>
      {Object.entries(studioFocusLabels).filter(([id]) => id !== "foreground" || editableLayers)
        .map(([id, label]) => <option key={id} value={id}>{label}</option>)}
    </select></label>
    {focus === "foreground" && <>
      <label className="deck-artwork-check">
        <input type="checkbox" checked={placeLayer} disabled={disabled}
          onChange={(event) => setPlaceLayer(event.target.checked)} /> Move or fade the existing effect
      </label>
      <small>The same illustration and frame will be reused.</small>
    </>}
    {placementOnly ? <div className="artwork-foreground-placement">
      {([
        ["opacity", "Foreground opacity", 0, 100, 5],
        ["horizontal", "Horizontal shift", -10, 10, 1],
        ["vertical", "Vertical shift", -10, 10, 1],
      ] as const).map(([key, label, min, max, step]) => <label key={key}>{label}
        <input type="range" min={min} max={max} step={step} value={placement[key]} disabled={disabled}
          onChange={(event) => setPlacement({ ...placement, [key]: Number(event.target.value) })} />
        <output>{placement[key]}%</output>
      </label>)}
    </div> : <>
    <div className="deck-artwork-actions" aria-label="Suggested adjustments">
      {suggestions[focus].map(([label, instruction]) => <button key={label} type="button" className="quiet-button"
        disabled={disabled} onClick={() => setNote(instruction)}>{label}</button>)}
    </div>
    <label>What should change?
      <textarea rows={3} maxLength={1000} value={note} onChange={(event) => setNote(event.target.value)} disabled={disabled}
        placeholder="Name the change and any detail you want to keep." />
    </label>
    {hasRecipe && <label className="deck-artwork-check">
      <input type="checkbox" checked={useRecipe} disabled={disabled}
        onChange={(event) => setUseRecipe(event.target.checked)} /> Use the current recipe for this adjustment
    </label>}
    </>}
    <div className="deck-artwork-actions">
      <button type="submit" disabled={disabled || (!placementOnly && !note.trim())}>Create revised draft</button>
      <button type="button" className="secondary-button" disabled={disabled} onClick={onEditRecipe}>Edit recipe</button>
    </div>
  </form>;
}

export function ArtworkBeforeImage({ path, immediate, name }: { path?: string; immediate?: string; name: string }) {
  const [src, setSrc] = useState<string>();
  const [error, setError] = useState(false);
  useEffect(() => {
    if (immediate || !path) return;
    const controller = new AbortController();
    void request<{ png: string }>(path, { signal: controller.signal }).then(({ png }) => {
      if (!controller.signal.aborted) setSrc("data:image/png;base64," + png);
    }).catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [path, immediate]);
  const image = immediate ?? src;
  return <div>
    <strong>Before this edit</strong>
    {image ? <img className="artwork-studio-original" src={image} alt={"Previous draft for " + name} />
      : <div className="artwork-studio-original artwork-studio-original-unavailable" role="status">
        {error ? "Earlier draft unavailable" : "Loading earlier draft…"}
      </div>}
  </div>;
}

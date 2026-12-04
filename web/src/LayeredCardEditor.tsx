import { useEffect, useState } from "react";
import type { ArtworkFace } from "./ArtworkCardFace";
import { composeTransparentCard, type LetteringProofRows } from "./cardLettering";
import { defaultOverartLettering, overartTrimInset, suggestOverartLettering } from "./overartGeometry";
import { defaultPicturePlacement } from "./overartSourcePicture";
import { downloadPrintPortrait } from "./printPortrait";
import { overframeTitleBounds } from "./printedTitle";

export function LayeredCardEditor({ face, currentArtwork, initialTitle, initialRow, isOverartBlank, hasExtendedArt, disabled, onReview }: {
  face: ArtworkFace; currentArtwork: string; initialTitle: string; initialRow: number;
  isOverartBlank: boolean; hasExtendedArt: boolean; disabled: boolean;
  onReview?: (image: string, title: string, rows: LetteringProofRows) => Promise<void>;
}) {
  const [backing, setBacking] = useState<File>();
  const [useCurrent, setUseCurrent] = useState(isOverartBlank);
  const [foreground, setForeground] = useState<File>();
  const [underprint, setUnderprint] = useState<File>();
  const [title, setTitle] = useState(initialTitle);
  const [titleSource, setTitleSource] = useState<File>();
  const [titleBounds, setTitleBounds] = useState(overframeTitleBounds);
  const [row, setRow] = useState(String(initialRow));
  const [layout, setLayout] = useState(defaultOverartLettering);
  const [originalPicture, setOriginalPicture] = useState<File>();
  const [picturePlacement, setPicturePlacement] = useState(defaultPicturePlacement);
  const [inset, setInset] = useState(hasExtendedArt ? overartTrimInset : 0);
  const [result, setResult] = useState<Awaited<ReturnType<typeof composeTransparentCard>>>();
  const [error, setError] = useState("");
  const [working, setBusy] = useState(false);
  const [detecting, setDetecting] = useState(isOverartBlank);
  const [geometryKey, setGeometryKey] = useState(0);
  const busy = disabled || working || detecting;

  useEffect(() => {
    if (!isOverartBlank) return;
    let current = true;
    setDetecting(true);
    void suggestOverartLettering(currentArtwork, initialRow, inset).then(suggestion => {
      if (!current) return;
      setLayout(suggestion.layout);
      setRow(String(suggestion.row));
      setResult(undefined);
    }).catch(() => {
      if (current) setError("Couldn’t find the lettering positions. Adjust them to fit this blank.");
    }).finally(() => { if (current) setDetecting(false); });
    return () => { current = false; };
  }, [currentArtwork, geometryKey, initialRow, inset, isOverartBlank]);

  async function compose() {
    if ((!backing && !useCurrent) || busy) return;
    setBusy(true);
    setError("");
    try {
      const file = useCurrent
        ? new File([await (await fetch(currentArtwork)).blob()], "backing.png", { type: "image/png" })
        : backing!;
      setResult(await composeTransparentCard(file, foreground, face, title, Number(row),
        titleSource ? { file: titleSource, bounds: titleBounds } : undefined, isOverartBlank ? layout : undefined, inset,
        originalPicture ? { file: originalPicture, placement: picturePlacement } : undefined,
        isOverartBlank ? underprint : undefined));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn’t make the card layers.");
    } finally {
      setBusy(false);
    }
  }

  async function downloadPrintProof() {
    if (!result || busy) return;
    setBusy(true);
    setError("");
    try {
      await downloadPrintPortrait(result.image, title.trim() || face.name, true);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn’t make the print proof.");
    } finally {
      setBusy(false);
    }
  }

  async function reviewComposite() {
    if (!onReview || !result || busy) return;
    setBusy(true);
    setError("");
    try {
      await onReview(result.image, title.trim(), result.proof);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn’t import the card for text verification.");
    } finally {
      setBusy(false);
    }
  }

  return <details className="deck-artwork-earlier" open={isOverartBlank || undefined}>
    <summary>{isOverartBlank ? "Apply MTG lettering" : "Transparent PNG lettering"}</summary>
    <p>{isOverartBlank ? "Check the blank for artwork overlap and clear space for the text before applying the selected MTG face."
      : "Start with a text-free card backing. Artwork stays below the printed fields in the preview."}</p>
    {!isOverartBlank && <><label>Text-free backing image
      <input type="file" accept="image/png,image/jpeg" disabled={busy || useCurrent}
        onChange={event => { setBacking(event.currentTarget.files?.[0]); setResult(undefined); }} />
    </label>
    <label className="deck-artwork-check">
      <input type="checkbox" checked={useCurrent} disabled={busy}
        onChange={event => { setUseCurrent(event.currentTarget.checked); setResult(undefined); }} />
      Use the selected image as the text-free backing
    </label></>}
    <label>Foreground artwork PNG (optional)
      <input type="file" accept="image/png" disabled={busy}
        onChange={event => { setForeground(event.currentTarget.files?.[0]); setResult(undefined); }} />
    </label>
    {isOverartBlank && <label>Rules underprint PNG (optional)
      <input type="file" accept="image/png" disabled={busy}
        onChange={event => { setUnderprint(event.currentTarget.files?.[0]); setResult(undefined); }} />
    </label>}
    {isOverartBlank && <details>
      <summary>Preserve the original picture</summary>
      <p>Align the exact cropped artwork over the generated blank. Its center stays intact and the edges blend into the extension.</p>
      <label>Original cropped illustration
        <input type="file" accept="image/png,image/jpeg" disabled={busy}
          onChange={event => { setOriginalPicture(event.currentTarget.files?.[0]); setResult(undefined); }} />
      </label>
      {originalPicture && <div className="deck-artwork-fields">
        {([["left", "Picture left", 0, 75], ["top", "Picture top", 0, 75], ["width", "Picture width", 25, 100],
          ["feather", "Blend at picture edges", 1, 12]] as const).map(([field, label, min, max]) => <label key={field}>
          {label} (%)
          <input type="number" min={min} max={max} step={.1} disabled={busy}
            value={Number.isFinite(picturePlacement[field]) ? picturePlacement[field] : ""}
            onChange={event => { setPicturePlacement({ ...picturePlacement, [field]: event.currentTarget.valueAsNumber }); setResult(undefined); }} />
        </label>)}
      </div>}
    </details>}
    <label>Layered card title
      <input value={title} maxLength={80} disabled={busy}
        onChange={event => { setTitle(event.target.value); setResult(undefined); }} />
    </label>
    <label>Original printing for the gold title (optional)
      <input type="file" accept="image/png,image/jpeg" disabled={busy}
        onChange={event => { setTitleSource(event.currentTarget.files?.[0]); setResult(undefined); }} />
    </label>
    {titleSource && <details>
      <summary>Adjust original title crop</summary>
      <p>Crop around the printed gold title and its outline. Keep other symbols outside the crop.</p>
      <div className="deck-artwork-fields">
        {([["left", "Left edge"], ["top", "Top edge"], ["right", "Right edge"], ["bottom", "Bottom edge"]] as const)
          .map(([edge, label]) => <label key={edge}>{label} (% of card)
            <input type="number" min={0} max={100} step={.1}
              value={Number.isFinite(titleBounds[edge]) ? titleBounds[edge] : ""} disabled={busy}
              onChange={event => {
                setTitleBounds({ ...titleBounds, [edge]: event.currentTarget.valueAsNumber });
                setResult(undefined);
              }} />
          </label>)}
      </div>
    </details>}
    <label>{isOverartBlank ? "MTG subtitle row (% from top)" : "Layered subtitle and mana row (% from top)"}
      <input type="number" min={8} max={25} step={isOverartBlank ? .1 : 1} value={row} disabled={busy}
        onChange={event => { setRow(event.target.value); setResult(undefined); }} />
    </label>
    {isOverartBlank && <details>
      <summary>Fit lettering to the blank</summary>
      <button type="button" className="secondary-button" disabled={busy}
        onClick={() => { setError(""); setGeometryKey(key => key + 1); }}>Find positions from the blank</button>
      <div className="deck-artwork-fields">
        {hasExtendedArt && <label>Trim inset (target % per edge)
          <input type="number" min={0} max={8} step={.1} disabled={disabled || working}
            value={Number.isFinite(inset) ? Math.round(inset * 100) / 100 : ""}
            onChange={event => { setInset(event.currentTarget.valueAsNumber); setResult(undefined); }} />
        </label>}
        {([["titleLeft", "Title left (% from left)", 4.5, 24], ["titleCenterY", "Title center (% from top)", 3.5, 10.8],
          ["titleHeight", "Title height (% of card)", 2.1, 4.3], ["typeTop", "Type line top (% from top)", 64, 85],
          ["statsDivider", "Stats divider (% from top)", 83, 94.5], ["rulesLeft", "Rules left (% from left)", 4.5, 24],
          ["rulesRight", "Rules right (% from left)", 86, 97],
          ["manaRight", "Mana right (% from left)", 42, 96], ["manaRow", "Mana center (% from top)", 7, 25],
          ["subtitleLeft", "MTG subtitle left (% from left)", 4.5, 30]] as const).map(([field, label, min, max]) => <label key={field}>
          {label}
          <input type="number" min={min} max={max} step={.1} disabled={busy}
            value={Number.isFinite(layout[field]) ? layout[field] : ""}
            onChange={event => {
              setLayout({ ...layout, [field]: event.currentTarget.valueAsNumber });
              setResult(undefined);
            }} />
        </label>)}
      </div>
    </details>}
    <button type="button" className="secondary-button" disabled={busy || (!backing && !useCurrent)}
      onClick={() => void compose()}>{isOverartBlank ? "Apply " + face.name : "Compose transparent card layers"}</button>
    {error && <p className="error-banner" role="alert">{error}</p>}
    {result && <>
      <img src={result.image} alt="Card assembled from separate artwork and lettering layers" />
      <a href={result.image} download="quorune-layered-card-draft.png">Download composite draft PNG</a>
      {result.expandedImage && <>
        <img src={result.expandedImage} alt="Overart extending outside the print trim" />
        <a href={result.expandedImage} download="quorune-expanded-overart.png">Download expanded overart PNG</a>
      </>}
      <button type="button" className="secondary-button" disabled={busy}
        onClick={() => void downloadPrintProof()}>Download 609.6 ppi print proof</button>
      {onReview && <button type="button" className="secondary-button" disabled={busy}
        onClick={() => void reviewComposite()}>Import for MTG text verification</button>}
      <ul>
        {result.layers.map(({ label, png }) => <li key={label}>
          <a href={png} download={label.toLowerCase().replace(/\s+/g, "-") + ".png"}>{label} PNG</a>
        </li>)}
      </ul>
    </>}
  </details>;
}

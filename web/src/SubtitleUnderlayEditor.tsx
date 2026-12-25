import { useState } from "react";
import { errorMessage } from "./api";
import { restoreSubtitleUnderlay, validSubtitleArea, type SubtitleProof } from "./subtitleUnderlay";

export function SubtitleUnderlayEditor({ image, initialRow, subtitle }: { image: string; initialRow: number; subtitle: string }) {
  const [file, setFile] = useState<File>();
  const [row, setRow] = useState(String(initialRow));
  const [width, setWidth] = useState("27");
  const [drop, setDrop] = useState("0.6");
  const [result, setResult] = useState<SubtitleProof>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const validArea = validSubtitleArea(Number(row), Number(width)) && drop !== "" && Number(drop) >= 0 && Number(drop) <= 1;

  async function restore() {
    if (!file || !validArea || busy) return;
    setBusy(true);
    setError("");
    try {
      setResult(await restoreSubtitleUnderlay(image, file, { text: subtitle, row: Number(row), width: Number(width), drop: Number(drop) }));
    } catch (caught) {
      setError(errorMessage(caught, "Couldn’t restore the source artwork."));
    } finally {
      setBusy(false);
    }
  }

  return <details className="deck-artwork-earlier">
    <summary>Restore artwork behind the subtitle</summary>
    <p>Use your matching authorized source image. Null Priority restores the artwork and places a transparent subtitle layer over it.</p>
    <label>Matching source image
      <input type="file" accept="image/png,image/jpeg" disabled={busy}
        onChange={event => { setFile(event.currentTarget.files?.[0]); setResult(undefined); }} />
    </label>
    <div className="deck-artwork-fields">
      <label>Subtitle center (% from top)
        <input type="number" min={8} max={25} step={1} value={row} disabled={busy}
          onChange={event => { setRow(event.target.value); setResult(undefined); }} />
      </label>
      <label>Move new subtitle down (% of card height)
        <input type="number" min={0} max={1} step={0.1} value={drop} disabled={busy}
          onChange={event => { setDrop(event.target.value); setResult(undefined); }} />
      </label>
      <label>Restoration width (% of card)
        <input type="number" min={15} max={45} step={1} value={width} disabled={busy}
          onChange={event => { setWidth(event.target.value); setResult(undefined); }} />
      </label>
    </div>
    <button type="button" className="secondary-button" disabled={!file || !validArea || busy}
      onClick={() => void restore()}>Preview restored subtitle</button>
    {error && <p role="alert" className="error-banner">{error}</p>}
    {result && <>
      <img src={result.image} alt="Card with restored source artwork behind the subtitle" />
      <a href={result.image} download="null-priority-restored-subtitle-draft.png">Download restored draft PNG</a>
      <a href={result.overlay} download="null-priority-transparent-subtitle.png">Download transparent subtitle PNG</a>
    </>}
  </details>;
}

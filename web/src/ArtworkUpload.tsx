import { useEffect, useRef, useState } from "react";
import { errorMessage } from "./api";
import type { ArtworkWorkspace } from "./deckArtworkWorkspace";
import { clamp } from "./tabletop/scene/atlas/motionMath";
import "./artwork-upload.css";

type Props = {
  cards: ArtworkWorkspace["cards"];
  initialOracle?: string;
  busy: boolean;
  onDirty?: (pending: boolean) => void;
  onImport: (oracle: string, face: number, png: string) => Promise<void>;
};

const centered = { x: .5, y: .5, zoom: 1 };
const polishFilter = "contrast(1.06) saturate(1.09)";

function geometry(image: HTMLImageElement, ratio: number, view: typeof centered) {
  const width = Math.min(image.naturalWidth, image.naturalHeight * ratio) / view.zoom;
  const height = width / ratio;
  const dx = Math.max(0, image.naturalWidth - width);
  const dy = Math.max(0, image.naturalHeight - height);
  return { x: dx * view.x, y: dy * view.y, width, height, dx, dy };
}

function draw(canvas: HTMLCanvasElement, image: HTMLImageElement, crop: ReturnType<typeof geometry>,
              scale: number, polish: boolean) {
  canvas.width = Math.max(1, Math.round(crop.width * scale));
  canvas.height = Math.max(1, Math.round(crop.height * scale));
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("This browser could not prepare the image.");
  ctx.imageSmoothingQuality = "high";
  if (polish) ctx.filter = polishFilter;
  ctx.drawImage(image, crop.x, crop.y, crop.width, crop.height, 0, 0, canvas.width, canvas.height);
}

function encode(image: HTMLImageElement, crop: ReturnType<typeof geometry>, scale: number, polish: boolean) {
  const canvas = document.createElement("canvas");
  // Noisy PNGs can exceed the import limit even when both dimensions fit.
  for (let i = 0; i < 5; i++, scale *= .85) {
    draw(canvas, image, crop, scale, polish);
    const png = canvas.toDataURL("image/png").split(",")[1];
    if (png && png.length * .75 <= 5 * 1024 * 1024) return png;
  }
  throw new Error("Could not fit this image into a 5 MiB PNG. Try a smaller crop.");
}

export function ArtworkUpload({ cards, initialOracle, busy, onImport, onDirty }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const preview = useRef<HTMLCanvasElement>(null);
  const drag = useRef<{ id: number; x: number; y: number; start: typeof centered } | null>(null);
  const [query, setQuery] = useState("");
  const [oracle, setOracle] = useState(initialOracle);
  const card = cards.find(row => row.oracle === oracle) ?? cards[0];
  const results = cards.filter(item => item.name.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
  const [face, setFace] = useState(0);
  const [image, setImage] = useState<HTMLImageElement>();
  const [view, setView] = useState(centered);
  const [format, setFormat] = useState("wide");
  const [upscale, setUpscale] = useState(false);
  const [polish, setPolish] = useState(false);
  const [working, setWorking] = useState(false);
  const [over, setOver] = useState(false);
  const [error, setError] = useState("");
  const locked = working || busy;
  const ratio = format === "original" && image ? image.naturalWidth / image.naturalHeight
    : format === "portrait" ? 63 / 88 : 88 / 53;
  const crop = image && geometry(image, ratio, view);
  const scale = crop ? Math.min(upscale ? 2 : 1, 4096 / Math.max(crop.width, crop.height),
    Math.sqrt(8_000_000 / (crop.width * crop.height))) : 1;

  useEffect(() => {
    if (!image || !preview.current) return;
    const bounds = geometry(image, ratio, view);
    draw(preview.current, image, bounds, Math.min(2, 1200 / Math.max(bounds.width, bounds.height)), polish);
  }, [image, ratio, view, polish]);

  useEffect(() => {
    onDirty?.(Boolean(image));
    if (!image) return;
    function warn(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = true;
    }
    window.addEventListener("beforeunload", warn);
    return () => {
      window.removeEventListener("beforeunload", warn);
      onDirty?.(false);
    };
  }, [image, onDirty]);

  async function load(file?: File) {
    if (!file || locked) return;
    if (image && !window.confirm("Replace this image and discard the current crop?")) return;
    setError("");
    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type) || file.size > 25 * 1024 * 1024) {
      setError("Choose a PNG, JPEG or WebP file up to 25 MiB.");
      return;
    }
    setWorking(true);
    const url = URL.createObjectURL(file);
    try {
      const source = new Image();
      source.src = url;
      await source.decode();
      if (!source.naturalHeight || source.naturalWidth * source.naturalHeight > 48_000_000) {
        setError("Choose an image up to 48 megapixels.");
        return;
      }
      setImage(source);
      setView(centered);
    } catch {
      setError("Couldn’t read this image. Try another file.");
    } finally {
      URL.revokeObjectURL(url);
      setWorking(false);
    }
  }

  async function submit() {
    if (locked || !image || !card || !crop) return;
    setWorking(true);
    setError("");
    try {
      await onImport(card.oracle, face, encode(image, crop, scale, polish));
    } catch (err) {
      setError(errorMessage(err, "Couldn’t import the illustration."));
    } finally {
      setWorking(false);
    }
  }

  return <section className="art-upload" aria-label="Upload illustration" aria-busy={working}
    data-over={over || undefined}
    onDragOver={e => { e.preventDefault(); if (!locked) setOver(true); }}
    onDragLeave={e => { if (!(e.relatedTarget instanceof Node && e.currentTarget.contains(e.relatedTarget))) setOver(false); }}
    onDrop={e => { e.preventDefault(); setOver(false); void load(e.dataTransfer.files[0]); }}>
    <input hidden type="file" accept="image/png,image/jpeg,image/webp" ref={input}
      onChange={e => { void load(e.target.files?.[0]); e.target.value = ""; }} />
    <div className="art-upload-stage">
      {image && crop ? <>
        <canvas style={{ maxWidth: `min(${48 * ratio}vh, ${30 * ratio}rem)` }} ref={preview} tabIndex={locked ? -1 : 0} aria-label="Illustration crop. Drag or use arrow keys to pan."
          onPointerDown={e => {
            if (locked || !e.isPrimary || e.button !== 0) return;
            e.currentTarget.setPointerCapture(e.pointerId);
            drag.current = { id: e.pointerId, x: e.clientX, y: e.clientY, start: view };
          }}
          onLostPointerCapture={() => { drag.current = null; }}
          onPointerMove={e => {
            const d = drag.current;
            if (!d || locked || d.id !== e.pointerId) return;
            const rect = e.currentTarget.getBoundingClientRect();
            setView({ ...d.start,
              x: crop.dx ? clamp(d.start.x - (e.clientX - d.x) * crop.width / rect.width / crop.dx) : .5,
              y: crop.dy ? clamp(d.start.y - (e.clientY - d.y) * crop.height / rect.height / crop.dy) : .5 });
          }}
          onKeyDown={e => {
            if (locked || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) return;
            e.preventDefault();
            const step = e.shiftKey ? .1 : .02;
            setView({ ...view, x: clamp(view.x + (e.key === "ArrowLeft" ? step : e.key === "ArrowRight" ? -step : 0)),
              y: clamp(view.y + (e.key === "ArrowUp" ? step : e.key === "ArrowDown" ? -step : 0)) });
          }} />
        <small>Drag or use arrow keys to position</small>
      </> : <button type="button" className="art-upload-drop" disabled={locked} onClick={() => input.current?.click()}>
        <svg width="38" height="38" viewBox="0 0 32 32" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
          <path d="M3 19v8h26v-8M16 21V4m-7 7 7-7 7 7" strokeLinejoin="round" strokeLinecap="round"/>
        </svg>
        <strong>Choose an image or drop it here</strong>
        <small>PNG, JPEG or WebP · Up to 25 MiB</small>
      </button>}
    </div>
    <fieldset disabled={locked}>
      {cards.length > 12 && <label>Find a card<input type="search" placeholder="Filter by card name"
        value={query} onChange={event => setQuery(event.target.value)} /></label>}
      {query && <small role="status">{results.length} matches · Select a card below to change the destination.</small>}
      <label>Card<select aria-label="Card" value={card?.oracle ?? ""} onChange={e => { setOracle(e.target.value); setFace(0); }}>
        {card && !results.includes(card) && <option value={card.oracle}>{card.name} · Selected</option>}
        {results.map(row => <option key={row.oracle} value={row.oracle}>{row.name}</option>)}
      </select></label>
      {card?.faces.length > 1 && <label>Face<select aria-label="Face" value={face} onChange={e => setFace(Number(e.target.value))}>
        {card.faces.map((name, i) => <option key={i} value={i}>{name}</option>)}
      </select></label>}
      <label>Crop<select aria-label="Crop" value={format} onChange={e => { setFormat(e.target.value); setView(centered); }}>
        <option value="wide">88:53 · Illustration</option>
        <option value="portrait">63:88 · Portrait</option>
        <option value="original">Original proportions</option>
      </select></label>
      <small>The card frame may trim the edges to fit the rules text. Keep key details near the center.</small>
      {image && crop && <>
        <label>Zoom · {view.zoom.toFixed(2)}×
          <input type="range" min="1" max="6" step=".01" value={view.zoom}
            onChange={e => setView({ ...view, zoom: e.target.valueAsNumber })} />
        </label>
        <div className="art-upload-row">
          <button type="button" onClick={() => setView(centered)}>Reset crop</button>
          <button type="button" onClick={() => input.current?.click()}>Change image</button>
        </div>
        <label><input type="checkbox" checked={upscale} onChange={e => setUpscale(e.target.checked)} /> Upscale up to 2×</label>
        <label><input type="checkbox" checked={polish} onChange={e => setPolish(e.target.checked)} /> Boost contrast and color</label>
        <small>Processed locally · Up to {Math.round(crop.width * scale)} × {Math.round(crop.height * scale)} px · 5 MiB PNG</small>
        <small>Import creates a draft. Review it on the card before applying it.</small>
        <button type="button" className="primary" disabled={!card} onClick={() => void submit()}>Import illustration</button>
      </>}
      {error && <span role="alert">{error}</span>}
    </fieldset>
  </section>;
}

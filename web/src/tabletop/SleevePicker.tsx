import { useEffect, useRef, useState } from "react";
import { errorMessage } from "../api";
import { evolves, localPrint, sleeveName, sleeveStyles, stockSleeve, type Sleeve } from "./sleeveArt";
import { progress, ranks, tableSleeveKey } from "./deckAppearance";
import styles from "./sleeves.module.css";

async function readPrint(file: File) {
  const { validatePrintBack } = await import("../deckPrintImages");
  const validated = await validatePrintBack(file);
  const image = await createImageBitmap(new Blob([new Uint8Array(validated.bytes)], { type: validated.type }));
  try {
    const canvas = document.createElement("canvas");
    canvas.width = 384;
    canvas.height = 536;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("Artwork preview is unavailable.");
    ctx.fillStyle = "#08141e";
    ctx.fillRect(0, 0, 384, 536);
    const scale = Math.max(372 / image.width, 524 / image.height);
    const w = image.width * scale, h = image.height * scale;
    ctx.save();
    ctx.beginPath(); ctx.roundRect(6, 6, 372, 524, 12); ctx.clip();
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(image, (384 - w) / 2, (536 - h) / 2, w, h);
    ctx.restore();
    ctx.strokeStyle = "#ffda9866";
    ctx.lineWidth = 2; ctx.stroke();
    return localPrint(canvas.toDataURL("image/webp", .93));
  } finally { image.close(); }
}

type Choice = { key: string; sleeve: Sleeve; custom?: Sleeve; message?: string };

export function usePlayerSleeve(guest: string, enabled: boolean) {
  const key = tableSleeveKey(guest);
  const [choice, setChoice] = useState<Choice>();
  const generation = useRef(0);
  const active = enabled && choice?.key === key ? choice : undefined;
  useEffect(() => {
    if (!enabled) return;
    const ticket = ++generation.current;
    async function restore() {
      try {
        const stored = JSON.parse(localStorage.getItem(key) ?? "null");
        if (!stored) return;
        const style = sleeveStyles.find(s => s === stored.style) ?? "Meridian";
        const custom = typeof stored.print === "string" ? await localPrint(stored.print) : undefined;
        if (ticket === generation.current)
          setChoice({ key, sleeve: stored.style === "Custom" && custom ? custom : stockSleeve(style), custom });
      } catch {
        if (ticket === generation.current) setChoice({ key, sleeve: stockSleeve("Meridian"), message: "Couldn’t restore your sleeve. Choose another image." });
      }
    }
    void restore();
    return () => { generation.current++; };
  }, [key, enabled]);

  function choose(sleeve: Sleeve, custom = active?.custom) {
    generation.current++;
    let message: string | undefined;
    try {
      localStorage.setItem(key, JSON.stringify({ style: sleeve.style, print: custom?.image }));
    } catch { message = "Couldn’t save your sleeve. Check browser storage."; }
    setChoice({ key, sleeve, custom, message });
  }
  async function importPrint(file: File) {
    const ticket = ++generation.current;
    try {
      const custom = await readPrint(file);
      if (ticket === generation.current) choose(custom, custom);
    } catch (error) {
      if (ticket === generation.current) setChoice({
        key, sleeve: active?.sleeve ?? stockSleeve("Meridian"), custom: active?.custom,
        message: errorMessage(error, "Couldn’t use that image."),
      });
    }
  }
  function remove() {
    generation.current++;
    const sleeve = active && active.sleeve.style !== "Custom" ? active.sleeve : stockSleeve("Meridian");
    let message: string | undefined;
    try { localStorage.setItem(key, JSON.stringify({ style: sleeve.style })); }
    catch { message = "Couldn’t clear browser storage."; }
    setChoice({ key, sleeve, message });
  }
  return { active, choose, importPrint, remove, guest, locked: undefined as Sleeve | undefined, notice: undefined as string | undefined };
}

export function SleevePicker({ options, seat }: { options: ReturnType<typeof usePlayerSleeve>; seat?: string }) {
  const { active, choose, importPrint, remove } = options;
  const selection = active?.sleeve.style ?? sleeveStyles["ABCD".indexOf(seat ?? "A")] ?? "Meridian";
  return <fieldset className={styles.picker}>
    <legend>Card sleeve</legend>
    <strong>Locked this game · {sleeveName(options.locked?.style ?? selection)}
      {options.locked && evolves(options.locked.style) && " · " + ranks[options.locked.style][options.locked.rank ?? 0]}</strong>
    {options.notice && <small aria-live="polite">{options.notice}</small>}
    <small>Choose your default for future games. A saved deck style takes priority.</small>
    <div className={styles.samples}>
      {[...sleeveStyles.map(name => stockSleeve(name, evolves(name) ? progress(options.guest, name).rank : 0)), ...(active?.custom ? [active.custom] : [])].map(sleeve =>
        <button type="button" key={sleeve.style} aria-pressed={selection === sleeve.style}
          onClick={() => choose(sleeve)}>
          <img alt="" width={45} height={63} src={sleeve.image} />{sleeveName(sleeve.style)}
        </button>)}
    </div>
    {evolves(selection) && <small>{selection} · {progress(options.guest, selection).points}/10 · First turn +1, win +1.</small>}
    <label>Use my artwork
      <input type="file" accept="image/png,image/jpeg" onChange={event => {
        const file = event.currentTarget.files?.[0];
        event.currentTarget.value = "";
        if (file) void importPrint(file);
      }} />
    </label>
    <small>PNG or JPEG up to 5 MiB. Center cropped and saved only on this device.</small>
    {active?.custom && <button className={styles.remove} type="button" onClick={remove}>Remove artwork</button>}
    {active?.message && <span role="status">{active.message}</span>}
  </fieldset>;
}

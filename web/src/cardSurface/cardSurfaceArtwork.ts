import type { ArtworkPreviewWidth } from "../artworkPreview";
import type { JsonValue } from "../generated/protocol";
import { asJsonList, asJsonRecord } from "../jsonRecord.ts";
import type { ProjectedView } from "../protocol";

export const asRecord = asJsonRecord;

export const asList = asJsonList;

export function cardName(value: JsonValue): string {
  const card = asRecord(value);
  const name = card.n ?? card.name ?? card.label;
  if (name === "?") return card.foretold ? "Foretold card" : "Face-down card";
  return String(name ?? "Unknown card");
}

const languageNames = new Intl.DisplayNames(["en"], { type: "language", fallback: "none" });
const printingLanguages: Record<string, string> = {
  zhs: "Simplified Chinese", zht: "Traditional Chinese", ph: "Phyrexian",
};

function printingLanguage(language: JsonValue): string {
  if (typeof language !== "string" || !/^[a-z]{2,3}$/i.test(language)) return "";
  const key = language.toLowerCase();
  return printingLanguages[key] ?? languageNames.of(key) ?? "";
}

export function printingLabel(value: JsonValue): string {
  const printing = asRecord(asRecord(value).printing);
  const edition = String(printing.set_code ?? "").toUpperCase();
  const finishes: Record<string, string> = { foil: "Foil", nonfoil: "Nonfoil", etched: "Etched foil" };
  const finish = String(printing.finish ?? "");
  return [
    edition && printing.collector_number ? `${edition} #${printing.collector_number}` : edition,
    printingLanguage(printing.language),
    finishes[finish.toLowerCase()] ?? finish,
  ].filter(Boolean).join(" · ");
}

export function cardImageUrl(value: JsonValue, size: string, face = Number(asRecord(value).face ?? 0),
    { allowDefault = true, tokenArt, preview = false, previewWidth }: {
      allowDefault?: boolean;
      tokenArt?: ProjectedView["tokenArt"];
      preview?: boolean;
      previewWidth?: ArtworkPreviewWidth;
    } = {}): string | undefined {
  const card = asRecord(value);
  if (card.tok === 1 && card.fd) return undefined;
  const existingCid = typeof card.cid === "string" ? card.cid : "";
  // Generated tokens have a synthetic identifier even when the creating
  // object carries printing coordinates. Only a real print can use those.
  const tokenName = card.tok === 1 && !card.fd && (!card.printing || !/^[0-9a-fA-F-]{8,36}$/.test(existingCid))
    && typeof card.n === "string" && card.n !== "?" ? card.n : undefined;
  const cid = tokenName && !/^[0-9a-fA-F-]{8,36}$/.test(existingCid) ? "token" : existingCid;
  if (!cid || card.n === "?") return undefined;
  const fullSourcePreview = previewWidth === 976 && size === "png";
  const variant = preview && size !== "art_crop" && !fullSourcePreview ? "normal" : size;
  const query = new URLSearchParams({ size: variant, face: String(face) });
  if (preview) {
    query.set("preview", "true");
    if (previewWidth === 976) query.set("preview_width", String(previewWidth));
  }
  if (tokenName) {
    query.set("token_name", tokenName);
    const art = typeof card.id === "string" ? tokenArt?.[card.id] : undefined;
    if (art && /^[0-9a-f]{24}$/.test(art)) query.set("token_art", art);
  }
  const printing = asRecord(cid === "token" ? undefined : card.printing);
  // Use the same coordinates as the displayed printing when the import
  // supplies both coordinates and a potentially stale provider UUID.
  if (typeof printing.set_code === "string" && typeof printing.collector_number === "string") {
    query.set("edition", printing.set_code);
    query.set("collector", printing.collector_number);
    if (typeof printing.language === "string") query.set("language", printing.language);
  } else if (typeof printing.scryfall_id === "string") query.set("printing", printing.scryfall_id);
  if (allowDefault && (query.has("edition") || query.has("printing"))) query.set("fallback", "true");
  return `/api/v1/cards/${cid}/image?${query}`;
}

export function visibleCardImageUrl(value: JsonValue | undefined, size: string, view: Pick<ProjectedView, "tokenArt" | "localPrints">,
  previewWidth?: ArtworkPreviewWidth) {
  const projected = asRecord(value);
  if (!value || projected.fd || projected.n === "?") return;
  const local = previewWidth === 976 && typeof projected.id === "string" && view.localPrints?.get(projected.id);
  if (local && local.oracle === projected.cid && local.face === Number(projected.face ?? 0)
      && local.printing === (projected.printing ? JSON.stringify(projected.printing) : undefined)) return local.source;
  return cardImageUrl(value, size, undefined, { tokenArt: view.tokenArt, preview: true, previewWidth });
}

export function currentStats(card: Record<string, JsonValue>, definition: Record<string, JsonValue> = {}) {
  const power = card.p ?? (card.fd ? undefined : definition.p);
  const toughness = card.q ?? (card.fd ? undefined : definition.q);
  return power != null && toughness != null ? `${power}/${toughness}` : "";
}

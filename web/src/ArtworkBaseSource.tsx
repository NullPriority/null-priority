import { useEffect, useState } from "react";
import { api, request, type DeckPrinting, type DeckPrintingPage } from "./api";
import { DeckPrintingGallery } from "./DeckPrintingGallery";
import { cardImageUrl } from "./CardSurface";

export type StudioBaseChoice = { printing?: DeckPrinting; upload?: string; usePrinting?: boolean };
export type ArtworkInputPrinting = Pick<DeckPrinting, "scryfall_id" | "set_code" | "collector_number" | "language">;

export function artworkInputPrinting(printing?: DeckPrinting): ArtworkInputPrinting | undefined {
  if (printing) {
    const { scryfall_id, set_code, collector_number, language } = printing;
    return { scryfall_id, set_code, collector_number, language };
  }
}

export function studioPrintingSource(name: string, oracle: string, face: number, printing?: DeckPrinting, size = "normal") {
  return cardImageUrl({ n: name, cid: oracle, printing: printing ? { ...printing } : {} }, size, face,
    { allowDefault: false });
}

export function useStudioSource(existing?: string) {
  const [source, setSource] = useState<{ path: string; src: string }>();
  useEffect(() => {
    if (!existing) return;
    const abort = new AbortController();
    void request<{ png: string }>(existing, { signal: abort.signal }).then(({ png }) => {
      if (!abort.signal.aborted) setSource({ path: existing, src: "data:image/png;base64," + png });
    }).catch(() => undefined);
    return () => abort.abort();
  }, [existing]);
  return source?.path === existing ? source?.src : undefined;
}

export function ArtworkSourceImage({ src, name, label = "Source artwork" }: { src?: string; name: string; label?: string }) {
  const [failed, setFailed] = useState<string>();
  return <div>
    <strong>{label}</strong>
    {src && failed !== src ? <img className="artwork-studio-original" src={src} alt={label + " for " + name}
      decoding="async" onError={() => setFailed(src)} /> :
      <div className="artwork-studio-original artwork-studio-original-unavailable">Image unavailable</div>}
  </div>;
}

export function ArtworkBaseControls({ name, oracle, printing, allowUpload, busy = false, onChoose, onUpload, onReset,
  baseInput, face, tokenOracleId, onDismiss }: {
  name: string; oracle: string; printing?: DeckPrinting; allowUpload?: boolean; busy?: boolean;
  onChoose: (printing: DeckPrinting | undefined) => void; onUpload?: (file: File) => void; onReset?: () => void;
  baseInput?: boolean; face?: number; tokenOracleId?: string; onDismiss?: () => void;
}) {
  const [started, setStarted] = useState(false);
  const [page, setPage] = useState(1);
  const [languages, setLanguages] = useState(false);
  const [set, setSet] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [options, setOptions] = useState<DeckPrintingPage>();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!started) return;
    const controller = new AbortController();
    setPending(true);
    setError("");
    void api.deckPrintings(name, page, languages, controller.signal, set, tokenOracleId).then((result) => {
      if (!controller.signal.aborted) setOptions(result);
    }).catch(() => { if (!controller.signal.aborted) setError("Couldn’t load printings."); })
      .finally(() => { if (!controller.signal.aborted) setPending(false); });
    return () => controller.abort();
  }, [name, started, page, languages, set, refresh, tokenOracleId]);

  return <div className="artwork-source-controls">
    <DeckPrintingGallery name={name} cid={oracle} current={printing} options={options} pending={pending}
      error={error} page={page} otherLanguages={languages} setCode={set}
      face={face} baseInput={baseInput} tokenOracleId={tokenOracleId} onDismiss={onDismiss}
      onIntent={() => { if (!busy) setStarted(true); }} onSet={(value) => { setPage(1); setSet(value); }}
      onLanguages={(value) => { setPage(1); setLanguages(value); }} onPage={setPage}
      onRetry={() => setRefresh((value) => value + 1)} onSelect={onChoose} />
    {allowUpload && <label className="artwork-upload-source">
      Upload base image<input type="file" disabled={busy} accept="image/png,image/jpeg" onChange={(event) => {
        const file = event.currentTarget.files?.[0];
        if (file) onUpload?.(file);
        event.currentTarget.value = "";
      }} />
    </label>}
    {onReset && <button type="button" className="quiet-button" disabled={busy} onClick={onReset}>Use card’s current artwork</button>}
  </div>;
}

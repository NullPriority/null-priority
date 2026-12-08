import { useEffect, useState } from "react";
import { artworkPreviewSource, readArtworkPreview, type ArtworkPixels } from "./artworkPreview";
import { api, request, type DeckPrinting, type DeckPrintingPage } from "./api";
import { DeckPrintingGallery } from "./DeckPrintingGallery";
import { cardImageUrl } from "./CardSurface";
import { selectedImage, type ArtworkCard, type ArtworkRevision } from "./deckArtworkWorkspace";

type StudioBaseChoice = {
  printing?: DeckPrinting;
  upload?: string;
  useAppliedArtwork?: boolean;
  omitReference?: boolean;
};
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

function useStudioSource(existing?: string) {
  const [source, setSource] = useState<{ path: string; src: string }>();
  useEffect(() => {
    if (!existing) return;
    const abort = new AbortController();
    void readArtworkPreview<ArtworkPixels>(existing, abort.signal).then(pixels => {
      const src = artworkPreviewSource(pixels);
      if (!abort.signal.aborted && src) setSource({ path: existing, src });
    }).catch(() => undefined);
    return () => abort.abort();
  }, [existing]);
  return source?.path === existing ? source?.src : undefined;
}

export function useStudioBaseSource({ path, oracle, face, card, selected, readPng }: {
  path: string; oracle: string; face: number; card?: ArtworkCard; selected?: ArtworkRevision;
  readPng: (file: File) => Promise<string>;
}) {
  const [choices, setChoices] = useState<Record<string, StudioBaseChoice>>({});
  const key = oracle + "/" + face;
  const choice = choices[key];
  const name = card?.faces[face] || card?.name;
  const printing = choice?.printing ?? card?.printing;
  const revision = selected?.faces.some(row => row.oracle === oracle && row.face === face) ? selected.id : undefined;
  const appliedPath = revision && choice?.useAppliedArtwork ? path + selectedImage(revision, oracle, face) : undefined;
  const appliedSource = useStudioSource(appliedPath);
  const printingSource = name && studioPrintingSource(name, oracle, face, printing);
  const hasExplicitBase = Boolean(choice?.upload || choice?.printing || appliedPath);
  const useReference = !choice?.omitReference;

  function setChoice(next?: StudioBaseChoice) {
    setChoices(current => {
      if (next) return { ...current, [key]: next };
      const remaining = { ...current };
      delete remaining[key];
      return remaining;
    });
  }

  async function readReference() {
    if (choice?.upload) return choice.upload;
    if (appliedPath) return (await request<{ png: string }>(appliedPath)).png;
    const url = name && studioPrintingSource(name, oracle, face, printing, "png");
    if (!url) throw new Error("Choose a source image first.");
    const response = await fetch(url, { credentials: "same-origin" });
    if (!response.ok) throw new Error("Couldn’t load this source.");
    const blob = await response.blob();
    return readPng(new File([blob], "artwork-reference.png", { type: blob.type || "image/png" }));
  }

  const explicitPrinting = artworkInputPrinting(choice?.printing);
  const generationInput = !useReference ? {} : choice?.upload ? { source_png: choice.upload }
    : explicitPrinting ? { source_printing: explicitPrinting }
    : appliedPath ? { source_revision: revision } : { use_original_printing: true };
  return {
    printing, hasExplicitBase, useReference, generationInput, readReference,
    image: choice?.upload ? "data:image/png;base64," + choice.upload : appliedPath ? appliedSource : printingSource,
    label: choice?.upload ? "Uploaded base" : appliedPath ? "Current custom artwork"
      : choice?.printing ? "Base printing" : "Original printing",
    choosePrinting: (value?: DeckPrinting) => setChoice(value ? { printing: value } : undefined),
    chooseUpload: async (file: File) => setChoice({ upload: await readPng(file) }),
    useApplied: revision && !appliedPath ? () => setChoice({ useAppliedArtwork: true }) : undefined,
    reset: hasExplicitBase ? () => setChoice() : undefined,
    setUseReference: (enabled: boolean) => setChoice({ ...choice, omitReference: !enabled }),
  };
}

export function ArtworkSourceImage({ src, name, label = "Source artwork", onLoad }: {
  src?: string; name: string; label?: string; onLoad?: () => void;
}) {
  const [failed, setFailed] = useState<string>();
  return <div>
    <strong>{label}</strong>
    {src && failed !== src ? <img className="artwork-studio-original" src={src} alt={label + " for " + name}
      decoding="async" onLoad={onLoad} onError={() => setFailed(src)} /> :
      <div className="artwork-studio-original artwork-studio-original-unavailable">Image unavailable</div>}
  </div>;
}

export function ArtworkBaseControls({ name, oracle, printing, allowUpload, busy = false, onChoose, onUpload, onUseApplied, onReset,
  baseInput, face, tokenOracleId, onDismiss, resetLabel = "Use saved printing" }: {
  name: string; oracle: string; printing?: DeckPrinting; allowUpload?: boolean; busy?: boolean;
  onChoose: (printing: DeckPrinting | undefined) => void; onUpload?: (file: File) => void; onUseApplied?: () => void; onReset?: () => void;
  baseInput?: boolean; face?: number; tokenOracleId?: string; onDismiss?: () => void; resetLabel?: string;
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
    {onUseApplied && <button type="button" className="quiet-button" disabled={busy} onClick={onUseApplied}>Use applied artwork</button>}
    {onReset && <button type="button" className="quiet-button" disabled={busy} onClick={onReset}>{resetLabel}</button>}
  </div>;
}

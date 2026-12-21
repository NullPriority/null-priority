import { DeckTypography, TypographyResult, type Profile } from "./DeckTypography";
import { ArtworkUpload } from "./ArtworkUpload";
import { DeckTabs } from "./DeckTabs";
import { ArtworkRenderTime } from "./ArtworkRenderTime";
import { useEffect, useRef, useState, type RefObject } from "react";
import type { LobbyNavigationGuard } from "./lobbyRoutes";
import { ApiError, request } from "./api";
import { ArtworkCardFace, type ArtworkFace } from "./ArtworkCardFace";
import { ArtworkDirectionEditor, ThemeBriefFields, themeWithinLimit } from "./ArtworkDirectionEditor";
import { ArtworkThemeGuide } from "./ArtworkThemeGuide";
import { ArtworkTemplateLab } from "./ArtworkTemplateLab";
import { ArtworkBaseControls, ArtworkSourceImage, useStudioBaseSource } from "./ArtworkBaseSource";
import { useArtworkSession } from "./ArtworkSession";
import { ArtworkRailWorkbench } from "./ArtworkRailWorkbench";
import { type ArtworkGenerationStatus, artworkSubmissionId, submitArtworkGeneration, transientArtworkError } from "./artworkGeneration";
import { ArtworkDeckRun, ArtworkRecipeShelf, useArtworkRecipeLibrary } from "./ArtworkRecipeShelf";
import { applyArtworkIngredient, artworkUsesIntegratedLettering, combineArtworkBrief, emptyArtworkRecipe, readArtworkRecipe, type ArtworkRecipe, type RecipeIngredient } from "./artworkTemplates";
import { cardImageUrl } from "./CardSurface";
import { ArtworkStorage } from "./ArtworkStorage";
import { artworkPath, DECK_ARTWORK_PANEL, rowArtwork, selectedImage, type ArtworkKind,
  type ArtworkCard, type ArtworkWorkspace, type Candidate, type DeckArtworkRows, type Face } from "./deckArtworkWorkspace";
import { SubtitleUnderlayEditor } from "./SubtitleUnderlayEditor";
import { LayeredCardEditor } from "./LayeredCardEditor";
import { ArtworkLayerProofs } from "./ArtworkLayerProofs";
import { ArtworkEdgeInspector } from "./ArtworkEdgeInspector";
import { ArtworkBeforeImage, ArtworkDraftAdjustments, studioFocusLabels, type StudioAdjustment } from "./ArtworkDraftAdjustments";
import { studioLetteringPng, type LetteringProofRows } from "./cardLettering";
import { ManaText } from "./ManaText";
import { downloadPrintPortrait, fitPortraitToTrim } from "./printPortrait";
import { artworkFrameFromBrief, DEFAULT_ARTWORK_CROP, type ArtworkCrop, type ArtworkFrameSpec } from "./artwork-frame";
import "./deck-artwork.css";

type ArtworkInput = ArtworkKind | "yugioh_overart";
type ArtworkEdit = ArtworkKind | "text_free_backing" | "yugioh_overart_blank";
type GenerationState = ArtworkGenerationStatus;
const generationErrors: Record<string, string> = {
  original_printing_unavailable: "The original printing could not be loaded. Retry or turn off the printing reference and generate again.",
  text_check_failed: "The complete card failed its layout or text check. Retry the candidate or adjust its art direction.",
  portrait_out_of_ratio: "The renderer could not produce a 63 × 88 mm card. Try generating a new draft.",
  text_check_unavailable: "The local text check is busy. Retry the candidate shortly.",
  layer_proof_failed: "The layered draft stopped. Check the saved proofs or retry with fewer overlapping effects.",
  generation_timeout: "Codex exceeded the complete-card time limit. You can retry this candidate.",
  generation_interrupted: "The previous generation was interrupted. You can retry this candidate.",
};
type Preview = Face & {
  key: number; card: ArtworkFace; src: string; candidate?: string; hash?: string; selectedRevision?: string;
  frame?: ArtworkFrameSpec;
};
type PreviewRequest = Face & {
  name: string | undefined; candidate?: string; selectedRevision?: string; signal?: AbortSignal;
};
type PortraitPrompt = { prompt: string };
type ArtworkBatch = {
  id: string; theme: string; reference: string; provider: string; active: boolean; stopping: boolean; started: boolean;
  cancelled: boolean;
  direction_current?: boolean;
  interrupted: boolean; retryable: boolean; revision: string | null; total: number;
  counts: { ready: number; skipped: number; waiting: number; running: number; failed: number };
  commander: Face & {
    name: string; candidate: string | null; approved: boolean; status: string; retryable: boolean;
    title_configured: boolean; suggested_display_name: string | null;
  };
  reviewable_faces?: (Face & { name: string; candidate: string })[];
  failed_faces: { name: string; attempts: number }[];
};
type BatchEstimate = {
  sample_requests: number; bulk_requests: number; reused_faces: number; exhausted_faces: number;
  request_limit: number; requests_used: number; requests_remaining: number;
};
type BatchWorkspace = {
  batch: ArtworkBatch | null; can_plan: boolean; estimate: BatchEstimate | null; plan_problem?: string;
};

function selectedFace(data: ArtworkWorkspace, oracle: string, revision = data.selected_revision): { revision: string; face: number } | undefined {
  const selected = data.revisions.find((row) => row.id === revision);
  const faces = selected?.faces.filter((row) => row.oracle === oracle) ?? [];
  if (selected && faces.length) return { revision: selected.id, face: Math.min(...faces.map((row) => row.face)) };
}

function readPng(file: File): Promise<string> {
  if (file.size > 5 * 1024 * 1024) return Promise.reject(new Error("Choose a PNG image up to 5 MiB."));
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") resolve(reader.result.slice(reader.result.indexOf(",") + 1));
      else reject(new Error("Couldn’t read the selected file."));
    };
    reader.onerror = () => reject(new Error("Couldn’t read the selected file."));
    reader.readAsDataURL(file);
  });
}
async function readIllustration(file: File) {
  const bytes = await readPng(file);
  if (file.type !== "image/jpeg" && !/\.jpe?g$/i.test(file.name)) return bytes;
  const image = new Image();
  image.src = "data:image/jpeg;base64," + bytes;
  await image.decode();
  if (image.naturalWidth > 4096 || image.naturalHeight > 4096 || image.naturalWidth * image.naturalHeight > 8_000_000) {
    throw new Error("Choose a source image under 4,096 pixels per side and 8 million pixels total.");
  }
  const canvas = document.createElement("canvas");
  canvas.width = image.naturalWidth;
  canvas.height = image.naturalHeight;
  const ctx = canvas.getContext("2d", { alpha: false });
  if (!ctx) throw new Error("This browser could not decode the source JPEG.");
  ctx.drawImage(image, 0, 0);
  const png = canvas.toDataURL("image/png").split(",")[1];
  if (png.length > Math.ceil(5 * 1024 * 1024 / 3) * 4) throw new Error("The converted artwork exceeds 5 MiB.");
  return png;
}


function portraitReviewParts(card: ArtworkFace): ArtworkFace[] {
  return card.shared_print ? [card, ...(card.related_faces ?? [])].sort((first, second) => first.index - second.index) : [card];
}

function printedPartRules(part: ArtworkFace, shared: readonly string[]) {
  return shared.length ? part.oracle_text.split("\n").filter(line => !shared.includes(line)).join("\n") : part.oracle_text;
}

function CanonicalPortraitFields({ card }: { card: ArtworkFace }) {
  const shared = card.shared_rules ?? [];
  return <div aria-label="Printed card fields">
    {card.layout_name && <p><strong>{card.layout_name}</strong></p>}
    {portraitReviewParts(card).map(part => <CanonicalFaceFields key={part.index} card={part}
      rules={printedPartRules(part, shared)} />)}
    {shared.length > 0 && <dl className="deck-artwork-canonical">
      <div><dt>Shared rules</dt><dd className="deck-artwork-canonical-rules"><ManaText text={shared.join("\n")} /></dd></div>
    </dl>}
  </div>;
}

function CanonicalFaceFields({ card, rules }: { card: ArtworkFace; rules: string }) {
  const stats = card.power != null && card.toughness != null ? card.power + "/" + card.toughness
    : card.loyalty != null ? card.loyalty + " loyalty" : card.defense != null ? card.defense + " defense" : null;
  return <dl className="deck-artwork-canonical">
    {card.display_name && <div><dt>Alternate title</dt><dd>{card.display_name}</dd></div>}
    <div><dt>Canonical name</dt><dd>{card.name}</dd></div>
    <div><dt>Mana cost</dt><dd>{card.mana_cost ? <ManaText text={card.mana_cost} /> : "None"}</dd></div>
    <div><dt>Type</dt><dd>{card.type_line}</dd></div>
    <div><dt>Rules text</dt><dd className="deck-artwork-canonical-rules">{rules ? <ManaText text={rules} /> : "None"}</dd></div>
    {stats && <div><dt>Printed stats</dt><dd>{stats}</dd></div>}
  </dl>;
}

function OriginalCardPrinting({ name, face, oracle, printing }: {
  name: string; face: number; oracle: string; printing: ArtworkCard["printing"];
}) {
  const [failed, setFailed] = useState(false);
  const source = cardImageUrl({ n: name, cid: oracle, printing: printing ? { ...printing } : {} },
    "normal", face, { allowDefault: false });
  return <div>
    <strong>Original printing</strong>
    {source && !failed ? <img className="artwork-studio-original" src={source}
      alt={"Original printing of " + name} onError={() => setFailed(true)} /> :
      <div className="artwork-studio-original artwork-studio-original-unavailable">{name} · Image unavailable</div>}
  </div>;
}
export function DeckArtwork({ deckId, deckName, savedPublic, focusedOracle, onRows, navigationGuard }: {
  navigationGuard: RefObject<LobbyNavigationGuard | null>;
  deckId: string;
  deckName: string;
  savedPublic: boolean;
  focusedOracle?: string;
  onRows: (rows: DeckArtworkRows) => void;
}) {
  const path = artworkPath(deckId);
  const artSession = useArtworkSession();
  const [data, setData] = useState<ArtworkWorkspace>();
  const [typographyVersion, setTypographyVersion] = useState(0);
  const library = useArtworkRecipeLibrary(path, data?.deck_revision);
  const [unimportedCrop, setUnimportedCrop] = useState(false);
  useEffect(() => {
    if (!unimportedCrop) return;
    navigationGuard.current = leave => {
      if (window.confirm("Leave artwork and discard your unimported crop?")) leave();
    };
    return () => { navigationGuard.current = null; };
  }, [navigationGuard, unimportedCrop]);
  const [studioPage, setStudioPage] = useState<"cards" | "runs" | "advanced" | "upload">("cards");
  const [unapplied, setUnapplied] = useState(0);
  const [designOracle, setDesignOracle] = useState<string>();
  const [runRecipe, setRunRecipe] = useState({ brief: "", name: "Studio recipe" });
  const [deckRunDraft, setDeckRunDraft] = useState<{ copy_number?: number; oracle: string; face: number; candidate: string }>();
  const [unavailable, setUnavailable] = useState(false);
  const summary = useRef<HTMLHeadingElement>(null);
  const [theme, setTheme] = useState("");
  const [reference, setReference] = useState("");
  const [referenceImage, setReferenceImage] = useState<string | null>(null);
  const [subject, setSubject] = useState("");
  const [oracle, setOracle] = useState("");
  const [face, setFace] = useState(0);
  const [file, setFile] = useState<File>();
  const [fitImportToTrim, setFitImportToTrim] = useState(true);
  const [chosenKind, setKind] = useState<ArtworkInput>();
  const [layered, setLayered] = useState(false);
  const [proofCandidate, setProofCandidate] = useState<string>();
  const input = chosenKind ?? (data?.full_card_generation_available ? "full_card" : "illustration");
  const overartImport = input === "yugioh_overart";
  const kind = overartImport ? "illustration" : input;
  const [overartSource, setOverartSource] = useState<"printing" | "cropped">("cropped");
  const [yugiohArtwork, setYugiohArtwork] = useState("");
  const yugiohArtworkId = /^(?:https:\/\/images\.ygoprodeck\.com\/images\/cards_cropped\/)?([0-9]{1,8})(?:\.jpg)?$/u
    .exec(yugiohArtwork.trim())?.[1];
  const [overartDirection, setOverartDirection] = useState("");
  const [prompt, setPrompt] = useState("");
  const [nameDrafts, setNameDrafts] = useState<Record<string, string>>({});
  const [flavorDrafts, setFlavorDrafts] = useState<Record<string, string>>({});
  const [recipe, setRecipe] = useState<ArtworkRecipe>(emptyArtworkRecipe);
  const faceKey = oracle + "/" + face;
  const displayName = nameDrafts[faceKey] ?? "";
  const cardDirection = combineArtworkBrief(theme, recipe);
  const generationDirection = cardDirection || (kind === "full_card" ? subject.trim() : "");
  const [manaSymbols, setManaSymbols] = useState("");
  const [rulesSymbols, setRulesSymbols] = useState("");
  const [glyphsConfirmed, setGlyphsConfirmed] = useState(false);
  const [legibilityConfirmed, setLegibilityConfirmed] = useState(false);
  const [textWarningAccepted, setTextWarningAccepted] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const [checked, setChecked] = useState<string[]>([]);
  const [revisionName, setRevisionName] = useState("");
  const [recovered, setRecovered] = useState("");
  const [preview, setPreview] = useState<Preview>();
  const [placement, setPlacement] = useState<{ key: number; title: string; crop: ArtworkCrop }>();
  const [feedback, setFeedback] = useState("");
  const [feedbackTitle, setFeedbackTitle] = useState<{ key: number; value: string }>();
  const [editOverframe, setEditOverframe] = useState(false);
  const [overframeRow, setOverframeRow] = useState("12");
  const overframeRowPercent = Number(overframeRow);
  const validOverframeRow = Number.isInteger(overframeRowPercent) && overframeRowPercent >= 8 && overframeRowPercent <= 25;
  const [comparison, setComparison] = useState<{ before: Preview; edited: string; guided?: boolean }>();
  const [comparisonChoice, setComparisonChoice] = useState<{ key: number; original: boolean }>();
  const [previewLoaded, setPreviewLoaded] = useState(false);
  const previewKey = useRef(0);
  const recipeDraftCount = library.run?.counts.ready;
  useEffect(() => {
    if (recipeDraftCount === undefined) return;
    const controller = new AbortController();
    void request<ArtworkWorkspace>(path, { cache: "no-store", signal: controller.signal }).then((workspace) => {
      if (!controller.signal.aborted) setData(workspace);
    }).catch(() => undefined);
    return () => controller.abort();
  }, [path, recipeDraftCount]);
  const comparisonTarget = useRef<HTMLDivElement>(null);
  const templateLab = useRef<HTMLElement>(null);
  const revealDraft = useRef(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [renderState, setRenderState] = useState<GenerationState>();
  const [generating, setGenerating] = useState<ArtworkKind | "feedback" | "overart_blank">();
  const [layerSteps, setLayerSteps] = useState(0);
  const generationPoll = useRef<AbortController | undefined>(undefined);
  const [batchWorkspace, setBatchWorkspace] = useState<BatchWorkspace>();
  const [batchName, setBatchName] = useState("");
  const [sampleEdit, setSampleEdit] = useState<{ theme: string; reference: string; title: string }>();
  const [previewRegeneratedSample, setPreviewRegeneratedSample] = useState(false);
  const [previewRules, setPreviewRules] = useState<Partial<Record<string, ArtworkFrameSpec["rules"]>>>({});
  const batch = batchWorkspace?.batch;
  const estimate = batchWorkspace?.estimate;
  const reviewableBatchFaces = batch?.reviewable_faces ?? [];

  useEffect(() => {
    if (preview && revealDraft.current) {
      revealDraft.current = false;
      comparisonTarget.current?.focus({ preventScroll: true });
      comparisonTarget.current?.scrollIntoView({ block: "start" });
    }
    setFeedback("");
    setComparison((current) => current?.edited === preview?.candidate ? current : undefined);
  }, [preview?.key]);

  useEffect(() => () => { generationPoll.current?.abort(); }, [path]);

  useEffect(() => { setReferenceImage(null); }, [path, data?.deck_revision]);

  useEffect(() => {
    summary.current?.focus();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        // A direct per-face editor needs fresh grants and revision authority
        // before requesting full-resolution pixels. The gallery reuses the
        // editor snapshot and its thumbnail requests.
        const result = focusedOracle
          ? await request<ArtworkWorkspace>(path, {signal: controller.signal, cache: "no-store"})
          : await artSession.read(deckId);
        if (controller.signal.aborted) return;
        const target = focusedOracle
          ? result.cards.find((row) => row.oracle === focusedOracle)
          : result.cards.find((row) => row.commander) ?? result.cards[0];
        if (focusedOracle && !target) {
          setUnavailable(true);
          setError("This card is unavailable in the saved revision.");
          return;
        }
        const chosen = target && focusedOracle ? selectedFace(result, target.oracle) : undefined;
        setData(result);
        setTheme(result.theme);
        setRecipe(readArtworkRecipe(result.theme));
        setReference(result.reference ?? "");
        setOracle(target?.oracle ?? "");
        setFace(chosen?.face ?? 0);
        if (target && chosen) {
          setBusy(true);
          await readPreview(selectedImage(chosen.revision, target.oracle, chosen.face), {
            oracle: target.oracle, face: chosen.face, name: target.faces[chosen.face], selectedRevision: chosen.revision,
            signal: controller.signal,
          });
        }
      } catch (caught) {
        if (!controller.signal.aborted) reportError(caught, "Couldn’t load the artwork workspace.");
      } finally {
        if (!controller.signal.aborted) setBusy(false);
      }
    }
    void load();
    return () => controller.abort();
  }, [path, deckId, artSession, focusedOracle, savedPublic]);

  useEffect(() => {
    if (data) artSession.remember(deckId, data);
    else if (unavailable) artSession.invalidate(deckId);
    if (data || unavailable) onRows(data ? rowArtwork(deckId, data) : { deckId, cards: [] });
  }, [data, unavailable, deckId, onRows, artSession]);

  useEffect(() => {
    if (focusedOracle || studioPage !== "advanced") return;
    const controller = new AbortController();
    void request<BatchWorkspace>(path + "/batch", { signal: controller.signal }).then(setBatchWorkspace)
      .catch((caught) => { if (!controller.signal.aborted) reportError(caught, "Couldn’t load the themed batch."); });
    return () => controller.abort();
  }, [path, focusedOracle, studioPage]);

  useEffect(() => {
    if (focusedOracle || !batch?.active) return;
    const controller = new AbortController();
    const signal = controller.signal;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const current = await request<BatchWorkspace>(path + "/batch", { signal });
        if (signal.aborted) return;
        if (current.batch?.active) timer = setTimeout(poll, 2500);
        else {
          const updated = await request<ArtworkWorkspace>(path, { signal });
          if (!signal.aborted) updateWorkspace(updated);
        }
        if (!signal.aborted) setBatchWorkspace(current);
      } catch (caught) {
        if (!signal.aborted) reportError(caught, "Couldn’t refresh the themed batch. Reopen artwork to continue.");
      }
    };
    timer = setTimeout(poll, 1500);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [path, focusedOracle, batch?.active]);

  useEffect(() => {
    if (!previewRegeneratedSample || !batch || batch.active) return;
    const commander = batch.commander;
    if (commander.status !== "ready" || !commander.candidate) {
      setPreviewRegeneratedSample(false);
      return;
    }
    const controller = new AbortController();
    void readCommanderPreview(commander, controller.signal).catch((caught) => {
      if (!controller.signal.aborted) reportError(caught, "Couldn’t open the regenerated commander sample.");
    }).finally(() => {
      if (!controller.signal.aborted) setPreviewRegeneratedSample(false);
    });
    return () => controller.abort();
  }, [path, previewRegeneratedSample, batch?.active, batch?.commander.candidate, batch?.commander.status]);

  const card = data?.cards.find((row) => row.oracle === oracle);
  const codexProvider = data?.generation_provider === "codex";
  const generationAvailable = data?.generation_available;
  const layoutName = card?.layout_names?.[face];
  const manualArtReview = Boolean(layoutName || artworkUsesIntegratedLettering(recipe));
  const canImportCompleteCard = Boolean(manualArtReview || data?.full_card_verification_available);
  const formatCanGenerate = kind === "illustration" || (manualArtReview
    ? data?.manual_card_generation_available ?? data?.full_card_generation_available
    : data?.full_card_generation_available);
  const printingReferenceAvailable = Boolean(data?.full_card_printing_reference_available
    || (manualArtReview && data?.manual_card_generation_available && data?.overart_editing_available));
  const canLayer = kind === "full_card" && !manualArtReview && printingReferenceAvailable;
  const layeredGeneration = canLayer && layered;
  const candidates = data?.candidates.filter((row) => row.oracle === oracle && row.face === face) ?? [];
  const selected = data?.revisions.find((row) => row.id === data.selected_revision);
  const base = useStudioBaseSource({ path, oracle, face, card, selected, readPng: readIllustration });
  const recipeBrief = combineArtworkBrief("", recipe);
  const faceTypes = (data?.cards ?? []).flatMap((row) => row.type_lines ?? []).map(value => value.split("—",1)[0].toLowerCase().split(/\s+/));
  const counts = {
    all: (data?.cards ?? []).reduce((total, item) => total + item.faces.length, 0),
    creatures: faceTypes.filter(types => types.includes("creature") && !types.includes("token")).length,
    lands: faceTypes.filter(types => types.includes("land")).length,
    spells: faceTypes.filter(types => types.includes("instant") || types.includes("sorcery")).length,
    artifacts: faceTypes.filter(types => types.includes("artifact") && !types.includes("creature") && !types.includes("token")).length,
    enchantments: faceTypes.filter(types => types.includes("enchantment") && !types.includes("creature") && !types.includes("token")).length,
    tokens: faceTypes.filter(types => types.includes("token")).length,
  };
  const hasSelectedArt = selected?.faces.some((row) => row.oracle === oracle && row.face === face);
  const approved = data?.candidates.filter((row) => row.approved) ?? [];
  const fullPreview = preview?.card.artwork_kind === "full_card";
  const previewCandidate = data?.candidates.find((row) => row.id === preview?.candidate);
  const reviewParts = preview ? portraitReviewParts(preview.card) : [];
  const expectedManaSymbols = reviewParts.map(part => part.mana_cost).join("");
  const sharedRules = preview?.card.shared_rules ?? [];
  const reviewRules = [...reviewParts.map(part => printedPartRules(part, sharedRules)), ...sharedRules].join("\n");
  const expectedRulesSymbols = reviewRules.match(/\{[^{}]+\}/g)?.join("") ?? "";
  const canEditCompleteCard = Boolean(data?.full_card_editing_available
    || (data?.overart_editing_available && (preview?.card.manual_text_review || preview?.card.layout_name || manualArtReview)));
  const symbolsMatch = manaSymbols.replace(/\s+/g, "") === expectedManaSymbols
    && rulesSymbols.replace(/\s+/g, "") === expectedRulesSymbols;
  const presentationReviewed = Boolean(preview?.hash && legibilityConfirmed
    && (!fullPreview || (glyphsConfirmed && symbolsMatch))
    && (!previewCandidate?.text_check_warning || textWarningAccepted));

  function useStudioRecipe(value: ArtworkRecipe) {
    const saved = new Map(library.data.ingredients.map(item => ["user-" + item.id, item]));
    setRecipe({ ...value, ingredients: value.ingredients?.map(item => ({
      ...item, name: saved.get(item.id)?.name ?? item.name,
    })) });
    setPrompt("");
  }

  function useIngredient(ingredient: RecipeIngredient) {
    setRecipe(current => applyArtworkIngredient(current, ingredient));
    setPrompt("");
  }

  function label(value: Face): string {
    const row = data?.cards.find((entry) => entry.oracle === value.oracle);
    return row?.faces[value.face] ?? row?.name ?? "Card face";
  }

  function reportError(caught: unknown, fallback: string) {
    if (caught instanceof ApiError && [401, 403, 404].includes(caught.status)) {
      setData(undefined);
      setUnavailable(true);
      setPreview(undefined);
    }
    setError(caught instanceof Error ? caught.message : fallback);
  }

  function updateWorkspace(updated: ArtworkWorkspace) {
    if (updated.theme !== data?.theme) setPrompt("");
    setData(updated);
    setChecked((ids) => ids.filter((id) => updated.candidates.some((row) => row.id === id && row.approved)));
  }

  async function run(operation: () => Promise<unknown>, refresh = true) {
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      await operation();
      if (refresh) {
        updateWorkspace(await request<ArtworkWorkspace>(path));
        if (!focusedOracle && studioPage === "advanced") setBatchWorkspace(await request<BatchWorkspace>(path + "/batch"));
      }
    } catch (caught) {
      if (codexProvider && caught instanceof ApiError && caught.status === 403) {
        const updated = await request<ArtworkWorkspace>(path, { cache: "no-store" }).catch(() => undefined);
        if (updated) {
          updateWorkspace(updated);
          setError(caught.message);
          return;
        }
      }
      reportError(caught, "Couldn’t update the artwork workspace.");
    } finally {
      setBusy(false);
    }
  }

  function write<T>(suffix: string, method: string, body: object): Promise<T> {
    return request<T>(path + suffix, {
      method, body: JSON.stringify({ deck_revision: data?.deck_revision, ...body }),
    });
  }

  function batchAction(suffix: string, body: object = {}) {
    void run(async () => {
      setBatchWorkspace(await write<BatchWorkspace>("/batch/" + suffix, "POST", body));
    }, suffix === "apply");
  }

  function approveSample(candidate: string) {
    void run(() => write("/candidates/" + candidate + "/review", "PUT", {
      approved: true,
      ...(preview?.card.display_name || data?.candidates.some((row) => row.id === candidate && row.origin === "adjustment")
        ? { display_name: preview?.card.display_name ?? null, image_sha256: preview?.hash,
        legibility_confirmed: legibilityConfirmed } : {}),
    }));
  }

  async function readCommanderPreview(commander: ArtworkBatch["commander"], signal?: AbortSignal) {
    if (!commander.candidate) return;
    setOracle(commander.oracle);
    setFace(commander.face);
    await readPreview("/candidates/" + commander.candidate + "/image", {
      oracle: commander.oracle, face: commander.face, name: commander.name, candidate: commander.candidate, signal,
    });
  }

  function openCommanderPreview() {
    if (!batch) return;
    const commander = batch.commander;
    void run(async () => {
      setSampleEdit(undefined);
      await readCommanderPreview(commander);
      if (!commander.title_configured && commander.suggested_display_name) {
        setSampleEdit({ theme: data?.theme ?? batch.theme, reference: data?.reference ?? batch.reference ?? "",
          title: commander.suggested_display_name });
      }
    }, false);
  }

  function updateSampleTitle() {
    if (!sampleEdit || !batch?.commander.candidate) return;
    void run(async () => {
      const result = await write<BatchWorkspace>("/batch/sample/title", "PUT", {
        batch: batch.id, sample: batch.commander.candidate, display_name: sampleEdit.title.trim() || null,
      });
      setBatchWorkspace(result);
      if (result.batch) await readCommanderPreview(result.batch.commander);
      setSampleEdit(undefined);
    });
  }

  function regenerateCommanderSample() {
    if (!sampleEdit || !batch?.commander.candidate) return;
    void run(async () => {
      const revisedTheme = sampleEdit.theme.trim();
      const revisedReference = sampleEdit.reference.trim();
      const result = await write<BatchWorkspace>("/batch/sample", "POST", {
        previous_sample: batch.commander.candidate, theme: revisedTheme, reference: revisedReference,
        ...(referenceImage ? { reference_image_sha256: referenceImage } : {}),
        display_name: sampleEdit.title.trim() || null,
      });
      setTheme(revisedTheme);
      setReference(revisedReference);
      setSampleEdit(undefined);
      setPreview(undefined);
      setBatchWorkspace(result);
      setPreviewRegeneratedSample(true);
    });
  }

  async function readPreview(suffix: string, expected: PreviewRequest) {
    const result = await request<{ png: string; card: ArtworkFace; image_sha256?: string; frame?: ArtworkFrameSpec; crop?: ArtworkCrop }>(
      path + suffix, { signal: expected.signal },
    );
    if (expected.signal?.aborted) return;
    if (result.card.index !== expected.face || result.card.name !== expected.name) {
      throw new Error("The artwork does not match this card face.");
    }
    setPreviewLoaded(false);
    setGlyphsConfirmed(false);
    setLegibilityConfirmed(false);
    setTextWarningAccepted(false);
    setManaSymbols("");
    setRulesSymbols("");
    setPreview({ key: ++previewKey.current, oracle: expected.oracle, face: expected.face,
      card: { ...result.card, crop: result.crop }, src: "data:image/png;base64," + result.png,
      candidate: expected.candidate, hash: result.image_sha256, selectedRevision: expected.selectedRevision, frame: result.frame });
  }

  function show(suffix: string, candidate?: string, selectedRevision?: string) {
    void run(async () => {
      setPreview(undefined);
      await readPreview(suffix, { oracle, face, name: card?.faces[face], candidate, selectedRevision });
    }, false);
  }

  async function followCandidate(candidate: string, state: GenerationState, expected: PreviewRequest, isFeedback = false) {
    const signal = expected.signal;
    let current = state;
    while (current.status === "pending" && !signal?.aborted) {
      setRenderState(current);
      await new Promise((resolve) => window.setTimeout(resolve, 1900));
      if (signal?.aborted) return false;
      try {
        current = await request<GenerationState>(path + "/candidates/" + candidate + "/status", { signal, cache: "no-store" });
      } catch (error) {
        if (!transientArtworkError(error)) throw error;
        continue;
      }
      if (current.layer_proofs !== undefined && !signal?.aborted) setLayerSteps(current.layer_proofs);
    }
    if (signal?.aborted) return false;
    if (current.failure === "lettering_required") {
      const endpoint = "/candidates/" + candidate + "/lettering";
      const proof = await request<{ png: string; card: ArtworkFace; image_sha256: string; lettering_style: string;lettering_layout?: string; flavor_text?: string; typography?: Profile }>(
        path + endpoint, { signal, cache: "no-store" },
      );
      const ink = await studioLetteringPng("data:image/png;base64," + proof.png, proof.card, proof.lettering_style,
        { layout: proof.lettering_layout, flavor: proof.flavor_text, typography: proof.typography });
      if (signal?.aborted) return false;
      current = await write<GenerationState>(endpoint, "PUT", {
        image_sha256: proof.image_sha256, png: ink.slice(ink.indexOf(",") + 1),
      });
    }
    if (current.status === "ready" || current.editable_draft && current.failure !== "portrait_out_of_ratio") {
      await readPreview("/candidates/" + candidate + "/image", { ...expected, candidate });
      if (current.editable_draft && !signal?.aborted) {
        setError(current.failure === "text_check_unavailable" ? "The text check is unavailable. Your draft is saved."
          : "This draft needs a layout or text correction. Inspect it and request another edit of the same image.");
      }
      return !signal?.aborted;
    }
    if (isFeedback) setError("The artwork provider couldn’t finish the image edit. Reopen the earlier image to try again.");
    else if (current.failure) {
      setError(generationErrors[current.failure] ?? "Codex could not generate the complete card. Try again.");
    }
    return false;
  }

  function generate(suffix: string, body: object, pendingCandidate?: string, isFeedback = false) {
    void run(async () => {
      setPreview(undefined);
      setGenerating(isFeedback ? "feedback" : kind);
      setLayerSteps(0);
      revealDraft.current = true;
      const controller = new AbortController();
      generationPoll.current = controller;
      try {
        const result = pendingCandidate
          ? { candidate: pendingCandidate, status: "pending" as const }
          : suffix === "/candidates/generate"
            ? await submitArtworkGeneration(path, artworkSubmissionId(), { deck_revision: data?.deck_revision, ...body })
            : await write<GenerationState & { candidate: string }>(suffix, "POST", body);
        const openedFace = suffix === "/candidates/generate" && card?.layout_names?.[face] === "Flip card" ? 0 : face;
        setFace(openedFace);
        const opened = await followCandidate(result.candidate, result, { oracle, face: openedFace, name: card?.faces[openedFace], signal: controller.signal }, isFeedback);
        if (!opened) revealDraft.current = false;
      } catch (caught) {
        revealDraft.current = false;
        if (controller.signal.aborted) return;
        throw caught;
      } finally {
        if (generationPoll.current === controller) generationPoll.current = undefined;
        setRenderState(undefined);
        setGenerating(undefined);
      }
    });
  }

  function preparePrompt() {
    const query = new URLSearchParams({ display_name: displayName.trim(), art_direction: generationDirection });
    void run(async () => {
      const result = await request<PortraitPrompt>(path + "/faces/" + oracle + "/" + face + "?" + query);
      setPrompt(result.prompt);
    }, false);
  }

  function savePlacement() {
    if (!preview?.hash || !placement || placement.key !== preview.key) return;
    const before = preview;
    void run(async () => {
      const { candidate } = await write<{ candidate: string }>("/candidates/adjustment", "POST", {
        oracle: before.oracle, face: before.face, candidate: before.candidate ?? null,
        revision: before.selectedRevision ?? null, image_sha256: before.hash,
        display_name: placement.title.trim() || null, crop: placement.crop,
      });
      await readPreview("/candidates/" + candidate + "/image", {
        oracle: before.oracle, face: before.face, name: before.card.name, candidate,
      });
      setPlacement(undefined);
      setComparison({ before, edited: candidate });
    });
  }

  function editArtwork(mode: ArtworkEdit, extendBeyondTrim = false, adjustment?: StudioAdjustment) {
    const complete = mode === "full_card";
    const overart = mode === "yugioh_overart_blank";
    const prepareBacking = mode === "text_free_backing";
    const available = overart ? data?.overart_editing_available
      : mode === "illustration" ? data?.editing_available : canEditCompleteCard;
    const direction = adjustment?.note ?? (overart ? overartDirection.trim() || "Extend the source illustration into the overart frame."
      : prepareBacking ? "Prepare the supplied artwork as a text-free backing."
      : feedback.trim() || (complete && editOverframe
      ? "Apply the selected Overframe title-band layout and preserve the source artwork."
      : ""));
    if (!preview?.hash || !direction || !available || (!adjustment && complete && editOverframe && !validOverframeRow)) return;
    const before = preview;
    void run(async () => {
      const controller = new AbortController();
      generationPoll.current = controller;
      setGenerating(overart ? "overart_blank" : "feedback");
      if (adjustment) revealDraft.current = true;
      try {
        const result = await write<GenerationState & { candidate: string }>("/candidates/feedback", "POST", {
          oracle: before.oracle, face: before.face, candidate: before.candidate ?? null, revision: before.selectedRevision ?? null,
          image_sha256: before.hash, feedback: direction,
          ...(complete ? { kind: "full_card", ...(!adjustment ? { display_name: editTitle.trim() || null } : {}) } : {}),
          ...(adjustment ? { focus: adjustment.focus,
            ...(adjustment.useRecipe && cardDirection ? { art_direction: cardDirection } : {}),
            ...(adjustment.placement ? { foreground_placement: adjustment.placement } : {}),
          } : {}),
          ...(prepareBacking ? { kind: "illustration", layout: "text_free_backing" } : {}),
          ...(overart ? { kind: "illustration", layout: "yugioh_overart_blank",
            display_name: before.card.display_name ?? (displayName.trim() || null),
            overart_source: previewCandidate?.overart_blank ? "blank" : previewCandidate?.overart_source ?? overartSource,
            ...(extendBeyondTrim ? { overart_bleed: true } : {}) } : {}),
          ...(!adjustment && complete && editOverframe ? {
            layout: "overframe_title_band", overframe_row_percent: overframeRowPercent,
          } : {}),
        });
        if (await followCandidate(result.candidate, result,
          { oracle: before.oracle, face: before.face, name: before.card.name, signal: controller.signal }, true)) {
          setComparison({ before, edited: result.candidate, guided: Boolean(adjustment) });
          if (overart) setOverartDirection("");
        } else if (adjustment) {
          revealDraft.current = false;
        }
      } catch (caught) {
        if (!controller.signal.aborted) throw caught;
      } finally {
        if (generationPoll.current === controller) generationPoll.current = undefined;
        setRenderState(undefined);
        setGenerating(undefined);
      }
    });
  }

  function reviewReadyArtwork(id: string) {
    const row = reviewableBatchFaces.find(({ candidate }) => candidate === id);
    if (!row) return;
    void run(async () => {
      setOracle(row.oracle);
      setFace(row.face);
      setSampleEdit(undefined);
      await readPreview("/candidates/" + row.candidate + "/image",
        { oracle: row.oracle, face: row.face, name: row.name, candidate: row.candidate });
    }, false);
  }

  function useEditedIllustration() {
    if (!preview || !previewCandidate?.approved) return;
    const body = { oracle: preview.oracle, face: preview.face, candidate: previewCandidate.id };
    if (replaceInBatch && batch && previewBatchFace) {
      void run(async () => {
        await write("/batch/edited-face", "PUT", { ...body, batch: batch.id, source: previewBatchFace.candidate });
      });
    } else if (replaceSelected && selected) {
      void run(async () => {
        const { revision } = await write<{ revision: string }>("/selection/edited-face", "PUT", { ...body, source: selected.id });
        await readPreview(selectedImage(revision, preview.oracle, preview.face), {
          oracle: preview.oracle, face: preview.face, name: preview.card.name, selectedRevision: revision,
        });
      });
    }
  }

  function selectArtworkForFace(choice: Face, candidate: string | null) {
    if (!data) return;
    void run(async () => {
      const number = data.candidates.find(row => row.id === candidate)?.copy_number;
      const { revision } = await write<{ revision: string | null }>("/selection/face", "PUT", {
        ...choice, source: data.selected_revision, candidate, copy_number: number,
      });
      setPreview(undefined);
      if (revision && candidate) {
        await readPreview(selectedImage(revision, choice.oracle, choice.face, number), {
          ...choice, name: label(choice), selectedRevision: revision,
        });
      }
    });
  }

  function importFile() {
    if (!file || !card) return;
    void run(async () => {
      setPreview(undefined);
      let png = kind === "illustration" ? await readIllustration(file) : await readPng(file);
      if (kind === "full_card" && fitImportToTrim) {
        const fitted = await fitPortraitToTrim("data:image/png;base64," + png);
        png = fitted.slice(fitted.indexOf(",") + 1);
      }
      const { candidate, face: importedFace = face } = await write<{ candidate: string; face?: number }>("/candidates/import", "POST", {
        oracle, face, png, kind, display_name: displayName.trim() || null,
        ...(kind === "full_card" && cardDirection ? { art_direction: cardDirection } : {}),
        ...(overartImport ? { overart_source: overartSource } : {}),
      });
      setFace(importedFace);
      await readPreview("/candidates/" + candidate + "/image", { oracle, face: importedFace, name: card.faces[importedFace], candidate });
      setFile(undefined);
      if (fileInput.current) fileInput.current.value = "";
    });
  }

  async function reviewOverartComposite(image: string, title: string, rows: LetteringProofRows) {
    if (busy || !preview || !previewCandidate?.overart_blank) return;
    setBusy(true);
    try {
      const fitted = await fitPortraitToTrim(image);
      const { candidate, face: importedFace = preview.face } = await write<{ candidate: string; face?: number }>("/candidates/import", "POST", {
        oracle: preview.oracle, face: preview.face, png: fitted.slice(fitted.indexOf(",") + 1),
        kind: "full_card", display_name: title || null, lettered_from: previewCandidate.id, lettering_rows: rows,
      });
      setFace(importedFace);
      await readPreview("/candidates/" + candidate + "/image", {
        oracle: preview.oracle, face: importedFace, name: card?.faces[importedFace] ?? preview.card.name, candidate,
      });
      updateWorkspace(await request<ArtworkWorkspace>(path));
    } finally {
      setBusy(false);
    }
  }

  function changeSelectedRevision(revision: string | null) {
    void run(async () => {
      await write("/selection", "PUT", { revision });
      setData((current) => current && { ...current, selected_revision: revision });
      setPreview(undefined);
      const chosen = data && focusedOracle && selectedFace(data, focusedOracle, revision);
      if (chosen && card && focusedOracle) {
        setFace(chosen.face);
        await readPreview(selectedImage(chosen.revision, focusedOracle, chosen.face), {
          oracle: focusedOracle, face: chosen.face, name: card.faces[chosen.face], selectedRevision: chosen.revision,
        });
      }
    });
  }

  const showSelectedAbove = Boolean(focusedOracle && (preview?.selectedRevision || comparison?.before.selectedRevision));
  const showingSample = Boolean(!focusedOracle && batch?.commander.candidate
    && batch.commander.candidate === preview?.candidate);
  const previewBatchFace = preview && reviewableBatchFaces.find((row) => row.oracle === preview.oracle && row.face === preview.face);
  const overartBlank = previewCandidate?.overart_blank === true;
  const overartBleed = previewCandidate?.overart_bleed === true;
  const overartSourcePreview = Boolean(previewCandidate?.overart_source);
  const isEditedCandidate = !fullPreview && !overartBlank && (previewCandidate?.origin === "feedback" || previewCandidate?.origin === "adjustment");
  const showingBatchPreview = !focusedOracle && Boolean(previewBatchFace && (
    preview?.candidate === previewBatchFace.candidate || comparison?.before.candidate === previewBatchFace.candidate
  ));
  const replaceInBatch = Boolean(!focusedOracle && batch && !batch.active && !batch.revision
    && previewBatchFace && isEditedCandidate && previewBatchFace.candidate !== previewCandidate?.id);
  const replaceSelected = Boolean(preview && !replaceInBatch && isEditedCandidate
    && selected?.faces.some((row) => row.oracle === preview.oracle && row.face === preview.face));
  const batchIsCurrent = Boolean(batch && batch.theme === data?.theme && (batch.reference ?? "") === (data?.reference ?? "")
    && batch.provider === data?.generation_provider && batch.direction_current !== false);
  const themeUnsaved = theme.trim() !== data?.theme || reference.trim() !== (data?.reference ?? "");
  const batchFinished = Boolean(batch && batch.counts.ready + batch.counts.skipped === batch.total);
  const sampleExceedsAllowance = Boolean(estimate && estimate.sample_requests > estimate.requests_remaining);
  const bulkExceedsAllowance = Boolean(estimate && estimate.bulk_requests > estimate.requests_remaining);
  const sharingArtwork = Boolean(selected && data?.publication?.shared_revision === selected.id);
  const edit = placement && placement.key === preview?.key ? placement : undefined;
  const originalCrop = preview?.card.crop ?? DEFAULT_ARTWORK_CROP;
  const editTitle = feedbackTitle?.key === preview?.key ? feedbackTitle?.value ?? ""
    : preview?.card.display_name ?? (fullPreview ? "" : displayName);
  const placementChanged = Boolean(edit && (edit.title.trim() !== (preview?.card.display_name ?? "")
    || edit.crop.x !== originalCrop.x || edit.crop.y !== originalCrop.y || edit.crop.zoom !== originalCrop.zoom));
  const previewFace = preview && edit
    ? { ...preview.card, display_name: edit.title.trim() || undefined, crop: edit.crop }
    : preview && showingSample && sampleEdit
      ? { ...preview.card, display_name: sampleEdit.title.trim() || undefined } : preview?.card;
  const frameCandidate = !fullPreview ? preview?.candidate ?? preview?.selectedRevision : undefined;
  const candidateFrame = preview?.selectedRevision ? preview.frame
    : comparison?.before.frame ?? artworkFrameFromBrief(showingSample || showingBatchPreview ? batch?.theme ?? data?.theme : data?.theme);
  const previewFrame = candidateFrame && frameCandidate
    ? { ...candidateFrame, rules: previewRules[frameCandidate] ?? candidateFrame.rules } : undefined;
  const sameSampleTheme = sampleEdit?.theme.trim() === batch?.theme && sampleEdit?.reference.trim() === (batch?.reference ?? "");
  const cannotRegenerateSample = busy || batch?.active || !generationAvailable || !sampleEdit?.theme.trim()
    || !themeWithinLimit(sampleEdit.theme, sampleEdit.reference) || !batchWorkspace?.can_plan
    || (sameSampleTheme && (!batch?.commander.retryable || batch.started
      || (estimate?.requests_remaining ?? 0) < 1));
  const guidedBefore = comparison?.guided && comparison.edited === preview?.candidate ? comparison.before : undefined;
  const hasStudioBefore = Boolean(previewCandidate?.studio_focus || guidedBefore);
  const compareToOriginal = !hasStudioBefore || (comparisonChoice?.key === preview?.key && comparisonChoice?.original);
  const previewCard = preview && (<figure className="deck-artwork-preview" aria-label={"Card preview for " + preview.card.name}>
      {overartBlank || overartSourcePreview ? <img key={preview.key} className="deck-overart-image" src={preview.src}
        alt={overartBlank ? "Text-free overart blank" : "Selected Yu-Gi-Oh! source image"}
        onLoad={() => setPreviewLoaded(true)} onError={() => setPreviewLoaded(false)} /> :
        <>
        {hasStudioBefore && <div className="deck-artwork-actions artwork-draft-compare-actions" aria-label="Compare revised draft">
          <button type="button" className="secondary-button" aria-pressed={!compareToOriginal}
            onClick={() => setComparisonChoice({ key: preview.key, original: false })}>Before this edit</button>
          <button type="button" className="secondary-button" aria-pressed={Boolean(compareToOriginal)}
            onClick={() => setComparisonChoice({ key: preview.key, original: true })}>Original printing</button>
        </div>}
        <div className="artwork-studio-comparison" aria-label="Original and alternate artwork" ref={comparisonTarget} tabIndex={-1}>
          {!compareToOriginal ? <ArtworkBeforeImage key={preview.key} name={preview.card.name} immediate={guidedBefore?.src}
            path={preview.candidate ? path + "/candidates/" + preview.candidate + "/before" : undefined} /> :
          base.hasExplicitBase && preview.oracle === oracle && preview.face === face
            ? <ArtworkSourceImage src={base.image} name={preview.card.name} label={base.label} /> :
          <OriginalCardPrinting key={preview.oracle + "/" + preview.face}
            name={preview.card.name} face={preview.face} oracle={preview.oracle}
            printing={data?.cards.find((choice) => choice.oracle === preview.oracle)?.printing} />}
          <div>
            <strong>{preview.selectedRevision ? "Selected artwork" : "Draft artwork"}</strong>
            <ArtworkCardFace key={preview.key} face={previewFace ?? preview.card} src={preview.src}
              frameSpec={previewFrame} onLoad={() => setPreviewLoaded(true)}
              onError={() => { setPreviewLoaded(false); setError("Couldn’t load the artwork to preview."); }} />
          </div>
        </div></>}
      <details className="deck-artwork-earlier">
        <summary>Print, lettering and restoration tools</summary>
      {fullPreview && <ArtworkEdgeInspector key={"edge-" + preview.key} src={preview.src} />}
      {fullPreview && (preview.selectedRevision || previewCandidate?.status === "ready") &&
        <button type="button" className="secondary-button" disabled={busy || !previewLoaded}
          onClick={() => void run(() => downloadPrintPortrait(preview.src, preview.card.display_name ?? preview.card.name), false)}>
          Download 609.6 ppi print PNG
        </button>}
      {previewFrame && frameCandidate && <label>Preview rules treatment
        <select value={previewFrame.rules} onChange={(event) => {
          const rules = event.target.value as ArtworkFrameSpec["rules"];
          setPreviewRules((current) => ({ ...current, [frameCandidate]: rules }));
        }}>
          <option value="paper">Paper panel</option>
          <option value="glass">Glass panel</option>
          <option value="over-art">Text over artwork</option>
        </select>
      </label>}
      {!fullPreview && !overartBlank && !overartSourcePreview && preview.hash && (preview.candidate || preview.selectedRevision) && !edit &&
        <button type="button" className="secondary-button" disabled={busy || !previewLoaded}
          onClick={() => setPlacement({ key: preview.key, title: preview.card.display_name ?? "", crop: originalCrop })}>
          Edit crop and title
        </button>}
      {edit && <form className="deck-artwork-feedback" aria-label="Crop and title"
        onSubmit={(event) => { event.preventDefault(); savePlacement(); }}>
        <label>Alternate title
          <input value={edit.title} maxLength={80} disabled={busy}
            onChange={(event) => setPlacement({ ...edit, title: event.target.value })} />
        </label>
        {([["x", "Horizontal position", 0, 100], ["y", "Vertical position", 0, 100],
          ["zoom", "Zoom", 100, 200]] as const).map(([field, label, min, max]) =>
          <label key={field}>{label} <output>{edit.crop[field]}%</output>
            <input type="range" min={min} max={max} value={edit.crop[field]} disabled={busy}
              aria-label={label} onChange={(event) => setPlacement({
                ...edit, crop: { ...edit.crop, [field]: Number(event.target.value) },
              })} />
          </label>)}
        <div className="deck-artwork-actions">
          <button type="submit" className="secondary-button" disabled={busy || !placementChanged}>Save adjustment</button>
          <button type="button" className="link-button" disabled={busy}
            onClick={() => setPlacement({ ...edit, crop: DEFAULT_ARTWORK_CROP })}>Reset crop</button>
          <button type="button" className="link-button" disabled={busy} onClick={() => setPlacement(undefined)}>Cancel</button>
        </div>
      </form>}
      {previewLoaded && !overartSourcePreview && <LayeredCardEditor key={"lettering-layers-" + preview.key + "-" + overartBlank} face={preview.card}
        currentArtwork={preview.src} initialTitle={editTitle || preview.card.display_name || preview.card.name}
        initialRow={validOverframeRow ? overframeRowPercent : 12} isOverartBlank={overartBlank} hasExtendedArt={overartBleed} disabled={busy}
        onReview={overartBlank && data?.full_card_verification_available ? reviewOverartComposite : undefined} />}
      {overartBlank && <a href={preview.src} download="quorune-overart-blank.png">Download text-free blank PNG</a>}
      {data?.overart_editing_available && preview.hash && (preview.candidate || preview.selectedRevision) && !edit &&
        <details className="deck-artwork-feedback" open={overartSourcePreview || undefined}>
          <summary>{overartBlank ? "Refine the overart blank" : "Yu-Gi-Oh! overart blank"}</summary>
          {!overartBlank && !overartSourcePreview && <label>Yu-Gi-Oh! source format
            <select aria-label="Yu-Gi-Oh! source format" value={overartSource} disabled={busy}
              onChange={event => setOverartSource(event.target.value as "printing" | "cropped")}>
              <option value="printing">Standard full-card printing</option>
              <option value="cropped">Cropped illustration</option>
            </select>
          </label>}
          {(previewCandidate?.overart_source === "cropped" || (!overartSourcePreview && !overartBlank && overartSource === "cropped")) &&
            <p>Uses the Amber Overframe template as a separate reference.</p>}
          <label>{overartBlank ? "What should change in the blank?" : "What should extend beyond the art window? (optional)"}
            <textarea value={overartDirection} disabled={busy} rows={3} maxLength={4000}
              onChange={event => setOverartDirection(event.target.value)} />
          </label>
          <button type="button" className="secondary-button" onClick={() => editArtwork("yugioh_overart_blank")}
            disabled={busy || !previewLoaded || (overartBlank && !overartDirection.trim())}>
            {overartBlank ? "Revise overart blank with Codex" : "Extend artwork into a blank with Codex"}
          </button>
          {overartBlank && !overartBleed && <button type="button" className="secondary-button"
            disabled={busy || !previewLoaded} onClick={() => editArtwork("yugioh_overart_blank", true)}>
            Extend artwork 10% beyond trim
          </button>}
        </details>}
      {fullPreview && previewLoaded && <SubtitleUnderlayEditor key={"subtitle-underlay-" + preview.key} image={preview.src}
        initialRow={validOverframeRow ? overframeRowPercent : 12} subtitle={preview.card.name} />}
      </details>
      {!fullPreview && !overartBlank && !overartSourcePreview && data?.full_card_editing_available && <details className="deck-artwork-earlier">
        <summary>Source image sent to Codex</summary>
        <img src={preview.src} alt={"Source image for " + preview.card.name} />
      </details>}
      {comparison && !comparison.guided && comparison.edited === preview.candidate && <details className="deck-artwork-earlier">
        <summary>{fullPreview ? "Earlier image" : "Earlier illustration"}</summary>
        <img src={comparison.before.src} alt={(fullPreview ? "Earlier image for " : "Earlier illustration for ") + comparison.before.card.name} />
      </details>}
      {fullPreview && canEditCompleteCard && preview.hash && (preview.candidate || preview.selectedRevision) &&
        <ArtworkDraftAdjustments key={"refine-" + preview.key} disabled={busy || !previewLoaded}
          editableLayers={Boolean(previewCandidate?.editable_layers)} hasRecipe={Boolean(cardDirection && themeWithinLimit(cardDirection, reference))}
          onApply={(adjustment) => editArtwork("full_card", false, adjustment)}
          onEditRecipe={() => {
            if (!templateLab.current) return;
            templateLab.current.scrollIntoView({ block: "start" });
            templateLab.current.focus({ preventScroll: true });
          }} />}
      {!edit && !overartBlank && !overartSourcePreview && (fullPreview ? canEditCompleteCard : data?.editing_available || canEditCompleteCard)
        && preview.hash && (preview.candidate || preview.selectedRevision) &&
        <form className="deck-artwork-feedback" onSubmit={(event) => {
          event.preventDefault();
          editArtwork(fullPreview || !data?.editing_available ? "full_card" : "illustration");
        }}>
          {canEditCompleteCard && <label>Alternate title on complete card
            <input value={editTitle} maxLength={80} disabled={busy}
              onChange={(event) => setFeedbackTitle({ key: preview.key, value: event.target.value })} />
          </label>}
          {data?.full_card_editing_available && <label>Complete-card layout
            <select value={editOverframe ? "overframe_title_band" : ""} disabled={busy}
              onChange={(event) => setEditOverframe(event.target.value === "overframe_title_band")}>
              <option value="">Standard</option>
              <option value="overframe_title_band">Overframe title band</option>
            </select>
          </label>}
          {data?.full_card_editing_available && editOverframe && <label>Subtitle and mana row (% from top)
            <input type="number" min={8} max={25} step={1} value={overframeRow} disabled={busy}
              onChange={(event) => setOverframeRow(event.target.value)} />
          </label>}
          <label>Feedback for this image
            <textarea value={feedback} rows={3} maxLength={4000} disabled={busy}
              placeholder={fullPreview ? "Describe what to change and which visual details to keep."
                : "For example, keep the figures and give the flask a softer glow."}
              onChange={(event) => setFeedback(event.target.value)} />
          </label>
          <div className="deck-artwork-actions">
            {!fullPreview && data?.editing_available && <button type="submit" className="secondary-button"
              disabled={busy || !previewLoaded || !feedback.trim()}>
              Edit this illustration{!codexProvider && " with API credits"}
            </button>}
            {data?.full_card_editing_available && <button type="button" className="secondary-button"
              disabled={busy || !previewLoaded} onClick={() => editArtwork("text_free_backing")}>
              Prepare text-free backing with Codex
            </button>}
            {canEditCompleteCard && <button type="button" className="secondary-button"
              disabled={busy || !previewLoaded || (editOverframe ? !validOverframeRow : !feedback.trim())} onClick={() => editArtwork("full_card")}>
              {fullPreview ? "Edit this complete card with Codex" : "Compose complete card with Codex"}
            </button>}
          </div>
        </form>}
      {!edit && !overartBlank && !overartSourcePreview && (fullPreview || preview.card.display_name || previewCandidate?.origin === "adjustment") && <figcaption>
        <details>
          <summary>Printed card reference</summary>
          <CanonicalPortraitFields card={preview.card} />
        </details>
        <TypographyResult check={previewCandidate?.typography_check} />
        {previewCandidate?.text_check_warning && <p role="status">
          {preview.card.manual_text_review
            ? <strong>Manual text review.</strong>
            : <><strong>Text check warning.</strong> The automatic check could not match the printed text to this card.</>}
          {previewCandidate.approved ? " This candidate was approved after manual review."
            : " Compare the printed names, type, rules and stats with the card reference before approving."}
        </p>}
        {preview.candidate && !previewCandidate?.editable_draft && !(showingSample && sampleEdit) && !candidates.find((row) => row.id === preview.candidate)?.approved && <>
          {fullPreview && expectedManaSymbols && <label>Mana symbols you see in the image
            <input value={manaSymbols} disabled={!previewLoaded || busy} placeholder="For example {2}{G}"
              onChange={(event) => setManaSymbols(event.target.value)} />
          </label>}
          {fullPreview && expectedRulesSymbols && <label>Rules symbols you see in the image
            <input value={rulesSymbols} disabled={!previewLoaded || busy} placeholder="For example {T}{G}"
              onChange={(event) => setRulesSymbols(event.target.value)} />
          </label>}
          {fullPreview && <label className="deck-artwork-check">
            <input type="checkbox" checked={glyphsConfirmed} disabled={!previewLoaded || busy}
              onChange={(event) => setGlyphsConfirmed(event.target.checked)} />
            Mana and other symbols match the canonical face.
          </label>}
          {previewCandidate?.text_check_warning && <label className="deck-artwork-check">
            <input type="checkbox" checked={textWarningAccepted} disabled={!previewLoaded || busy}
              onChange={(event) => setTextWarningAccepted(event.target.checked)} />
            I checked the printed text and all layout sections against the card reference.
          </label>}
          <label className="deck-artwork-check">
            <input type="checkbox" checked={legibilityConfirmed} disabled={!previewLoaded || busy}
              onChange={(event) => setLegibilityConfirmed(event.target.checked)} />
            {fullPreview ? "Both names and all text are readable, and the full card is visible."
              : previewCandidate?.origin === "adjustment" ? "The crop and card names are correct." : "The alternate title and canonical name are correct."}
          </label>
        </>}
      </figcaption>}
      {!edit && isEditedCandidate && previewCandidate && <div className="deck-artwork-actions">
        {!previewCandidate.approved && <button type="button" className="secondary-button"
          disabled={busy || !previewLoaded || Boolean(previewCandidate.kind && !presentationReviewed)}
          onClick={() => approveSample(previewCandidate.id)}>Approve edited illustration</button>}
        {previewCandidate.approved && (replaceInBatch || replaceSelected) && <button type="button"
          className="secondary-button" disabled={busy || !previewLoaded} onClick={useEditedIllustration}>
          {replaceInBatch ? "Use edit in themed artwork" : "Use edit in selected artwork"}
        </button>}
      </div>}
    </figure>);

  return <section id={DECK_ARTWORK_PANEL} data-artwork-view={studioPage} className="deck-artwork" data-testid="deck-artwork" aria-labelledby="deck-artwork-title">
    <h2 ref={summary} className="studio-sr" id="deck-artwork-title" tabIndex={-1}>Alternate artwork</h2>
    <div className="studio-heading">
      <DeckTabs id={deckId} name={deckName} artwork />
      <nav aria-label="Artwork workspace" className="artwork-workbench-nav">
        {([["cards", "Design cards"], ["upload", "Upload art"], ["runs", "Queue"], ["advanced", "Edit & publish"]] as const)
          .map(([key, title]) => <button key={key} type="button" className="secondary-button" aria-pressed={studioPage === key}
            onClick={() => {
              if (key !== studioPage && (!unimportedCrop || window.confirm("Discard your unimported crop?"))) setStudioPage(key);
            }}>{title}{key === "runs" && library.run?.active ? " · " + ((library.run.counts.working ?? 0) + (library.run.counts.waiting ?? 0)) + " left" : ""}</button>)}
      </nav>
    </div>
    {unapplied > 0 && <small role="status">{unapplied} unapplied {unapplied === 1 ? "draft" : "drafts"} saved here</small>}
    {!data && !error && <p role="status">Loading artwork…</p>}
    {error && <p role="alert" className="error-banner">{error}</p>}
    {data && <>
      <DeckTypography onSaved={() => setTypographyVersion(value => value + 1)} key={path + data.deck_revision} path={path} revision={data.deck_revision}
        disabled={busy || Boolean(library.run?.active || library.run?.stopping)} />
      {!data.selected_revision && <small>Applying approved art shows it to deck viewers. Unapplied drafts stay private.</small>}
      {data.previous_selection && <div className="deck-artwork-actions">
        <button type="button" className="secondary-button" disabled={busy}
          onClick={() => void run(async () => {
            const result = await write<{ carried: number; off_deck: number; unverified: number }>(
              "/recover-previous", "POST", { previous_selection: data.previous_selection });
            setRecovered("Restored " + result.carried + (result.carried === 1 ? " face. " : " faces. ") + (result.off_deck + result.unverified)
              + " skipped because cards or face details changed.");
          })}>Restore previous artwork</button>
        <small>Use approved artwork on matching cards. People who can view this deck will see it.</small>
      </div>}
      {recovered && <p role="status">{recovered}</p>}
      {studioPage === "upload" && <ArtworkUpload cards={data.cards} onDirty={setUnimportedCrop} initialOracle={designOracle ?? focusedOracle ?? oracle} busy={busy}
        onImport={(id, index, png) => run(async () => {
          const target = data.cards.find(item => item.oracle === id);
          if (!target) throw new Error("Select a card from this deck.");
          const { candidate, face: imported = index } = await write<{ candidate: string; face?: number }>("/candidates/import", "POST", {
            oracle: id, face: index, png, kind: "illustration", display_name: null,
          });
          setOracle(id);
          setFace(imported);
          setKind("illustration");
          setPreview(undefined);
          setStudioPage("advanced");
          await readPreview("/candidates/" + candidate + "/image", { oracle: id, face: imported, name: target.faces[imported], candidate });
        })} />}
      {studioPage === "cards" && <ArtworkRailWorkbench typographyVersion={typographyVersion} key={data.deck_revision} path={path} workspace={data} focusedOracle={focusedOracle}
          ingredients={library.data.ingredients} saveIngredient={library.saveIngredient}
          onUnsaved={setUnapplied} deckRunDraft={deckRunDraft}
          onDeckRunDraftOpened={() => setDeckRunDraft(undefined)}
          refresh={async () => updateWorkspace(await request<ArtworkWorkspace>(path, { cache: "no-store" }))}
          onRecipe={(brief, name, id) => { setDesignOracle(id); setRunRecipe({ brief, name }); }}
          queue={library.run} onStop={() => void library.stop()}
          onGenerateAll={async (brief, name, sources, faces) => {
            setRunRecipe({ brief, name });
            await library.queueMissing(brief, sources, faces);
          }}
          deckRunUnavailable={library.pending || Boolean(library.run?.active || library.run?.stopping)} deckRunProblem={library.problem}
          onAdvanced={(nextOracle, nextFace, candidate, nextRecipe) => {
            setOracle(nextOracle);
            setFace(nextFace);
            setPreview(undefined);
            if (nextRecipe) setRecipe(nextRecipe);
            setStudioPage("advanced");
            if (candidate) void run(() => readPreview("/candidates/" + candidate + "/image", {
              oracle: nextOracle, face: nextFace, name: label({ oracle: nextOracle, face: nextFace }), candidate,
            }), false);
          }} />}
      {studioPage === "runs" && <ArtworkDeckRun library={library} cards={data.cards} recipe={runRecipe.brief}
        name={runRecipe.name} onChooseTemplate={() => setStudioPage("cards")} onDraft={(draftOracle, draftFace, candidate, copyNumber) => {
          setDeckRunDraft({ oracle: draftOracle, face: draftFace, candidate, copy_number: copyNumber });
          setStudioPage("cards");
        }} />}
      {studioPage === "advanced" && <>
      <div className="workbench-toolbar studio-advanced-nav">
        <strong>{deckName} · {data.publication?.deck_public ? "Public deck" : "Private deck"}</strong>
        <button type="button" className="quiet-button" onClick={() => document.getElementById("deck-artwork-revisions")?.focus()}>Revisions & sharing ↓</button>
      </div>
      {showSelectedAbove && <section className="deck-artwork-group" aria-label="Selected artwork">
        <h3>{preview?.card.display_name ?? "Selected artwork"}</h3>
        {selected && <p>Artwork revision: {selected.name}</p>}
        <div className="deck-artwork-review" data-kind={preview?.card.artwork_kind ?? (preview?.card.display_name ? "named" : undefined)}>
          {previewCard}
        </div>
      </section>}
      <p>Choose an illustration or a complete card design for an exact face, then review it before approval.</p>
      {!focusedOracle && <ArtworkStorage path={path} revision={data.deck_revision} disabled={busy}
        label={label} onRemoved={async () => updateWorkspace(await request<ArtworkWorkspace>(path, { cache: "no-store" }))}
        onPreview={(row) => { void run(async () => {
          setOracle(row.oracle); setFace(row.face);
          await readPreview("/candidates/" + row.id + "/image", { ...row, name: label(row), candidate: row.id });
        }, false); }} />}
      <section aria-labelledby="deck-artwork-face" className="deck-artwork-group deck-artwork-studio">
        <div className="artwork-studio-heading"><h3 id="deck-artwork-face">Card design studio</h3><span>63 × 88 mm · 63:88</span></div>
        {(!focusedOracle || (card?.faces.length ?? 0) > 1) && <div className="deck-artwork-fields">
          {!focusedOracle && <label>Card
            <select aria-label="Card" value={oracle} disabled={busy} onChange={(event) => {
              setOracle(event.target.value); setFace(0); setPreview(undefined); setProofCandidate(undefined); setPrompt("");
            }}>
              {data.cards.map((row) => <option key={row.oracle} value={row.oracle}>{row.name}{row.commander ? " · Commander" : ""}</option>)}
            </select>
          </label>}
          {(card?.faces.length ?? 0) > 1 && <label>Face
            <select aria-label="Face" value={face} disabled={busy} onChange={(event) => { setFace(Number(event.target.value)); setPreview(undefined); setProofCandidate(undefined); setPrompt(""); }}>
              {card?.faces.map((name, index) => <option key={index} value={index}>{name}</option>)}
            </select>
          </label>}
        </div>}
        {card && !overartImport && <ArtworkBaseControls key={"base/" + oracle} name={card.name} oracle={oracle}
          printing={base.printing} allowUpload={printingReferenceAvailable} busy={busy}
          onChoose={base.choosePrinting} onUpload={file => void run(() => base.chooseUpload(file), false)}
          onUseApplied={printingReferenceAvailable ? base.useApplied : undefined} onReset={base.reset} />}
        {!preview && card && !overartImport && <div className="artwork-studio-comparison artwork-empty-comparison"
          aria-label="Source and draft">
          <ArtworkSourceImage src={base.image} name={card.name} label={base.label} />
          <div><strong>Draft artwork</strong><div className="artwork-studio-original artwork-studio-original-unavailable">
            {!generating ? "Choose a recipe and generate a draft." : !renderState ? "Submitting…"
              : renderState.queue_state === "queued" ? "Queued…"
              : <ArtworkRenderTime name={card.faces[face] ?? card.name}
                  started={renderState.started_at === undefined ? undefined : renderState.started_at * 1000} />}
          </div></div>
        </div>}
      <section aria-label="Artwork candidates" className="deck-artwork-group">
        <h3>Candidates for this face</h3>
        <div className="deck-artwork-review" data-preview={preview ? "true" : undefined}
          data-kind={preview?.card.artwork_kind ?? (preview?.card.display_name ? "named" : undefined)}>
          {!showSelectedAbove && !showingSample && !showingBatchPreview && previewCard}
          <div className="deck-artwork-candidates">
            {candidates.length === 0 && <p>No candidates for this face.</p>}
            {candidates.map((row) => <div key={row.id} className="deck-artwork-row">
              <span>{row.display_name && row.display_name + " · "}{
                row.overart_bleed ? "Extended overart blank" : row.overart_blank ? "Overart blank" : row.overart_source ? "Yu-Gi-Oh! source" : row.kind === "full_card"
                  ? row.text_check_warning ? (row.approved ? "Complete card · text warning overridden" : "Complete card · text check warning")
                    : row.status === "ready" ? "Complete card · text verified" : "Complete card" : row.origin === "import" ? "Imported"
                  : row.origin === "feedback" ? (row.studio_focus ? studioFocusLabels[row.studio_focus] + " revision" : "Edited illustration") : row.origin === "adjustment" ? "Adjusted placement" : "Generated"
              } · {
                row.failure === "lettering_required" ? "Ready for lettering" : row.editable_draft ? (row.failure === "text_check_unavailable" ? "Text check unavailable" : "Text needs correction") : row.status === "failed" ? "Generation failed" : row.status === "pending" ? "Generating…" :
                  row.approved ? "Approved" : "Ready for review"
              }</span>
              <div className="deck-artwork-actions">
                {row.failure === "lettering_required" && <button type="button" className="secondary-button" disabled={busy}
                  onClick={() => generate("", {}, row.id, row.origin === "feedback")}>Apply registered lettering</button>}
                {(row.status === "ready" || row.editable_draft) &&
                  <button type="button" className="secondary-button" disabled={busy}
                    onClick={() => show("/candidates/" + row.id + "/image", row.id)}>Preview</button>}
                {row.status === "ready" && !row.overart_blank && !row.overart_source && <>
                  <button type="button" className="secondary-button" disabled={busy || Boolean(edit && preview?.candidate === row.id) || (!row.approved
                    && (!previewLoaded || preview?.candidate !== row.id
                      || (row.kind && !presentationReviewed)))}
                    onClick={() => void run(async () => {
                      await write("/candidates/" + row.id + "/review", "PUT", {
                        approved: !row.approved,
                        ...(row.kind && !row.approved
                          ? { image_sha256: preview?.hash, display_name: preview?.card.display_name ?? null,
                            glyphs_confirmed: glyphsConfirmed, legibility_confirmed: legibilityConfirmed,
                            mana_symbols: manaSymbols, rules_symbols: rulesSymbols,
                            ...(row.text_check_warning ? { accept_text_check_warning: textWarningAccepted } : {}) }
                          : {}),
                      });
                    })}>
                    {row.approved ? "Undo approval" : "Approve for face"}
                  </button>
                  {row.approved && <button type="button" className="secondary-button" disabled={busy}
                    onClick={() => selectArtworkForFace({ oracle: row.oracle, face: row.face }, row.id)}>
                    {row.copy_number ? "Use this artwork for copy " + row.copy_number : "Use this artwork for this card"}
                  </button>}
                </>}
                {row.layered && <button type="button" className="secondary-button"
                  onClick={() => setProofCandidate(row.id)}>Inspect layers</button>}
                {row.origin === "generation" && row.status !== "pending" && row.failure !== "lettering_required" && generationAvailable &&
                  <button type="button" className="secondary-button" disabled={busy}
                    onClick={() => generate("/candidates/" + row.id + "/retry", {})}>
                    {codexProvider ? "Retry with Codex" : "Retry with API credits"}
                  </button>}
                {(row.origin === "generation" || row.origin === "feedback") && row.status === "pending" &&
                  <button type="button" className="secondary-button" disabled={busy}
                    onClick={() => generate("", {}, row.id, row.origin === "feedback")}>Check progress</button>}
                {row.origin !== "batch" && !reviewableBatchFaces.some((face) => face.candidate === row.id) &&
                  <button type="button" className="quiet-button" disabled={busy} onClick={() => void run(async () => {
                  await request(path + "/candidates/" + row.id, { method: "DELETE" });
                  if (preview?.candidate === row.id) setPreview(undefined);
                })}>Remove</button>}
              </div>
            </div>)}
          </div>
        </div>
        {(proofCandidate || previewCandidate?.layered) && <ArtworkLayerProofs
          key={proofCandidate ? "inspect-" + proofCandidate : previewCandidate?.id} initiallyOpen={Boolean(proofCandidate)}
          path={path + "/candidates/" + (proofCandidate ?? previewCandidate?.id) + "/layers"} />}
      </section>

        <label>Alternate display name (optional)
          <input value={displayName} maxLength={80} disabled={busy} onChange={(event) => {
            const value = event.target.value;
            setNameDrafts((current) => ({ ...current, [faceKey]: value })); setPrompt("");
          }} />
        </label>
        {kind === "full_card" && <label>Flavor text (optional)
          <input value={flavorDrafts[faceKey] ?? ""} maxLength={160} disabled={busy}
            onChange={event => {
              const value = event.currentTarget.value;
              setFlavorDrafts(current => ({ ...current, [faceKey]: value }));
            }} placeholder="A line of lore, printed separately from the rules." />
        </label>}
        {!overartImport && <ArtworkTemplateLab recipe={recipe} disabled={busy} sectionRef={templateLab} savedIngredients={library.data.ingredients}
          saveIngredient={library.saveIngredient} onApplyIngredient={useIngredient} canSave={cardDirection !== data.theme && themeWithinLimit(cardDirection, reference)} onChange={(value) => {
          setRecipe(value);
          setPrompt("");
        }} onSelectPreset={(value) => {
          useStudioRecipe(value);
          if (kind === "illustration" && (canImportCompleteCard || artworkUsesIntegratedLettering(value))) setKind("full_card");
        }} onSaveTheme={() => void run(async () => {
          await write("/theme", "PUT", { theme: cardDirection, reference });
          setTheme(cardDirection);
          setPrompt("");
        })} />}
        <div className="deck-artwork-actions studio-primary-actions">
          {!overartImport && formatCanGenerate && generationAvailable && <button type="button"
            disabled={busy || !card || !generationDirection || !themeWithinLimit(generationDirection, reference)}
            onClick={() => generate("/candidates/generate", {
              oracle, face, kind, subject: cardDirection ? subject : "", display_name: displayName.trim() || null,
              ...(kind === "full_card" && flavorDrafts[faceKey]?.trim() ? { flavor_text: flavorDrafts[faceKey].trim() } : {}),
              ...(generationDirection !== data.theme ? { art_direction: generationDirection } : {}),
              ...(layeredGeneration ? { layered: true } : {}),
              ...(kind === "full_card" && printingReferenceAvailable ? base.generationInput : {}),
            })}>
            {codexProvider ? "Generate with Codex" : "Generate with API credits"}
          </button>}
        </div>
        {!overartImport && <ArtworkRecipeShelf library={library} brief={recipeBrief} onUse={useStudioRecipe}
          onIngredient={useIngredient} readPng={readIllustration} referencePng={base.readReference}
          allowAnalysis={Boolean(data.style_analysis_available)}
          allowQueue={Boolean(printingReferenceAvailable && generationAvailable)}
          sample={previewCandidate?.approved ? previewCandidate.id : undefined} counts={counts} disabled={busy} />}
        {cardDirection && !themeWithinLimit(cardDirection, reference) &&
          <p role="status">Keep the freeform brief to 200 words and the full direction, including templates, to 4,000 characters.</p>}
        <label>Image format
          <select aria-label="Image format" value={input} disabled={busy} onChange={(event) => { setKind(event.target.value as ArtworkInput); setPreview(undefined); }}>
            <option value="illustration">Illustration</option>
            <option value="full_card" disabled={!canImportCompleteCard}>Complete card</option>
            <option value="yugioh_overart" disabled={!data.overart_editing_available}>Yu-Gi-Oh! overart</option>
          </select>
        </label>
        {kind === "illustration" && !overartImport && (recipe.choices.frame || recipe.choices.panel || recipe.choices.lettering || recipe.choices.overlap || recipe.effects?.length) &&
          <p>Illustration mode uses the illustration, composition, and palette templates. Choose Complete card to use the frame, lettering, rules panel, and overart effects.</p>}
        {overartImport && <>
          <p>Choose the exact Yu-Gi-Oh! printing or cropped artwork. Review the extended blank, then add the printed fields for {card?.faces[face] ?? "the selected MTG face"}.</p>
          <label>Yu-Gi-Oh! source format
            <select aria-label="Yu-Gi-Oh! source format" value={overartSource} disabled={busy}
              onChange={event => setOverartSource(event.target.value as "printing" | "cropped")}>
              <option value="printing">Standard full-card printing</option>
              <option value="cropped">Cropped illustration</option>
            </select>
          </label>
          {overartSource === "cropped" && <>
            <label>YGOPRODeck artwork ID or crop URL (optional)
              <input maxLength={120} value={yugiohArtwork} disabled={busy}
                onChange={event => setYugiohArtwork(event.currentTarget.value)} />
            </label>
            {yugiohArtworkId && <p><a href={"https://images.ygoprodeck.com/images/cards_cropped/" + yugiohArtworkId + ".jpg"}
              target="_blank" rel="noreferrer">Open cropped artwork</a>. Save the image and import the file below.</p>}
          </>}
        </>}
        {kind === "full_card" && <>
          <p>{formatCanGenerate ? "Generate or import a complete card at 63 × 88 mm." : "Import a complete PNG at 63 × 88 mm."}
            {manualArtReview && " This layout uses manual review of the exact rules, symbols, and printed sections."}</p>
          <div className="deck-artwork-actions">
            <button type="button" className="secondary-button" disabled={busy || !card} onClick={preparePrompt}>
              Prepare image prompt
            </button>
          </div>
          {prompt && <label>Copy this prompt to your image generator
            <textarea value={prompt} rows={6} readOnly />
          </label>}
        </>}
        {!canImportCompleteCard && <p>Enable local text verification or choose artwork-integrated lettering for manual review.</p>}
        {kind === "illustration" && <p><a href="https://ygoprodeck.com/card-database/?num=24&amp;offset=0"
          target="_blank" rel="noreferrer">Browse the YGOPRODeck card database</a></p>}
        <label>{overartImport ? "Yu-Gi-Oh! source image" : kind === "illustration" ? "Original image" : "Original PNG"}
          <input ref={fileInput} type="file" accept={kind === "illustration" ? "image/png,image/jpeg" : "image/png"} onChange={(event) => setFile(event.target.files?.[0])} />
        </label>
        {kind === "full_card" && <label className="deck-artwork-check">
          <input type="checkbox" checked={fitImportToTrim} disabled={busy}
            onChange={event => setFitImportToTrim(event.target.checked)} />
          Fit PNG to 63 × 88 mm with outside margins when needed
        </label>}
        {kind === "full_card" && printingReferenceAvailable && <label className="deck-artwork-check">
          <input type="checkbox" checked={base.useReference} disabled={busy}
            onChange={(event) => base.setUseReference(event.target.checked)} />
          Use the base image as a reference
        </label>}
        {canLayer && generationAvailable && <label className="deck-artwork-check">
          <input type="checkbox" checked={layered} disabled={busy} onChange={(event) => setLayered(event.target.checked)} />
          Generate individual layers and a finished draft (three image passes, then lettering)
        </label>}
        {!overartImport && formatCanGenerate && generationAvailable && <label>Art direction
          <textarea value={subject} rows={2} maxLength={400} disabled={busy} onChange={(event) => setSubject(event.target.value)}
            placeholder="Reimagine this card as a night watch duelist in antique brass." />
        </label>}
        {kind === "illustration" && generationAvailable && !codexProvider &&
          <p>Generation sends the saved theme and optional description to the configured artwork provider.</p>}
        {kind === "illustration" && !generationAvailable &&
          <p>{codexProvider ? "This account can import artwork. Codex generation requires access from an administrator."
            : "Import original artwork. A generation provider is unavailable on this server."}</p>}
        {generating && <p role="status">{generating === "overart_blank" ? "Extending the artwork and preparing the blank…" : generating === "feedback" ? "Editing image…" :
          generating === "full_card" ? layeredGeneration ? (`Generating layers and lettering… ${layerSteps} of 4 proofs stored`) : "Generating complete card…" : "Generating illustration…"}</p>}
        <div className="deck-artwork-actions">
          <button type="button" disabled={busy || !card || !file} onClick={importFile}>
            {overartImport ? "Import Yu-Gi-Oh! source" : "Import candidate"}
          </button>
          {hasSelectedArt && selected && <button type="button" className="secondary-button" disabled={busy}
            onClick={() => show(selectedImage(selected.id, oracle, face), undefined, selected.id)}>
            Preview selected artwork
          </button>}
        </div>
      </section>

      <section aria-label="Deck artwork theme" className="deck-artwork-group">
        <ThemeBriefFields theme={theme} reference={reference} disabled={busy} setTheme={setTheme} setReference={setReference} />

        <ArtworkThemeGuide disabled={busy} onUseExample={({ reference, brief }) => { setReference(reference); setTheme(brief); }} />
        {!focusedOracle && <ArtworkDirectionEditor key={data.deck_revision} path={path}
          revision={data.deck_revision} disabled={busy || Boolean(batch?.active)} readPng={readPng}
          run={run} onReference={setReferenceImage} />}
        <div className="deck-artwork-actions">
          <button type="button" className="secondary-button" disabled={busy || !themeUnsaved || !themeWithinLimit(theme, reference)}
            onClick={() => void run(() => write("/theme", "PUT", { theme, reference }))}>Save theme</button>
        </div>
      </section>

      {!focusedOracle && (batchWorkspace?.can_plan || batchWorkspace?.plan_problem || batch) && <section className="deck-artwork-group" aria-label="Themed deck artwork">
        <h3>Themed deck artwork</h3>
        <p>Preview your commander first. After approval, generate original illustrations for distinct saved card faces. Existing approved artwork is kept.</p>
        {batchWorkspace?.plan_problem && <p role="status">{batchWorkspace.plan_problem}</p>}
        {estimate && <div aria-label="Provider request estimate" role="group">
          <p>{estimate.sample_requests} for the commander sample · {estimate.bulk_requests} for remaining faces
            · {estimate.reused_faces} faces reused</p>
          <p>{estimate.requests_used} of {estimate.request_limit} request slots used or reserved · {estimate.requests_remaining} left</p>
          <p>Retries and cancelled requests that have already started use a slot.</p>
          {estimate.exhausted_faces > 0 && <p>{estimate.exhausted_faces} {estimate.exhausted_faces === 1 ? "face has" : "faces have"} reached the retry limit.</p>}
          {(sampleExceedsAllowance || bulkExceedsAllowance) && <p role="status">The remaining requests exceed this batch’s allowance.</p>}
        </div>}
        {batch && <>
          <p>{batch.commander.name} · {batch.theme}</p>
          <label>Faces ready or kept
            <progress value={batch.counts.ready + batch.counts.skipped} max={batch.total} />
          </label>
          <p role="status">{batch.counts.ready + batch.counts.skipped} of {batch.total} faces ready or kept
            {batch.revision ? " · Applied" : batch.cancelled ? (batch.active ? " · Cancelling" : " · Cancelled") :
              batch.stopping ? " · Pausing after the current image" :
                batch.active ? " · Generating" : batch.interrupted ? " · Interrupted" : ""}</p>
          {batch.failed_faces.length > 0 && <p role="alert">{batch.failed_faces.map((row) => row.name).join(", ")} generation needs attention.</p>}
        </>}
        {reviewableBatchFaces.length > 0 && <label>Review generated artwork
          <select value={preview?.candidate ?? ""} disabled={busy} onChange={(event) => reviewReadyArtwork(event.target.value)}>
            <option value="">Choose a generated face</option>
            {reviewableBatchFaces.map(({ candidate, name }) => <option key={candidate} value={candidate}>{name}</option>)}
          </select>
        </label>}
        {(showingSample || showingBatchPreview) && previewCard}
        {showingSample && preview && batch && !sampleEdit && <button type="button" className="secondary-button"
          disabled={busy || batch.active} onClick={() => setSampleEdit({ theme: data.theme, reference: data.reference ?? "",
            title: preview.card.display_name ?? (batch.commander.title_configured ? "" : batch.commander.suggested_display_name ?? "") })}>
          Edit commander sample
        </button>}
        {showingSample && sampleEdit && <div role="group" aria-label="Edit commander sample">
          <ThemeBriefFields theme={sampleEdit.theme} reference={sampleEdit.reference} disabled={busy} revised
            setTheme={(value) => setSampleEdit({ ...sampleEdit, theme: value })}
            setReference={(value) => setSampleEdit({ ...sampleEdit, reference: value })} />
          <label>Alternate commander title
            <input value={sampleEdit.title} maxLength={80} disabled={busy}
              onChange={(event) => setSampleEdit({ ...sampleEdit, title: event.target.value })} />
          </label>
          <p>Updating the title keeps this image. Regenerating uses one provider request.</p>
          <div className="deck-artwork-actions">
            <button type="button" className="secondary-button" disabled={busy || batch?.active || Boolean(batch?.revision)}
              onClick={updateSampleTitle}>Update preview title</button>
            <button type="button" className="secondary-button" disabled={cannotRegenerateSample}
              onClick={regenerateCommanderSample}>Save theme and regenerate sample{referenceImage && " with reference PNG"}
              {!codexProvider && " with API credits"}</button>
            <button type="button" className="quiet-button" disabled={busy} onClick={() => setSampleEdit(undefined)}>Cancel edits</button>
          </div>
        </div>}
        <div className="deck-artwork-actions">
          {(!batch || !batchIsCurrent || (!batch.started && batch.commander.retryable &&
            (batch.commander.status === "failed" || (batch.cancelled && batch.commander.status !== "ready")))) &&
            <button type="button" className="secondary-button" disabled={busy || !generationAvailable || !data.theme
              || themeUnsaved || batch?.active || !batchWorkspace?.can_plan || sampleExceedsAllowance}
              onClick={() => batchAction("sample", referenceImage ? { reference_image_sha256: referenceImage } : {})}>
              {batchIsCurrent ? "Retry commander sample" : "Generate commander sample"}{referenceImage && " with reference PNG"}
              {!codexProvider && " with API credits"}
            </button>}
          {batch?.commander.status === "ready" && batch.commander.candidate && <button type="button" className="secondary-button" disabled={busy}
            onClick={openCommanderPreview}>Preview commander sample</button>}
          {batch?.commander.candidate && showingSample && !batch.commander.approved && <button type="button" className="secondary-button"
            disabled={busy || Boolean(sampleEdit) || !previewLoaded || Boolean(preview?.card.display_name && !presentationReviewed)}
            onClick={() => approveSample(batch.commander.candidate!)}>Approve commander sample</button>}
          {batch && batch.commander.approved && batchIsCurrent && !batch.active && batch.retryable && <button type="button"
            disabled={busy || !generationAvailable || themeUnsaved || !batchWorkspace?.can_plan || bulkExceedsAllowance}
            onClick={() => batchAction("run", { batch: batch.id })}>
            {batch.started ? "Resume deck generation" : "Generate remaining artwork"}{!codexProvider && " with API credits"}
          </button>}
          {batch?.active && <button type="button" className="secondary-button" disabled={busy || batch.cancelled || batch.stopping}
            onClick={() => batchAction("cancel", { batch: batch.id })}>
            {batch.started ? "Cancel remaining artwork" : "Cancel generation"}
          </button>}
        </div>
        {batch && batchFinished && !batch.revision && !batch.active && batch.commander.approved && <>
          <label>Themed artwork revision name
            <input value={batchName} maxLength={80} placeholder="Themed artwork" onChange={(event) => setBatchName(event.target.value)} />
          </label>
          <div className="deck-artwork-actions"><button type="button" disabled={busy}
            onClick={() => batchAction("apply", { batch: batch.id, name: batchName.trim() || "Themed artwork" })}>
            Apply themed artwork
          </button></div>
        </>}
      </section>}

      <section className="deck-artwork-group" aria-label="Artwork revisions">
        <h3 tabIndex={-1} id="deck-artwork-revisions">Artwork revisions</h3>
        <p>{deckName} · {data.publication?.deck_public ? (sharingArtwork ? "Artwork shared on this public deck" : "Public deck · No artwork shared") : "Private deck"}</p>
        {approved.map((row) => <label key={row.id} className="deck-artwork-check">
          <input type="checkbox" checked={checked.includes(row.id)} disabled={busy}
            onChange={(event) => {
              const include = event.target.checked;
              setChecked((ids) => include
                ? [...ids.filter((id) => !approved.some((other) => (
                    other.id === id && other.oracle === row.oracle && other.face === row.face
                  ))), row.id]
                : ids.filter((id) => id !== row.id));
            }} />
          Include {row.display_name ?? label(row)}{row.kind === "full_card" ? " · complete card" : ""}
        </label>)}
        <label>Artwork revision name
          <input value={revisionName} maxLength={80} onChange={(event) => setRevisionName(event.target.value)} />
        </label>
        <div className="deck-artwork-actions">
          <button type="button" className="secondary-button" disabled={busy || !revisionName.trim() || !checked.length}
            onClick={() => void run(async () => {
              await write("/revisions", "POST", { name: revisionName, candidates: checked });
              setRevisionName(""); setChecked([]);
            })}>Save artwork revision</button>
        </div>
        {data.revisions.map((row) => <div key={row.id} className="deck-artwork-row">
          <span>{row.name} · {row.faces.length} {row.faces.length === 1 ? "face" : "faces"}</span>
          <button type="button" className="secondary-button" disabled={busy || selected?.id === row.id}
            onClick={() => changeSelectedRevision(row.id)}>
            {selected?.id === row.id ? "Selected" : "Use this artwork revision"}
          </button>
        </div>)}
        {selected && <button type="button" className="quiet-button" disabled={busy}
          onClick={() => changeSelectedRevision(null)}>Use original artwork</button>}
      </section>
      {focusedOracle && selected?.faces.some((item) => item.oracle === oracle && item.face === face) &&
        <button type="button" className="secondary-button" disabled={busy}
          onClick={() => selectArtworkForFace({ oracle, face }, null)}>Use original printing for this card</button>}
      {selected && data.publication && <section className="deck-artwork-group" aria-label="Public artwork">
        <h3>Public artwork</h3>
        {data.publication.deck_public ? <>
          <p>{sharingArtwork ? "Visitors can see this artwork on the public deck."
            : "Anyone who opens this public deck revision can see the artwork you share."}</p>
          <div className="deck-artwork-actions">
            <button type="button" className="secondary-button" disabled={busy}
              onClick={() => void run(async () => {
                await write("/publication", "PUT", { revision: sharingArtwork ? null : selected.id });
              })}>
              {sharingArtwork ? "Stop sharing artwork" : "Share selected artwork"}
            </button>
          </div>
        </> : <p>Make this saved revision public to share the selected artwork.</p>}
      </section>}
      {busy && <p role="status">Updating artwork…</p>}
      </>}
    </>}
  </section>;
}

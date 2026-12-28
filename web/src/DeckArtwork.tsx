import { readPng, readIllustration } from "./artworkUploadImage";
import { type Profile } from "./DeckTypography";
import { ArtworkUpload } from "./ArtworkUpload";
import { PersonalDeckTools } from "./PersonalModels";
import { DeckTabs } from "./DeckTabs";
import { ArtworkRenderTime } from "./ArtworkRenderTime";
import { useEffect, useRef, useState, type RefObject } from "react";
import type { LobbyNavigationGuard } from "./lobbyRoutes";
import { ApiError, errorMessage, request } from "./api";
import { type ArtworkFace } from "./ArtworkCardFace";
import { ArtworkDirectionEditor, ThemeBriefFields, themeWithinLimit } from "./ArtworkDirectionEditor";
import { ArtworkThemeGuide } from "./ArtworkThemeGuide";
import { ArtworkBaseControls, ArtworkSourceImage, useStudioBaseSource } from "./ArtworkBaseSource";
import { useArtworkSession } from "./ArtworkSession";
import { ArtworkRailWorkbench } from "./ArtworkRailWorkbench";
import { artworkSubmissionId, submitArtworkGeneration, transientArtworkError } from "./artworkGeneration";
import { ArtworkDeckRun, useArtworkRecipeLibrary } from "./ArtworkRecipeShelf";
import { applyArtworkIngredient, artworkUsesIntegratedLettering, combineArtworkBrief, emptyArtworkRecipe, readArtworkRecipe, type ArtworkRecipe, type RecipeIngredient } from "./artworkTemplates";
import { ArtworkStorage } from "./ArtworkStorage";
import {
 artworkPath,
 DECK_ARTWORK_PANEL,
 rowArtwork,
 selectedImage,
 type ArtworkKind,
 type ArtworkWorkspace,
 type DeckArtworkRows,
 type Face
} from "./deckArtworkWorkspace";
import { type StudioAdjustment } from "./ArtworkDraftAdjustments";
import { studioLetteringPng, type LetteringProofRows } from "./cardLettering";
import { fitPortraitToTrim } from "./printPortrait";
import { artworkFrameFromBrief, DEFAULT_ARTWORK_CROP, type ArtworkCrop, type ArtworkFrameSpec } from "./artwork-frame";
import { ArtworkBatchSection } from "./deckArtwork/ArtworkBatchSection";
import { ArtworkCandidatesSection } from "./deckArtwork/ArtworkCandidatesSection";
import { ArtworkRevisionsSection } from "./deckArtwork/ArtworkRevisionsSection";
import { ArtworkStudioControls } from "./deckArtwork/ArtworkStudioControls";
import { DeckArtworkPreview } from "./deckArtwork/DeckArtworkPreview";
import { useArtworkBatch } from "./deckArtwork/useArtworkBatch";
import {
  computeDeckArtworkCounts,
  generationErrors,
  portraitReviewParts,
  printedPartRules,
  selectedFace,
  type ArtworkEdit,
  type ArtworkInput,
  type BatchWorkspace,
  type GenerationState,
  type PortraitPrompt,
  type Preview,
  type PreviewRequest,
} from "./deckArtwork/model.ts";
import "./deck-artwork.css";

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
    navigationGuard.current = (leave) => {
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
  const [previewRules, setPreviewRules] = useState<Partial<Record<string, ArtworkFrameSpec["rules"]>>>({});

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
          ? await request<ArtworkWorkspace>(path, { signal: controller.signal, cache: "no-store" })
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
  const counts = computeDeckArtworkCounts(data?.cards);
  const hasSelectedArt = selected?.faces.some((row) => row.oracle === oracle && row.face === face);
  const approved = data?.candidates.filter((row) => row.approved) ?? [];
  const fullPreview = preview?.card.artwork_kind === "full_card";
  const previewCandidate = data?.candidates.find((row) => row.id === preview?.candidate);
  const reviewParts = preview ? portraitReviewParts(preview.card) : [];
  const expectedManaSymbols = reviewParts.map((part) => part.mana_cost).join("");
  const sharedRules = preview?.card.shared_rules ?? [];
  const reviewRules = [...reviewParts.map((part) => printedPartRules(part, sharedRules)), ...sharedRules].join("\n");
  const expectedRulesSymbols = reviewRules.match(/\{[^{}]+\}/g)?.join("") ?? "";
  const canEditCompleteCard = Boolean(data?.full_card_editing_available
    || (data?.overart_editing_available && (preview?.card.manual_text_review || preview?.card.layout_name || manualArtReview)));
  const symbolsMatch = manaSymbols.replace(/\s+/g, "") === expectedManaSymbols
    && rulesSymbols.replace(/\s+/g, "") === expectedRulesSymbols;
  const presentationReviewed = Boolean(preview?.hash && legibilityConfirmed
    && (!fullPreview || (glyphsConfirmed && symbolsMatch))
    && (!previewCandidate?.text_check_warning || textWarningAccepted));

  function useStudioRecipe(value: ArtworkRecipe) {
    const saved = new Map(library.data.ingredients.map((item) => ["user-" + item.id, item]));
    setRecipe({ ...value, ingredients: value.ingredients?.map((item) => ({
      ...item, name: saved.get(item.id)?.name ?? item.name,
    })) });
    setPrompt("");
  }

  function useIngredient(ingredient: RecipeIngredient) {
    setRecipe((current) => applyArtworkIngredient(current, ingredient));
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
    setError(errorMessage(caught, fallback));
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

  function approveSample(candidate: string) {
    void run(() => write("/candidates/" + candidate + "/review", "PUT", {
      approved: true,
      ...(preview?.card.display_name || data?.candidates.some((row) => row.id === candidate && row.origin === "adjustment")
        ? { display_name: preview?.card.display_name ?? null, image_sha256: preview?.hash,
        legibility_confirmed: legibilityConfirmed } : {}),
    }));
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
      const proof = await request<{ png: string; card: ArtworkFace; image_sha256: string; lettering_style: string; lettering_layout?: string; flavor_text?: string; typography?: Profile }>(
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

  const {
    batch, estimate, reviewableBatchFaces, batchName, setBatchName, sampleEdit, setSampleEdit,
    batchIsCurrent, batchFinished, sampleExceedsAllowance, bulkExceedsAllowance, cannotRegenerateSample,
    batchAction, openCommanderPreview, updateSampleTitle, regenerateCommanderSample, reviewReadyArtwork,
  } = useArtworkBatch({
    path, focusedOracle, studioPage, data, batchWorkspace, setBatchWorkspace, referenceImage, busy,
    generationAvailable, setOracle, setFace, setTheme, setReference, setPreview, readPreview,
    reportError, updateWorkspace, run, write,
  });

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
      const number = data.candidates.find((row) => row.id === candidate)?.copy_number;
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

  function importIllustration(id: string, index: number, png: string) {
    return run(async () => {
      const target = data?.cards.find(item => item.oracle === id);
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
  const themeUnsaved = theme.trim() !== data?.theme || reference.trim() !== (data?.reference ?? "");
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
  const guidedBefore = comparison?.guided && comparison.edited === preview?.candidate ? comparison.before : undefined;
  const hasStudioBefore = Boolean(previewCandidate?.studio_focus || guidedBefore);
  const compareToOriginal = Boolean(!hasStudioBefore || (comparisonChoice?.key === preview?.key && comparisonChoice?.original));
  const previewCard = preview && data && <DeckArtworkPreview
    path={path} data={data} preview={preview} previewFace={previewFace} previewFrame={previewFrame}
    frameCandidate={frameCandidate} previewCandidate={previewCandidate} candidates={candidates}
    oracle={oracle} face={face} busy={busy} previewLoaded={previewLoaded} setPreviewLoaded={setPreviewLoaded}
    setError={setError} codexProvider={codexProvider} fullPreview={fullPreview} overartBlank={overartBlank}
    overartBleed={overartBleed} overartSourcePreview={overartSourcePreview} overartSource={overartSource}
    setOverartSource={setOverartSource} overartDirection={overartDirection} setOverartDirection={setOverartDirection}
    hasStudioBefore={hasStudioBefore} compareToOriginal={compareToOriginal} setComparisonChoice={setComparisonChoice}
    guidedBefore={guidedBefore} comparison={comparison} comparisonTarget={comparisonTarget}
    hasExplicitBase={base.hasExplicitBase} baseImage={base.image} baseLabel={base.label}
    setPreviewRules={setPreviewRules} edit={edit} originalCrop={originalCrop} setPlacement={setPlacement}
    placementChanged={placementChanged} savePlacement={savePlacement} editTitle={editTitle}
    setFeedbackTitle={setFeedbackTitle} validOverframeRow={validOverframeRow} overframeRowPercent={overframeRowPercent}
    overframeRow={overframeRow} setOverframeRow={setOverframeRow} editOverframe={editOverframe}
    setEditOverframe={setEditOverframe} feedback={feedback} setFeedback={setFeedback}
    canEditCompleteCard={canEditCompleteCard} cardDirection={cardDirection} reference={reference}
    themeWithinLimit={themeWithinLimit} editArtwork={editArtwork}
    onEditRecipe={() => {
      if (!templateLab.current) return;
      templateLab.current.scrollIntoView({ block: "start" });
      templateLab.current.focus({ preventScroll: true });
    }}
    reviewOverartComposite={reviewOverartComposite} run={run} expectedManaSymbols={expectedManaSymbols}
    expectedRulesSymbols={expectedRulesSymbols} manaSymbols={manaSymbols} setManaSymbols={setManaSymbols}
    rulesSymbols={rulesSymbols} setRulesSymbols={setRulesSymbols} glyphsConfirmed={glyphsConfirmed}
    setGlyphsConfirmed={setGlyphsConfirmed} textWarningAccepted={textWarningAccepted}
    setTextWarningAccepted={setTextWarningAccepted} legibilityConfirmed={legibilityConfirmed}
    setLegibilityConfirmed={setLegibilityConfirmed} showingSample={showingSample}
    hasSampleEdit={Boolean(sampleEdit)} isEditedCandidate={isEditedCandidate}
    presentationReviewed={presentationReviewed} approveSample={approveSample}
    replaceInBatch={replaceInBatch} replaceSelected={replaceSelected} useEditedIllustration={useEditedIllustration}
  />;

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
      <PersonalDeckTools deckId={deckId} disabled={busy} art={{
        cards: data.cards, focused: designOracle ?? focusedOracle ?? oracle,
        importImage: importIllustration,
      }} />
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
        onImport={importIllustration} />}
      {studioPage === "cards" && <ArtworkRailWorkbench typographyVersion={typographyVersion} onTypographySaved={() => setTypographyVersion((v) => v + 1)} key={data.deck_revision} path={path} workspace={data} focusedOracle={focusedOracle}
          ingredients={library.data.ingredients} saveIngredient={library.saveIngredient}
          onUnsaved={setUnapplied} deckRunDraft={deckRunDraft}
          onDeckRunDraftOpened={() => setDeckRunDraft(undefined)}
          refresh={async () => updateWorkspace(await request<ArtworkWorkspace>(path, { cache: "no-store" }))}
          onRecipe={(brief, name, id) => { setDesignOracle(id); setRunRecipe({ brief, name }); }}
          queue={library.run} onStop={() => void library.stop()}
          onGenerateAll={async (brief, name, sources, faces, missingOnly) => {
            setRunRecipe({ brief, name });
            await library.queueMissing(brief, sources, faces, missingOnly);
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
        draftIds={new Set(data.candidates.filter(row => row.status === "ready" && !row.approved && !row.is_selected).map(row => row.id))}
        onReviewCards={() => void run(async () => {
          updateWorkspace(await request<ArtworkWorkspace>(path, { cache: "no-store" }));
          setStudioPage("cards");
        }, false)}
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
          onChoose={base.choosePrinting} onUpload={(file) => void run(() => base.chooseUpload(file), false)}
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
      <ArtworkCandidatesSection
        path={path} preview={preview} previewNode={previewCard}
        showInlinePreview={!showSelectedAbove && !showingSample && !showingBatchPreview}
        candidates={candidates} previewCandidate={previewCandidate} proofCandidate={proofCandidate}
        setProofCandidate={setProofCandidate} busy={busy} edit={edit} previewLoaded={previewLoaded}
        presentationReviewed={presentationReviewed} generationAvailable={generationAvailable}
        codexProvider={codexProvider} reviewableBatchFaces={reviewableBatchFaces}
        glyphsConfirmed={glyphsConfirmed} legibilityConfirmed={legibilityConfirmed}
        manaSymbols={manaSymbols} rulesSymbols={rulesSymbols} textWarningAccepted={textWarningAccepted}
        generate={generate} show={show} run={run} write={write}
        selectArtworkForFace={selectArtworkForFace} setPreview={setPreview}
      />

      <ArtworkStudioControls
        path={path} data={data} card={card} oracle={oracle} face={face} faceKey={faceKey} selected={selected}
        busy={busy} displayName={displayName} setNameDrafts={setNameDrafts} flavorDrafts={flavorDrafts}
        setFlavorDrafts={setFlavorDrafts} setPrompt={setPrompt} prompt={prompt} preparePrompt={preparePrompt}
        input={input} kind={kind} setKind={setKind} setPreview={setPreview} overartImport={overartImport}
        overartSource={overartSource} setOverartSource={setOverartSource} yugiohArtwork={yugiohArtwork}
        setYugiohArtwork={setYugiohArtwork} yugiohArtworkId={yugiohArtworkId} recipe={recipe} setRecipe={setRecipe}
        recipeBrief={recipeBrief} cardDirection={cardDirection} generationDirection={generationDirection}
        reference={reference} subject={subject} setSubject={setSubject} setTheme={setTheme}
        useStudioRecipe={useStudioRecipe} useIngredient={useIngredient} library={library} templateLab={templateLab}
        setTypographyVersion={setTypographyVersion} canImportCompleteCard={canImportCompleteCard}
        formatCanGenerate={formatCanGenerate} generationAvailable={generationAvailable}
        printingReferenceAvailable={printingReferenceAvailable} codexProvider={codexProvider}
        manualArtReview={manualArtReview} canLayer={canLayer} layered={layered} setLayered={setLayered}
        layeredGeneration={layeredGeneration} layerSteps={layerSteps} generating={generating} generate={generate}
        baseUseReference={base.useReference} setBaseUseReference={base.setUseReference}
        baseGenerationInput={base.generationInput} baseReadReference={base.readReference}
        previewCandidateApproved={Boolean(previewCandidate?.approved)} previewCandidateId={previewCandidate?.id}
        counts={counts} fileInput={fileInput} file={file} setFile={setFile} fitImportToTrim={fitImportToTrim}
        setFitImportToTrim={setFitImportToTrim} importFile={importFile} hasSelectedArt={hasSelectedArt}
        show={show} run={run} write={write}
      />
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

      {!focusedOracle && (batchWorkspace?.can_plan || batchWorkspace?.plan_problem || batch) && <ArtworkBatchSection
        data={data} batchWorkspace={batchWorkspace} batch={batch} estimate={estimate}
        reviewableBatchFaces={reviewableBatchFaces} preview={preview} previewNode={previewCard}
        showingSample={showingSample} showingBatchPreview={showingBatchPreview} sampleEdit={sampleEdit}
        setSampleEdit={setSampleEdit} sampleExceedsAllowance={sampleExceedsAllowance}
        bulkExceedsAllowance={bulkExceedsAllowance} batchIsCurrent={batchIsCurrent} themeUnsaved={themeUnsaved}
        batchFinished={batchFinished} batchName={batchName} setBatchName={setBatchName} busy={busy}
        previewLoaded={previewLoaded} generationAvailable={generationAvailable} codexProvider={codexProvider}
        referenceImage={referenceImage} cannotRegenerateSample={cannotRegenerateSample}
        presentationReviewed={presentationReviewed} batchAction={batchAction}
        openCommanderPreview={openCommanderPreview} approveSample={approveSample}
        reviewReadyArtwork={reviewReadyArtwork} updateSampleTitle={updateSampleTitle}
        regenerateCommanderSample={regenerateCommanderSample}
      />}

      <ArtworkRevisionsSection
        deckName={deckName} data={data} selected={selected} approved={approved} checked={checked}
        setChecked={setChecked} revisionName={revisionName} setRevisionName={setRevisionName}
        sharingArtwork={sharingArtwork} busy={busy} focusedOracle={focusedOracle} oracle={oracle}
        face={face} label={label} changeSelectedRevision={changeSelectedRevision}
        selectArtworkForFace={selectArtworkForFace} run={run} write={write}
      />
      {busy && <p role="status">Updating artwork…</p>}
      </>}
    </>}
  </section>;
}

import { useEffect, useRef, useState, type CSSProperties } from "react";
import { ArtworkBaseControls, artworkInputPrinting } from "./ArtworkBaseSource";
import { ArtworkBatchReview } from "./ArtworkBatchReview";
import type { RunFace } from "./ArtworkRecipeShelf";
import { SaveCreatorTemplate, takeTemplate, type CreatorRecipe, type Sample } from "./CreatorTemplates";
import { errorMessage, request, type DeckBoard } from "./api";
import { findArtworkPreset } from "./artworkCuratedRecipes";
import { artworkSubmissionId, submitArtworkGeneration, transientArtworkError, type ArtworkGenerationStatus } from "./artworkGeneration";
import { artworkUsesIntegratedLettering, combineArtworkBrief, emptyArtworkRecipe, readArtworkRecipe, type ArtworkRecipe } from "./artworkTemplates";
import { selectedImage, type ArtworkWorkspace } from "./deckArtworkWorkspace";
import { ApprovalDialog } from "./artworkRail/ApprovalDialog";
import { ArtworkCardTile } from "./artworkRail/ArtworkCardTile";
import { DeckCardToolbar } from "./artworkRail/DeckCardToolbar";
import { usePortrait } from "./artworkRail/PortraitMedia";
import { RenderList } from "./artworkRail/RenderList";
import { SelectedCardTools } from "./artworkRail/SelectedCardTools";
import {
  boardOrder, copyArtwork, coveredArtwork, currentArtwork, currentArtworkPath, deckCardTypes, destination, faceTag,
  isPending, loadWork, orderFaces, slot, tileTitle, updateJob,
  type AppliedPreview, type ArtworkRailWorkbenchProps, type BulkArtworkResult, type BulkPreview,
  type CardOrder, type CardWork, type Correction, type GenerationPlan, type Job, type LocalWork,
  type ReuseState, type WorkFace,
} from "./artworkRail/model";
import { useArtworkRailPolling } from "./artworkRail/useArtworkRailPolling";
import "./artwork-rail-workbench.css";

export function ArtworkRailWorkbench({
  path, workspace, focusedOracle, ingredients, saveIngredient, refresh, onUnsaved, onRecipe, onAdvanced, onGenerateAll,
  queue, onStop, typographyVersion, onTypographySaved, deckRunUnavailable, deckRunProblem, deckRunDraft, onDeckRunDraftOpened,
}: ArtworkRailWorkbenchProps) {
  const originals: WorkFace[] = workspace.cards.flatMap(card => {
    const boards = boardOrder.filter(board => card.boards?.includes(board) || board === "commander" && card.commander);
    return card.faces.map((name, index) => {
      const words = card.type_lines?.[index]?.split("—")[0].split(/\s+/) ?? [];
      const types = boards.includes("tokens") ? ["Token"] : deckCardTypes.filter(type => words.includes(type));
      return { base: card.oracle + "/" + index, key: card.oracle + "/" + index, oracle: card.oracle, index, name, card, boards, types };
    });
  });
  const storageKey = "null-priority:artwork-workbench:" + path + ":" + workspace.deck_revision;
  const initial = focusedOracle ? focusedOracle + "/0" : "";
  const [work, setWork] = useState<LocalWork>(() => loadWork(storageKey, initial) ?? { selected: initial, height: 185, cards: {} });
  const cache = useRef(work);
  const [search, setSearch] = useState("");
  const [boardFilter, setBoardFilter] = useState<DeckBoard | "">("");
  const [typeFilter, setTypeFilter] = useState("");
  const [cardOrder, setCardOrder] = useState<CardOrder>("default");
  const [saving, setSaving] = useState("");
  const [appliedPreview, setAppliedPreview] = useState<AppliedPreview>();
  const [bulkPreview, setBulkPreview] = useState<BulkPreview>();
  const [bulkAction, setBulkAction] = useState<"generate" | "apply">();
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [pickedOnly, setPickedOnly] = useState(false);
  const [missingOnly, setMissingOnly] = useState(false);
  const [approval, setApproval] = useState<{
    source: string | null; items: { candidate: string; attempt: number; reviewed_image_sha256: string }[];
    names: string[]; warnings: number;
  }>();
  const [manualDrafts, setManualDrafts] = useState(new Set<string>());
  const [plan, setPlan] = useState<GenerationPlan>();
  const [reused, setReused] = useState<{ brief: string; ids: Set<string> }>();
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);
  const [bulkNotice, setBulkNotice] = useState("");
  const currentTypography = useRef(typographyVersion);
  useEffect(() => {
    if (currentTypography.current === typographyVersion) return;
    currentTypography.current = typographyVersion;
    setManualDrafts(new Set());
    setBulkAction(action => action === "generate" ? undefined : action);
    setReused(undefined);
    setPlan(undefined);
    setBulkNotice("");
  }, [typographyVersion]);
  const [correction, setCorrection] = useState<Correction>();
  const [correctionRecipeKey, setCorrectionRecipeKey] = useState<{ brief: string; digest: string }>();
  const [discarding, setDiscarding] = useState<string>();
  const [reviewKey, setReviewKey] = useState("");
  const [reviewOneCopy, setReviewOneCopy] = useState(false);
  const [reviewCopyNumber, setReviewCopyNumber] = useState("1");
  const [printingKey, setPrintingKey] = useState("");
  const printingOpener = useRef<HTMLButtonElement>(null);
  const [candidateRows, setCandidateRows] = useState(workspace.candidates);
  const discardingAll = saving === "discard-all";
  const [problem, setProblem] = useState("");
  const rail = useRef<HTMLDivElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const revisions = workspace.revisions.find(row => row.id === workspace.selected_revision);
  // A copy is a real destination even when its thumbnail has never entered the viewport.
  const individualized = new Set([
    ...candidateRows.filter(row => row.copy_number && !row.approved && (row.status === "ready" || row.status === "pending")),
    ...(revisions?.copy_faces ?? []),
  ].map(row => row.oracle));
  const faces: WorkFace[] = originals.flatMap(face => {
    const count = face.card.copy_count ?? 1;
    const saved = work.cards[face.base];
    if (count < 2 || !(saved?.split || saved?.selectedCopy || individualized.has(face.oracle))) return [face];
    return [face, ...Array.from({ length: count }, (_, i) => ({
      ...face, key: slot(face.base, i + 1), number: i + 1,
    }))];
  });
  const facesByKey = new Map(faces.map(face => [face.key, face]));
  function inputPrinting(key: string) {
    const face = facesByKey.get(key);
    return work.cards[key]?.basePrinting ?? (face && work.cards[face.base]?.basePrinting);
  }
  const focused = faces.find(face => face.key === work.selected) ?? [...faces].sort((a, b) => orderFaces(a, b, "default"))[0];
  const savedDrafts = new Map<string, Job>();
  const latestCompleteFaces = new Set<string>();
  const copyDrafts = new Map<string, Job[]>();
  const pendingByFace = new Map<string, Job>();
  const rendersById = new Map<string, { face: WorkFace; job: Job }>();
  for (const candidate of candidateRows) {
    const faceKey = candidate.oracle + "/" + candidate.face;
    const key = slot(faceKey, candidate.copy_number ?? 0);
    const face = facesByKey.get(key);
    if (candidate.status === "pending" && face) {
      const local = work.cards[key]?.job;
      const matching = local?.id === candidate.id ? local : undefined;
      const job = updateJob(matching ?? { id: candidate.id, started: 0, status: "pending" }, candidate);
      if (!pendingByFace.has(key)) pendingByFace.set(key, job);
      rendersById.set(job.id, { face, job });
    }
    if (candidate.kind === "full_card" && candidate.status === "ready" && !candidate.overart_blank
      && !candidate.overart_source) {
      if (candidate.copy_number) {
        const choices = copyDrafts.get(key) ?? [];
        choices.push({ id: candidate.id, status: "ready", started: 0, warning: candidate.text_check_warning,
          applied: Boolean(candidate.approved || candidate.is_selected) });
        copyDrafts.set(key, choices);
      }
      if (latestCompleteFaces.has(key)) continue;
      latestCompleteFaces.add(key);
      if (!candidate.approved && !candidate.is_selected && bulkPreview?.candidates.get(key) !== candidate.id) {
        savedDrafts.set(key, { id: candidate.id, status: "ready", started: 0, warning: candidate.text_check_warning });
      }
    }
  }
  const sourceJob = focused ? cardJob(focused.key) : undefined;
  const [reuse, setReuse] = useState<ReuseState>();
  const [saveTemplate, setSaveTemplate] = useState(false);
  const [templateNotice, setTemplateNotice] = useState("");
  function useCreatorTemplate(template: CreatorRecipe) {
    if (!focused) return;
    setReuse({ key: focused.key, brief: template.brief, from: template.name });
    setReused(undefined); setPlan(undefined); setBulkNotice("");
    setToolsOpen(true);
    setTemplateNotice("Loaded " + template.name + ". Try it on a card before applying.");
  }
  useEffect(() => {
    if (!focused) return;
    const controller = new AbortController();
    takeTemplate(path, controller.signal).then(template => {
      if (!controller.signal.aborted && template) useCreatorTemplate(template);
    }).catch(err => {
      if (!controller.signal.aborted && !(err instanceof DOMException)) setProblem(err.message);
    });
    return () => controller.abort();
  }, [path, Boolean(focused)]);
  const [edited, setEdited] = useState<Set<string>>(new Set());
  const sourceFace = currentArtwork(revisions, focused);
  const copy = focused && copyArtwork(revisions, focused).find(row => row.copy_number === focused.number);
  const sourceKey = copy ? copy.oracle + "/" + copy.face + "/" + copy.copy_number
    : sourceJob?.status === "ready" && !sourceJob.applied ? sourceJob.id
    : sourceFace ? sourceFace.oracle + "/" + sourceFace.face : "";
  const index = workspace.printing_recipes;
  const appliedKey = sourceFace && sourceFace.oracle + "/" + sourceFace.face;
  // A locally retained generation ID can outlive the draft that produced this printing.
  const saved = index?.briefs[index.keys[sourceKey]] ?? (!copy && appliedKey ? index?.briefs[index.keys[appliedKey]] : undefined);
  const printed = copy ?? sourceFace;
  const fallbackPath = workspace.generation_available && !saved && revisions && printed
    ? path + selectedImage(revisions.id, printed.oracle, printed.face, copy?.copy_number) : undefined;
  const metadata = usePortrait(fallbackPath && fallbackPath + (copy ? "&" : "?") + "include_recipe=true", undefined, undefined, undefined, 488);
  const original = saved || metadata?.portrait?.recipe_brief;
  const local = focused ? work.cards[focused.key] ?? work.cards[focused.base] : undefined;
  const carried = reuse?.key === focused?.key ? reuse : undefined;
  const exact = carried?.brief ?? (focused && !edited.has(focused.key) ? original : undefined);
  const settings = exact ? { ...local, recipe: readArtworkRecipe(exact), preset: carried?.preset } : local;
  const selectedRecipe = settings?.recipe ?? emptyArtworkRecipe;
  const selectedBrief = exact ?? (settings?.recipe ? combineArtworkBrief(workspace.theme, settings.recipe) : "");
  const latestBrief = useRef(selectedBrief);
  latestBrief.current = selectedBrief;
  if (reused?.brief === selectedBrief) {
    for (const row of candidateRows) {
      const key = slot(row.oracle + "/" + row.face, row.copy_number ?? 0);
      if (reused.ids.has(row.id) && row.status === "ready" && !row.approved && !row.is_selected
        && bulkPreview?.candidates.get(key) !== row.id) {
        savedDrafts.set(key, { id: row.id, status: "ready", started: 0, warning: row.text_check_warning });
      }
    }
  }
  function cardJob(key: string) {
    const localCardJob = work.cards[key]?.job;
    const choices = copyDrafts.get(key);
    const preference = work.cards[key]?.preferredDraft;
    const preferred = preference && preference.latest === choices?.[0]?.id
      ? choices.find(option => option.id === preference.id) : undefined;
    const draft = preferred ?? savedDrafts.get(key);
    if (pendingByFace.has(key)) return pendingByFace.get(key);
    if (isPending(localCardJob)) return localCardJob;
    if (preferred) return preferred;
    if (localCardJob?.status === "ready" && !localCardJob.applied) {
      // A discarded or replaced local ID must never hide a server draft after a reload.
      const row = candidateRows.find(candidate => candidate.id === localCardJob.id);
      if (!row || row.status !== "ready" || row.approved || row.is_selected) return draft;
      if (latestCompleteFaces.has(key)) return draft?.id === localCardJob.id ? localCardJob : draft;
    }
    return draft ?? localCardJob;
  }

  for (const [key, item] of Object.entries(work.cards)) {
    const face = facesByKey.get(key);
    if (face && item.job && isPending(item.job) && !rendersById.has(item.job.id))
      rendersById.set(item.job.id, { face, job: item.job });
  }
  for (const face of faces) {
    const localCardJob = cardJob(face.key);
    if (localCardJob && !rendersById.has(localCardJob.id)) rendersById.set(localCardJob.id, { face, job: localCardJob });
  }
  const jobs = [...rendersById.values()];
  const focusedJob = focused ? cardJob(focused.key) : undefined;
  const activeJobs = jobs.filter(({ job }) => isPending(job)).length;
  const limit = workspace.parallel_artwork_limit === undefined ? 5 : workspace.parallel_artwork_limit;
  function railPriority(face: WorkFace): number {
    const job = cardJob(face.key);
    if (isPending(job)) return 3;
    if (job?.status === "ready" && !job.applied) return 2;
    return currentArtworkPath(path, revisions, face) ? 1 : 0;
  }
  const sharedTiles = new Map<string, WorkFace>();
  for (const face of faces) {
    if (!face.card.shared_print) continue;
    const chosen = sharedTiles.get(slot(face.oracle, face.number));
    if (!chosen || railPriority(face) > railPriority(chosen)) sharedTiles.set(slot(face.oracle, face.number), face);
  }
  const railFaces = faces.filter(face => {
    if (face.card.shared_print && sharedTiles.get(slot(face.oracle, face.number)) !== face) return false;
    if (face.number || !facesByKey.has(slot(face.base, 1))) return true;
    const job = cardJob(face.base);
    return isPending(job) || (job?.status === "ready" && !job.applied);
  });
  const reviewFace = facesByKey.get(reviewKey);
  const printingFace = facesByKey.get(printingKey);
  const reviewJob = reviewFace ? work.cards[reviewFace.key]?.job : undefined;
  const previewRecord = usePortrait(reviewJob ? path + "/candidates/" + reviewJob.id + "/image" : undefined);
  const preview = previewRecord?.portrait;
  const reviewRow = candidateRows.find(row => row.id === reviewJob?.id);
  const check = reviewRow?.typography_check;
  const requiresManualReview = Boolean(preview?.card.manual_text_review || reviewJob?.warning ||
    candidateRows.find(row => row.id === reviewJob?.id)?.text_check_warning);
  const copyNumber = reviewOneCopy ? Number(reviewCopyNumber) : undefined;
  const copyNumberValid = copyNumber === undefined || (Number.isInteger(copyNumber) && copyNumber >= 1
    && copyNumber <= (reviewFace?.card.copy_count ?? 1));
  const reviewedCopy = copyArtwork(revisions, reviewFace).find(row => row.copy_number === copyNumber);
  const currentSource = revisions && reviewedCopy
    ? path + selectedImage(revisions.id, reviewedCopy.oracle, reviewedCopy.face, reviewedCopy.copy_number)
    : currentArtworkPath(path, revisions, reviewFace);
  const currentPreview = usePortrait(currentSource);
  const correctionPreview = usePortrait(correction ? correction.url + "?include_recipe=true" : undefined);
  const sourceRecipeKey = correctionPreview?.portrait?.recipe_sha256;
  const recipeChanged = Boolean(sourceRecipeKey && selectedBrief && correctionRecipeKey?.brief === selectedBrief
    && correctionRecipeKey.digest !== sourceRecipeKey);
  const canEditArtwork = Boolean(workspace.editing_available || workspace.full_card_editing_available || workspace.manual_card_generation_available);
  const canChooseInput = Boolean(workspace.full_card_printing_reference_available ||
    workspace.manual_card_generation_available && workspace.overart_editing_available);
  const readyToRender = workspace.generation_available && !!(workspace.full_card_generation_available || workspace.manual_card_generation_available);

  function update(apply: (old: LocalWork) => LocalWork) {
    const current = loadWork(storageKey, "");
    const next = apply(current ? { ...current, selected: cache.current.selected } : cache.current);
    cache.current = next;
    setWork(next);
    try { localStorage.setItem(storageKey, JSON.stringify(next)); } catch { /* Continue in memory. */ }
  }

  function updateFace(key: string, apply: (prior: CardWork) => CardWork) {
    update(old => ({ ...old, cards: { ...old.cards, [key]: apply(old.cards[key] ?? {}) } }));
  }

  const correctionShowing = correction !== undefined;
  useEffect(() => {
    if (!correctionShowing || !selectedBrief || !globalThis.crypto?.subtle) return;
    let active = true;
    void crypto.subtle.digest("SHA-256", new TextEncoder().encode(selectedBrief)).then(bytes => {
      if (active) setCorrectionRecipeKey({
        brief: selectedBrief, digest: Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, "0")).join(""),
      });
    }).catch(() => {});
    return () => { active = false; };
  }, [correctionShowing, selectedBrief]);

  useEffect(() => setCandidateRows(workspace.candidates), [workspace.candidates]);

  useEffect(() => {
    onUnsaved(jobs.filter(({ job }) => !job.applied && (job.status === "ready" || isPending(job))).length);
  }, [work, candidateRows]);

  useEffect(() => {
    onRecipe(selectedBrief, findArtworkPreset(settings?.preset)?.name ?? settings?.preset ?? "Studio recipe", focused?.oracle);
  }, [selectedBrief, settings?.preset, focused?.oracle]);

  useEffect(() => {
    if (!deckRunDraft) return;
    const key = destination(deckRunDraft);
    onDeckRunDraftOpened();
    if (isPending(cache.current.cards[key]?.job)) return;
    review(key, { id: deckRunDraft.candidate, status: "ready", started: Date.now() });
  }, [deckRunDraft]);

  useEffect(() => {
    if (reviewKey && !dialog.current?.open) dialog.current?.showModal();
  }, [reviewKey]);

  useEffect(() => {
    rail.current?.scrollTo(0, 0);
  }, [search, boardFilter, typeFilter, cardOrder]);

  useArtworkRailPolling({
    path, deckRevision: workspace.deck_revision, activeJobs, discardingAll,
    queueActive: Boolean(queue?.active), cache, setCandidateRows, update,
  });

  function choose(key: string) {
    if (focused?.key === key) return;
    const blank = !currentArtworkPath(path, revisions, facesByKey.get(key)) && !cardJob(key);
    setReuse(blank && selectedBrief && !edited.has(key)
      ? { key, brief: selectedBrief, preset: settings?.preset, from: carried?.from ?? focused?.name ?? "selected card" } : undefined);
    update(old => ({ ...old, selected: key }));
  }

  function editRecipe(key: string, recipe: ArtworkRecipe, preset?: string) {
    setReuse(undefined);
    setEdited(old => new Set(old).add(key));
    setReused(undefined); setPlan(undefined); setBulkNotice("");
    updateFace(key, card => ({ ...card, recipe, preset }));
  }

  function openPrinting(face: WorkFace, opener: HTMLButtonElement) {
    choose(face.key);
    printingOpener.current = opener;
    setPrintingKey(face.key);
  }

  function generate(target: WorkFace) {
    const flip = target.card.layout_names?.[target.index] === "Flip card";
    const number = target.number;
    const printKey = slot(flip ? target.oracle + "/0" : target.base, number);
    const prior = cache.current.cards[target.key] ?? cache.current.cards[printKey];
    const recipe = settings?.recipe;
    if (!recipe || isPending(prior?.job) || pendingByFace.has(target.key) || pendingByFace.has(printKey)
      || (limit !== null && activeJobs >= limit)) return false;
    const manual = !!target.card.layout_names?.[target.index] || artworkUsesIntegratedLettering(recipe);
    if (!workspace.full_card_generation_available && !manual) {
      setProblem("Choose a template with manual text review or enable complete-card verification.");
      return false;
    }
    setProblem("");
    const identifier = artworkSubmissionId();
    setReused(undefined);
    const sourcePrinting = artworkInputPrinting(inputPrinting(target.key));
    const source = canChooseInput
      ? sourcePrinting ? { source_printing: sourcePrinting } : { use_original_printing: true }
      : {};
    updateFace(printKey, old => ({ ...old, recipe, preset: settings?.preset,
      job: { id: identifier, started: Date.now(), status: "submitting" } }));
    void submitArtworkGeneration(path, identifier, {
      deck_revision: workspace.deck_revision, oracle: target.oracle, face: target.index,
      kind: "full_card", art_direction: selectedBrief, copy_number: number,
      ...source,
    }).then(result => {
      updateFace(printKey, old => old.job?.id !== identifier || !isPending(old.job) ? old : { ...old,
        job: old.job.phase === "rendering" && result.status === "pending" ? old.job : updateJob(old.job, result) });
      if (result.status === "ready") void refresh().catch(() => setProblem("Refresh the artwork list to review the saved draft."));
    }).catch(error => {
      if (transientArtworkError(error)) return; // The exact submission is still being polled.
      updateFace(printKey, old => old.job?.id !== identifier ? old : { ...old,
        job: { ...old.job, status: "failed", failure: errorMessage(error, "The render could not start.") } });
    });
    return true;
  }

  function openCorrection(target: WorkFace, draft: string | undefined, job: Job | undefined) {
    setProblem("");
    if (correction?.tile === target.key) {
      setCorrection(undefined);
      return;
    }
    if (draft && job) {
      setCorrection({ tile: target.key, oracle: target.oracle, face: target.index, url: draft, candidate: job.id, text: "" });
      return;
    }
    const selected = currentArtwork(revisions, target);
    if (selected && revisions) {
      setCorrection({ tile: target.key, oracle: selected.oracle, face: selected.face,
        url: path + selectedImage(revisions.id, selected.oracle, selected.face), revision: revisions.id, text: "" });
    }
  }

  async function submitCorrection() {
    if (!correction || !correctionPreview?.portrait || saving) return;
    if (!correction.text.trim()) {
      const target = facesByKey.get(correction.tile);
      if (recipeChanged && readyToRender && target && generate(target)) setCorrection(undefined);
      return;
    }
    const originalCorrection = correction;
    const key = originalCorrection.oracle + "/" + originalCorrection.face;
    const prior = cache.current.cards[key];
    const fallback = prior?.recipe ? combineArtworkBrief(workspace.theme, prior.recipe) : workspace.theme;
    setSaving(originalCorrection.tile);
    setProblem("");
    try {
      const result = await request<ArtworkGenerationStatus & { candidate: string }>(path + "/candidates/feedback", {
        method: "POST", body: JSON.stringify({
          deck_revision: workspace.deck_revision, oracle: originalCorrection.oracle, face: originalCorrection.face,
          candidate: originalCorrection.candidate ?? null, revision: originalCorrection.revision ?? null,
          image_sha256: correctionPreview.portrait.image_sha256, feedback: originalCorrection.text.trim(), correction_recipe: fallback,
        }),
      });
      updateFace(key, old => ({ ...old, job: updateJob({
        id: result.candidate, status: "pending", started: Date.now(), editSource: originalCorrection.url,
      }, result) }));
      setCorrection(current => current === originalCorrection ? undefined : current);
    } catch (error) {
      setProblem(errorMessage(error, "The correction could not be started."));
    } finally { setSaving(""); }
  }

  async function discardDraft(target: WorkFace, candidate: string) {
    if (saving) return;
    setSaving(target.key);
    setProblem("");
    try {
      await request(path + "/candidates/" + candidate + "?draft_only=true", { method: "DELETE" });
      setCandidateRows(rows => rows.filter(row => row.id !== candidate));
      updateFace(target.key, old => old.job?.id === candidate ? { ...old, job: undefined } : old);
      setCorrection(current => current?.candidate === candidate ? undefined : current);
      setDiscarding(undefined);
      await refresh();
    } catch (error) {
      setProblem(errorMessage(error, "The draft could not be discarded."));
    } finally {
      setSaving("");
    }
  }

  async function discardAllDrafts() {
    if (saving || !discardIds.length || !window.confirm("Discard " + discardIds.length +
      " unapplied drafts for " + (subset ? "the selected cards" : "the current list") +
      "? Applied artwork and active renders are kept.")) return;
    setSaving("discard-all");
    setProblem("");
    setBulkNotice("");
    try {
      const result = await request<{ discarded: string[] }>(path + "/candidates/discard-drafts", {
        method: "POST", body: JSON.stringify({ deck_revision: workspace.deck_revision, candidates: discardIds }),
      });
      const discarded = new Set(result.discarded);
      setCandidateRows(rows => rows.filter(row => !discarded.has(row.id)));
      update(old => ({
        ...old, cards: Object.fromEntries(Object.entries(old.cards).map(([key, card]) => [
          key, card.job && discarded.has(card.job.id) ? { ...card, job: undefined } : card,
        ])),
      }));
      setCorrection(current => current?.candidate && discarded.has(current.candidate) ? undefined : current);
      setDiscarding(current => current && discarded.has(current) ? undefined : current);
      setBulkNotice(discarded.size ? `Discarded ${discarded.size} ${discarded.size === 1 ? "draft" : "drafts"}.` : "No completed card drafts to discard.");
      await refresh().catch(() => {});
    } catch (error) {
      setProblem(errorMessage(error, "The drafts could not be discarded."));
    } finally {
      setSaving("");
    }
  }

  async function planGeneration(onlyMissing: boolean) {
    if (generationBlocked || !scope.length) return;
    setProblem("");
    setBulkNotice("");
    setSaving("plan");
    const available = onlyMissing ? missing : scope.filter(face => !isPending(cardJob(face.key)));
    const input = available.flatMap(face => {
      const source = canChooseInput && artworkInputPrinting(inputPrinting(face.key));
      return source ? [{ oracle: face.oracle, face: face.card.shared_print ? 0 : face.index, copy_number: face.number, source_printing: source }] : [];
    });
    try {
      if (!available.length) { setBulkNotice("All cards in this selection are already rendering."); return; }
      const requestFaces = available.map(f => ({ oracle: f.oracle, face: f.card.shared_print ? 0 : f.index, copy_number: f.number }));
      const result = await request<{ faces: RunFace[] }>(path + "/recipes/queue", {
        method: "POST", body: JSON.stringify({ deck_revision: workspace.deck_revision, selected_recipe: selectedBrief,
          scope: "all", faces: requestFaces, source_printings: input, preview_only: true,
          ...(onlyMissing ? { missing_only: true } : {}) }),
      });
      if (typographyVersion !== currentTypography.current || selectedBrief !== latestBrief.current) return;
      const reusable = result.faces.flatMap(row => row.state === "ready" && row.candidate ? [row.candidate] : []);
      setReused({ brief: selectedBrief, ids: new Set(reusable) });
      const waiting = requestFaces.filter(f => result.faces.some(row => row.state === "waiting" && destination(row) === destination(f)));
      if (!waiting.length) {
        if (onlyMissing) {
          setBulkNotice("Nothing missing. Refreshing saved artwork and drafts.");
          await refresh();
          return;
        }
        setBulkNotice("Nothing to generate. " + reusable.length + " matching drafts available. Other cards already use this recipe or are rendering.");
        return;
      }
      const names = waiting.map(f => tileTitle(facesByKey.get(destination(f))!));
      setPlan({ missingOnly: onlyMissing, brief: selectedBrief, name: templateName, waiting, names, skipped: scope.length - waiting.length,
        sources: input.filter(p => waiting.some(f => destination(f) === destination(p))) });
      setBulkAction("generate");
    } catch (e) { setProblem(errorMessage(e, "Couldn’t check which cards need rendering.")); }
    finally { setSaving(""); }
  }

  function review(key: string, job = cardJob(key)) {
    choose(key);
    if (job?.status !== "ready" || job.applied) return;
    updateFace(key, old => ({ ...old, job }));
    const number = facesByKey.get(key)?.number;
    setReviewOneCopy(Boolean(number));
    setReviewCopyNumber(String(number ?? 1));
    setProblem("");
    setReviewKey(key);
  }

  async function apply() {
    if (!reviewFace || !reviewJob || !preview || saving || !copyNumberValid) return;
    setSaving(reviewFace.key); setProblem("");
    try {
      const current = await request<ArtworkWorkspace>(path, { cache: "no-store" });
      if (current.deck_revision !== workspace.deck_revision) throw new Error("The deck changed. Reopen it before applying artwork.");
      if (current.selected_revision !== workspace.selected_revision) {
        await refresh();
        throw new Error("The deck artwork changed. Review the updated comparison before applying.");
      }
      const confirmed = current.candidates.find(candidate => candidate.id === reviewJob.id
        && destination(candidate) === reviewFace.key && candidate.status === "ready");
      if (!confirmed || !preview.image_sha256 || preview.card.name !== reviewFace.name || preview.card.index !== reviewFace.index) {
        throw new Error("The draft changed. Reopen it before applying artwork.");
      }
      if ((confirmed.image_sha256 && confirmed.image_sha256 !== preview.image_sha256)
          || confirmed.attempt !== reviewRow?.attempt || confirmed.typography_outdated !== reviewRow?.typography_outdated
          || confirmed.text_check_warning !== reviewRow?.text_check_warning
          || JSON.stringify(confirmed.typography_check) !== JSON.stringify(check)) {
        await refresh();
        throw new Error("The draft or its warnings changed. Reopen it to review the current image.");
      }
      const printedFaces = preview.card.shared_print ? [preview.card, ...(preview.card.related_faces ?? [])].sort((a, b) => a.index - b.index) : [preview.card];
      const shared = preview.card.shared_rules ?? [];
      const actualRules = [...printedFaces.map(part => part.oracle_text.split("\n").filter(line => !shared.includes(line)).join("\n")), ...shared].join("\n");
      const mana = printedFaces.map(part => part.mana_cost).join("");
      await request(path + "/candidates/" + reviewJob.id + "/review", {
        method: "PUT", body: JSON.stringify({ deck_revision: current.deck_revision, approved: true,
          image_sha256: preview.image_sha256, display_name: preview.card.display_name ?? null, legibility_confirmed: true,
          glyphs_confirmed: true, mana_symbols: mana, rules_symbols: actualRules.match(/\{[^{}]+\}/g)?.join("") ?? "",
          accept_text_check_warning: Boolean(confirmed.text_check_warning) }),
      });
      const { revision } = await request<{ revision: string }>(path + "/selection/face", {
        method: "PUT", body: JSON.stringify({ deck_revision: current.deck_revision, source: current.selected_revision,
          candidate: reviewJob.id, oracle: reviewFace.oracle, face: reviewFace.index, copy_number: copyNumber }),
      });
      const applied = {
        key: reviewFace.key, revision, url: path + selectedImage(revision, reviewFace.oracle, reviewFace.index, copyNumber),
        portrait: preview, refreshing: true,
      };
      if (copyNumber === reviewFace.number) setAppliedPreview(applied);
      updateFace(reviewFace.key, old => old.job?.id !== reviewJob.id ? old : { ...old, job: { ...old.job, applied: true } });
      dialog.current?.close();
      try {
        await refresh();
        setAppliedPreview(previous => previous === applied ? { ...applied, refreshing: false } : previous);
      } catch {
        // Selection succeeded. Keep the exact confirmed image if the follow-up read is unavailable.
      }
    } catch (error) {
      setProblem(errorMessage(error, "The draft could not be applied."));
    } finally { setSaving(""); }
  }

  const covered = coveredArtwork(workspace.cards, candidateRows, revisions);
  function needsArtwork(face: WorkFace) {
    const base = face.card.shared_print ? face.oracle + "/0" : face.base;
    const key = faceTag(face);
    if (covered.has(key) || covered.has(base) || isPending(cardJob(face.key)) || isPending(cardJob(base))) return false;
    if (!face.number && facesByKey.has(slot(face.base, 1))) return false;
    if (bulkPreview?.refreshing && bulkPreview.candidates.has(face.key)) return false;
    if (appliedPreview?.refreshing && appliedPreview.key === face.key) return false;
    return true;
  }
  const query = search.trim().toLocaleLowerCase();
  const shown = railFaces.filter(face => (!missingOnly || needsArtwork(face)) && (!pickedOnly || picked.has(faceTag(face))) && (!boardFilter || face.boards.includes(boardFilter))
    && (!typeFilter || face.types.includes(typeFilter))
    && ((face.card.shared_print ? face.card.name : face.name) + " " + (face.card.type_lines?.[face.index] ?? "")).toLocaleLowerCase().includes(query))
    .sort((a, b) => orderFaces(a, b, cardOrder));
  const scope = picked.size ? railFaces.filter(face => picked.has(faceTag(face))) : shown;
  const missing = scope.filter(needsArtwork);
  const generationBlocked = Boolean(saving || deckRunUnavailable || !readyToRender || !selectedBrief ||
    (limit !== null && activeJobs >= limit));
  const scopedKeys = new Set(scope.map(faceTag));
  const subset = picked.size > 0;
  const discardIds = candidateRows.filter(row => {
    const face = facesByKey.get(destination(row));
    return face && scopedKeys.has(faceTag(face)) && row.status === "ready" && row.kind === "full_card"
      && !row.approved && !row.is_selected && !row.overart_blank && !row.overart_source && row.origin !== "batch";
  }).map(row => row.id);
  let heldForTypography = 0;
  let warningCount = 0;
  const readyDrafts = scope.flatMap(face => {
    const job = cardJob(face.key);
    if (job?.status !== "ready" || job.applied || bulkPreview?.candidates.get(face.key) === job.id) return [];
    const candidate = candidateRows.find(row => row.id === job.id && destination(row) === face.key && row.status === "ready" &&
      row.kind === "full_card" && !row.approved && !row.is_selected && !row.overart_blank && !row.overart_source);
    if (!candidate) return [];
    if (manualDrafts.has(candidate.id + "/" + candidate.attempt) || candidate.typography_outdated ||
        !candidate.image_sha256 || !/^[a-f0-9]{64}$/.test(candidate.image_sha256)) {
      heldForTypography++;
      return [];
    }
    if (candidate.text_check_warning || (candidate.typography_check && candidate.typography_check.status !== "pass")) warningCount++;
    return [{ candidate: candidate.id, attempt: candidate.attempt, reviewed_image_sha256: candidate.image_sha256 }];
  });
  async function applyAll() {
    if (!approval?.items.length || saving || reviewChanged) return;
    setSaving("all");
    setProblem("");
    setBulkNotice("");
    try {
      const result = await request<BulkArtworkResult>(path + "/selection/ready-drafts", {
        method: "PUT", body: JSON.stringify({
          deck_revision: workspace.deck_revision, source: approval.source, candidates: approval.items,
          override_manual_review: true,
        }),
      });
      const count = result.applied.length;
      if (result.manual_review) {
        const done = new Set(result.applied.map(row => row.candidate));
        setManualDrafts(previous => new Set([...previous, ...approval.items
          .filter(row => !done.has(row.candidate)).map(row => row.candidate + "/" + row.attempt)]));
      }
      setBulkNotice([
        count ? `Applied ${count} ${count === 1 ? "draft" : "drafts"}.` : "No drafts were applied.",
        result.overridden_review ? `Manual review overridden for ${result.overridden_review} ${result.overridden_review === 1 ? "draft" : "drafts"}.` : "",
        result.manual_review ? `${result.manual_review} still ${result.manual_review === 1 ? "needs" : "need"} manual review. Review individually or refresh typography settings.` : "",
      ].filter(Boolean).join(" "));
      if (!result.revision || !count) return;
      const candidates = new Map(result.applied.map(row => [destination(row), row.candidate]));
      const applied = { revision: result.revision, candidates, refreshing: true };
      setBulkPreview(applied);
      update(old => ({
        ...old, cards: Object.fromEntries(Object.entries(old.cards).map(([key, card]) => [
          key, card.job && candidates.get(key) === card.job.id ? { ...card, job: { ...card.job, applied: true } } : card,
        ])),
      }));
      try {
        await refresh();
        setBulkPreview(previous => previous === applied ? { ...applied, refreshing: false } : previous);
      } catch {
        setProblem("Artwork was applied. Reload to refresh the saved revision before approving more drafts.");
      }
    } catch (error) {
      setProblem(errorMessage(error, "The drafts could not be applied."));
      await refresh().catch(() => setProblem("Could not confirm the approval. Reload to check the saved artwork."));
    } finally { setSaving(""); }
  }

  const availableBoards = boardOrder.filter(board => faces.some(face => face.boards.includes(board)));
  const availableTypes = deckCardTypes.filter(type => faces.some(face => face.types.includes(type)));
  const groups = [
    { name: "Cards", items: shown.filter(face => !face.boards.includes("tokens")) },
    { name: "Tokens", items: shown.filter(face => face.boards.includes("tokens")) },
  ].filter(group => group.items.length);
  const templateName = carried?.from && !settings?.preset ? carried.from
    : exact && !settings?.preset ? "Saved recipe" : findArtworkPreset(settings?.preset)?.name ?? settings?.preset ?? "Custom recipe";
  const draftNames = readyDrafts.map(item => {
    const row = candidateRows.find(candidate => candidate.id === item.candidate)!;
    const face = facesByKey.get(destination(row));
    const check = row.typography_check;
    const warning = check && check.status !== "pass" ? " · Typography " + check.status +
      (check.warnings.length ? " · " + check.warnings.join(" · ") : "") : "";
    return (face ? tileTitle(face) : "Card face") + (row.text_check_warning ? " · Check text" : "") + warning;
  });
  const filtered = shown.length !== railFaces.length;
  // A finished render may join the rail during review. Never add it to the confirmed list.
  const reviewChanged = bulkAction === "apply" && (!approval || approval.source !== workspace.selected_revision ||
    approval.items.some((item, index) => !readyDrafts.some((row, i) => row.candidate === item.candidate &&
      row.attempt === item.attempt && row.reviewed_image_sha256 === item.reviewed_image_sha256 &&
      draftNames[i] === approval.names[index])));
  const changedPlan = plan?.missingOnly && plan.waiting.some(row => !missing.some(face => faceTag(face) === destination(row)));
  const samples: Sample[] = [];
  function sampleDraft(face: WorkFace, id: string): Sample {
    return { label: tileTitle(face) + " · Draft", url: path + "/candidates/" + id + "/image",
      oracle: face.oracle, face: face.index, candidate: id };
  }
  const sampleTargets = saveTemplate ? railFaces.map(face => {
    const job = cardJob(face.key);
    const applied = face.number ? copyArtwork(revisions, face).find(row => row.copy_number === face.number)
      : currentArtwork(revisions, face);
    if (applied && revisions) {
      const key = applied.oracle + "/" + applied.face + (face.number ? "/" + face.number : "");
      if (index?.briefs[index.keys[key]] === selectedBrief || (face.key === focused?.key && original === selectedBrief && !sourceJob)) {
        samples.push({ label: tileTitle(face) + " · Applied", oracle: applied.oracle, face: applied.face,
          revision: revisions.id, copy_number: face.number,
          url: path + selectedImage(revisions.id, applied.oracle, applied.face, face.number) });
      }
    }
    const ready = job?.status === "ready" ? sampleDraft(face, job.id) : undefined;
    if (ready && job && index?.briefs[index.keys[job.id]] === selectedBrief) samples.push(ready);
    return { key: face.key, label: tileTitle(face), pending: !!isPending(job), ready,
      failed: job?.status === "failed" ? job.failure ?? "Sample generation failed." : undefined };
  }) : [];

  return <div className="artwork-rail-workbench" data-tools={toolsOpen}>
    {saveTemplate && focused && <SaveCreatorTemplate path={path} digest={workspace.deck_revision}
      brief={selectedBrief} samples={samples} targets={sampleTargets}
      disabled={!readyToRender || !!saving || !!queue?.active || !!queue?.stopping || (limit !== null && activeJobs >= limit)}
      start={key => { const face = facesByKey.get(key); return !!face && generate(face); }}
      onClose={notice => { setSaveTemplate(false); setTemplateNotice(notice ?? ""); }} />}
    {bulkAction && <ArtworkBatchReview key={bulkAction}
      title={bulkAction === "generate" ? "Generate missing drafts?" : "Approve these drafts?"}
      scope={bulkAction === "generate" ? plan!.name + " · Missing cards" : "Ready drafts"}
      items={bulkAction === "generate" ? plan!.names : approval!.names}
      detail={reviewChanged || (bulkAction === "generate" && changedPlan)
        ? "The available artwork changed. Cancel and review the current list."
        : (subset ? "Only checked cards, including any hidden by filters. " : filtered ? "Only cards matching your filters. " : "") + (bulkAction === "generate"
        ? plan!.skipped + " already covered or rendering. Each listed face may use one render." +
          (workspace.generation_provider === "openai" ? " This uses API credits." : "") +
          (plan!.missingOnly ? " Only missing artwork will be generated, including discarded and failed drafts." :
            " This can create alternatives to existing artwork. Applied art stays in place until approval.")
        : (approval!.warnings ? "Check lettering and text on " + approval!.warnings + " flagged drafts. " : "") +
          "Approve and apply confirms your review of every listed image, including text and layout warnings. Other copies keep their artwork.")}
      action={bulkAction === "generate" ? "Generate missing drafts" : "Approve and apply"}
      disabled={Boolean(saving || reviewChanged || (bulkAction === "generate" &&
        (generationBlocked || changedPlan || plan?.brief !== selectedBrief)))}
      onCancel={() => setBulkAction(undefined)} onConfirm={() => {
        setBulkAction(undefined);
        if (bulkAction === "generate" && plan) void onGenerateAll(plan.brief, plan.name, plan.sources, plan.waiting, plan.missingOnly);
        else void applyAll();
      }} />}
    {focused && <SelectedCardTools focused={focused} path={path} deckRevision={workspace.deck_revision}
      toolsOpen={toolsOpen} onToggleTools={setToolsOpen} templateName={templateName}
      selectedBrief={selectedBrief} selectedRecipe={selectedRecipe} settingsRecipe={settings?.recipe}
      preset={settings?.preset} exact={exact} original={original} carried={carried}
      readyToRender={readyToRender} saving={saving} focusedJob={focusedJob}
      queueActive={Boolean(queue?.active)} queueStopping={Boolean(queue?.stopping)}
      slotLimitReached={limit !== null && activeJobs >= limit} templateNotice={templateNotice}
      ingredients={ingredients} saveIngredient={saveIngredient} onTypographySaved={onTypographySaved}
      onCreator={useCreatorTemplate} onGenerate={generate} onAdvanced={onAdvanced}
      onRestoreOriginal={setReuse} onOpenSaveTemplate={() => setSaveTemplate(true)} onEditRecipe={editRecipe} />}
    <section className="workbench-box studio-cards" aria-label="Deck cards">
      <DeckCardToolbar shownCount={shown.length} railCount={railFaces.length} filtered={filtered}
        readyToRender={readyToRender} selectedBrief={selectedBrief} templateName={templateName}
        search={search} onSearchChange={setSearch} filtersOpen={filtersOpen} onToggleFilters={setFiltersOpen}
        boardFilter={boardFilter} onBoardFilterChange={setBoardFilter} availableBoards={availableBoards}
        typeFilter={typeFilter} onTypeFilterChange={setTypeFilter} availableTypes={availableTypes}
        cardOrder={cardOrder} onCardOrderChange={setCardOrder} cardHeight={work.height}
        onCardHeightChange={height => update(old => ({ ...old, height }))} subset={subset}
        scopeCount={scope.length} canSelectShown={shown.length > 0 && !shown.every(f => picked.has(faceTag(f)))}
        onSelectShown={() => setPicked(new Set([...picked, ...shown.map(faceTag)]))}
        pickedOnly={pickedOnly} onTogglePickedOnly={() => {
          setSearch(""); setTypeFilter(""); setBoardFilter(""); setPickedOnly(!pickedOnly);
        }}
        onClearPicked={() => { setPickedOnly(false); setPicked(new Set()); }}
        missingCount={missing.length} missingOnly={missingOnly} onToggleMissing={() => setMissingOnly(!missingOnly)}
        deckRunUnavailable={deckRunUnavailable} saving={saving}
        discardingAll={discardingAll} onPlanGeneration={onlyMissing => void planGeneration(onlyMissing)}
        heldForTypography={heldForTypography} readyDraftCount={readyDrafts.length}
        onOpenBulkApply={() => {
          setApproval({ source: workspace.selected_revision, items: readyDrafts, names: draftNames, warnings: warningCount });
          setBulkAction("apply");
        }} discardCount={discardIds.length}
        onDiscardAllDrafts={() => void discardAllDrafts()} queue={queue} onStop={onStop}
        bulkNotice={bulkNotice} deckRunProblem={deckRunProblem} unresolvedTokens={workspace.unresolved_tokens}
        limit={limit} activeJobs={activeJobs} />
      <div className="workbench-card-rail" ref={rail} tabIndex={0} style={{ "--workbench-art-height": work.height + "px" } as CSSProperties}>
        {groups.map(({ name, items }) => <section key={name} className="workbench-rail-section" aria-label={name}>
          {(groups.length > 1 || name === "Tokens") && <h4>{name}</h4>}
          <div className="workbench-rail-group">{items.map(face => {
            const job = cardJob(face.key);
            const appliedSource = currentArtworkPath(path, revisions, face);
            const appliedCopies = copyArtwork(revisions, face);
            const number = face.number;
            const displayedCopy = appliedCopies.find(row => row.copy_number === number);
            const copySource = revisions && displayedCopy
              ? path + selectedImage(revisions.id, displayedCopy.oracle, displayedCopy.face, displayedCopy.copy_number) : undefined;
            const basePrinting = inputPrinting(face.key);
            const options = copyDrafts.get(face.key) ?? [];
            const confirmed = appliedPreview?.key === face.key
              && (appliedPreview.refreshing || appliedPreview.revision === revisions?.id) ? appliedPreview : undefined;
            const bulkCandidate = bulkPreview && (bulkPreview.refreshing || bulkPreview.revision === revisions?.id)
              ? bulkPreview.candidates.get(face.key) : undefined;
            const draft = job?.status === "ready" && !job.applied && job.id !== bulkCandidate
              ? path + "/candidates/" + job.id + "/image" : undefined;
            const typeCheck = draft ? candidateRows.find(row => row.id === job?.id)?.typography_check : undefined;
            const bulkSource = bulkPreview && bulkCandidate ? path + selectedImage(bulkPreview.revision, face.oracle, face.index, number) : undefined;
            const previousSource = !draft && bulkCandidate ? path + "/candidates/" + bulkCandidate + "/image" : undefined;
            const editSource = job && !job.applied && job.status !== "ready" ? job.editSource : undefined;
            const source = draft ?? bulkSource ?? confirmed?.url ?? copySource ?? editSource ?? appliedSource;
            const correctionOpen = correction?.tile === face.key;
            const canCorrect = !number && canEditArtwork && Boolean(draft || appliedSource) && !isPending(job);
            const canGenerate = readyToRender && Boolean(settings?.recipe)
              && !isPending(job) && (limit === null || activeJobs < limit);
            const marked = picked.has(faceTag(face));
            const progress = queue?.active && queue.faces?.find(f => f.oracle === face.oracle && f.copy_number === number && (face.card.shared_print || f.face === face.index));
            const queued = Boolean(progress && (progress.state === "waiting" || progress.state === "working"));
            return <ArtworkCardTile key={face.key} face={face} focused={focused?.key === face.key} marked={marked}
              job={job} source={source} basePrinting={basePrinting}
              hasOwnBasePrinting={Boolean(number && work.cards[face.key]?.basePrinting)}
              previousSource={copySource ? undefined : previousSource}
              imageKey={draft ? undefined : copySource ? displayedCopy?.image_key : source === appliedSource ? currentArtwork(revisions, face)?.image_key : undefined}
              known={copySource || draft || bulkSource ? undefined : confirmed?.portrait}
              options={options} draft={draft} displayedCopyNumber={displayedCopy?.copy_number}
              bulkSource={bulkSource} appliedSource={appliedSource} confirmed={confirmed}
              preset={work.cards[face.key]?.preset} typeCheck={typeCheck}
              canCorrect={canCorrect} canGenerate={canGenerate} canChooseInput={canChooseInput}
              queued={queued} correctionOpen={correctionOpen} correction={correction}
              correctionPreview={correctionPreview} recipeChanged={recipeChanged}
              discarding={discarding} saving={saving}
              splitAvailable={!number && (face.card.copy_count ?? 1) > 1 && !facesByKey.has(slot(face.base, 1))}
              groupAvailable={number === 1 && !individualized.has(face.oracle)}
              onChoose={choose}
              onSplit={target => {
                updateFace(target.base, old => ({ ...old, split: true }));
                setPicked(old => {
                  const targetTag = faceTag(target);
                  if (!old.has(targetTag)) return old;
                  const next = new Set(old);
                  next.delete(targetTag);
                  for (let n = 1; n <= (target.card.copy_count ?? 1); n++) next.add(slot(targetTag, n));
                  return next;
                });
              }}
              onGroup={target => {
                updateFace(target.base, old => ({ ...old, split: false, selectedCopy: undefined }));
                setPicked(new Set());
                choose(target.base);
              }}
              onTogglePick={target => {
                const targetTag = faceTag(target);
                const next = new Set(picked);
                if (next.has(targetTag)) next.delete(targetTag); else next.add(targetTag);
                setPicked(next);
                if (!next.size) setPickedOnly(false);
              }}
              onOpenPrinting={openPrinting}
              onClearBasePrinting={key => updateFace(key, old => ({ ...old, basePrinting: undefined }))}
              onSelectDraft={(key, id, latest) => updateFace(key, old => ({ ...old, preferredDraft: { id, latest } }))}
              onReview={key => review(key)}
              onStartDiscard={setDiscarding}
              onCancelDiscard={() => setDiscarding(undefined)}
              onConfirmDiscard={(target, id) => void discardDraft(target, id)}
              onOpenCorrection={openCorrection}
              onChangeCorrection={setCorrection}
              onSubmitCorrection={() => void submitCorrection()}
              onCancelCorrection={() => setCorrection(undefined)}
              onGenerate={generate} />;
          })}</div>
        </section>)}
      </div>
    </section>
    {problem && !reviewKey && <p className="error-banner" role="alert">{problem}</p>}
    {jobs.length > 0 && <RenderList jobs={jobs} review={review} />}
    <ApprovalDialog dialogRef={dialog} reviewFace={reviewFace} reviewOneCopy={reviewOneCopy}
      onReviewOneCopyChange={setReviewOneCopy} reviewCopyNumber={reviewCopyNumber}
      onReviewCopyNumberChange={setReviewCopyNumber} canChooseInput={canChooseInput} saving={saving}
      onOpenPrinting={openPrinting} currentSource={currentSource} currentPreview={currentPreview}
      previewRecord={previewRecord} preview={preview} check={check} typographyOutdated={reviewRow?.typography_outdated}
      requiresManualReview={requiresManualReview} problem={problem} copyNumber={copyNumber}
      copyNumberValid={copyNumberValid}
      onClose={() => setReviewKey("")}
      onApply={() => void apply()} />
    {printingFace && <ArtworkBaseControls key={printingKey} baseInput name={printingFace.card.name} oracle={printingFace.oracle}
      face={printingFace.index} tokenOracleId={printingFace.card.type_lines?.some(line => /^Token\b/i.test(line)) ? printingFace.oracle : undefined}
      printing={inputPrinting(printingKey) ?? printingFace.card.printing}
      onChoose={basePrinting => updateFace(printingKey, prior => ({ ...prior, basePrinting }))}
      onDismiss={() => {
        setPrintingKey("");
        printingOpener.current?.focus();
      }} />}
  </div>;
}

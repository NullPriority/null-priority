import { cardImageUrl } from "./CardSurface";
import { TypographyResult } from "./DeckTypography";
import { ArtworkBatchReview } from "./ArtworkBatchReview";
import { ArtworkRenderTime } from "./ArtworkRenderTime";
import { CardSearchField } from "./CardSearchFields";
import { memo, useEffect, useRef, useState, type CSSProperties } from "react";
import { ArtworkCardFace, type ArtworkFace } from "./ArtworkCardFace";
import { ArtworkBaseControls, artworkInputPrinting, studioPrintingSource } from "./ArtworkBaseSource";
import type { RecipeSourcePrinting, SaveArtworkIngredient } from "./ArtworkRecipeShelf";
import { SaveCreatorTemplate, takeTemplate, type CreatorRecipe, type Sample } from "./CreatorTemplates";
import { ArtworkTemplateLab } from "./ArtworkTemplateLab";
import { useArtworkHover } from "./ArtworkHover";
import { useArtworkSession } from "./ArtworkSession";
import { artworkPreviewSource, type ArtworkPixels, type ArtworkPreviewWidth } from "./artworkPreview";
import { findArtworkPreset } from "./artworkCuratedRecipes";
import { ManaText } from "./ManaText";
import { request, type DeckBoard, type DeckPrinting } from "./api";
import { compareDeckCards } from "./deckReviewLayout";
import { deckBoardLabels } from "./DeckEditor";
import { printingLabel } from "./CardSurface";
import { applyArtworkIngredient, artworkUsesIntegratedLettering, combineArtworkBrief, readArtworkRecipe, emptyArtworkRecipe, type ArtworkRecipe, type RecipeIngredient } from "./artworkTemplates";
import { selectedImage, type ArtworkCard, type ArtworkRevision, type ArtworkWorkspace } from "./deckArtworkWorkspace";
import { artworkGenerationErrors, artworkSubmissionId, submitArtworkGeneration, transientArtworkError, type ArtworkGenerationStatus } from "./artworkGeneration";
import { type ArtworkFrameSpec, type ArtworkCrop } from "./artwork-frame";
import "./artwork-rail-workbench.css";

const boardOrder = Object.keys(deckBoardLabels) as DeckBoard[];
const deckCardTypes = ["Artifact", "Battle", "Creature", "Enchantment", "Instant", "Land", "Planeswalker", "Sorcery", "Token"];
type CardOrder = "default" | "board" | "type" | "list" | "mana" | "mana-desc" | "name" | "name-desc";
type WorkFace = { key: string; base: string; number?: number; oracle: string; index: number; name: string; card: ArtworkCard; types: string[]; boards: DeckBoard[] };

function slot(base: string, number?: number) {
  return number ? base + "/" + number : base;
}

function destination(row: QueueFace) {
  return slot(row.oracle + "/" + row.face, row.copy_number);
}

function tileTitle(face: WorkFace) {
  const name = face.card.shared_print ? face.card.name : face.name;
  return face.number ? name + " · Copy " + face.number : name;
}

function orderFaces(left: WorkFace, right: WorkFace, order: CardOrder): number {
  const name = left.name.localeCompare(right.name);
  const mana = (left.card.mana_value ?? Infinity) - (right.card.mana_value ?? Infinity);
  const type = (left.types[0] ?? "").localeCompare(right.types[0] ?? "");
  if (order === "list") return 0;
  if (order === "name" || order === "name-desc") return order === "name" ? name : -name;
  if (order === "mana" || order === "mana-desc") {
    if (left.card.mana_value === undefined || right.card.mana_value === undefined) return mana || name;
    return (order === "mana" ? mana : -mana) || name;
  }
  if (order === "board") {
    const rank = (face: WorkFace) => face.boards.length ? boardOrder.indexOf(face.boards[0]) : boardOrder.length;
    return rank(left) - rank(right) || type || mana || name;
  }
  // Keep alternate faces and numbered copies together under the front face.
  return compareDeckCards(
    { board: left.boards[0] ?? "mainboard", name: left.card.name },
    { board: right.boards[0] ?? "mainboard", name: right.card.name },
    left.card.type_lines?.[0], right.card.type_lines?.[0],
  );
}
type State = ArtworkGenerationStatus["status"] | "submitting";
type Job = {
  id: string; started: number; status: State; failure?: string; warning?: boolean; applied?: boolean;
  phase?: ArtworkGenerationStatus["queue_state"]; renderStarted?: number; editSource?: string;
};
type CardWork = { preferredDraft?: { id: string; latest: string }; split?: boolean; selectedCopy?: number; recipe?: ArtworkRecipe; preset?: string; job?: Job; basePrinting?: DeckPrinting };
type LocalWork = { selected: string; height: number; cards: Record<string, CardWork> };
type Portrait = ArtworkPixels & { card: ArtworkFace; image_sha256: string; recipe_sha256?: string; recipe_brief?: string;
  frame?: ArtworkFrameSpec; crop?: ArtworkCrop };
type AppliedPreview = { key: string; revision: string; url: string; portrait: Portrait; refreshing: boolean };
type Correction = { tile: string; oracle: string; face: number; url: string; candidate?: string; revision?: string; text: string };
type AppliedDraft = { copy_number?: number; candidate: string; oracle: string; face: number };
type BulkArtworkResult = { revision: string | null; applied: AppliedDraft[]; manual_review: number; overridden_review: number };
type QueueFace = { copy_number?: number; oracle: string; face: number };
type Preview = { brief: string; name: string; waiting: QueueFace[]; names: string[]; sources: RecipeSourcePrinting[]; skipped: number };
type Props = {
  typographyVersion?: number; onTypographySaved: () => void;
  path: string; workspace: ArtworkWorkspace; focusedOracle?: string; ingredients: RecipeIngredient[];
  saveIngredient: SaveArtworkIngredient;
  refresh: () => Promise<void>; onUnsaved: (count: number) => void; onRecipe: (brief: string, name: string, oracle?: string) => void;
  onAdvanced: (oracle: string, face: number, candidate?: string, recipe?: ArtworkRecipe) => void;
  onGenerateAll: (brief: string, name: string, sourcePrintings: RecipeSourcePrinting[], faces: QueueFace[]) => Promise<void>;
  queue: import("./ArtworkRecipeShelf").Run | null;
  onStop: () => void;
  deckRunUnavailable?: boolean;
  deckRunProblem?: string;
  deckRunDraft?: { copy_number?: number; oracle: string; face: number; candidate: string };
  onDeckRunDraftOpened: () => void;
};

function loadWork(storageKey: string, first: string): LocalWork | undefined {
  try {
    const parsed = JSON.parse(localStorage.getItem(storageKey) || "null") as Partial<LocalWork> | null;
    if (parsed?.cards && typeof parsed.cards === "object") {
      return { selected: first || parsed.selected || "", height: Math.max(145, Math.min(310, Number(parsed.height) || 218)), cards: parsed.cards };
    }
  } catch { /* A disabled or unavailable store should not stop the workbench. */ }
  return undefined;
}

function isPending(job?: Job): boolean {
  return job?.status === "pending" || job?.status === "submitting";
}

function updateJob(job: Job, next: ArtworkGenerationStatus): Job {
  return {
    ...job, status: next.status, failure: next.failure, warning: next.text_check_warning,
    phase: next.queue_state ?? job.phase,
    started: next.queued_at === undefined ? job.started : next.queued_at * 1000,
    renderStarted: next.started_at === undefined ? job.renderStarted : next.started_at * 1000,
  };
}

function currentArtwork(revision: ArtworkRevision | undefined, face: WorkFace | undefined) {
  if (!revision || !face) return undefined;
  return revision.faces.find(row => row.oracle === face.oracle && row.face === face.index)
    ?? (face.card.shared_print ? revision.faces.find(row => row.oracle === face.oracle) : undefined);
}

function currentArtworkPath(path: string, revision: ArtworkRevision | undefined, face: WorkFace | undefined) {
  const selected = currentArtwork(revision, face);
  return revision && selected ? path + selectedImage(revision.id, selected.oracle, selected.face) : undefined;
}

function copyArtwork(revision: ArtworkRevision | undefined, face: WorkFace | undefined) {
  if (!face) return [];
  return revision?.copy_faces?.filter(row => row.oracle === face.oracle && (face.card.shared_print || row.face === face.index)) ?? [];
}

function usePortrait(url: string | undefined, known?: Portrait, previousSource?: string, imageKey?: string,
    width: ArtworkPreviewWidth = 976) {
  const { preview: readArtworkPreview } = useArtworkSession();
  const identity = url ? imageKey ?? url : undefined;
  const [record, setRecord] = useState<{ identity: string; url: string; portrait?: Portrait }>();
  useEffect(() => {
    if (!url || !identity) return;
    if (known) {
      setRecord({ identity, url, portrait: known });
      return;
    }
    if (record?.identity === identity && record.portrait) return;
    const controller = new AbortController();
    void readArtworkPreview<Portrait>(url, controller.signal, width).then(portrait => {
      if (!controller.signal.aborted) setRecord({ identity, url, portrait });
    }).catch(() => { if (!controller.signal.aborted) setRecord({ identity, url }); });
    return () => controller.abort();
  }, [url, known, identity, width]);
  if (known && url) return { url, portrait: known };
  if (record?.identity === identity || (previousSource && record?.url === previousSource)) return record;
}

const PortraitImage = memo(function PortraitImage({ portrait }: { portrait: Portrait }) {
  const src = artworkPreviewSource(portrait);
  return src ? <ArtworkCardFace face={{ ...portrait.card, crop: portrait.crop }} frameSpec={portrait.frame} src={src} /> : null;
});

function RailFaceImage({ face, source, printing, known, previousSource, imageKey }: {
  face: WorkFace; source?: string; printing?: DeckPrinting; known?: Portrait; previousSource?: string; imageKey?: string;
}) {
  const { preview: readArtworkPreview } = useArtworkSession();
  const tile = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);
  const [detail, setDetail] = useState<{ key: string; src: string }>();
  useEffect(() => {
    if (!tile.current || visible) return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) {
        setVisible(true);
        observer.disconnect();
      }
    }, { rootMargin: "200px" });
    observer.observe(tile.current);
    return () => observer.disconnect();
  }, [visible]);
  const image = usePortrait(visible || known ? source : undefined, known, previousSource, imageKey, 488);
  const selectedPrint = printing ?? face.card.printing;
  const requested = selectedPrint ? cardImageUrl({ n: face.name, cid: face.oracle, printing: { ...selectedPrint } },
    "normal", face.index, { preview: true, allowDefault: false }) : undefined;
  const legacyPreview = /^(plist|plst|mb1)$/i.test(selectedPrint?.set_code ?? "");
  const [failedPrinting, setFailedPrinting] = useState<string>();
  const [failedDefault, setFailedDefault] = useState<string>();
  const defaultImage = cardImageUrl({ n: face.name, cid: face.oracle }, "normal", face.index, { preview: true });
  const substituted = Boolean(requested && requested === failedPrinting && requested !== defaultImage);
  // The tile and its hover are illustrative. Keep the selected generation input exact.
  const displayImage = substituted ? defaultImage : requested ?? defaultImage;
  const original = displayImage === failedDefault ? undefined : displayImage;
  const detailKey = source ? imageKey ?? source : undefined;
  const large = detail && detail.key === detailKey ? detail.src : undefined;
  const thumbnail = image?.portrait && artworkPreviewSource(image.portrait);
  const hover = useArtworkHover(thumbnail ? large ?? thumbnail : source && !image ? undefined : original);
  const canEnlarge = Boolean(thumbnail && hover.active && !known && !large);
  useEffect(() => {
    if (!canEnlarge || !source || !detailKey) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void readArtworkPreview<Portrait>(source, controller.signal).then(portrait => {
        const src = artworkPreviewSource(portrait);
        if (src && !controller.signal.aborted) setDetail({ key: detailKey, src });
      }).catch(() => undefined);
    }, 150);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [canEnlarge, source, detailKey]);
  return <div className="workbench-card-image" ref={tile} {...hover.pointerHandlers}>
    {hover.preview}
    {image?.portrait ? <PortraitImage portrait={image.portrait} />
      : source && !image ? <span>Loading artwork…</span>
      : original ? <>
        <img key={original} src={original} alt={face.name} loading="lazy"
          onError={() => original === defaultImage ? setFailedDefault(original) : setFailedPrinting(original)} />
        {substituted ? <span className="workbench-printing-notice">Default image · Printing unavailable</span>
          : legacyPreview && <span className="workbench-printing-notice">Preview · Verify printing</span>}
      </> : <span>Image unavailable · {face.name}</span>}
  </div>;
}

function RenderList({ jobs, review }: { jobs: { face: WorkFace; job: Job }[]; review: (key: string) => void }) {
  const pending = jobs.filter(({ job }) => isPending(job));
  const waiting = pending.filter(({ job }) => job.phase === "queued" || job.status === "submitting").length;
  return <section className="workbench-box" aria-label="Renders">
    <h3>Renders</h3>
    {pending.length > 0 && <p role="status">{pending.length - waiting} rendering · {waiting} queued</p>}
    <details><summary>View {jobs.length} {jobs.length === 1 ? "render" : "renders"}{jobs.some(item => item.job.status === "failed") && " · Needs attention"}</summary>
    <ul className="workbench-render-list">
      {[...jobs].sort((a, b) => Number(isPending(b.job)) - Number(isPending(a.job)) || a.job.started - b.job.started).map(({ face, job }) => {
        const label = job.applied ? "Applied" : job.status === "ready" ? "Ready for review" : job.status === "failed" ? "Needs attention"
          : job.status === "submitting" ? "Submitting" : job.phase === "queued" ? "Queued" : "In progress";
        return <li key={job.id}><button type="button" className="quiet-button" onClick={() => review(face.key)}>{tileTitle(face)}</button>
          <span>{label}</span>
          {job.failure && <span>{artworkGenerationErrors[job.failure] ?? job.failure}</span>}
        </li>;
      })}
    </ul></details>
  </section>;
}

export function ArtworkRailWorkbench({
  path, workspace, focusedOracle, ingredients, saveIngredient, refresh, onUnsaved, onRecipe, onAdvanced, onGenerateAll,
  queue, onStop, typographyVersion, onTypographySaved, deckRunUnavailable, deckRunProblem, deckRunDraft, onDeckRunDraftOpened,
}: Props) {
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
  const [bulkPreview, setBulkPreview] = useState<{ revision: string; candidates: Map<string, string>; refreshing: boolean }>();
  const [bulkAction, setBulkAction] = useState<"generate" | "apply">();
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [pickedOnly, setPickedOnly] = useState(false);
  const [plan, setPlan] = useState<Preview>();
  const [reused, setReused] = useState<{brief: string; ids: Set<string>}>();
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);
  const [bulkNotice, setBulkNotice] = useState("");
  const currentTypography = useRef(typographyVersion);
  useEffect(() => {
    if (currentTypography.current === typographyVersion) return;
    currentTypography.current = typographyVersion;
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
  function inputPrinting(key: string) {
    const face = facesByKey.get(key);
    return work.cards[key]?.basePrinting ?? (face && work.cards[face.base]?.basePrinting);
  }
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
    return [face, ...Array.from({length: count}, (_, i) => ({
      ...face, key: slot(face.base, i + 1), number: i + 1,
    }))];
  });
  const focused = faces.find(face => face.key === work.selected) ?? [...faces].sort((a, b) => orderFaces(a, b, "default"))[0];
  const savedDrafts = new Map<string, Job>();
  const latestCompleteFaces = new Set<string>();
  const copyDrafts = new Map<string, Job[]>();
  const pendingByFace = new Map<string, Job>();
  const rendersById = new Map<string, { face: WorkFace; job: Job }>();
  const facesByKey = new Map(faces.map(face => [face.key, face]));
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
  const [reuse, setReuse] = useState<{key: string; brief: string; from: string; preset?: string}>();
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
        savedDrafts.set(key, {id:row.id, status:"ready", started:0, warning:row.text_check_warning});
      }
    }
  }
  function cardJob(key: string) {
    const local = work.cards[key]?.job;
    const choices = copyDrafts.get(key);
    const preference = work.cards[key]?.preferredDraft;
    const preferred = preference && preference.latest === choices?.[0]?.id
      ? choices.find(option => option.id === preference.id) : undefined;
    const draft = preferred ?? savedDrafts.get(key);
    if (pendingByFace.has(key)) return pendingByFace.get(key);
    if (isPending(local)) return local;
    if (preferred) return preferred;
    if (local?.status === "ready" && !local.applied && latestCompleteFaces.has(key)) {
      if (!candidateRows.some(row => row.id === local.id)) return local;
      return draft?.id === local.id ? local : draft;
    }
    return draft ?? local;
  }

  for (const [key, item] of Object.entries(work.cards)) {
    const face = facesByKey.get(key);
    if (face && item.job && isPending(item.job) && !rendersById.has(item.job.id))
      rendersById.set(item.job.id, { face, job: item.job });
  }
  for (const face of faces) {
    const local = cardJob(face.key);
    if (local && !rendersById.has(local.id)) rendersById.set(local.id, { face, job: local });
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
  const [checkedTypography, setCheckedTypography] = useState("");
  const check = candidateRows.find(row => row.id === reviewJob?.id)?.typography_check;
  const needsTypography = check?.mode === "strict" && check.status !== "pass";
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

  useEffect(() => {
    if (discardingAll) return;
    const controller = new AbortController();
    let polling = false;
    async function tick() {
      if (polling) return;
      polling = true;
      try {
        const latest = await request<ArtworkWorkspace>(path, { signal: controller.signal, cache: "no-store" });
        if (controller.signal.aborted || latest.deck_revision !== workspace.deck_revision) return;
        setCandidateRows(latest.candidates);
        const statusById = new Map(latest.candidates.map(row => [row.id, row]));
        const changed = Object.entries(cache.current.cards).flatMap<readonly [string, Job]>(([key, { job }]) => {
          if (!job || !isPending(job)) return [];
          const next = statusById.get(job.id);
          if (next) {
            const updated = updateJob(job, next);
            if (updated.status !== job.status || updated.phase !== job.phase || updated.started !== job.started
              || updated.renderStarted !== job.renderStarted) return [[key, updated] as const];
          }
          if (!next && Date.now() - job.started > 20000) {
            return [[key, { ...job, status: "failed", failure: "The request could not be confirmed. Generate again to retry." }] as const];
          }
          return [];
        });
        if (changed.length) update(old => {
          const cards = { ...old.cards };
          for (const [key, job] of changed) if (cards[key]?.job?.id === job.id && isPending(cards[key].job)) cards[key] = { ...cards[key], job };
          return { ...old, cards };
        });
      } catch {
        // A lost status response must not discard jobs that may still be running.
      } finally { polling = false; }
    }
    // A fresh editor snapshot already holds all idle drafts. Poll immediately
    // only while reconciling live submissions or finishing a run.
    if (activeJobs || queue?.active) void tick();
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible" || activeJobs) void tick();
    }, activeJobs || queue?.active ? 2000 : 12000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, [path, activeJobs, discardingAll, queue?.active]);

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
    }).catch(error => {
      if (transientArtworkError(error)) return; // The exact submission is still being polled.
      updateFace(printKey, old => old.job?.id !== identifier ? old : { ...old,
        job: { ...old.job, status: "failed", failure: error instanceof Error ? error.message : "The render could not start." } });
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
    const original = correction;
    const key = original.oracle + "/" + original.face;
    const prior = cache.current.cards[key];
    const fallback = prior?.recipe ? combineArtworkBrief(workspace.theme, prior.recipe) : workspace.theme;
    setSaving(original.tile);
    setProblem("");
    try {
      const result = await request<ArtworkGenerationStatus & { candidate: string }>(path + "/candidates/feedback", {
        method: "POST", body: JSON.stringify({
          deck_revision: workspace.deck_revision, oracle: original.oracle, face: original.face,
          candidate: original.candidate ?? null, revision: original.revision ?? null,
          image_sha256: correctionPreview.portrait.image_sha256, feedback: original.text.trim(), correction_recipe: fallback,
        }),
      });
      updateFace(key, old => ({ ...old, job: updateJob({
        id: result.candidate, status: "pending", started: Date.now(), editSource: original.url,
      }, result) }));
      setCorrection(current => current === original ? undefined : current);
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "The correction could not be started.");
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
      setProblem(error instanceof Error ? error.message : "The draft could not be discarded.");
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
      setProblem(error instanceof Error ? error.message : "The drafts could not be discarded.");
    } finally {
      setSaving("");
    }
  }

  async function planGeneration() {
    if (saving || !selectedBrief || !scope.length) return;
    setProblem("");
    setBulkNotice("");
    setSaving("plan");
    const available = scope.filter(face => !isPending(cardJob(face.key)));
    const input = available.flatMap(face => {
      const source = artworkInputPrinting(inputPrinting(face.key));
      return source ? [{ oracle: face.oracle, face: face.card.shared_print ? 0 : face.index, copy_number: face.number, source_printing: source }] : [];
    });
    try {
      if (!available.length) { setBulkNotice("All cards in this selection are already rendering."); return; }
      const faces = available.map(f => ({oracle:f.oracle, face:f.card.shared_print ? 0 : f.index, copy_number:f.number}));
      const result = await request<{faces: import("./ArtworkRecipeShelf").RunFace[]}>(path + "/recipes/queue", {
        method:"POST", body:JSON.stringify({deck_revision:workspace.deck_revision, selected_recipe:selectedBrief,
          scope:"all", faces, source_printings:input, preview_only:true}),
      });
      if (typographyVersion !== currentTypography.current || selectedBrief !== latestBrief.current) return;
      const reusable = result.faces.flatMap(row => row.state === "ready" && row.candidate ? [row.candidate] : []);
      setReused({ brief:selectedBrief, ids:new Set(reusable) });
      const waiting = faces.filter(f => result.faces.some(row => row.state === "waiting" && destination(row) === destination(f)));
      if (!waiting.length) {
        setBulkNotice("Nothing to generate. " + reusable.length + " matching drafts available. Other cards already use this recipe or are rendering.");
        return;
      }
      const names = waiting.map(f => {
        const row = facesByKey.get(destination(f))!;
        return tileTitle(row);
      });
      setPlan({ brief:selectedBrief, name:templateName, waiting, names, skipped:scope.length - waiting.length,
        sources:input.filter(p => waiting.some(f => destination(f) === destination(p))) });
      setBulkAction("generate");
    } catch (e) { setProblem(e instanceof Error ? e.message : "Couldn’t check which cards need rendering."); }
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
      if (confirmed.typography_check?.mode === "strict" && confirmed.typography_check.status !== "pass"
          && checkedTypography !== preview.image_sha256) {
        await refresh();
        throw new Error("Check the typography before approving this draft.");
      }
      const printed = preview.card.shared_print ? [preview.card, ...(preview.card.related_faces ?? [])].sort((a,b) => a.index - b.index) : [preview.card];
      const shared = preview.card.shared_rules ?? [];
      const actualRules = [...printed.map(part => part.oracle_text.split("\n").filter(line => !shared.includes(line)).join("\n")), ...shared].join("\n");
      const mana = printed.map(part => part.mana_cost).join("");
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
      setProblem(error instanceof Error ? error.message : "The draft could not be applied.");
    } finally { setSaving(""); }
  }

  const tag = (face: WorkFace) => face.card.shared_print ? slot(face.oracle + "/0", face.number) : face.key;
  const query = search.trim().toLocaleLowerCase();
  const shown = railFaces.filter(face => (!pickedOnly || picked.has(tag(face))) && (!boardFilter || face.boards.includes(boardFilter))
    && (!typeFilter || face.types.includes(typeFilter))
    && ((face.card.shared_print ? face.card.name : face.name) + " " + (face.card.type_lines?.[face.index] ?? "")).toLocaleLowerCase().includes(query))
    .sort((a, b) => orderFaces(a, b, cardOrder));
  const scope = picked.size ? railFaces.filter(face => picked.has(tag(face))) : shown;
  const scopedKeys = new Set(scope.map(tag));
  const subset = picked.size > 0;
  const discardIds = candidateRows.filter(row => {
    const face = facesByKey.get(destination(row));
    return face && scopedKeys.has(tag(face)) && row.status === "ready" && row.kind === "full_card"
      && !row.approved && !row.is_selected && !row.overart_blank && !row.overart_source && row.origin !== "batch";
  }).map(row => row.id);
  let heldForTypography = 0;
  const readyDrafts = scope.flatMap(face => {
    const job = cardJob(face.key);
    if (job?.status !== "ready" || job.applied || bulkPreview?.candidates.get(face.key) === job.id) return [];
    const candidate = candidateRows.find(row => row.id === job.id && destination(row) === face.key && row.status === "ready" &&
      row.kind === "full_card" && !row.is_selected && !row.overart_blank && !row.overart_source);
    if (candidate?.typography_check?.mode === "strict" && candidate.typography_check.status !== "pass") {
      heldForTypography++;
      return [];
    }
    return candidate ? [{ candidate: candidate.id, attempt: candidate.attempt }] : [];
  });
  async function applyAll() {
    if (!readyDrafts.length || saving) return;
    setSaving("all");
    setProblem("");
    setBulkNotice("");
    try {
      const result = await request<BulkArtworkResult>(path + "/selection/ready-drafts", {
        method: "PUT", body: JSON.stringify({
          deck_revision: workspace.deck_revision, source: workspace.selected_revision, candidates: readyDrafts,
          override_manual_review: true,
        }),
      });
      const count = result.applied.length;
      setBulkNotice([
        count ? `Applied ${count} ${count === 1 ? "draft" : "drafts"}.` : "No drafts were applied.",
        result.overridden_review ? `Manual review overridden for ${result.overridden_review} ${result.overridden_review === 1 ? "draft" : "drafts"}.` : "",
        result.manual_review ? `${result.manual_review} still ${result.manual_review === 1 ? "needs" : "need"} manual review.` : "",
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
        // The new revision already exists. Keep displaying its applied drafts until the workspace reloads.
      }
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "The drafts could not be applied.");
    } finally { setSaving(""); }
  }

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
    return (face ? tileTitle(face) : "Card face") +
      (row.text_check_warning ? " · Check text" : "");
  });
  const filtered = shown.length !== railFaces.length;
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
    {bulkAction && <ArtworkBatchReview key={bulkAction + JSON.stringify(readyDrafts)}
      title={bulkAction === "generate" ? "Generate missing drafts?" : "Approve these drafts?"}
      scope={bulkAction === "generate" ? plan!.name + " · Missing cards" : "Ready drafts"}
      items={bulkAction === "generate" ? plan!.names : draftNames}
      detail={(subset ? "Only checked cards, including any hidden by filters. " : filtered ? "Only cards matching your filters. " : "") + (bulkAction === "generate"
        ? plan!.skipped + " already covered or rendering. Each listed face may use one render. Applied art stays in place until approval."
        : "All listed drafts will be applied, including those needing text review. Other copies keep their artwork.")}
      action={bulkAction === "generate" ? "Generate missing drafts" : "Approve and apply"}
      disabled={Boolean(saving || (bulkAction === "generate" && (deckRunUnavailable || !selectedBrief || !readyToRender)))}
      onCancel={() => setBulkAction(undefined)} onConfirm={() => {
        setBulkAction(undefined);
        if (bulkAction === "generate" && plan) void onGenerateAll(plan.brief, plan.name, plan.sources, plan.waiting);
        else void applyAll();
      }} />}
    {focused && <button type="button" className="studio-toggle-tools secondary-button"
      aria-expanded={toolsOpen} aria-controls="studio-selected-tools" onClick={() => setToolsOpen(!toolsOpen)}>
      <span>{focused.name}</span><strong>{toolsOpen ? "Back to cards" : selectedBrief ? templateName + " ▾" : "Choose template ▾"}</strong>
    </button>}
    {focused && <section id="studio-selected-tools" className="workbench-box studio-design" aria-label="Recipe for selected card">
      <div className="workbench-toolbar studio-test-recipe">
        <h3>{focused.name}</h3>
        {readyToRender && <button type="button" className="secondary-button"
          disabled={!selectedBrief || !!saving || isPending(focusedJob) || !!queue?.active || !!queue?.stopping || (limit !== null && activeJobs >= limit)}
          onClick={() => generate(focused)} title={"Generate one draft for " + focused.name}>Test recipe</button>}
        <button type="button" className="quiet-button" onClick={() => onAdvanced(focused.oracle, focused.index, focusedJob?.status === "ready" ? focusedJob.id : undefined, settings?.recipe)}>Edit card</button>
      </div>
      {exact ? <small role="status">Using the recipe from {carried?.from ?? focused.name}. Select unprinted cards to reuse it.</small>
        : original && <button type="button" className="quiet-button"
          onClick={() => setReuse({key:focused.key, brief:original, from:focused.name})}>Restore printing recipe</button>}
      <div className="creator-entry">
        <button type="button" className="secondary-button" disabled={!selectedBrief || !!saving}
          onClick={() => setSaveTemplate(true)}>Save template</button>
        <small>{selectedBrief ? "Keep a style for later or share it in the Community gallery."
          : "Select a card with saved artwork or choose a recipe to save a template."}</small>
      </div>
      {templateNotice && <p role="status">{templateNotice}</p>}
      <ArtworkTemplateLab onCreator={useCreatorTemplate} key={focused.key} typographyDeck={{path, revision:workspace.deck_revision, onSaved:onTypographySaved}} compact recipe={selectedRecipe} presetName={settings?.preset ?? ""} disabled={false} canSave={false}
        savedIngredients={ingredients} saveIngredient={saveIngredient}
        onApplyIngredient={ingredient => editRecipe(focused.key, applyArtworkIngredient(selectedRecipe, ingredient))}
        onChange={value => editRecipe(focused.key, value, settings?.preset)}
        onSelectPreset={(value, preset) => editRecipe(focused.key, value, preset)} />
      <button type="button" className="studio-toggle-tools" onClick={() => {
        setToolsOpen(false);
        document.querySelector<HTMLButtonElement>(".studio-toggle-tools")?.focus();
      }}>Back to cards</button>
    </section>}
    <section className="workbench-box studio-cards" aria-label="Deck cards">
      <div className="workbench-toolbar">
        <h3>Deck cards · {shown.length}{filtered && " of " + railFaces.length}</h3>
        <span>{!readyToRender ? "Use Upload art to add your own illustrations." : selectedBrief
          ? "Generate with " + templateName : "Choose a template to enable generation."}</span>
      </div>
      <div className="workbench-toolbar workbench-deck-toolbar" data-filters={filtersOpen}>
        <CardSearchField label="Find a card" value={search} onQueryChange={setSearch} />
        <button type="button" className="secondary-button studio-toggle-filters" aria-expanded={filtersOpen}
          onClick={() => setFiltersOpen(!filtersOpen)}>Filters{boardFilter || typeFilter ? " · On" : ""}</button>
        <label className="studio-filter">Show board<select value={boardFilter} onChange={event => setBoardFilter(event.currentTarget.value as DeckBoard | "")}>
          <option value="">All boards</option>
          {boardOrder.filter(board => faces.some(face => face.boards.includes(board))).map(board => <option key={board} value={board}>{deckBoardLabels[board]}</option>)}
        </select></label>
        <label className="studio-filter">Filter by type<select value={typeFilter} onChange={event => setTypeFilter(event.currentTarget.value)}>
          <option value="">All types</option>
          {availableTypes.map(type => <option key={type}>{type}</option>)}
        </select></label>
        <label className="workbench-card-order studio-filter">Order cards<select value={cardOrder} onChange={event => setCardOrder(event.currentTarget.value as CardOrder)}>
          <option value="default">Commander first, then type and name</option>
          <option value="list">List order</option><option value="board">Board</option><option value="type">Card type</option>
          <option value="mana">Mana value low to high</option><option value="mana-desc">Mana value high to low</option>
          <option value="name">Name A–Z</option><option value="name-desc">Name Z–A</option>
        </select></label>
        <label className="studio-filter">Card size<input type="range" min="145" max="310" value={work.height}
          onChange={event => { const height = Number(event.currentTarget.value); update(old => ({ ...old, height })); }} /></label>
      </div>
      <div className="studio-actions" role="group" aria-label="Deck artwork actions">
        <div className="studio-scope">
          <strong>{subset ? scope.length + " selected" : shown.length + (filtered ? " matching" : " in list")}</strong>
          <button type="button" className="quiet-button" disabled={!shown.length || shown.every(f => picked.has(tag(f)))}
            onClick={() => setPicked(new Set([...picked, ...shown.map(tag)]))}>Select shown</button>
          {subset && <>
            <button type="button" className="quiet-button" aria-pressed={pickedOnly} onClick={() => {
              setSearch(""); setTypeFilter(""); setBoardFilter(""); setPickedOnly(!pickedOnly);
            }}>{pickedOnly ? "Show deck" : "Show selected"}</button>
            <button type="button" className="quiet-button" onClick={() => { setPickedOnly(false); setPicked(new Set()); }}>Clear selection</button>
          </>}
        </div>
        {readyToRender && <button type="button" disabled={!scope.length || !canChooseInput || !selectedBrief || deckRunUnavailable || !!saving}
          onClick={() => void planGeneration()}>{saving === "plan" ? "Checking…" : subset ? "Generate selected" : "Generate all"}</button>}
        {heldForTypography > 0 && <small role="status">{heldForTypography} held for individual typography review</small>}
        {readyDrafts.length > 0 && <>
          <button type="button" className="secondary-button" disabled={!!saving} onClick={() => setBulkAction("apply")}>
            {subset ? "Approve selected" : "Approve all"} <span aria-hidden="true">{readyDrafts.length}</span>
          </button>
        </>}
        {discardIds.length > 0 && <button type="button" className="quiet-button studio-discard" disabled={!!saving}
          onClick={() => void discardAllDrafts()}>{discardingAll ? "Discarding…" : subset ? "Discard selected" : "Discard all"}
          <span aria-hidden="true"> {discardIds.length}</span></button>}
      </div>
      {queue && (queue.active || queue.stopping || queue.counts.ready || queue.counts.failed || queue.counts.skipped) ?
        <div className="studio-progress">
          <span role="status">{queue.stopping ? "Finishing the current render. " : ""}
            {queue.counts.ready ?? 0} ready · {queue.counts.skipped ?? 0} skipped · {queue.counts.failed ?? 0} failed
            {queue.active && " · " + ((queue.counts.waiting ?? 0) + (queue.counts.working ?? 0)) + " left"}
          </span>
          {queue.active && <button type="button" className="quiet-button" onClick={onStop}>Stop after current card</button>}
        </div> : null}
      {bulkNotice && <p role="status">{bulkNotice}</p>}
      {deckRunProblem && <p role="alert">{deckRunProblem}</p>}
      {Boolean(workspace.unresolved_tokens?.length) && <p role="status">
        Choose the exact printing in the deck editor for {workspace.unresolved_tokens?.join(", ")} to show it here.
      </p>}
      {!shown.length && <p role="status">No cards match the filters.</p>}
      {limit !== null && activeJobs >= limit && <p role="status">All {limit} pending render slots are in use.</p>}
      <div className="workbench-card-rail" ref={rail} tabIndex={0} style={{ "--workbench-art-height": work.height + "px" } as CSSProperties}>
        {groups.map(({ name, items }) => <section key={name} className="workbench-rail-section" aria-label={name}>
          {(groups.length > 1 || name === "Tokens") && <h4>{name}</h4>}
          <div className="workbench-rail-group">{items.map(face => {
          const title = tileTitle(face);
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
          const marked = picked.has(tag(face));
          const progress = queue?.active && queue.faces?.find(f => f.oracle === face.oracle && f.copy_number === number && (face.card.shared_print || f.face === face.index));
          const queued = progress && (progress.state === "waiting" || progress.state === "working");
          return <article key={face.key} className="workbench-card-tile" data-selected={focused?.key === face.key} data-picked={marked || undefined}>
            <button type="button" className="workbench-card-select"
              onClick={() => choose(face.key)} aria-label={"Select " + title} aria-pressed={focused?.key === face.key}>
              <RailFaceImage face={face} source={source} printing={basePrinting} previousSource={copySource ? undefined : previousSource}
                imageKey={draft ? undefined : copySource ? displayedCopy?.image_key : source === appliedSource ? currentArtwork(revisions, face)?.image_key : undefined}
                known={copySource || draft || bulkSource ? undefined : confirmed?.portrait} />
              <strong>{title}</strong>
            </button>
            {!number && (face.card.copy_count ?? 1) > 1 && !facesByKey.has(slot(face.base, 1)) &&
              <button type="button" className="quiet-button" onClick={() => {
                updateFace(face.base, old => ({ ...old, split: true }));
                setPicked(old => {
                  if (!old.has(tag(face))) return old;
                  const next = new Set(old);
                  next.delete(tag(face));
                  for (let n = 1; n <= (face.card.copy_count ?? 1); n++) next.add(slot(tag(face), n));
                  return next;
                });
              }}>Split {face.card.copy_count} copies</button>}
            {number === 1 && !individualized.has(face.oracle) && <button type="button" className="quiet-button"
              onClick={() => {
                updateFace(face.base, old => ({ ...old, split: false, selectedCopy: undefined }));
                setPicked(new Set()); choose(face.base);
              }}>Group copies</button>}
            <div className="studio-card-options">
            <label className="studio-pick">
              <input type="checkbox" aria-label={"Include " + title} checked={marked} onChange={() => {
                const next = new Set(picked);
                if (marked) next.delete(tag(face)); else next.add(tag(face));
                setPicked(next);
                if (!next.size) setPickedOnly(false);
              }} />
              <span>{marked ? "Selected" : "Select"}</span>
            </label>
            {canChooseInput && <button type="button" className="quiet-button studio-printing"
              onClick={event => openPrinting(face, event.currentTarget)} aria-label={"Choose base printing for " + title}
              aria-haspopup="dialog">Printing</button>}
            </div>
            {number && work.cards[face.key]?.basePrinting && <button type="button" className="quiet-button"
              onClick={() => updateFace(face.key, old => ({ ...old, basePrinting: undefined }))}>
              Use shared printing
            </button>}
            {options.length > 1 && !isPending(job) && options.some(option => !option.applied) &&
              <select aria-label={"Draft for " + title} value={job?.id ?? options[0].id} disabled={!!saving}
                style={{ width: "100%", minWidth: 0 }} onChange={event => {
                  const id = event.target.value;
                  updateFace(face.key, old => ({ ...old, preferredDraft: { id, latest: options[0].id } }));
                }}>
                {options.filter(option => !option.applied || job?.id === option.id || (!job && option === options[0]))
                  .map(option => <option key={option.id} value={option.id}>
                    {option.applied ? "Applied" : option === options[0] ? "Latest draft" : "Earlier draft " + options.indexOf(option)}
                  </option>)}
              </select>}
            <div className="workbench-card-actions">
              {draft && <button type="button" onClick={() => review(face.key)}
                aria-label={"Review and apply " + title}>Review &amp; apply</button>}
              {draft && job && discarding !== job.id && <button type="button" className="quiet-button"
                disabled={Boolean(saving)} aria-label={"Discard draft for " + title} onClick={() => setDiscarding(job.id)}>
                Discard draft
              </button>}
              {canCorrect ? <button type="button" className="secondary-button" disabled={Boolean(saving || queued)}
                aria-label={"Refine artwork for " + title} aria-expanded={correctionOpen}
                onClick={() => openCorrection(face, draft, job)}>Refine</button> : null}
              {job?.status === "pending" && job.phase !== "queued"
                ? <ArtworkRenderTime key={job.id} name={title} started={job.renderStarted} />
                : (!canCorrect || (!draft && canGenerate)) && <button type="button" className="secondary-button" disabled={!canGenerate || !!queued} onClick={() => generate(face)}
                  aria-label={"Generate " + title}>{queued ? "Queued…" : isPending(job) ? job?.status === "submitting" ? "Submitting…" : "Queued…" :
                    job?.status === "failed" ? "Try again" : "Generate"}</button>}
              <span>{displayedCopy ? "Applied to copy " + displayedCopy.copy_number : draft ? "Draft" : bulkSource || appliedSource || confirmed ? "Applied"
                : findArtworkPreset(work.cards[face.key]?.preset)?.name ?? work.cards[face.key]?.preset ?? ""}</span>
            </div>
            {draft && job && discarding === job.id && <div role="group" aria-label={"Confirm discard for " + title}>
              <p>Delete this unapplied draft?</p>
              {options.length > 1 && !isPending(job) && options.some(option => !option.applied) &&
              <select aria-label={"Draft for " + title} value={job?.id ?? options[0].id} disabled={!!saving}
                style={{ width: "100%", minWidth: 0 }} onChange={event => {
                  const id = event.target.value;
                  updateFace(face.key, old => ({ ...old, preferredDraft: { id, latest: options[0].id } }));
                }}>
                {options.filter(option => !option.applied || job?.id === option.id || (!job && option === options[0]))
                  .map(option => <option key={option.id} value={option.id}>
                    {option.applied ? "Applied" : option === options[0] ? "Latest draft" : "Earlier draft " + options.indexOf(option)}
                  </option>)}
              </select>}
            <div className="workbench-card-actions">
                <button type="button" disabled={Boolean(saving)} onClick={() => void discardDraft(face, job.id)}>Delete draft</button>
                <button type="button" className="quiet-button" disabled={Boolean(saving)}
                  onClick={() => setDiscarding(undefined)}>Keep draft</button>
              </div>
            </div>}
            {typeCheck && typeCheck.status !== "pass" && <small>Check typography · {typeCheck.status}</small>}
            {job?.failure === "image_provider_declined" && <small role="status">
              {artworkGenerationErrors.image_provider_declined}
            </small>}
            {correctionOpen && <form className="workbench-correction" onSubmit={event => {
              event.preventDefault();
              void submitCorrection();
            }}>
              <label>What should change?
                <textarea value={correction.text} maxLength={4000} rows={3} autoFocus disabled={Boolean(saving)}
                  onChange={event => setCorrection({ ...correction, text: event.currentTarget.value })} />
              </label>
              {recipeChanged && <small>The selected recipe differs from this image. Leave the description blank to use it.</small>}
              {correctionPreview && !correctionPreview.portrait && <p role="alert">The source image could not be loaded.</p>}
              {options.length > 1 && !isPending(job) && options.some(option => !option.applied) &&
              <select aria-label={"Draft for " + title} value={job?.id ?? options[0].id} disabled={!!saving}
                style={{ width: "100%", minWidth: 0 }} onChange={event => {
                  const id = event.target.value;
                  updateFace(face.key, old => ({ ...old, preferredDraft: { id, latest: options[0].id } }));
                }}>
                {options.filter(option => !option.applied || job?.id === option.id || (!job && option === options[0]))
                  .map(option => <option key={option.id} value={option.id}>
                    {option.applied ? "Applied" : option === options[0] ? "Latest draft" : "Earlier draft " + options.indexOf(option)}
                  </option>)}
              </select>}
            <div className="workbench-card-actions">
                <button type="submit" disabled={!correctionPreview?.portrait || Boolean(saving)
                  || (!correction.text.trim() && !(recipeChanged && canGenerate))}>
                  {recipeChanged && !correction.text.trim() ? "Generate with selected recipe" : "Generate corrected draft"}
                </button>
                <button type="button" className="quiet-button" disabled={Boolean(saving)} onClick={() => setCorrection(undefined)}>Cancel</button>
              </div>
            </form>}
            {basePrinting && <small className="workbench-input-label">Input · {printingLabel({ printing: basePrinting })}</small>}
          </article>;
          })}</div>
        </section>)}
      </div>
    </section>
    {problem && !reviewKey && <p className="error-banner" role="alert">{problem}</p>}
    {jobs.length > 0 && <RenderList jobs={jobs} review={review} />}
    <dialog ref={dialog} className="workbench-approval" aria-labelledby="workbench-approval-title"
      onClose={() => { setReviewKey(""); setCheckedTypography(""); }}>
      {reviewFace && <>
        <h3 id="workbench-approval-title">Apply artwork to {reviewFace.name}</h3>
        {(reviewFace.card.copy_count ?? 1) > 1 && <div className="workbench-toolbar">
          <label>Apply to<select disabled={!!reviewFace.number} value={reviewOneCopy ? "one" : "default"} onChange={event => setReviewOneCopy(event.target.value === "one")}>
            <option value="default">Default artwork</option><option value="one">One of {reviewFace.card.copy_count} copies</option>
          </select></label>
          {reviewOneCopy && <label>Copy number<input readOnly={!!reviewFace.number} type="number" min={1} max={reviewFace.card.copy_count} step={1}
            value={reviewCopyNumber} onChange={event => setReviewCopyNumber(event.target.value)} /></label>}
        </div>}
        <div className="workbench-artwork-comparison" aria-label="Artwork comparison">
          <figure>
            <figcaption>Current artwork</figcaption>
            <button type="button" className="workbench-card-select workbench-printing-trigger workbench-review-original"
              disabled={!canChooseInput || Boolean(saving)} aria-haspopup="dialog" aria-label={"Choose base printing for " + reviewFace.name}
              onClick={event => openPrinting(reviewFace, event.currentTarget)}>
              {currentSource ? currentPreview?.portrait ? <PortraitImage portrait={currentPreview.portrait} />
                : <span>{currentPreview ? "Current artwork unavailable" : "Opening current artwork…"}</span>
                : <img src={studioPrintingSource(reviewFace.name, reviewFace.oracle, reviewFace.index, reviewFace.card.printing)}
                    alt={"Current artwork for " + reviewFace.name} />}
            </button>
          </figure>
          <span className="workbench-comparison-arrow" aria-hidden="true">→</span>
          <figure>
            <figcaption>New draft</figcaption>
            {preview ? <PortraitImage portrait={preview} />
              : <p role="status">{previewRecord ? "Draft unavailable" : "Opening draft…"}</p>}
          </figure>
        </div>
        {preview && <>
          <TypographyResult check={check} />
          {needsTypography && <label className="deck-artwork-check">
            <input type="checkbox" checked={checkedTypography === preview.image_sha256}
              onChange={e => setCheckedTypography(e.currentTarget.checked ? preview.image_sha256 ?? "" : "")} />
            I reviewed the lettering, spacing and capitalization on this draft.
          </label>}
          <details className="workbench-canonical-text">
            <summary>Check the printed text against the card</summary>
            {requiresManualReview && <p role="status">This draft needs a manual text check.</p>}
            {[preview.card, ...(preview.card.shared_print ? preview.card.related_faces ?? [] : [])].sort((a, b) => a.index - b.index).map(part =>
              <div className="workbench-canonical-face" key={part.index}>
                <strong>{part.name}</strong> {part.mana_cost && <ManaText text={part.mana_cost} />}
                <div>{part.type_line}</div>
                <ManaText text={part.oracle_text.split("\n").filter(line => !preview.card.shared_rules?.includes(line)).join("\n")} />
                {part.power != null && part.toughness != null && <div>{part.power}/{part.toughness}</div>}
                {part.loyalty != null && <div>Loyalty {part.loyalty}</div>}
                {part.defense != null && <div>Defense {part.defense}</div>}
              </div>)}
            {preview.card.shared_rules?.length ? <ManaText text={preview.card.shared_rules.join("\n")} /> : null}
          </details>
          {requiresManualReview && <p>Check the name, rules text, mana symbols and stats before approving.</p>}
        </>}
        {problem && <p className="error-banner" role="alert">{problem}</p>}
        <div className="workbench-card-actions">
          <button type="button" className="secondary-button" disabled={!!saving} onClick={() => dialog.current?.close()}>Keep as draft</button>
          <button type="button" disabled={!preview || !copyNumberValid || !!saving || (needsTypography && checkedTypography !== preview.image_sha256)} onClick={() => void apply()}>
            {saving ? "Applying…" : copyNumber === undefined ? "Approve & apply to deck" : `Approve & apply to copy ${copyNumber}`}</button>
        </div>
      </>}
    </dialog>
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

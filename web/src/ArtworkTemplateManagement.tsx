import { ArtworkBatchReview } from "./ArtworkBatchReview";
import { useEffect, useMemo, useRef, useState } from "react";
import { request, requestImage } from "./api";
import ArtworkTemplateEditor from "./ArtworkTemplateEditor";
import {
  ArtworkTemplateGrid, ArtworkTemplateImage, ArtworkTemplateSearch, matchesTemplate, type TemplateCollection,
} from "./ArtworkTemplateGallery";
import { selectableArtworkRecipes } from "./artworkCuratedRecipes";
import {
  adminTemplatesPath, customizeArtworkTemplate, defaultTemplateSource, jobLabels, templateImage,
  type ManagedTemplate, type ManagedTemplateCatalog, type TemplateJobState, type TemplateRun,
} from "./artworkGalleryManagement";
import { combineArtworkBrief } from "./artworkTemplates";
import { useArtworkRecipeCatalog } from "./useArtworkRecipeCatalog";
import "./artwork-template-management.css";

type Preset = typeof selectableArtworkRecipes[number];

function downloadTemplates(presets: readonly Preset[], rows: ReadonlyMap<string, ManagedTemplate>) {
  const templates = presets.map(preset => {
    const row = rows.get(preset.id);
    const current = customizeArtworkTemplate(preset, row);
    return {
      id: preset.id, name: current.name, collection: preset.family, example: row?.settings.source?.card_name ?? preset.card,
      source: row?.draft_settings?.source ?? row?.settings.source ?? defaultTemplateSource(preset),
      recipe: combineArtworkBrief("", current.recipe),
    };
  });
  const file = new Blob([JSON.stringify({ schema_version: 1, templates }, null, 2) + "\n"], {type:"application/json"});
  const href = URL.createObjectURL(file);
  const download = document.createElement("a");
  download.href = href;
  download.download = presets.length === 1 ? presets[0].id + ".json" : "artwork-templates.json";
  download.click();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

const statusChoices = [
  ["all", "All templates"], ["drafts", "Drafts"], ["published", "Published"], ["running", "In progress"], ["attention", "Needs attention"],
] as const;
type StatusFilter = typeof statusChoices[number][0];
type Review = { id: string; order: string[] };

function DraftThumbnail({ id, digest, name }: { id: string; digest: string; name: string }) {
  const target = useRef<HTMLSpanElement>(null);
  const [visible, setVisible] = useState(false);
  const [image, setImage] = useState<string>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!target.current || visible) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) setVisible(true);
    }, { rootMargin: "220px" });
    observer.observe(target.current);
    return () => observer.disconnect();
  }, [visible]);

  useEffect(() => {
    if (!visible) return;
    const control = new AbortController();
    let url: string | undefined;
    const path = adminTemplatesPath + "/" + id + "/draft/" + digest + "/thumbnail";
    void requestImage(path, control.signal).then(blob => {
      if (control.signal.aborted) return;
      url = URL.createObjectURL(blob);
      setImage(url);
    }, () => { if (!control.signal.aborted) setFailed(true); });
    return () => {
      control.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [visible, id, digest]);

  return <span className="artwork-template-thumbnail" ref={target}>
    {image && !failed ? <img src={image} alt={"Draft preview for " + name} width={252} height={352}
      decoding="async" onError={() => setFailed(true)} />
      : <span>{failed ? "Draft preview unavailable" : "Loading draft preview…"}</span>}
  </span>;
}

function templateStatus(row?: ManagedTemplate, job?: TemplateJobState): StatusFilter {
  if (job === "waiting" || job === "working") return "running";
  if (row?.draft && row.draft_version !== row.version) return "attention";
  if (job === "failed" || job === "interrupted" || job === "cancelled" || job === "superseded") return "attention";
  if (row?.draft && row.typography_check && row.typography_check.status !== "pass") return "attention";
  return row?.draft ? "drafts" : "all";
}

function templateStatusLabel(row?: ManagedTemplate, job?: TemplateJobState) {
  const status = templateStatus(row, job);
  if (status === "running" && job) return jobLabels[job];
  if (row?.draft && row.draft_version !== row.version) return "Recipe changed";
  if (status === "attention" && job && job !== "ready") return jobLabels[job];
  if (row?.draft && row.typography_check) {
    const label = {pass:"passed", review:"review needed", unverified:"unverified"}[row.typography_check.status];
    return "Draft ready · Typography " + label;
  }
  if (row?.draft) return "Draft ready";
  return row?.published ? "Published" : "Awaiting draft";
}

export default function ArtworkTemplateManagement() {
  const catalog = useArtworkRecipeCatalog();
  const [rows, setRows] = useState<Map<string, ManagedTemplate>>();
  const [run, setRun] = useState<TemplateRun | null>(null);
  const [available, setAvailable] = useState(false);
  const [query, setQuery] = useState("");
  const [collection, setCollection] = useState<TemplateCollection>("");
  const [filter, setFilter] = useState<StatusFilter>("all");
  const [showcase, setShowcase] = useState<Preset[]>([]);
  const [bulkAction, setBulkAction] = useState<"showcase" | "generate" | "publish" | "discard" | "retry">();
  const [review, setReview] = useState<Review>();
  const [editorState, setEditorState] = useState({dirty:false, busy:false});
  const [error, setError] = useState("");
  const [dispatching, setDispatching] = useState(false);
  const [notice, setNotice] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const changes = useRef(0);
  const writing = useRef(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const active = Boolean(run?.active || run?.stopping);

  useEffect(() => {
    const control = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      const revision = changes.current;
      try {
        const result = await request<ManagedTemplateCatalog>(adminTemplatesPath, {signal:control.signal, cache:"no-store"});
        if (control.signal.aborted || revision !== changes.current) return;
        setRows(new Map(result.templates.map(row => [row.template, row])));
        setRun(result.run);
        setAvailable(result.generation_available);
      } catch (caught) {
        if (!control.signal.aborted && !active) setError(caught instanceof Error ? caught.message : "Couldn’t load templates.");
      } finally {
        if (!control.signal.aborted && active) timer = setTimeout(refresh, 1500);
      }
    }
    function onFocus() {
      if (!active) void refresh();
    }
    void refresh();
    window.addEventListener("focus", onFocus);
    return () => { control.abort(); clearTimeout(timer); window.removeEventListener("focus", onFocus); };
  }, [active, refreshKey]);

  useEffect(() => {
    if (review && dialog.current && !dialog.current.open) {
      dialog.current.showModal();
      dialog.current.querySelector<HTMLElement>("#managed-template-title")?.focus();
    }
  }, [review]);

  function saveRow(next: ManagedTemplate, message: string) {
    changes.current += 1;
    setRows(current => new Map(current).set(next.template, next));
    setNotice(message);
  }

  async function planShowcase() {
    if (writing.current) return;
    setDispatching(true);
    setError("");
    try {
      const {templates} = await request<{templates:string[]}>(adminTemplatesPath + "/showcase", {cache:"no-store"});
      const selected = selectableArtworkRecipes.filter(item => templates.includes(item.id));
      if (!selected.length || selected.length !== templates.length) throw new Error("The showcase and this catalog differ. Reload before generating.");
      setShowcase(selected);
      setBulkAction("showcase");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load showcase templates.");
    } finally { setDispatching(false); }
  }

  async function dispatch(presets?: readonly Preset[], all = false, failedRun?: string) {
    if (!rows || writing.current) return;
    writing.current = true;
    setDispatching(true);
    setError("");
    setNotice("");
    changes.current += 1;
    try {
      const templates = presets?.map(preset => {
        const row = rows.get(preset.id);
        return {
          template: preset.id, version: row?.version ?? 0,
          source: row?.draft_settings?.source ?? row?.settings.source ?? defaultTemplateSource(preset),
          recipe: combineArtworkBrief("", customizeArtworkTemplate(preset, row).recipe),
        };
      });
      const result = await request<{run: TemplateRun | null}>(adminTemplatesPath + "/queue" + (templates ? "" : "/stop"),
        { method: "POST", body: templates ? JSON.stringify({templates, collection:all, failed_run:failedRun}) : undefined });
      changes.current += 1;
      setRun(result.run);
      if (all) {
        setQuery("");
        setCollection("");
        setFilter("all");
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn’t update the draft queue.");
    } finally {
      writing.current = false;
      setDispatching(false);
      setRefreshKey(key => key + 1);
    }
  }

  async function discardAllDrafts() {
    if (writing.current) return;
    writing.current = true;
    setDispatching(true);
    setError("");
    setNotice("");
    changes.current += 1;
    try {
      const result = await request<{run: TemplateRun | null; templates: ManagedTemplate[]}>(adminTemplatesPath + "/discard-all",
        { method:"POST", body:JSON.stringify({run:run?.id ?? null}) });
      changes.current += 1;
      setRows(new Map(result.templates.map(row => [row.template, row])));
      setRun(result.run);
      setFilter("all");
      setNotice("All drafts discarded.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn’t discard the drafts.");
    } finally {
      writing.current = false;
      setDispatching(false);
      setRefreshKey(key => key + 1);
    }
  }

  const pendingApproval = [...(rows?.values() ?? [])].flatMap(row =>
    row.draft && row.version === row.draft_version
      ? [{template: row.template, digest: row.draft, version: row.version, reviewed: true}] : [],
  );

  async function approveAllDrafts() {
    if (writing.current) return;
    writing.current = true;
    setDispatching(true);
    setError("");
    setNotice("");
    changes.current += 1;
    try {
      const result = await request<{templates: ManagedTemplate[]}>(adminTemplatesPath + "/approve", {
        method: "POST", body: JSON.stringify({templates: pendingApproval}),
      });
      changes.current += 1;
      setRows(current => new Map([...(current ?? []), ...result.templates.map(row => [row.template, row] as const)]));
      setNotice(result.templates.length + " previews published.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Couldn’t approve the drafts.");
    } finally {
      writing.current = false;
      setDispatching(false);
      setRefreshKey(key => key + 1);
    }
  }

  const presets = useMemo(() => selectableArtworkRecipes.map(preset => ({
    preset, display: customizeArtworkTemplate(preset, rows?.get(preset.id)),
  })), [rows, catalog]);
  const states = new Map(run?.templates.map(item => [item.template, item.state]));
  const missing = selectableArtworkRecipes.filter(preset => {
    const state = states.get(preset.id);
    return state === "failed" || state === "interrupted";
  });
  const proofs = {pass:0, review:0, unverified:0};
  for (const row of rows?.values() ?? []) {
    if (row.draft && row.typography_check) proofs[row.typography_check.status]++;
  }
  const hasDrafts = [...(rows?.values() ?? [])].some(row => row.draft);
  const matching = presets.filter(({display}) => (!collection || display.family === collection)
    && matchesTemplate(display.searchText, query));
  const visible = matching.filter(({preset}) => {
    if (filter === "all") return true;
    const row = rows?.get(preset.id);
    if (filter === "published") return Boolean(row?.published);
    return filter === "drafts" ? Boolean(row?.draft) : templateStatus(row, states.get(preset.id)) === filter;
  });
  const selected = review && presets.find(({preset}) => preset.id === review.id);
  const ordinal = review?.order.indexOf(review.id) ?? -1;
  const finished = run ? run.templates.length - (run.counts.waiting ?? 0) - (run.counts.working ?? 0) : 0;

  function open(id: string) {
    setReview({id, order:visible.map(({preset}) => preset.id)});
    setNotice("");
    setError("");
  }

  function navigate(offset: number) {
    const id = review?.order[ordinal + offset];
    if (!id || !review || editorState.dirty || editorState.busy) return;
    setReview({...review, id});
    setNotice("");
    setError("");
  }

  const bulkNames = bulkAction === "publish" ? pendingApproval.map(row => row.template)
    : bulkAction === "discard" ? presets.filter(({preset}) => rows?.get(preset.id)?.draft || ["working", "waiting"].includes(states.get(preset.id) ?? "")).map(({preset}) => preset.id)
    : (bulkAction === "retry" ? missing : bulkAction === "showcase" ? showcase : selectableArtworkRecipes).map(preset => preset.id);
  return <section className="admin-panel artwork-template-management" aria-label="Artwork templates">
    {bulkAction && <ArtworkBatchReview key={bulkAction + JSON.stringify(pendingApproval)}
      title={{ showcase:"Regenerate public showcase drafts?", generate:"Generate all template drafts?", retry:"Retry missing drafts?", publish:"Publish reviewed previews?", discard:"Discard drafts?" }[bulkAction]}
      scope="Templates" items={bulkNames.map(id => presets.find(({preset}) => preset.id === id)?.display.name ?? id)}
      detail={bulkAction === "publish" ? "These previews will become public. Drafts with outdated recipes are excluded."
        : bulkAction === "discard" ? "Generation will stop and all drafts will be discarded. Current and previous approvals are kept."
        : bulkAction === "retry" ? "Only failed and interrupted jobs are included. Each retry checks for a matching saved image before requesting a new render. Drafts with typography warnings are kept."
        : bulkAction === "showcase" ? "Uses one render per listed template. Replaces their drafts only. Published previews stay unchanged."
        : "This uses generation requests for the listed templates, including any outside your current filters."}
      acknowledge={bulkAction === "publish" ? "I reviewed these drafts for publication." : undefined}
      action={{showcase:"Generate showcase drafts",generate:"Generate drafts", retry:"Retry drafts", publish:"Publish previews", discard:"Discard all drafts"}[bulkAction]}
      disabled={dispatching || (bulkAction !== "discard" && active)}
      onCancel={() => setBulkAction(undefined)} onConfirm={() => {
        setBulkAction(undefined);
        if (bulkAction === "publish") void approveAllDrafts();
        else if (bulkAction === "discard") void discardAllDrafts();
        else if (bulkAction === "retry" && run) void dispatch(missing, false, run.id);
        else if (bulkAction === "showcase") void dispatch(showcase, true);
        else if (bulkAction === "generate") void dispatch(selectableArtworkRecipes, true);
      }} />}
    <div className="artwork-template-toolbar">
      <h2>Artwork templates</h2>
      <div className="artwork-template-batch-actions" role="group" aria-label="Batch actions">
        <button type="button" disabled={!available || active || dispatching || !rows}
          onClick={() => setBulkAction("generate")}>Generate all drafts</button>
        <button type="button" className="secondary-button" disabled={!available || active || dispatching || !rows}
          onClick={() => void planShowcase()}>Generate showcase drafts</button>
        {run && missing.length > 0 && <button type="button" className="secondary-button"
          disabled={!available || dispatching || run.stopping}
          onClick={() => setBulkAction("retry")}>Retry missing ({missing.length})</button>}
        {active && <button type="button" className="secondary-button" disabled={dispatching || run?.stopping}
          onClick={() => void dispatch()}>Cancel generation</button>}
        {(hasDrafts || active) && <button type="button" className="secondary-button" disabled={dispatching}
          onClick={() => setBulkAction("discard")}>Abandon and discard all drafts</button>}
        {pendingApproval.length > 0 && <button type="button" className="secondary-button" disabled={active || dispatching}
          onClick={() => setBulkAction("publish")}>Approve all drafts ({pendingApproval.length})</button>}
        <button type="button" className="secondary-button" disabled={!rows}
          onClick={() => rows && downloadTemplates(selectableArtworkRecipes, rows)}>Export recipes</button>
      </div>
    </div>
    {!review && error && <p role="alert">{error}</p>}
    {!review && notice && <p role="status">{notice}</p>}
    {!error && !rows && <p role="status">Loading templates…</p>}
    {rows && <>
      {!available && <p className="artwork-template-muted">Generation is unavailable. You can still upload drafts.</p>}
      {run && <div className="artwork-template-progress" role="status">
        <progress aria-label="Template draft progress" value={finished} max={run.templates.length} />
        <span>{finished} of {run.templates.length} processed
          {Object.entries(run.counts).map(([state, amount]) => " · " + amount + " " + jobLabels[state as TemplateJobState].toLowerCase()).join("")}
          {run.stopping && " · Cancelling…"}</span>
      </div>}
      {proofs.pass + proofs.review + proofs.unverified > 0 && <p className="artwork-template-muted">
        Draft typography · {proofs.pass} passed · {proofs.review} need review · {proofs.unverified} unverified
      </p>}
      <div className="artwork-template-filters">
        <ArtworkTemplateSearch query={query} collection={collection} onQueryChange={setQuery} onCollectionChange={setCollection} />
        <div className="artwork-template-filter-bar">
          <div className="artwork-template-status-filters" role="group" aria-label="Preview status">
            {statusChoices.map(([id, label]) => <button key={id} type="button" className="secondary-button"
              aria-pressed={filter === id} onClick={() => setFilter(id)}>{label}</button>)}
          </div>
          <span className="artwork-template-muted" role="status">{visible.length} of {presets.length} templates</span>
        </div>
      </div>
      {visible.length > 0 ? <ArtworkTemplateGrid onOpen={open} tiles={visible.map(({preset, display}) => {
        const row = rows.get(preset.id);
        const job = states.get(preset.id);
        const status = templateStatus(row, job);
        const example = row?.draft_source?.card_name ?? row?.settings.source?.card_name ?? preset.card;
        const publicExample = row?.published_card ?? preset.card;
        return {
          id: preset.id, name: display.name, example,
          image: row?.draft ? <DraftThumbnail key={row.draft} id={preset.id} digest={row.draft} name={display.name} />
            : <ArtworkTemplateImage id={preset.id} published={row?.published}
                alt={publicExample + " rendered as " + display.name} />,
          status: <span className="artwork-template-status" data-status={status}>{status === "all" && !row?.published && templateImage(preset.id)
              ? "Gallery preview" : templateStatusLabel(row, job)}</span>,
        };
      })} /> : <p className="artwork-template-empty" role="status">
        {filter === "drafts" && !query && !collection ? "No drafts yet. Generated and uploaded previews will appear here."
          : "No templates match these filters."}
      </p>}
    </>}
    <dialog ref={dialog} className="artwork-template-dialog" aria-labelledby="managed-template-title"
      onCancel={event => { if (editorState.dirty || editorState.busy) event.preventDefault(); }}
      onClose={() => { setReview(undefined); setError(""); setNotice(""); }}>
      {selected && rows && review && <>
        <div className="artwork-template-dialog-heading">
          <div>
            <p className="artwork-template-muted">{selected.display.family}</p>
            <h3 id="managed-template-title" tabIndex={-1}>{selected.display.name}</h3>
          </div>
          <div className="artwork-template-dialog-nav" aria-label="Template navigation" role="group">
            <button type="button" className="secondary-button" disabled={editorState.dirty || editorState.busy || ordinal <= 0}
              onClick={() => navigate(-1)}>Previous</button>
            <button type="button" className="secondary-button"
              disabled={editorState.dirty || editorState.busy || ordinal + 1 >= review.order.length}
              onClick={() => navigate(1)}>Next</button>
            <button type="button" className="secondary-button" disabled={editorState.busy}
              onClick={() => dialog.current?.close()}>{editorState.dirty ? "Discard edits and close" : "Close"}</button>
          </div>
        </div>
        {notice && <p role="status">{notice}</p>}
        {error && <p role="alert">{error}</p>}
        <ArtworkTemplateEditor key={selected.preset.id + "/" + (rows.get(selected.preset.id)?.version ?? 0)}
          preset={selected.preset} row={rows.get(selected.preset.id)} job={states.get(selected.preset.id)}
          canGenerate={available && !run?.stopping && !dispatching} onEditingChange={setEditorState}
          onGenerate={() => void dispatch([selected.preset])} onSave={saveRow}
          onExport={() => downloadTemplates([selected.preset], rows)} />
      </>}
    </dialog>
  </section>;
}

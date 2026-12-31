import { useEffect, useState } from "react";
import { request } from "../api";
import { themeWithinLimit } from "../ArtworkDirectionEditor";
import type { ArtworkWorkspace } from "../deckArtworkWorkspace";
import type { ArtworkBatch, BatchWorkspace, Preview, PreviewRequest } from "./model.ts";

export function useArtworkBatch({
  path,
  focusedOracle,
  studioPage,
  data,
  batchWorkspace,
  setBatchWorkspace,
  referenceImage,
  busy,
  generationAvailable,
  setOracle,
  setFace,
  setTheme,
  setReference,
  setPreview,
  readPreview,
  reportError,
  updateWorkspace,
  run,
  write,
}: {
  path: string;
  focusedOracle: string | undefined;
  studioPage: "cards" | "runs" | "advanced" | "upload";
  data: ArtworkWorkspace | undefined;
  batchWorkspace: BatchWorkspace | undefined;
  setBatchWorkspace: (value: BatchWorkspace | undefined) => void;
  referenceImage: string | null;
  busy: boolean;
  generationAvailable: boolean | undefined;
  setOracle: (value: string) => void;
  setFace: (value: number) => void;
  setTheme: (value: string) => void;
  setReference: (value: string) => void;
  setPreview: (value: Preview | undefined) => void;
  readPreview: (suffix: string, expected: PreviewRequest) => Promise<void>;
  reportError: (caught: unknown, fallback: string) => void;
  updateWorkspace: (updated: ArtworkWorkspace) => void;
  run: (operation: () => Promise<unknown>, refresh?: boolean) => Promise<void>;
  write: <T>(suffix: string, method: string, body: object) => Promise<T>;
}) {
  const [batchName, setBatchName] = useState("");
  const [sampleEdit, setSampleEdit] = useState<{ theme: string; reference: string; title: string }>();
  const [previewRegeneratedSample, setPreviewRegeneratedSample] = useState(false);

  const batch = batchWorkspace?.batch;
  const estimate = batchWorkspace?.estimate;
  const reviewableBatchFaces = batch?.reviewable_faces ?? [];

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

  function batchAction(suffix: string, body: object = {}) {
    void run(async () => {
      setBatchWorkspace(await write<BatchWorkspace>("/batch/" + suffix, "POST", body));
    }, suffix === "apply");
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

  const batchIsCurrent = Boolean(batch && batch.theme === data?.theme && (batch.reference ?? "") === (data?.reference ?? "")
    && batch.provider === data?.generation_provider && batch.direction_current !== false);
  const batchFinished = Boolean(batch && batch.counts.ready + batch.counts.skipped === batch.total);
  const sampleExceedsAllowance = Boolean(estimate && estimate.sample_requests > estimate.requests_remaining);
  const bulkExceedsAllowance = Boolean(estimate && estimate.bulk_requests > estimate.requests_remaining);
  const sameSampleTheme = sampleEdit?.theme.trim() === batch?.theme && sampleEdit?.reference.trim() === (batch?.reference ?? "");
  const cannotRegenerateSample = busy || Boolean(batch?.active) || !generationAvailable || !sampleEdit?.theme.trim()
    || !themeWithinLimit(sampleEdit.theme, sampleEdit.reference) || !batchWorkspace?.can_plan
    || (sameSampleTheme && (!batch?.commander.retryable || Boolean(batch.started)
      || (estimate?.requests_remaining ?? 0) < 1));

  return {
    batch,
    estimate,
    reviewableBatchFaces,
    batchName,
    setBatchName,
    sampleEdit,
    setSampleEdit,
    batchIsCurrent,
    batchFinished,
    sampleExceedsAllowance,
    bulkExceedsAllowance,
    cannotRegenerateSample,
    batchAction,
    openCommanderPreview,
    updateSampleTitle,
    regenerateCommanderSample,
    reviewReadyArtwork,
  };
}

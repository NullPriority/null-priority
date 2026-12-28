import { useEffect, useMemo, useRef, useState } from "react";
import { entries, familyNames } from "./interactionAuditData";

export const statuses = ["Draft", "Needs fix", "Retest", "Reviewed"] as const;
export type Status = typeof statuses[number];
export const issueTypes = ["General", "Layout", "Readability", "Missing context", "Wrong choices", "Interaction", "Accessibility", "Performance"];
export type Feedback = {
  reference: string; category: string; scenario: string; activeAction?: string; note: string; status: Status; issueType: string; updated: string;
};
type Journal = Record<string, Feedback>;
const catalog = new Map(entries.map(row => [row.id, row]));
const storageKey = "np.interactionAudit.v2";
const key = (reference: string, category: string) => category + "|" + reference;
const scenarioOf = (reference: string) => new URLSearchParams(reference.slice(1)).get("id") ?? "scene/dungeon";
const blank = (reference: string, category: string): Feedback => ({
  reference, category, scenario: scenarioOf(reference), note: "", status: "Draft", issueType: "General", updated: "",
});

// Keep the original journal intact. Old checkmarks were scenario-wide and
// are attached to the default view, while each note retains its own hash.
function readJournal() {
  const records: Journal = {};
  try {
    const prior = JSON.parse(localStorage.getItem("np.interactionAudit.v1") || "null");
    function legacy(reference: string, status: Status, note = "") {
      const category = catalog.get(scenarioOf(reference))?.families[0] ?? "Other";
      const k = key(reference, category);
      records[k] = { ...blank(reference, category), status: records[k]?.status ?? status, note };
    }
    for (const id of prior?.reviewed ?? []) {
      if (typeof id === "string") legacy("#" + new URLSearchParams({id}), "Reviewed");
    }
    for (const [ref, note] of Object.entries(prior?.notes ?? {})) {
      if (typeof note === "string") legacy(ref, "Draft", note);
    }
    const current = JSON.parse(localStorage.getItem(storageKey) || "{}");
    for (const record of Object.values(current) as Feedback[]) {
      if (typeof record.reference !== "string" || typeof record.category !== "string" ||
          typeof record.note !== "string" || !statuses.includes(record.status)) throw Error("Invalid feedback entry");
      records[key(record.reference, record.category)] = record;
    }
    return { records, writable: true };
  } catch { return { records, writable: false }; }
}

export function serialize(records: Journal, category?: string) {
  const groups = new Map<string, Feedback[]>();
  for (const entry of Object.values(records)) {
    if (category && entry.category !== category) continue;
    const rows = groups.get(entry.category) ?? [];
    rows.push(entry);
    groups.set(entry.category, rows);
  }
  return JSON.stringify({
    format: "null-priority-interaction-review-v2", exported: new Date().toISOString(),
    categories: [...groups].map(([id, rows]) => ({
      id, category: familyNames.get(id) ?? id,
      contexts: rows.map(({category: _, ...item}) => {
        const row = catalog.get(item.scenario);
        const params = new URLSearchParams(item.reference.slice(1));
        return {
          ...item, title: row?.title, source: row?.kind, families: row?.families,
          context: { viewport: params.get("viewport") ?? "Desktop", phase: params.get("phase") ?? "Normal",
            viewer: params.has("spectator") ? "Spectator" : "Actor", crowded: params.has("crowded"),
            renderer: params.has("flat") ? "2D" : "3D", formOnly: params.has("lab"),
            capture: params.get("capture"), actionId: params.get("action") ?? item.activeAction, variant: Number(params.get("variant")), items: Number(params.get("size") ?? 65) },
        };
      }),
    })),
  }, null, 2);
}

type DirectoryPicker = (options: {mode: "readwrite"}) => Promise<FileSystemDirectoryHandle>;
const picker = (window as Window & { showDirectoryPicker?: DirectoryPicker }).showDirectoryPicker;
type Sync = { file: FileSystemFileHandle; last: string; stopped: boolean; queue: Promise<void> };
export function useReview(reference: string, category: string, filterCategory: string) {
  const [initial] = useState(readJournal);
  const [records, setRecords] = useState(initial.records);
  const [persistent, persist] = useState(initial.writable);
  const [sync, setSync] = useState<Sync>();
  const [fileStatus, report] = useState("");
  const edited = useRef(false);
  const current = records[key(reference, category)] ?? blank(reference, category);

  function update(fields: Partial<Pick<Feedback, "note" | "status" | "issueType">>) {
    edited.current = true;
    const k = key(reference, category);
    const game = document.querySelector<HTMLIFrameElement>("iframe[data-audit-frame]")?.contentDocument
      ?.querySelector<HTMLElement>('[data-testid="audit-game"]');
    const activeAction = game?.dataset.auditRef === reference ? game.dataset.auditAction : undefined;
    setRecords(before => ({ ...before, [k]: { ...(before[k] ?? current), ...fields,
      activeAction: activeAction ?? current.activeAction, updated: new Date().toISOString() } }));
  }
  useEffect(() => {
    if (!edited.current || !initial.writable) return;
    try { localStorage.setItem(storageKey, JSON.stringify(records)); persist(true); }
    catch { persist(false); }
  }, [records, initial]);
  function download(category?: string) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([serialize(records, category)], {type: "application/json"}));
    link.download = "interaction-review-" + (category || "all") + ".json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
  async function connect() {
    if (!picker) return;
    try {
      const folder = await picker.call(window, {mode:"readwrite"});
      const file = await folder.getFileHandle("interaction-review-" + crypto.randomUUID() + ".json", {create:true});
      setSync({ file, last: "", stopped: false, queue: Promise.resolve() });
    } catch (error) {
      if ((error as Error).name !== "AbortError") report("Folder unavailable. Use Export all.");
    }
  }
  function stop() {
    if (sync) sync.stopped = true;
    setSync(undefined);
    report("File sync stopped.");
  }
  useEffect(() => {
    if (!sync) return;
    report("Saving file…");
    const timer = setTimeout(() => {
      sync.queue = sync.queue.then(async () => {
        if (sync.stopped) return;
        const prior = await (await sync.file.getFile()).text();
        if (prior !== sync.last) throw Error("External change");
        if (sync.stopped) return;
        const content = serialize(records);
        const stream = await sync.file.createWritable();
        await stream.write(content);
        await stream.close();
        sync.last = content;
        if (!sync.stopped) report("Synced to " + sync.file.name);
      }).catch(() => {
        sync.stopped = true;
        setSync(undefined);
        report("File changed or unavailable. Sync stopped. Export all to keep your edits.");
      });
    }, 350);
    return () => clearTimeout(timer);
  }, [records, sync]);
  const progress = useMemo(() => {
    const map = new Map<string, Status>();
    const priority: Status[] = ["Needs fix", "Retest", "Draft", "Reviewed"];
    for (const item of Object.values(records)) {
      if (filterCategory && item.category !== filterCategory) continue;
      const old = map.get(item.scenario);
      if (!old || priority.indexOf(item.status) < priority.indexOf(old)) map.set(item.scenario, item.status);
    }
    return map;
  }, [records, filterCategory]);
  return { current, update, records, progress, persistent, download, connect: picker ? connect : undefined,
    stop, syncing: !!sync, fileStatus };
}

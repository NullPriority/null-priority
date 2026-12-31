import { useCallback, useEffect, useLayoutEffect, useRef, useState, type SetStateAction } from "react";

import { applySystemColors, parseSystemColors, type SystemColors } from "./account/systemColors";
import { api, type TablePreferenceChanges } from "./api";
import { nativeDisplayRule } from "./nativeBrowserRules.ts";
import { readStorageJson, removeStorageKey, writeStorageJson } from "./storageUtils.ts";
import {
  DEFAULT_TABLE_COLORS, loadTableColors, parseTableColors, parseTablePreferences,
  type TableColors, type TablePreferences,
} from "./tablePreferences";

function draftKey(guestId: string): string {
  return nativeDisplayRule("draftKey", guestId) ?? "quorune:table-settings-draft:" + guestId;
}

function loadDraft(guestId: string): TablePreferenceChanges {
  const draft = readStorageJson<TablePreferenceChanges | null>(draftKey(guestId), null, "session") ?? {};
  if (draft.preferences?.systemColors !== undefined) {
    draft.preferences.systemColors = parseSystemColors(draft.preferences.systemColors);
  }
  return draft;
}

function mergeChanges(before: TablePreferenceChanges, after: TablePreferenceChanges): TablePreferenceChanges {
  if (!before.preferences && !after.preferences) return { ...before, ...after };
  return { ...before, ...after, preferences: { ...before.preferences, ...after.preferences } };
}

function saveDraft(guestId: string, changes: TablePreferenceChanges): void {
  if (Object.keys(changes).length) writeStorageJson(draftKey(guestId), changes, "session");
  else removeStorageKey(draftKey(guestId), "session");
}

function preferenceDifference(before: TablePreferences, after: TablePreferences): Partial<TablePreferences> {
  const keys = Object.keys(after) as (keyof TablePreferences)[];
  return Object.fromEntries(keys.filter((key) => JSON.stringify(before[key]) !== JSON.stringify(after[key]))
    .map((key) => [key, after[key]]));
}

export function useAccountTableSettings(guestId: string, roomScope: string, roomEntryGeneration: number) {
  const [initial] = useState(() => ({
    draft: loadDraft(guestId),
    colors: loadTableColors(guestId),
  }));
  const [preferences, setPreferences] = useState(() => parseTablePreferences(JSON.stringify(initial.draft.preferences ?? {})));
  const [colors, setColors] = useState(() => initial.draft.colors ?? initial.colors);
  const [systemColors, setSystemColors] = useState(() => parseSystemColors(initial.draft.preferences?.systemColors));
  useLayoutEffect(() => applySystemColors(systemColors), [systemColors]);
  const [loadedKey, setLoadedKey] = useState<string | null>(null);
  const [problem, setProblem] = useState(false);
  const [saving, setSaving] = useState(() => Object.keys(initial.draft).length > 0);
  const [refresh, setRefresh] = useState(0);
  const loadKey = JSON.stringify([guestId, roomScope, roomEntryGeneration, refresh]);
  const live = useRef(false);
  const hydrated = useRef(false);
  const preferencesRef = useRef(preferences);
  const colorsRef = useRef(colors);
  const queued = useRef(initial.draft);
  const inFlight = useRef<TablePreferenceChanges | null>(null);
  const activeRead = useRef<{ changes: TablePreferenceChanges } | null>(null);

  const flush = useCallback(async () => {
    if (!live.current || !hydrated.current || inFlight.current) return;
    if (Object.keys(queued.current).length) setSaving(true);
    while (live.current && hydrated.current && Object.keys(queued.current).length) {
      const sent = queued.current;
      queued.current = {};
      inFlight.current = sent;
      try {
        const result = await api.updateTableSettings(guestId, sent);
        if (result.guest_id !== guestId) throw new Error("Table settings changed authenticated owner");
        inFlight.current = null;
        saveDraft(guestId, queued.current);
        if (live.current) setProblem(false);
      } catch {
        inFlight.current = null;
        queued.current = mergeChanges(sent, queued.current);
        saveDraft(guestId, queued.current);
        if (live.current) setProblem(true);
        break;
      }
    }
    if (live.current) setSaving(false);
  }, [guestId]);

  useEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);

  useEffect(() => {
    let current = true;
    if (hydrated.current && !roomScope) {
      setLoadedKey(loadKey);
      void flush();
      return;
    }
    const read = { changes: mergeChanges(inFlight.current ?? {}, queued.current) };
    activeRead.current = read;
    void api.tableSettings().then((settings) => {
      if (!current) return;
      if (settings.guest_id !== guestId) throw new Error("Table settings changed authenticated owner");
      const local = mergeChanges(read.changes, mergeChanges(inFlight.current ?? {}, queued.current));
      const merged = parseTablePreferences(JSON.stringify({ ...settings.preferences, ...local.preferences }));
      const savedColors = settings.colors ? parseTableColors(JSON.stringify(settings.colors)) : initial.colors;
      if (!settings.colors && !local.colors
          && (initial.colors.accent !== DEFAULT_TABLE_COLORS.accent || initial.colors.background !== DEFAULT_TABLE_COLORS.background)) {
        queued.current = mergeChanges(queued.current, { colors: initial.colors });
      }
      const mergedColors = local.colors ?? savedColors;
      preferencesRef.current = merged;
      colorsRef.current = mergedColors;
      setPreferences(merged);
      setColors(mergedColors);
      setSystemColors(parseSystemColors(local.preferences?.systemColors ?? settings.preferences?.systemColors));
      setProblem(false);
      hydrated.current = true;
      setLoadedKey(loadKey);
      void flush();
    }).catch(() => {
      if (!current) return;
      setProblem(true);
      void flush();
    }).finally(() => {
      if (activeRead.current === read) activeRead.current = null;
    });
    return () => {
      current = false;
      if (activeRead.current === read) activeRead.current = null;
    };
  }, [flush, guestId, initial.colors, loadKey, roomScope]);

  function enqueue(changes: TablePreferenceChanges) {
    // Retain edits made during this read even if their PATCH finishes first.
    const read = activeRead.current;
    if (read) read.changes = mergeChanges(read.changes, changes);
    queued.current = mergeChanges(queued.current, changes);
    setSaving(true);
    saveDraft(guestId, mergeChanges(inFlight.current ?? {}, queued.current));
    void flush();
  }

  function updatePreferences(update: SetStateAction<TablePreferences>) {
    const previous = preferencesRef.current;
    const next = typeof update === "function" ? update(previous) : update;
    const changes = preferenceDifference(previous, next);
    if (!Object.keys(changes).length) return;
    preferencesRef.current = next;
    setPreferences(next);
    enqueue({ preferences: changes });
  }

  function updateColors(next: TableColors) {
    if (next.accent === colorsRef.current.accent && next.background === colorsRef.current.background) return;
    colorsRef.current = next;
    setColors(next);
    enqueue({ colors: next });
  }

  function updateSystemColors(next: SystemColors) {
    setSystemColors(next);
    enqueue({ preferences: { systemColors: next } });
  }

  return { preferences, updatePreferences, colors, updateColors, systemColors, updateSystemColors, ready: loadedKey === loadKey, problem, saving,
    retry: () => setRefresh((value) => value + 1) };
}

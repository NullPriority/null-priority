// These helpers only reorder public references already in the local hand.
// They never shuffle the library, mutate the projected view or store faces.
export function orderedHand<T extends { id: string }>(entries: readonly T[], order: readonly string[]) {
  if (!order.length) return entries;
  const remaining = new Map(entries.map(entry => [entry.id, entry]));
  const result: T[] = [];
  for (const id of order) {
    const entry = remaining.get(id);
    if (entry) {
      result.push(entry);
      remaining.delete(id);
    }
  }
  return result.concat([...remaining.values()]);
}

export function moveInHand(ids: readonly string[], from: number, to: number) {
  if (from < 0 || from >= ids.length || to < 0 || to >= ids.length || from === to) return ids;
  const next = ids.slice();
  next.splice(to, 0, ...next.splice(from, 1));
  return next;
}

export function shuffleHand(ids: readonly string[], random = Math.random) {
  const next = ids.slice();
  for (let i = next.length - 1; i > 0; --i) {
    const j = Math.floor(random() * (i + 1));
    [next[i], next[j]] = [next[j], next[i]];
  }
  // Even for a small hand make the command visibly do something.
  if (next.length > 1 && next.every((id, i) => id === ids[i])) {
    next.push(next.shift()!);
  }
  return next;
}

export function shuffleKey(event: KeyboardEvent, doc: Document) {
  if (event.key.toLowerCase() !== "r" || event.defaultPrevented || event.repeat || event.isComposing
      || event.altKey || event.ctrlKey || event.shiftKey || event.metaKey || doc.hidden) return false;
  for (const target of [event.target, doc.activeElement]) {
    if (target instanceof HTMLElement && (target.isContentEditable
      || target.closest("input, textarea, select, [role='textbox'], [role='combobox'], [role='searchbox']"))) return false;
  }
  // The ordinary action dock uses a nonmodal dialog for layout, including
  // the opening hand. Only a real modal or a menu should own this shortcut.
  return !doc.querySelector("dialog:modal, dialog[open]:not(.adaptive-decision-surface), [aria-modal='true'], [popover]:popover-open");
}

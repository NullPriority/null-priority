import type { CardPlacement } from "../scene/boardLayout";

// An attachment pile normally draws only its top print. Give a moving
// permanent its own placement until contact, keeping the receiving pile
// visible, selectable and stationary. Exile under a card isn't equipment.
export function incomingAttachments(before: readonly CardPlacement[], after: readonly CardPlacement[],
  departed: ReadonlySet<unknown>) {
  const hosts = new Map<string, string | undefined>();
  for (const row of before) {
    if (!row.card || row.zone || row.relation?.placement === "under") continue;
    for (const member of row.stack ?? [row.card]) {
      if (!member.faceDown && !departed.has(member.id)) hosts.set(member.id, row.relation?.host);
    }
  }
  const arriving = new Set<string>();
  for (const row of after) {
    if (row.relation?.placement !== "side" || !row.stack || row.stack.length < 2) continue;
    for (const member of row.stack) {
      if (!member.faceDown && hosts.has(member.id) && hosts.get(member.id) !== row.relation.host) {
        arriving.add(member.id);
      }
    }
  }
  return arriving;
}

export function separateArrivals(rows: readonly CardPlacement[], arriving: ReadonlySet<string>) {
  if (!arriving.size) return rows;
  return rows.flatMap((row): CardPlacement[] => {
    if (!row.stack || row.relation?.placement !== "side") return [row];
    const moving = row.stack.filter(member => arriving.has(member.id));
    if (!moving.length) return [row];
    const resting = row.stack.filter(member => !arriving.has(member.id));
    const still = resting.find(member => member.id === row.card?.id) ?? resting[0];
    return [
      ...(still ? [{ ...row, card: still, stack: resting }] : []),
      ...moving.map(card => ({ ...row, key: "attaching:" + card.id, card, stack: [card] })),
    ];
  });
}

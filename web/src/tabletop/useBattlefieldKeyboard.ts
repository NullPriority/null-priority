import { useLayoutEffect, useMemo, useRef, useState, type FocusEvent, type KeyboardEvent, type RefObject } from "react";
import type { BoardLayout, CardPlacement } from "./scene/boardLayout";

export const boardSeatKey = (seat: string) => "seat:" + seat;
export const boardWellsKey = (seat: string) => "wells:" + seat;
const seatGroup = "seats";
type Direction = "ArrowLeft" | "ArrowRight" | "ArrowUp" | "ArrowDown";
type Point = { x: number; y: number };

export function nearestBoardFocus<Id>(origin: Point, candidates: readonly (Point & { id: Id })[], direction: Direction) {
  const horizontal = direction === "ArrowLeft" || direction === "ArrowRight";
  const sign = direction === "ArrowLeft" || direction === "ArrowUp" ? -1 : 1;
  let match: Id | undefined;
  let best = Infinity;
  for (const candidate of candidates) {
    const x = candidate.x - origin.x;
    const y = candidate.y - origin.y;
    const forward = sign * (horizontal ? x : y);
    if (forward <= 2) continue;
    const offset = Math.abs(horizontal ? y : x);
    const distance = forward + offset * 3;
    if (distance < best) {
      best = distance;
      match = candidate.id;
    }
  }
  return match;
}

function center(button: HTMLButtonElement) {
  const box = button.getBoundingClientRect();
  return { x: box.left + box.width / 2, y: box.top + box.height / 2 };
}

export function useBattlefieldKeyboard(
  field: RefObject<HTMLDivElement | null>, anchors: RefObject<Map<string, HTMLButtonElement>>,
  layout: BoardLayout, setPage: (lane: string, page: number) => void, eligible?: ReadonlySet<string>,
) {
  const { groupOf, members, cardsByGroup } = useMemo(() => {
    const groupOf = new Map<string, string>();
    const members = new Map<string, string[]>();
    const cardsByGroup = new Map<string, CardPlacement[]>();
    function add(key: string, group: string) {
      groupOf.set(key, group);
      const list = members.get(group);
      if (list) list.push(key);
      else members.set(group, [key]);
    }
    for (const { seat } of layout.seats) {
      if (!seat.retiring) add(boardSeatKey(seat.id), seatGroup);
    }
    for (const card of layout.cards) {
      const group = card.zone ? boardWellsKey(card.seat) : card.laneKey;
      if (!group) continue;
      add(card.key, group);
      const list = cardsByGroup.get(group);
      if (list) list.push(card);
      else cardsByGroup.set(group, [card]);
    }
    return { groupOf, members, cardsByGroup };
  }, [layout]);
  const [activeByGroup, setActiveByGroup] = useState<ReadonlyMap<string, string>>(() => new Map());
  const focused = useRef<{ node: HTMLButtonElement; group: string }>(undefined);
  const arrivingPage = useRef<{ lane: string; page: number; origin: HTMLButtonElement }>(undefined);

  function firstIn(group: string) {
    const cards = eligible?.size ? cardsByGroup.get(group) : undefined;
    return cards?.find(row => row.card && eligible?.has(row.card.id))?.key ?? members.get(group)?.[0];
  }

  function tabIndex(key: string) {
    const group = groupOf.get(key);
    if (!group) return -1;
    const last = activeByGroup.get(group);
    const current = last && groupOf.get(last) === group ? last : undefined;
    const preferred = firstIn(group);
    const active = current && (!preferred || !eligible?.has(preferred) || eligible.has(current)) ? current : preferred;
    return active === key ? 0 : -1;
  }

  useLayoutEffect(() => {
    const root = field.current;
    const owner = root?.ownerDocument;
    if (!root || !owner) return;
    const active = owner.activeElement;
    const arrival = arrivingPage.current;
    if (arrival) {
      const lane = layout.lanes.find(item => item.key === arrival.lane);
      if (lane?.current === arrival.page) {
        arrivingPage.current = undefined;
        if (active === owner.body || active === arrival.origin) {
          const first = firstIn(arrival.lane);
          if (first) anchors.current.get(first)?.focus({ preventScroll: true });
        }
        return;
      }
      if (!lane || !arrival.origin.isConnected) arrivingPage.current = undefined;
    }
    const last = focused.current;
    if (active !== owner.body || !last || last.node.isConnected) return;
    focused.current = undefined;
    const first = firstIn(last.group);
    (first && anchors.current.get(first) || root).focus({ preventScroll: true });
  }, [anchors, field, layout.lanes, members]);

  function onFocus(event: FocusEvent<HTMLDivElement>) {
    const node = event.target;
    const key = node instanceof HTMLButtonElement ? node.dataset.boardNavKey : undefined;
    const group = key && groupOf.get(key);
    if (!key || !group || !(node instanceof HTMLButtonElement)) {
      focused.current = undefined;
      return;
    }
    focused.current = { node, group };
    setActiveByGroup(previous => previous.get(group) === key ? previous : new Map(previous).set(group, key));
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.defaultPrevented || event.nativeEvent.isComposing || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const button = event.target;
    if (!(button instanceof HTMLButtonElement)) return;
    const key = button.dataset.boardNavKey;
    const group = key && groupOf.get(key);
    if (!group) return;
    const list = members.get(group) ?? [];
    let next: string | undefined;
    switch (event.key) {
      case "Home": next = list[0]; break;
      case "End": next = list.at(-1); break;
      case "PageUp":
      case "PageDown": {
        const lane = layout.lanes.find(item => item.key === group);
        if (!lane || lane.pages <= 1) return;
        event.preventDefault();
        const page = lane.current + (event.key === "PageUp" ? -1 : 1);
        if (page < 0 || page >= lane.pages) return;
        arrivingPage.current = { lane: lane.key, page, origin: button };
        setPage(lane.key, page);
        return;
      }
      case "ArrowLeft":
      case "ArrowRight":
      case "ArrowUp":
      case "ArrowDown":
        next = nearestBoardFocus(center(button), [...anchors.current].flatMap(([id, candidate]) =>
          id !== key && groupOf.has(id) && candidate.getClientRects().length ? [{ id, ...center(candidate) }] : []), event.key);
        break;
      default: return;
    }
    event.preventDefault();
    if (next) anchors.current.get(next)?.focus({ preventScroll: true });
  }

  return { cardsByGroup, tabIndex, onFocus, onKeyDown };
}

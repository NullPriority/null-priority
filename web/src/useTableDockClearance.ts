import {
  type CSSProperties,
  type Dispatch,
  type SetStateAction,
  useEffect,
  useState,
} from "react";
import { asList, asRecord } from "./CardSurface";
import type { ProjectedView } from "./protocol";

type DockRef = Dispatch<SetStateAction<HTMLDivElement | null>>;

function px(value: string): number {
  return Number.parseFloat(value) || 0;
}

function inlineChrome(style: CSSStyleDeclaration): number {
  return px(style.paddingLeft) + px(style.paddingRight) + px(style.borderLeftWidth) + px(style.borderRightWidth);
}

function handContentWidth(panel: HTMLElement, tracks: readonly HTMLElement[]): number | undefined {
  const rowWidths = [];
  for (const track of tracks) {
    const tile = track.querySelector<HTMLElement>(":scope > .card-tile");
    if (!tile) continue;
    // Sample the tile's height-driven width before the current hand column can compress it.
    const preferredWidth = px(getComputedStyle(tile, "::after").width);
    if (!preferredWidth) return undefined;
    const style = getComputedStyle(track);
    const count = Math.max(1, px(style.getPropertyValue("--hand-card-count")));
    rowWidths.push(count * preferredWidth + (count - 1) * px(style.columnGap) + inlineChrome(style));
  }
  const scroll = panel.querySelector<HTMLElement>(".hand-scroll");
  const scrollStyle = scroll ? getComputedStyle(scroll) : undefined;
  const cardsWidth = rowWidths.reduce((total, width) => total + width, 0) + (scrollStyle
    ? inlineChrome(scrollStyle) + Math.max(0, rowWidths.length - 1) * px(scrollStyle.columnGap) : 0);
  const header = panel.querySelector<HTMLElement>(":scope > header");
  const headingWidth = header ? [...header.children].reduce((total, child) => total + child.getBoundingClientRect().width, 0)
    + Math.max(0, header.children.length - 1) * px(getComputedStyle(header).columnGap) : 0;
  return Math.max(cardsWidth, headingWidth) + inlineChrome(getComputedStyle(panel));
}

function writePixels(node: HTMLElement, property: string, value: number | undefined) {
  const formatted = value === undefined ? "" : `${Math.ceil(value)}px`;
  if (node.style.getPropertyValue(property) !== formatted) node.style.setProperty(property, formatted);
}

export function useTableDockClearance(gameId: string, view: ProjectedView | null): [DockRef, CSSProperties | undefined, boolean] {
  const [dock, setDock] = useState<HTMLDivElement | null>(null);
  const [clearance, setClearance] = useState(0);
  const turn = asRecord(view?.state.turn);
  const turnKey = view ? `${gameId}/${turn.seq}/${turn.active}` : "";
  const [turnDock, setTurnDock] = useState({ key: "", hasHand: false });
  if (turnKey && turnDock.key !== turnKey) {
    const seat = view?.principal.split(":").at(-1) ?? "";
    const player = asRecord(asRecord(view?.state.players)[seat]);
    setTurnDock({ key: turnKey, hasHand: asList(player.hand).length > 0 });
  }

  useEffect(() => {
    if (!dock) return undefined;
    const activeDock = dock;
    let frame = 0;
    let observed = new Set<Element>();
    function schedule() {
      if (!frame) frame = requestAnimationFrame(update);
    }
    const observer = new ResizeObserver(schedule);
    function update() {
      frame = 0;
      const hand = activeDock.querySelector<HTMLElement>(":scope > .hand-and-zones > .hand-panel");
      const toolbar = activeDock.querySelector<HTMLElement>(":scope > .table-dock-toolbar");
      const tracks = hand ? [...hand.querySelectorAll<HTMLElement>(".hand-cards")] : [];
      const tiles = tracks.flatMap((track) => [...track.querySelectorAll<HTMLElement>(":scope > .card-tile:first-child")]);
      const regions = [hand, toolbar].filter((node): node is HTMLElement => node !== null);
      const targets = new Set<Element>([activeDock, ...regions, ...tracks, ...tiles]);
      for (const target of observed) if (!targets.has(target)) observer.unobserve(target);
      for (const target of targets) if (!observed.has(target)) observer.observe(target);
      observed = targets;

      const handWidth = hand ? handContentWidth(hand, tracks) : undefined;
      const handHeight = hand?.getBoundingClientRect().height;
      const toolbarHeight = toolbar?.getBoundingClientRect().height;
      const totalHeight = activeDock.getBoundingClientRect().height;
      const maxHeight = px(getComputedStyle(activeDock).maxHeight);
      writePixels(activeDock, "--table-hand-occupied-width", handWidth);
      writePixels(activeDock, "--table-hand-panel-height", handHeight);
      writePixels(activeDock, "--table-local-zones-height", toolbarHeight);
      writePixels(activeDock, "--table-dock-measured-cap", maxHeight || undefined);
      setClearance(Math.ceil(totalHeight + 16));
    }
    const mutations = new MutationObserver((records) => {
      if (records.some(({ target, type }) => type === "childList" && target === dock
        || target instanceof Element && target.matches(
          ".hand-and-zones, .hand-panel, .hand-panel-controls, .hand-scroll, .hand-main-pages, .hand-other-pages, .hand-cards",
        ))) schedule();
    });
    mutations.observe(dock, { childList: true, subtree: true, attributes: true, attributeFilter: ["style"] });
    update();
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      mutations.disconnect();
    };
  }, [dock]);

  const style = clearance > 0
    ? { "--table-dock-clearance": `${clearance}px` } as CSSProperties
    : undefined;
  return [setDock, style, turnDock.hasHand];
}

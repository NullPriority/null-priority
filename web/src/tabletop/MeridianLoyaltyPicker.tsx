import { useEffectEvent, useLayoutEffect, useRef } from "react";
import { asRecord, cardName } from "../CardSurface";
import { LoyaltyIcon, loyaltyRule, ManaText, type LoyaltyCost } from "../ManaText";
import type { JsonValue, LegalAction } from "../generated/protocol";
import type { ProjectedView } from "../protocol";
import { AbilityResources } from "./AbilitySummary";
import { activationText, activationCosts } from "../tablePresentation";
import { visibleCardRules } from "../table/inspection/visibleCardRules";

type Row = { price: string; effect: string; loyalty?: LoyaltyCost; action?: LegalAction };

function printedRows(card: JsonValue, view: ProjectedView): Row[] {
  const value = asRecord(card);
  if (value.fd || value.n === "?") return [];
  const definition = view.definitions[String(value.cid ?? "")];
  const { oracle, display } = visibleCardRules(value, definition);
  const live = display.text_mode === "override" ? display.text : display.text_mode ? undefined : oracle;
  if (typeof live !== "string" || !live.trim()) return [];
  const lines = live.split(/\r?\n| \/ /).map(line => line.trim());
  const rows: Row[] = [];
  for (const [index, line] of lines.entries()) {
    const loyalty = loyaltyRule(line);
    if (loyalty) {
      rows.push({ loyalty: loyalty.cost, price: "", effect: loyalty.text });
      continue;
    }
    const match = /^(?:[^{}:]+ — )?([^:]+):\s+(.+)$/.exec(line);
    if (!match || !/^(?:\{|Pay |Sacrifice |Remove |Discard |Exile |Tap |Return |Put |Mill |[Ll]evel up )/.test(match[1])) continue;
    const level = /^Level \d+$/i.test(match[2]) && lines[index + 1];
    rows.push({ price: match[1], effect: level ? match[2] + " · " + level : match[2] });
  }
  return rows;
}

export function hasAbilityMenu(card: JsonValue, view: ProjectedView) {
  return printedRows(card, view).length > 1;
}

export function canPreviewAbilities(card: JsonValue, view: ProjectedView) {
  return printedRows(card, view).some(row => row.loyalty !== undefined || !/^Add (?:\{|one mana)/.test(row.effect));
}

// Printed text is only a preview. Never fabricate a command or substitute a
// same-cost ability. Use the current scoped offer for both price and effect.
function rowsFor(card: JsonValue, view: ProjectedView, actions: readonly LegalAction[]) {
  const name = cardName(card);
  const offers: Row[] = actions.map(action => {
    const price = asRecord(action.cost_summary as JsonValue | undefined);
    const loyalty = price.loyalty_x ? "-X" : typeof price.loyalty === "number" ? price.loyalty : undefined;
    const { effect } = activationText(action, name);
    const cost = activationCosts(action).filter(item => loyalty === undefined || !item.endsWith(" loyalty"))
      .map(item => item === "Tap this card" ? "{T}" : item).join(" · ").replace(/\} · \{/g, "}{");
    return { price: cost, effect, loyalty, action };
  });
  const printed = printedRows(card, view);
  const rows: Row[] = [];
  for (const hint of printed) {
    const found = offers.findIndex(row => row.loyalty === hint.loyalty && (row.effect === hint.effect
      || (/^Level \d+$/i.test(row.effect) && hint.effect.startsWith(row.effect + " · "))));
    if (found >= 0) {
      const row = offers.splice(found, 1)[0];
      rows.push({ ...row, effect: hint.effect });
    } else {
      rows.push(hint);
    }
  }
  return [...rows, ...offers];
}

// A manual popover escapes the scrolling action dock without trapping the board.
// Keep compact layouts and sources hidden inside a group in their original dock.
function useAbilityAnchor(panel: React.RefObject<HTMLDivElement | null>, ref: string, close: () => void) {
  const dismiss = useEffectEvent(close);
  useLayoutEffect(() => {
    const node = panel.current!;
    const field = document.querySelector("#meridian-battlefield");
    if (!field) return;
    const selector = '[data-scene-key][data-card-ref="' + CSS.escape(ref) + '"]:not([data-zone-well])';
    const anchor = () => field.querySelector(selector);
    const place = () => {
      const rect = anchor()?.getBoundingClientRect();
      if (!rect?.width || !rect.height || field.closest("[data-compact-table]")) {
        if (node.matches(":popover-open")) node.hidePopover();
        node.removeAttribute("popover");
        delete node.dataset.placement;
        node.style.removeProperty("left");
        node.style.removeProperty("top");
        return;
      }
      const gap = 12;
      const rail = document.querySelector("[data-meridian-rail]")?.getBoundingClientRect();
      const rightEdge = rail?.width ? rail.left : innerWidth;
      const fitsLeft = rect.left >= 352 + 2 * gap;
      node.dataset.placement = fitsLeft && rect.right + 352 + 2 * gap > rightEdge ? "left" : "right";
      if (!node.matches(":popover-open")) {
        node.popover = "manual";
        node.showPopover();
      }
      const x = node.dataset.placement === "right" ? rect.right + gap : rect.left - gap - node.offsetWidth;
      const y = rect.top + (rect.height - node.offsetHeight) / 2;
      node.style.left = Math.round(Math.max(gap, Math.min(x, innerWidth - gap - node.offsetWidth))) + "px";
      node.style.top = Math.round(Math.max(gap, Math.min(y, innerHeight - gap - node.offsetHeight))) + "px";
    };
    const outside = (event: PointerEvent) => {
      if (!node.dataset.placement || event.composedPath().includes(node)) return;
      const box = anchor()?.getBoundingClientRect();
      // WebGL clicks hit the canvas, not the accessible card button.
      if (box && event.clientX >= box.left && event.clientX <= box.right &&
          event.clientY >= box.top && event.clientY <= box.bottom && field.contains(event.target as Node)) return;
      dismiss();
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || !node.dataset.placement || document.querySelector(":modal")) return;
      event.preventDefault();
      event.stopPropagation();
      dismiss();
    };
    place();
    const resize = new ResizeObserver(place);
    resize.observe(field);
    resize.observe(node);
    const changes = new MutationObserver(place);
    changes.observe(field, { subtree: true, childList: true, attributes: true, attributeFilter: ["style", "data-card-ref"] });
    window.addEventListener("resize", place);
    document.addEventListener("pointerdown", outside, true);
    document.addEventListener("keydown", escape, true);
    return () => {
      resize.disconnect();
      changes.disconnect();
      window.removeEventListener("resize", place);
      document.removeEventListener("pointerdown", outside, true);
      document.removeEventListener("keydown", escape, true);
    };
  }, [ref, panel]);
}

export function PermanentAbilities({ card, view, actions, choose, close, waiting }: {
  card: JsonValue;
  view: ProjectedView;
  actions: readonly LegalAction[];
  choose: (action: LegalAction, button: HTMLButtonElement) => void;
  close: () => void;
  waiting: boolean;
}) {
  const panel = useRef<HTMLDivElement>(null);
  const name = cardName(card);
  const currentLoyalty = asRecord(asRecord(card).ctr).loyalty;
  const rows = rowsFor(card, view, actions);
  useAbilityAnchor(panel, String(asRecord(card).id), close);
  const walker = typeof currentLoyalty === "number" || rows.some(row => row.loyalty !== undefined);
  useLayoutEffect(() => {
    const prior = document.activeElement;
    const node = panel.current;
    node?.focus({ preventScroll: true });
    return () => {
      if (prior instanceof HTMLElement && prior.isConnected && node?.contains(document.activeElement)) {
        prior.focus({ preventScroll: true });
      }
    };
  }, [name]);
  return <div ref={panel} role="dialog" tabIndex={-1} data-ability="picker"
    aria-label={name + (walker ? " loyalty abilities" : " abilities")}
    onKeyDown={event => { if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); close(); } }}>
    <header>
      <h2>{name}</h2>
      <AbilityResources source={card} actions={actions} view={view} />
      <div className="ability-window">
        <span role="status" data-ready={actions.length > 0 || undefined}>
          {waiting ? "Will hold when available" : actions.length ? "Priority held" : "No ability available"}
        </span>
        {rows.length > 1 && <span>{rows.length} abilities</span>}
      </div>
    </header>
    <div className="ability-options">
      {rows.map(({ price, effect, loyalty, action }, index) => {
        const long = price.replace(/\{[^{}]+\}|[, ]/g, "").length > 0 || price.length > 12;
        const reason = action ? undefined : waiting ? "Waiting for priority"
          : typeof loyalty === "number" && typeof currentLoyalty === "number" && loyalty < -currentLoyalty ? "Not enough loyalty"
          : price.includes("{T}") && asRecord(card).tap ? "Already tapped"
          : "Unavailable this window";
        return <button type="button" key={action?.id ?? "preview-" + index} data-long-cost={long || undefined}
          disabled={!action} onClick={event => { if (action) choose(action, event.currentTarget); }}>
          {loyalty !== undefined && <LoyaltyIcon value={loyalty} />}
          {price && <ManaText text={price} className="ability-row-cost" />}
          <span><ManaText text={effect} className="ability-row-effect" />
            {reason && <small className="ability-unavailable">{reason}</small>}
          </span>
        </button>;
      })}
    </div>
    <button type="button" className="secondary-button" onClick={close}>Cancel</button>
  </div>;
}

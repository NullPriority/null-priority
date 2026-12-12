import { useLayoutEffect, useRef } from "react";
import { SeatLabel } from "./SeatLabel";
import type { CombatLink } from "./combatPresentation";
import "./companion-links.css";

export type CompanionLink = {
  kind: "attack" | "block" | "target";
  from: string;
  to: string;
  fromDetached: boolean;
  count: number;
  selected: string[];
};

export function companionLinks(detached: ReadonlySet<string>, seats: ReadonlyMap<string, string>,
  combat: readonly CombatLink[], draftingSeat: string, targets: readonly string[]): CompanionLink[] {
  const links: CompanionLink[] = [];
  function add(kind: CompanionLink["kind"], from: string | undefined, to: string | undefined, selected?: string) {
    if (!from || !to || detached.has(from) === detached.has(to)) return;
    let line = links.find(row => row.kind === kind && row.from === from && row.to === to);
    if (!line) {
      line = { kind, from, to, fromDetached: detached.has(from), count: 0, selected: [] };
      links.push(line);
    }
    line.count++;
    if (selected) line.selected.push(selected);
  }
  for (const link of combat) add(link.kind, seats.get(link.from), seats.get(link.to));
  // A private source never enters the other document. Only its pilot and
  // selected public destinations on a detached board have a role there.
  if (draftingSeat) for (const target of new Set(targets)) {
    const seat = seats.get(target);
    if (seat && detached.has(seat)) add("target", draftingSeat, seat, target);
  }
  return links;
}

export function markerId(link: CompanionLink) {
  return [link.kind, link.from, link.to].join("-");
}

const titles = { attack: "Attack", block: "Block", target: "Target" };

export function CompanionMarkers({ links, other, remote = false }: {
  links: readonly CompanionLink[]; other: Window | null; remote?: boolean;
}) {
  const strip = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const group = strip.current;
    if (remote || !group) return;
    const field = group.ownerDocument.querySelector('[data-testid="meridian-field"]');
    if (!field) return;
    const place = () => {
      const bounds = field.getBoundingClientRect();
      group.style.left = (bounds.left + bounds.width * .53) + "px";
      group.style.top = (bounds.top + 4) + "px";
      group.style.maxWidth = (bounds.width * .55) + "px";
    };
    place();
    const sizes = new ResizeObserver(place);
    sizes.observe(field);
    window.addEventListener("resize", place);
    return () => {
      sizes.disconnect();
      window.removeEventListener("resize", place);
    };
  }, [remote]);
  if (!links.length) return null;
  const destination = remote ? "main table" : "opponent boards";
  return <div ref={strip} className="companion-links" data-on-boards={remote || undefined}
    role="group" aria-label="Links between windows">
    {links.map(link => {
      const title = titles[link.kind];
      const suffix = link.count > 1 ? " ×" + link.count : "";
      const label = title + " from seat " + link.from + " to seat " + link.to + suffix + ". Focus " + destination;
      return <button type="button" key={markerId(link)} data-window-link={markerId(link)}
        data-link-kind={link.kind} aria-label={label} title={label}
        onClick={() => { if (other && !other.closed) other.focus(); }}>
        <span>{title}</span> {link.from} → {link.to}{suffix} ↗
      </button>;
    })}
  </div>;
}

export function CompanionHeader({ seats, links }: { seats: string[]; links: readonly CompanionLink[] }) {
  return <header className="detached-header">
    <strong>Opponent boards</strong>
    {links.some(link => link.kind === "target") ? <span role="status">Confirm on main table</span>
      : <span>Inspect cards and select targets here. Confirm actions on the main table.</span>}
    <div className="detached-seat-links" aria-label="Seats on the main table">
      {seats.map(seat => <span key={seat} data-seat-anchor={seat}><SeatLabel seat={seat} /></span>)}
    </div>
  </header>;
}

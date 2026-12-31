import { useLayoutEffect, useState, type CSSProperties, type RefObject } from "react";
import { meridianCardBackImage } from "./cardBack";
import { attachmentFan } from "./scene/attachmentFan";
import type { BoardLayout, CardPlacement, Rect, SceneCard, Size } from "./scene/boardLayout";

type Field = RefObject<HTMLDivElement | null>;
type Inspect = (ref: string, anchor: HTMLButtonElement, entered: boolean) => void;
type SpreadProps = {
  row: CardPlacement;
  cards: readonly SceneCard[];
  eligible?: ReadonlySet<string>;
  inspect?: Inspect;
  pick: (card: SceneCard) => void;
};

function contains(box: DOMRect, x: number, y: number) {
  return x >= box.left - 12 && x <= box.right + 12 && y >= box.top - 10 && y <= box.bottom + 10;
}

export function useAttachmentFan(layout: BoardLayout, hovered: string | undefined, field: Field, enabled: boolean) {
  const [held, hold] = useState<string>();
  const piles = layout.cards.filter(row => row.relation?.placement === "side" && !row.transferLift
    && (row.stack?.length ?? 0) > 1);
  const pointed = piles.find(row => row.key === hovered || row.relation!.host === hovered)?.key;
  const active = enabled ? piles.find(row => row.key === held) : undefined;

  useLayoutEffect(() => {
    if (!enabled) { hold(undefined); return; }
    if (!pointed || !hovered || !window.matchMedia("(hover: hover)").matches) return;
    const target = field.current?.querySelector('[data-scene-key="' + CSS.escape(hovered) + '"]');
    if (target?.matches(":focus-visible")) return;
    hold(pointed);
  }, [enabled, field, pointed, hovered]);

  useLayoutEffect(() => {
    const root = field.current;
    const win = root?.ownerDocument.defaultView;
    if (!root || !active || !win) { hold(undefined); return; }
    const host = root.querySelector('[data-scene-key="' + CSS.escape(active.relation!.host) + '"]');
    const pile = root.querySelector('[data-scene-key="' + CSS.escape(active.key) + '"]');
    const fan = root.querySelector("[data-attachment-fan]");
    if (!host || !pile || !fan) { hold(undefined); return; }
    // The raycast leaves the mesh when the cursor crosses the gap. Keep the
    // entire path to the buttons alive, including the card's pre-lift bounds.
    const origin = pile.getBoundingClientRect();
    const leave = () => hold(undefined);
    const move = (event: PointerEvent) => {
      if (event.pointerType !== "touch" && [host, pile, fan].some(node =>
        contains(node.getBoundingClientRect(), event.clientX, event.clientY))) return;
      if (!contains(origin, event.clientX, event.clientY)) leave();
    };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") leave(); };
    win.addEventListener("pointermove", move, true);
    win.addEventListener("blur", leave);
    win.addEventListener("keydown", escape);
    root.addEventListener("pointerleave", leave);
    return () => {
      win.removeEventListener("pointermove", move, true);
      win.removeEventListener("blur", leave);
      win.removeEventListener("keydown", escape);
      root.removeEventListener("pointerleave", leave);
    };
  }, [field, active?.key]);
  return { active, dismiss: () => hold(undefined) };
}

export function AttachmentCards({ row, cards, eligible, inspect, pick }: SpreadProps) {
  return <div data-attachment-grid="">
    {cards.map((card, i) => {
      const name = card.faceDown ? "Face-down card" : card.name;
      const back = meridianCardBackImage();
      const available = eligible?.has(card.id);
      return <button key={card.id} type="button" data-attachment-select={card.id}
        aria-label={name} aria-description={"Attached to " + row.relation!.hostName}
        data-eligible-target={available || undefined} data-playable={card.playable || undefined}
        style={{ "--order": Math.min(i, 8) } as CSSProperties}
        onFocus={event => inspect?.(card.id, event.currentTarget, true)}
        onBlur={event => inspect?.(card.id, event.currentTarget, false)}
        onMouseEnter={event => inspect?.(card.id, event.currentTarget, true)}
        onMouseLeave={event => inspect?.(card.id, event.currentTarget, false)}
        onClick={event => {
          inspect?.(card.id, event.currentTarget, false);
          pick(card);
        }}>
        <img src={card.faceDown ? back : card.art || back} alt="" draggable={false}
          onError={event => { if (event.currentTarget.getAttribute("src") !== back) event.currentTarget.src = back; }} />
        <span>{name}</span>
      </button>;
    })}
  </div>;
}

export function AttachmentFan({ size, host, pile, animate, ...props }: SpreadProps & {
  size: Size; host: Rect; pile: Rect; animate: boolean;
}) {
  const { columns, fromRight, ...box } = attachmentFan(size, host, pile, props.cards.length);
  return <section data-attachment-fan="" data-fan-occluder="" data-animate={animate || undefined}
    aria-label={"Attached to " + props.row.relation!.hostName}
    style={{ ...box, "--columns": columns, "--origin": fromRight ? "right" : "left" } as CSSProperties}>
    <header>Attached to <bdi>{props.row.relation!.hostName}</bdi></header>
    <AttachmentCards {...props} />
  </section>;
}

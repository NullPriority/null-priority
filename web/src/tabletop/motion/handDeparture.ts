import { Component, type RefObject } from "react";
import { handReflowTiming } from "./fanTravel.ts";

export type HandPose = { rect: DOMRect; angle: number; src?: string };
type Change = {
  removed: Map<string, HandPose>;
  survivors: Map<string, HandPose>;
  departures: number;
};

const changes = new WeakMap<HTMLElement, Change>();

function rotation(node: Element) {
  const transform = getComputedStyle(node).transform;
  if (transform === "none") return 0;
  const matrix = new DOMMatrixReadOnly(transform);
  return Math.atan2(matrix.b, matrix.a);
}

// The viewport box includes the corners swept by the fan's rotation.
// Recover the unrotated print around its actual centre, including lift,
// drag, an interrupted CSS transition and a previous wrapper reflow.
export function measureHandFace(node: HTMLElement): HandPose | undefined {
  const box = node.getBoundingClientRect();
  if (!box.width || !box.height || !node.parentElement) return;
  const radians = rotation(node) + rotation(node.parentElement);
  const c = Math.abs(Math.cos(radians)), s = Math.abs(Math.sin(radians));
  // Fan angles stay within ±14 degrees.
  const width = (c * box.width - s * box.height) / (c*c - s*s);
  const height = (c * box.height - s * box.width) / (c*c - s*s);
  if (!(width > 0 && height > 0)) return;
  const image = node.querySelector("img");
  return {
    src: image?.naturalWidth ? image.currentSrc || image.src : undefined,
    rect: new DOMRect(box.left + (box.width - width)/2, box.top + (box.height - height)/2, width, height),
    angle: radians * 180 / Math.PI,
  };
}

type Props = { field: RefObject<HTMLElement | null>; entries: readonly { id: string }[] };

// React runs this lifecycle before *any* DOM mutations. Layout cleanup on a
// parent can already be too late for a removed child or a changed rail.
export class HandSnapshot extends Component<Props, {}, Change | null> {
  getSnapshotBeforeUpdate(previous: Props): Change | null {
    const field = this.props.field.current;
    if (!field || previous.entries === this.props.entries) return null;
    const next = new Set(this.props.entries.map(entry => entry.id));
    const departures = previous.entries.filter(entry => !next.has(entry.id)).length;
    if (!departures) return null;
    const removed = new Map<string, HandPose>(), survivors = new Map<string, HandPose>();
    for (const node of field.querySelectorAll<HTMLElement>("[data-fan-face]")) {
      const id = node.dataset.fanFace;
      const pose = measureHandFace(node);
      if (id && pose) (next.has(id) ? survivors : removed).set(id, pose);
    }
    return { removed, survivors, departures };
  }

  componentDidUpdate(_props: Props, _state: {}, change?: Change | null) {
    const field = this.props.field.current;
    if (!field || !change) return;
    changes.set(field, change);
    // Only layout effects in this commit can claim a departure. Retain no
    // source elements or private references for a subsequent frame.
    queueMicrotask(() => {
      if (changes.get(field) === change) changes.delete(field);
    });
  }

  render() { return null; }
}

export function handDeparture(root: HTMLElement, ref: string) {
  const field = root.querySelector<HTMLElement>("[data-live-hand]");
  return field ? changes.get(field)?.removed.get(ref) : undefined;
}

export function reflowHand(field: HTMLElement) {
  const change = changes.get(field);
  if (!change?.survivors.size) return;
  const moving = [];
  for (const face of field.querySelectorAll<HTMLElement>("[data-fan-face]")) {
    const before = change.survivors.get(face.dataset.fanFace!);
    const surface = face.parentElement;
    if (!before || !surface?.animate) continue;
    surface.getAnimations().forEach(animation => animation.cancel());
    // Resolve the underlying slot first. Otherwise its shoulder/hover
    // transition runs during the hold, sliding the card out of place.
    for (const animation of face.getAnimations()) {
      if ("transitionProperty" in animation && animation.transitionProperty === "transform") animation.finish();
    }
    moving.push({ before, surface, face });
  }
  const moved = new Set(change.survivors.keys());
  change.survivors.clear();
  for (const { before, surface, face } of moving) {
    const after = measureHandFace(face);
    if (!after) continue;
    const box = surface.getBoundingClientRect();
    const x = after.rect.left + after.rect.width/2, y = after.rect.top + after.rect.height/2;
    const dx = before.rect.left + before.rect.width/2 - x, dy = before.rect.top + before.rect.height/2 - y;
    const transformOrigin = (x - box.left) + "px " + (y - box.top) + "px";
    surface.animate([
      { transformOrigin, translate: dx + "px " + dy + "px",
        transform: "rotate(" + (before.angle - after.angle) + "deg) scale(" + before.rect.width / after.rect.width + ")" },
      { transformOrigin, translate: "0px 0px", transform: "rotate(0deg) scale(1)" },
    ], { id: "hand-reflow", ...handReflowTiming(change.departures) });
  }
  return moved;
}

import styles from "./zoneMotion.module.css";
import { waitForPrint } from "./zoneMotion/printReady";

export type DrawIdentity = { ref: string; name: string; cid?: string; index: number; edition: string };
type DrawFace = DrawIdentity & { node: HTMLElement; original?: string; art?: string; open: boolean; delay: number; plane?: string };

// The face is nested inside an animating reflow wrapper. Its bounding box
// during the commit also includes that translation and the rotated corners.
// Use the final fan pose instead, anchored on the stationary hit target.
export function dock(node: HTMLElement, fallback: DOMRect) {
  const slot = node.closest<HTMLElement>("[data-fan-entry]");
  if (!slot) return { rect: fallback, angle: 0 };
  const value = (name: string) => parseFloat(slot.style.getPropertyValue("--" + name));
  const anchor = slot.getBoundingClientRect();
  const w = value("face-width") * value("scale");
  const h = value("face-height") * value("scale");
  const x = anchor.left + value("face-x") + value("shift-x") - w / 2;
  const y = anchor.top + value("face-y") + value("shift-y");
  return { rect: new DOMRect(x, y, w, h), angle: value("angle") };
}

function deal(from: DOMRect, to: DOMRect, root: DOMRect, face: Pick<DrawFace, "plane" | "open">, reverse: boolean, angle: number, concealed = false) {
  // Equal transforms on the two faces keep their edges registered as the
  // sleeve clears the library, rolls over its long edge and joins the fan.
  const plane = face.plane ? new DOMMatrixReadOnly(face.plane) : undefined;
  return [0, .14, .32, .49, .68, .84, 1].map(t => {
    const u = concealed ? t*t*(3-2*t) : 1 - (1 - t) ** 1.72;
    const lift = Math.sin(Math.PI * t);
    const width = (from.width + u * (to.width - from.width)) * (1 + lift * .12);
    const height = (from.height + u * (to.height - from.height)) * (1 + lift * .12);
    const x = from.x + u * (to.x - from.x) - root.x - width * lift * .06;
    const arc = concealed && (from.y + to.y)/2 < root.y + root.height*.36 ? -.66 : .93;
    const y = from.y + u * (to.y - from.y) - root.y - lift * from.height * arc;
    const p = Math.max(0, Math.min(1, (t - .09) / .69));
    const turn = concealed ? lift * 26 : face.open ? 180 : p * p * (3 - 2 * p) * 180;
    const s = Math.max(0, 1 - t * 2.8);
    const takeoff = plane ? " matrix3d(" + [
      1+(plane.m11-1)*s,0,0,0, plane.m21*s,1+(plane.m22-1)*s,0,plane.m24*s, 0,0,1,0, plane.m41*s,0,0,1,
    ].join(",") + ")" : "";
    return { offset:t, width:width+"px", height:height+"px",
      transformOrigin:"0 0", transform:"translate("+x+"px,"+y+"px)"+takeoff+
        " translate(50%,0) rotateZ("+(angle*u-8*lift)+"deg) translate(0,50%) perspective("+Math.max(640, height*2.4)+
        "px) rotateY("+(turn + (reverse ? 180 : 0))+"deg) translate(-50%,-50%)" };
  });
}

export function animateDraw(root: HTMLElement, layer: HTMLElement, from: DOMRect, to: DOMRect,
  sleeve: string, count: number, face: DrawFace) {
  const bounds = root.getBoundingClientRect();
  const image = root.ownerDocument.createElement("img");
  image.alt = "";
  image.decoding = "sync";
  image.src = sleeve;
  image.className = styles.card;
  image.dataset.zoneCue = "draw";
  image.dataset.zoneCueCount = String(count);
  layer.append(image);
  const timing = { duration: 445, delay: face.delay, fill: "both" as const };
  image.style.backfaceVisibility = "hidden";
  const front = root.ownerDocument.createElement("span");
  front.className = styles.card + " " + styles.dealt;
  front.dataset.drawFace = face.open ? "visible" : "flip";
  front.textContent = face.name;
  const art = root.ownerDocument.createElement("img");
  if (face.art) {
    art.alt = "";
    art.decoding = "sync";
    art.onerror = () => { art.style.visibility = "hidden"; };
    art.src = face.art;
    front.append(art);
  }
  layer.append(front);
  const frames = (reverse: boolean) => {
    const target = dock(face.node, to);
    return deal(from, target.rect, bounds, face, reverse, target.angle);
  };
  const animation = image.animate(frames(false), timing);
  const flip = front.animate(frames(true), timing);
  let cancel: (() => void) | undefined;
  if (face.art && !(art.complete && art.naturalWidth)) {
    // Leave the sleeve on top until we can show the actual face. The
    // ordinary hand preview can also be ready before the large version.
    animation.pause();
    flip.pause();
    front.style.visibility = "hidden";
    cancel = waitForPrint(art, ok => {
      if (!ok) {
        const preview = [...face.node.querySelectorAll("img")].find(i => i.complete && i.naturalWidth);
        if (preview) { art.src = preview.src; art.style.removeProperty("visibility"); }
        else art.remove(); // The accessible title remains available.
      }
      front.style.removeProperty("visibility");
      flip.play();
      animation.play();
    }, 1200);
  }
  // A newly available command/zone offer can remeasure the fan one
  // layout pass after the draw starts. Follow that pose without restarting.
  const track = new MutationObserver(() => {
    (animation.effect as KeyframeEffect).setKeyframes(frames(false));
    (flip.effect as KeyframeEffect).setKeyframes(frames(true));
  });
  const slot = face.node.closest("[data-fan-entry]");
  if (slot) track.observe(slot, { attributes: true, attributeFilter: ["style"] });
  const { ref, original, name, cid, index, edition } = face;
  return { image, animation, bounds, front, hand: [face.node], draw: { ref, front: art, original, name, cid, index, edition },
    dispose() { cancel?.(); track.disconnect(); flip.cancel(); front.remove(); } };
}

// This is a count illustration. No hidden hand position or card identity
// is needed. Stagger new backs into the centre of the public fan.
export function dealSleeve(root: HTMLElement, layer: HTMLElement, well: HTMLElement, fan: {rect: DOMRect; sleeve: string},
  seat: string, count: number, index: number) {
  const bounds = root.getBoundingClientRect();
  const image = root.ownerDocument.createElement("img");
  image.alt = "";
  image.src = fan.sleeve;
  image.className = styles.card;
  image.dataset.drawSleeve = seat;
  const backs = root.querySelectorAll<HTMLElement>("[data-seat='" + CSS.escape(seat) + "'] [data-opponent-hand] img");
  const total = Number(backs[0]?.closest<HTMLElement>("[data-opponent-hand]")?.dataset.opponentHand);
  const node = backs[total - count + index];
  if (node) node.dataset.dealing = "true";
  layer.append(image);
  const frames = deal(well.getBoundingClientRect(), fan.rect, bounds,
    { open: false, plane: well.dataset.libraryPlane }, false, 0, true);
  const animation = image.animate(frames, { duration: 445, delay: index * 68, fill: "both" });
  return { image, animation, bounds, concealed: { seat, total, sleeve: fan.sleeve }, hand: node ? [node] : [] };
}

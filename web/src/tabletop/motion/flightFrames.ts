import { landContact, releaseDuration, spellContact } from "./cardTravel.ts";

// Animate a full print with compositor transforms. Width and height stay
// fixed through flight, including the impact frame and settling bounce.
function pose(x: number, y: number, w: number, h: number, pitch = 0, bank = 0, roll = 0) {
  return { x, y, w, h, pitch, bank, roll };
}

function between(a: number, b: number, t: number) { return a + (b - a) * t; }

export type Launch = DOMRect & { angle?: number };

export function flightFrames(from: Launch, to: DOMRect, tapped: boolean, kind: "cast" | "approach" | "land" | "resolve" | "turn", landscape = false) {
  const x = from.left + from.width / 2 - to.left - to.width / 2;
  const y = from.top + from.height / 2 - to.top - to.height / 2;
  const w = tapped || landscape ? to.height : to.width, h = tapped || landscape ? to.width : to.height;
  const start = from.width / w;
  const lift = Math.min(185, Math.max(h * .53, from.height * .27));
  const sign = x > 0 ? 1 : -1, aim = landscape ? 90 : tapped ? -90 : 0;
  const frame = (offset: number, p: ReturnType<typeof pose>, elevation: number, easing = "linear"): Keyframe => ({
    offset, easing,
    transform: "translate3d(" + p.x + "px," + p.y + "px,0) perspective(" + Math.round(h * 6)
      + "px) rotateX(" + p.pitch + "deg) rotateY(" + p.bank + "deg) rotateZ(" + p.roll
      + "deg) scale(" + p.w + "," + p.h + ")",
    boxShadow: "0 " + (2 + elevation * h * .13) + "px " + (4 + elevation * h * .115)
      + "px rgba(0,0,0,.62),0 0 " + elevation * h * .06 + "px rgba(255,210,136,.52)",
  });
  const initial = pose(x, y, start, from.height / h, 0, 0, from.angle);
  if (kind === "turn") {
    const initialWidth = (tapped ? from.width : from.height) / w;
    const initialHeight = (tapped ? from.height : from.width) / h;
    return [
      frame(0, pose(x, y, initialWidth, initialHeight, 0, 0, tapped ? 0 : -90), 0, "ease-in"),
      frame(.49, pose(x * .5, y * .5 - h * .22, (initialWidth + 1) * .54, (initialHeight + 1) * .54,
        -6, 7 * sign, -45), .8, "ease-out"),
      frame(1, pose(0, 0, 1, 1, 0, 0, aim), 0),
    ];
  }
  if (kind === "approach") {
    // Interpolate the pose along one arc. The last sample is the launch
    // position of the physical slab, without a settling bounce or overshoot.
    return Array.from({ length: 15 }, (_, index) => {
      const t = index / 14, u = t*t*(3 - 2*t);
      const air = 4*u*(1-u);
      const lean = (from.angle ?? 0)*(1-u) - 5*sign*air;
      const k = 1 + air*.12;
      return frame(t, pose(x*(1-u), y*(1-u) - lift*.35*air, between(start, 1, u)*k,
        between(from.height/h, 1, u)*k, -11*air, -8*sign*air, lean), .3 + .48*u + air*.4);
    });
  }
  if (kind === "cast") return [
    frame(0, initial, .18, "cubic-bezier(.18,.6,.47,1)"),
    frame(.31, pose(x * .75, y * .67 - lift * .35, between(start, 1.15, .66), between(start, 1.15, .66),
      -16, -14 * sign, -6 * sign), .82, "cubic-bezier(.24,.16,.24,1)"),
    frame(.78, pose(x * -.017, -h * .041, 1.035, 1.035, 5, 3 * sign, 1.8 * sign), 1, "ease-out"),
    frame(1, pose(0, 0, 1, 1), .78),
  ];
  const contact = kind === "land" ? landContact : spellContact;
  const hit = contact / (contact + releaseDuration);
  const rise = kind === "land" ? .51 : .28;
  const held = between(start, 1.26, rise);
  const over = kind === "land" ? .54 : .80;
  return [
    frame(0, initial, .58, "cubic-bezier(.18,.57,.52,1)"),
    frame(hit * .37, pose(x * (1 - rise), y * (1 - rise) - lift * over, held, held, -11, 15 * sign,
      sign * 6 + aim * .16), 1, "cubic-bezier(.36,0,.72,.58)"),
    frame(hit * .7, pose(x * .017, y * .017 - lift * .84, 1.39, 1.39, 14, -6 * sign,
      aim * .92 - sign * 2), 1.12, "cubic-bezier(.18,.24,.55,1)"),
    frame(hit * .79, pose(0, -lift * .81, 1.35, 1.35, 13, -4 * sign,
      aim - sign), 1.1, "cubic-bezier(.48,.02,.86,.43)"),
    frame(hit, pose(0, 0, 1.026, .95, 0, 0, aim), .02, "cubic-bezier(.1,.74,.36,1)"),
    frame(hit + (1 - hit) * .39, pose(0, -h * .051, 1.039, 1.039, -3, 0, aim + sign * .85), .14, "ease-in"),
    frame(1, pose(0, 0, 1, 1, 0, 0, aim), 0),
  ];
}

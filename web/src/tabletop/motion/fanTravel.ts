// Only the public fan centre and sleeve are retained. The departing card
// has no relationship to any particular back or hidden position in the fan.
export type Fan = { rect: DOMRect; sleeve: string };

export function captureFans(root: HTMLElement) {
  const result = new Map<string, Fan>();
  for (const fan of root.querySelectorAll<HTMLElement>("[data-opponent-hand]")) {
    const seat = fan.closest<HTMLElement>("[data-seat]")?.dataset.seat;
    const back = fan.querySelector("img");
    const box = back?.parentElement?.getBoundingClientRect();
    if (!seat || !back?.src || !box?.width || !box.height || !back.offsetWidth) continue;
    result.set(seat, { sleeve: back.currentSrc || back.src, rect: new DOMRect(
      box.left + (box.width - back.offsetWidth) / 2, box.top + (box.height - back.offsetHeight) / 2,
      back.offsetWidth, back.offsetHeight,
    ) });
  }
  return result;
}

// Animate around a stable, unrotated box so even an early resolution
// inherits a real position instead of a zero-width edge-on rectangle.
export function revealFromFan(node: HTMLElement, fan: Fan, dest: DOMRect, duration: number) {
  const front = node.querySelector("img")!;
  const back = node.ownerDocument.createElement("span");
  back.style.backgroundImage = "url(" + JSON.stringify(fan.sleeve) + ")";
  back.setAttribute("aria-hidden", "true");
  back.dataset.fanSleeve = "";
  node.append(back);
  node.dataset.fromFan = "";
  const r = fan.rect;
  const dx = r.left + r.width / 2 - dest.left - dest.width / 2;
  const dy = r.top + r.height / 2 - dest.top - dest.height / 2;
  const sign = dx > 0 ? -1 : 1;
  const start = Math.max(.025, r.width / dest.width);
  const move = (left: number, top: number, scale: number, angle: number) =>
    "translate(" + left + "px," + top + "px) rotate(" + angle * sign + "deg) scale(" + scale + ")";
  const travel = node.animate([
    { transform: move(dx, dy, start, 0), offset: 0, easing: "cubic-bezier(.22,.36,.5,.78)" },
    { transform: move(dx*.69, dy*.74 - dest.height*.08, .58 + .42*start, -8), offset: .29 },
    { transform: move(dx*.12, dy*.16 - dest.height*.085, 1.07, 4), offset: .69, easing: "ease-out" },
    { transform: move(0, 0, 1, 0), offset: 1 },
  ], {duration, fill: "both"});
  const turn = (offset: number) => [0, .19, .45, .72, 1].map((at, i) => ({
    offset: at,
    transform: "perspective(" + Math.round(dest.height*4) + "px) rotateY(" +
      (offset + [0, 7, 90, 176, 180][i]) * sign + "deg)",
  }));
  const reverse = back.animate(turn(0), {duration, fill:"both"});
  const face = front.animate(turn(-180), {duration, fill:"both"});
  function settle() {
    reverse.cancel();
    face.cancel();
    back.remove();
    if (!node.querySelector("[data-fan-sleeve]")) delete node.dataset.fromFan;
  }
  void travel.finished.then(settle, settle);
  return travel;
}

export type Bounds = { left: number; top: number; right: number; bottom: number; stackRow?: boolean; portrait?: boolean; fieldCard?: boolean; floatingSpell?: boolean };
type Point = { x: number; y: number };

export function center(bounds: Bounds): Point {
  return { x: (bounds.left + bounds.right) / 2, y: (bounds.top + bounds.bottom) / 2 };
}

export function edge(bounds: Bounds, towards: Point, padding: number): Point {
  const start = center(bounds);
  const x = towards.x - start.x;
  const y = towards.y - start.y;
  if (!x && !y) return start;
  const scale = Math.min(
    ((bounds.right - bounds.left) / 2 + padding) / Math.abs(x),
    ((bounds.bottom - bounds.top) / 2 + padding) / Math.abs(y),
  );
  return { x: start.x + x * scale, y: start.y + y * scale };
}

type LinkStyle = "attack" | "block" | "target" | "trace";
// A phone may show two seats in either direction. Score alternative
// curves across a label's entire extent, retaining both card anchors.
function clearLabels(start: Point, end: Point, original: number, vertical: boolean,
  labels: readonly Bounds[], padding: number) {
  const a = vertical ? start.y : start.x, b = vertical ? end.y : end.x;
  const offset = vertical ? start.x : start.y, reach = vertical ? end.x : end.y;
  if (a === b) return original;
  let best = original, widest = -Infinity;
  for (const scale of [1, -.32, .32, 0, -.65, .65, -1, 1.55, -1.55]) {
    const bow = original * scale;
    let gap = Infinity;
    for (const box of labels) {
      const low = vertical ? box.top : box.left, high = vertical ? box.bottom : box.right;
      if (high < Math.min(a,b) || low > Math.max(a,b)) continue;
      for (const axis of [low, (low + high) / 2, high]) {
        const t = Math.min(1, Math.max(0, (axis - a) / (b - a)));
        const cross = offset + (reach-offset)*t + 3*t*(1-t)*bow;
        gap = Math.min(gap, vertical ? Math.max(box.left-cross, cross-box.right)
          : Math.max(box.top-cross, cross-box.bottom));
      }
    }
    if (gap >= padding) return bow;
    if (gap > widest) { best = bow; widest = gap; }
  }
  return best;
}

export function drawMeridianArrow(
  ctx: CanvasRenderingContext2D,
  from: Bounds,
  target: Bounds,
  aiming: boolean,
  stackLink: boolean,
  viewportWidth: number,
  color?: string,
  direct = false,
  kind: LinkStyle = "target",
  joined = false,
  protectedLabels: readonly Bounds[] = [],
  combat?: { start: Point; c1: Point; c2: Point; to: Point },
) {
  const height = ctx.canvas.clientHeight;
  const unit = Math.max(1, Math.min(3.4, viewportWidth / 1366, height / 768));
  const o = center(from),
    end = center(target);
  const dx = end.x - o.x,
    dy = end.y - o.y,
    len = Math.hypot(dx, dy);
  // The layer reuses the exact source bounds only for a public self-target.
  // Overlapping unrelated cards must not acquire a loop.
  const self = kind === "target" && from.fieldCard && from === target;
  if (len < 9 * unit && !self) return false;
  const adjacent = !stackLink && !direct && Math.abs(dy) < 22 * unit && Math.abs(dx) < 148 * unit;
  const bend = direct ? 0 : Math.min(100 * unit, len * 0.14);
  // Always aim the curve back into the board, including a nearly vertical attack.
  const vertical = Math.abs(dy) > Math.abs(dx);
  const side = vertical ? ((o.x + end.x) / 2 < viewportWidth * 0.49 ? 1 : -1) : 0;
  const xBow = side ? side * bend : 0;
  const yBow = side ? -bend * 0.18 : (Math.min(o.y, end.y) > 90 * unit ? -1 : 1) * bend;
  let c1 = { x: o.x + dx * 0.34 + xBow, y: o.y + dy * 0.34 + yBow };
  let c2 = { x: o.x + dx * 0.69 + xBow * 0.88, y: o.y + dy * 0.69 + yBow * 0.91 };
  let start = edge(from, c1, 3.7 * unit),
    to = edge(target, c2, 4.4 * unit);
  if (from.floatingSpell && target.floatingSpell) {
    const above = Math.min(from.top, target.top) > 56 * unit;
    const sign = above ? -1 : 1;
    start = { x:o.x, y:(above ? from.top : from.bottom) + sign * 3 * unit };
    to = { x:end.x, y:(above ? target.top : target.bottom) + sign * 2 * unit };
    const crown = (above ? Math.min(start.y, to.y) : Math.max(start.y, to.y))
      + sign * Math.min(56 * unit, Math.max(28 * unit, Math.abs(dx) * .52));
    c1 = { x:start.x, y:crown };
    c2 = { x:to.x, y:crown };
  } else if (stackLink) {
    const gutter = Math.min(viewportWidth - 5 * unit, Math.max(from.right, target.right) + 14 * unit);
    start = { x: from.right + 1, y: o.y };
    to = { x: target.right + 1, y: end.y };
    c1 = { x: gutter, y: start.y };
    c2 = { x: gutter, y: to.y };
  } else if (adjacent) {
    const above = Math.min(from.top, target.top) > 54 * unit;
    start = { x: o.x, y: above ? from.top - 3 * unit : from.bottom + 3 * unit };
    to = { x: end.x, y: above ? target.top - 3 * unit : target.bottom + 3 * unit };
    const crown =
      (above ? Math.min(start.y, to.y) : Math.max(start.y, to.y)) +
      (above ? -1 : 1) * Math.min(44 * unit, len * 0.36);
    c1 = { x: start.x + dx * 0.1, y: crown };
    c2 = { x: to.x - dx * 0.1, y: crown };
  } else {
    const w = to.x - start.x,
      h = to.y - start.y;
    c1 = { x: start.x + w * 0.31 + xBow, y: start.y + h * 0.31 + yBow };
    c2 = { x: start.x + w * 0.72 + xBow * 0.78, y: start.y + h * 0.72 + yBow * 0.84 };
  }
  if (target.portrait && !stackLink) {
    const r = (target.right - target.left) * 0.5 + unit * 2.8;
    const side = o.x >= end.x ? 1 : -1;
    const far = end.y < height * 0.32,
      pull = far ? 0.47 : -0.71;
    const aim = Math.sqrt(1 - pull * pull);
    to = { x: end.x + side * r * aim, y: end.y + r * pull };
    const reach = Math.min(len * 0.39, r * 4.7);
    if (!direct) {
      c2 = { x: to.x + side * reach, y: to.y + (far ? 0.58 : -0.75) * reach };
      c1 = {
        x: o.x + dx * 0.16 + side * Math.min(r * 2.55, len * 0.14),
        y: far ? o.y + dy * 0.72 : o.y + dy * 0.3,
      };
      start = edge(from, c1, 4.1 * unit);
    } else {
      c2 = { x: to.x + side * reach * 0.43, y: to.y - 8 * unit };
    }
  }
  if (from.stackRow && !stackLink && !direct && target.right < from.left) {
    // Leave the row through its left edge so the viewer and its text stay clear.
    start = { x: from.left - 3.7 * unit, y: o.y };
    const run = Math.min(160 * unit, Math.abs(to.x - start.x) * .38);
    c1 = { x: start.x - run, y: start.y };
    if (target.portrait) c2 = { x: to.x + run * .72, y: to.y + (to.y < o.y ? 1 : -1) * run * .44 };
  }
  // The projected rectangle of a tilted permanent can overlap its
  // neighbor. Start inside the source so the tail belongs to the right card.
  if (kind === "target" && from.fieldCard && !stackLink) {
    const rim = edge(from, c1, 0);
    start = { x: o.x + (rim.x - o.x) * .52, y: o.y + (rim.y - o.y) * .52 };
  }
  // Trace and combat links still meet the border. Spell and ability tips
  // point at the artwork, even for sideways cards and adjacent permanents.
  if (kind === "target" && target.fieldCard && !stackLink) {
    to = end;
    if (from.fieldCard && !adjacent && bend && protectedLabels.length) {
      const bow = clearLabels(start, end, vertical ? xBow : yBow, vertical, protectedLabels, 7 * unit);
      const run = (end.x - start.x) / 3, rise = (end.y - start.y) / 3;
      c1 = { x: start.x + run + (vertical ? bow : 0), y: start.y + rise + (vertical ? 0 : bow) };
      c2 = { x: end.x - run + (vertical ? bow : 0), y: end.y - rise + (vertical ? 0 : bow) };
    }
  }
  if (self) {
    const radius = Math.min(24 * unit, (from.right - from.left) * .28, (from.bottom - from.top) * .28);
    const sign = from.top < 24 * unit ? 1 : -1;
    const y = o.y + sign * (from.bottom - from.top) * .18;
    start = { x: o.x - radius * .65, y };
    to = { x: o.x + radius * .55, y: y - sign * radius * .52 };
    c1 = { x: o.x - radius * 2, y: y + sign * radius * 2.25 };
    c2 = { x: o.x + radius * 2, y: y + sign * radius * 2.25 };
  }
  if (combat) ({start,c1,c2,to} = combat);
  const length = Math.hypot(to.x - start.x, to.y - start.y);
  if (length < 6) return false;
  const compact = direct || stackLink;
  const size = Math.min(unit * (compact ? 0.68 : 1), length / 30);
  const palette =
    kind === "attack"
      ? ["#f0933c", "#ffd07a", "#fff4c6"]
      : kind === "block"
        ? ["#27c8b5", "#83ffe9", "#ecfffa"]
        : kind === "trace"
          ? ["#c08aee", "#e0b6ff", "#fff3ff"]
          : ["#339be6", "#72dfff", "#e2fbff"];
  const [dark, base, white] = palette;
  const shade = ctx.createLinearGradient(start.x, start.y, to.x, to.y);
  shade.addColorStop(0, color || base);
  shade.addColorStop(0.28, dark);
  shade.addColorStop(0.78, base);
  shade.addColorStop(1, white);
  const theta = Math.atan2(to.y - c2.y, to.x - c2.x);
  const nx = Math.cos(theta),
    ny = Math.sin(theta);
  const offset = (back: number, side: number) => ({
    x: to.x - size * (nx * back + ny * side),
    y: to.y - size * (ny * back - nx * side),
  });
  const neck = offset(12, 0);
  // Follow the normal of the curve to widen the shaft toward the head.
  const left: Point[] = [],
    right: Point[] = [];
  const stroke = new Path2D();
  const segments = Math.max(14, Math.min(52, Math.round(length / 21)));
  for (let i = 0; i <= segments; i++) {
    const t = i / segments,
      s = 1 - t;
    const x = s * s * s * start.x + 3 * s * s * t * c1.x + 3 * s * t * t * c2.x + t * t * t * neck.x;
    const y = s * s * s * start.y + 3 * s * s * t * c1.y + 3 * s * t * t * c2.y + t * t * t * neck.y;
    const tx = s * s * (c1.x - start.x) + 2 * s * t * (c2.x - c1.x) + t * t * (neck.x - c2.x);
    const ty = s * s * (c1.y - start.y) + 2 * s * t * (c2.y - c1.y) + t * t * (neck.y - c2.y);
    const thickness =
      (aiming && kind === "target" ? 0.76 : 1) *
      size *
      (0.78 + 1.07 * Math.sin(Math.PI * t * 0.8) + 1.24 * t ** 6);
    const m = thickness / (Math.hypot(tx, ty) || 1);
    left.push({ x: x - ty * m, y: y + tx * m });
    right.push({ x: x + ty * m, y: y - tx * m });
    if (!i) stroke.moveTo(x, y);
    else stroke.lineTo(x, y);
  }
  const ribbon = new Path2D();
  ribbon.moveTo(left[0].x, left[0].y);
  for (const p of [
    ...left,
    offset(20, 8.2),
    offset(13.4, 7.1),
    to,
    offset(13.4, -7.1),
    offset(20, -8.2),
    ...right.reverse(),
  ])
    ribbon.lineTo(p.x, p.y);
  ribbon.closePath();
  if (target.portrait) {
    const angle = Math.atan2(to.y - end.y, to.x - end.x);
    const r = (target.right - target.left) * 0.5;
    ctx.save();
    ctx.lineCap = "round";
    ctx.shadowColor = dark;
    ctx.shadowBlur = 6 * size;
    ctx.lineWidth = 1.7 * size;
    ctx.strokeStyle = base;
    for (const sign of [-1, 1]) {
      ctx.beginPath();
      ctx.arc(end.x, end.y, r, angle + 0.17 * sign, angle + 1.12 * sign, sign < 0);
      ctx.stroke();
    }
    ctx.restore();
  }
  ctx.save();
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.shadowColor = dark;
  ctx.shadowBlur = 6.5 * size;
  ctx.strokeStyle = "rgba(0,12,21,0.92)";
  ctx.lineWidth = 2.6 * size;
  ctx.stroke(ribbon);
  ctx.shadowBlur = 0;
  ctx.fillStyle = shade;
  ctx.fill(ribbon);
  ctx.strokeStyle = white;
  ctx.globalAlpha = aiming ? 0.87 : 0.56;
  ctx.lineWidth = 0.75 * size;
  ctx.stroke(stroke);
  ctx.globalAlpha = 1;
  ctx.translate(to.x, to.y);
  ctx.rotate(theta);
  ctx.scale(size, size);
  ctx.beginPath();
  ctx.moveTo(-1.1, 0);
  ctx.lineTo(-16, 5.3);
  ctx.lineTo(-10.4, 0);
  ctx.lineTo(-16, -5.3);
  ctx.closePath();
  ctx.fillStyle = dark;
  ctx.fill();
  ctx.beginPath();
  ctx.moveTo(-1.1, 0);
  ctx.lineTo(-11.8, 1.9);
  ctx.lineTo(-8.2, 0);
  ctx.lineTo(-11.8, -1.9);
  ctx.fillStyle = white;
  ctx.fill();
  ctx.restore();

  if(joined)return true;
  ctx.save();
  ctx.translate(start.x, start.y);
  ctx.scale(size, size);
  ctx.fillStyle = "#061515";
  ctx.strokeStyle = base;
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.arc(0, 0, 4.7, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  ctx.rotate(Math.PI / 4);
  ctx.fillStyle = white;
  ctx.fillRect(-1.8, -1.8, 3.6, 3.6);
  ctx.restore();
  return true;
}

// For a full attacking rank, keep each source leg distinct but converge
// into one short arrow at the receiving portrait. Nearby or split rows
// retain the individual routes.
export function drawAttackGroup(ctx:CanvasRenderingContext2D, cards:Bounds[], target:Bounds, width:number, obstructions:Bounds[]){
  if(cards.length<2 || !target.portrait)return false;
  const height=ctx.canvas.clientHeight;
  const unit=Math.max(1,Math.min(3.4,width/1366,height/768));
  const end=center(target);
  const starts=cards.map(center);
  const ySign=end.y<height*.32?1:-1;
  if(starts.some(a=>(a.y-end.y)*ySign<125*unit))return false;
  const xSign=starts.reduce((sum,a)=>sum+a.x-end.x,0)<0?-1:1;
  const radius=(target.right-target.left)*.5+2.8*unit;
  const reach=Math.min(62*unit,Math.min(...starts.map(a=>Math.abs(a.y-end.y)))*.27);
  const rise=ySign>0?.47:-.71;
  const tip={x:end.x+xSign*radius*Math.sqrt(1-rise*rise),y:end.y+radius*rise};
  const open=(p:Point)=>p.x>18*unit&&p.x<width-18*unit&&p.y>12*unit&&p.y<height-12*unit&&obstructions.every(b=>
    p.x<b.left-unit*8||p.x>b.right+unit*8||p.y<b.top-unit*8||p.y>b.bottom+unit*8);
  let joint:Point|undefined;
  for(const scale of [1,1.35,.77,.52,1.67]){
    for(const tilt of [rise,ySign*.41,ySign*.86,ySign*.23,ySign*.96]){
      const candidate={x:tip.x+xSign*reach*scale*Math.sqrt(1-tilt*tilt),y:tip.y+tilt*reach*scale};
      if(open(candidate)&&open({x:candidate.x*.66+tip.x*.34,y:candidate.y*.66+tip.y*.34})){
        joint=candidate;
        break;
      }
    }
    if(joint)break;
  }
  if(!joint)return false;
  const anchors=cards.map((bounds,i)=>({x:starts[i].x,y:ySign>0?bounds.top-unit*4.6:bounds.bottom+unit*4.6}));
  if(anchors.some(p=>(p.y-joint!.y)*ySign<42*unit))return false;
  const path=new Path2D();
  const length=Math.hypot(joint.x-tip.x,joint.y-tip.y);
  const ux=(joint.x-tip.x)/length, uy=(joint.y-tip.y)/length;
  const shoulder=Math.min(21*unit,length*.38);
  for(const p of anchors){
    path.moveTo(p.x,p.y);
    path.bezierCurveTo(p.x,p.y+(joint.y-p.y)*.44,
      joint.x+ux*shoulder,joint.y+uy*shoulder,joint.x,joint.y);
  }
  // The branches and shared shaft meet at one tangent. Draw their
  // outlines together so no dark seam crosses the centre of the arrow.
  const head=Math.min(14*unit,length*.6);
  path.moveTo(joint.x,joint.y);
  path.lineTo(tip.x+ux*head*.52,tip.y+uy*head*.52);
  const ink=ctx.createLinearGradient(tip.x,tip.y,joint.x,anchors[0].y);
  ink.addColorStop(0,"#ffedaa");ink.addColorStop(.72,"#ffab51");ink.addColorStop(1,"#ffe1a3");
  ctx.save();
  ctx.lineCap="round";ctx.lineJoin="round";
  ctx.shadowColor="#8d481c";ctx.shadowBlur=4*unit;
  ctx.strokeStyle="#301708e8";ctx.lineWidth=4.1*unit;ctx.stroke(path);
  ctx.shadowBlur=0;
  ctx.strokeStyle=ink;ctx.lineWidth=2.05*unit;ctx.stroke(path);
  for(const p of anchors){
    ctx.beginPath();ctx.arc(p.x,p.y,3.8*unit,0,2*Math.PI);
    ctx.fillStyle="#16252a";ctx.strokeStyle="#ffe095";ctx.lineWidth=1.65*unit;
    ctx.fill();ctx.stroke();
  }
  ctx.beginPath();
  ctx.moveTo(tip.x,tip.y);
  ctx.lineTo(tip.x+head*(ux-uy*.48),tip.y+head*(uy+ux*.48));
  ctx.lineTo(tip.x+head*ux*.72,tip.y+head*uy*.72);
  ctx.lineTo(tip.x+head*(ux+uy*.48),tip.y+head*(uy-ux*.48));
  ctx.closePath();
  ctx.fillStyle="#ffdf91";
  ctx.strokeStyle="#321b0f";
  ctx.lineWidth=1.25*unit;
  ctx.stroke();
  ctx.fill();
  ctx.restore();
  return true;
}

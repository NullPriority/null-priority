import { clampRange as clamp } from "./scene/atlas/motionMath.ts";

export type FanBounds = Readonly<{
  width: number;
  height: number;
  referenceHeight: number;
  bottomInset?: number;
  leftInset?: number;
  rightInset?: number;
  preferredCenter?: number;
  maximumSlots?: number;
  pageWidth?: number;
  liftInset?: number;
  desktop?: boolean;
  opening?: boolean;
}>;

type Point = Readonly<{ x: number; y: number }>;

export type FanSlot = Readonly<{
  index: number;
  x: number;
  top: number;
  angle: number;
  hitLeft: number;
  hitRight: number;
  hitTop: number;
  liftX: number;
  liftTop: number;
  liftScale: number;
}>;

export function layoutFan(bounds: FanBounds, total: number, cursor: number, start: number) {
  const left = bounds.leftInset ?? 0;
  const width = Math.max(0, bounds.width - left - (bounds.rightInset ?? 0));
  const bottom = Math.max(0, bounds.height - (bounds.bottomInset ?? 0));
  if (bounds.opening && total > 0 && total <= 7 && width > 150 && bottom > 110) {
    return openingHand(bounds, total, left, width, bottom);
  }
  const narrow = width < 600;
  const height = Math.min(narrow && !bounds.desktop ? 158 : Math.max(282, bounds.referenceHeight * .262), bounds.referenceHeight * (bounds.pageWidth ? .36 : .279), bottom * 0.58, width * 0.58);
  const cardWidth = height * 0.715;
  // The top edge pivots about its centre. Only that edge and the
  // first quarter are visible while a desktop card is resting.
  const overhang = bounds.desktop ? 0 : height * .44 * Math.sin(14 * Math.PI / 180);
  const cornerWidth = cardWidth / 2 + overhang;
  // In paired landscape the commander and action rails already consume
  // both margins. Budget the tilted corners once and keep a tappable
  // strip per card before surrendering more space to the page arrows.
  const maximumPitch = cardWidth * 0.56;
  const pairedPitch = 28;
  const paired = narrow && Boolean(bounds.pageWidth) && maximumPitch >= pairedPitch;
  const span = Math.max(0, paired ? width - 2 * cornerWidth
    : (narrow ? 0.94 : 0.71) * width - cardWidth - (narrow ? 16 : 40));
  const minimumPitch = paired ? pairedPitch : narrow ? 36 : 48;
  // Before measurement there is no fan, including no virtual sweep
  // window. Its first non-empty layout is the opening transition.
  const capacity = cardWidth <= 0 ? 0 : Math.min(total, Math.max(1, 1 + Math.floor(span / minimumPitch)), narrow ? 7 : total,
    bounds.maximumSlots ?? total);
  const normalPitch = Math.min(maximumPitch, span / Math.max(1, capacity - 1));
  // Spend spare overlap before shifting the hand away from screen centre.
  // Keep a useful strip of each card even with offers on both sides.
  const room = bounds.desktop && bounds.preferredCenter !== undefined
    ? Math.min(bounds.preferredCenter - left, left + width - bounds.preferredCenter) : Infinity;
  const centeredPitch = (room - cornerWidth) * 2 / Math.max(1, capacity - 1);
  const pitch = Math.min(normalPitch, Math.max(centeredPitch, cardWidth * .25, 36));
  const lastStart = Math.max(0, total - capacity);
  const active = clamp(cursor, 0, total - 1);
  const first = clamp(start, Math.max(0, active - capacity + 1), Math.min(active, lastStart));
  const liftInset = Math.max(24, bounds.liftInset ?? 0);
  const scale = cardWidth > 0 ? Math.min(1.68, Math.max(0, width - 24) / cardWidth,
    Math.max(0, bottom - liftInset - (bounds.maximumSlots ? 32 : 20)) / height) : 1;
  const liftedTop = bottom - liftInset - height * scale;
  const restingHalfWidth = cornerWidth + pitch * Math.max(0, capacity - 1) / 2;
  const center = bounds.preferredCenter === undefined ? left + width * (narrow ? 0.5 : 0.525)
    : clamp(bounds.preferredCenter, left + restingHalfWidth, left + width - restingHalfWidth);
  const slots: FanSlot[] = [];

  if (cardWidth > 0) {
    for (let offset = 0; offset < capacity; offset++) {
      const u = offset - (capacity - 1) / 2;
      const t = u / Math.max(3, (capacity - 1) / 2);
      const x = center + pitch * u;
      const angle = 14 * t;
      const top = bottom - height * (0.27 - 0.065 * t * t);
      const corner = bounds.desktop ? cornerWidth : cardWidth / 2 + height * 0.44 * Math.sin(Math.abs(angle) * Math.PI / 180);
      const hitLeft = Math.max(left, x - (offset === 0 ? corner : pitch / 2));
      const hitRight = Math.min(left + width, x + (offset === capacity - 1 ? corner : pitch / 2));
      const liftX = clamp(x, left + 12 + cardWidth * scale / 2, left + width - 12 - cardWidth * scale / 2);
      slots.push({
        index: first + offset, x, top, angle, hitLeft, hitRight, hitTop: top - 8,
        liftX, liftTop: liftedTop, liftScale: scale,
      });
    }
  }

  return { slots, first, capacity, bottom, height, width: cardWidth, engagedRise: Math.min(36, height * 0.13) };
}

// There is no battlefield to read during mulligans. Show the whole print,
// keeping each pointer target in the same coordinate space as the card.
function openingHand(bounds: FanBounds, total: number, left: number, width: number, bottom: number) {
  const gap = Math.min(8, width * .009);
  const available = width - 22;
  const perCard = (available - gap * (total - 1)) / total;
  const height = Math.min(bottom * .55, bounds.referenceHeight * .31, Math.max(132, perCard / .715));
  const cardWidth = height * .715;
  const pitch = Math.min(cardWidth + gap, (available - cardWidth) / Math.max(1, total - 1));
  const half = (cardWidth + pitch * (total - 1)) / 2;
  const center = clamp(bounds.preferredCenter ?? left + width / 2, left + half + 11, left + width - half - 11);
  const inset = Math.max(24, bounds.liftInset ?? 0);
  const liftScale = Math.min(2.1, (width - 18) / cardWidth, (bottom - inset - 20) / height);
  const liftTop = bottom - inset - height * liftScale;
  const radius = cardWidth * liftScale / 2 + 8;
  const slots = Array.from({ length: total }, (_, index): FanSlot => {
    const distance = index - (total - 1) / 2;
    const x = center + pitch * distance;
    const top = bottom - height - 10 - (9 - distance * distance);
    return {
      index, x, top, angle: .58 * distance, hitTop: top - 5,
      hitLeft: x - (index === 0 ? cardWidth : pitch) / 2,
      hitRight: x + (index === total - 1 ? cardWidth : pitch) / 2,
      liftX: clamp(x, left + radius, left + width - radius), liftTop, liftScale,
    };
  });
  return { slots, first: 0, capacity: total, bottom, height, width: cardWidth, engagedRise: 8 };
}

// The growing hand uses only the measured window, even with hundreds of
// cards. Keep the stagger bounded and start each card just below the edge.
export function fanOpening(layout: ReturnType<typeof layoutFan>, slot: FanSlot) {
  const center = (layout.slots[0].x + layout.slots.at(-1)!.x) / 2;
  const order = (slot.index - layout.first) / Math.max(1, layout.slots.length - 1);
  return {
    fanOut: (center - slot.x) * .16,
    rise: layout.bottom - slot.top + layout.height * .14,
    delay: 78 * order,
  };
}

// Keep the original arc as the stable rest pose. The lifted card owns the
// space covered by its face. Distribute the remaining width independently
// on each side, so a short side never crowds the neighboring offer tray.
export function spreadFan(base:ReturnType<typeof layoutFan>, width:number, selected:number, left = 0) {
  const slots=base.slots;
  const index=slots.findIndex(value=>value.index===selected);
  if(index<0 || slots.length<2 || base.width<=0)return base;
  const active=slots[index],half=base.width/2,radius=half*active.liftScale;
  const pad=Math.min(11,width*.024);
  const pitch=slots[1].x-slots[0].x;
  const minHit=Math.max(1,Math.min(width<630?27:42,pitch*.84,(width-left-2*(radius+pad))/(slots.length-1)));
  const liftX=clamp(active.liftX,left+pad+radius+minHit*index,width-pad-radius-minHit*(slots.length-1-index));
  const centers=slots.map(s=>s.x);
  centers[index]=liftX;
  for(const direction of [-1,1]) {
    const count=direction<0?index:slots.length-index-1;
    if(!count)continue;
    const extent=(direction<0?liftX-left:width-liftX)-pad;
    const space=extent-radius;
    if(space<count*minHit+half*1.25){
      // On a phone the far edge can show only part of a resting card.
      // Keep the exposed stripes distributed instead of stacking them on
      // the same pixel. The lifted face stays wholly within the viewport.
      const step=Math.min(pitch,space/count);
      for(let i=1;i<=count;i++){
        // Budget the edge facing the viewport, including the inward lean
        // of the card, rather than pushing the last face beyond the screen.
        const lean=Math.sin(Math.min(15,2.8+i*2.05)*Math.PI/180)*base.height*.19;
        centers[index+direction*i]=liftX+direction*(radius+i*step-half+lean);
      }
      continue;
    }
    const far=extent-half-base.height*.045;
    const stride=count>1?Math.min(pitch,Math.max(1,(far-radius-half*.52)/(count-1))):0;
    const near=Math.max(radius+minHit*.42,Math.min(radius+half*.92+base.width*.045,far-(count-1)*stride));
    const spacing=count>1?Math.max(1,Math.min(pitch,(far-near)/(count-1))):0;
    for(let i=1;i<=count;i++)centers[index+direction*i]=liftX+direction*(near+(i-1)*spacing);
  }
  const cuts=Array.from({length:slots.length+1},(_,k)=>{
    if(k===index)return index===0?Math.min(active.hitLeft,liftX-radius):liftX-radius;
    if(k===index+1)return index===slots.length-1?Math.max(active.hitRight,liftX+radius):liftX+radius;
    if(k===0)return Math.max(left,centers[0]-half-base.height*.06);
    if(k===slots.length)return Math.min(width,centers.at(-1)!+half+base.height*.06);
    return (centers[k-1]+centers[k])/2;
  });
  // In the tightest layouts retain an actual, non-overlapping pointer
  // target for every visible card, even if its edges are under another.
  for(let k=index-1;k>=0;k--)cuts[k]=Math.max(left+k*minHit,Math.min(cuts[k],cuts[k+1]-minHit));
  for(let k=index+2;k<cuts.length;k++)cuts[k]=Math.min(width-(slots.length-k)*minHit,Math.max(cuts[k],cuts[k-1]+minHit));
  return {...base,slots:slots.map((slot,i)=>{
    const distance=Math.abs(i-index);
    const rise=distance===0?0:base.engagedRise*(distance===1?1.4:distance===2?1:.66);
    return {...slot,x:centers[i],top:slot.top-rise,
      angle:distance?Math.sign(i-index)*Math.min(15,2.8+distance*2.05):0,
      liftX:i===index?liftX:slot.liftX,
      hitTop:slot.hitTop-rise,hitLeft:cuts[i],hitRight:cuts[i+1]};
  })};
}

export function pickFanSlot(layout: ReturnType<typeof layoutFan>, point: Point, previousIndex: number | undefined) {
  const { x, y } = point;
  if (y > layout.bottom) return undefined;

  const previous = layout.slots.find(slot => slot.index === previousIndex);
  if (previous && y >= previous.hitTop && x >= previous.hitLeft - 4 && x < previous.hitRight + 4) {
    return previous.index;
  }

  const slot = layout.slots.find(candidate => y >= candidate.hitTop && x >= candidate.hitLeft && x < candidate.hitRight);
  if (slot) return slot.index;

  if (previous && y < previous.hitTop && y >= previous.liftTop - 12) {
    const liftedHalfWidth = layout.width * previous.liftScale / 2;
    const left = Math.min(previous.liftX - liftedHalfWidth, previous.hitLeft);
    const right = Math.max(previous.liftX + liftedHalfWidth, previous.hitRight);
    if (x >= left && x <= right) return previous.index;
  }
  return undefined;
}

// In a long hand the pointer addresses the whole collection. Only the cards
// around that position need a mounted image. Drawing and hit testing use
// independent spaces so the opening around a card never moves its hit band.
export function sweepIndex(x: number, left: number, right: number, count: number) {
  return clamp(Math.floor((x-left) * count / Math.max(1,right-left)), 0, count-1);
}

export function sweepFan(base: ReturnType<typeof layoutFan>, left: number, right: number, count: number, index: number, lifted: boolean) {
  const width = right - left;
  const step = width / count;
  const half = base.width / 2;
  const radius = lifted ? half * base.slots[0].liftScale : half;
  const cursor = (index + .5) / count;
  const centre = clamp(left + cursor * width, left + radius + 8, right - radius - 8);
  const stride = clamp(base.width * .39, 32, 104);
  const gap = lifted ? radius + half * .70 : stride;
  const pitch = (side: number) => stride * (1 - .32 * Math.pow(side < 0 ? cursor : 1-cursor, 3));
  const start = Math.max(0,index-Math.ceil((centre-left+half)/pitch(-1))-2);
  const end = Math.min(count-1,index+Math.ceil((right-centre+half)/pitch(1))+2);
  const slots: FanSlot[] = [];
  for (let i=start; i<=end; ++i) {
    const d = i - index;
    const x = d === 0 ? centre : centre + Math.sign(d) * (gap + (Math.abs(d)-1)*pitch(d));
    const arc = clamp((x - left) / width * 2 - 1, -1, 1);
    const rise = lifted && d ? base.engagedRise * (Math.abs(d)===1 ? 1.2 : .65) : 0;
    const top = base.bottom - base.height * (.272 - .051*arc*arc) - rise;
    slots.push({ ...base.slots[0], index:i, x, top, liftX:centre, angle:arc*10,
      hitLeft:left+i*step, hitRight:left+(i+1)*step, hitTop:base.bottom-base.height*.31 });
  }
  return {...base, first:start, slots};
}

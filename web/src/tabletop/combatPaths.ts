import { center, edge, type Bounds } from "./meridianArrow.ts";

type Point = { x: number; y: number };
type Curve = { start: Point; c1: Point; c2: Point; to: Point };
type Obstacle = Bounds & { weight: number };
const steps = 24;

function rim(box: Bounds, toward: Point, spacing: number) {
  if (!box.portrait) return edge(box, toward, spacing);
  const p = center(box);
  const dx = toward.x - p.x, dy = toward.y - p.y;
  const scale = ((box.right - box.left) / 2 + spacing) / (Math.hypot(dx,dy) || 1);
  return { x: p.x + dx*scale, y: p.y + dy*scale };
}

// Projected coordinates only. Scores are local to a single draw. Prefer
// short arcs, penalize reading across cards and keep distinct strands apart.
export function combatPaths(field: Bounds, labels: readonly Bounds[], cards: readonly Bounds[], scale: number) {
  const obstacles: Obstacle[] = [
    ...labels.map(b => ({left:b.left, top:b.top, right:b.right, bottom:b.bottom, weight:9})),
    ...cards.map(b => ({left:b.left, top:b.top, right:b.right, bottom:b.bottom, weight:3})),
  ];
  const ink: Point[] = [];
  function sample(path: Curve, register: boolean, cutoff: number) {
    const {start, c1, c2, to} = path;
    let penalty = 0;
    for(let i=0;i<=steps;i++) {
      const t=i/steps, u=1-t, k0=u*u*u,k1=3*u*u*t,k2=3*u*t*t,k3=t*t*t;
      const x=start.x*k0+c1.x*k1+c2.x*k2+to.x*k3;
      const y=start.y*k0+c1.y*k1+c2.y*k2+to.y*k3;
      if(register) { ink.push({x,y}); continue; }
      const margin=scale*(i>=steps-3?9:5);
      if(x<field.left+margin||x>field.right-margin||y<field.top+margin||y>field.bottom-margin)
        penalty+=800;
      for(const box of obstacles) {
        if (x<box.left-margin || x>box.right+margin || y<box.top-margin || y>box.bottom+margin) continue;
        penalty+=box.weight;
      }
      for(const p of ink){
        if(Math.abs(x-p.x)<11*scale && Math.abs(y-p.y)<11*scale)penalty+=6;
      }
      if(penalty>=cutoff)break;
    }
    return penalty;
  }

  return (from: Bounds, target: Bounds, sibling?: Bounds) => {
    const a=center(from), b=center(target);
    const dx=b.x-a.x,dy=b.y-a.y, length=Math.hypot(dx,dy);
    if (length<26*scale) return undefined;
    const sideways=Math.abs(dx)>Math.abs(dy)*2;
    const sweep=Math.min(length*.28, 108*scale, (field.bottom-field.top)*.36);
    let best: Curve | undefined, score=Infinity;
    const consider=(path: Curve, cost: number) => {
      const total=sample(path,false,score)+cost;
      if(total<score) { best=path; score=total; }
    };
    // In side-by-side combat approach the avatar from the field-facing
    // side. Keep the head clear of its life plinth and the arc short.
    if (sideways) {
      const start={x:a.x,y:from.bottom+2*scale};
      // Two adjacent attackers share one destination. Route the farther
      // one around the nearer one instead of crossing at their bases.
      if (sibling && Math.abs(sibling.bottom-from.bottom)<18*scale && target.portrait) {
        const outer=Math.abs(center(sibling).x-b.x) < Math.abs(dx);
        const low=Math.min(field.bottom-12*scale, start.y + sweep*(outer ? 1.14 : .43));
        const reach=Math.min(Math.abs(dx)*.25,92*scale);
        const c1={x:a.x+dx*.14,y:low};
        const c2={x:b.x-Math.sign(dx)*reach,y:b.y+reach*(outer ? 1.04 : .36)};
        const path={start,c1,c2,to:rim(target,c2,2*scale)};
        sample(path,true,Infinity);
        return path;
      }
      for(const depth of [.45,.86,1.27]) {
        const low=Math.min(field.bottom-10*scale, Math.max(from.bottom,target.bottom)+sweep*depth);
        const c1={x:a.x+dx*.17,y:low};
        const reach=Math.min(Math.abs(dx)*.24,88*scale);
        const c2=target.portrait ? {x:b.x-Math.sign(dx)*reach,y:b.y+reach*depth*.72}
          : {x:b.x-dx*.17,y:low};
        const to=target.portrait ? rim(target,c2,2*scale) : {x:b.x,y:target.bottom+2*scale};
        consider({start,c1,c2,to},depth*10);
      }
    }
    for (const offset of [.44,-.44,.85,-.85,0,1.2,-1.2]) {
      const bx=-dy/length*sweep*offset, by=dx/length*sweep*offset;
      const c1={x:a.x+dx*.31+bx, y:a.y+dy*.31+by};
      const c2={x:b.x-dx*.31+bx, y:b.y-dy*.31+by};
      const path={start:rim(from,c1,-3*scale),c1,c2,to:rim(target,c2,2*scale)};
      consider(path,Math.abs(offset-.44)*10+(sideways && target.portrait ? 36 : 0));
    }
    if(best)sample(best,true,Infinity);
    return best;
  };
}

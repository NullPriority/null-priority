import {
  CanvasTexture, CatmullRomCurve3, Color, ExtrudeGeometry,
  Float32BufferAttribute, Vector3,
} from "three";
import { SVGLoader } from "three/addons/loaders/SVGLoader.js";

type Point = [number,number,number];
const loop = (points: Point[], closed=true) =>
  new CatmullRomCurve3(points.map(([x,y,z])=>new Vector3(x,y,z)),closed, "catmullrom",.30);
const mark="M62 12A40 40 0 0 0 18 74L25 64A29 29 0 0 1 55 21Z M38 88A40 40 0 0 0 82 26L75 36A29 29 0 0 1 45 79Z M74 5H88L26 95H12Z";
export function faceGeometry(detail: Sculpt["detail"] = "studio"){
  const parsed=new SVGLoader().parse('<svg xmlns="http://www.w3.org/2000/svg"><path d="'+mark+'"/></svg>');
  const shapes=parsed.paths.flatMap(path=>path.toShapes());
  const curveSegments=detail==="small"?12:detail==="table"?20:32;
  const geo=new ExtrudeGeometry(shapes, {depth:2.3,bevelEnabled:true,bevelSegments:detail==="studio"?3:2,
    bevelThickness:.6,bevelSize:.45,curveSegments});
  geo.translate(-50,-50,-1.15);
  geo.rotateX(Math.PI);
  geo.scale(.00308,.00308,.00308);
  const p=geo.getAttribute("position");
  const colors=[];
  for(let i=0;i<p.count;i++) {
    const tone=.41+Math.min(.5,Math.max(-.4,p.getY(i)*2.5 - p.getX(i)*.8));
    const color=new Color("#0ed87b").lerp(new Color("#8bffc1"),tone);
    if(p.getZ(i)<.0039) color.multiplyScalar(.57);
    colors.push(...color.toArray());
  }
  geo.setAttribute("color",new Float32BufferAttribute(colors,3));
  return geo;
}

export function radiance(){
  const canvas=document.createElement("canvas");
  canvas.width=canvas.height=512;
  const ctx=canvas.getContext("2d")!;
  ctx.translate(256,256);
  ctx.scale(2.83,2.83);
  ctx.translate(-50,-50);
  const mask=new Path2D(mark);
  ctx.shadowColor="#40ffa0";
  ctx.fillStyle="#40ffa0";
  for(const blur of [78,44,27,12]){
    ctx.shadowBlur=blur;
    ctx.fill(mask);
  }
  const tex=new CanvasTexture(canvas);
  return tex;
}


import { AdditiveBlending, DoubleSide, Mesh, MeshBasicMaterial, PlaneGeometry } from "three";
import { brass, gold, metal, Sculpt, shine, sides, tau, type V } from "./characters/sculpt";

const mouth = loop([
  [-.006,.25,.284],[.102,.199,.271],[.176,.14,.249],[.202,.065,.216],
  [.212,-.067,.2],[.181,-.151,.2],[.093,-.198,.222],[0,-.225,.231],
  [-.092,-.198,.222],[-.181,-.151,.2],[-.212,-.067,.2],[-.202,.068,.216],
  [-.176,.14,.252],[-.105,.206,.271],
]);

// The fall of the cowl ends behind the jaw. At the sides the hem turns
// inward, leaving the curved line of the neck above the pauldrons.
const outline = loop([
  [-.049,.452,-.029],[.096,.379,.02],[.203,.274,.036],[.269,.128,.043],
  [.308,-.064,.032],[.283,-.25,.038],[.156,-.216,.108],[.003,-.245,.162],
  [-.153,-.219,.094],[-.291,-.251,.031],[-.319,-.058,.03],[-.28,.12,.055],
  [-.211,.259,.038],[-.127,.373,.002],
]);
const ridge=(u:number,v:number)=>{
  const a=u*tau;
  const p=mouth.getPoint(u).lerp(outline.getPoint(u),v);
  const gather=.019*Math.sin(15*a+2*v)+.015*Math.sin(9*a-v*1.3)+.006*Math.cos(28*a-v*3);
  const flare=Math.sin(v*Math.PI);
  p.z+=flare*(.049+gather+.04*Math.max(0,Math.cos(a))**8);
  p.y-=.038*flare*Math.max(0,Math.cos(a))**8;
  return p;
};
export function keeperHead(head:Sculpt){
  head.grid("#22283b",112,12,ridge,(u,v)=>.63+.59*Math.sin(Math.PI*v)+.12*Math.cos(9*tau*u+v));
  head.grid("#151928",84,12,(u,v)=>{
    const edge=outline.getPoint(u);
    return edge.multiplyScalar(Math.cos(v*1.57)).add(new Vector3(0,.045*v,-.264*Math.sin(v*1.57)));
  });
  for(const [v,width,color] of [[.016,.006,metal("#439483")],[.087,.004,brass],[.114,.0022,gold]] as const){
    head.grid(color,126,6,(u,t)=>{
      const p=ridge(u,v);
      const across=ridge(u,v+.005).sub(p).normalize();
      p.addScaledVector(across,Math.cos(t*tau)*width);
      p.z+=width*Math.sin(t*tau)+.002;
      return p;
    });
  }
  for(const s of sides) {
    // Tiny gold stitches follow the rolled edge rather than hovering over it.
    for(let i=1;i<21;i++) {
      const f=(s===1?i:42-i)/42;
      const p=ridge(f,.065);
      head.oval(gold,[p.x,p.y,p.z+.002],[.0027,.0027,.003],[0,0,0],6,4);
    }
  }
  const opening=head.branch("keeper-cavity");
  opening.grid(shine("#021810",1),140,14,(u,v)=>{
    const p=mouth.getPoint(u);
    p.x*=1-v;p.y*=1-v;p.z=.059+(p.z-.059)*(1-Math.sin(1.57*v));
    return p;
  },(_,v)=>1+12*Math.exp(-v*34));
  opening.close("keeper-opening");
  const sign=head.branch("living-null-face",[0,0,.231]).bone;
  const face=new Mesh(faceGeometry(head.detail),new MeshBasicMaterial({vertexColors:true,toneMapped:false,side:DoubleSide}));
  face.name="keeper-sigil";
  const mist=new Mesh(new PlaneGeometry(.52,.52),new MeshBasicMaterial({
    map:radiance(),color:"#61ff97",transparent:true,blending:AdditiveBlending,opacity:.82,
    depthWrite:false,toneMapped:false,
  }));
  mist.position.z=-.01;
  face.raycast=mist.raycast=()=>undefined;
  sign.add(face,mist);
}

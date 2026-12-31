import {
  BufferGeometry, CatmullRomCurve3, Color, DoubleSide, Euler, Float32BufferAttribute,
  Group, Mesh, MeshStandardMaterial, Vector3,
} from "three";
import { noHit } from "../atlas/motionMath.ts";

export type V = [number, number, number];
export type Paint = string | [string, number, number, number?];
export const sides = [-1, 1] as const;
export const tau = Math.PI * 2;
export const satin = (color: string): Paint => [color, .43, .17];
export const gold: Paint = ["#ffcc74", .31, .58];
export const brass: Paint = ["#ad6130", .44, .42];
export const silver: Paint = ["#dde8ed", .24, .52];
export const ink: Paint = ["#080c1b", .5, .07];
export const shine = (color: string, light = .78): Paint => [color, .24, .16, light];
export const metal = (color: string): Paint => [color, .37, .51];
export const mirror = (s: number, [x, y, z]: V): V => [s*x, y, z];
export const point = (v: V) => new Vector3(...v);

export function joint(parent: Group, name: string, position: V = [0, 0, 0]) {
  const bone = new Group();
  bone.name = name;
  bone.position.set(...position);
  parent.add(bone);
  return bone;
}

// Single shaded draw per rigid part. Finish stores roughness, metalness and emission
// separately from the vertex paint, so inlaid metal, cloth and eyes can live together.
export function enamel() {
  const material = new MeshStandardMaterial({vertexColors:true, side:DoubleSide});
  material.onBeforeCompile = shader => {
    shader.vertexShader = "attribute vec3 finish; varying vec3 surfaceFinish;\n" +
      shader.vertexShader.replace("#include <begin_vertex>",
        "#include <begin_vertex>\nsurfaceFinish = finish;");
    shader.fragmentShader = "varying vec3 surfaceFinish;\n" + shader.fragmentShader
      .replace("#include <roughnessmap_fragment>", "float roughnessFactor = surfaceFinish.x;")
      .replace("#include <metalnessmap_fragment>", "float metalnessFactor = surfaceFinish.y;")
      .replace("#include <opaque_fragment>", `
        float falloff = pow(max(0.,1. - abs(normal.z)), 2.35);
        float west = max(0., dot(normal, normalize(vec3(-.83,.36,.07))));
        float east = max(0., dot(normal, normalize(vec3(.9,.38,.04))));
        vec3 rim = vec3(.05,.44,.36)*west + vec3(.28,.39,.76)*east;
        outgoingLight += (rim*.47 + .06*diffuseColor.rgb)*falloff;
        outgoingLight += diffuseColor.rgb*(.23 + .21*west + .13*normal.y);
        outgoingLight *= mix(.71, 1.04, smoothstep(-.84, .35, normal.y));
        outgoingLight += surfaceFinish.y * pow(max(0.,dot(normal,normalize(vec3(-.47,.66,.59)))),16.) * vec3(.37,.32,.24);
         // Soft cloth nap and a narrow cool reflection on the rolled metal edges.
        float gloss = smoothstep(.14, .52, surfaceFinish.y);
        float thread = smoothstep(.35, .69, surfaceFinish.x);
        vec3 reflection = normalize(vec3(.69,.36,.63));
        outgoingLight += gloss * vec3(.23,.31,.42) * pow(max(0.,dot(normal,reflection)),32.);
        outgoingLight += thread * sqrt(diffuseColor.rgb) * falloff * (.14+.08*normal.y);
        outgoingLight *= .85 + .19*smoothstep(-.66,.27, normal.y + .23*normal.z);
        outgoingLight = mix(outgoingLight, diffuseColor.rgb*1.32, surfaceFinish.z);
        #include <opaque_fragment>
      `);
  };
  return material;
}

export type Row = [y: number, width: number, depth: number, z?: number, x?: number];
export type Section = [x: number,y: number,z: number,width: number,depth?: number];
type Shape = (u: number,v: number) => Vector3;
type Shade = (u: number,v: number) => number;

// Hermite tangents preserve landmarks at the tips, transitions and ridges of each section.
function sample(rows: number[][], v: number, index: number) {
  const h = (rows.length-1) * Math.max(0, Math.min(v, 1));
  const i = Math.min(rows.length-2,Math.floor(h));
  const b = rows[i][index] ?? 0;
  const c = rows[i+1][index] ?? 0;
  const a = rows[Math.max(0,i-1)][index] ?? 0;
  const d = rows[Math.min(rows.length-1,i+2)][index] ?? 0;
  const t = h-i;
  return b + (c-b)*t*t*(3-2*t) + .4*t*(1-t)*((c-a)*(1-t)-(d-b)*t);
}

// Profile rows describe real landmarks, not uniform samples. Preserve those
// rows and the authored facets on gems, spending fewer vertices between them.
export type FigureDetail = "small" | "table" | "studio";
export const figureDetail = (width: number): FigureDetail =>
  width < 140 ? "small" : width < 270 ? "table" : "studio";

/** Geometry authoring surface. All locations are in local joint space. */
export class Sculpt {
  private positions: number[] = [];
  private colors: number[] = [];
  private finish: number[] = [];
  private faces: number[] = [];
  constructor(public bone: Group, private material: MeshStandardMaterial, readonly detail: FigureDetail = "studio") {}
  private around(n:number, minimum:number) {
    if (this.detail==="studio" || n<=minimum) return n;
    const ratio=this.detail==="small" ? .50 : .75;
    return Math.min(n,Math.max(minimum,Math.round(n*ratio/2)*2));
  }
  private between(steps:number, silhouette:boolean) {
    const samples=this.detail==="studio"?steps:this.detail==="table"||silhouette?2:1;
    return Math.min(steps,samples);
  }
  branch(name: string, origin?: V) {
    return new Sculpt(joint(this.bone,name,origin),this.material,this.detail);
  }
  grid(paint: Paint, n: number, m: number, pos: Shape, shade?: Shade, loop=true, reduceSurface=true, fade=true) {
    // Custom grids include the emblem surround and plated shoulders.
    // The smaller authored grids can use indexed rows and stay unchanged.
    if(n>=38 && this.detail!=="studio" && reduceSurface) {
      n=this.around(n,20);
      m=Math.max(5,Math.ceil(m*(this.detail==="small"?.60:.80)));
    }
    const base = this.positions.length/3;
    const [color,r,g,b=0] = typeof paint === "string" ? [paint,.7,.035,0] : paint;
    const tint = new Color(color);
    const nx = loop?n:n+1;
    for(let j=0;j<=m;j++) for(let i=0;i<nx;i++) {
      const u=i/n, v=j/m, p=pos(u,v);
      this.positions.push(p.x,p.y,p.z);
      const strength=(shade?.(u,v) ?? 1) * (fade?.85+.15*Math.min(1,Math.sin(Math.PI*v)*3):1);
      this.colors.push(tint.r*strength,tint.g*strength,tint.b*strength);
      this.finish.push(r,g,b);
      if(j===m || i===n) continue;
      const a=base+j*nx+i, c=base+j*nx+(i+1)%nx;
      this.faces.push(a,c,a+nx,a+nx,c,c+nx);
    }
    return this;
  }
  // Horizontal cross sections from bottom to top, with a movable center line.
  loft(paint: Paint, rows: Row[], warp?: (p: Vector3,a:number,v:number)=>void,
       shade?: Shade, n=32, steps=3) {
    const broad=rows.some(([,w,d])=>Math.max(w,d)>=.14);
    n=this.around(n,broad?20:12);
    steps=this.between(steps,broad);
    let last=-1,y=0,rx=0,rz=0,z=0,x=0;
    return this.grid(paint,n,(rows.length-1)*steps,(u,v)=>{
      if(last!==v) {
        y=sample(rows as number[][],v,0);
        rx=Math.max(.0001,sample(rows as number[][],v,1));
        rz=Math.max(.0001,sample(rows as number[][],v,2));
        z=sample(rows as number[][],v,3);
        x=sample(rows as number[][],v,4);
        last=v;
      }
      const a=u*tau;
      const p=new Vector3(x+rx*Math.sin(a),y,z+rz*Math.cos(a));
      warp?.(p,a,v);
      return p;
    },shade??((_,v)=>.64+.52*v),true,false);
  }
  // Sweep a variable oval down a modeled spine. Use a second reference axis
  // for forward-facing beaks and snouts to keep the section from twisting.
  sweep(paint: Paint, rows: Section[], side=1, n=12, axis:V=[0,0,1], steps=3, shade?: Shade) {
    // Large radii form crests, curls and facial contours. Fine embroidery
    // and individual feathers can use the shorter path between knots.
    const broad=rows.some(([, , ,w,d=w])=>Math.max(w,d)>=.028);
    n=this.around(n,broad?8:6);
    steps=this.between(steps,broad);
    const data=rows.map(([x,y,z,w,h=w])=>[x,y,z,w,h]);
    const guide=point(axis);
    const at=(v:number)=>new Vector3(sample(data,v,0),sample(data,v,1),sample(data,v,2));
    let last=-1;
    const pos=new Vector3(), width=new Vector3(), depth=new Vector3();
    return this.grid(paint,n,(rows.length-1)*steps,(u,v)=>{
      if(last!==v) {
        pos.copy(at(v));
        const tangent=at(v+.001).sub(at(v-.001)).normalize();
        width.crossVectors(tangent,guide).normalize();
        depth.crossVectors(width,tangent).normalize().multiplyScalar(Math.max(.0001,sample(data,v,4)));
        width.multiplyScalar(Math.max(.0001,sample(data,v,3)));
        last=v;
      }
      const p=pos.clone().addScaledVector(width,Math.sin(u*tau)).addScaledVector(depth,Math.cos(u*tau));
      p.x*=side;
      return p;
    },shade??((u,v)=>.77+.22*v+.15*Math.cos(u*tau)),true,false);
  }
  line(paint: Paint, points: V[], r: number, side=1, segments=7, steps=3) {
    return this.sweep(paint,points.map(p=>[...p,r]),side,segments,[0,0,1],steps);
  }
  oval(paint: Paint, center: V, radius: V, rotate: V=[0,0,0], n=16,m=10) {
    const broad=Math.max(...radius)>.052;
    n=this.around(n,broad?12:8);
    m=this.around(m,broad?8:6);
    const e=new Euler(...rotate);
    const origin=point(center);
    const [x,y,z]=radius;
    return this.grid(paint,n,m,(u,v)=>{
      const a=tau*u, b=(v-.5)*(Math.PI-.002);
      return new Vector3(x*Math.sin(a)*Math.cos(b),y*Math.sin(b),z*Math.cos(a)*Math.cos(b))
        .applyEuler(e).add(origin);
    },(_,v)=>.68+.5*v);
  }
  bezel(paint: Paint, center: V, w:number,h:number,r:number, rotate: V=[0,0,0], n=32) {
    const e=new Euler(...rotate);
    const origin=point(center);
    return this.grid(paint,this.around(n,12),this.around(7,4),(u,v)=>new Vector3((w+r*Math.cos(v*tau))*Math.sin(u*tau),
      (h+r*Math.cos(v*tau))*Math.cos(u*tau),r*Math.sin(v*tau)).applyEuler(e).add(origin));
  }
  gem(paint: Paint, center:V, radius:V, angle=0, n=6) {
    const origin=point(center);
    const e=new Euler(0,0,angle);
    const [x,y,z]=radius;
    const facets=[[-1,.02],[-.28,.98],[0,1],[.88,.58],[1,.04]];
    return this.grid(paint,n,4,(u,v)=>{
      const [depth,size]=facets[v*4];
      return new Vector3(x*Math.sin(u*tau)*size,y*Math.cos(u*tau)*size,z*depth).applyEuler(e).add(origin);
    },(u,v)=>.67+.5*v+.19*Math.cos(u*tau*3));
  }
  // Molded shield, cheek patch, wing or raised gilding with a sculpted bevel.
  leaf(paint: Paint, outline: V[], height: number, side=1, n=32) {
    const border=new CatmullRomCurve3(outline.map(point),true,"catmullrom",.29);
    const center=outline.reduce((p,q)=>p.add(point(q)),new Vector3()).divideScalar(outline.length);
    const rows=[[.8,-.32],[1,0],[.92,.35],[.68,.76],[.34,.94],[.001,1]];
    return this.grid(paint,this.around(n,16),rows.length-1,(u,v)=>{
      const [scale,lift]=rows[Math.round(v*(rows.length-1))];
      const p=center.clone().lerp(border.getPoint(u),scale);
      p.x*=side;
      p.z+=lift*height;
      return p;
    },(_,v)=>.7+.49*v);
  }
  get vertexCount() {return this.positions.length/3;}
  // Adjacent articulated patches share normals through the join. Keep
  // vertex order stable so the same index serves all hand shapes.
  joinSeams() {
    const joined=new Map<string,number>();
    const indices:number[]=[];
    for(let i=0;i<this.positions.length;i+=3){
      const key=this.positions.slice(i,i+3).map(x=>Math.round(x*1e6)).join(",");
      if(!joined.has(key))joined.set(key,i/3);
      indices.push(joined.get(key)!);
    }
    this.faces=this.faces.map(i=>indices[i]);
  }
  // Morph only the surfaces that need to bend. Reuse their index, vertex
  // paint and material. Each target supplies matching positions and normals.
  flex(draw:(surface:Sculpt,weight:number)=>void) {
    const mesh=this.close().children.find(node=>node instanceof Mesh) as Mesh;
    const geometry=mesh.geometry;
    for(const weight of [.5,1]) {
      const target=new Sculpt(new Group(),this.material,this.detail);
      draw(target,weight);
      const shape=new BufferGeometry();
      shape.setAttribute("position",new Float32BufferAttribute(target.positions,3));
      shape.setIndex(geometry.index);
      shape.computeVertexNormals();
      (geometry.morphAttributes.position ??= []).push(shape.getAttribute("position"));
      (geometry.morphAttributes.normal ??= []).push(shape.getAttribute("normal"));
    }
    geometry.computeBoundingSphere();
    mesh.updateMorphTargets();
    const weights=mesh.morphTargetInfluences!;
    return (angle:number)=>{
      const t=Math.max(0,Math.min(2,angle*1.52));
      weights[0]=1-Math.abs(1-t);
      weights[1]=Math.max(0,t-1);
    };
  }
  close(name?:string) {
    if(!this.faces.length) return this.bone;
    const geometry=new BufferGeometry();
    geometry.setAttribute("position",new Float32BufferAttribute(this.positions,3));
    geometry.setAttribute("color",new Float32BufferAttribute(this.colors,3));
    geometry.setAttribute("finish",new Float32BufferAttribute(this.finish,3));
    geometry.setIndex(this.faces);
    geometry.computeVertexNormals();
    geometry.computeBoundingSphere();
    const mesh=new Mesh(geometry,this.material);
    mesh.name=name ?? this.bone.name+"-surface";
    mesh.raycast=noHit;
    mesh.castShadow=this.faces.length>2500;
    this.bone.add(mesh);
    return this.bone;
  }
}

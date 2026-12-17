import { BufferGeometry, DoubleSide, Float32BufferAttribute, Group, Mesh, ShaderMaterial, Vector3 } from "three";
import { Sculpt, enamel, brass, shine, tau, sides, type Paint } from "../characters/sculpt";
import type { LivingSet } from "./livingTypes";

function ease(x: number) {
  const u = Math.max(0, Math.min(1, x));
  return u * u * (3 - 2 * u);
}

// Each layer follows the same broken outline. Keep sharp faces at the
// faults and a narrow rolled rim of snow above the blue compression bands.
function serac(s: Sculpt, x: number, z: number, w: number, d: number,
               h: number, lean: number, seed: number) {
  const ring = Array.from({length: 8}, (_, i) => {
    const a = tau * (i + .48) / 8;
    const r = 1 + .1 * Math.sin(i * 14 + seed);
    return new Vector3(w * Math.sin(a) * r, h * (1 + .15 * Math.cos(a + seed)), d * Math.cos(a) * r);
  });
  const layers: [number, number, Paint][] = [
    [0, 1, "#235579"], [.29, .95, "#368eae"], [.58, .89, "#68c6d9"],
    [.64, .86, "#489fbe"], [.91, .77, "#a4dce7"], [1, .69, "#c4e6eb"], [1.06, 0, "#cee8ec"],
  ];
  for (let i = 0; i < ring.length; i++) {
    for (let j = 1; j < layers.length; j++) {
      s.grid(layers[j-1][2], 1, 1, (u, v) => {
        const [f, scale] = layers[j-1+v];
        const p = ring[(i+u)%ring.length];
        return new Vector3(x + p.x*scale + lean*f,
          f * (h + (p.y-h)*scale) - (f ? 0 : 2), z + p.z*scale - .13*d*f);
      }, (_, v) => .81 + .16*v + .12*Math.sin(seed+i*2), false, false, false);
    }
  }
}

function bank(root: Group, receiving: boolean) {
  const glacier = new Sculpt(root, enamel(), "small");
  const seam = (z: number) => 5*Math.sin(z*.041) + 2*Math.sin(z*.14);
  // The deep ice thins into the floor on every edge.
  glacier.grid(["#226289", .22, .22], 16, 86, (u,v) => {
    const z = 292 - v*584;
    const taper = ease((292-Math.abs(z))/52);
    const x = (2*u-1)*(32 + 2*Math.sin(z*.2))*Math.sqrt(taper) + seam(z);
    return new Vector3(x, 2.4*Math.sin(u*Math.PI)*taper - .36, z);
  }, (u,v) => .68 + .46*Math.sin(u*Math.PI) + .14*Math.cos(v*130 + u*12), false);
  const plates: { bone: Group; side: number; z: number; height: number }[] = [];
  // Mineral flowers are locked into the bed and exposed by the moving plates.
  for (let i = 0; i < 37; i++) {
    const z = -253 + i*14 + Math.sin(i*11)*4;
    const x = seam(z) + Math.cos(i*7)*4;
    const h = 2 + 1.4*Math.cos(i*2);
    glacier.gem(shine(i%4 ? "#62d9ed" : "#98ffdf", .44), [x,2,z], [2,h,5], .34, 5);
    glacier.gem("#579abf", [x+2,1.8,z+3], [1.5,h*.8,2], -.5, 5);
  }
  const cuts = receiving ? [-274,-211,-179,-98,-30,31,104,165,207,262] : [-274,-221,-181,-94,-39,32,78,151,213,267];
  for (const side of sides) {
    for (let i=1; i<cuts.length; i++) {
      const a = cuts[i-1], b = cuts[i], z = (a+b)/2;
      const height = 5 + 2*Math.sin(i*3.7+side);
      const slab = glacier.branch("calving shelf", [0,0,z]);
      plates.push({bone: slab.bone, side, z, height});
      const depth = (b-a)/2;
      const width = Math.abs(z)>230 ? 19 : 26;
      // Longitudinal cuts match across the fault. Outer faces descend
      // beneath the scree while the freshly exposed inner edge stays steep.
      const profile: [number, number, Paint][] = [
        [0,0,"#30678a"], [.01,.73,"#74cbdc"], [.06,.95,"#b2e4e9"],
        [.13,1,"#89c3d9"], [.69,.93,"#649fbf"], [1,0,"#477699"],
      ];
      for(let k=1;k<profile.length;k++) {
        slab.grid(profile[k-1][2], 1, 10, (u,v) => {
          const [r,y] = profile[k-1+u];
          const dz = side*(1-2*v)*depth;
          const rim = Math.min(1, 10*Math.min(v,1-v));
          const x = seam(z+dz)*(1-r) + side*(1.2 + width*r + 1.6*Math.sin(.18*(z+dz))*r);
          return new Vector3(x, (height + Math.sin(dz*.2))*y*rim - (rim*y ? 0 : 2), dz);
        }, (_,v) => .86 + .13*Math.sin(v*10+i), false);
      }
      slab.close();
      const peak = Math.abs(z)<20 ? 8 : 12 + 15*(.5+.5*Math.sin(i*2.6+side));
      const edge = Math.abs(z)>230 ? 19 : 28;
      serac(glacier, side*edge,z,10,depth*.83,peak, -side*5,i+side);
      serac(glacier, side*(edge+3),z+depth*.55,8,depth*.52,peak*.64, -side*3,i*4);
      for(let j=0;j<5;j++) {
        const size = 2.5 + 2*Math.cos(i+j*4);
        serac(glacier, side*(edge+7+Math.sin(i+j)),z+depth*(j*.39-.97),
          size,size*1.6,2+size, -side,i+j);
      }
    }
  }
  const shelf = glacier.branch("buried bronze observatory", [0,0,-136]);
  shelf.loft("#386b87", [[-2,15,16],[6,14,15],[8,11,12],[8,0,0]]);
  shelf.loft(brass, [[7,12,12],[8,13,13],[9,11,11],[9,0,0]]);
  shelf.bezel("#489395", [0,9,-.4], 11,11,.85,[Math.PI/2,0,0]);
  for (let i=0; i<17; i++) {
    const a = tau*i/18;
    shelf.gem(i%3 ? brass : shine("#ffd48b",.44),
      [11*Math.cos(a),9.5,11*Math.sin(a)], [1,1,1],0,5);
  }
  shelf.close();
  glacier.close();
  const socket = new Group();
  socket.name = "frost iris";
  socket.position.y = 8;
  socket.scale.setScalar(1.65);
  shelf.bone.add(socket);
  const ice = new Sculpt(socket, enamel(), "small");
  ice.loft("#346682", [[-2, 7, 7], [0, 8, 8], [1, 6, 6], [1, 0, 0]]);
  ice.loft(brass, [[1, 5, 5], [1.6, 5.4, 5.4], [2, 4, 4], [2, 0, 0]]);
  ice.loft("#304f61", [[2, 1.9, 1.9], [6.7, 1.5, 1.5], [7, 1.8, 1.8], [7, 0, 0]]);
  const seed = ice.branch("sunstone", [0, 2, 0]);
  seed.loft(brass, [[-.6, 1, 1], [6, 1, 1], [7, 2.6, 2.6], [7, 0, 0]]);
  seed.gem(shine(receiving ? "#ffcd7a" : "#89ffe0", .8), [0, 9, 0], [2.7, 3.8, 2.7], .3, 7);
  seed.close();

  const petals = Array.from({length: 6}, (_, i) => {
    const radial = ice.branch("hinge");
    radial.bone.rotation.y = tau * (i + .21) / 6;
    radial.oval(brass, [0, 2, 4], [1.9, 1, 1]);
    const petal = radial.branch("split ice", [0, 2, 4]);
    const h = i === 2 ? 9 : 11 + i % 2;
    petal.sweep(i % 2 ? "#9cdced" : "#64b4d3", [
      [0, 0, 0, 1.2], [0, 4, .4, 2], [0, h * .7, .3, 1.55],
      [0, h, -.4, .04],
    ], 1, 5, [0, 0, 1], 1);
    petal.line("#daf5fa", [[0, 1, 1.45], [0, 4, 2.2],
      [0, h * .7, 1.65], [0, h, -.4]], .26, 1, 5, 1);
    radial.close();
    return petal.close();
  });
  ice.close();
  root.traverse(o => { o.castShadow = false; });

  return (t: number, cue: number) => {
    for(const {bone, side, z, height} of plates) {
      const lag = (receiving ? Math.abs(z) : Math.abs(z+136))*.009 + .12*side;
      const wave = ease((t-lag-.15)/1.95)*ease((8.98-t)/2.4);
      bone.position.x = side*(wave*(7+height*.45)+cue*1.25);
      bone.rotation.z = -side*(wave*.084 + cue*.025);
      bone.position.y = wave*1.55;
    }
    const bloom = receiving ? t-1.15 : t;
    const lift = ease((bloom-.7)/2.25)*ease((7-t)/2.5);
    seed.bone.position.y = 2 + 8*lift + cue;
    seed.bone.rotation.y = lift*1.5;
    petals.forEach((petal, i) => {
      const delay = .16*(i%3);
      const open = ease((bloom-delay)/2.3)*ease((7.8-t-delay)/2.2);
      petal.rotation.x = .14 + 1.05*open + .09*cue;
    });
  };
}


// Share vertices at each bend so a newly opened fault has continuous lips.
// Distances along the channel are in bank units. Only the arrival times
// depend on the fraction of the board crossed.
function fractures(root: Group, route: NonNullable<LivingSet["route"]>) {
  const positions: number[] = [], marks: number[] = [], indices: number[] = [];
  let seed = 17391;
  const random = () => ((seed = Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
  type Joint = { x: number; z: number; at: number; radius: number };
  function ribbon(path: Joint[]) {
    path.forEach(({x,z,at,radius}, i) => {
      const base = positions.length / 3;
      const a = path[Math.max(0,i-1)], b = path[Math.min(path.length-1,i+1)];
      const angle = Math.atan2(b.z-a.z,b.x-a.x);
      for (const side of sides) {
        const offset = side*radius;
        const f = Math.max(0, Math.min(1,(x-offset*Math.sin(angle))/route.span));
        positions.push(...route.point(f,.68,z+offset*Math.cos(angle)));
        marks.push(side,at,x/route.span);
      }
      if (i) indices.push(base-2,base-1,base,base,base-1,base+1);
    });
  }
  const trunk: Joint[] = [];
  for (let x=0; ; x=Math.min(route.span,x+6+19*random())) {
    const f = x/route.span;
    const z = (4*Math.sin(x*.031)+2*Math.sin(x*.089)+6*(random()-.5))*Math.min(1,f*30,(1-f)*30);
    trunk.push({x,z,at:2.6+4.8*f,radius:3.3+2.4*random()});
    if (x===route.span) break;
  }
  ribbon(trunk);
  function split(start: Joint, dx: number, dz: number, radius: number, steps: number) {
    const path = [{...start,radius}];
    const duration = .035+.004*Math.hypot(dx,dz);
    for (let i=1;i<=steps;i++) {
      const u = i/steps;
      const bend = i===steps ? 0 : (random()-.5)*.21;
      path.push({
        x:start.x+dx*u-dz*bend, z:start.z+dz*u+dx*bend,
        at:start.at+duration*u, radius:radius*(1-.95*u),
      });
    }
    ribbon(path);
    return path;
  }
  for (const joint of trunk) {
    if (joint.x<38 || joint.x>route.span-56 || random()<.33) continue;
    const side = random()<.5 ? -1 : 1;
    const dz = side*(11+random()*9)-joint.z;
    const dx = (random()<.18 ? -1 : 1)*(6+random()*27);
    const fork = split(joint,dx,dz,2+random(),5);
    if (random()<.68) split(fork[2],-dx*.24,side*6,1.45,3);
    if (random()<.21) split(joint,19,-side*13-joint.z,2.2,4);
  }

  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(positions,3));
  geometry.setAttribute("fault", new Float32BufferAttribute(marks,3));
  geometry.setIndex(indices);
  const clock = {value:0};
  const material = new ShaderMaterial({
    uniforms:{seconds:clock}, transparent:true, depthWrite:false, side:DoubleSide, toneMapped:false,
    vertexShader:`
      attribute vec3 fault;
      varying vec3 cut;
      void main(){
        cut=fault;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
    fragmentShader:`
      varying vec3 cut;
      uniform float seconds;
      void main(){
        float age=seconds-cut.y;
        float seal=seconds-8.4-1.6*cut.z;
        float openAmount=smoothstep(0.,.085,age)*(1.-smoothstep(0.,1.6,seal));
        float x=cut.x;
        float aa=clamp(fwidth(x)*.48,.025,.4);
        float edge=.30*openAmount;
        float deep=1.-smoothstep(edge-aa,edge+aa,abs(x));
        float frost=1.-smoothstep(.43,.99,abs(x));
        float lip=1.-smoothstep(.06,.21+aa,abs(x-edge-.12));
        float flash=1.-smoothstep(.03,.44,age);
        vec3 ice=mix(vec3(.08,.46,.66),vec3(.61,.95,1.),lip);
        vec3 color=mix(ice,vec3(.006,.038,.094),deep);
        color+=vec3(.31,.69,.79)*flash;
        gl_FragColor=vec4(color,openAmount*frost*(.54+.43*max(deep,lip)));
        #include <colorspace_fragment>
      }`,
  });
  material.forceSinglePass = true;
  const mesh = new Mesh(geometry,material);
  mesh.name = "branching glacial fissures";
  mesh.raycast = () => {};
  root.add(mesh);
  return (t: number) => {
    mesh.visible = t>2.6 && t<11.6;
    clock.value = t;
  };
}

export function enrich(set: LivingSet): void {
  const {route} = set;
  const right = bank(set.root, !!route);
  const west = new Group();
  west.rotation.y = Math.PI;
  route?.left.add(west);
  const left = route && bank(west, false);
  const frost = route && fractures(set.root, route);
  set.ambient = true;
  set.pose = (_time, kind, progress, story = 0) => {
    const t = story % (route ? 17 : 9);
    const cue = kind === "rest" ? 0 : Math.sin(Math.PI*progress)**2;
    left?.(t, cue);
    frost?.(t);
    right(route ? t-7.1 : t, cue);
  };
}

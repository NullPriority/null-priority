import {
  Color,
  Group,
  Mesh,
  PlaneGeometry,
  ShaderMaterial,
  Vector3,
} from "three";
import { worlds, type World } from "../worlds";
import {
  Sculpt,
  enamel,
  ink,
  shine,
  sides,
  tau,
  type Paint,
} from "../characters/sculpt";
const { sin, cos, PI } = Math;

// Refraction samples a procedural gravel bed, so the stream doesn't require a
// framebuffer resolve or a second pass over the table. Opaque swimmers remain
// visible through the surface. Wave normals also pick up the sky and horizon.
function spring(root: Group, w: World) {
  const { tile, fire, dark } = worlds[w];
  const params = {
    clock: { value: 0 },
    tide: { value: 0 },
    bed: { value: new Color(dark) },
    shallow: { value: new Color(tile) },
    spark: { value: new Color(fire) },
    wake: { value: [new Vector3(), new Vector3(), new Vector3()] },
    impact: { value: [new Vector3(), new Vector3()] },
  };
  const water = new Mesh(
    new PlaneGeometry(73, 477, 9, 75),
    new ShaderMaterial({
      transparent: true,
      depthWrite: false,
      uniforms: params,
      vertexShader: `
   uniform float clock;
   varying vec2 q; varying vec3 eye;
   void main(){
     q=vec2(position.x,-position.y);
     vec3 p=position;
     float shelf=smoothstep(151.,181.,abs(q.y+17.));
     p.z=9.*shelf+.65*sin(.14*q.y+clock*1.4+.08*q.x)+.28*sin(.3*q.x-.12*q.y-clock);
     vec4 mv=modelViewMatrix*vec4(p,1.);
     eye=isOrthographic?vec3(0.,0.,1.):-mv.xyz;
     gl_Position=projectionMatrix*mv;
   }`,
      fragmentShader: `
   varying vec2 q; varying vec3 eye;
   uniform mat3 normalMatrix;
   uniform float clock,tide;
   uniform vec3 bed,shallow,spark,wake[3],impact[2];
   float ripple(vec2 d,float phase){
     return sin(d.x+.66*sin(d.y+phase))+cos(.83*d.y+.72*sin(d.x-phase));
   }
   void main(){
     float t=clock;
     float run=abs(q.y+17.);
     float chute=smoothstep(140.,162.,run)*(1.-smoothstep(170.,193.,run));
     float shore=34.-smoothstep(160.,237.,run)*28.+2.*sin(q.y*.066)+1.8*cos(q.y*.123+t*.4)-abs(q.x);
     float edge=min(shore,(235.-abs(q.y))*.36);
     if(edge<0.) discard;
     vec2 f=q*.15+vec2(.4,-.85)*t;
     vec2 slope=vec2(ripple(f,t),ripple(f.yx*1.7,t*.8))*.094;
     slope+=.045*vec2(sin(q.y*.7+t),cos(q.x*.5-t*1.9));
     float cascade=sin(q.x*1.7+sin(.23*run+3.*t))+sin(q.x*.74+.17*run+3.7*t);
     slope+=chute*vec2(cascade*.075,.34*sign(q.y));
     float foam=chute*(.05+.17*max(0.,cascade))+.27*exp(-.02*pow(abs(run-150.),2.))*(.5+.5*cos(cascade*2.));
     float shadow=0.;
     for(int i=0;i<3;i++){
       vec2 d=q-wake[i].xy;
       float r=length(d);
       shadow+=.6*max(0.,.8-wake[i].z)*exp(-.014*d.x*d.x-.002*d.y*d.y);
       float g=sin(.72*r-5.*t)*exp(-.081*r)*wake[i].z;
       slope+=.42*g*d/max(1.,r);
       foam+=max(0.,g)*.38;
     }
     for(int i=0;i<2;i++){
       vec2 d=q-impact[i].xy;
       float age=impact[i].z;
       float r=length(d)+.8*sin(d.x*.53+t)*cos(d.y*.6-t), u=r-31.*age;
       float ring=(exp(-.37*u*u)+.48*exp(-.24*(u+5.)*(u+5.)))*smoothstep(0.,.08,age)*(1.-smoothstep(.45,1.6,age));
       foam+=ring*(.27+.11*cos(3.*d.x+d.y));
       slope+=ring*sin(u)*.64*d/max(1.,r);
     }
     vec3 N=normalize(normalMatrix*vec3(slope,1.)),V=normalize(eye);
     vec3 R=reflect(-V,N);
     vec3 T=refract(-V,N,.75);
     float depth=smoothstep(0.,23.,edge)*(.74+.21*tide);
     vec2 gravel=q+T.xy*depth*14.;
     float caustic=abs(ripple(gravel*.245+t*.35,t*.55)+.37*ripple(gravel*.42,t));
     vec3 floorTint=mix(shallow,bed,depth)+spark*.26*exp(-4.*caustic);
     float fresnel=.021+.979*pow(clamp(1.-dot(V,N),0.,1.),5.);
     vec3 sky=mix(vec3(.11,.28,.39),vec3(.68,.93,1.),smoothstep(.18,.95,R.y));
     float sun=.31*pow(max(0.,dot(R,normalize(vec3(-.31,.55,.8)))),194.);
     float rim=exp(-1.15*edge)*(.36+.3*sin(f.y));
     vec3 tint=mix(floorTint,sky,fresnel+.042)*(1.-shadow)+vec3(1.,.87,.63)*sun+vec3(.65,.93,1.)*(foam+rim);
     gl_FragColor=vec4(tint,smoothstep(0.,3.,edge)*min(.94,.42+.19*depth+sun+foam+rim));
     #include <tonemapping_fragment>
     #include <colorspace_fragment>
   }`,
    }),
  );
  water.rotation.x = -PI / 2;
  water.position.y = 22;
  water.name = "refracting spring";
  root.add(water);
  return params;
}

export function swimmer(root: Group, w: World, i: number) {
  const koi = w === "jade" || w === "paper" || w === "lido";
  const fin: Paint = koi ? "#ea7935" : "#59c6d6";
  const m = new Sculpt(new Group(), enamel(), "small");
  root.add(m.bone);
  m.sweep(
    "#fff2cd",
    [
      [0, 0, -19, 0.4],
      [0, 0, -17, 4, 3],
      [0, 0, -10, 6.1, 5],
      [0, 0, 0, 5.6, 5],
      [0, 0, 9, 3.4, 3.1],
      [0, 0, 16, 1.6, 1.9],
    ],
    1,
    22,
    [0, 1, 0],
    5,
    (u, v) => 0.85 + 0.13 * sin(60 * v + sin(u * tau * 8)),
  );
  for (const s of sides) {
    m.oval(ink, [s * 4.5, 1.8, -13], [1.2, 1.4, 1.6], undefined, 7, 4);
    m.oval(
      shine("#ffdf81"),
      [s * 4.9, 2.8, -13],
      [0.52, 0.52, 0.68],
      undefined,
      6,
      4,
    );
    for (const [start, width, length] of [
      [-7, 11, 12],
      [13, 9, 15],
    ]) {
      m.sweep(
        fin,
        [
          [2, 0, start, 1],
          [width * 0.58, 0, start + 4, 3.6, 0.84],
          [width * 0.84, 0.6, start + length * 0.6, 2.7, 0.57],
          [width, 1, start + length, 0.05],
        ],
        s,
        8,
        [0, 1, 0],
      );
      m.sweep(
        "#fee2a1",
        [
          [3, 1, start, 0.4],
          [width * 0.55, 1, start + 4, 0.53],
          [width, 1, start + length, 0.1],
        ],
        s,
        5,
        [0, 1, 0],
      );
    }
    if (!koi)
      m.sweep(
        "#ebca7b",
        [
          [5, 2, -12, 0.68],
          [5.7, 2, 0, 0.75],
          [1, 1, 15, 0.12],
        ],
        s,
        6,
        [0, 1, 0],
      );
  }
  m.sweep(
    fin,
    [
      [0, 5, -4, 0.5],
      [0, 6, 2, 0.67, 1.8],
      [0, 6, 10, 0.1],
    ],
    1,
    6,
    [0, 1, 0],
  );
  const group = m.close("river dancer");
  const mesh = group.children[0] as Mesh;
  const pos = mesh.geometry.getAttribute("position"),
    base = pos.array.slice();
  // Color the skin itself so the markings follow the changing curvature.
  const pigment = new Color(
    koi ? (i === 1 ? "#ebad29" : "#dc390f") : "#236598",
  );
  const colors = mesh.geometry.getAttribute("color");
  for (let n = 0; n < pos.count; n++) {
    const x = pos.getX(n),
      y = pos.getY(n),
      z = pos.getZ(n);
    if (y < 0.9 || colors.getX(n) < 0.56 || Math.abs(x) > 6.2) continue;
    const patch = Math.min(
      Math.hypot(x, z + 12) - 4.3,
      Math.hypot(x + 2, z + 3) - 4.6,
      Math.hypot(x - 1.5, z - 6) - 3.7,
    );
    if (koi && patch > 0.56 * sin(z * 1.4 + x)) continue;
    const shade = 0.92 + 0.14 * cos(z * 2 + sin(x * 3));
    colors.setXYZ(n, pigment.r * shade, pigment.g * shade, pigment.b * shade);
  }
  // Traveling wave grows toward the caudal fin. Beneath the surface a
  // shorter wave shifts apparent position as the ripples pass overhead.
  return (t: number, submerged: number) => {
    const phase = 8 * t + i;
    for (let n = 0; n < pos.count; n++) {
      const x = base[n * 3],
        z = base[n * 3 + 2],
        bend = (z + 19) / 47;
      // Flex the tail around the spine and fan the pectoral fins.
      const fin = Math.max(0,Math.min(1,(Math.abs(x)-5)/6));
      pos.setY(n,base[n*3+1]+fin*1.32*sin(.69*phase-.11*z)+.75*bend*bend*cos(phase-.125*z));
      pos.setX(
        n,
        x +
          6 * bend * bend * sin(phase - 0.13 * z) +
          submerged * 0.72 * sin(0.24 * z + 2 * t),
      );
    }
    pos.needsUpdate = true;
    return group;
  };
}

export function shallowsCurrent(root: Group, w: World) {
  const springState = spring(root, w);
  const fish = [0, 1, 2].map((i) => swimmer(root, w, i));
  const jets = new Sculpt(new Group(), enamel(), "small");
  root.add(jets.bone);
  for (let i = 0; i < 15; i++) {
    const a = i * 2.4,
      r = 5 + (i % 8);
    jets.oval(
      shine(i % 3 ? "#8ddfeb" : "#e9fcff", 0.53),
      [r * cos(a), 8 + 15 * sin(i * 13) ** 2, r * sin(a)],
      [0.77, 1.8, 0.77],
      undefined,
      5,
      4,
    );
  }
  const splash = jets.close("breach spray");
  const period = 16;
  const path = (age: number, i=0) => {
    // Rounded turns with enough space beyond both ends for the caudal fin.
    const angle = age * tau / period;
    return [ (i===0 ? 13 : 19)*sin(angle), w==="reef" || w==="tide" ? -56+71*cos(angle) : -4 + (i===0 ? 107 : 121)*cos(angle) ];
  };
  // Keep the shipping lane and ice shelf quiet during a transfer.
  const breaches=w!=="glacier" && w!=="voyage";
  const hits = [5.01, 5.89].map(t=>path(t));
  return (story: number, turn: number, ripple: number) => {
    const t = story % period;
    springState.clock.value = story + w.length * 1.4;
    springState.tide.value = 0.5 + 0.5 * sin(story * 0.12 + turn * 0.29);
    splash.visible = false;
    hits.forEach(([x,z],i)=>{
      const age=breaches?t-(i ? 5.89 : 5.01):-1;
      springState.impact.value[i].set(x,z,age);
      if(age>=0 && age<.71){
        splash.visible=true;
        const spread=.15+1.02*age;
        splash.position.set(x,21.5,z-5*age);
        splash.scale.set(spread,Math.sin(PI*age/.71)*(i?.89:.52),spread);
      }
    });
    fish.forEach((swim,i)=>{
      const age = i===0 ? t : t+(i===1 ? 5.5:10.7);
      const [x,z] = path(age,i);
      const arc=(t-5.45)/.55;
      const jump=breaches && i===0 ? Math.max(0,1-arc*arc) : 0;
      const y=(i===0?13.3:10.1)+.55*sin(story*2+i)+jump*27;
      const body=swim(story,1-jump);
      body.position.set(x,y,z);
      const angle=age*tau/period;
      const vx=(i===0?13:19)*cos(angle), vz=-(w==="reef"||w==="tide"?71:i===0?107:121)*sin(angle);
      const speed=Math.hypot(vx,vz)*tau/period;
      const slope=jump?Math.atan2(-54*arc/.55,speed)*Math.min(1,5*jump):0;
      body.rotation.set(slope,Math.atan2(-vx,-vz),.12*sin(4*story+i)+.22*jump,"YXZ");
      body.scale.setScalar(i===0 ? 1.01 : i===1 ? .6:.45);
      springState.wake.value[i].set(x,z,(1-jump)*((i?.34:.78)+ripple*.82));
    });
  };
}

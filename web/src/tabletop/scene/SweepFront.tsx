import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import { AdditiveBlending, Color, Vector2, type Mesh, type ShaderMaterial } from "three";
import { pacing, waveReach } from "../motion/effectLibrary";
import type { Act } from "../motion/useResolution";

const vertex = `
  varying vec2 floorPoint;
  void main(){
    vec4 point = modelMatrix * vec4(position,1.);
    floorPoint = point.xz;
    gl_Position = projectionMatrix * viewMatrix * point;
  }
`;

// A noise-warped leading edge and a fading wake. The floor is below all
// live cards. Their surface textures remain available to inspect throughout.
const fragment = `
  varying vec2 floorPoint;
  uniform vec2 focus;
  uniform float radius;
  uniform float t;
  uniform float seed;
  uniform float kind;
  uniform float shape;
  uniform vec3 hot;
  uniform vec3 light;
  uniform vec3 haze;
  float hash(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx)*.1031);
    p3 += dot(p3,p3.yzx+33.33);
    return fract((p3.x+p3.y)*p3.z);
  }
  float noise(vec2 p){
    vec2 a=floor(p), b=fract(p);
    b=b*b*(3.-2.*b);
    return mix(mix(hash(a),hash(a+vec2(1,0)),b.x),mix(hash(a+vec2(0,1)),hash(a+1.),b.x),b.y);
  }
  void main(){
    vec2 q=(floorPoint-focus)/radius;
    // A fault races across the stone in branching straight segments.
    // Exile parts a pair of inclined curtains, with a slow flowing wake.
    // Only a damaging blast uses an expanding pressure wave.
    if (shape>0.) {
      float fault = dot(abs(q), vec2(.78, .63));
      float curtain = abs(q.x + .23*q.y) + .31*abs(q.y);
      float behind = t - (shape==1. ? fault : curtain);
      if (behind < -.095 || behind > .82) discard;
      float envelope = smoothstep(-.055,.04,behind)*(1.-smoothstep(.14,.78,behind));
      float aa = max(.0005, fwidth(q.x));
      float lightBand = 0.;
      vec3 radiance;
      if (shape==1.) {
        vec2 cell = q * 10.0 + seed;
        cell += vec2(noise(cell*2.73),noise(cell*2.61+5.7))*.23;
        cell += vec2(noise(cell*9.7),noise(cell*8.6))*.055;
        vec2 base = floor(cell);
        vec2 st = fract(cell);
        float first = 6., second = 6.;
        for(int j=-1;j<=1;j++) for(int i=-1;i<=1;i++){
          vec2 offset=vec2(float(i),float(j));
          vec2 point=offset+.12+.76*vec2(hash(base+offset),hash(base+offset+35.21));
          vec2 delta=st-point;
          float d=dot(delta,delta);
          second=min(second,max(d,first));
          first=min(d,first);
        }
        float grit = noise(cell*8.);
        float crack = max(0., second-first-.024*grit);
        float mask = smoothstep(.44,.76,noise(cell*.78));
        float width = .003 + .022*mask + .017*max(0.,1.-abs(behind)*8.);
        float edge = (1.-smoothstep(width,width+aa*14.,crack)) * mask;
        float seam = exp(-crack*12.)*(.06+.94*mask);
        lightBand = exp(-abs(behind+(grit-.5)*.07)*29.);
        radiance = haze*(.064*lightBand+seam*.40) + light*(edge*.23+seam*.14)
          + hot*edge*(.12+.53*lightBand);
      } else {
        float stroke = q.x+.23*q.y;
        float drift = .015*sin(q.y*22.+seed-t*2.)+.006*sin(q.y*61.-t*2.4);
        float d = behind+drift;
        float filaments = pow(.5+.5*cos(423.*(d+.007*sin(d*54.+q.y*23.))),5.);
        float veil = noise(vec2(stroke*43.+seed,q.y*4.-t*3.9));
        float peak = exp(-abs(d)*35.);
        float trail = exp(-max(0.,d)*7.)*smoothstep(-.025,.04,d);
        float slit = 1.-smoothstep(.001,.0025+aa,abs(d));
        lightBand = slit+peak*.52;
        radiance = haze*(.36*trail+.32*peak) + light*veil*(.48*peak +.46*filaments*trail)
          + hot*slit*(.24+.58*veil);
      }
      float intensity = (envelope+.42*lightBand)*smoothstep(-.045,.105,t)*(1.-smoothstep(.91,1.45,t));
      gl_FragColor=vec4(radiance,clamp(intensity*.72,0.,.75));
      #include <colorspace_fragment>
      return;
    }
    float r=length(q);
    float behind=t-r;
    if(behind<-.15 || behind>.92)discard;
    vec2 dir=q/max(r,.001);
    vec2 cell=q*22.+seed;
    float swirl=noise(cell*.39-t*2.1);
    float f=noise(cell+dir*swirl*1.8-t*2.6);
    float tongues=noise(dir*21.+r*3.-t*2.);
    float ridges=noise(cell*2.32-dir*t*2.5+f);
    float heat=swirl*.34+f*.32+tongues*.19+ridges*.15;
    float wake=behind+(heat-.5)*.18;
    float progress=smoothstep(-.06,.12,t)*(1.-smoothstep(.80,1.45,t));
    float ragged=exp(-abs(wake)*41.);
    float gleam=exp(-abs(wake)*155.);
    float smoke=exp(-max(wake,0.)*6.6)*smoothstep(-.07,.06,wake);
    float crest=ragged*(.19+heat)+gleam*.61;
    float flecks=smoothstep(.58,.79,tongues*.38+f*.19+ridges*.43);
    if(kind==0.){
      // Resolve Wildfire's broad value-noise cells into finer, non-aligned
      // wisps. Reuse the same flow and leave the wavefront and timing intact.
      mat2 turn=mat2(.8,.6,-.6,.8);
      vec2 flow=cell*2.32-dir*t*2.5+f;
      vec2 warp=vec2(f+swirl,ridges+tongues)-1.;
      vec2 filament=turn*(flow+warp*.88);
      float fine=noise(filament*2.19);
      float grain=noise(turn*(filament*4.57+vec2(fine,-fine)*.92));
      float detail=.62*fine+.38*grain;
      float plume=.26*tongues+.14*f+.22*ridges+.38*detail;
      flecks=smoothstep(.49,.79,plume)*(.34+1.25*detail);
    }
    float fire=smoke*(flecks*3.+heat*.89);
    if(kind==1.){
      // Faceted ridges, warped by the same local disturbance as the leading edge.
      float facet=abs(noise(q*31.+dir*swirl*.6)-.5);
      float cut=abs(noise(q*53.-dir*heat*.9)-.5);
      fire=smoke*(.09+exp(-facet*67.)*.9+exp(-cut*73.)*.35)*heat;
      crest*=.55+step(.46,noise(floor(cell)));
    } else if(kind==2.) {
      float cut=sin(atan(q.y,q.x)*29.+r*17.-t*8.);
      fire=smoke*(.2+.33*cut);
      crest*=.68+.30*sin(r*99.-t*19.);
    } else if(kind==3.) {
      float chasm=abs(noise(dir*24.+q*4.+seed)-.5);
      fire=smoke*(.18+exp(-chasm*47.)*1.32);
    }
    float sky=exp(-abs(behind)*10.);
    vec3 rgb=haze*(sky*.21+fire*.68) + light*(crest*.62+fire*.25) + hot*(gleam*flecks*.62);
    float alpha=progress*(.72+.14*swirl)*smoothstep(-.15,-.038,behind)*(1.-smoothstep(.31,.86,behind));
    gl_FragColor=vec4(rgb,clamp(alpha,0.,.9));
    #include <colorspace_fragment>
  }
`;

export const sweepProgram = { vertexShader: vertex, fragmentShader: fragment };
export function SweepFront({ act, elapsed }: { act: Act; elapsed: () => number }) {
  const surface = useRef<Mesh>(null);
  const material = useRef<ShaderMaterial>(null);
  const uniforms = useMemo(() => {
    const { focus, palette, size } = act;
    const form = palette.form;
    const kind = form === "ice" ? 1 : form === "void" || form === "star" ? 2 : form === "stone" ? 3 : 0;
    return {
      t: { value: 0 },
      focus: { value: new Vector2(focus.x, focus.z) },
      seed: { value: (act.nonce * 17) % 71 },
      kind: { value: kind },
      shape: { value: act.plan.family === "sweep" ? 1 : act.plan.family === "banish" ? 2 : 0 },
      radius: { value: waveReach(size) },
      hot: { value: new Color(palette.hot) },
      light: { value: new Color(palette.light) },
      haze: { value: new Color(palette.haze) },
    };
  }, [act]);
  useFrame(() => {
    const age = elapsed() - act.impact;
    const t = age / pacing.propagation;
    if (material.current) material.current.uniforms.t.value = t;
    if (surface.current) surface.current.visible = t > -0.08 && t < 1.45;
  });
  return (
    <mesh
      ref={surface}
      rotation={[-Math.PI / 2, 0, 0]}
      position={[0, 0.07, 0]}
      frustumCulled={false}
      raycast={() => undefined}
      renderOrder={1}
    >
      <planeGeometry args={[act.size.width * 1.4, act.size.height * 1.62]} />
      <shaderMaterial
        ref={material}
        uniforms={uniforms}
        transparent
        blending={AdditiveBlending}
        depthWrite={false}
        toneMapped={false}
        vertexShader={vertex}
        fragmentShader={fragment}
      />
    </mesh>
  );
}

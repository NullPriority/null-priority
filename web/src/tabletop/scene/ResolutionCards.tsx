import { pileLanding } from "../motion/pileLanding";
import { fizzleLight, fizzlePhase } from "../motion/stackRelease";
import {
  PlaneGeometry,
  Float32BufferAttribute,
  CanvasTexture,
  SRGBColorSpace,
  DoubleSide,
  type Mesh,
  type Group,
  type ShaderMaterial,
  type Texture,
  Color,
} from "three";
import { useFrame, useThree } from "@react-three/fiber";
import { useRef, useMemo, useEffect } from "react";
import { clashKick, clashPose } from "../motion/combatClash";
import { contactArrival, contactLength, contactRecoil } from "../motion/contactPose";
import { pitch, sceneArtworkKey } from "./boardLayout";
import { publicSpellTitle } from "../motion/publicSpellTitle";
import { pacing } from "../motion/effectLibrary";
import { usePrintOcclusion } from "./usePrintOcclusion";
import { damageHoldMs, dissolveMs } from "../motion/wipePaths";
import { SlabStats } from "./SlabStats";
import { Pucks, type usePuckKit } from "./PermanentBody";
import type { Act } from "../motion/useResolution";

type Leases = Map<string, { texture?: Texture; failed?: boolean }>;
export type { Leases };
export type FaceDetails = { kit: ReturnType<typeof usePuckKit>; shadow: Texture };
const skip = () => {};
const soft = (x: number) => {
  const t = Math.min(1, Math.max(0, x));
  return t * t * (3 - 2 * t);
};
export function spellApproach(act: Act, age: number) {
  const t = soft(age / pacing.takeoff);
  return act.sourceWidth !== undefined ? t : .115 + .885 * t;
}
const vertex = `
  attribute vec3 fragmentCenter;
  attribute float fragmentRandom;
  varying vec2 uvFace;
  varying float entropy;
  uniform float fracture, power, rift, collapse;
  void main(){
    uvFace=uv;entropy=fragmentRandom;
    vec3 p=position;
    float t=fracture;
    vec3 local=p-fragmentCenter;
    float turn=t*(entropy*2.-1.)*11.;
    mat2 rot=mat2(cos(turn),-sin(turn),sin(turn),cos(turn));
    local.xy=rot*local.xy;
    local.xz=rot*local.xz;
    vec3 direction=normalize(fragmentCenter+vec3(.01,.035,.065+entropy*.19));
    p=fragmentCenter+local*(1.-smoothstep(.4,1.,t))+
      direction*power*(.11+.7*entropy)*t+vec3(sin(29.*entropy)*t*.19,-t*t*.43,t*(1.-t)*.85);
    p*=1.-collapse;
    if(rift>.5){
      // Extend the plane past the corners for the outer rim only.
      p.xy*=2.25;
      uvFace=.5+(uv-.5)*2.25;
    }
    gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);
  }
`;
const fragment = `
 varying vec2 uvFace;
 varying float entropy;
 uniform sampler2D image;
 uniform float alpha,fracture,erase,hasPrint,charge,rift,aspect,scorch;
 uniform vec3 glow;
 void main(){
  vec2 p=uvFace;
  vec2 q=abs(p-.5)-vec2(.461,.471);
  if(rift>.5){
    // Keep the original print fixed. Two continuous, antialiased fronts
    // pass through it, leaving only light inside the shrinking aperture.
    float d=length((p-.5)*vec2(1.,aspect));
    float aa=max(.009,fwidth(d));
    float edge=d-mix(.94,-.04,erase);
    float sheet=1.-smoothstep(.026,.038,length(max(q,0.)));
    float ink=sheet*(1.-smoothstep(-aa,aa,edge));
    float core=1.-smoothstep(.004,.011+aa,abs(edge));
    float echo=1.-smoothstep(.002,.008+aa,abs(edge-.086*(1.-erase)));
    float halo=exp(-16.*abs(edge));
    float gain=smoothstep(0.,.14,erase)*(1.-smoothstep(.86,1.,erase));
    float rim=gain*(core+.64*echo+.52*halo);
    if(ink+rim<.001)discard;
    vec3 paper=texture2D(image,p,-.8).rgb;
    vec3 lit=mix(paper,vec3(.91,.97,1.),clamp(1.-ink+rim*1.6,0.,1.));
    gl_FragColor=vec4(lit,max(ink,min(1.,rim))*alpha);
    #include <colorspace_fragment>
    return;
  }
  if(length(max(q,0.))>.032)discard;
  float ring=length(p-.5);
  float n=.5+.25*sin(51.*p.y+cos(38.*p.x))+.25*cos(57.*p.x+sin(33.*p.y));
  float u=.71*p.y+.24*ring+.08*n+.022*sin(p.x*24.+p.y*5.);
  // Lethal spell damage consumes a continuous print from bottom to top.
  // A rolling hot edge fades into wisps without breaking the slab apart.
  if(scorch>.5){
    float x=p.x*17.+sin(p.y*8.+erase*4.);
    float curls=sin(x+erase*5.)+.55*sin(2.7*x-erase*4.)+.21*sin(5.4*x);
    u=.11+.77*p.y+.056*curls+.018*n;
  }
  float edge=u-erase;
  float aa=max(.008,fwidth(edge));
  float paper=scorch>.5 ? smoothstep(-aa,aa,edge) : step(0.,edge);
  if(erase>0. && paper<=0.)discard;
  float fire=erase>0.?1.-smoothstep(.0,.095,abs(edge)):0.;
  if(scorch>.5)fire*=smoothstep(.0,.13,erase)*(1.+exp(-45.*abs(edge)));
  vec3 base=texture2D(image,p,-.8).rgb;
  vec3 outCol=mix(vec3(.032,.064,.077),base,hasPrint);
  float trim=1.-smoothstep(0.,.04,min(.49-abs(p.x-.5),.49-abs(p.y-.5)));
  outCol+=glow*(charge*(.8*trim+.035)+fire*1.65+fracture*(.11+.46*entropy));
  gl_FragColor=vec4(outCol,alpha*paper*(1.-smoothstep(.58,.97,fracture)));
  #include <colorspace_fragment>
 }
`;
export const spellFaceProgram = { vertexShader: vertex, fragmentShader: fragment };
function geometry() {
  const grid = new PlaneGeometry(1, 1, 6, 9);
  for (let i = 0; i < grid.attributes.position.count; i++) {
    const p = grid.attributes.position;
    const x = p.getX(i),
      y = p.getY(i);
    const u = x + (Math.abs(x) < 0.489 ? 0.096 * (Math.sin(i * 72.85) * 0.75) : 0);
    const v = y + (Math.abs(y) < 0.489 ? 0.058 * (Math.cos(i * 39.06) * 0.79) : 0);
    p.setXY(i, u, v);
    grid.attributes.uv.setXY(i, u + 0.5, v + 0.5);
  }
  const sheet = grid.toNonIndexed();
  grid.dispose();
  const positions = sheet.attributes.position;
  const center: number[] = [],
    entropy: number[] = [];
  for (let i = 0; i < positions.count; i += 3) {
    const x = (positions.getX(i) + positions.getX(i + 1) + positions.getX(i + 2)) / 3;
    const y = (positions.getY(i) + positions.getY(i + 1) + positions.getY(i + 2)) / 3;
    for (let n = 0; n < 3; n++) {
      center.push(x, y, 0);
      entropy.push(((i * 211) % 103) / 103);
    }
  }
  sheet.setAttribute("fragmentCenter", new Float32BufferAttribute(center, 3));
  sheet.setAttribute("fragmentRandom", new Float32BufferAttribute(entropy, 1));
  return sheet;
}
export function ResolutionCards({ act, textures, elapsed, kit, shadow }: FaceDetails & { act: Act; textures: Leases; elapsed: () => number }) {
  const sheet = useMemo(geometry, []);
  useEffect(() => () => sheet.dispose(), [sheet]);
  return (
    <>
      {act.hero && <Piece act={act} sheet={sheet} textures={textures} elapsed={elapsed} kit={kit} shadow={shadow} />}
      {act.marks.map((m, i) =>
        m.picture ? (
          <Piece key={m.ref} index={i} act={act} sheet={sheet} textures={textures} elapsed={elapsed} kit={kit} shadow={shadow} />
        ) : null,
      )}
    </>
  );
}
function Piece({
  act,
  sheet,
  textures,
  index,
  elapsed,
  kit,
  shadow,
}: FaceDetails & {
  act: Act;
  sheet: PlaneGeometry | ReturnType<typeof geometry>;
  textures: Leases;
  index?: number;
  elapsed: () => number;
}) {
  const { palette, plan, scale: unit, focus, source, nonce } = act;
  const mark = index == null ? undefined : act.marks[index];
  const route = mark && act.routes.byRef.get(mark.ref);
  const old = mark?.origin;
  const flatWidth = old?.width ?? 0;
  const flatDepth = (old?.height ?? 0) / Math.cos(pitch);
  const badges = useRef<Group>(null);
  const normalStats = useRef<Group>(null), lethalStats = useRef<Group>(null);
  const lethalCombat = !!act.clash && !!mark && mark.to?.zone === "gy" &&
    (mark.ref === act.clash.blocker || mark.ref === act.clash.attacker);
  const lethalSpell = !plan.combat && !!mark?.amount && mark.to?.zone === "gy";
  const lethal = lethalCombat || lethalSpell;
  const marked = lethalSpell ? (old?.card?.damage ?? 0) + mark!.amount! : undefined;
  const canvas = useThree(state => state.gl.domElement);
  useEffect(() => () => {
    if (mark && canvas.dataset.lethalContact === mark.ref) delete canvas.dataset.lethalContact;
  }, [canvas, mark]);
  const shade = useRef<Mesh>(null);
  const turn = old?.card?.landscape ? -Math.PI / 2 : mark?.tapped ? Math.PI / 2 : 0;
  const picture = (mark ? mark.picture : act.hero)!;
  const group = useRef<Group>(null),
    front = useRef<ShaderMaterial>(null),
    back = useRef<Mesh>(null);
  const handedOff = useRef(false);
  const print = sceneArtworkKey(picture.image.card);
  const useTitle = (!mark || !!mark.pickup) && (!print || textures.get(print)?.failed === true);
  const title = useMemo(() => {
    if (!useTitle) return;
    const texture = new CanvasTexture(publicSpellTitle(picture.name));
    texture.colorSpace = SRGBColorSpace;
    return texture;
  }, [useTitle, picture.name]);
  useEffect(() => () => title?.dispose(), [title]);
  const uniforms = useMemo(
    () => ({
      image: { value: null as Texture | null },
      glow: { value: new Color(plan.family === "fizzle" ? fizzleLight : palette.light) },
      hasPrint: { value: 0 },
      charge: { value: 0 },
      scorch: { value: 0 },
      fracture: { value: 0 },
      power: { value: 0.98 },
      erase: { value: 0 },
      rift: { value: 0 },
      collapse: { value: 0 },
      aspect: { value: 1 },
      alpha: { value: 0 },
    }),
    [palette, plan.family],
  );
  const kind =
    mark?.effect ??
    (plan.family === "fizzle" || (plan.family === "counter" && !act.marks.length) ? plan.family : "resolve");
  const interrupted = kind === "counter" && (!act.marks.length || !!mark);
  const dissolving = kind === "exile" || kind === "fizzle" || Boolean(!mark && plan.copy);
  const origin = mark?.position ?? focus;
  const impact = act.impact + (mark?.delay ?? 0);
  useFrame(() => {
    if (!group.current || !front.current || !back.current) return;
    const g = group.current,
      face = front.current.uniforms;
    const age = elapsed(),
      rawHit = age - impact,
      hit = rawHit - (lethalSpell ? damageHoldMs : 0);
    const texture = title ?? (print ? textures.get(print)?.texture : null);
    if (!texture) {
      g.visible = false;
      if (shade.current) shade.current.visible = false;
      return;
    }
    face.image.value = texture ?? null;
    face.hasPrint.value = texture ? 1 : 0;
    const entry = !mark || interrupted;
    // Start at the exact size and angle of the suspended public spell.
    // On crowded tables the original rail pickup is still available.
    const pickupWidth = mark ? mark.pickup?.sourceWidth : act.sourceWidth;
    const suspended = pickupWidth !== undefined;
    const approach = !mark ? spellApproach(act, age)
      : entry ? soft((age - 74) / pacing.takeoff) : 1;
    const isBroken = interrupted || (kind === "destroy" && !plan.combat && !lethalSpell);
    const released = mark || interrupted || kind === "fizzle";
    const fizzle = kind === "fizzle" ? fizzlePhase(hit) : undefined;
    const retreat = route ? 0 : fizzle ? fizzle.travel : plan.combat ? soft((hit - 54) / 505)
      : soft((released ? hit - 244 : age - pacing.release) / (released ? 459 : 409));
    const top = picture.pileDepth !== undefined;
    if (!route && top && retreat >= 1 && picture.to) {
      act.reveal(picture.to.ref);
      g.visible = false;
      if (shade.current) shade.current.visible = false;
      return;
    }
    const landing = pileLanding(retreat, top && !route);
    const burst = isBroken ? Math.min(1, Math.max(0, hit / pacing.crumble)) : 0;
    const rift = kind === "exile" && !!route;
    const phase = dissolving ? soft(hit / 414) : 0;
    const dying = kind === "fizzle" || interrupted;
    const spark = soft((age - 295) / 255) * (1 - soft((age - 1003) / 245));
    const a = mark ? mark.width : unit;
    const fromWidth = suspended ? pickupWidth / a : mark ? .095 : .18;
    const w = (fromWidth + (1 - fromWidth) * approach) * (1 - retreat) * (old ? a - 3 : a)
      + (picture.width - 3) * retreat;
    const initialHeight = old && mark ? mark.depth - 3 : w * 1.4;
    const h = initialHeight + ((picture.pileDepth ? picture.pileDepth - 3 : w * 1.4) - initialHeight) * retreat;
    const angular = Math.sin(Math.PI * approach);
    const bob = entry ? Math.sin(Math.max(0, age - 390) * 0.006) * unit * 0.022 : 0;
    g.visible = age >= 0 && (!entry || suspended || approach > 0.005) && (top || retreat < 1)
      && (!route || hit < dissolveMs);
    if (shade.current) shade.current.visible = g.visible;
    if (!g.visible) return;
    g.position.copy(mark?.pickup?.source ?? source).lerp(origin, approach).lerp(picture.end, retreat);
    if (kind === "resolve") g.position.x += unit * 0.19 * Math.sin(Math.PI * retreat);
    g.position.y += unit * (0.53 * angular + 0.4 * Math.sin(Math.PI * retreat)) + bob * (1 - retreat);
    if (!entry && !plan.combat && !route) {
      // Lead the impact with a small lift, then drop and rebound on the strike.
      const lift = soft((hit + 180) / 180) * (1 - soft(hit / 130));
      g.position.y += a * ((lift * .19) + .02) * (1 - retreat);
    }
    const jolt = hit > 0 && !plan.combat && !route ? Math.sin(hit * 0.057) * Math.exp(-hit / 83) : 0;
    if (mark) g.position.x += jolt * unit * 0.022;
    if (entry && !mark && !dying) g.position.z += Math.sin(Math.PI * soft((age - 505) / 290)) * unit * 0.081;
    const yaw = (nonce % 2 ? 1 : -1) * angular * 0.41 - 0.055 * spark + retreat * 0.4;
    const tip = suspended ? approach : 1;
    const tilt = entry ? pitch - Math.PI / 2 - 0.18 * (1 - retreat) * tip : -Math.PI / 2 + soft((hit + 176) / 225) * 0.24;
    const roll = entry ? -0.045 * tip - 0.095 * angular : turn * (1 - retreat);
    const settle = top ? soft((retreat - .42) / .58) : 0;
    g.rotation.set(tilt + (-Math.PI / 2 - tilt) * settle, yaw * (1 - settle),
      (roll + retreat * .19 + (mark ? jolt * .16 : 0)) * (1 - settle));
    g.scale.set(w, h, Math.max(2, w * 0.018));
    const dissolved = route ? soft(hit / dissolveMs) : 0;
    if (route) {
      // Even the first painted frame after removal must match the old slab.
      g.position.copy(origin);
      if (mark?.poseScale) g.scale.multiply(mark.poseScale);
      if (mark?.orientation) g.quaternion.copy(mark.orientation);
      else g.rotation.set(-Math.PI / 2, 0, turn);
    } else if (mark?.orientation) {
      g.quaternion.slerp(mark.orientation, 1 - (plan.combat ? retreat : soft((hit + 155) / 225)));
    }
    // A lethal attacker uses the departing face. The rules have already
    // removed its interactive slab, so never reinsert a pickable creature.
    if (act.clash && mark?.ref === act.clash.attacker && age < contactLength) {
      const pose = clashPose(act.clash, age);
      g.position.set(...pose.point);
      g.rotation.set(-Math.PI / 2, 0, pose.yaw + (act.clash.tapped ? Math.PI / 2 : 0));
      g.scale.set(act.clash.width * pose.compression, act.clash.length * pose.compression, 2);
    }
    if (act.clash && mark?.ref === act.clash.blocker && age < contactLength) {
      const force = contactRecoil(age) * (1 - retreat), kick = clashKick(act.clash, force);
      g.position.x += kick.x;
      g.position.z += kick.z;
      g.rotation.x += force * .125;
      g.rotation.z += kick.roll;
    }
    const alpha = route ? 1 - soft((dissolved - .88) / .12) : landing.alpha;
    face.alpha.value = alpha;
    const shatter = route && !rift && !lethalSpell;
    face.scorch.value = lethalSpell ? 1 : 0;
    face.fracture.value = shatter ? .82 * dissolved : burst * landing.fracture;
    face.rift.value = rift ? 1 : 0;
    face.aspect.value = h / w;
    face.collapse.value = shatter ? soft((dissolved - .32) / .68) : 0;
    face.erase.value = rift || lethalSpell ? dissolved : fizzle ? fizzle.erase
      : phase * landing.erase + (!top && kind === "resolve" ? 0.064 * soft((age - 1200) / 240) : 0);
    face.charge.value = lethalSpell ? (rawHit < 0 ? 0 : 1 - soft(rawHit / damageHoldMs))
      : entry ? spark + angular * 0.44 : plan.combat || (route && hit < 0) ? 0 : Math.max(0, 1 - Math.abs(hit) / 120);
    back.current.visible = route ? hit <= 0 : phase < 0.01 && burst < 0.002 && alpha > 0.99;
    // Projected hits omit dead recipients. Switch to a lethal indicator
    // on the exact presented impact frame without guessing damage from power.
    if (lethal && normalStats.current && lethalStats.current) {
      const struck = lethalCombat ? age >= contactArrival : rawHit >= 0;
      if (struck && !lethalStats.current.visible && mark) canvas.dataset.lethalContact = mark.ref;
      normalStats.current.visible = !struck;
      lethalStats.current.visible = struck;
    }
    // Badges clear at contact and never ride the light to the pile.
    if (badges.current) {
      const scale = 1 - (route ? soft(hit / 115) : plan.combat ? soft(retreat / .84) : soft(hit / 275));
      badges.current.visible = scale > .01;
      badges.current.scale.setScalar(scale);
    }
    if (shade.current) {
      shade.current.position.set(g.position.x + 2, -.2, g.position.z + 3);
      shade.current.scale.setScalar(Math.max(.001, 1 - (route ? dissolved : retreat)));
    }
    if (!route && (isBroken || dissolving)) {
      if (!top) {
        g.scale.x *= landing.shrink;
        g.scale.y *= landing.shrink;
      }
    }
  });
  const airborne = !mark || interrupted;
  usePrintOcclusion(group, airborne);
  return (
    <>
    {old && <mesh ref={shade} visible={false} rotation={[-Math.PI/2,0,0]} raycast={skip}>
      <planeGeometry args={[flatWidth + 16, flatDepth + 17]} />
      <meshBasicMaterial map={shadow} transparent depthWrite={false} opacity={.52} />
    </mesh>}
    <group ref={group} visible={false}>
      {old?.card && mark &&
        <group scale={[1 / (mark.width - 3), 1 / (mark.depth - 3), .5]}>
          <group rotation={[0, 0, -turn]}>
            <group ref={badges} rotation={[Math.PI / 2, 0, 0]}>
              {old.card.stats && (lethal ? <>
                <group ref={normalStats}><SlabStats card={old.card} width={flatWidth} depth={flatDepth} /></group>
                <group ref={lethalStats} visible={false}>
                  <SlabStats card={old.card} width={flatWidth} depth={flatDepth} damage={marked} lethal />
                </group>
              </> : <SlabStats card={old.card} width={flatWidth} depth={flatDepth} />)}
              <Pucks row={old} kit={kit} width={flatWidth} depth={flatDepth} />
            </group>
          </group>
        </group>}
      <mesh ref={back} position={[0, 0, -0.58]} raycast={skip}>
        <boxGeometry args={[0.994, 0.992, 1]} />
        <meshStandardMaterial
          color="#121824"
          roughness={0.65}
          metalness={0.38}
          emissive={palette.haze}
          emissiveIntensity={0.12}
        />
      </mesh>
      {/* Compose the suspended face after the additive halo. Intersecting
          glow planes otherwise leave a hard diagonal across the print. */}
      <mesh geometry={sheet} raycast={skip} frustumCulled={false} renderOrder={airborne ? (mark ? 11 : 12) : 3}
        onAfterRender={renderer => {
          if ((mark && !mark.pickup) || handedOff.current) return;
          handedOff.current = true;
          const key = act.nonce + "/" + (mark?.ref ?? plan.sourceRef);
          renderer.domElement.closest("[data-testid=meridian-field]")
            ?.querySelector('[data-spell-pickup="' + CSS.escape(key) + '"]')?.remove();
        }}>
        <shaderMaterial
          ref={front}
          vertexShader={vertex}
          fragmentShader={fragment}
          uniforms={uniforms}
          side={DoubleSide}
          transparent
          depthTest={!airborne}
          depthWrite={false}
          toneMapped={false}
        />
      </mesh>
    </group>
    </>
  );
}

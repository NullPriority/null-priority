import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  Color, IcosahedronGeometry, type Group, type InstancedMesh, type MeshStandardMaterial,
  Object3D, OctahedronGeometry, SRGBColorSpace, Texture, TextureLoader, type BufferGeometry, type ShaderMaterial,
} from "three";
import frost from "../../assets/tabletop/arrival-frost.webp";
import shatter from "../../assets/tabletop/arrival-shatter.webp";
import { freeEdges } from "./entry/aspects";
import { advanceArrival, arrivalContact, arrivalDuration, sampleArrivalPose } from "../motion/planPermanentArrivals";
import { entries, type ArrivalStyle } from "../arrivalAppearance";
import type { ActiveArrival } from "../motion/usePermanentArrivals";
import { pitch, placementFace, rectCenter, screenToWorld, type Size } from "./boardLayout";

import { ManaImpact } from "./ManaImpact";
const decalUrls = { shatter, frost } as const;
const neverHit = () => undefined;

const vertexShader = [
  "varying vec2 vUv;",
  "void main() {",
  "  vUv = uv;",
  "  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);",
  "}",
].join("\n");

// Draw the four fine streaks and flecks in the same coordinates and pass as
// the ground light. Nothing has to rasterize or clip a new overlay at impact.
const fragmentShader = `
  varying vec2 vUv;
  uniform sampler2D decal;
  uniform vec3 tint;
  uniform float fade;
  uniform float spread;
  uniform float textured;
  uniform float landAge;
  uniform float grain;
  uniform vec3 accent;

  vec2 skid(vec2 point, float t, float pixel) {
    vec2 p = abs(point);
    float side = sign(point.x) * .23 + sign(point.y) * .38;
    float seed = fract(grain + side);
    float outward = 1. - pow(1. - t, 3.);
    float x = p.x - .49;
    float slope = (seed - .38) * .42;
    float y = p.y - (.39 + seed * .055) - x * slope;
    float reach = (.31 + .19 * seed) * outward;
    float width = mix(.018, .003, t) * (1. - .65 * smoothstep(0., .42, x));
    float lane = smoothstep(-pixel, pixel, x - t*t*.28)
               * (1. - smoothstep(reach - .04, reach + pixel, x));
    float core = lane * (1. - smoothstep(width, width + pixel, abs(y)));
    float glow = lane * exp(-abs(y) * 32.);
    for (int i = 0; i < 3; ++i) {
      float r = fract(seed * 7.7 + float(i) * .387);
      float travel = (.3 + r * .19) * (1. - (1. - t) * (1. - t));
      vec2 d = vec2(x - travel, y + (.15 - r*.34)*t - .057*float(i) + .09);
      float radius = length(d * vec2(.53, 1.));
      core += 1. - smoothstep(.006, .009 + pixel, radius);
      glow += exp(-radius * 49.);
    }
    return vec2(core, glow) * (1. - smoothstep(.3, 1., t));
  }

  void main() {
    vec2 p = (vUv - .5) * (landAge < 0. ? 1.6 : 2.12);
    float pixel = max(fwidth(p.y), .001);
    vec2 d = abs(p) * 1.25;
    float edge = max(d.x, d.y);
    float rim = exp(-abs(edge - .621) * 32.) * smoothstep(.22, .61, min(d.x, d.y));
    vec4 image = texture2D(decal, p / 1.6 + .5);
    float reveal = 1. - smoothstep(spread - .12, spread + .06, edge);
    float cover = textured * image.a * reveal * .8;
    // The running permanent shader owns its illumination at contact.
    // Keep the rectangular corner highlights only for the land skid.
    float alpha = max(landAge >= 0. ? rim * .46 : 0., cover) * fade;
    vec3 color = mix(tint, image.rgb, cover);
    if (landAge > 0. && landAge < 1. && edge >= .625) {
      vec2 light = skid(p, landAge, pixel);
      float shine = clamp(light.x + light.y * .52, 0., 1.);
      color = mix(color, mix(accent, vec3(1., .95, .76), min(light.x, 1.)), shine);
      alpha = max(alpha, shine);
    }
    gl_FragColor = vec4(color, alpha);
    #include <colorspace_fragment>
  }
`;

export const arrivalProgram = { vertexShader, fragmentShader };

function useDecal(style: ArrivalStyle) {
  const [loaded, setLoaded] = useState<{ style: ArrivalStyle; texture: Texture }>();
  useEffect(() => {
    if (style !== "frost" && style !== "shatter") return;
    let current = true;
    const texture = new TextureLoader().load(decalUrls[style], value => {
      if (!current) { value.dispose(); return; }
      value.colorSpace = SRGBColorSpace;
      setLoaded({ style, texture: value });
    });
    return () => {
      current = false;
      texture.dispose();
    };
  }, [style]);
  return loaded?.style === style ? loaded.texture : undefined;
}

function ArrivalBurst({ cue, size, texture, geometry, slabs, room }: {
  room: readonly [number, number];
  cue: ActiveArrival;
  size: Size;
  texture?: Texture;
  geometry?: BufferGeometry;
  slabs: Map<string, Group>;
}) {
  const { row } = cue;
  const { invalidate, gl } = useThree();
  const ageRef = useRef(-1);
  const shader = useRef<ShaderMaterial>(null);
  const shards = useRef<InstancedMesh>(null);
  const shardMaterial = useRef<MeshStandardMaterial>(null);
  const slab = useRef<Group | undefined>(undefined);
  const cache = useMemo(() => new Object3D(), []);
  const land = cue.landing?.kind === "land";
  const span = land ? 2.12 : 1.6;
  const uniform = useMemo(() => ({
    landAge: { value: land ? 0 : -1 }, grain: { value: (cue.seed % 4096) / 4096 },
    accent: { value: new Color(cue.landing?.tint ?? entries[cue.style].tint) },
    decal: { value: null as Texture | null }, tint: { value: new Color(entries[cue.style].tint) },
    fade: { value: 0 }, spread: { value: 0 }, textured: { value: 0 },
  }), [cue.style, land, cue.seed, cue.landing?.tint]);
  const center = screenToWorld(rectCenter(row), size, placementFace(row));
  const width = row.width, depth = row.height / Math.cos(pitch);
  const count = cue.landing?.kind === "permanent" ? 0 : cue.token ? 9 : 13;
  // Placement dimensions already include the tapped orientation.

  useLayoutEffect(() => {
    const target = cue.token || (cue.delay === 0 && cue.count === 1 && (row.stack?.length ?? 1) === 1)
      ? slabs.get(row.key) : undefined;
    slab.current = target;
    const owner = gl.domElement.ownerDocument.defaultView;
    const wait = owner ? Math.max(0, cue.started - owner.performance.now()) : 0;
    const wake = wait > 0 ? owner?.setTimeout(() => invalidate(), wait) : undefined;
    if (wake === undefined) invalidate();
    return () => {
      owner?.clearTimeout(wake);
      if (target) target.position.y = 0;
      slab.current = undefined;
    };
  }, [cue.delay, cue.count, cue.token, cue.started, row.key, row.stack?.length, slabs, gl, invalidate]);

  useLayoutEffect(() => {
    const material = shader.current;
    if (!material) return;
    material.uniforms.decal.value = texture ?? null;
    material.uniforms.textured.value = texture ? 1 : 0;
    invalidate();
  }, [texture, invalidate]);

  useFrame(() => {
    const clock = gl.domElement.ownerDocument.defaultView?.performance;
    if (!clock) return;
    const now = clock.now();
    const age = cue.sampleAt ?? (cue.clock
      ? advanceArrival(cue.clock, now, cue.started, Boolean(cue.awaitingContact)) : now - cue.started);
    ageRef.current = age;
    const pose = sampleArrivalPose(age);
    if (shader.current) {
      if (land) shader.current.uniforms.landAge.value = Math.max(0, age - arrivalContact) / (arrivalDuration - arrivalContact);
      shader.current.uniforms.fade.value = age < 0 ? 0 : pose.glow;
      shader.current.uniforms.spread.value = .60 + .40 * pose.reveal;
    }
    if (slab.current) slab.current.position.y = age < 0 ? 0 : depth * (cue.token ? pose.arc * .038 : pose.lift);

    const mesh = shards.current, material = shardMaterial.current;
    if (mesh && material) {
      mesh.visible = pose.fragments > .01;
      material.opacity = pose.fragments * .9;
      if (mesh.visible) {
        for (let index = 0; index < count; index++) {
          const sx = index & 1 ? 1 : -1, sz = index & 2 ? 1 : -1;
          const jitter = ((cue.seed + index * 73) % 19) / 19;
          const range = .48 + pose.spread * (.21 + .38 * jitter);
          const angle = jitter * 6.28 + sz;
          const scale = width * (cue.style==="neutral"?.019 + jitter*.017:.035 + jitter*.024);
          cache.position.set(sx * width * range, pose.arc * width * (.17 + jitter * .19),
            sz * depth * (.31 + .17 * jitter + pose.spread * .15));
          cache.rotation.set(angle + pose.spread, angle - pose.arc, pose.spread * 1.4);
          cache.scale.set(scale, scale * (cue.style === "frost" ? 1.9 : .86), scale * .82);
          cache.updateMatrix();
          mesh.setMatrixAt(index, cache.matrix);
        }
        mesh.instanceMatrix.needsUpdate = true;
      }
    }
    if (cue.sampleAt === undefined && age >= 0 && age < arrivalDuration) invalidate();
  }, -1);

  return <group position={[center[0], .12, center[2]]}>
    {cue.landing?.kind==="permanent"&&<ManaImpact room={room} ageRef={ageRef} cue={cue} width={width} depth={depth}/>}
    <mesh rotation={[-Math.PI / 2, 0, 0]} raycast={neverHit}>
      <planeGeometry args={[width * span, depth * span]} />
      <shaderMaterial ref={shader} uniforms={uniform} vertexShader={vertexShader} fragmentShader={fragmentShader}
        transparent depthWrite={false} toneMapped={false} />
    </mesh>
    {geometry && count > 0 && <instancedMesh ref={shards} args={[geometry, undefined, count]} visible={false} frustumCulled={false} raycast={neverHit}>
      <meshStandardMaterial ref={shardMaterial} transparent depthWrite={false} roughness={cue.style === "frost" ? .34 : .72}
        metalness={.18} color={cue.style === "frost" ? "#c5efff" : cue.token ? "#ffeb98" : "#77624c"}
        emissive={cue.token ? cue.landing?.tint : entries[cue.style].tint}
        emissiveIntensity={cue.token ? .86 : cue.style === "frost" ? .38 : .23} />
    </instancedMesh>}
  </group>;
}

export function ArrivalEffects({ active, size, style, slabs, placements = [] }: {
  // Deck preview contains one unopposed card. The game supplies every occupied slot.
  placements?: readonly ActiveArrival["row"][];
  active: readonly ActiveArrival[];
  size: Size;
  style: ArrivalStyle;
  slabs: Map<string, Group>;
}) {
  const texture = useDecal(style);
  const geometry = useMemo(() => ({
    neutral: new OctahedronGeometry(1),
    shatter: new IcosahedronGeometry(1),
    frost: new OctahedronGeometry(1),
  }), []);
  useEffect(() => () => { Object.values(geometry).forEach(asset => asset.dispose()); }, [geometry]);
  const occupied = active.length ? placements.filter(row => row.card && !row.relation).map(row => ({row})) : [];
  return <>{active.filter(cue => !cue.still).map(cue => <ArrivalBurst key={cue.key} cue={cue} size={size} room={freeEdges(cue.row, occupied)}
    texture={texture} slabs={slabs} geometry={geometry[cue.style === "shatter" || cue.style === "frost" ? cue.style : "neutral"]} />)}</>;
}

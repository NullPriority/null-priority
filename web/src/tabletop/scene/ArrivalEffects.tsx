import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  Color, IcosahedronGeometry, type Group, type InstancedMesh, type MeshStandardMaterial,
  Object3D, OctahedronGeometry, SRGBColorSpace, Texture, TextureLoader, type BufferGeometry, type ShaderMaterial,
} from "three";
import frost from "../../assets/tabletop/arrival-frost.webp";
import shatter from "../../assets/tabletop/arrival-shatter.webp";
import { arrivalDuration, sampleArrivalPose } from "../motion/planPermanentArrivals";
import type { ArrivalStyle } from "../arrivalAppearance";
import type { ActiveArrival } from "../motion/usePermanentArrivals";
import { pitch, rectCenter, screenToWorld, type Size } from "./boardLayout";

const decalUrls = { shatter, frost } as const;
const rimColors = { neutral: "#e9c98f", shatter: "#f4a64d", frost: "#9de6ff" };
const neverHit = () => undefined;

const vertexShader = [
  "varying vec2 vUv;",
  "void main() {",
  "  vUv = uv;",
  "  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);",
  "}",
].join("\n");

const fragmentShader = [
  "varying vec2 vUv;",
  "uniform sampler2D decal;",
  "uniform vec3 tint;",
  "uniform float fade;",
  "uniform float spread;",
  "uniform float textured;",
  "void main() {",
  "  vec2 d = abs(vUv - 0.5) * 2.0;",
  "  float edge = max(d.x, d.y);",
  "  float rim = smoothstep(0.59, 0.638, edge) * (1.0 - smoothstep(0.65, 0.74, edge));",
  "  vec4 image = texture2D(decal, vUv);",
  "  float reveal = 1.0 - smoothstep(spread - 0.12, spread + 0.06, edge);",
  "  float cover = textured * image.a * reveal * 0.8;",
  "  float alpha = max(rim * 0.46, cover) * fade;",
  "  gl_FragColor = vec4(mix(tint, image.rgb, cover), alpha);",
  "  #include <colorspace_fragment>",
  "}",
].join("\n");

function useDecal(style: ArrivalStyle) {
  const [loaded, setLoaded] = useState<{ style: ArrivalStyle; texture: Texture }>();
  useEffect(() => {
    if (style === "neutral") return;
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

function ArrivalBurst({ cue, size, texture, geometry, slabs }: {
  cue: ActiveArrival;
  size: Size;
  texture?: Texture;
  geometry?: BufferGeometry;
  slabs: Map<string, Group>;
}) {
  const { row } = cue;
  const { invalidate, gl } = useThree();
  const shader = useRef<ShaderMaterial>(null);
  const shards = useRef<InstancedMesh>(null);
  const shardMaterial = useRef<MeshStandardMaterial>(null);
  const slab = useRef<Group | undefined>(undefined);
  const cache = useMemo(() => new Object3D(), []);
  const uniform = useMemo(() => ({
    decal: { value: null as Texture | null }, tint: { value: new Color(rimColors[cue.style]) },
    fade: { value: 0 }, spread: { value: 0 }, textured: { value: 0 },
  }), [cue.style]);
  const center = screenToWorld(rectCenter(row), size, 0);
  const width = row.width, depth = row.height / Math.cos(pitch);
  const count = cue.style === "neutral" ? 0 : cue.style === "shatter" ? 8 : 5;
  const tilt = row.card?.tapped ? Math.PI / 2 : 0;

  useLayoutEffect(() => {
    const target = cue.delay === 0 && cue.count === 1 && (row.stack?.length ?? 1) === 1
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
  }, [cue.delay, cue.count, cue.started, row.key, row.stack?.length, slabs, gl, invalidate]);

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
    const age = clock.now() - cue.started;
    const pose = sampleArrivalPose(age);
    if (shader.current) {
      shader.current.uniforms.fade.value = age < 0 ? 0 : pose.glow;
      shader.current.uniforms.spread.value = .60 + .40 * pose.reveal;
    }
    if (slab.current) slab.current.position.y = age < 0 ? 0 : depth * pose.lift;

    const mesh = shards.current, material = shardMaterial.current;
    if (mesh && material) {
      mesh.visible = pose.fragments > .01;
      material.opacity = pose.fragments * .9;
      if (mesh.visible) {
        for (let index = 0; index < count; index++) {
          const angle = (index / count + (cue.seed % 97) / 97) * Math.PI * 2;
          const range = .57 + pose.spread * .15;
          const jitter = ((cue.seed + index * 73) % 19) / 19;
          const scale = width * (.036 + jitter * .021);
          cache.position.set(Math.cos(angle) * width * range, pose.arc * width * (.11 + jitter * .13),
            Math.sin(angle) * depth * range);
          cache.rotation.set(angle + pose.spread, angle - pose.arc, pose.spread * 1.4);
          cache.scale.set(scale, scale * (cue.style === "frost" ? 1.9 : .86), scale * .82);
          cache.updateMatrix();
          mesh.setMatrixAt(index, cache.matrix);
        }
        mesh.instanceMatrix.needsUpdate = true;
      }
    }
    if (age >= 0 && age < arrivalDuration) invalidate();
  });

  return <group position={[center[0], .12, center[2]]} rotation={[0, tilt, 0]}>
    <mesh rotation={[-Math.PI / 2, 0, 0]} raycast={neverHit}>
      <planeGeometry args={[width * 1.6, depth * 1.6]} />
      <shaderMaterial ref={shader} uniforms={uniform} vertexShader={vertexShader} fragmentShader={fragmentShader}
        transparent depthWrite={false} toneMapped={false} />
    </mesh>
    {geometry && count > 0 && <instancedMesh ref={shards} args={[geometry, undefined, count]} visible={false} frustumCulled={false} raycast={neverHit}>
      <meshStandardMaterial ref={shardMaterial} transparent depthWrite={false} roughness={cue.style === "frost" ? .34 : .72}
        metalness={.18} color={cue.style === "frost" ? "#c5efff" : "#77624c"} emissive={rimColors[cue.style]}
        emissiveIntensity={cue.style === "frost" ? .38 : .23} />
    </instancedMesh>}
  </group>;
}

export function ArrivalEffects({ active, size, style, slabs }: {
  active: readonly ActiveArrival[];
  size: Size;
  style: ArrivalStyle;
  slabs: Map<string, Group>;
}) {
  const texture = useDecal(style);
  const geometry = useMemo(() => ({
    shatter: new IcosahedronGeometry(1),
    frost: new OctahedronGeometry(1),
  }), []);
  useEffect(() => () => { Object.values(geometry).forEach(asset => asset.dispose()); }, [geometry]);
  return <>{active.filter(cue => !cue.still).map(cue => <ArrivalBurst key={cue.key} cue={cue} size={size}
    texture={texture} slabs={slabs} geometry={cue.style === "neutral" ? undefined : geometry[cue.style]} />)}</>;
}

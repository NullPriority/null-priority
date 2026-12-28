import { useLayoutEffect } from "react";
import { useThree } from "@react-three/fiber";
import {
  AdditiveBlending, Color, DoubleSide, Group, InstancedMesh, Mesh, MeshBasicMaterial, MeshStandardMaterial,
  Light, PlaneGeometry, PointLight, Scene, ShaderMaterial, type Material,
} from "three";
import { spellFaceProgram } from "./ResolutionCards";
import { sweepProgram } from "./SweepFront";
import { streakFragment, streakVertex } from "./arrivalShaders";
import { growthProgram } from "./ImpactGrowth";
import { pressureShader } from "./entry/pressureShader";
import { flameProgram } from "./ImpactFire";
import { mistProgram } from "./ImpactMist";
import { impactProgram } from "./ManaImpact";
import { arrivalProgram } from "./ArrivalEffects";
import { reducedMotionQuery } from "../../reducedMotion";

function effectMaterials() {
  const geometry = new PlaneGeometry(1, 1);
  // Growth meshes have position, pigment and sprout attributes but no
  // normals. Three distinguishes them even for an unlit shader.
  const growth = new PlaneGeometry(1, 1).deleteAttribute("normal");
  const group = new Group();
  const materials: Material[] = [];
  const instances: InstancedMesh[] = [];
  function add(material: Material, instanced = false, tinted = true, shape = geometry) {
    materials.push(material);
    if (instanced) {
      const mesh = new InstancedMesh(geometry, material, 1);
      if (tinted) mesh.setColorAt(0, new Color());
      instances.push(mesh);
      group.add(mesh);
    } else {
      group.add(new Mesh(shape, material));
    }
  }
  {
    add(new ShaderMaterial({ ...pressureShader, side: DoubleSide, transparent: true, forceSinglePass: true, depthWrite: false, toneMapped: false }), false, false, growth);
    add(new ShaderMaterial({ ...growthProgram, side: DoubleSide, transparent: true, forceSinglePass: true, depthWrite: false, toneMapped: false }), false, false, growth);
    add(new MeshStandardMaterial({ vertexColors:true, side:DoubleSide, flatShading:true }),true,false);
    add(new ShaderMaterial({ ...mistProgram, transparent: true, depthWrite: false, toneMapped: false }), true, false);
    add(new ShaderMaterial({ ...flameProgram, transparent: true, depthWrite: false, toneMapped: false }), true, false);
    add(new ShaderMaterial({ ...impactProgram, transparent: true, depthWrite: false, toneMapped: false }));
    add(new ShaderMaterial({ ...arrivalProgram, transparent: true, depthWrite: false, toneMapped: false }));
    add(new MeshStandardMaterial({ transparent: true, depthWrite: false }), true, false);
    // Match the coloured instance batches built by StageMeshes.
    add(new MeshStandardMaterial(), true);
    add(new MeshStandardMaterial({ flatShading: true }), true);
    add(new MeshBasicMaterial({ transparent: true, depthWrite: false }), true);
    add(new MeshBasicMaterial({ toneMapped: false }), true);
  }
  {
    const light = { blending: AdditiveBlending, depthWrite: false, transparent: true, toneMapped: false } as const;
    add(new ShaderMaterial({ ...spellFaceProgram, side: DoubleSide, transparent: true, depthWrite: false, toneMapped: false }));
    add(new ShaderMaterial({ ...sweepProgram, ...light }));
    add(new ShaderMaterial({ vertexShader: streakVertex, fragmentShader: streakFragment, ...light }), true);
    add(new MeshBasicMaterial(light), true);
    add(new MeshStandardMaterial({ flatShading: true }), true);
    add(new MeshStandardMaterial());
  }
  const release = () => {
    for (const mesh of instances) mesh.dispose();
    for (const material of materials) material.dispose();
    geometry.dispose();
    growth.dispose();
    group.clear();
  };
  return { group, materials, dispose: release };
}

// These programs belong to the WebGL context, not the current action.
// Retaining one material per variant keeps Three's program reference alive
// after the last spark disappears. No card image enters this cache.
export function useSpellPrograms(enabled: boolean) {
  const { gl, scene, camera } = useThree();
  useLayoutEffect(() => {
    if (!enabled) return;
    const canvas = gl.domElement, doc = canvas.ownerDocument;
    const owner = doc.defaultView;
    if (!owner) return;
    const media = reducedMotionQuery(owner);
    let release: (() => void) | undefined;
    let disposed = false;
    let pending = 0;
    function clear() {
      if (pending) owner!.cancelAnimationFrame(pending);
      pending = 0;
      release?.();
      release = undefined;
      delete canvas.dataset.motionPrograms;
    }
    function prepare() {
      if (disposed || release || pending || doc.hidden || media.matches || gl.getContext().isContextLost()) return;
      canvas.dataset.motionPrograms = "warming";
      // Child layout effects still attach the world lights. The program
      // cache key includes their count, even on custom unlit materials.
      pending = owner!.requestAnimationFrame(() => {
        pending = owner!.requestAnimationFrame(compile);
      });
    }
    function compile() {
      pending = 0;
      if (disposed || release || doc.hidden || media.matches || gl.getContext().isContextLost()) return;
      // Obstructions, viewport width and the map determine whether the
      // relic lamp and grove light are present. A different light count
      // produces another program even for a shader that ignores lighting.
      const basis = new Scene();
      basis.environment = scene.environment;
      basis.fog = scene.fog;
      scene.traverseVisible(object => {
        if (object instanceof Light && !(object instanceof PointLight) && object.layers.test(camera.layers)) {
          basis.add(object.clone(false));
        }
      });
      const variants = Array.from({ length: 3 }, (_, count) => {
        const batch = effectMaterials();
        for (let i = 0; i < count; i++) batch.group.add(new PointLight(0xffffff, 0));
        return batch;
      });
      const dispose = () => {
        for (const variant of variants) variant.dispose();
        basis.clear();
      };
      release = dispose;
      const current = () => !disposed && release === dispose && !gl.getContext().isContextLost();
      async function warm() {
        const parallel = gl.extensions.has("KHR_parallel_shader_compile");
        const jobs = variants.map(async ({ group, materials }) => {
          if (parallel) {
            try { await gl.compileAsync(group, camera, basis); }
            catch { if (current()) gl.compile(group, camera, basis); }
          } else gl.compile(group, camera, basis);
          if (!current()) return;
          // Uniform and attribute discovery can block the first draw too.
          for (const material of materials) {
            const program = (gl.properties.get(material) as { currentProgram?: {
              getUniforms?: () => unknown; getAttributes?: () => unknown;
            } }).currentProgram;
            program?.getUniforms?.();
            program?.getAttributes?.();
          }
        });
        await Promise.all(jobs);
        if (current()) canvas.dataset.motionPrograms = "ready";
      }
      void warm().catch(() => {
        if (current()) canvas.dataset.motionPrograms = "fallback";
      });
    }
    canvas.addEventListener("webglcontextlost", clear);
    canvas.addEventListener("webglcontextrestored", prepare);
    doc.addEventListener("visibilitychange", prepare);
    media.addEventListener("change", prepare);
    prepare();
    return () => {
      disposed = true;
      canvas.removeEventListener("webglcontextlost", clear);
      canvas.removeEventListener("webglcontextrestored", prepare);
      doc.removeEventListener("visibilitychange", prepare);
      media.removeEventListener("change", prepare);
      clear();
    };
  }, [gl, scene, camera, enabled]);
}

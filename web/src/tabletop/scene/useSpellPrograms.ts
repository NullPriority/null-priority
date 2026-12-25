import { useEffect, useRef } from "react";
import { useThree } from "@react-three/fiber";
import {
  AdditiveBlending, Color, DoubleSide, Group, InstancedMesh, Mesh, MeshBasicMaterial, MeshStandardMaterial,
  PlaneGeometry, ShaderMaterial, type Material,
} from "three";
import { spellFaceProgram } from "./ResolutionCards";
import { sweepProgram } from "./SweepFront";
import { streakFragment, streakVertex } from "./arrivalShaders";
import { growthProgram } from "./ImpactGrowth";
import { impactProgram } from "./ManaImpact";
import { arrivalProgram } from "./ArrivalEffects";
import { reducedMotionQuery } from "../../reducedMotion";

// Compile only static shader variants, never prints, without a draw or a
// frame subscription. Arrival / visitor materials can be used on the first
// land play. Defer spell-specific programs until a public response window.
export function useSpellPrograms(visibleSpell: boolean, motionEnabled: boolean) {
  useIdlePrograms(motionEnabled, "arrival");
  useIdlePrograms(visibleSpell, "spell");
}

function useIdlePrograms(enabled: boolean, family: "arrival" | "spell") {
  const { gl, scene, camera } = useThree();
  const retained = useRef<(() => void) | undefined>(undefined);
  useEffect(() => () => {
    retained.current?.();
    retained.current = undefined;
  }, [gl]);
  useEffect(() => {
    if (!enabled || retained.current) return;
    const owner = gl.domElement.ownerDocument.defaultView;
    if (!owner?.requestIdleCallback || !gl.extensions.has("KHR_parallel_shader_compile")) return;
    const media = reducedMotionQuery(owner);
    if (owner.document.hidden || media.matches) return;
    let idle = 0, retries = 0;
    function prepare(time: IdleDeadline) {
      if (!owner || retained.current || owner.document.hidden || media.matches || gl.getContext().isContextLost()) return;
      if (time.timeRemaining() < 3) {
        // An idle notification can arrive at the end of a busy frame. Try
        // another idle slot while the response window is still open.
        if (retries++ < 6) idle = owner.requestIdleCallback(prepare);
        return;
      }
      const geometry = new PlaneGeometry(1, 1);
      const group = new Group();
      const materials: Material[] = [];
      const instances: InstancedMesh[] = [];
      function add(material: Material, instanced = false, tinted = true) {
        materials.push(material);
        if (instanced) {
          const mesh = new InstancedMesh(geometry, material, 1);
          if (tinted) mesh.setColorAt(0, new Color());
          instances.push(mesh);
          group.add(mesh);
        } else {
          group.add(new Mesh(geometry, material));
        }
      }
      if (family === "arrival") {
        add(new ShaderMaterial({ ...growthProgram, side: DoubleSide, transparent: true, depthWrite: false, toneMapped: false }));
        add(new MeshStandardMaterial({ vertexColors:true, side:DoubleSide, flatShading:true }),true,false);
        add(new ShaderMaterial({ ...impactProgram, transparent: true, depthWrite: false, toneMapped: false }));
        add(new ShaderMaterial({ ...arrivalProgram, transparent: true, depthWrite: false, toneMapped: false }));
        add(new MeshStandardMaterial({ transparent: true, depthWrite: false }), true, false);
        // Match the coloured instance batches built by StageMeshes.
        add(new MeshStandardMaterial(), true);
        add(new MeshStandardMaterial({ flatShading: true }), true);
        add(new MeshBasicMaterial({ transparent: true, depthWrite: false }), true);
        add(new MeshBasicMaterial({ toneMapped: false }), true);
      } else {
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
        group.clear();
      };
      retained.current = release;
      // The live scene supplies the actual lights, shadow settings and color space.
      // Use normal lazy compilation on unsupported devices or on a lost context.
      // compileAsync waits for linking, but Three still queries the driver
      // synchronously for logs, uniforms and attributes on the first draw.
      // Finish that discovery here, while these materials are already warm.
      void gl.compileAsync(group, camera, scene).then(() => {
        if (retained.current !== release || owner.document.hidden || media.matches || gl.getContext().isContextLost()) return;
        for (const material of materials) {
          const state = gl.properties.get(material) as { currentProgram?: { getUniforms?: () => unknown } };
          state.currentProgram?.getUniforms?.();
        }
      }).catch(() => {
        if (retained.current === release) {
          release();
          retained.current = undefined;
        }
      });
    }
    idle = owner.requestIdleCallback(prepare);
    return () => owner.cancelIdleCallback(idle);
  }, [enabled, family, camera, gl, scene]);
}

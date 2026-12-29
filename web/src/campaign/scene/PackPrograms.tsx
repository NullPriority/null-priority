import { useFrame, useThree } from "@react-three/fiber";
import { useLayoutEffect, useRef, useState } from "react";
import { Vector4, type Object3D } from "three";

/**
 * The first draw can still specialize a GPU pipeline after compileAsync. Draw each
 * layer in a tiny viewport before showing the packet. The visible animation uses the
 * normal Fiber render loop after this one-off barrier releases.
 */
function Prepare({ done }: { done: () => void }) {
  const { gl, scene, camera, invalidate } = useThree();
  const queue = useRef<"compile" | "prime" | "flush">("compile");
  const fence = useRef<WebGLSync | null>(null);
  const submitted = useRef(0);
  const context = gl.getContext() as WebGL2RenderingContext;

  useLayoutEffect(() => {
    let active = true;
    const release = () => {
      if (!active) return;
      active = false;
      window.clearTimeout(timer);
      queue.current = "prime";
      invalidate();
    };
    const timer = window.setTimeout(release,1600);
    try {
      if (gl.extensions.has("KHR_parallel_shader_compile")) void gl.compileAsync(scene,camera).then(release,release);
      else release();
    }
    catch { release(); }
    return () => {
      active = false;
      window.clearTimeout(timer);
      if (fence.current) context.deleteSync(fence.current);
      fence.current = null;
    };
  }, [gl,scene,camera,context,invalidate]);

  useFrame(() => {
    if (queue.current === "compile" || context.isContextLost()) return;
    if (queue.current === "prime") {
      const hidden: Object3D[] = [];
      scene.traverse(object => {
        if (!object.visible) { hidden.push(object); object.visible = true; }
      });
      const viewport = gl.getViewport(new Vector4());
      const painted = scene.onAfterRender;
      gl.domElement.dataset.preparing = "true";
      scene.onAfterRender = () => {};
      try {
        gl.setViewport(0,0,12,12);
        gl.render(scene,camera);
      } finally {
        gl.setViewport(viewport);
        hidden.forEach(object => { object.visible = false; });
        scene.onAfterRender = painted;
        delete gl.domElement.dataset.preparing;
      }
      fence.current = context.fenceSync(context.SYNC_GPU_COMMANDS_COMPLETE,0);
      context.flush();
      submitted.current = performance.now();
      queue.current = "flush";
      invalidate();
      return;
    }
    if (fence.current && performance.now()-submitted.current < 190 &&
        context.clientWaitSync(fence.current,0,0) === context.TIMEOUT_EXPIRED) {
      invalidate();
      return;
    }
    done();
  },1);
  return null;
}

export function PackPrograms() {
  const [ready,setReady] = useState(false);
  const invalidate = useThree(state => state.invalidate);
  useLayoutEffect(() => { if (ready) invalidate(); },[ready,invalidate]);
  return ready ? null : <Prepare done={() => setReady(true)} />;
}

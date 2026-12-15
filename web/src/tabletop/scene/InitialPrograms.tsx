import { useCallback, useLayoutEffect, useState } from "react";
import { useFrame, useThree } from "@react-three/fiber";

const deferDraw = () => {};

// A positive render priority defers Fiber's automatic draw while the
// driver compiles the opening materials in parallel. The DOM controls,
// private hand and 2D hit targets keep working during this short window.
function ProgramBarrier({release}: {release: () => void}) {
  const gl = useThree(state => state.gl);
  const scene = useThree(state => state.scene);
  const camera = useThree(state => state.camera);
  useFrame(deferDraw, 1);
  useLayoutEffect(() => {
    const owner = gl.domElement.ownerDocument.defaultView!;
    let live = true;
    const finish = () => {
      if (!live) return;
      live = false;
      owner.clearTimeout(timer);
      release();
    };
    // Do not leave a blank canvas when a driver never signals completion.
    const timer = owner.setTimeout(finish, 2400);
    try {
      void gl.compileAsync(scene, camera).then(finish, finish);
    } catch {
      finish();
    }
    return () => { live = false; owner.clearTimeout(timer); };
  }, [gl, camera, scene, release]);
  return null;
}

export function InitialPrograms() {
  const gl = useThree(state => state.gl);
  const invalidate = useThree(state => state.invalidate);
  const [pending, setPending] = useState(() => gl.extensions.has("KHR_parallel_shader_compile"));
  useLayoutEffect(() => { if (!pending) invalidate(); }, [pending, invalidate]);
  const release = useCallback(() => setPending(false), []);
  return pending ? <ProgramBarrier release={release} /> : null;
}

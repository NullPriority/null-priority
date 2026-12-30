import type { RootState } from "@react-three/fiber";

// When a moving slab leaves the pointer behind, the browser sends no
// pointermove. Re-pick once at rest, only for an unobstructed canvas.
export function refreshHover(state: RootState) {
  const pointer = state.internal.lastEvent.current;
  const canvas = state.gl.domElement;
  if (pointer?.type === "pointermove" && pointer.buttons === 0 &&
      canvas.ownerDocument.elementFromPoint(pointer.clientX, pointer.clientY) === canvas) {
    state.scene.updateMatrixWorld();
    state.events.update?.();
  }
}

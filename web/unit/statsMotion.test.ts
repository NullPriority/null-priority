import { strict as assert } from "node:assert";
import { test } from "node:test";
import { Group, Mesh, Vector3 } from "three";
import { placeSlabLabels, puckPose, statPose } from "../src/tabletop/scene/slabLabelPose.ts";

const turn = Math.PI / 2;
const close = (a: number, b: number) => assert.ok(Math.abs(a - b) < 1e-8, a + " vs " + b);

function world(width: number, depth: number, puck: boolean, yaw: number) {
  const slab = new Group(), face = new Group(), mesh = new Mesh();
  const pose = (w: number, d: number) => puck ? puckPose(w, d, 9, 6) : statPose(w, d, 3.2);
  mesh.userData.slabLabel = { rest: pose(width, depth), opposite: pose(depth, width), puck };
  if (!puck) mesh.rotation.x = -turn;
  slab.add(face);
  face.add(mesh);
  slab.rotation.y = yaw;
  placeSlabLabels(slab, yaw);
  slab.updateMatrixWorld();
  return {
    center: mesh.getWorldPosition(new Vector3()),
    right: new Vector3(1, 0, 0).transformDirection(mesh.matrixWorld),
    scale: mesh.scale,
  };
}

for (const puck of [false, true]) {
  test((puck ? "keyword puck" : "stat plate") + " slides and turns continuously on tap and reversal", () => {
    for (const [w, d] of [[40, 56], [98, 137]]) {
      const original = world(w, d, puck, 0);
      const dest = world(d, w, puck, 0);
      for (const t of [0, .07, .24, .5, .72, .91, 1]) {
        const forward = world(d, w, puck, (t - 1) * turn);
        const reverse = world(w, d, puck, t * turn);
        close(forward.center.distanceTo(reverse.center), 0);
        close(forward.right.distanceTo(reverse.right), 0);
        close(forward.scale.distanceTo(reverse.scale), 0);
        if (t === 0 || t === 1) {
          close(forward.center.distanceTo((t ? dest : original).center), 0);
          close(forward.right.x, 1);
        } else {
          assert.ok(forward.center.distanceTo(original.center) > 0);
          assert.ok(forward.center.distanceTo(dest.center) > 0);
          assert.ok(forward.right.x > .98);
        }
      }
    }
  });
}

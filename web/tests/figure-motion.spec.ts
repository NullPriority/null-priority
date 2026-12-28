import { expect, test } from "@playwright/test";
import type { Mesh } from "three";

test("the sculpted figures meet at both claps and keep the supporting hoof planted", async ({ page }) => {
  // Use the production sculptors, including the Keeper's SVG and the actual
  // morphed fingers. The joint-only unit rig cannot detect these collisions.
  await page.goto("/tabletop-showcase?showcase=1");
  const samples = await page.evaluate(async () => {
    const load = (path: string) => import("/src/tabletop/" + path);
    const { figures } = await load("motion/figureCatalog.ts") as typeof import("../src/tabletop/motion/figureCatalog");
    const { sculptFigure } = await load("scene/characters/RosterAvatar.tsx") as typeof import("../src/tabletop/scene/characters/RosterAvatar");
    const { perform } = await load("scene/characters/motion.ts") as typeof import("../src/tabletop/scene/characters/motion");
    const { beginCue, advanceCue } = await load("scene/characters/poseTransition.ts") as typeof import("../src/tabletop/scene/characters/poseTransition");
    const rows: { model: string; contact: number; drift: number }[] = [];
    for (const detail of ["small", "table", "studio"] as const) for (const id of figures) {
      const { rig, root } = sculptFigure(id, detail, true);
      const point = root.position.clone();
      perform(rig, "laugh", .29);
      const lids = () => rig.eyes.flatMap(eye => eye.children.flatMap(node => (node as Mesh).morphTargetInfluences ?? []));
      const smile = lids();
      const hit = beginCue(rig, undefined, "hit", 0, true);
      advanceCue(rig, hit, 0);
      if (lids().some((weight, i) => Math.abs(weight - smile[i]) > 1e-6)) {
        throw new Error(id + " loses smile on the first frame of recoil");
      }
      let contact = 0, drift = 0;
      if (id === "hart" || id === "ram") {
        for (const arm of rig.arms) {
          const free = arm.s === (id === "hart" ? 1 : -1);
          const intervals = free ? [[.44, .477], [.734, .797]] : [[.17, .805]];
          for (const [start, end] of intervals) {
            const anchor = point.clone();
            for (let step = 0; step <= 40; step++) {
              perform(rig, "challenge", start + (end - start) * step / 40);
              root.updateMatrixWorld();
              point.set(0, -.104, .05).applyMatrix4(arm.curl.matrixWorld);
              if (!step) anchor.copy(point);
              drift = Math.max(drift, anchor.distanceTo(point));
            }
          }
        }
      } else if (id !== "drake" && id !== "owl") {
        for (const t of [.31, .34, .63, .66]) {
          perform(rig, "nice_play", t);
          root.updateMatrixWorld();
          for (const arm of rig.arms) {
            const chest = arm.socket.parent!.matrixWorld.clone().invert();
            let edge = Infinity;
            arm.palm.traverseVisible(node => {
              const mesh = node as Mesh;
              if (!mesh.isMesh) return;
              for (let i = 0; i < mesh.geometry.attributes.position.count; i++) {
                mesh.getVertexPosition(i, point);
                point.applyMatrix4(mesh.matrixWorld).applyMatrix4(chest);
                edge = Math.min(edge, point.x * arm.s);
              }
            });
            contact = Math.max(contact, Math.abs(edge));
          }
        }
      }
      rows.push({ model: id + "/" + detail, contact, drift });
    }
    return rows;
  });
  for (const { model, contact, drift } of samples) {
    // In figure units, .004 is less than one pixel at 300 px seat width.
    expect(contact, model + " palm misses or crosses the centre plane").toBeLessThan(.004);
    expect(drift, model + " planted hoof moves").toBeLessThan(.0001);
  }
});

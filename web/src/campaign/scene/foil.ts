import { PlaneGeometry } from "three";
import { clamp } from "./packMotion.ts";

export type Section = -1 | 1 | "strip";
const top = .675, bottom = -.8, width = .5;

/** The two leaves share the same artwork, meeting along a sealed vertical seam. */
export function wrapperPanel(part: Section) {
  const strip = part === "strip";
  const mesh = new PlaneGeometry(1, 1, strip ? 34 : 18, strip ? 4 : 20);
  const uv = mesh.attributes.uv;
  for (let i = 0; i < uv.count; i++) {
    const x = uv.getX(i), y = uv.getY(i);
    const v = strip ? top + y * (.8 - top) : bottom + y * (top - bottom);
    uv.setXY(i, strip ? x : (part === 1 ? .5 : 0) + x * .5, v / 1.6 + .5);
  }
  flexPanel(mesh, part, 0, 0);
  return mesh;
}

/** Roll the strip progressively from the left, then turn each foil leaf around its outside edge. */
export function flexPanel(mesh: PlaneGeometry, part: Section, tear: number, peel: number) {
  const { position, uv } = mesh.attributes;
  for (let i = 0; i < position.count; i++) {
    const u = uv.getX(i), v = uv.getY(i);
    const side = u * 2 - 1;
    const x = side * width;
    const y0 = v * 1.6 + bottom;
    // Matching perforations leave a slightly serrated edge on both sides of the cut.
    const y = y0 + (Math.abs(y0-top) < .001 ? .006 * Math.cos(u * Math.PI * 32) : 0);
    const fluted = Math.abs(y) > .698;
    const crimp = fluted ? .008 * Math.cos(u * Math.PI * 34) : 0;
    const seam = .005 * Math.cos(u * Math.PI * 8) * Math.abs(side);
    const puff = .034 + (1 - side * side) * .048;
    const wrinkle = .004 * Math.sin(v * 41 + Math.abs(side) * 5) * Math.pow(side, 4);
    if (part === "strip") {
      // The attached end stays still. Pulled foil follows a curl before continuing along its tangent.
      const distance = Math.max(0, 1.08 * tear - u);
      const bend = Math.min(2.38, distance / .072);
      const free = Math.max(0, distance - .072 * bend);
      const curl = .072 * (1 - Math.cos(bend));
      const pulled = distance - .072 * Math.sin(bend) - free * Math.cos(bend);
      position.setXYZ(i, x + pulled, y + .37 * distance,
        puff + crimp + seam + curl + free * .165 + wrinkle);
    } else {
      const fromEdge = 1 - Math.abs(side);
      const open = clamp(peel * 1.38 - .29 * (1 - v) - (part === 1 ? .08 : 0));
      const angle = open * (1.693 + fromEdge * .94);
      const radius = width * fromEdge;
      position.setXYZ(i, part * (width - radius * Math.cos(angle)), y + open * radius * (v - .43) * .25,
        puff + crimp + seam + wrinkle + radius * Math.sin(angle));
    }
  }
  position.needsUpdate = true;
  mesh.computeVertexNormals();
  mesh.computeBoundingSphere();
}

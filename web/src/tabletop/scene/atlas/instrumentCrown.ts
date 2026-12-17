import {Group, InstancedMesh, Matrix4, Mesh, Object3D, type MeshStandardMaterial} from "three";
import {Sculpt, metal, tau, type Paint} from "../characters/sculpt";
import type {World} from "../worlds";
import {sanctuaries} from "./sanctuary";

const {sin, cos} = Math;

// The aperture opens on the existing bronze lip. Each blade has a gilded
// spine and two differently cut facets so the sky travels across the fold.
export function instrumentCrown(world: World, material: MeshStandardMaterial) {
  const {form, glass} = sanctuaries[world];
  const sky = form === "armillary", shell = form === "pearl";
  if (!sky && !shell && form !== "prism") return;
  const m = new Sculpt(new Group(), material, "small");
  const crystal: Paint = [glass, .19, .31, .35];
  const hot: Paint = ["#ffedbb", .17, .18, .9];
  if (sky) {
    m.oval(crystal, [0,0,0], [3.9,3.9,3.9], undefined, 9, 6);
    m.oval(hot, [0,2,1], [2.6,2.6,2.6], undefined, 7, 4);
  } else {
    const gold = metal("#daa361");
    m.oval(gold, [0,0,0], [4,2,2], undefined, 8, 5);
    m.loft(crystal, shell
      ? [[0,2,1],[9,8,2],[16,9,2.7],[22,5,2],[26,.3,.2]]
      : [[0,2,1],[6,6,2],[10,7,3],[29,.2,.2]], undefined,
      (u,v) => (.19+.85*v)*(.83+.24*cos(tau*u)), 6, 1);
    m.line(gold, [[0,0,1],[0,10,3],[0,20,2],[0,25,.5]], .72, 1, 5, 1);
    m.oval(hot, [0,23,1], [1.2,2,1.2], undefined, 6, 4);
  }

  const count = sky ? 24 : shell ? 10 : 8;
  const mesh = new InstancedMesh((m.close().children[0] as Mesh).geometry, material, 8*count);
  const joint = new Object3D(), matrix = new Matrix4();
  function pose(index:number, base:Matrix4, t:number, phase:number, energy:number) {
    for (let j=0; j<count; j++) {
      if (sky) {
        // Two opposed inclinations. Sample earlier points on each path so
        // even the tail disappears behind the cage at the correct depth.
        const i = j%12, side = j<12 ? 1 : -1;
        const a = phase + (1.5*t - i*.073)*side + side*1.3;
        const r = 34 + 7*energy;
        joint.position.set(r*cos(a), 42+side*.45*r*sin(a), -8+.88*r*sin(a));
        joint.scale.setScalar((i===0 ? 1 : .57*(1-i/12))*(1+.25*energy));
      } else {
        const a = tau*(j+.5)/count;
        const open = .37+.12*sin(phase+1.8*t+a)+energy*(.91+.16*cos(2*a+t));
        joint.position.set(23*sin(a), 15, 23*cos(a));
        joint.rotation.set(open,a,0,"YXZ");
        joint.scale.setScalar(j%2 ? .78 : 1);
      }
      joint.updateMatrix();
      mesh.setMatrixAt(index*count+j, matrix.multiplyMatrices(base,joint.matrix));
    }
    mesh.instanceMatrix.needsUpdate = true;
  }
  return {mesh, count, pose};
}

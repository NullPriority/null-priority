import { Mesh, Vector3, type BufferAttribute } from "three";
import { brass, gold, metal, satin, shine, sides, silver, tau, type V } from "../../characters/sculpt.ts";
import { PI, at, blade, cos, energy, frost, head, hoop, indices, iron, oldGold, pewter, pillar, pin, point, relic, sin, stations, strut, turn } from "./craft.ts";

export function crypt() {
  const b = head("crypt");
  const jade = metal("#335358"), ash = metal("#867c71"), ghost = shine("#60ffd6", 0.88);
  // An arch with real pierced tracery. The chain hangs forward of the
  // masonry; it and the censer share the support's horizontal spindle.
  for (const side of sides) {
    const x = side * 37;
    pillar(b, jade, x, -14, 50, 8.7);
    turn(b, iron, [[1, 1], [1, 12], [3, 12], [5, 9], [9, 8], [12, 5]], 8, [x, 0, 13]);
    point(b, ghost, x, 10, 13, 4.1);
    strut(b, pewter, [x, 4, 17], [x, 36, -14], 4.8, 2.91);
    strut(b, brass, [x, 6, 19], [x, 34, -10], 1.12, 0.63);
    b.sweep(ash, [[37, 37, -14, 6], [37, 50, -14, 6.7], [30, 58, -14, 7], [13, 65, -14, 4], [0, 74, -14, 4]], side, 12);
    b.sweep(jade, [[34, 32, -7, 4], [29, 53, -6, 3.2], [15, 59, -5, 3], [0, 68, -5, 3]], side, 8);
    b.sweep(brass, [[37, 34, -4, 0.87], [30, 52, -2, 0.75], [14, 61, -1, 0.93], [0, 69, -1, 1]], side, 6);
    point(b, oldGold, x, 48, -14, 7.4);
    point(b, ghost, x, 54, -14, 3.2);
    for (const y of [11, 14, 41]) hoop(b, brass, 8.1, y, 0.82, 12, [x, 0, -14]);
    for (let i = 0; i < 4; i++) {
      const tx = side * (31 - i * 7), ty = 54 + 4 * i;
      strut(b, brass, [tx, ty, -12], [tx - 3 * side, ty + 2, -3], 0.77);
      pin(b, ghost, tx, ty + 2, -3, 1.3);
    }
  }
  strut(b, iron, [0, 70, -14], [0, 70, 12], 4.7, 3.2);
  strut(b, oldGold, [-9, 69, 9], [9, 69, 9], 2.6);
  pin(b, ghost, 0, 72, 8, 2.71);
  const chain = b.branch("censer-hinge", [0, 68, 9]);
  for (let i = 0; i < 4; i++) chain.bezel(i % 2 ? gold : oldGold, [0, -2 - i * 3.16, 0], 1.99, 3.5, 0.8, [0, i % 2 ? PI / 2 : 0, 0], 11);
  const lamp = chain.branch("hanging-cage", [0, -33, 0]);
  turn(lamp, jade, [[-17, 0.01], [-17, 12], [-15, 16], [-10, 16.5], [-8, 12], [-8, 0.01]], 8);
  turn(lamp, oldGold, [[9, 0.01], [10, 14], [11, 15], [14, 9], [19, 4], [20, 0.01]], 8);
  hoop(lamp, pewter, 9, 14, 0.86, 16);
  stations(8, (_, a) => {
    strut(lamp, silver, at(14, 11, a), at(3, 18, a), 0.84, 0.43, 6);
    const [x, , z] = at(9, 14, a + PI / 8);
    pin(lamp, ghost, x, 14, z, 1.48);
  });
  hoop(lamp, gold, 15.25, -11, 1.33, 16);
  hoop(lamp, jade, 12.8, 12, 1.43, 16);
  for (let i = 0; i < 6; i++) {
    const a = (i + 0.5) * tau / 6;
    lamp.sweep(jade, [[-13, 14], [-5, 17], [4, 16], [11, 13]].map(([y, r]) => [...at(r, y, a), 1.3]), 1, 8, [1, 0, 0]);
    const [x, , z] = at(14.2, 0, a);
    pin(lamp, ghost, x, 11, z, 1.6);
  }
  point(lamp, frost, 0, 17, 0, 4.1);
  lamp.close();
  chain.close();
  const soul = lamp.branch("soul");
  soul.sweep(ghost, [[0, -10, 0, 2], [-1, -6, 0, 7], [1, 0, 1, 9], [0, 6, 0, 6], [3, 12, 0, 1.3]], 1, 12);
  soul.sweep(shine("#f0ffea"), [[2, -8, 4, 0.4], [-1, -1, 7, 4], [0, 5, 6, 1], [1, 9, 1, 0.4]], 1, 9);
  soul.close();
  const sparks = indices(3).map(i => {
    const sp = lamp.branch("soul-fragment-" + i);
    pin(sp, ghost, 0, 0, 0, 1.25);
    return sp.close();
  });
  return relic(b, [1410, 615], 76, (t, p) => {
    chain.bone.rotation.z = (0.117 + 0.16 * p) * sin(t * 2.72 + 0.42);
    lamp.bone.rotation.y = t * 0.33 + p * 0.67;
    soul.bone.rotation.y = -t * 1.11 + p;
    sparks.forEach((sp, i) => {
      const a = t * 1.1 + i * tau / 3;
      sp.position.set(20 * sin(a), 5.3 * sin(a * 2) + p * 7, 20 * cos(a));
    });
  });
}

export function library() {
  const b = head("library");
  const wood = metal("#582522"), garnet = metal("#8f3031"), page = satin("#ecc287"), writing = "#754425";
  // The outboard covers rotate around the spine key, never around their
  // centres. A small reserve along the gutter leaves room for the hinge.
  blade(b, wood, [[-4, 1, 35], [-40, 1, 34], [-43, 1, -31], [0, 1, -38], [43, 1, -31], [40, 1, 34], [4, 1, 35]], 2);
  strut(b, brass, [0, 3.9, -38], [0, 3.9, 39], 3.4);
  for (const z of [-38, 38]) pin(b, gold, 0, 3.96, z, 3.22);
  const leaves = sides.map(side => {
    const book = b.branch("folio-" + side, [side * 1, 4, 0]);
    const edge: V[] = [[0, 0.6, -31], [side * 36, 1.2, -33], [side * 41, 1, -28], [side * 42, 1, 27], [side * 36, 1, 33], [0, 0.6, 31]];
    blade(book, garnet, edge, 1.9);
    blade(book, oldGold, edge.map(([x, y, z]) => [x * 0.98, y + 1.37, z * 0.98]), 2.2);
    for (let k = 0; k < 4; k++) {
      blade(book, k % 2 ? page : brass, edge.map(([x, y, z]) => [x * (0.915 - k * 0.012), y + 2.5 + k * 0.77, z * 0.906]), 1.41);
    }
    const surface = (u: number, v: number) => new Vector3(side * (1 + 34 * u), 7 + 2.78 * sin(PI * u) + 0.66 * cos(v * tau) * u, -27 + 54 * v);
    book.grid(page, 16, 12, surface, (_, v) => 0.91 + 0.12 * sin(v * PI), false);
    for (let j = 0; j < 9; j++) {
      const y = 0.14 + j * 0.086;
      const start = j < 3 ? 0.46 : 0.12;
      const end = j === 8 ? 0.52 : 0.91 - 0.07 * sin(j * 5);
      const marks = indices(6).map(k => {
        const p = surface(start + (end - start) * k / 5, y);
        return [p.x, p.y + 0.28, p.z] as V;
      });
      book.line(j === 0 ? garnet : writing, marks, 0.34, 1, 5, 1);
    }
    // Inked initial sits flat on the page, clear of the turning leaf.
    book.bezel(garnet, [side * 10.3, 10, -15], 4, 5.1, 0.62, [PI / 2, 0, 0], 12);
    strut(book, oldGold, [side * 8, 10, -19], [side * 12, 10, -11], 0.48);
    for (const end of [-1, 1]) {
      pin(book, brass, side * 36.8, 5.8, end * 26, 2.1);
      point(book, garnet, side * 36.8, 7.2, end * 26, 1.35);
    }
    for (const end of [-1, 1]) blade(book, gold, [[side * 40, 3, 27 * end], [side * 29, 3, 32 * end], [side * 38, 3, 17 * end]], 1.3);
    return book.close();
  });
  // Curl the moving leaf along the binding. All strips have equal angular
  // arc length, so the paper flexes without stretching its printed surface.
  const curl = b.branch("curling-vellum", [0, 15, 0]);
  const cols = 20, rows = 8;
  curl.grid(satin("#ffe4b0"), cols, rows, (u, v) => new Vector3(33 * u, 0, -26 + v * 52),
    (u, v) => 0.91 + 0.1 * cos(v * 4) + 0.11 * sin(PI * u), false);
  const marks: { first: number; column: number; v: number }[] = [];
  let next = (cols + 1) * (rows + 1);
  for (let j = 0; j < 11; j++) {
    const first = 2 + (j === 0 ? 3 : 0), last = j === 10 ? 13 : 17 - (j % 3);
    for (let k = first; k < last; k++) marks.push({ first: next++, column: k, v: 0.105 + j * 0.076 });
    for (let k = first; k < last; k++) marks.push({ first: next++, column: k, v: 0.122 + j * 0.076 });
    curl.grid(j === 0 ? garnet : writing, last - first - 1, 1, (u, v) => new Vector3(u, 0, v), undefined, false);
  }
  const leaf = curl.close().children.find(n => n instanceof Mesh) as Mesh;
  const vertices = leaf.geometry.attributes.position as BufferAttribute;
  leaf.frustumCulled = false;
  const quill = b.branch("star-quill", [-13, 16, 7]);
  strut(quill, brass, [0, 0, 0], [-14, 21, 0], 0.38, 1.3);
  strut(quill, gold, [-8, 12, 0], [-31, 42, 5], 1.46, 0.29);
  for (const side of sides) {
    quill.sweep(side === 1 ? metal("#728ab7") : satin("#4e7996"),
      [[-7, 14, 0, 0.3], [-12 + side * 2.4, 21 + side * 2.4, 1, 4.2, 1.56], [-21 + side * 3, 31 + side * 3, 3, 5.2, 1.5], [-31, 42, 5, 0.14]], 1, 12);
    for (let n = 0; n < 4; n++) strut(quill, gold, [-14 - n * 3, 21 + n * 4, 3], [-17 + side * 6 - n * 3, 24 + side * 4 + n * 4, 4], 0.32, 0.14, 5);
  }
  point(quill, shine("#ffc158"), 0, -0.68, 0, 1.44);
  quill.close();
  return relic(b, [1400, 664], 74, (t, p) => {
    const q = energy(p);
    leaves.forEach((leaf, i) => leaf.rotation.z = sides[i] * (0.078 + 0.054 * q));
    for (let v = 0; v <= rows; v++) {
      let x = 0, y = 0;
      for (let u = 0; u <= cols; u++) {
        vertices.setXYZ(v * (cols + 1) + u, x, y, -26 + 52 * v / rows);
        const theta = 0.51 + 1.88 * q + 0.237 * sin(PI * ((u / cols) - 0.5)) + 0.048 * cos(t * 1.71 + v / rows);
        x += 33 / cols * cos(theta);
        y += 33 / cols * sin(theta);
      }
    }
    for (const mark of marks) {
      const i = mark.column, j = Math.min(rows - 1, Math.floor(mark.v * rows));
      const idx = (cols + 1) * j + i, amount = mark.v * rows - j;
      const x = vertices.getX(idx) * (1 - amount) + vertices.getX(idx + cols + 1) * amount;
      const y = vertices.getY(idx) * (1 - amount) + vertices.getY(idx + cols + 1) * amount;
      const dx = vertices.getX(idx + 1) - vertices.getX(idx);
      const dy = vertices.getY(idx + 1) - vertices.getY(idx);
      vertices.setXYZ(mark.first, x - dy * 0.077, y + dx * 0.077, -26 + mark.v * 52);
    }
    vertices.needsUpdate = true;
    leaf.geometry.computeVertexNormals();
    const lifted = Math.min(1, q * 3.6);
    quill.bone.position.set(-15 + 3.8 * sin(5 * t) * (1 - lifted) - 4 * lifted, 15.3 + 13 * lifted, 7 + 25 * lifted + 2.6 * sin(t * 8));
    quill.bone.rotation.y = -0.26 * lifted - 0.42;
  });
}

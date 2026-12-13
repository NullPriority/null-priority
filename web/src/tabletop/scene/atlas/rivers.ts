import { around, polar, tau, type Point, type Brush } from "./atelier";

export function rivers(b: Brush) {
  const {
    world,
    p,
    c,
    rnd,
    j,
    one,
    sin,
    cos,
    at,
    stroke,
    shape,
    oval,
    ring,
    grad,
    haze,
    leaf,
    gem,
    pebble,
    sparks,
    spin,
    centre,
    shore,
  } = b;
  if (world === "paper") return ocean(b);
  const ice = world === "glacier",
    reef = world === "reef";
  for (let i = 0; i < 68; i++) {
    const x = rnd(1600),
      y = rnd(1000);
    if (!ice) {
      at(
        x,
        y,
        -0.12,
        () => {
          for (let k = 0; k < 3; k++) ring(0, 0, 15 + 18 * k + rnd(44), p.glint + "31", 1.5, 0.2, rnd(5) + 0.4);
        },
        1,
        0.36,
      );
      const width = 30 + rnd(74);
      shape(
        [
          [x, y],
          [x + width, y],
          [x - 107, y + 514],
          [x - 288, y + 430],
        ],
        grad(x, y, x - 105, y + 328, "#9eedff16", "#9eedff00"),
      );
    } else {
      let node: Point = [x, y];
      for (let k = 0; k < 8; k++) {
        const next: Point = [node[0] + j(75), node[1] + j(60)];
        stroke([node, next], "#05223970", 3);
        stroke([node, [next[0] + 1, next[1] + 1]], "#b2fffc44", 1.5);
        node = next;
      }
    }
  }
  seabed(b);
  if (ice) {
    for (let k = 0; k < 4; k++)
      for (let i = 0; i < 150; i++) {
        const x = 11 * i,
          y = 140 + sin(i / 12 + k * 0.42) * 123 + k * 33;
        const stripe = grad(x, y, x, y - 233, k % 2 ? "#81ffd925" : "#91c9ff21", "#aabaff00");
        shape(
          [
            [x, y],
            [x + 12, y + 9],
            [x + 61, y - 246],
            [x + 17, y - 257],
          ],
          stripe,
        );
      }
    centre(
      () =>
        spin(6, () => {
          stroke(
            [
              [65, 0],
              [238, 0],
            ],
            p.edge,
            5,
          );
          for (let k = 0; k < 3; k++) {
            const x = 77 + k * 45;
            stroke(
              [
                [x + 42, -36],
                [x, 0],
                [x + 42, 36],
              ],
              p.edge,
              4,
            );
          }
          shape(
            [
              [237, 0],
              [255, -12],
              [277, 0],
              [255, 12],
            ],
            p.fire,
          );
        }),
      0.38,
    );
  } else if (reef) {
    centre(() => {
      // Keep the medallion clear inside the first turn of the nautilus.
      ring(0, 0, 98, p.glint, 0.9);
      ring(0, 0, 102, p.edge, 2);
      const spiral = (t: number) => polar(0, 0, 109 + 10.7 * t, t);
      for (let i = 0; i < 66; i++) {
        const a = i * 0.217;
        const path = Array.from({ length: 9 }, (_, k) => spiral(a + k * 0.0275));
        stroke(path, p.edge, 2.7);
        if (i >= 29) {
          const arc = Array.from({ length: 12 }, (_, n): Point =>
            polar(0, 0, 109 + 10.7 * (a - tau + (tau * n) / 11), a + 0.21 * sin((n * Math.PI) / 11)),
          );
          stroke(arc, p.edge + "91", 1.4);
        }
      }
    }, 0.37);
  } else {
    centre(() => {
      ring(0, 0, 98, p.glint, 1.5);
      spin(5, () => {
        const petal = around(48, (_, a) => [186 + 82 * cos(a), 74 * sin(a) * (1 - 0.24 * cos(a))]);
        shape(petal, "#91e7990d");
        stroke(petal, p.edge, 3, true);
      });
      ring(0, 0, 192, p.edge, 2);
      spin(5, () => {
        gem(186, 0, 6, p.glint);
      });
    }, 0.35);
  }
  shore((s, x) => {
    for (let k = 0; k < 51; k++) {
      const y = rnd(1000),
        u = x(y) + j(66);
      pebble(u, y, 10 + rnd(56), one([p.deep, p.dark, p.tile]));
      if (reef) {
        const tone = one(["#b9545e", "#d78964", "#ac5379", "#e39779", "#47968a"]);
        const branch = (u: number, v: number, l: number, a: number, k: number) => {
          const end = polar(u, v, l, a);
          stroke([[u, v], end], p.dark, k * 2 + 4);
          stroke([[u, v], end], tone, k * 2 + 2.6);
          stroke([[u, v - 1], end], "#ffdeb567", 0.8 + k * 0.31);
          if (k > 0) for (const turn of [-1, 1]) branch(...end, l * (0.59 + rnd(0.26)), a + turn * 0.54 + j(0.43), k - 1);
          else oval(...end, 1.82, 1.82, "#ffdec0");
        };
        branch(u, y, 12 + rnd(14), j(0.53), 3);
        for (let k = 0; k < 3; k++) {
          const r = 1 + rnd(5),
            a = u + j(91),
            v = y - rnd(97);
          ring(a, v, r, "#affaf590", 0.92);
          oval(a - r * 0.45, v - r * 0.34, r * 0.25, r * 0.25, "#adffff");
        }
      } else if (ice) {
        for (let i = -1; i <= 1; i++) {
          at(u, y, j(0.7) + i * 0.44, () => {
            const length = 30 + rnd(68),
              d = 8 + rnd(17);
            const tip: Point = [length, 0],
              a: Point = [length * 0.65, -d],
              b: Point = [length * 0.73, d];
            shape([[0, -d], a, tip, b, [1, d]], grad(0, 0, length, 0, "#1c3958", "#508dbd", "#b4fff8"), "#ade5ff");
            shape([tip, a, [0, 0], [length * 0.38, 3]], "#fff7ff62");
            shape([b, [1, d], tip], "#16609f75");
            stroke([[0, -d], a, tip], "#efffffaf", 1.8);
            if (i === 1) sparks(...tip, rnd(3) + 1, "#bcffff");
          });
        }
      } else {
        for (let k = 0; k < 9; k++) leaf(u, y, rnd(46) + 12, 16, rnd(tau), one(["#90b758", "#386650", "#507e3a"]));
      }
    }
    if (world === "jade") {
      for (let n = 0; n < 5; n++) {
        const y = 110 + n * 200 + j(34),
          u = x(y);
        for (let i = -22; i <= 22; i++) {
          const ex = u + i * 1.53;
          const trail = Array.from({ length: 14 }, (_, k): Point => [
            ex + sin(k * 0.45) * 6 + k * 0.7 + j(1.7),
            y + 7 * k - 83,
          ]);
          stroke(trail, i % 2 ? "#cef7dc8c" : "#59d6e87a", 2.1);
          oval(ex + j(9), y + j(8), 3 + rnd(6), 1.4 + rnd(3), "#dbffea68");
        }
        haze(u, y, 73, "#72efbb", 0.55);
        at(
          u,
          y,
          0,
          () => {
            for (let i = 0; i < 4; i++) ring(0, 0, 24 + 13 * i, "#c0ffe67e", 1.3);
          },
          1,
          0.28,
        );
        for (let k = 0; k < 12; k++) pebble(u + j(49), y - 88 + j(9), 12 + rnd(7), "#435e48");
      }
    }
  });
}

// Dark relief beneath the moving fauna. Geometry, caustics and haze share
// the same local shoreline frame, with sharply lit detail at the rim.
function seabed(b: Brush) {
  const { world, c, at, shape, stroke, rnd, j, one, haze, oval, gem, leaf, sin, cos, ring, grad, shore } = b;
  if (world === "paper") return;
  const jade = world === "jade",
    ice = world === "glacier";
  if (!ice) {
    for (let i = 0; i < 74; i++) {
      const x = rnd(1600),
        y = rnd(1000),
        r = rnd(168) + 51;
      haze(x, y, r, i % 3 ? "#02314c" : jade ? "#9adb82" : "#3ab7c6", 0.048 + rnd(0.094));
    }
    // Currents refract the sun into loose branching meshes.
    for (let cluster = 0; cluster < 22; cluster++) {
      const cx = rnd(1520),
        cy = rnd(1040),
        base = rnd(6);
      for (let layer = 0; layer < 4; layer++) {
        const band = Array.from({ length: 26 }, (_, i): Point => [
          cx + i * 8 - 122,
          cy + 14 * layer + 18 * sin(i * 0.31 + base) + 9 * cos(layer + i * 0.58),
        ]);
        stroke(band, jade ? "#c6fec618" : "#97fff71b", 0.61 + rnd(0.9));
      }
    }
    c.save();
    c.lineCap = "round";
    for (let i = 0; i < 16; i++) {
      const x = 130 + i * 101;
      const shade = grad(x, 0, x - 196, 403, "#e0fef42f", "#92edd706", "#a4ffef00");
      shape(
        [
          [x, j(32)],
          [x + 15 + rnd(72), -23],
          [x - 116, 420],
          [x - 379, 544],
        ],
        shade,
      );
    }
    c.restore();
  } else {
    for (let i = 0; i < 56; i++) {
      const x = rnd(1600),
        y = rnd(1000);
      haze(x, y, 48 + rnd(198), i % 3 ? "#8fb4e4" : "#032632", 0.052 + rnd(0.041));
    }
  }
  shore((side, edge) => {
    if (ice) {
      for (let i = 0; i < 19; i++) {
        const y = i * 56 + j(26),
          x = edge(y) + j(34);
        for (let n = 0; n < 25; n++) {
          const a = rnd(2.41) - 0.91,
            r = 29 + rnd(91);
          const u = x + r * cos(a),
            v = y + r * sin(a);
          shape(
            [
              [x, y],
              [u, v],
              [u - 5, v + 1],
              [x + j(17), y + j(14)],
            ],
            grad(x, y, u, v, "#073458", "#3c6b8f", "#acfafc53"),
          );
        }
      }
      return;
    }
    if (jade) {
      for (let i = 0; i < 6; i++) {
        const y = i * 195 + 85 + j(29),
          x = edge(y) + 17;
        // Moss on suspended stone steps defines the depth of the waterfall.
        at(x, y, 0.04 * side, () => {
          haze(0, 19, 132, "#001924", 0.86);
          for (let n = 0; n < 6; n++) {
            const ledge = Array.from({ length: 11 }, (_, k): Point => [-74 + k * 14, 12 * n + sin(k * 0.8) * 5 + j(3)]);
            stroke(ledge, ["#102223", "#072229", "#396453", "#05796b", "#58b094", "#389c8c"][n], 17 - n * 2);
          }
          for (let k = 0; k < 30; k++) {
            const u = j(73);
            if (Math.abs(u) < 26) continue;
            leaf(u, j(13), 16 + rnd(23), 3 + rnd(8), j(1.7), one(["#648341", "#519348", "#589167", "#366132"]));
          }
          for (let k = 0; k < 20; k++) {
            const u = j(23),
              v = j(56);
            stroke(
              [
                [u, v + 16],
                [u * 0.96, v + 42],
                [u + 2, v + 81],
              ],
              "#bbffe65c",
              1 + rnd(1.6),
            );
          }
          haze(0, 46, 76, "#59ffdb", 0.28);
        });
      }
    } else {
      // Layered fans have darker, slower branches underneath their tips.
      for (let i = 0; i < 12; i++) {
        const y = i * 96 + j(31),
          x = edge(y) + j(49);
        const tone = one(["#ac485a", "#985975", "#d47259", "#45958e"]);
        at(x, y, j(0.72), () => {
          haze(0, 11, 102, "#033043", 0.71);
          const fan = (a: number, h: number, k: number) => {
            const xx = h * cos(a),
              yy = h * sin(a);
            const drift = j(6);
            stroke(
              [
                [0, 0],
                [xx * 0.5, yy * 0.42 + drift],
                [xx, yy],
              ],
              "#081f30",
              2 + k * 1.76,
            );
            stroke(
              [
                [0, -2],
                [xx * 0.5, yy * 0.42 + drift - 2],
                [xx, yy - 1],
              ],
              tone,
              0.8 + k * 1.25,
            );
            stroke(
              [
                [0, -1.8],
                [xx * 0.5, yy * 0.42 + drift - 1.8],
                [xx, yy - 0.74],
              ],
              "#ffe4bb83",
              0.78,
            );
            if (k > 0)
              at(xx, yy, 0, () => {
                for (const sign of [-1, 1]) fan(a + sign * (0.35 + rnd(0.42)), h * (0.57 + rnd(0.23)), k - 1);
              });
            else oval(xx, yy, 1.2 + rnd(2), 1.65, "#ffcbac");
          };
          fan(-0.13, rnd(21) + 27, 4);
          for (let k = 0; k < 3; k++) {
            const u = j(38),
              v = j(25);
            oval(u, v + 3, 7.6, 3.7, "#071523");
            gem(u, v, 4.7, one(["#55d8c9", "#c38b7e", "#e1ad67"]));
          }
        });
      }
    }
  });
}

function ocean(b: Brush) {
  const { p, pi, c, rnd, one, sin, cos, j, at, stroke, shape, oval, ring, haze, spin, centre, shore } = b;
  c.fillStyle = b.grad(0, 0, 0, 1010, "#1d3348", "#314c5d", "#0b223c");
  c.fillRect(0, 0, 1600, 1000);
  for (let y = 0; y < 1130; y += 53) {
    const offset = y % 2 === 0 ? 0 : -53;
    for (let x = offset; x < 1680; x += 106) {
      oval(x, y, 53, 53, b.grad(x, y - 48, x, y + 51, "#14344697", "#29475785", "#142334bf"));
      // Let the ink sink into the paper away from the foaming breakers.
      const bright = Math.abs(x-800)+y*.14>573;
      for (let k = 1; k <= 5; k++) ring(x, y, 9.96 * k, bright?"#8fd2db47":"#8fd2db28", 1.48, pi, tau);
    }
  }
  centre(() => {
    for (let i = 0; i < 8; i++) ring(0, 0, 213 + i * 3, p.edge, 0.91);
    const sun = c.createRadialGradient(24, -37, 17, 0, 0, 177);
    sun.addColorStop(0, "#ffc67c");
    sun.addColorStop(0.49, "#cc5638");
    sun.addColorStop(0.91, "#983631");
    sun.addColorStop(1, "#ffbc76");
    oval(0, 0, 175, 175, sun);
    for (let k = 0; k < 132; k++) {
      const a = (k * tau) / 132,
        r = 176 + rnd(24);
      stroke(
        [
          [cos(a) * 176, sin(a) * 176],
          [cos(a) * r, sin(a) * r],
        ],
        "#fbcb8e",
        1.08,
      );
    }
    spin(24, () =>
      shape(
        [
          [186, 0],
          [282, -4],
          [274, 6],
        ],
        "#ffeadd67",
      ),
    );
    for (let i = 0; i < 18; i++)
      stroke(
        [
          [j(119), j(168)],
          [j(185), j(3)],
        ],
        "#f7ac842b",
        2,
      );
  }, 0.42);
  shore((s, x) => {
    for (let n = -1; n < 10; n++) {
      const y = n * 124 + j(25);
      at(x(y) + j(21), y, s * 0.15, () => {
        const points = Array.from({ length: 43 }, (_, i): Point => {
          const a = -i * 0.112;
          return [50 + Math.cos(a) * (30 + i * 1.04), Math.sin(a) * (24 + i * 0.63)];
        });
        const base: Point[] = [
          [-149, 82],
          [-114, 16],
          [-41, -41],
        ];
        shape(
          [...base, ...points.slice().reverse(), [-18, 122], [-136, 138]],
          one(["#375673", "#162e48", "#59829a"]),
          p.edge,
          1,
        );
        for (let k = 0; k < 5; k++) {
          stroke(
            [...base, ...points.slice(4).reverse()].map(([u, v]) => [u - 4 * k, v + 8 * k]),
            "#a8e4e085",
            1.3,
          );
        }
        stroke(points, p.glint, 5);
        for (const [u, v] of points.slice(4, 38)) {
          const r = 2 + rnd(5);
          oval(u + j(6), v + j(6), r, r, "#ffeecf");
          oval(u + 5 + j(14), v + j(22), r * 0.35, r * 0.35, "#f5dfab");
        }
      });
    }
  });
}

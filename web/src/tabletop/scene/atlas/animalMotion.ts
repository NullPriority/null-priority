import type { Motion } from "./WorldMoment";
import { rad, hash, ease } from "./motionMath";

export function animalMotion({ stage, world, t, rare, light, gold, seed }: Motion) {
  const { compose, part, shadow, halo, bar } = stage;
  const { sin, cos, PI: pi } = Math;
  const w = t * rad,
    eyes = "#141327",
    cream = "#fff4cc",
    rim = "#432450";
  if (world === "reef") {
    const n = rare ? 10 : 7;
    for (let i = 0; i < n; i++) {
      const a = 1.2 * w + 0.51 * i,
        r = 33 + hash(i) * 30;
      const x = r * cos(a),
        z = r * sin(a) * 0.74,
        y = 13 + 5 * sin(a * 3);
      shadow(x, z, 9, 5);
      compose(x, y, z, -a - pi / 2, i === 0 ? 1.3 : 0.86, () => {
        const tone = [gold, "#ffcf39", "#7feded", "#ff6d71"][i % 4];
        part("pearl", 0, 0, 0, 12, 5.6, 5.2, tone);
        part("prism", 0, 5, 0, 6, 4, 2, "#ffbf41");
        part("pearl", 2, 0, 0, 2.7, 5.78, 5.37, cream);
        part("prism", -12, 0, 0, 4, 5, 8, tone, Math.sin(w * 6 + i) * 0.75);
        for (const s of [-1, 1]) part("pearl", 7, 3, 2.85 * s, 1.45, 1.4, 1.4, eyes);
        part("light", 8, 4, -2.7, 1, 1, 1, cream);
      });
    }
    return;
  }
  // The articulated maple guardian lives on its own edge path.
  if (world === "maple") return;
  if (world === "jade") {
    const hop = t * 3,
      i = Math.min(2, Math.floor(hop));
    const phase = hop - i;
    const pad = (k: number) => [-60 + k * 40, cos(k * pi + seed) * 29] as const;
    for (let k = 0; k <= 3; k++) {
      const [x, z] = pad(k);
      part("pearl", x, 1.1, z, 16, 2.1, 14, "#228250");
      if (rare || k === 3)
        for (let p = 0; p < 5; p++)
          part(
            "prism",
            x - 8 + cos(p * 1.26) * 4,
            4,
            z - 6 + sin(p * 1.26) * 4,
            3,
            4,
            3,
            p % 2 ? "#fff4fa" : "#ff97be",
            p * 1.26,
          );
    }
    const e = ease((phase - 0.11) * 1.41);
    const [x, z] = pad(i),
      [u, v] = pad(i + 1);
    const leap = 4 * e * (1 - e),
      a = x + (u - x) * e,
      d = z + (v - z) * e;
    shadow(a, d, 8, 5.4);
    halo(x, 1, z, 18 + 17 * phase, light);
    compose(
      a,
      8 + leap * 39,
      d,
      -Math.atan2(v - z, u - x),
      1.26,
      () => {
        part("pearl", 0, 0, 0, 7, 4, 5.6, "#9bb93e");
        part("pearl", 5, 1, 0, 5, 4.3, 6.1, "#6abc37");
        for (const s of [-1, 1]) {
          part("pearl", 5, 4, 3.5 * s, 2.5, 2.8, 2.6, "#ffdd47");
          part("pearl", 6, 5.9, 3.5 * s, 1.3, 1.2, 1.5, eyes);
          part("pearl", -3, 0, 5 * s, 4, 2, 2, "#50a632", s * 0.24);
          bar(-4, -1, s * 5, -5 - leap * 8, -2, s * 7, 1.7, "#97dd38");
        }
      },
      0,
      (0.5 - e) * 0.72,
    );
    return;
  }
  if (world === "dune") {
    const x = sin(w) * 13,
      z = 56 * (t - 0.5);
    shadow(x, z, 21, 27);
    compose(x, 18 + sin(w * 2) * 3, z, 0.18 * sin(w + seed), 1.16, () => {
      const amber = "#c68a3f",
        lapis = "#182e53",
        turquoise = "#247e80";
      // The beetle pushes a sun disc. Segment the feet at the knees so
      // they alternate in groups of three on each side of the body.
      part("pearl", 0, 0, 0, 15, 8, 21, lapis);
      part("pearl", 0, 0, 16, 11, 7, 9, amber);
      part("pearl", 0, 2, 16, 9, 7, 8, lapis);
      part("pearl", 0, 1, 36, 11, 11, 11, rare ? "#f3f6ff" : "#ff981e");
      halo(0, 3, 36, 14, amber);
      part("light", -2, 10, 35, 3, 1, 2.6, "#fff1bb");
      for(let k=0;k<4;k++){
        const a=k*pi*.5+w;
        part("light",13*cos(a),7,36+13*sin(a),1.5,1,1.5,gold);
      }
      for (const s of [-1, 1]) {
        for (let i = 0; i < 3; i++) {
          const a = sin(5 * w + i * pi) * s;
          const k = 12 - i * 12;
          bar(s * 9, 0, k, s * 21, 2, k + a * 3, 1.5, amber);
          bar(s * 21, 2, k + a * 3, s * 25, -7, k + a * 5 + (1 - i) * 7, 1.3, "#259c91");
          part("pearl", s * 25, -7, k + a * 5 + (1 - i) * 7, 1.7, 2, 1.7, amber);
        }
        bar(s * 7, 0, 17, s * 11, 2, 28, 1.6, amber);
        part("pearl", s * 6, 6, 18, 2.4, 2.1, 2, eyes);
        compose(
          s,
          1,
          7,
          0,
          1,
          () => {
            part("pearl", s * 7, 3, -12, 7.7, 6, 15, amber);
            part("pearl", s * 7, 5, -12, 6.4, 5, 13, turquoise);
            bar(s * 6, 10, -3, s * 7, 10, -20, .68, gold, true);
            for(let i=0;i<3;i++)bar(s*6,10,-5-i*5,s*12,8,-8-i*5,.55,amber);
          },
          0,
          s * (0.14 + 0.32 * sin(w * 2)),
        );
      }
      part("prism", 0, 8, 10, 10, 5, 6, amber);
      part("prism", 0, 12, 10, 5, 3, 4, turquoise);
    });
    return;
  }
  const paper = world === "sakura",
    bee = world === "hive";
  const n = bee ? (rare ? 6 : 4) : paper ? (rare ? 4 : 2) : rare ? 3 : 1;
  for (let i = 0; i < n; i++) {
    const a = w + (i * rad) / n,
      r = n === 1 ? 12 : paper ? 53 : i === 0 ? 6 : 48;
    const x = r * sin(a),
      z = r * cos(a) * 0.7;
    shadow(x, z, 13, 11);
    const wing = sin(w * (bee ? 16 : paper ? 4 : 6) + i);
    compose(x, 24 + 11 * sin(w * 2 + i), z, paper ? a + 0.18 : a - 0.4, i === 0 ? 1.12 : 0.68, () => {
      if (paper) {
        // Folded wing roots pivot independently of the neck and beak.
        part("prism", 0, 1, 0, 7, 7, 19, cream);
        part("prism", 0, 6, 17, 2.8, 3, 14, "#f3d5e2", 0, -0.9);
        part("prism", 0, 16, 29, 2, 1.6, 8, "#ad4f35", 0, 0.26);
        part("prism",0,17,24,3.5,2.8,4,cream);
        part("prism",0,12,18,1.8,3,6,"#d4a98f",0,-.86);
        part("prism", 0, 3, -21, 4, 4, 14, "#f6b2cd", 0, 0.26);
      } else {
        const tone = bee ? "#c78535" : rim;
        if(bee){
          part("spire",0,0,-16,2.3,5,2.3,"#42303c",0,-1.57);
          part("prism",0,8,3,4,3,6,"#6c9d98");
        }
        part("pearl", 0, 0, 0, bee ? 8 : 4, 8, 17, tone);
        part("pearl", 0, 2, 13, bee ? 7 : 5, 6, 6, eyes);
        if (bee)
          for (const j of [-8, 0, 8])
            part("pearl", 0, 0, j, 8.2 - Math.abs(j) * 0.12, 8.2 - Math.abs(j) * 0.12, 3, "#301925");
      }
      for (const s of [-1, 1]) {
        const angle = (paper ? 0.43 : bee ? 0.65 : 0.72) + wing * (bee ? 0.55 : paper ? 0.62 : 0.49);
        if (!paper) bar(2 * s, 1, 14, 10 * s, 6, 24, 0.73, gold);
        compose(
          3 * s,
          3,
          0,
          0,
          1,
          () => {
            if (paper) {
              part("prism", 15 * s, 0, -1, 23, 2.3, 12, cream, -s * 0.22);
              part("prism", 13 * s, 0.78, 1, 16, 2.4, 6, "#cf8c91", -s * 0.29);
              bar(5*s,2,-3,28*s,1,3,.57,gold);
              part("prism",s*11,1.4,-5,8,1.14,4,"#ecc89b",-s*.42);
            } else if (bee) {
              part("pearl", 12 * s, 1, -2, 14, 1.2, 5, "#bedcd9", s * 0.5);
              bar(3*s,2,2,21*s,2,-7,.48,"#cf9859");
              bar(10*s,2,-2,13*s,2,0,.4,"#996d47");
              part("pearl", 10 * s, 1, -5, 10, 1.3, 4, "#adcdec", s * 0.96);
            } else {
              for (let k = 0; k < 2; k++) {
                const z = k ? 8 : -9,
                  l = k ? 20 : 15;
                part("prism", s * l, 0, z, l + 4, 3, 13, rim, s * (k ? -0.43 : 0.52));
                part("prism", s * l, 2.3, z, l, 2, 10, k ? "#f65197" : "#7371ee", s * (k ? -0.43 : 0.52));
                part("prism",s*l*1.16,3.6,z,8,1.29,5,k?"#743a58":"#374a84",s*(k?-.44:.52));
                part("light", s * l * 1.21, 4, z, 3.8, 1.2, 2.4, gold);
                bar(1.8*s,3,k?5:-5,s*l*1.2,4,z,.62,"#e9b47b");
                part("light",s*l*1.47,2.1,z,1.3,.54,1.3,"#8fd5da");
              }
            }
          },
          0,
          s * angle,
        );
      }
    });
  }
}

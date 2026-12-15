import { BufferGeometry, Color, Float32BufferAttribute } from "three";

const { sin, cos, PI } = Math;
const tau = PI * 2;

// Angles increase clockwise in table space. Keep the route unwrapped
// until it settles so the spindle never reverses at the south meridian.
export function compassTravel(from: number, x: number, z: number, unit: number) {
  // The keyboard gesture and presses on the pivot advance one rose point.
  if (x * x + z * z < (unit * 21) ** 2) return PI / 4;
  const angle = Math.atan2(x, -z) - from;
  return Math.atan2(sin(angle), cos(angle));
}

export function compassPose(from: number, travel: number, phase: number) {
  if (phase <= 0) return from;
  if (phase >= .69) return from + travel;
  const t = phase / .69;
  // Wind the spring a little even on repeated presses along the same ray.
  const wind = Math.sign(travel || 1) * .115;
  const q = Math.min(1, t / .115);
  const pull = q * q * (3 - 2 * q);
  const u = Math.max(0, (t - .115) / .885);
  const settle = 1 - Math.exp(-8.8 * u) * (cos(13 * u) + 8.8 / 13 * sin(13 * u)) * (1 - u * u);
  return from - wind * pull + (travel + wind) * settle;
}

type V = [number,number,number];

// Single solid rotor in the same units as the engraved rose. Use separate
// vertices at every folded edge so one bevel can flash while its mate stays dark.
export function compassNeedle(small: boolean) {
  const vertices: number[] = [], tints: number[] = [];
  const brass = new Color("#be854a"), gold = new Color("#efc57e"), bronze = new Color("#72452c");
  const iron = new Color("#282832"), deep = new Color("#18434a"), glass = new Color("#57bdb7");
  const ivory = new Color("#fdedbc");
  function face(a: V, b: V, c: V, color: Color, d?: V) {
    function put(p: V) {
      vertices.push(...p);
      tints.push(color.r, color.g, color.b);
    }
    put(a); put(b); put(c);
    if (d) { put(a); put(c); put(d); }
  }
  // Solid turned sections, with signed z offset along the long axis.
  function bezel(z: number, profile: [number,number,Color][], n = small ? 20 : 40) {
    const point = (i: number, j: number): V => {
      const [r,y] = profile[j];
      return [r * sin(i*tau/n), y, z + r * cos(i*tau/n)];
    };
    for (let j=1; j<profile.length; j++) for (let i=0; i<n; i++) {
      const a=point(i,j-1), b=point(i+1,j-1), c=point(i+1,j), d=point(i,j);
      if (!profile[j][0]) face(a,b,d,profile[j][2]);
      else face(a,b,c,profile[j][2],d);
    }
  }
  // Paired longitudinal facets enclose a raised enamel spine. The narrow
  // south shank carries an open balance wheel with light through the bore.
  function blade(length: number, width: number, north: boolean) {
    const rows = [[0, .54], [.23, 1], [.71, .49], [1,.035]];
    for (const side of [-1,1]) for(let i=1;i<rows.length;i++) {
      const rib = (j: number): V[] => {
        const [u,k]=rows[j], z=length*u, x=side*k*width;
        return [[0,5+5*k,z],[x*.74,5+1.65*k,z],[x*.83,5+1.82*k,z],[x,5,z],[x,2,z],[0,2,z]];
      };
      const a=rib(i-1), b=rib(i);
      const paints=north ? [side<0 ? glass : deep, ivory,brass,bronze,iron]
        : [side<0 ? gold : bronze,brass,gold,iron,iron];
      for(let j=0;j<5;j++)face(a[j],b[j],b[j+1],paints[j],a[j+1]);
      if (i===rows.length-1) face(b[0],b[3],b[4],bronze,b[5]);
    }
  }
  blade(-194,15,true);
  blade(91,10,false);
  bezel(111, [[20,2,iron],[20,5,bronze],[17.8,7,gold],[13.4,7,brass],
    [12,5,bronze],[12,2,iron],[20,2,iron]], small ? 16 : 28);
  bezel(0, [[29,0,iron],[30,3,bronze],[28,5,brass],[26,6,gold],[24,6,iron],
    [22,11,bronze],[20,13,gold],[17,13,brass],[15,11,iron],[12,11,deep],[0,11,iron]]);
  bezel(0, [[11,11,bronze],[10,14,brass],[7,16,ivory],[5.6,16,gold],[0,18,glass]], small ? 8 : 12);
  if (!small) for (const z of [-44,-58,-72]) {
    const w = z===-44 ? 3.7 : 2.3;
    face([-w,10,z],[0,10,z-5],[w,10,z],ivory,[0,10,z+5]);
  }
  const shape=new BufferGeometry();
  shape.setAttribute("position",new Float32BufferAttribute(vertices,3));
  shape.setAttribute("color",new Float32BufferAttribute(tints,3));
  shape.computeVertexNormals();
  shape.computeBoundingSphere();
  return shape;
}

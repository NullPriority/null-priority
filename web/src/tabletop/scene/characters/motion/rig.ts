import { ease } from "../../atlas/ease.ts";
import { Euler, Quaternion, Vector3, type Group } from "three";
import type { Figure, Preset } from "../../../motion/figureCatalog.ts";
import type { Arm } from "../body.ts";

export const figureDurations: Record<Preset | "hit", number> = {
  hello: 1370, nice_play: 1190, thanks: 1260, good_game: 1450, taunt: 1370, laugh: 1460,
  surprise: 1000, think: 1630, celebrate: 1550, challenge: 1220, hit: 620,
};

export type Rig = {
  id: Figure; torso: Group; head: Group; arms: Arm[];
  cameo?: Group; glyph?: Group; eyes: Group[]; ears: Group[]; fringe: Group[]; wings: Group[];
  jaw?: Group; stones: Group[]; spell?: Group; brows: Group[];
};

export const temper: Record<Figure, [weight: number, tilt: number, ease: number, lead: number]> = {
  orrery: [.79, .56, .97, -1], golem: [.73, .43, .91, 1], goblin: [1.13, 1.21, 1.24, -1], elf: [.97, .83, 1.03, 1],
  keeper: [.78, .59, .98, 1], rook: [.77, .38, 1.14, -1], hart: [.88, .72, 1.01, 1],
  moth: [1, .98, .93, -1], drake: [.93, .64, 1.24, 1], ram: [.86, .62, 1.09, -1],
  owl: [1.04, 1.22, 1.17, 1], lynx: [1.03, .96, 1.08, -1], fox: [1.1, 1.14, 1.17, 1], sprout: [1.18, 1.28, 1.26, 1],
};

// Relaxed contrapposto leaves the shoulders on the torso. Forearm rests
// use the chest frame from reach(), so all existing emotes return exactly
// to the same pose. Heavy and alert subjects carry less head tilt.
export const repose: Record<Figure, [number, number, number, number]> = {
  keeper: [-.147, .104, -.028, .046], rook: [.19, -.132, .039, .067],
  orrery: [-.052, -.082, .028, -.019], golem: [-.107, .159, -.051, .037], goblin: [.153, -.065, .103, -.035],
  elf: [-.166, .25, -.059, .056], moth: [.137, -.16, .089, -.026],
  drake: [.157, -.189, .039, .068], ram: [-.172, .123, -.063, .017],
  hart: [.166, -.079, -.063, .021], owl: [-.096, .116, .146, -.022],
  fox: [.186, -.106, -.121, .059], lynx: [-.181, .139, -.058, .052],
  sprout: [-.161, .1, .119, -.023],
};

export const tau = 2 * Math.PI;
export const rise = (t: number, a: number, b: number, c: number, d: number) => ease((t - a) / (b - a)) * ease((d - t) / (d - c));
export const beat = (t: number, a: number, b: number) => Math.sin(Math.PI * Math.max(0, Math.min(1, (t - a) / (b - a)))) ** 2;

// Both elbows hang by the ribs. Small differences in shoulder sweep and
// elbow flexion give each figure a distinct line without suggesting a cue.
type Sleeve = Exclude<Figure, "hart" | "ram" | "owl" | "drake">;
type Rest = [upperPitch: number, spread: number, elbowPitch: number, forearmSpread: number];
const stances: Record<Sleeve, [Rest, Rest]> = {
  keeper: [[.021, .104, -.329, -.135], [-.081, .072, -.384, -.143]],
  rook: [[-.132, .13, -.414, -.184], [.048, .086, -.286, -.141]],
  orrery: [[-.06, .16, -.38, -.19], [-.15, .12, -.46, -.22]],
  golem: [[-.054, .049, -.317, -.169], [-.101, .118, -.412, -.183]],
  goblin: [[-.027, .184, -.496, -.239], [-.172, .087, -.468, -.17]],
  elf: [[.063, .152, -.276, -.166], [-.117, .113, -.431, -.172]],
  moth: [[-.082, .074, -.443, -.21], [.018, .052, -.343, -.208]],
  lynx: [[-.076, .091, -.351, -.178], [-.154, .132, -.471, -.22]],
  fox: [[-.114, .066, -.408, -.129], [.043, .098, -.278, -.179]],
  sprout: [[-.137, .085, -.474, -.196], [-.055, .077, -.336, -.166]],
};
const inverse = new Quaternion();
const local = new Quaternion();

function inverseCopy(node: Group) {
  return local.copy(node.quaternion).invert();
}

// Absolute angles describe the desired elbow and wrist directions. Convert them
// back into local parent space, preserving both link lengths at every sample.
export function reach(arm: Arm, lift: number, swing: number, bend: number, spread: number,
  roll: number, twist: number, curl: number, open: number) {
  const { s, upper, lower, palm } = arm;
  const [ux, uz, fx, fz] = stances[arm.id as Sleeve][s > 0 ? 1 : 0];
  // Palm toward the thigh, fingers loose. The wrist turns as the elbow rises.
  const px = -fx * .85, py = 1.41, pz = Math.PI + fz, c = .39;
  const rest = 1 - settle(lift / .87);
  const wrist = 1 - settle(lift / .91);
  arm.socket.position.y = arm.anchor + .027 * Math.min(1, lift);
  arm.mantle.rotation.set(-.105 * lift, 0, s * .128 * lift);
  const long = arm.id === "keeper" || arm.id === "orrery" || arm.id === "rook" || arm.id === "golem" || arm.id === "goblin" || arm.id === "elf";
  const longArc = long ? .228 * lift : 0;
  upper.rotation.set(-.38 - 1.12 * lift + (ux + .38) * rest + longArc, 0, s * (.041 + .721 * swing + (uz - .041) * rest), "ZXY");
  lower.rotation.set(-1.442 + (fx + 1.442) * rest - bend, 0, s * (-.97 + spread + (fz + .97) * rest), "ZXY");
  inverse.copy(lower.quaternion).invert();
  lower.quaternion.premultiply(inverseCopy(upper));
  palm.rotation.set(.32 - .38 * open + (px - .32) * wrist, s * (-.32 + twist + (py + .32) * wrist), s * (1.18 + roll + (pz - 1.18) * wrist), "ZXY");
  palm.quaternion.premultiply(inverse);
  arm.curl.rotation.x = Math.max(.02, 1.37 + curl + (c - 1.37) * wrist);
}

// Two articulated claps. Solve both links in chest space, then convert the
// elbow and palm orientations to their actual parent joints. Shorter arms
// bring the claps closer to the chest instead of stretching toward a target.
const down = new Vector3(0, -1, 0);
const reachVector = new Vector3(), pole = new Vector3(), forearm = new Vector3();
const shoulderTurn = new Quaternion(), elbowTurn = new Quaternion(), palmTurn = new Quaternion();
const palmAngles = new Euler();

export function applaud(arm: Arm, t: number, contact: number) {
  const ready = rise(t, .005, .193, .79, 1);
  reach(arm, 0, 0, 0, 0, 0, 0, 0, 0);
  if (!ready) return;
  const { socket, upper, lower, palm, s, id } = arm;
  const stone = id === "golem";
  // Half-thickness at the facing edge of the glove, palm or stone.
  const contactWidth = stone ? .125 : id === "moth" ? .0625 : id === "goblin" ? .060 :
    id === "elf" ? .0575 : id === "keeper" ? .0625 : .064;
  const gap = contactWidth * upper.scale.x * palm.scale.x;
  const open = 1 - contact;
  socket.position.y = arm.anchor + ready * (.014 + .015 * contact);
  arm.mantle.rotation.z = s * .082 * ready;
  const a = lower.position.length() * upper.scale.y;
  const b = palm.position.length() * upper.scale.y * lower.scale.y;
  const dx = s * (gap + open * (stone ? .235 : .197)) - socket.position.x;
  const level = id === "goblin" ? -.511 : stone ? -.429 :
    id === "sprout" || id === "moth" ? -.384 : -.419;
  const dy = level + .033 * contact + s * .009 - socket.position.y;
  const zLimit = Math.sqrt(Math.max(.001, (a + b - .012) ** 2 - dx * dx - dy * dy));
  const depth = .349 + .026 * contact - socket.position.z;
  // Slow down before full extension, especially on Veilwing's short arms.
  const z = depth < zLimit - .05 ? depth : zLimit - .05 * Math.exp((zLimit - depth) / .05 - 1);
  reachVector.set(dx, dy, z);
  const d = reachVector.length();
  const along = (a * a - b * b + d * d) / (2 * d);
  reachVector.normalize();
  pole.set(.32 * s, -1, .08);
  pole.addScaledVector(reachVector, -pole.dot(reachVector)).normalize()
    .multiplyScalar(Math.sqrt(Math.max(0, a * a - along * along))).addScaledVector(reachVector, along);
  forearm.copy(reachVector).multiplyScalar(d).sub(pole).normalize();
  shoulderTurn.setFromUnitVectors(down, pole.normalize());
  elbowTurn.setFromUnitVectors(down, forearm);
  palmTurn.setFromEuler(palmAngles.set(.15, -s * Math.PI * .5, s * .29 * open, "ZXY"));
  upper.quaternion.slerp(shoulderTurn, ready);
  lower.quaternion.slerp(inverse.copy(shoulderTurn).invert().multiply(elbowTurn), ready);
  palm.quaternion.slerp(inverse.copy(elbowTurn).invert().multiply(palmTurn), ready);
  arm.curl.rotation.x += (.025 - arm.curl.rotation.x) * ready;
}

// Round off the raise so the elbow and wrist don't stop suddenly as
// the shoulder passes its old linear clamp.
function settle(value: number) {
  if (value < .8) return Math.max(0, value);
  if (value >= 1.2) return 1;
  return 1 - 1.25 * (1.2 - value) ** 2;
}

// Fingers extend up the palm's Y axis, hooves and talons down it. Measure
// bending in the forearm frame independently of pronation. Ease into each
// stop so the wrist still follows through near the apex of the wave.
const tip = new Vector3(), correction = new Quaternion(), identity = new Quaternion();
const up = new Vector3(0, 1, 0);
export function guideWrist(arm: Arm) {
  const {id, palm} = arm;
  if (id === "owl") return; // The folded primaries have a carpal hinge.
  const hoof = id === "hart" || id === "ram";
  const axis = hoof || id === "drake" ? up : down;
  const limit = hoof ? 1.48 : id === "drake" ? 1.53 :
    id === "golem" ? 1.52 : id === "rook" || id === "orrery" || id === "keeper" ? 1.27 :
    id === "lynx" || id === "fox" || id === "sprout" ? 1.42 : 1.36;
  tip.copy(up).applyQuaternion(palm.quaternion);
  const bend = axis.angleTo(tip);
  const start = limit - .24;
  if (bend <= start) return;
  const target = start + .24 * Math.tanh((bend - start) / .24);
  correction.setFromUnitVectors(tip, axis).slerp(identity, target / bend);
  palm.quaternion.premultiply(correction);
}

export function look(eye: Group, blink: number, yaw = 0) {
  const amount = Math.max(0, Math.min(1, blink));
  if (eye.userData.closeLid) {
    eye.userData.closeLid(amount);
    eye.rotation.y = yaw * (1 - amount);
    eye.scale.y = 1 + Math.max(0, -blink);
  } else {
    // The Rook has a lit visor instead of a pupil.
    eye.scale.y = 1 - .87 * amount;
  }
}

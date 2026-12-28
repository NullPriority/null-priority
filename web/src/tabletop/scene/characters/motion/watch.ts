import type { Figure } from "../../../motion/figureCatalog.ts";
import { perform } from "./perform.ts";
import { beat, look, rise, type Rig } from "./rig.ts";

const glanceSpan: Record<Figure, number> = {
  keeper: .214, rook: .283, orrery: .232, golem: .207, goblin: .39, elf: .31, hart: .267,
  moth: .287, drake: .24, ram: .223, owl: .545, lynx: .367, fox: .41, sprout: .365,
};

// Target offsets are in avatar widths. Share the turn between the neck
// and chest, letting the owl track farther than a plate-bound sentinel.
export function followVisitor(rig: Rig, x: number, y: number, amount: number) {
  perform(rig, "idle", 0);
  const yaw = Math.max(-1, Math.min(1, x)) * amount;
  const span = glanceSpan[rig.id];
  const lift = Math.max(-.38, Math.min(.38, Math.atan2(y, Math.hypot(x, 1)) * .58));
  rig.head.rotation.x += lift * amount;
  rig.head.rotation.y += (span + .1) * yaw;
  rig.head.rotation.z -= .26 * span * yaw;
  rig.torso.rotation.x += .045 * amount;
  rig.torso.rotation.y += (.24 - .28 * span) * yaw;
  rig.torso.rotation.z -= .046 * yaw;
  for (const eye of rig.eyes) look(eye, 0, .14 * yaw);
  for (const ear of rig.ears) ear.rotation.z = .235 * Math.sign(ear.position.x) * amount;
}

// The eyes lead. The neck catches up, then the heavier torso. Keeping both
// arms in chest space avoids swinging the forearms on every inhale.
export function watchTable(rig: Rig, t: number, side: number, brief = false, routine = 0) {
  perform(rig, "idle", 0);
  if (t <= 0 || t >= 1) return;
  const { id, head, torso } = rig;
  const direction = side * (id === "lynx" || id === "elf" ? -1 : 1);
  const slow = id === "orrery" || id === "golem" || id === "keeper" || id === "rook";
  // Each short visit has its own line of action. The long visit still
  // surveys the entire table. Secondary motion below follows either.
  const settleIn = brief && routine === 1, listen = brief && routine === 2, stretch = brief && routine === 3;
  const shift = (u: number) => {
    if (!brief) return rise(u, 0, slow ? .23 : .152, .349, .516) - .73 * rise(u, .389, .527, .683, .87);
    if (settleIn) return -.16 * beat(u, .12, .76);
    if (listen) return .68 * rise(u, .06, .24, .43, .77) - .11 * beat(u, .53, .82);
    if (stretch) return -.29 * beat(u, .06, .6) + .23 * beat(u, .49, .87);
    return .37 * rise(u, 0, .186, .416, .796);
  };
  const eyes = shift(t), lead = shift(t - .036), follow = shift(t - .102);
  const breath = rise(t, .022, .383, .401, .96);
  const blink = settleIn ? rise(t, .182, .31, .415, .542) : listen ? beat(t, .125, .208) + beat(t, .742, .829) :
    stretch ? beat(t, .342, .496) : brief ? beat(t, .526, .608) : beat(t, .382, .456) + .88 * beat(t, .726, .791);
  const ears = beat(t, .114, .342) - .68 * beat(t, .484, .636);
  const lift = (slow ? .008 : id === "sprout" ? .019 : .014) * breath;
  const weight = slow ? .69 : id === "sprout" || id === "fox" || id === "owl" ? 1.17 : 1;
  if (settleIn) {
    // Look down at the board, breathe out, and straighten in two stages.
    const exhale = rise(t, .051, .32, .51, .86);
    torso.rotation.x += .086 * exhale * weight;
    torso.position.y -= .039 * exhale * weight;
    head.rotation.x += weight * (.142 * exhale - .07 * beat(t, .63, .99));
    head.rotation.z += direction * .07 * exhale;
  } else if (listen) {
    const tip = rise(t, .087, .286, .447, .819);
    head.rotation.z += direction * weight * (.187 * tip - .061 * beat(t, .518, .943));
    head.rotation.x -= .136 * tip;
    torso.rotation.z -= direction * .069 * tip;
    for (const ear of rig.ears) ear.rotation.x -= .292 * beat(t, .168, .617);
  } else if (stretch) {
    const arch = beat(t, .041, .782), recovery = beat(t, .59, .953);
    torso.position.y += weight * (.022 * arch - .011 * recovery);
    torso.rotation.x -= .075 * arch;
    head.rotation.x += weight * (-.204 * arch + .101 * recovery);
    for (const arm of rig.arms) {
      const roll = beat(t, arm.s === side ? .053 : .137, .81);
      arm.mantle.rotation.z += arm.s * .129 * roll;
      arm.socket.position.y += .027 * roll;
      arm.upper.rotation.z += arm.s * .092 * roll;
    }
    for (const wing of rig.wings) wing.rotation.z += Math.sign(wing.position.x) * .184 * arch;
  }
  torso.position.y += lift;
  torso.rotation.z += direction * (slow ? .008 : .021) * breath;
  torso.rotation.y += direction * (slow ? .049 : .079) * follow;
  torso.rotation.x -= .024 * breath;
  head.rotation.y += glanceSpan[id] * lead * direction;
  head.rotation.x += .092 * beat(t, .128, .512) - .028 * beat(t, .479, .841);
  head.rotation.z -= direction * follow * (id === "owl" ? .164 : slow ? .024 : .068);
  for (const eye of rig.eyes) look(eye, blink, direction * (.27 * eyes - .168 * lead));
  for (const arm of rig.arms) {
    arm.socket.position.y -= lift * .624;
    arm.mantle.rotation.z += arm.s * .025 * breath;
    if (id === "owl") arm.upper.rotation.z += arm.s * (.064 * breath + .041 * ears);
    if (id === "drake") arm.curl.rotation.x += .155 * beat(t, .427, .785);
  }
  for (const ear of rig.ears) {
    const near = Math.sign(ear.position.x) === side;
    ear.rotation.z += ears * (near ? .132 : .046);
    ear.rotation.y += direction * (near ? .11 : .052) * beat(t, .092, .483);
  }
  for (const wing of rig.wings) {
    const s = Math.sign(wing.position.x);
    wing.rotation.y += s * (id === "moth" ? .292 : .146) * breath;
    if (id === "fox") wing.rotation.z += .163 * shift(t - .117);
  }
  for (const hair of rig.fringe) hair.rotation.z -= .094 * direction * shift(t - .107);
  for (const rock of rig.stones) {
    if (rock.name === "astrolabe") rock.rotation.z += .38 * breath;
    if (rock.name === "satellite") rock.position.y += rock.userData.side * .045 * lead;
  }
  if (rig.glyph) rig.glyph.rotation.z -= .079 * lead * direction;
  if (rig.spell) rig.spell.position.z += .016 * breath;
  // Delayed follow-through changes with the scale of the character.
  const settle = beat(t, .36, .94), flick = beat(t, .52, .71) - .36 * beat(t, .67, .89);
  switch (id) {
    case "keeper": if (rig.glyph) rig.glyph.scale.multiplyScalar(1 + .06 * settle); break;
    case "rook": head.rotation.x += .076 * settle; torso.rotation.y -= direction * .06 * settle; break;
    case "golem": for (const part of rig.stones) if (part.name === "moonstone") part.position.y += .022 * part.userData.side * settle; break;
    case "goblin": for (const ear of rig.ears) ear.rotation.z += Math.sign(ear.position.x) * .21 * flick; break;
    case "elf": for (const lock of rig.fringe) lock.rotation.x -= .105 * settle; head.rotation.z += direction * .053 * settle; break;
    case "hart": head.rotation.x -= .116 * settle; break;
    case "moth": for (const wing of rig.wings) wing.rotation.y += Math.sign(wing.position.x) * .138 * flick; break;
    case "drake": if (rig.jaw) rig.jaw.rotation.x += .137 * settle; break;
    case "ram": head.rotation.z += direction * .095 * settle; break;
    case "owl": head.rotation.z += direction * .148 * settle; break;
    case "lynx": for (const ear of rig.ears) ear.rotation.y += direction * .235 * flick; break;
    case "fox": for (const wing of rig.wings) wing.rotation.z -= .182 * settle; break;
    case "sprout": head.rotation.z -= direction * .138 * flick; torso.position.y += .011 * settle; break;
    case "orrery": for (const part of rig.stones) if (part.name === "sun-ring") part.rotation.z -= .196 * settle; break;
  }
}

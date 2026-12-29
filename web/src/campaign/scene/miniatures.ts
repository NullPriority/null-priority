import {
  BoxGeometry, BufferGeometry, Color, CylinderGeometry, DodecahedronGeometry, Euler,
  Float32BufferAttribute, Matrix4, Quaternion, TorusGeometry, Vector3,
} from "three";
import type { TownRole } from "../presentation";

export type Site = TownRole | "boss" | "refuge";
const gold = "#eeb963", bright = "#ffe8ac", bronze = "#915337";
const slate = "#2a3544", dark = "#132033", stone = "#dcc4a0";
const tau = Math.PI * 2;

/** Bake all paint and architectural detail into one flat-shaded mesh per place. */
class Miniature {
  positions: number[] = [];
  colors: number[] = [];

  part(geometry: BufferGeometry, tint: string, x: number, y: number, z: number,
      rx = 0, ry = 0, rz = 0, scale = new Vector3(1, 1, 1)) {
    geometry.applyMatrix4(new Matrix4().compose(new Vector3(x, y, z),
      new Quaternion().setFromEuler(new Euler(rx, ry, rz, "YXZ")), scale));
    const points = geometry.getAttribute("position");
    const color = new Color(tint);
    const indices = geometry.index;
    for (let i = 0; i < (indices?.count ?? points.count); i++) {
      const j = indices ? indices.getX(i) : i;
      this.positions.push(points.getX(j), points.getY(j), points.getZ(j));
      this.colors.push(color.r, color.g, color.b);
    }
    geometry.dispose();
  }

  block(hex: string, x: number, y: number, z: number, w: number, h: number, d: number, angle = 0, tilt = 0) {
    this.part(new BoxGeometry(w,h,d), hex,x,y,z, 0,angle,tilt);
  }

  drum(hex: string, x: number, y: number, z: number, r: number, h: number, top = r, n = 12) {
    this.part(new CylinderGeometry(top,r,h,n), hex,x,y,z);
  }

  hoop(hex: string, x: number, y: number, z: number, r: number, width: number, tilt = Math.PI / 2,
      angle = 0, arc = tau) {
    this.part(new TorusGeometry(r,width,5,24,arc), hex,x,y,z,tilt,angle);
  }

  jewel(hex: string, x: number, y: number, z: number, r: number, height = r) {
    this.part(new DodecahedronGeometry(1), hex,x,y,z,0, x * 23,0, new Vector3(r,height,r));
  }

  flag(x: number, y: number, z: number, color: string) {
    this.drum(gold,x,y+.32,z,.019,.64,.015,6);
    this.jewel(bright,x,y+.65,z,.04);
    for (let i=0; i<5; i++) {
      this.part(new BoxGeometry(.105,.262-i*.015,.032),color,x+.043+i*.084,
        y+.498+Math.sin(i*1.4)*.036,z+Math.cos(i*1.2)*.038,-.63,.32*Math.sin(i),.057);
    }
    this.jewel(bright,x+.132,y+.535,z+.044,.052);
  }

  tree(x: number, z: number, size: number, paint = "#277662") {
    this.drum(bronze,x,.24 + size*.24,z,.043,size*.53);
    for (let i=0; i<3; i++) {
      this.drum(i === 2 ? "#90b67a" : paint,x,.3+size*(.34+i*.21),z,size*(.27-i*.03),size*.56,0,7);
    }
  }

  turret(x: number, z: number, height: number, r: number, roof: string, wall = stone) {
    this.drum(wall,x,.18+height*.5,z,r,height,r*.89,8);
    this.drum(bronze,x,.24,z,r*1.1,.08);
    this.drum(gold,x,height+.17,z,r,.09,r*1.19,8);
    this.drum(roof,x,height+.22+r*1.1,z,r*1.39,r*2.28,.012,8);
    this.jewel(bright,x,height+.22+r*2.27,z,.041);
    for (let i=0; i<8; i++) {
      const angle = tau*i/8+.39;
      this.block(dark,x+Math.sin(angle)*r*.84,height+.018,z+Math.cos(angle)*r*.84,
        r*.34,.17,.022,angle);
    }
  }

  finish() {
    const geometry = new BufferGeometry();
    geometry.setAttribute("position",new Float32BufferAttribute(this.positions,3));
    geometry.setAttribute("color",new Float32BufferAttribute(this.colors,3));
    geometry.computeVertexNormals();
    return geometry;
  }
}

function stonebridge(m: Miniature) {
  m.drum("#247a8c",0,.215,0,.788,.035,.8,32);
  for (let i=0; i<6; i++) {
    const x = (i-2.5)*.11;
    m.block("#7fdbd9",x,.236,Math.sin(i*4)*.56,.025,.01,.24);
  }
  for (const dir of [-1,1]) {
    m.block("#886852",dir*.49,.298,0,.373,.15,.79);
    m.turret(dir*.48,-.13,.77,.199,"#a33e3b");
    m.turret(dir*.54,.29,.5,.135,"#c65641");
    m.hoop(stone,0,.236,dir*.135,.334,.065,0,0,Math.PI);
    m.block(gold,0,.65,dir*.14,.93,.055,.063);
    for (let i=-3; i<=3; i++) m.block(stone,i*.123,.686,dir*.14,.055,.109,.085);
  }
  m.block("#ba8a5b",0,.585,0,1.05,.08,.3);
  m.tree(-.19,-.49,.47);
  m.tree(.12,-.57,.63);
}

function archive(m: Miniature) {
  m.drum("#336980",0,.259,0,.74,.122,.7,8);
  m.drum(bright,0,.35,0,.593,.085,.52,8);
  for (let i=0; i<8; i++) {
    const a = tau*i/8;
    const x = Math.sin(a)*.495, z = Math.cos(a)*.495;
    m.drum(stone,x,.59,z,.052,.54,.047,8);
    m.drum(gold,x,.806,z,.065,.09,.076);
  }
  m.drum("#284058",0,.589,0,.34,.53,.349,8);
  m.drum(bright,0,.862,0,.6,.096,.56,12);
  m.drum("#51bccc",0,1.013,0,.52,.207,.381,12);
  m.drum("#c0eee7",0,1.193,0,.385,.171,.161,12);
  m.hoop(gold,0,1.09,0,.433,.024);
  m.drum(gold,0,1.396,0,.096,.32,.003);
  m.jewel(bright,0,1.56,0,.057);
  m.hoop(gold,0,1.047,0,.675,.026,1.1,.4);
  m.hoop(gold,0,1.03,0,.648,.02,.18,.34);
  for (let i=0; i<3; i++) m.block(stone,0,.23+.042*i,.655-.075*i,.38,.057,.096);
}

function foundry(m: Miniature) {
  m.drum("#ae432e",0,.23,0,.79,.04,.79,16);
  for (let i=0; i<10; i++) {
    const a = i*tau/10;
    m.jewel(i%2 ? "#49323a" : slate,Math.sin(a)*.62,.274,Math.cos(a)*.62,.17,.104);
  }
  for (const [x,z,h] of [[-.44,-.1,.83],[-.08,-.443,1.17],[.31,-.32,.8]]) {
    m.drum("#7b3c32",x,.236+h*.5,z,.182,h,.114,8);
    for (const y of [.4,.73,.93]) m.drum(y===.93 ? gold : slate,x,.234+h*y,z,.144,.073,.153,8);
    m.drum("#ec5820",x,.255+h,z,.104,.042,.096,8);
    m.jewel("#ffbe50",x,.334+h,z,.082,.159);
  }
  m.block("#894432",.027,.492,.187,.84,.523,.556);
  m.block(slate,.027,.776,.19,.906,.138,.62);
  m.block(bronze,.027,.859,.19,.88,.028,.594);
  for (let i=-2; i<=2; i++) {
    m.block("#ff7726",.027+i*.148,.878,.19,.067,.04,.432);
    m.block("#ffdc66",.027+i*.148,.904,.19,.025,.014,.244);
  }
  m.block("#ff8532",.025,.483,.47,.346,.314,.029);
  m.hoop(gold,.019,.582,.485,.177,.045,0,0,Math.PI);
  m.block("#ffce52",.018,.321,.565,.215,.029,.486);
  for (let i=-2; i<=2; i++) m.block(slate,.025+i*.078,.497,.49,.027,.312,.026);
  m.hoop(bronze,.517,.494,.27,.284,.055,0,.85);
  for (let i=0; i<8; i++) {
    const a=i*tau/8;
    m.block(gold,.517+.182*Math.sin(a),.494+.26*Math.cos(a),.27-.199*Math.sin(a),.078,.104,.09,.85,-a);
  }
}

function sanctuary(m: Miniature) {
  m.drum("#2c7762",0,.235,0,.774,.068,.77,20);
  m.drum("#56d5be",0,.28,.12,.425,.035,.432,18);
  m.hoop(bright,0,.317,.115,.38,.035);
  for (let i=0; i<8; i++) {
    const a = (i-3.5)*.49;
    m.tree(.597*Math.sin(a),-.558*Math.cos(a),.44+.32*(i%3));
  }
  for (const d of [-1,1]) {
    m.drum(stone,d*.34,.56,.1,.092,.597,.067,8);
    m.drum(gold,d*.34,.89,.1,.108,.104,.13);
    m.jewel("#8fdd89",d*.567,.537,.195,.221);
    m.jewel("#d6e9aa",d*.657,.405,.28,.134);
  }
  m.hoop(stone,0,.939,.1,.34,.071,0,0,Math.PI);
  m.hoop(gold,0,.94,.1,.283,.022,0,0,Math.PI);
  m.drum(bright,0,.541,.143,.096,.4,.016,6);
  m.jewel("#aaf9ce",0,.774,.143,.139,.246);
  m.hoop(gold,0,.77,.146,.218,.014,0);
}

function citadel(m: Miniature, boss: boolean) {
  const wall = boss ? "#473044" : "#efcc98";
  const top = boss ? "#911e39" : "#297483";
  m.turret(0,-.24,1.02,.242,top,wall);
  for (const d of [-1,1]) {
    m.turret(d*.432,-.08,.67,.17,top,wall);
    m.turret(d*.263,.35,.484,.135,top,wall);
  }
  m.block(wall,0,.525,.206,.63,.59,.399);
  m.block(gold,0,.82,.253,.648,.065,.42);
  m.block(boss ? "#ff5335" : "#8f4927",0,.43,.423,.21,.34,.06);
  m.hoop(bright,0,.5,.462,.14,.036,0,0,Math.PI);
  if (boss) m.hoop("#ee8758",0,1.106,-.399,.674,.041,0,.14);
}

export function sculptSite(site: Site, occupied: boolean, front: boolean, selected: boolean) {
  const m = new Miniature();
  const trim = occupied ? "#fb7952" : selected || front ? "#ffde88" : "#b49062";
  m.drum("#131923",0,.056,0,1,.11,.999,32);
  m.drum(trim,0,.121,0,.989,.062,.956,32);
  m.drum("#1a3041",0,.169,0,.961,.053,.926,32);
  m.hoop(trim,0,.202,0,.878,.022);
  for (let i=0; i<16; i++) {
    const a = tau*i/16;
    m.block(trim,Math.sin(a)*.893,.212,Math.cos(a)*.893,.053,.029,i%4 ? .055 : .145,a);
  }
  if (site === "boss" || site === "refuge") citadel(m, site === "boss");
  else ({ crossroads: stonebridge, archive, foundry, sanctuary }[site])(m);
  if (occupied || front) {
    const flag = occupied ? "#e33828" : "#e7a537";
    m.flag(-.703,.937,-.079,flag);
    if (occupied) m.flag(.47,.923,-.316,flag);
  }
  return m.finish();
}

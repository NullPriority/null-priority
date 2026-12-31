import type { EntryMesh, Motif, Point } from "./mesh.ts";

const offset = ([x,z,h]: Point, dx: number, dz: number, dh: number): Point => [x+dx,z+dz,h+dh];
const cream = "#fff8ce", white = "#f6ffff", ice = "#9bffff", foam = "#37cefb";
const violet = "#b743ff", lilac = "#ffbcff", thorn = "#2c113b", lime = "#b5ec56";

// The two outer wings open first. The scalloped lower lip hangs down
// from the throat, with a much smaller second lip and a drop of nectar.
function orchid(b: EntryMesh, root: Point, scale: number, angle: number, start: number) {
  const c = Math.cos(angle)*scale, s = Math.sin(angle)*scale;
  const petal = (x: number, z: number, h: number) => offset(root, x*c-z*s, z*c+x*s, h*scale);
  const lobes = [[-.97,-.25,.48,.24],[.81,-.57,.56,.19],[-.34,-.87,.36,.46],
    [-.65,.57,.32,.26],[.82,.38,.27,.33],[.24,.91,.38,.41]];
  lobes.forEach(([x,z,w,h], i) => {
    const spread = .87+.14*b.random();
    const hinge = petal(x*.5,z*.5,h);
    const tip = petal(x*spread,z*spread,h*.64);
    const born = start + i*.014;
    for (const side of [-1,1]) {
      const rim = petal(x*.61+side*w*z,z*.61-side*w*x,h*.51);
      const lip = petal(x*.91+side*w*z*.46,z*.91-side*w*x*.46,h*.94);
      const edge = side === 1 ? "#ff87e9" : "#a44dff";
      b.tri(root,rim,hinge,[thorn,"#532395",violet],born,.148,root,.039);
      b.tri(hinge,rim,lip,[violet,"#7429b8",edge],born,.148,root,.039);
      b.tri(lip,tip,hinge,[edge,lilac,i===5 ? "#ee5fce" : "#9830e8"],born,.148,root,.039);
    }
  });
  const heart = petal(.03,.06,.41);
  b.jewel(heart,scale*.181,"#ffb542",start+.049,.123,root,.036);
  b.jewel(petal(.24,.88,.37),scale*.109,ice,start+.087,.146,heart,.03);
}

function nightGarden(b: EntryMesh) {
  const d = b.aspect/2, skew = (b.seed-.5)*.104;
  const root: Point = [.472,d*.61,.018], crook: Point = [.88,d*.61,.134];
  const bud: Point = [.783+skew,-d*.574,.238], high: Point = [.62,-d-.235,.24];
  const path: Point[] = [root,[.623,d*.77,.058],[.767,d*.78,.096],crook,[.887,d*.3,.17],
    [.775,d*.11,.142],[.654,-d*.09,.206],[.658,-d*.36,.247],bud,
    [.914,-d*.73,.217],[.937,-d-.052,.197],[.826,-d-.189,.214],high];
  const colors = ["#1a1028","#17392e","#316733","#50265d","#1c654d","#467e38","#2e103d","#416634"];
  b.ribbon(path,path.map((_,i)=>.19-.0128*i),colors,0,.278,.048);
  b.ribbon(path.map((p,i)=>offset(p,.03*Math.sin(i*1.41),.022*Math.cos(i*1.6),.019)),
    [.052,.074,.026,.05,.016,.033,.006],["#236a48",lime,"#209c64","#98e048","#40d78c",lime],.008,.27,.05);
  // Hooked thorns emerge on the outer bends, opposite the flowers.
  for (const i of [1,3,4,6,7,9,10]) {
    const p = path[i], sign = i===6 || i===7 ? -1 : 1;
    const knee = offset(p,sign*(.08+.064*b.random()),-.015,.074);
    const tip = offset(knee,.031*sign,.109,.072);
    const t = .048+i*.017;
    b.tri(offset(p,0,.066,0),knee,offset(p,0,-.066,0),[thorn,"#ca5cbd","#562467"],t,.104,p);
    b.tri(p,knee,tip,[thorn,"#a13193",lilac],t,.104,p);
  }
  const runner: Point = [.36,d+.218,.152];
  b.ribbon([root,[.581,d+.073,.035],[.493,d+.168,.095],runner,[.18,d+.169,.177],[.092,d+.219,.187]],
    [.112,.083,.058,.067,.032,.003],["#205637","#459e32","#279456",lime],0,.168,.023);
  b.leaf(runner,[.051,d+.401,.139],.154,"#0a4936","#79d949",.118,.149,.04);
  b.leaf(crook,[1.094,d+.176,.153],.123,"#0e4937","#99eb62",.096,.18,.031);
  b.leaf(bud,[1.101,-d-.049,.33],.138,"#197154",lime,.174,.143,.037);
  b.leaf(high,[.306,-d-.186,.426],.145,"#12442f","#77dd6c",.228,.192,.038);
  orchid(b,crook,.219,.39,.094);
  orchid(b,runner,.151,-.58,.156);
  orchid(b,bud,.251,-.42,.178);
  orchid(b,high,.173,.67,.248);
  b.ribbon([high,[.531,-d-.343,.344],[.452,-d-.327,.391],[.445,-d-.257,.395]],
    [.036,.024,.013,.006],["#5e8c23",lime,ice],.225,.176,.06);
  b.jewel([.445,-d-.257,.371],.04,ice,.31,.184,high,.034);
}

// A sunlit wall of surf. Dark trough, blue face and frothing lip share
// the same forward surge. The leading corner breaks before the tail.
function breaker(b: EntryMesh, path: Point[], start: number, span: number) {
  const toe = path[0];
  const make = (i: number, level: number) => {
    const t = i/(path.length-1), amplitude = Math.sin(Math.PI*t)**.6;
    const p = path[i];
    const v = [offset(p,-.099*amplitude,.067*amplitude,-p[2]*.9),
      offset(p,-.057*amplitude,.028*amplitude,-p[2]*.49),p,
      offset(p,.04*amplitude,.015*amplitude,.016*amplitude),
      offset(p,.067*amplitude,.046*amplitude,-.038*amplitude)][level];
    const tint = ["#062880","#137bd8",foam,white,"#6ff9ff"][level];
    b.vertex(v,tint,start+span*.55*t,span*.45,toe,.073*t);
  };
  for (let i=1;i<path.length;i++) for (let k=0;k<4;k++) {
    make(i-1,k); make(i,k); make(i,k+1);
    make(i-1,k); make(i,k+1); make(i-1,k+1);
  }
  path.slice(2,-1).forEach((p,i) => {
    const t = start+.084+.023*i;
    const reach = Math.min(1.077-p[0],.069+b.random()*.062);
    const leap: Point = offset(p,reach,-.046,.063+b.random()*.087);
    b.ribbon([p,leap,offset(leap,.045,.046,-.036)],[.063,.03,.005],[foam,white,ice],t,.138,.057);
    b.jewel(offset(leap,.039,.062,.055),.019+b.random()*.018,white,t+.041,.178,p,.116);
  });
}

function solstice(b: EntryMesh) {
  const d = b.aspect/2, drift = b.seed*.066;
  const heel: Point = [.478,d*.36,.012], flare: Point = [.705,-d*.27,.203];
  // A fractured horizon lights at once. Long slanted shafts of hot light
  // punch through gaps in the shorter, wind-sheared amber folds.
  b.ribbon([heel,[.661,.113,.064],flare,[.748,-d*.71,.234]],[.183,.304,.207,.034],
    ["#b72521","#ff5d17","#ffce42",cream],0,.113,.05);
  const rays = [[-.49,.563,.106],[-.306,.398,.059],[-.107,.622,.137],[.064,.371,.05],
    [.185,.542,.088],[.306,.16,.063],[.379,-.039,.081]];
  rays.forEach(([x,z,w],i)=>{
    const base = offset(flare,x*.34,-.041,.019);
    const tip: Point = [flare[0]+x+drift,-d-z,.361+.151*b.random()];
    const knee: Point = [(base[0]+tip[0])*.5+.097,(base[1]+tip[1])*.5,.311];
    const shoulder = offset(knee,-w,.026,.039);
    const t = .016+.013*i;
    b.tri(base,knee,shoulder,["#ff5621","#ff9d1e",cream],t,.212,flare,.069);
    b.tri(knee,shoulder,tip,["#ff4219","#ffdd5a","#fffad4"],t,.212,flare,.069);
    b.ribbon([base,knee,tip],[.049,.024,.002],["#fffbea","#fff8ca","#ffe876"],t+.01,.201,.059);
  });
  // White-hot gusts are blown off the shafts toward the open side.
  for (let i=0;i<3;i++) {
    const source: Point = [.535+.057*i,-d*.74,.131+.03*i];
    b.ribbon([source,[.622,-d*.89,.254],[.792,-d-.067*i,.341],
      [.964,-d-.072*i,.276],[1.094,-d*.81-.093*i,.239]],
      [.077,.055,.068,.029,.003],["#ed3222","#ff6922",cream,"#ff6238","#fa392a"],.057+.032*i,.251,.055);
  }
  breaker(b,[heel,[.641,.242,.075],[.763,.137,.134],[.872,-.017,.249],
    [.877,-.192,.333],[.986,-d*.67,.319],[1.018,-d*.82,.231],[1.076,-d*.91,.12]],0,.28);
  breaker(b,[heel,[.692,d*.73,.114],[.667,d+.087,.204],[.51,d+.189,.242],
    [.299,d+.253,.175],[.047,d+.198,.147],[-.181,d+.215,.07],[-.347,d+.338,.018]],.079,.377);
}

export const gardens = { dusk: nightGarden, dawn: solstice } satisfies Record<string, Motif>;

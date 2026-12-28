import type { EntryMesh, Motif, Point } from "./mesh.ts";

const pearl = "#fff9d5", gold = "#ffbd54", coral = "#ff5438", plasma = "#87edff";
const indigo = "#372245", jade = "#29c781", mint = "#c3ff98";

function offset([x, z, h]: Point, dx: number, dz: number, dh: number): Point {
  return [x + dx, z + dz, h + dh];
}

// Sample a smooth current through its knots, preserving the exact endpoints.
function current(b: EntryMesh, knots: Point[], widths: number[], colors: string[], start: number, span: number, lift = .055) {
  const path: Point[] = [], taper: number[] = [], dye: string[] = [];
  const last = knots.length - 1;
  for (let i = 0; i < last; i++) {
    const a = knots[Math.max(0, i-1)], p = knots[i], q = knots[i+1], d = knots[Math.min(last, i+2)];
    for (let j = 0; j < 4; j++) {
      const t = j / 4;
      const at = (k: number) => p[k] + .5*t*(q[k]-a[k] + t*(2*a[k]-5*p[k]+4*q[k]-d[k]
        + t*(3*p[k]-3*q[k]+d[k]-a[k])));
      path.push([at(0), at(1), at(2)]);
      taper.push(widths[i] + (widths[i+1] - widths[i])*t);
      dye.push(colors[Math.round((i+t)*(colors.length-1)/last)]);
    }
  }
  b.ribbon([...path, knots[last]], [...taper, widths[last]], [...dye, colors[colors.length-1]], start, span, lift);
}

// A folded vane with a raised ridge. The two sides share a hinge and unfold
// from the same root, keeping the bevel intact even in the opening frames.
function vane(b: EntryMesh, root: Point, ridge: Point, tip: Point, width: number,
  shade: string, body: string, glint: string, start: number, span: number) {
  const dx = tip[0]-root[0], dz = tip[1]-root[1];
  const r = width / Math.max(.01, 2*Math.hypot(dx,dz));
  const left = offset(ridge, -dz*r, dx*r, -width*.19);
  const right = offset(ridge, dz*r, -dx*r, -width*.28);
  b.tri(root, left, ridge, [shade,body,glint],start,span,root);
  b.tri(root, ridge, right, [shade,glint,shade],start,span,root);
  b.tri(left, tip, ridge, [body,glint,body],start,span,root);
  b.tri(right, ridge, tip, [shade,body,glint],start,span,root);
}

// The horn grows from a single impact. A changing cross section keeps its
// convex ridge bright while its outer edge turns from scorched red to ivory.
function tusk(b: EntryMesh, foot: Point, bow: Point, tip: Point, width: number, start: number, span: number) {
  const steps=14;
  function section(i: number, side: number) {
    const t=i/steps, u=1-t;
    const at=(k: number) => u*u*foot[k] + 2*u*t*bow[k] + t*t*tip[k];
    const tangent=(k: number) => u*(bow[k]-foot[k])+t*(tip[k]-bow[k]);
    const dx=tangent(0), dz=tangent(1);
    const radius=width*.5*Math.pow(u,.75)*(.84+.25*Math.sin(t*5));
    const edge=side*radius/Math.hypot(dx,dz);
    const p: Point=[at(0)-edge*dz,at(1)+edge*dx,at(2)+(side===0 ? radius*.72 : 0)];
    const shade=side<0 ? "#ac3035" : side>0 ? "#722437" : "#fb8744";
    const color=t<.22 ? (side ? indigo : coral) : t<.43 ? shade :
      side===0 || i===steps ? pearl : side>0 ? "#e89861" : "#ffe09a";
    b.vertex(p,color,start+t*.032,span-t*.04,foot,.036*t);
  }
  for(let i=0;i<steps;i++) for (const side of [-1,1]) {
    section(i,0); section(i,side); section(i+1,0);
    if(i+1<steps) { section(i,side); section(i+1,side); section(i+1,0); }
  }
}

export const confluence = {
  // Artifice. A blue-hot seam opens a stack of porcelain and black-steel
  // cooling vanes. Short copper runners carry residual heat to the far side.
  WUBR(b) {
    const e = b.aspect/2;
    const joint: Point = [.61,.14,.12];
    const pipe: Point[] = [[.45,.25,.03],joint,[.67,-e-.01,.09],[.44,-e-.18,.06],[-.21,-e-.18,.08],[-.5,-e-.39,.17]];
    b.ribbon(pipe,[.06,.18,.11,.13,.085,.004],[indigo,"#82334c",coral,gold,"#a33e48",pearl],0,.34);
    b.ribbon(pipe.map(p => offset(p,0,0,.025)),[.01,.05,.032,.043,.015,.002],pearl,.015,.33);
    for (let i=0; i<6; i++) {
      const t = i/5, reach = .21 + .23*Math.sin(.24+t*3.25) + .04*b.random();
      const pin: Point = [.60+.045*t,.23-t*(e+.26),.095];
      const bend = offset(pin,reach*.55,-.025,.14+t*.05);
      const end = offset(pin,reach,-.12-.1*t,.18+.19*t);
      vane(b,pin,bend,end,.125,indigo,i%2 ? "#4f75af" : "#728aa8",i%2 ? pearl : plasma,.018+i*.037,.19);
      b.ribbon([pin,offset(bend,0,0,.012),offset(end,0,0,.013)],[.02,.034,.005],["#fc5c29",pearl,plasma],.085+i*.037,.2);
      b.jewel(pin,.036,gold,.07+i*.035,.14,joint,.025);
    }
    b.jewel(joint,.105,plasma,0,.16,pipe[0]);
    for (let i=0;i<3;i++) {
      const port: Point = [.504,.32+i*.091,.045];
      const angle = .16+i*.06;
      b.ribbon([port,offset(port,angle,.015,.06),offset(port,angle+.14,.134,.12)],
        [.065,.048,.008],[indigo,coral,gold],.04+i*.035,.23);
      b.jewel(offset(port,angle,.015,.08),.042,plasma,.14+i*.035,.16,port);
    }
  },

  // Chaos. An unstable eddy throws out streamers at different tangents.
  // Branching discharges skip across the hollow instead of closing the loop.
  UBRG(b) {
    const e = b.aspect/2;
    const tear: Point = [-.64,-.13,.16];
    const curl: Point[] = [[-.48,.18,.03],tear,[-.98,-.17,.27],[-1.019,.19,.29],
      [-.8,e+.19,.15],[-.31,e+.42,.27],[-.02,e+.32,.42],[-.16,e+.17,.37]];
    current(b,curl,[.045,.17,.24,.19,.125,.16,.085,.001],[jade,indigo,"#8326a0","#1765ca",plasma,jade],0,.4,.09);
    current(b,curl.map((p,i)=>offset(p,.052*Math.cos(i*2),.04*Math.sin(i*3),.04)),
      [.01,.033,.056,.023,.058,.029,.011,.002],[coral,"#ff9142",coral,"#83ffc4"],.04,.39);
    for (let i=0;i<4;i++) {
      const origin = curl[i+1], s = .078+i*.042;
      const direction = i === 0 || i === 3 ? -1 : 1;
      const fork = offset(origin,direction*(.035+b.random()*.075),-.18,.06);
      const tail = offset(fork,direction*(.08+b.random()*.065),-.12-b.random()*.14,.09);
      b.ribbon([origin,fork,offset(fork,-.05,-.02,.04),tail],[.04,.019,.024,.002],[indigo,"#ff5a45",coral,plasma],s,.18);
      b.jewel(tail,.024+b.random()*.028,i%2 ? coral : jade,s+.12,.15,fork,.08);
    }
    const crack: Point[] = [[.47,-.05,.03],[.73,-.17,.21],[.65,-e-.09,.26],[.892,-e-.18,.31],[.84,-e-.41,.36]];
    b.ribbon(crack,[.06,.14,.08,.095,.005],[indigo,"#a142d6",jade,plasma,coral],.025,.31);
    for (let i=0;i<7;i++) {
      const p = crack[1+i%3], k = b.random();
      const q = offset(p,(i%2 ? 1 : -1)*(.06+.12*k),.08-.2*k,.09);
      b.tri(p,q,offset(q,.03+.04*k,.065,.02),[indigo,coral,i%2 ? plasma : jade],.09+.029*i,.16,p,.11);
    }
  },

  // Aggression. The first tusk breaks through one shoulder of the slab.
  // A heavier, more deeply curved ivory follows out of the same red fault.
  WBRG(b) {
    const e = b.aspect/2;
    const heel: Point = [.49,e*.21,.02];
    const fault = offset(heel,.16,.045,.07);
    const flare = offset(heel,.28,-.23,.12);
    b.ribbon([heel,fault,flare,offset(flare,.06,-.22,.1)],[.14,.25,.15,.004],
      [indigo,"#b01128",coral,gold],0,.18);
    b.jewel(fault,.083,coral,0,.117,heel,.03);
    const tilt = .035*b.random();
    tusk(b,heel,[.96+tilt,-e*.44,.2],[.62,-e-.34,.56],.242,0,.295);
    tusk(b,offset(heel,.015,.12,.012),[1.147,e*.34,.17],[1.048-tilt,-e*.63,.44],.196,.054,.299);
    tusk(b,offset(heel,0,.145,.008),[.89,e*.86,.12],[1.135,e*.57,.34],.116,.115,.25);
    // Basalt splits at the heel. The fragments spring out along the load
    // rather than aligning with the tusks or crossing the print below.
    for (let i=0;i<6;i++) {
      const p = offset(heel,.065+.02*i,.035*i,.065);
      const flake = offset(p,.11*b.random(),.09+.05*i,.05+.08*b.random());
      const tip = offset(flake,.072-.027*i,.068,.013);
      b.tri(heel,flake,offset(tip,.046,-.035,0),[indigo,"#23694d",jade],.014*i,.176,heel,.04);
      b.tri(p,flake,tip,["#38192c",coral,i%2 ? gold : jade],.072+i*.026,.195,fault,.145);
    }
    current(b,[heel,fault,offset(fault,.21,-.18,.15),[1.082,-.15,.32],[1.106,-e*.71,.43]],
      [.042,.074,.032,.021,.002],[coral,gold,pearl,coral,gold],.071,.32,.045);
  },

  // Altruism. One folded wing lifts a warm seed out of the far corner.
  // A smaller spray receives droplets shed from the luminous leading edge.
  WURG(b) {
    const e = b.aspect/2;
    const root: Point = [.426,-e+.012,.028];
    const wrist = offset(root,.028,-.173,.108);
    const heart = offset(root,.194,-.253,.269);
    const wing: Point[] = [root,wrist,[.195,-e-.208,.217],[-.084,-e-.259,.29],
      [-.39,-e-.31,.308],[-.697,-e-.49,.418]];
    current(b,wing,[.086,.144,.117,.103,.061,.003],["#0f7862",jade,plasma,pearl,gold,pearl],0,.275,.062);
    for(let i=0;i<7;i++) {
      const t=i/6;
      const pin = offset(wrist,-.54*t,-.095*t,.15*t);
      const reach=.175+.422*t+.036*b.random();
      const tip=offset(pin,-reach,-.059-.278*Math.sin(2.8*t),.105+.13*Math.sin(3.15*t));
      const fold=offset(pin,-reach*.44,-.164,.138);
      const start=.032+.018*i;
      vane(b,pin,fold,tip,.101-.043*t,"#155996",i%2 ? jade : plasma,pearl,start,.232);
      b.ribbon([pin,offset(fold,0,0,.012),tip],[.027,.019,.004],[mint,pearl,gold],start+.044,.187);
    }
    // A second root rises beside the card to catch the seed.
    const palm: Point = [.494,-e*.47,.018];
    current(b,[palm,[.706,-e*.61,.105],[.873,-e*.95,.149],[.81,-e-.14,.25],heart],
      [.062,.126,.093,.056,.008],["#12638d",jade,plasma,pearl,gold],.013,.247,.063);
    for (let i=0;i<4;i++) {
      const p: Point = [.59+.048*i,-e*(.60+.097*i),.07+.023*i];
      const q = offset(p,.28+.095*Math.sin(i),-.06-.09*i,.135+.049*i);
      b.leaf(p,q,.135,jade,i===0 ? gold : pearl,.022+i*.03,.197,.068);
    }
    b.jewel(heart,.123,coral,.095,.212,wrist,.047);
    b.jewel(offset(heart,-.025,.008,.085),.062,gold,.166,.174,heart,.05);
    for (let i=0;i<3;i++) {
      const q = offset(heart,.105+.113*i,-.191-.081*i,.09+.035*i);
      b.leaf(heart,q,.071-.012*i,gold,pearl,.17+i*.039,.197,.039);
      b.jewel(q,.041-.007*i,i===1 ? coral : pearl,.207+i*.04,.174,heart,.072);
    }
  },

  // Growth. New pairs of translucent fronds divide out of a dark rhizome.
  // The head curls over the last set of immature blue seed capsules.
  WUBG(b) {
    const e = b.aspect/2;
    const fern: Point[] = [[-.48,e*.65,.02],[-.65,e*.79,.055],[-.78,e*.44,.08],[-.72,.01,.12],
      [-.82,-e*.48,.14],[-.74,-e-.05,.24],[-.49,-e-.28,.35],[-.21,-e-.23,.4],[-.22,-e-.09,.34],[-.36,-e-.11,.33]];
    current(b,fern,[.085,.16,.14,.103,.076,.062,.055,.06,.04,.008],
      [indigo,"#324968","#057755",jade,mint,plasma],0,.39);
    for (let i=1;i<7;i++) {
      const p=fern[i], size=1.03-.091*i, start=.032*i;
      const frond = offset(p,-.34*size,-(.12+.19*b.random())*size,.17*size);
      b.leaf(p,frond,.19*size,"#155c65",i%2 ? mint : jade,start,.18);
      b.ribbon([p,offset(frond,.09,.015,.04),frond],[.029,.016,.002],[indigo,jade,pearl],start+.025,.18);
      const bud = offset(p,.095+.054*b.random(),-.095,.13);
      b.leaf(p,bud,.102*size,"#38214e",plasma,start+.026,.15);
      b.jewel(bud,.064*size,plasma,start+.09,.16,p,.085);
    }
    b.jewel(fern[9],.072,pearl,.31,.215,fern[7],.035);
    const rhizome: Point = [.49,e*.55,.024];
    current(b,[rhizome,[.566,e*.27,.042],[.539,-e*.15,.052],[.519,-e*.48,.073]],
      [.107,.089,.063,.009],[indigo,"#3c657d",jade,mint],0,.185,.04);
    for (let i=0;i<4;i++) {
      const root: Point = [.535,e*(.55-i*.32),.048], rise=.09+.064*i;
      const node=offset(root,.11+rise*.34,-.065,rise);
      const bud=offset(node,.08+.065*i,-.05,.04);
      current(b,[root,node,bud],[.078,.052,.011],[indigo,jade,mint],.033*i,.21);
      b.jewel(bud,.075-.009*i,i%2 ? plasma : "#8250ba",.14+.034*i,.19,root,.075);
      b.leaf(node,offset(node,.13,-.18,.065),.095,indigo,jade,.095+.034*i,.22);
    }
  },

  // The Maelstrom. Five fronts collide above the far corner, each carrying
  // its own shards. Their raised crests braid into a single white-hot fault.
  WUBRG(b) {
    const e = b.aspect/2;
    const eye: Point = [.39,-e-.22,.325];
    const west: Point = [-.466,-e+.018,.02];
    const east: Point = [.494,-e*.64,.026];
    const spouts: [Point[], string, string][] = [
      [[west,[-.72,-e-.25,.08],[-.65,-e-.51,.18],[-.29,-e-.535,.26],[.10,-e-.44,.36],eye],gold,pearl],
      [[east,[.812,e*.22,.08],[1.042,e*.07,.15],[.803,-e*.58,.235],[.58,-e-.08,.36],eye],"#2768e6",plasma],
      [[west,[-.76,-e*.34,.095],[-1.02,-e*.46,.14],[-.84,-e-.11,.23],[-.16,-e-.07,.22],eye],indigo,"#bc79ff"],
      [[east,[.91,-e*.63,.16],[1.025,-e-.13,.22],[.84,-e-.49,.29],[.61,-e-.49,.33],eye],"#e12c3d","#ffa630"],
      [[west,[-.49,-e-.3,.09],[-.14,-e-.28,.145],[.145,-e-.14,.24],[.29,-e-.11,.33],eye],"#07985a",mint],
    ];
    for (const [i,[knots,base,crest]] of spouts.entries()) {
      const t = i*.019;
      const bank = knots.map((p,j) => offset(p,.053*Math.sin(j+i),.072*Math.cos(j+i),.04));
      current(b,knots,[.018,.083,.133,.079,.12,.03],[base,base,crest,base,crest,pearl],t,.345,.075);
      current(b,bank,[.005,.025,.039,.018,.041,.004],[base,crest,pearl,crest,pearl],t+.024,.36,.11);
      for (let k=1;k<5;k++) {
        const p=knots[k];
        const tip=offset(bank[k],.095*b.random()-.055,-.069*b.random(),.084+.058*b.random());
        vane(b,p,offset(p,.015,-.04,.105),tip,.086,base,crest,pearl,t+.049*k,.186);
        b.jewel(offset(tip,.025,.035,.018),.022+.014*b.random(),crest,t+.055*k,.184,p,.065);
      }
    }
    b.jewel(eye,.157,"#ffc968",.21,.24,offset(eye,0,.09,-.28),.085);
    b.jewel(offset(eye,-.035,-.018,.105),.112,"#ffffff",.29,.2,eye,.065);
    // The collision lifts a swept fan of colored facets from the eye.
    // Each streak ends at a different height along the spray.
    for (let i=0;i<5;i++) {
      const [,base,crest]=spouts[(i+2)%5];
      const x=-.326+i*.122;
      const height=.1+.158*Math.sin(.48+.72*i);
      const shoulder=offset(eye,x*.36+.01,-.144,height*.62);
      const tip=offset(eye,x,-.232-.145*b.random(),height);
      vane(b,eye,shoulder,tip,.094,base,crest,pearl,.222+i*.022,.208);
      current(b,[eye,shoulder,tip,offset(tip,-.09,-.061,-.06)],[.04,.032,.021,.002],[base,crest,pearl,crest],.249+i*.022,.223,.055);
    }
  },
} satisfies Record<string, Motif>;

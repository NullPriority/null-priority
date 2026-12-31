import type { EntryMesh, Motif, Point } from "./mesh.ts";

// Sample the brush strokes densely enough for the changing width to
// follow a tight bend. Keep the wider knots and the narrow tips authored.
function stroke(b: EntryMesh, knots: Point[], widths: number[], inks: string[],
  start: number, span: number, lift: number) {
  const points: Point[] = [], sizes: number[] = [], colors: string[] = [];
  for (let i = 0; i < knots.length - 1; i++) {
    const a = knots[Math.max(0, i - 1)], p = knots[i], q = knots[i + 1], d = knots[Math.min(i + 2, knots.length - 1)];
    for (const t of [0, .25, .5, .75]) {
      const axis = (k: number) => p[k] + .5 * t * (q[k] - a[k] + t * (2*a[k] - 5*p[k] + 4*q[k] - d[k]
        + t * (3*p[k] - a[k] - 3*q[k] + d[k])));
      points.push([axis(0), axis(1), axis(2)]);
      sizes.push(widths[i] + t * (widths[i + 1] - widths[i]));
      colors.push(inks[t < .5 ? i : i + 1]);
    }
  }
  b.ribbon([...points, knots[knots.length - 1]], [...sizes, widths[widths.length - 1]],
    [...colors, inks[inks.length - 1]], start, span, lift);
}

const ivory = "#fff6cf", amber = "#ffc15d", plum = "#633675", mint = "#93f583";
const ice = "#b6fcff", blue = "#389fff", coal = "#392246", fire = "#ff4936";

export const wedges = {
  // Abzan. A wind-bent kin tree braces against the sand. Amber beads
  // swell under the branch forks as ancestral light climbs the bark.
  WBG(b) {
    const z = b.aspect / 2, lean = .07 * (b.seed - .5);
    const foot: Point = [-.48,z*.84,.025], knee: Point = [-.73,z*.27,.09];
    const fork: Point = [-.67+lean,-z*.35,.19], crown: Point = [-.81,-z-.04,.29];
    stroke(b, [foot,[-.64,z*.7,.04],knee,[-.65,.01,.13],fork,crown,[-.65,-z-.31,.38]],
      [.19,.17,.14,.085,.1,.06,.006], [coal,plum,"#4a3056","#ae876b",plum,amber,ivory], 0,.33,.046);
    stroke(b, [foot,[-.6,z*.64,.06],[-.69,z*.28,.12],[-.62,-z*.27,.21],[-.74,-z*.8,.29]],
      [.017,.034,.012,.022,.003], [amber,ivory,amber,ivory,ivory], .035,.26,.04);
    for (let i = 0; i < 4; i++) {
      const spread = i * .22;
      const heel: Point = [-.83 + spread,z+.15+.07*i,.035];
      stroke(b, [foot,[-.64+.068*i,z+.018,.067],heel,
        [heel[0]-.16+.17*i,heel[1]+.05+b.random()*.13,.018]],
        [.085,.058,.036,.002], [plum,"#735470","#9baa59",ivory], .018*i,.23,.025);
    }
    const twigs: [Point,Point,Point][] = [
      [knee,[-.95,.09,.13],[-1.04,-.11,.24]], [fork,[-.89,-z*.64,.24],[-1.045,-z*.63,.29]],
      [crown,[-.92,-z-.11,.34],[-.98,-z-.24,.4]], [crown,[-.56,-z-.17,.34],[-.34,-z-.22,.39]],
      [[-.65,-z-.3,.37],[-.53,-z-.42,.43],[-.33,-z-.45,.44]],
    ];
    twigs.forEach(([root, elbow, tip], i) => {
      const time = .09+i*.04;
      b.ribbon([root,elbow,tip],[.062,.03,.005],[plum,amber,ivory],time,.15,.035);
      for (const side of [-1,1]) {
        const end: Point = [tip[0]+side*(.07+.04*b.random()),tip[1]-.075-b.random()*.1,tip[2]+.046];
        b.leaf(tip,end,.065+b.random()*.04,"#359052",side>0 ? mint : "#e3f89b",time+.044,.18,.035);
      }
      b.jewel([elbow[0],elbow[1]+.052,elbow[2]],.029+.015*b.random(),amber,time+.04,.16,elbow,.023);
    });
  },

  // Jeskai. A compact tongue of bloodfire rides the inside of a much
  // longer mistfire stroke. Soulfire peels off over its breaking crest.
  WUR(b) {
    const z = b.aspect / 2, reach = .07*b.seed;
    const root: Point = [-.36,-z+.01,.035], lip: Point = [.66,-z-.3,.31];
    stroke(b, [root,[-.11,-z-.22,.15],[.3,-z-.36,.26],lip,[.93+reach,-z-.1,.38],
      [.9,-z*.48,.28],[.73,-z*.37,.2],[.66,-z*.59,.16],[.76,-z*.78,.19]],
      [.016,.09,.144,.18,.12,.077,.046,.025,.002],
      [fire,ivory,ice,blue,"#418fff","#6adbff",ice,ivory,fire],0,.43,.096);
    stroke(b, [[.05,-z+.02,.04],[.33,-z-.19,.16],[.59,-z-.22,.26],[.79,-z-.06,.34],
      [.8,-z*.69,.28],[.73,-z*.58,.23]], [.026,.092,.095,.062,.031,.001],
      ["#ffb13d",fire,"#ff683b","#ff9738",ivory,ivory],.035,.31,.084);
    stroke(b, [[-.19,-z-.1,.12],[.07,-z-.32,.24],[.45,-z-.44,.34],
      [.67,-z-.53,.39],[.73,-z-.62,.43]], [.009,.047,.058,.031,.002],
      [blue,ice,ivory,"#fffefa",ivory],.06,.3,.105);
    for (let i=0; i<5; i++) {
      const x = .63+.085*i;
      b.leaf(lip,[x,-z-.56+.039*i+.04*b.random(),.48-.034*i],.028+.01*i,
        i<2 ? ivory : blue,ice,.2+.019*i,.19,.075);
    }
    // A trailing brush lifts sharply away from the near edge.
    stroke(b, [[.52,.18,.04],[.69,z*.8,.12],[.51,z+.13,.2],[.19,z+.2,.26],[-.09,z+.14,.31]],
      [.012,.076,.064,.028,.001], [blue,ice,ivory,fire,"#ffb566"],.095,.34,.075);
  },

  // Sultai. The lotus unfolds from broad sepals to a dark raised cup.
  // A trailing thread of perfume pools into droplets at each bend.
  UBG(b) {
    const z = b.aspect / 2, bulb: Point = [.61,z+.105,.09];
    const [x,y] = bulb;
    stroke(b, [[-.2,z-.01,.014],[.05,z+.19,.04],[.24,z+.25,.05],bulb],
      [.006,.052,.086,.14], ["#43e696","#13634e","#398345","#289a7e"],0,.18,.04);
    b.leaf([.28,z+.22,.05],[.04,z+.5,.05],.2,"#115848",mint,.075,.24,.04);
    b.leaf([.51,z+.12,.06],[.48,z+.6,.11],.18,"#205043","#52de91",.115,.22,.045);
    const petals = [[-.43,.02,.16],[-.31,.31,.21],[.1,.44,.16],[.43,.2,.23],[.39,-.22,.17],
      [-.17,.31,.35],[.26,.26,.3],[.31,-.05,.36],[-.26,-.02,.39],[.09,-.21,.49]];
    petals.forEach(([dx,dy,h], i) => {
      const tip: Point = [x+dx,y+dy,h], side = Math.hypot(dx,dy);
      const width = (i<5 ? .11 : .077) / side;
      const hinge: Point = [x+dx*.49,y+dy*.49,h*.55+.125];
      const start = .04+i*.026;
      for (const s of [-1,1]) {
        const rim: Point = [hinge[0]-s*dy*width,hinge[1]+s*dx*width,hinge[2]-.076];
        const shade = s>0 ? "#65288f" : "#373076", ridge = i<5 ? blue : "#ad66eb";
        b.tri(bulb,rim,hinge,[coal,shade,ridge],start,.23,bulb,.06);
        b.tri(hinge,rim,tip,[ridge,shade,i<5 ? "#64f4c7" : "#f7b8ff"],start,.23,bulb,.06);
      }
    });
    stroke(b, [bulb,[.88,z*.68,.24],[.96,z*.32,.34],[.75,-.04,.39],[.66,-z*.51,.34],
      [.83,-z*.76,.31],[1.01,-z*.7,.4]], [.026,.075,.095,.064,.038,.027,.004],
      [coal,"#4f2678","#8543ba","#4563c6","#16caa8",mint,ice],.07,.45,.04);
    for (let i=0;i<6;i++) {
      const t = i/5;
      b.jewel([.84+.18*Math.sin(5*t),z*(.83-1.53*t),.22+.21*t+.084*b.random()],
        .015+.02*b.random(),i%2 ? "#63ffd6" : "#dba7ff",.135+.039*i,.2,bulb,.07);
    }
  },

  // Mardu. A gust catches a red standard at its hoist and travels down
  // the cloth. The dark hem splits into ragged tails behind the fold.
  WBR(b) {
    const z = b.aspect / 2;
    const pole: Point = [.73,-z-.16,.33], foot: Point = [.51,-z+.22,.025];
    b.ribbon([foot,pole,[.8,-z-.28,.46]],[.07,.045,.006],[coal,ivory,fire],0,.14,.05);
    const wave = .42*b.seed;
    const fabric = (i: number, j: number) => {
      const t = i/16, billow = 10*t + wave + j*.18;
      const width = (.15 + .048*Math.sin(4*t))*(1-.26*t);
      const tear = Math.max(0, (t-.75)*4)*[.08,.39,.15,.31,0][j];
      const point: Point = [.73-1.85*t+tear, -z-.16-.19*t+width*(j-2)/2+.068*Math.sin(billow),
        .33+.112*Math.sin(billow-.8)-.058*t+j*.012];
      const lit = Math.cos(billow) > 0;
      const color = (lit ? [ivory,"#ffae78",fire,"#b41432",coal] : ["#ffbb97","#cb2430","#95182f",coal,"#290f28"])[j];
      b.vertex(point,color,.22*t,.17+.06*t,pole,.07*t);
    };
    for (let i=0;i<16;i++) for (let j=0;j<4;j++) {
      fabric(i,j); fabric(i+1,j); fabric(i+1,j+1);
      fabric(i,j); fabric(i+1,j+1); fabric(i,j+1);
    }
    stroke(b, [foot,[.42,-z-.1,.16],[.1,-z-.14,.17],[-.29,-z-.05,.22],[-.9,-z-.19,.25]],
      [.012,.057,.05,.031,.001],[ivory,fire,"#9c1945",fire,ivory],.08,.36,.09);
    stroke(b, [[.52,z-.16,.035],[.66,z+.06,.12],[.49,z+.17,.14],[.22,z+.19,.13],[-.32,z+.37,.06]],
      [.024,.095,.12,.07,.002],[coal,fire,"#db203d",coal,fire],.036,.305,.05);
    for (let i=0;i<7;i++) {
      const x=.63-.13*i, y=z+.11+.23*b.random();
      b.leaf([x,y,.11], [x-.16-.25*b.random(),y+.025+.07*b.random(),.14],.013+.025*b.random(),
        i%3 ? "#ff5935" : ivory, i%3 ? "#ffae54" : fire, .084+.028*i,.23,.054);
    }
  },

  // Temur. The thaw splits a front of glacial ice. Opposing banks
  // buckle differently, exposing a hot fault under the turquoise shelf.
  URG(b) {
    const z = b.aspect / 2, path: Point[] = [];
    for (let i=0;i<=10;i++) {
      const t=i/10;
      path.push([-.98+1.82*t,z+.035+.31*Math.sin(t*3.35)+.09*(b.random()-.5),.04+.048*b.random()]);
    }
    b.ribbon(path,[.004,.053,.079,.069,.04,.003],[fire,"#ffc069",fire,"#ff8f41",fire],0,.24,.046);
    for (let i=0;i<10;i++) {
      const a=path[i], c=path[i+1], x=(a[0]+c[0])/2, y=(a[1]+c[1])/2;
      const force = 1-Math.abs(i-4)/7;
      for (const sign of [-1,1]) {
        const start = .02+.035*Math.abs(i-4)+b.random()*.043;
        const left: Point = [a[0],a[1]+sign*.045,.048], right: Point = [c[0],c[1]+sign*.043,.048];
        const spread = (.085+.17*b.random())*force;
        const depth = sign < 0 ? Math.max(.012, Math.min(spread, y-z-.085))
          : Math.min(spread, z+.615-y);
        const foot: Point = [x+.08*b.random()-.04,y+sign*(depth+.075),.03];
        const height = sign<0 ? (.17+.285*b.random())*force : (.13+.1*b.random())*force;
        const peak: Point = [x-.145*force,y+sign*(depth+.05),height+.06];
        const crest: Point = [x+.024,Math.max(z+.01,y+sign*.105),height*.67+.07];
        const hinge: Point = [x,y,.021], time = .21+.058*force;
        b.tri(left,right,crest,["#08625c","#29b988",ice],start,time,hinge,.025);
        b.tri(left,crest,peak,["#104974",blue,ice],start,time,hinge,.025);
        b.tri(peak,crest,foot,[ice,"#62d9fb","#125b8e"],start,time,hinge,.025);
        b.tri(foot,crest,right,["#115449","#54e6af","#207f5c"],start,time,hinge,.025);
        if (sign < 0 && i%3 !== 2) {
          const chip: Point = [peak[0]-.075*b.random(),Math.max(z+.025, peak[1]-.057),peak[2]+.03];
          b.jewel(chip,.021+.02*b.random(),ice,start+.095,.195,hinge,.14);
        }
      }
    }
    b.ribbon([[-.52,z,.03],[-.65,z*.63,.07],[-.63,z*.35,.08],[-.83,.05,.12],[-.96,-z*.42,.15]],
      [.091,.064,.05,.039,.003],["#24956d",fire,"#ffb560",fire,"#fea158"],.15,.3,.04);
    b.leaf([-.68,z*.45,.035],[-.93,-.05,.27],.15,"#117968",ice,.185,.25,.06);
  },
} satisfies Record<string, Motif>;

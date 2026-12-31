import type { EntryMesh, Motif, Point } from "./mesh.ts";

// Low deltas spread through depressions in the table; hot air takes the
// steeper path. These guides contribute mass, never free-floating props.
function inlet(b: EntryMesh, angle: number, length: number, turn: number, lift: number, heat: boolean) {
  const root=b.edge(angle,-.04,.008);
  const course: Point[]=[];
  const sizes: number[]=[];
  for(let j=0;j<=16;j++) {
    const u=j/16;
    const a=angle+turn*u+.21*Math.sin(Math.PI*u);
    course.push(b.edge(a,u*length,.014+Math.sin(u*2.1)*lift));
    sizes.push(.025+.18*Math.sin(Math.PI*(.06+.94*u))*(1.-.33*u));
  }
  b.ribbon(course,sizes,heat?["#8c250b","#ffd270","#ff5912"]:["#0e2731","#271239","#47786a"],0,.31,.015);
  for(let i=0;i<5;i++){
    const p=course[4+i*2];
    b.jewel(p,.04+.025*b.random(),heat?"#ee691b":"#30154b",.009*i,.3,root,.06);
  }
}

export const elemental = {
  B(b) {
    inlet(b,.28,.52,.53,.11,false);
    inlet(b,-1.13,.47,-.76,.05,false);
    inlet(b,2.95,.29,-.43,.14,false);
  },
  R(b) {
    inlet(b,-.95,.45,.43,.41,true);
    inlet(b,-1.62,.28,-.14,.33,true);
    inlet(b,1.22,.22,.18,.16,true);
    inlet(b,2.58,.34,.6,.24,true);
  },
} satisfies Record<string, Motif>;

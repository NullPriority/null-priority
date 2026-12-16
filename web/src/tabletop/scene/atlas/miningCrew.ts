import {Sculpt,brass,gold,metal,shine,sides} from "../characters/sculpt";

const {PI,sin,cos}=Math;
const iron=metal("#434355"), hide="#573833";
const smooth=(x:number)=>{const t=Math.max(0,Math.min(1,x));return t*t*(3-2*t);};

export function miningCrew(portal:Sculpt){
  const crew=sides.map((s,index)=>{
    const deck=portal.branch("ore sorting gallery",[10,31,s*22]);
    deck.bone.rotation.y=s===1?PI:0;
    for(const d of sides){
      deck.line(brass,[[d*6,-30,-4],[d*6,0,-4],[d*6,0,10]],1.2);
      deck.line(iron,[[d*6,-13,-4],[d*6,0,9]],.92);
      deck.oval(hide,[d*2,1,1+d],[1.6,1.45,2.5]);
      deck.line("#394352",[[d*2,1,d],[d*2,4,1+d],[d*1.5,6,0]],1.5);
    }
    for(let i=-2;i<4;i++)deck.line("#805138",[[-7,-1,i*3],[7,-1,i*3]],1.65);
    // Leave a notch between the two outcrops at the point of impact.
    deck.oval("#473840",[0,-1,11],[7,4,4.8],[.1,.4,0],9,5);
    for(const d of sides){
      deck.gem("#785249",[d*3,2,11+d],[3.6,3+d,3.8]);
      deck.gem(shine("#d17939",.28),[d*2,3,10],[1.8,2.4+d*.6,2]);
      deck.line("#e6a05a",[[d*5,2,9],[d*3,4,10],[0,4.6,11]],.36);
    }
    const body=deck.branch("AN_GalleryMiner_Strike",[0,5,0]);
    body.oval(index?"#366769":"#99452c",[0,3,0],[3.6,4,2.7]);
    body.bezel(hide,[0,1,0],3,2.6,.6,[PI/2,0,0],12);
    body.oval(hide,[0,7,0],[2.8,3,2.6]);
    body.oval(brass,[0,8,0],[3.3,2.5,3.1]);
    body.oval(gold,[0,7.8,.4],[3.6,.5,3.8]);
    body.oval(index?"#ac6843":"#cd8861",[0,5.8,2.4],[.8,.65,.68]);
    for(const d of sides){
      body.line("#985735",[[1.8*d,5.5,-2],[2.2*d,4,2],[1.6*d,1,2.3]],.5);
      body.oval(iron,[d*1.28,6.8,2.38],[1.3,1.17,.69]);
      body.oval(shine("#83e4df",.25),[d*1.28,6.9,2.9],[.82,.74,.27]);
      body.oval(hide,[d*2.7,7,0],[.68,1.42,1.32]);
    }
    body.oval(iron,[0,8.6,3],[1.62,1.62,1]);
    body.oval(shine("#ffe895"),[0,8.6,3.9],[1.16,1.16,.65]);
    body.oval("#644234",[0,4,-2.5],[2.86,3,1.56]);
    body.bezel(brass,[0,8,0],3.45,3.3,.33,[PI/2,0,0]);
    const grip=body.branch("two handed pick",[0,4,0]);
    for(const d of sides){
      grip.line(iron,[[3*d,0,0],[3*d,-1,2],[.6*d,0,4.6+d]],1.1);
      grip.oval(hide,[.6*d,0,4.6+d],[1.25,1.3,1.2]);
    }
    grip.sweep("#b87c48",[[0,0,2.8,.5],[0,0,10,.5]],1,8,[0,1,0],1);
    grip.sweep(metal("#91a9bb"),[[0,-3.5,9.6,.16],[0,-1,10,1.16],[0,1,10,1.2],[0,3.4,9,.32]],1,9,[1,0,0]);
    const sparks=Array.from({length:5},(_,j)=>{
      const chip=deck.branch("Seam flake");
      chip.gem(j%2?shine("#ffbc5a"):"#b97a50",[0,0,0],[.58,.46,.9]);
      return chip.close();
    });
    grip.oval(gold,[0,0,10],[1.1,1.1,1.1]);
    grip.close();body.close();deck.close();
    return (t:number)=>{
      // Load the shoulders, accelerate into the seam, then recoil.
      // The two full impacts per shift coincide with the paired rock releases.
      // Local tip [0,-3.5,9.6] reaches [0,5,11] on the gallery.
      const first=12.8+index*.15;
      const age=t-first-(t>=first+.24?1:0);
      const wind=smooth((age+.76)/.5)*(1-smooth((age+.27)/.27));
      const strike=smooth((age+.27)/.27)*(1-smooth(age/.24));
      const breath=.025*sin(PI*2*t+index)*(1-strike);
      body.bone.rotation.x=.14+.23*strike-.38*wind+breath;
      grip.bone.rotation.x=-.30-.63*wind-.046*strike;
      grip.bone.position.z=1.9*wind;
      const sinceHit=t-first-(t>=first+1?1:0);
      sparks.forEach((chip,j)=>{
        const q=sinceHit<0?1:Math.min(1,sinceHit/(.21+.031*j));
        chip.position.set((j-2)*q*3.4,5+q*(12+j)-20*q*q,11+3*q);
        chip.rotation.x=q*7+j;
        chip.scale.setScalar(1-q);
      });
    };
  });
  return (t:number)=>crew.forEach(move=>move(t));
}

// Local X follows the track, Z is the drum axle. Both terminals
// turn the same endless rope, with the motor at the high end.
export function inclineWinch(station:Sculpt,end:number,radius:number){
  const spool=station.branch(end>0?"Powered haul drum":"Return sheave",[end*19,1.5-radius,0]);
  spool.sweep(iron,[[0,0,-7,.7],[0,0,7,.7]],1,10,[0,1,0],1);
  spool.sweep(brass,[[0,0,-1.3,radius-.45],[0,0,1.3,radius-.45]],1,14,[0,1,0],1);
  for(const d of sides){
    const z=d*5;
    station.line(iron,[[end*13,-1,z],[end*17,4,z],[end*19,-1,z]],1.2);
    station.line(brass,[[end*10,4,z],[end*17,4,z]],.66);
    station.oval(iron,[end*10.6,4,z],[.6,2,2]);
    station.line("#e99937",[[end*11,4,z],[end*11.5,4,z]],1.9);
    // A bright coil winds around each dark piston.
    const coil=Array.from({length:41},(_,i):[number,number,number]=>{
      const a=i*PI/4;
      return [end*(11.5+i*.127),4+1.38*cos(a),z+1.38*sin(a)];
    });
    station.line(metal("#ffd18e"),coil,.34,1,5,1);
    station.oval(iron,[end*19,1.5-radius,z],[1.6,1.7,1.4]);
    spool.bezel(iron,[0,0,1.3*d],radius,radius,.52,[0,0,0],16);
    for(let i=0;i<5;i++){
      const a=i*2*PI/5;
      spool.line(gold,[[0,0,d*1.3],[radius*cos(a),radius*sin(a),d*1.3]],.33);
    }
    if(end>0){
      station.line(iron,[[18,-48,z],[18,0,z]],1.6);
      spool.bezel(brass,[0,0,d*7],4,4,.7,[0,0,0],18);
      for(let i=0;i<6;i++){
        const a=i*PI/3;
        spool.line(gold,[[0,0,d*7],[4*cos(a),4*sin(a),d*7]],.48);
      }
      station.sweep(iron,[[19,1.5-radius,d*3,2.7],[19,1.5-radius,d*6,2.7]],1,12,[0,1,0],1);
      station.bezel(shine("#ff9330"),[19,1.5-radius,d*5],2.8,2.8,.4,[0,0,0],14);
    }
  }
  spool.close();station.close();
  return (travel:number)=>{spool.bone.rotation.z=-travel/radius;};
}

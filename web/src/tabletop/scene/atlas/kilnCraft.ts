import {metal,shine,tau,type Paint,type Sculpt,type V} from "../characters/sculpt";
import {hash} from "./motionMath.ts";

const {sin,cos,PI}=Math;
const copper=metal("#ae643c"), rim=metal("#dca55e"), iron=metal("#28252e"),verdigris=metal("#327177");
const flat:V=[PI/2,0,0];

function collar(m:Sculpt,paint:Paint,y:number,r:number,w:number) {
  m.bezel(paint,[0,y,0],r,r,w,flat,26);
}

// The grate and fuel stay put even when the flame bends in a gust.
export function crucible(m:Sculpt){
  m.loft(iron,[[-8,29,29],[3,34,34],[6,34,34],[9,27,27],[12,15,15],
    [18,20,20],[24,28,28],[29,29,29],[29,25,25],[21,17,17],[19,.1,.1]],undefined,undefined,16,1);
  for(const y of [5,10,20,27])collar(m,y<20?copper:rim,y,y===5?34:y===10?22:y===20?23:29,1.4);
  for(let i=0;i<8;i++){
    const a=tau*i/8;
    const foot=(r:number,y:number):V=>[r*cos(a),y,r*sin(a)];
    m.sweep(copper,[[...foot(34,2),4],[...foot(28,10),2.8],[...foot(28,22),2.9],
      [...foot(32,30),2.3],[...foot(31,37),1]],1,7,[sin(a),0,-cos(a)],2);
    m.oval(rim,foot(31,37),[1.7,2.7,1.7],undefined,6,4);
    m.oval(shine("#fd6b20",.59),foot(19,12),[4,3,4],undefined,8,5);
  }
  for(let i=0;i<19;i++){
    const a=i*2.399,d=18*Math.sqrt((i+.5)/19);
    m.oval(i%3?"#512725":shine("#f05e16",.68),[d*cos(a),22+hash(i)*4,d*sin(a)],
      [6,3.4,5],[.3,a,.2],6,4);
  }
}

export function honeyCradle(m:Sculpt){
  m.loft(iron,[[-8,27,32],[1,35,40],[6,31,36],[8,30,34],[10,.1,.1]],undefined,undefined,10,1);
  for(let i=0;i<6;i++){
    const a=i*PI/3;
    const branch=(r:number,y:number,b=0):V=>[r*cos(a+b),y,r*sin(a+b)];
    m.sweep(copper,[[...branch(29,5),3.8],[...branch(18,14,-.3),3],[...branch(26,28),2.1],
      [...branch(25,34),1]],1,7,[sin(a),0,-cos(a)],2);
    m.oval(rim,branch(25,34),[2,3,2],undefined,7,4);
  }
  collar(m,rim,28,26,1.6);
  collar(m,verdigris,14,20,2.4);
}

export function amberHeart(m:Sculpt){
  for(let i=0;i<7;i++){
    const a=i*PI/3,d=i===6?0:14.6,x=d*cos(a),z=d*sin(a),h=i===6?13:4+hash(i)*4;
    m.loft(verdigris,[[-12,7.9,7.9,z,x],[h,8.4,8.4,z,x],[h+1,7.2,7.2,z,x],
      [h-5,6,6,z,x]],undefined,undefined,6,1);
    const hue=i===6?"#ffe6a0":i%2?"#983b10":"#d27317";
    m.loft(shine(hue,.52),[[h-4,6.2,6.2,z,x],[h+.6,7,7,z,x],[h+2,6.2,6.2,z,x],[h+4,.2,.2,z,x]],
      undefined,(u,v)=>.58+.45*v+.17*sin(tau*u),6,1);
    m.oval(shine("#ffecba",.82),[x-2.2,h+3,z-1.6],[1.55,1.24,1.05],undefined,6,4);
  }
}

export function sunPillar(m:Sculpt){
  const limestone:Paint=["#4b3834",.78,.08];
  m.loft(limestone,[[-12,37,41],[3,36,39],[5,31,33],[11,31,33],[13,24,25],
    [23,21,20],[24,.2,.2]],undefined,undefined,8,1);
  for(let i=0;i<8;i++){
    const a=i*PI/4;
    m.sweep(verdigris,[[cos(a)*32,5,sin(a)*32,2.7],[cos(a)*25,12,sin(a)*25,2],
      [cos(a)*21,22,sin(a)*21,1]],1,6,[sin(a),0,-cos(a)],2);
  }
  collar(m,copper,6,32,1.24);
  collar(m,rim,23,22,1.6);
  for(const side of [-1,1]){
    m.sweep(verdigris,[[side*9,17,2,5],[side*19,24,-1,6],[side*25,38,0,4],
      [side*32,54,0,.25]],1,8,[0,0,1],3);
    m.oval(rim,[side*23,38,0],[4.5,3,3],undefined,9,5);
  }
}

export function sunLens(m:Sculpt){
  m.bezel(rim,[0,0,0],21,21,2,flat,30);
  m.bezel(verdigris,[0,0,0],14,14,1.7,flat,24);
  m.oval(shine("#ffbe44",.52),[0,0,0],[10,6,10],undefined,16,8);
  for(let i=0;i<12;i++){
    const a=i*tau/12;
    m.sweep(i%2?copper:rim,[[10*cos(a),0,10*sin(a),1.7],[16*cos(a),0,16*sin(a),2.6],
      [21*cos(a),0,21*sin(a),.5]],1,6,[0,1,0],1);
  }
}

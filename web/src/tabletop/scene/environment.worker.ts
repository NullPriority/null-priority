import { worlds, type World } from "./worlds";
import { lido, transit } from "./atlas/vacation";
import { atelier } from "./atlas/atelier";
import { foundry, patina, sky } from "./atlas/sky";
import { wilds } from "./atlas/wilds";
import { architecture } from "./atlas/architecture";
import { rivers } from "./atlas/rivers";

// Paint the floor once off the main thread. Coordinates are in a 1600×1000
// design space, with additional rock and water beyond the camera edges.
const pi = Math.PI, tau = pi * 2;

type Point = [number, number];

// Regulate contrast per material, before the scene's physically based light.
// The same grain under water needs much less relief than on dry sandstone.
const grain:Partial<Record<World,number>>={
  dune:.57, rose:.32, hive:.31, fen:.46, paper:.45, glacier:.35, lido:.32, jade:.37, reef:.29,
};
const gain:Partial<Record<World,number>>={
  grove:1.35,sakura:1.34,maple:1.67,storm:1.51,tide:1.48,transit:1.24,eclipse:1.12,orrery:1.16,
  fen:1.23,rose:1.12,hive:1.07,crypt:1.19,glacier:1.09,jade:1.13,reef:1.16,library:1.08,
};

function paint(world: World, width: number, aspect: number, surface?:ImageBitmap) {
  const height = Math.round(width / 1.6);
  const canvas = new OffscreenCanvas(width, height);
  const c = canvas.getContext("2d", { alpha: false })!;
  const p = { ...worlds[world], light: worlds[world].fire };
  const fire = world === "forge", grove = world === "grove";
  let seed = fire ? 999 : grove ? 817 : world==="tide" ? 517 :
    [...world].reduce((n,s)=>Math.imul(33,n)+s.charCodeAt(0),77);
  const random = () => ((seed = Math.imul(1664525,seed) + 1013904223 | 0) >>> 0) / 4294967296;
  const jitter = (a: number) => a * (2 * random() - 1);
  const scale = width / 1600;
  c.setTransform(scale,0,0,-scale,0,height);
  function polygon(points: Point[], fill: string | CanvasGradient, stroke?: string, weight=1) {
    c.beginPath();
    for (const [x,y] of points) c.lineTo(x,y);
    c.closePath(); c.fillStyle=fill; c.fill();
    if (stroke) { c.strokeStyle=stroke; c.lineWidth=weight; c.stroke(); }
  }
  function glow(x:number,y:number,r:number,color:string,alpha:number) {
    c.save();
    c.globalAlpha=alpha;
    const brush=c.createRadialGradient(x,y,0,x,y,r);
    brush.addColorStop(0,color); brush.addColorStop(1,color+"00");
    c.fillStyle=brush; c.fillRect(x-r,y-r,r*2,r*2);
    c.restore();
  }
  function arc(x:number,y:number,r:number,start:number,end:number,color:string,weight:number) {
    c.beginPath(); c.arc(x,y,r,start,end); c.strokeStyle=color;c.lineWidth=weight;c.stroke();
  }
  function chip(x:number,y:number,r:number,color:string) {
    const n=5+Math.floor(random()*4);
    const shape=Array.from({length:n},(_,j):Point=>{
      const theta=(j+jitter(.19))*tau/n, radius=r*(.8+jitter(.24));
      return [x+Math.cos(theta)*radius,y+Math.sin(theta)*radius*.78];
    });
    const surface=c.createLinearGradient(x,y-r,x+.3*r,y+r);
    surface.addColorStop(0,p.pale); surface.addColorStop(.32,color);surface.addColorStop(1,p.dark);
    polygon(shape.map(([x,y])=>[x+1,y+.29*r]),"#070d12");
    polygon(shape,surface,"#0a1015",1);
    polygon([shape[0],shape[1],shape[2],[x-r*.12,y+r*.14]],"#0d10183d");
    polygon([shape[n-2],shape[n-1],shape[0],[x-r*.12,y+r*.14]],p.pale+"3a");
  }
  function leaf(x:number,y:number,length:number,angle:number,color:string) {
    c.save();c.translate(x,y);c.rotate(angle);c.scale(length,length);
    c.fillStyle=color;
    c.beginPath();c.moveTo(0,0);c.quadraticCurveTo(.28,-.54,1,0);c.quadraticCurveTo(.29,.48,0,0);c.fill();
    polygon([[0,0],[.52,-.116],[1,0]],"#f6f6a022");
    c.restore();
  }
  c.fillStyle=p.dark;c.fillRect(0,0,1600,1000);
  function ribbon(points:Point[], ink:string, width:number) {
    c.beginPath();
    for(const [x,y] of points)c.lineTo(x,y);
    c.lineWidth=width;c.strokeStyle=ink;c.stroke();
  }
  function motif(){
    c.save();
    c.translate(800,550); c.scale(1,aspect); c.translate(-800,-550);
  }
  function canopy() {
    // Both carved rings and the inset mark use the same motif origin.
    const heart=556;
    const wood=c.createRadialGradient(800,heart,46,800,heart,805);
    wood.addColorStop(0,"#5b4b34");wood.addColorStop(.51,"#3a3a29");wood.addColorStop(.87,"#193532");wood.addColorStop(1,"#0b2128");
    c.fillStyle=wood;c.fillRect(0,0,1600,1000);
    // The quiet inner table is the cut face of one immense tree.
    const grain=width>=2000?94:width>1100?70:47;
    const slices=width>=2000?190:112;
    for(let i=0;i<grain;i++){
      const r=7+i*960/grain;
      const ring:Point[]=[];
      for(let j=0;j<=slices;j++){
        const a=tau*j/slices;
        const rr=r*(1+.038*Math.sin(a*5+i*.014)+.015*Math.cos(9*a)+.02*Math.sin(a*3))+
          Math.sin(a*13+Math.sin(i*.09))*4+jitter(1.15);
        ring.push([800+.99*Math.cos(a)*rr,heart+.76*Math.sin(a)*rr]);
      }
      ribbon(ring,"#15161161",.8+random()*2.6);
      ribbon(ring.map(([x,y])=>[x,y-1.6]),"#e9c6771a",1);
    }
    glow(800,heart,600,"#25472f",.35);
    for(const side of [1,-1]){
      c.save();
      c.translate(800,heart);c.scale(side,1);
      // The roots are polished high on their ridge and cast shadows in
      // their own grooves. The inset heart is kept below live objects.
      for(let i=0;i<9;i++){
        const y=-468+i*117+jitter(51),z=y*.69+jitter(88);
        const branch=new Path2D();
        const tipX=354+jitter(42),tipY=z-42;
        branch.moveTo(804,y);branch.bezierCurveTo(680,y+142,611,z-56,488,z);
        branch.quadraticCurveTo(414,z-7,tipX,tipY);
        const r=16+random()*28;
        for(const [weight,color,shift] of [[1.23,"#0c131974",7],[1,"#3a3025",1],[.69,"#5f5031",0],[.43,"#8770408c",-3],[.13,"#dfb16e4a",-7]] as const){
          c.save();c.translate(0,shift);c.lineWidth=r*weight;c.lineCap="round";
          c.strokeStyle=color;c.stroke(branch);c.restore();
        }
        glow(488,z,95,"#2b712b",.39);
        for(const sign of [-1,1]){
          c.beginPath();c.moveTo(tipX+18,tipY+8);
          c.quadraticCurveTo(tipX-22,tipY-7,tipX-56,tipY+sign*27);
          c.quadraticCurveTo(tipX-19,tipY+6,tipX+9,tipY+15);
          c.fillStyle="#604626";c.fill();
          for(let k=0;k<4;k++){
            const angle=sign*(.85+k*.53);
            leaf(tipX+9-k*15,tipY+sign*(k*6),26+(k%2)*8,angle,k%2?"#527345":"#355633");
          }
        }
        for(let j=0;j<16;j++){
          const x=476+jitter(105),h=z+jitter(38);
          const a=random()*tau,k=16+random()*27;
          leaf(x+1,h+4,k,a,"#101e18af");
          leaf(x,h,k,a,["#426f39","#294835","#556c35","#6a7036"][j%4]);
          if(j%4===1)glow(x,h,14,"#c6fb78",.44);
        }
      }
      c.restore();
    }
    for(let i=0;i<14;i++){
      const a=i*tau/14+jitter(.2);
      const r=450+random()*170;
      const points:Point[]=[];
      for(let j=0;j<20;j++){
        const d=r+18*j;
        points.push([800+Math.cos(a)*d+jitter(9),heart+Math.sin(a)*d*.81+jitter(7)]);
      }
      ribbon(points,"#100e097f",2.5);
    }
    for(const [x,y] of [[160,250],[1304,925],[1239,35],[340,710],[734,32],[880,984]]) {
      glow(x,y,240,"#0d321f",.76);
      for(let i=0;i<67;i++) {
        const h=x+jitter(219), k=y+jitter(120);
        glow(h,k,11+random()*66,"#a3cb68",random()*.09);
      }
    }
    motif();
    // Paired branches grow from the two temple roots around the seat seal.
    for(const sign of [-1,1]){
      c.save();c.translate(800,heart);c.scale(sign,1);c.globalAlpha=.60;
      for(let k=0;k<4;k++){
        const pts:Point[]=[];
        for(let i=0;i<80;i++){
          const a=(.04+i*.92/79)*pi;
          pts.push([Math.sin(a)*(219+Math.sin(i*.18+k*1.65)*22),284*Math.cos(a)]);
        }
        ribbon(pts.map(([x,y])=>[x+1.5,y+4]),"#110e139f",14);
        ribbon(pts,"#37241d",11);ribbon(pts,"#987042",6);
        ribbon(pts.map(([x,y])=>[x-1,y-1.7]),"#e1c587",1.5);
        for(let i=k*7+15;i<72;i+=16){
          const [x,y]=pts[i];
          leaf(x,y,58+random()*30,-.67+k*.17,"#b6b35a8f");
          leaf(x,y,42+random()*25,.46,"#86a350ac");
        }
      }
      c.restore();
    }
    c.save();c.translate(800,heart);
    for (let n=0;n<8;n++){
      c.rotate(tau/8);
      c.beginPath(); c.moveTo(0,0);c.quadraticCurveTo(113,-77,180,0);c.quadraticCurveTo(113,77,0,0);
      const inlay=c.createLinearGradient(4,-13,171,12);
      inlay.addColorStop(0,"#3021194c");inlay.addColorStop(.44,"#8aab5559");
      inlay.addColorStop(.75,"#dcbf6f5c");inlay.addColorStop(1,"#67442323");
      c.fillStyle=inlay;c.fill();c.lineWidth=3;c.strokeStyle="#daaf5948";c.stroke();
      ribbon([[64,0],[88,5],[132,3],[159,1]],"#f7ce7744",1.3);
    }
    c.restore(); c.restore();
  }
  function material(opacity:number){
    if(!surface)return;
    // The texture and the fitted stone floor share the same camera. Keep the
    // detailed banks on the margins, even at the wider near edge of the lens.
    c.save();
    c.globalAlpha=opacity;
    c.imageSmoothingEnabled=true;
    const rows=Math.round(width/1.6);
    for(let i=0;i<rows;i++){
      const f=i/rows,edge=174*f;
      // Side elevations in the source painting cannot share the tabletop
      // camera. Use its stone only; the animated conductors sit on this plane.
      const inset=world==="storm"?.175:world==="forge"?.16:world==="grove"?.091:0;
      c.drawImage(surface,surface.width*inset,f*surface.height,surface.width*(1-2*inset),surface.height/rows,
        edge,1000*f,1600-2*edge,1000/rows+.1);
    }
    c.restore();
  }
  function moonpool(){
    const depths=c.createRadialGradient(800,556,2,800,556,885);
    depths.addColorStop(0,"#1d4b58");depths.addColorStop(.45,"#0c2a42");
    depths.addColorStop(.76,"#103953");depths.addColorStop(1,"#1c787e");
    c.fillStyle=depths;c.fillRect(0,0,1600,1000);

    material(.76);
    // The maker's seal below is centred on (800,556) in this motif space.
    // Cancel the near-side expansion of the projected mosaic relative to
    // its centre. Each pair of opposing tips then frames the same point.
    motif();
    const rim=(angle:number,r:number):Point=>{
      const y=Math.sin(angle)*r;
      const lens=1+.000251*aspect*y;
      return [800+Math.cos(angle)*r/lens,556+y/lens];
    };
    const curve=(a:number,b:number,r:number,count:number)=>
      Array.from({length:count+1},(_,i)=>rim(a+(b-a)*i/count,r));
    const start=-1.09,end=pi+1.09;
    const height=(i:number)=>.15+.85*Math.sin(i*pi)**.67;
    const radius=(i:number)=>236+26*height(i);
    const mosaic=(f:number,k:number)=>rim(start+f*(end-start),radius(f)-k*68*height(f));
    const braid=(k:number)=>Array.from({length:181},(_,i)=>mosaic(i/180,k));
    c.lineJoin="round";c.lineCap="round";
    polygon([...braid(0),...braid(1).reverse()],"#063249bf","#03172f94",5);
    for(let i=0;i<80;i++){
      const l=(i+.04)/80,r=(i+.96)/80;
      for(let j=0;j<3;j++) {
        const a=j/3+.018,b=(j+1)/3-.018;
        polygon([mosaic(l,a),mosaic(r,a),mosaic(r,b),mosaic(l,b)],
          j===1?"#4599a433":(i+j)%2?"#9cccc337":"#609ca944");
      }
      if(i%4===0) {
        const t=(i+.5)/80;
        polygon([mosaic(t-.006,.50),mosaic(t,.27),mosaic(t+.006,.50),mosaic(t,.73)],"#f7df966a");
      }
    }
    for(const k of [0,.07,.93,1])ribbon(braid(k),k===1||k===0?"#8bdbdba0":"#d9c99152",1.65);
    ribbon(curve(start-.11,end+.11,276,144),"#66d4d95e",1.3);
    ribbon(curve(0,tau,140,96),"#85bcb746",1.3);
    for(let j=0;j<24;j++){
      const angle=tau*j/24;
      ribbon([rim(angle,140),rim(angle,j%3?145:153)],"#dccda96b",2);
    }
    for(const x of [-1,1]){
      const a=-pi/2+x*.469;
      const [u,v]=rim(a,232);
      glow(u,v,40,"#53d6e6",.48);
      polygon([[u,v-9],[u+6,v],[u,v+9],[u-6,v]],"#b7faf1");
    }
    c.restore();

    // Dim reflected bands belong to the water bed. All floating objects,
    // ripples around them and the rising stone banks share a moving layer.
    for(let i=0;i<19;i++){
      const path:Point[]=[];
      for(let x=-85;x<1690;x+=8)path.push([x,78*i+38*Math.sin(.0049*x+i*.51)+5*Math.sin(.019*x+i*.18)-220]);
      ribbon(path,"#50cfd51a",1.8);
      ribbon(path.map(([x,y])=>[x,y+8+Math.sin(x*.008)*7]),"#2886af22",2.6);
    }
    for(let i=0;i<88;i++){
      const x=random()*1700-90,y=random()*1050,r=22+random()*86;
      c.save();c.translate(x,y);c.scale(1,.38);
      c.globalAlpha=.15;
      arc(0,0,r,0,tau,"#86dada",1.2);
      arc(0,0,r*.95,.5,1.65,"#aad5d4",2.3);
      c.restore();
    }
    for(const side of [1,-1]){
      c.save();
      if(side<0){c.translate(1600,0);c.scale(-1,1);}
      for(let i=0;i<28;i++){
        const y=i*41-54;
        glow(58+y*.137,y,98+random()*43,"#36bace",.165);
      }
      for(let i=0;i<6;i++){
        const bank:Point[]=[];
        for(let y=-40;y<1100;y+=6)bank.push([12+y*.142+Math.sin(y*.016+i*.36)*19+16*i,y]);
        ribbon(bank,i%2?"#50ecda51":"#212a588a",i%2?1.6:7.3);
      }
      c.restore();
    }
  }
  if (world!=="forge" && world!=="tide" && world!=="grove"){
    const b=atelier(c,world,aspect,random);
    b.ground();
    switch(world){
      case "lido": lido(b); break;
      case "transit": transit(b); break;
      case "storm": case "voyage": case "eclipse": case "orrery": sky(b); break;
      case "rose": case "dune": case "fen": case "maple": case "hive": case "sakura": wilds(b); break;
      case "crypt": case "clock": case "library": architecture(b); break;
      case "paper": case "jade": case "glacier": case "reef": rivers(b); break;
      default: { const unknownWorld:never=world; throw Error(unknownWorld); }
    }
    if(surface)material(world==="maple"?.94:world==="storm"?.62:.63);
    const relief=grain[world];
    if(relief)patina(c,random,relief);
    b.seal();
  } else {
  const cx=800,cy=556;
  if(grove)canopy();
  else if(!fire)moonpool();
  else{
  // Staggered slabs, hand-cut chamfers and inset joints.
  const tile=96;
  c.save(); c.scale(1,aspect);
  for(let j=-1;j<1000/tile/aspect+1;j++) for(let i=-1;i<1600/tile+1;i++) {
    const x=i*tile+((j&1)?tile*.5:0),y=j*tile;
    const a=tile-2,k=3+random()*7;
    const block:Point[]=[[x,y+k],[x+k,y],[x+a-k,y],[x+a,y+k],[x+a,y+a-k],[x+a-k,y+a],[x+k,y+a],[x,y+a-k]];
    const stone=c.createLinearGradient(x,y-20,x+tile*.3,y+tile*1.6);
    stone.addColorStop(0,p.pale+"51");stone.addColorStop(.1,p.tile);stone.addColorStop(1,p.dark);
    polygon(block,stone,"#060d1442",1.4);
    polygon([block[0],block[1],block[2],[x+a-k,y+1.6],[x+k,y+1.6],[x+1,y+k]],p.pale+"6b");
    polygon(block,random()>.5?"#11121810":"#a9a39809");
    if(random()<.28){
      const ax=x+random()*.75*a;
      polygon([[ax,y+1],[ax+12,y+17],[ax+9,y+21],[ax+20,y+38],[ax+7,y+22],[ax+10,y+17]],"#0c11174a");
    }
  }
  c.restore(); motif();
  // A central, quiet negative-space area and a recessed maker's seal.
  glow(cx,cy,650,p.pale,.14);
  c.save(); c.translate(cx,cy);
  const ticks = 12;
  for(const r of [121,127,194,213,220,268,276]) {
    arc(0,1,r,0,tau,"#000d198c",3.4);
    arc(0,0,r,0,tau,p.edge+"68",1.3);
  }
  c.globalAlpha=.55;
  for(let i=0;i<ticks;i++){
    c.rotate(tau/ticks);
    const angle=pi/ticks;
    arc(0,0,247,-angle+.017,angle-.017,p.dark,37);
    arc(0,0,258,-angle+.018,angle-.018,p.edge+"55",2.3);
      polygon([[133,0],[168,-19],[219,0],[168,19]],p.dark,p.edge+"88",1.6);
      polygon([[143,0],[169,-9],[197,0],[169,9]],p.edge+"34");
    for(let n=-3;n<=3;n++){
      c.save();c.rotate(n*angle/4);
      c.fillStyle=p.edge;c.fillRect(232,-.8,n===0?19:8,1.6);c.restore();
    }
    polygon([[266,0],[276,-7],[289,0],[276,7]],p.dark,p.edge,1.4);
    polygon([[271,0],[276,-3],[283,0],[276,3]],p.light);
  }
  c.restore();

  }
  if(fire)c.restore();
  if(fire||grove)material(grove?.84:.63);
  motif();
  c.save(); c.translate(cx-97,cy-97);c.scale(1.94,1.94);
  const seal=new Path2D("M62 12A40 40 0 0 0 18 74L25 64A29 29 0 0 1 55 21Z M38 88A40 40 0 0 0 82 26L75 36A29 29 0 0 1 45 79Z M74 5H88L26 95H12Z");
  c.fillStyle=p.edge+"2e"; c.fill(seal); c.lineWidth=1.2;c.strokeStyle="#07101766";c.stroke(seal);
  c.restore();
  c.restore();
  // The ragged shoreline narrows toward the distant end of the table.
  if(world!=="tide")for(const side of [1,-1]){
    c.save();if(side<0){c.translate(1600,0);c.scale(-1,1);}
    const line:Point[]=[];
    for(let i=-1;i<=70;i++){
      const y=i*15;
      const x=(grove&&surface?10:52) + .142*y + 16*Math.sin(y*.017+side*.7) + 59*Math.pow(Math.abs(y-470)/555,3) + jitter(10);
      line.push([x,y]);
    }
    c.save();
    polygon([...line,[-5,1020],[-5,-30]],p.deep);
    c.clip();
    for(let j=0;j<(grove?220:650);j++){
      const y=random()*1100-50, x=random()*342;
      const rgb=fire ? (random()<.44?"#ffbf4c":"#ff5719") : p.light;
      glow(x,y,12+random()*54,rgb,random()*.5);
    }
    if (fire) {
      for(let j=0;j<300;j++){
        const x=random()*312,y=random()*1010,r=random()**2*33+3;
        chip(x,y,r,"#632c24");
      }
    } else {
      for(let i=0;i<56;i++){
        const x=180+jitter(171),y=random()*1050;
        for(let k=0;k<5;k++)arc(x,y,20+k*6,1.3,3+jitter(1),"#9afae659",1.2);
      }
    }
    c.restore();
    for(const [x,y] of line)glow(x,y,49,fire?"#fa4710":p.light,fire?.27:.12);
    for(const [x,y] of line){
      if(random()<.91 && fire)chip(x,y,6+random()*22,p.tile);
      for(let n=0;n<3;n++){
        const xx=x+jitter(25), yy=y+jitter(18);
        if(grove&&surface&&n!==1)continue;
        if(grove){
          const h=random();
          for(let k=-2;k<=2;k++)leaf(xx,yy,(10+random()*27),h*2+k*.8,["#37532c","#16312e","#62703b","#334e39","#587737"][k+2]);
        } else if(!fire && random()<.45) {
          c.fillStyle="#376963";c.beginPath();c.arc(xx,yy,8+random()*11,.29,tau);c.lineTo(xx,yy);c.fill();
          if(random()<.31)for(let j=0;j<8;j++)leaf(xx,yy,13,j*tau/8,"#ecbecb");
        } else chip(xx,yy,2+random()*6,p.dark);
      }
    }
    // Gold joinery anchors both sides of the architectural rim.
    if(fire)for(const k of [0,5,13]){
      polygon([[k+81,0],[k+223,1000],[k+226,1000],[k+84,0]],p.edge+"a1");
    }
    c.restore();
  }
  if(grove&&!surface) for(const side of [-1,1]){
    for(let i=0;i<12;i++) {
      const x=800+side*(702-i*6), y=(i*387)%933;
      for(let j=0;j<18;j++) {
        const angle=random()*tau;
        const size=14+random()*44;
        leaf(x+jitter(94),y+jitter(71),size,angle,["#173a26","#29502e","#3d6338","#576e34"][j%4]);
      }
    }
  }
  const vignette=c.createRadialGradient(800,477,140,800,477,891);
  vignette.addColorStop(0,"#091b2e05");vignette.addColorStop(.7,"#050a1512");vignette.addColorStop(1,"#00051186");
  c.fillStyle=vignette;c.fillRect(0,0,1600,1000);
  }
  if(fire)foundry(atelier(c,world,aspect,random));
  // A little grain breaks up the broad stone surfaces without changing the
  // contrast of live labels, which are always painted by the DOM afterwards.
  const pixels=c.getImageData(0,0,width,height);
  const values=pixels.data;
  // Lift the lower midtones under the cinema lighting without blowing out
  // emissive ore, reflections or the tiny inlays lining the shore.
  const exposure=gain[world]??(surface?1.18:1);
  const curve=Uint8ClampedArray.from({length:256},(_,n)=>n*exposure/(1+(exposure-1)*n/255));
  for(let i=0;i<values.length;i+=4){
    const n=jitter(4.4),r=curve[values[i]],g=curve[values[i+1]],b=curve[values[i+2]];
    // Same sky reflected in shaded grain. Preserve the original local hue
    // at the high end of the curve, where fire and sunlit edges sit.
    const luma=.26*r+.62*g+.12*b;
    const cool=Math.max(0,1-luma/115);
    values[i]=r*.91+luma*.09+n+cool*2;
    values[i+1]=g*.91+luma*.09+n+cool*6;
    values[i+2]=b*.91+luma*.09+n+cool*12;
  }
  return values.buffer;
}

const illustrated:readonly World[]=["tide","storm","sakura","grove","forge","maple"];
self.onmessage = async ({data}:{data:{world:World;width:number;aspect:number}}) => {
  let surface:ImageBitmap|undefined;
  try{
    if(illustrated.includes(data.world)&&typeof createImageBitmap==="function"){
      const image=await fetch("/assets/table-surfaces/"+data.world+".webp",{signal:AbortSignal.timeout(1800)});
      if(image.ok)
        surface=await createImageBitmap(await image.blob());
    }
  }catch{ /* The local procedural surface also works without the optional artwork. */ }
  try{
    const bytes=paint(data.world,data.width,data.aspect,surface);
    self.postMessage({bytes,illustrated:!!surface},{transfer:[bytes]});
  }finally{surface?.close();}
};

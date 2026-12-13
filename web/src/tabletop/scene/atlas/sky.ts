import { around, polar, tau, type Brush, type Point } from "./atelier";


// Broad material variation is computed once in the painting worker. A small
// ridged noise field catches light like chipped slate without a frame loop.
export function patina(c:OffscreenCanvasRenderingContext2D,seed:()=>number,strength:number){
  const width=512,height=320;
  const layer=new OffscreenCanvas(width,height),ctx=layer.getContext("2d")!;
  const img=ctx.createImageData(width,height), relief=new Float32Array(width*height);
  for(const pitch of [36,16,8,4,2]){
    const stride=Math.ceil(width/pitch)+1;
    const grid=Float32Array.from({length:stride*(Math.ceil(height/pitch)+1)},()=>seed()-.5);
    for(let y=0;y<height;y++){
      const row=Math.floor(y/pitch)*stride,t=y%pitch/pitch,v=t*t*(3-2*t);
      for(let x=0;x<width;x++){
        const index=row+Math.floor(x/pitch),s=x%pitch/pitch,u=s*s*(3-2*s);
        const top=grid[index]*(1-u)+grid[index+1]*u;
        const low=grid[index+stride]*(1-u)+grid[index+stride+1]*u;
        relief[y*width+x]+=Math.abs((top*(1-v)+low*v))*Math.sqrt(pitch);
      }
    }
  }
  for(let i=0;i<relief.length;i++){
    const n=(relief[i]-1.9)*22+(relief[Math.max(i-width-1,0)]-relief[i])*68;
    img.data[i*4]=img.data[i*4+1]=img.data[i*4+2]=124+n;
    img.data[i*4+3]=255;
  }
  ctx.putImageData(img,0,0);
  c.save();c.globalCompositeOperation="soft-light";c.globalAlpha=strength;
  c.drawImage(layer,0,0,1600,1000);c.restore();
}

export function foundry(b:Brush){
  const {c,cos,sin,rnd,one,j,grad,haze,shape,stroke,shore}=b;
  // The kettles sit on a bed of charred rock beside the molten channels.
  // The visible margin falls away toward the top of the camera.
  shore((side,x)=>{
    const edge=(y:number)=>x(y)+27+12*sin(y*.024+side)+7*cos(y*.095);
    for(let k=0;k<18;k++){
      const y=k*63-28;
      haze(edge(y),y,132,"#ff6628",.32);
    }
    for(let i=0;i<188;i++){
      const y=rnd(1000),u=edge(y)+j(66),r=5+rnd(21);
      const pts=around(7,(_,a)=>polar(u,y,r*(1+j(.27)),a,.93));
      shape(pts.map(([px,py])=>[px+6,py+9] as Point),"#140d12aa");
      shape(pts,grad(u-r,y-r,u+r,y+r,"#ffc57d","#873a27","#3f2831","#170f17"),"#1f1417",1.7);
      shape([pts[2],pts[3],pts[4],[u+2,y-1]],"#2214218c");
      stroke(pts.slice(4,7),i%3?"#ffa65087":"#ffb179cc",1.16);
    }
  });
  c.save();
  for(let i=0;i<685;i++){
    const y=rnd(1000),u=rnd(1600),p=one(["#0a10195c","#f0b87121","#160a0c44"]);
    stroke([[u,y],[u+j(8),y+j(4)],[u+j(14),y+j(9)]],p,.4+rnd(.86));
  }
  c.restore();
  patina(c,rnd,.51);
}

// Frayed dust lanes light up at the outside of the lens. Paint the gas
// before the close bodies so it passes behind the eclipsing disc and rings.
export function starlight(b:Brush){
  const {world,c,shore,rnd,j,sin,cos,haze,oval,one,stroke}=b;
  const sunset=world==="eclipse",deep=world==="transit";
  const tones=sunset?["#9e4182","#ef8547","#bb5f77"]:deep?["#8648df","#6470ee","#5ec8ef"]:["#156890","#579dbc","#667cc2"];
  shore((side,edge)=>{
    const lane=(y:number)=>edge(y)+91+78*sin(y*.009+side)+35*cos(y*.021-side);
    c.save();c.globalCompositeOperation="screen";
    for(let i=0;i<198;i++){
      const y=rnd(1020),x=lane(y)+j(48),w=13+rnd(77);
      const tone=tones[Math.floor((y/243)+(side===1?0:1))%3];
      haze(x,y,w,tone,(deep?.072:.041)*(.32+Math.abs(sin(y*.005+side))));
      for(let k=0;k<6;k++){
        const u=x+j(w*1.74),v=y+j(w),r=.54+1.26*rnd()**5;
        oval(u,v,r,r,one(["#d9ffffad","#ffd6b694","#b4bdff77"]));
      }
    }
    c.restore();
    for(let i=0;i<73;i++){
      const y=rnd(1040);
      haze(lane(y)-7+j(19),y,15+rnd(42),"#050a1c",.36);
    }
    for(let i=0;i<9;i++){
      const y=(i+.38)*112+j(35),x=lane(y)+j(89),r=1.2+rnd(1.84);
      haze(x,y,r*12,sunset?"#ff8246":"#829fff",.69);
      stroke([[x-r*4,y],[x+r*4,y]],"#ffeed492",.93);
      stroke([[x,y-r*6],[x,y+r*6]],"#d4ecff91",1.24);
      oval(x,y,r,r,"#f3ffff");
    }
  });
}

export function sky(b: Brush) {
  const {
    world,
    c,
    p,
    pi,
    sin,
    cos,
    rnd,
    j,
    one,
    at,
    stroke,
    shape,
    oval,
    ring,
    grad,
    haze,
    gem,
    pebble,
    sparks,
    spin,
    centre,
    shore,
  } = b;
  if (world === "storm" || world === "voyage") return skies(b);
  const eclipse = world === "eclipse";
  starlight(b);
  const stars: Point[] = [];
  for (let i = 0; i < 2000; i++) {
    const x = rnd(1600),
      y = rnd(1000);
    const a = rnd(0.95),
      wide = (Math.abs(x - 800) / 800) ** 3;
    oval(x, y, a, a, one(["#acb5e2a3", "#ffd19366", "#7caccc66"]));
    if (i % 57 === 0) {
      stars.push([x, y]);
      sparks(x, y, 1 + wide * 5, p.glint);
    }
  }
  for (let i = 0; i < 148; i++) {
    const x = rnd(1600),
      y = 500 + sin(x * 0.005) * 215 + j(109);
    haze(
      x,
      y,
      25 + rnd(170),
      one(eclipse ? ["#8b2362", "#cf5726", "#7832da"] : ["#3671b9", "#59378e", "#1d8aa2"]),
      0.07,
    );
  }
  if (eclipse) {
    centre(() => {
      // A turbulent corona backlights the dark body. Thin vapour follows
      // the direction of the vortex rather than radiating like clock ticks.
      haze(0, -22, 424, "#d54242", .6);
      for(let k=0;k<540;k++){
        const a=rnd(tau), crown=Math.max(0,sin(a*7)+.45*sin(a*19+1.7)+.28*cos(a*28));
        const r=193+rnd(8)+rnd(45)*crown;
        c.beginPath(); c.moveTo(179*cos(a),179*sin(a));
        c.bezierCurveTo(r*cos(a+.06),r*sin(a+.06),r*cos(a+.14),r*sin(a+.14),188*cos(a+.18),188*sin(a+.18));
        c.strokeStyle=one(["#ff9c695e","#fff7ba4d","#f1654158","#f382512b"]);
        c.lineWidth=.55+rnd(1.37);c.stroke();
      }
      for(let r=206;r>181;r-=3)ring(0,0,r,"#fc7a411e",4.5);
      ring(0,0,183,"#fff4b9",3.7);
      const umbra=c.createRadialGradient(-23,45,6,0,0,182);
      umbra.addColorStop(0,"#080918");umbra.addColorStop(.92,"#0c0a20");umbra.addColorStop(1,"#421535");
      oval(0,0,181,181,umbra);
      at(0,0,-.205,()=>{
        for(let i=0;i<126;i++){
          const r=216+rnd(290), start=rnd(2.5)-.36;
          ring(0,0,r,one(["#db78496d","#cc667751","#ffc58489","#ffffcf40"]),1+rnd(2.5),start,start+.08+rnd(1.4));
        }
      },1,.24);
    },.73);
    shore((side,x)=>{
      for(let i=0;i<59;i++){
        const y=rnd(1000),u=x(y)+j(106),r=2+rnd(22);
        const color=one(["#32172b","#332347","#291327"]);
        haze(u,y,r*2.7,"#f86d4d",.23);
        pebble(u,y,r,color);
        stroke([[u+r*.21,y+r*.63],[u+r*.58,y+r*.37],[u+r*.53,y+r*.18],[u+r*.84,y-r*.2]],"#ffbe8057",.9);
      }
      for(let i=0;i<17;i++){
        const y=rnd(1000),u=x(y)+j(55);
        stroke([[u-14,y+34],[u+7,y-17]],"#f99f763d",1);
        sparks(u,y,2+rnd(5),"#ffbe90");
      }
    });
    return;
  }

  // Hammered bronze laminae in a star chart. Each ring is cut from one
  // continuous bezel, with bright facets confined to the lit quadrant.
  function arm(r:number,w:number,start=0,end=tau){
    ring(0,3,r,"#030812aa",w+5,start,end);
    ring(0,0,r,grad(-r,-r,r,r,"#472c27","#e2bf84","#875338","#4e3a30","#ddba81","#593921"),w,start,end);
    ring(0,-.65,r-.48*w,"#fff2b4ad",1.2,start,end);
    ring(0,.76,r+.33*w,"#382119c4",1.4,start,end);
    for(let i=0;i<36;i++){
      const angle=start+rnd(end-start);
      ring(0,0,r+j(w*.31),i%3?"#fdf1ba3d":"#39201c77",.82,angle,angle+rnd(.16));
    }
  }
  for(let n=0;n<stars.length-2;n+=4) {
    const [x,y]=stars[n];
    const cluster:Point[]=[[x,y],[x+37,y-54],[x+119,y-52],[x+151,y+4]];
    stroke(cluster,"#ead89f37",.8);
    for(const [u,v] of cluster)oval(u,v,1.7,1.7,"#ffefad77");
  }
  centre(()=>{
    haze(0,0,366,"#1784be",.29);
    arm(302,14);arm(275,2.2);arm(97,5);
    spin(120,i=>{
      const major=i%10===0;
      stroke([[280,0],[major?320:i%5===0?304:291,0]],major?"#fff1ba":"#bf9a62",major?2.5:1.15);
      if(major){
        gem(310,0,4.7,"#51c6c7");
        shape([[319,0],[347,-8],[359,0],[347,8]],"#0a1629","#bb9057",1);
        stroke([[320,0],[354,0]],"#fbe4ad",.9);
      }
    });
    spin(24,()=>{
      c.beginPath();c.moveTo(111,-13);c.bezierCurveTo(148,-58,222,42,258,-27);
      c.strokeStyle="#d9bb757e";c.lineWidth=1;c.stroke();
    });
    at(0,0,-.41,()=>arm(454,5),1,.43);
    at(0,0,.69,()=>arm(363,3),1,.53);
  },.62);
  shore((side,x)=>{
    for(let i=0;i<3;i++){
      const y=104+i*377+29*side, u=x(y)-16;
      at(u,y,-.39*side,()=>{
        const r=43+i*7;
        haze(-5,-12,r*2.5,"#388bcc",.48);
        arm(1.44*r,5.6);
        at(0,0,0,()=>arm(1.83*r,8,pi,tau),1,.36);
        const lens=c.createRadialGradient(-.34*r,-.42*r,1,0,0,r);
        lens.addColorStop(0,"#a9e8ff");lens.addColorStop(.15,"#48839c");lens.addColorStop(.66,"#1d3354");lens.addColorStop(1,"#05091c");
        oval(0,0,r,r,lens,"#bb9c65",2.4);
        for(let a=0;a<34;a++){
          const bx=j(.67*r),by=j(.67*r);
          oval(bx,by,.5+rnd(1),.5+rnd(1),"#c2effc76");
        }
        at(0,0,0,()=>arm(1.83*r,8,0,pi),1,.36);
        sparks(-r*.45,-r*.42,4,"#d5f6ff");
      });
    }
  });
}

function skies(b: Brush) {
  const {
    world,
    c,
    p,
    pi,
    sin,
    cos,
    rnd,
    j,
    one,
    at,
    stroke,
    shape,
    oval,
    ring,
    grad,
    haze,
    gem,
    spin,
    centre,
    shore,
  } = b;
  const storm = world === "storm";
  for (let n = 0; n < 37; n++) {
    const x = rnd(1600),
      y = rnd(1000);
    for (let i = 0; i < 14; i++) haze(x + j(92), y + j(47), 25 + rnd(84), i % 3 ? p.pale : p.dark, 0.093);
  }
  if (storm) {
    // A shadowed fan of wet slate under the weather glass.
    for(let k=0;k<6;k++){
      const v=129+k*143;
      for(let j=0;j<6;j++){
        const x=j*310+((k%2)?-193:-41);
        const tile:Point[]=[[x,v-144],[x+228,v-139],[x+258,v-122],[x+313,v-119],[x+302,v-6],[x+34,v-4],[x,v-18]];
        shape(tile,grad(x,v-141,x+29,v,"#9bacd41a","#252c4929","#101a3742"),"#070f201f",2);
        stroke(tile.slice(0,4),"#b6d4ed21",1.15);
      }
    }
    patina(c,rnd,.32);
    centre(() => {
      spin(6, () => {
        shape(
          [
            [84, 0],
            [232, -46],
            [217, -12],
            [345, -76],
            [163, 33],
            [192, -7],
          ],
          "#849ae9",
          "#adc7fc",
          1.8,
        );
        ring(0, 0, 261, p.edge, 2, 0.01, 0.69);
      });
      ring(0, 0, 115, p.edge, 2);
    }, 0.23);
  } else {
    // Quarter-sawn planks. Keep the caulking narrow: wide black shadows
    // should only occur under actual hardware, not every strip of timber.
    for (let i = 0; i < 37; i++) {
      const x = i * 46;
      const cut=one(["#5a4134","#533f35","#564031","#4e3d36"]);
      c.fillStyle=grad(x,0,x+46,0,cut,"#634635",cut);
      c.fillRect(x,0,46,1000);
      const knot=41+rnd(912),center=12+rnd(20);
      for(let k=0;k<24;k++){
        const offset=1+k*1.87,phase=rnd(tau);
        const grain=Array.from({length:86},(_,j):Point=>{
          const y=j*12,curve=(y-knot)/51;
          const bend=(offset<center?-1:1)*Math.exp(-curve*curve)*7;
          return [x+Math.min(45,Math.max(1,offset+bend+2.4*sin(y*.026+i)+.92*cos(j*.98+phase))),y];
        });
        stroke(grain,k%2?"#ca995631":"#23121944",rnd(.89)+.34);
      }
      at(x+center,knot,.052,()=>{
        for(let r=6;r>0;r-=1.3)oval(0,0,r,r*4.4,"#361c1c37","#c38a573d",.84);
      });
      stroke([[x+1,0],[x+1,1000]],"#ffc5844d",1.35);
      stroke([[x+45,0],[x+45,1000]],"#130f1bc2",1.8);
      for (let j = 0; j < 7; j++) {
        const y = (i*117)%284+284*j;
        if(y>1000)break;
        stroke(
          [
            [x, y],
            [x + 45, y],
          ],
          "#14172870",
          1.3,
        );
        for(const dx of [6,38]){
          oval(x+dx,y+5,2.14,2.14,"#19111b");
          oval(x+dx,y+4,1.4,1.4,"#e8b076aa");
        }
      }
    }
    patina(c,rnd,.36);
    // Cast two tapering shadows from the rigging, with the ropes and
    // travellers fastened to the same side as the suspended rail.
    shore((side,x)=>{
      for(let i=0;i<3;i++){
        const y=126+i*252+side*23;
        const line=around(42,k=>{
          const t=k/41,v=y+242*t;
          return [x(v)+54+79*sin(t*pi),v];
        });
        stroke(line.map(([u,v])=>[u+14,v+15]),"#19132070",11);
        stroke(line,"#25191d",7);
        stroke(line,"#946640",4.9);
        stroke(line.map(([u,v])=>[u-.45,v-.83]),"#ffc07a94",1.16);
        for(let k=5;k<39;k+=7){
          const [u,v]=line[k];
          oval(u,v,5,5,"#4c3024","#e0aa64",1);
          oval(u-1,v-1,1.8,1.8,"#ffdea3");
        }
      }
    });
    centre(() => {
      haze(0,0,346,"#111728",.72);
      ring(0,0,219,"#1a1722",38);
      ring(0,0,208,p.edge,2);
      ring(0,0,104,p.fire,2.3);
      for(let i=0;i<12;i++){
        const [x,y]=polar(0,0,220,i*tau/12);
        gem(x,y,7,"#82d7fa");
      }
      spin(16, (i) => {
        const r = i % 2 ? 153 : i % 4 ? 211 : 295;
        shape(
          [
            [56, -14],
            [r, 0],
            [56, 14],
          ],
          p.dark,
          p.edge,
          2,
        );
        shape(
          [
            [56, 0],
            [r, 0],
            [56, 14],
          ],
          i % 4 ? p.edge : "#fc7540",
        );
      });
      [181, 232, 241, 256].forEach((r) => ring(0, 0, r, p.edge, 1.8));
      spin(64, (i) =>
        stroke(
          [
            [241, 0],
            [i % 4 ? 246 : 256, 0],
          ],
          p.edge,
          1.6,
        ),
      );
    }, 0.39);
  }
  shore((s, x) => {
    for (let i = 0; i < 54; i++) {
      const y = rnd(1090),
        u = x(y) + j(70);
      haze(u, y, 25 + rnd(106), storm ? "#7863b7" : "#93dcfe", storm?.45:.34);
      for (let n = 0; n < 5; n++) {
        const v = u + j(40),
          w = y + j(29),
          r = 12 + rnd(39);
        if(!storm){
          haze(v,w,r*1.9,"#afd8ea",.23);
          haze(v-6,w-11,r,"#e2ffff",.27);
          continue;
        }
        oval(
          v,
          w,
          r,
          r * 0.74,
          grad(v, w - r, v, w + r, storm ? "#bbc7ed45" : "#dbf7ff9c", storm ? "#15193a67" : "#63bee46c"),
        );
      }
    }
    if (storm) {
      for (let n = 0; n < 4; n++) {
        const y = 60 + 269 * n + j(21),
          u = x(y),
          col = "#9fc9ff";
        at(u, y, s * 0.51, () => {
          shape(
            [
              [-16, 80],
              [-7, 0],
              [0, -52],
              [10, 0],
              [16, 80],
            ],
            grad(-14, 0, 14, 0, p.dark, p.edge, p.dark),
            p.edge,
            1.4,
          );
          for (let k = 0; k < 5; k++) oval(0, 18 + k * 8, 16, 4, p.dark, p.edge, 1.5);
          gem(0, -24, 18, p.fire);
          haze(0, -24, 74, p.fire, 0.88);
        });
        // Inked feeder under the conductor, leaving the transient sparks
        // and the return pulse to the animated board surface.
        const feeder: Point[] = [[u, y + 39], [u - 21, y + 86], [u - 30, y + 112], [u - 30, y + 170]];
        stroke(feeder, "#10132c", 6);
        stroke(feeder, col + "65", 1.4);
        for (let j=0;j<18;j++){
          const dx=u+rnd(85)-23,dy=y-57+rnd(175);
          stroke([[dx,dy],[dx-3,dy+9]],"#eefaff37",.86);
        }
      }
    } else {
      // Two suspended jetty rails with chased brass segments and recessed glass beacons.
      const rail=(shift:number)=>Array.from({length:68},(_,i):Point=>[x(i*16)+shift,i*16]);
      const brass=grad(0,0,115,992,"#734024","#f6d28e","#975c30","#edc374","#826445");
      stroke(rail(0),"#1a1924",39);
      for(const d of [-14,-9,7,12])stroke(rail(d),d%2===0?brass:"#6b4739",3);
      for(let k=0;k<56;k++){
        const y=k*19,u=x(y);
        stroke([[u-6,y-4],[u+5,y+1]],"#976035",4.6);
        stroke([[u-6,y-5],[u+5,y]],"#dca464",1.06);
      }
      for(let i=0;i<4;i++){
        const y=136+i*244+s*36,u=x(y);
        at(u,y,-.115,()=>{
          const alloy=grad(-43,-3,39,8,"#57322b","#cb8447","#fff4b3","#8a582b","#c59456","#493127");
          for(const side of [-1,1])at(0,0,0,()=>{
            const arm:Point[]=[[0,-66],[53,-29],[69,-9],[110,0],[69,11],[48,39],[0,66]];
            shape(arm,"#141525",alloy,4.3);
            stroke([[10,-52],[35,-32],[58,-21],[70,-5],[90,0],[68,7],[46,26],[10,45]],alloy,3.8);
            shape([[16,1],[56,-14],[71,0],[57,11]],alloy);
            gem(67,0,6,"#bce9fb");
          },side,1);
          oval(0,5,49,49,"#13131c");
          oval(0,0,49,49,alloy);
          ring(0,0,40,"#462b31",5);
          ring(0,0,36,"#f5d89b",1.7);
          gem(0,0,29,"#56bfc9");
          for(let k=0;k<12;k++) {
            const [x,y]=polar(0,0,43,k*tau/12);
            oval(x,y,2.3,2.3,"#42272b");
          }
          haze(0,-4,65,"#68d6f5",.56);
          for(let k=0;k<4;k++)stroke([[k*8-16,-37],[k*6-55,-112],[k*8-14,-208]],k%2?"#b58749":"#201723",2.1);
        });
      }
    }
  });
}

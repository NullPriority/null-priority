import {around, polar, tau, type Brush, type Point} from "./atelier";

// Shaded relief is baked into the floor by the one-shot environment worker.
// The dark seat, warm rolled edge and hairline reflection belong to the
// same path. In particular, no silhouette-sized glow sits above game text.
function relief(b:Brush){
  const {c,grad,at,j,sin,cos,stroke,rnd,haze}=b;
  const brass=(x:number,y:number,r:number)=>grad(x-r,y-r,x+r,y+r,
    "#583021","#ad6533","#f5d58d","#8f4f22","#513124","#e9b656","#875326");
  const ribbon=(p:Path2D,ink:string|CanvasGradient,width:number)=>{
    c.strokeStyle=ink;c.lineWidth=width;c.stroke(p);
  };
  function bevel(d:string|Path2D,paint:string|CanvasGradient,w:number){
    const p=typeof d==="string"?new Path2D(d):d;
    c.save();c.translate(w*.29,w*.68);
    ribbon(p,"#0b0a12a0",w*1.42);c.restore();
    ribbon(p,"#271e23",w*1.1);ribbon(p,paint,w);
    c.save();c.translate(-w*.18,-w*.29);
    ribbon(p,"#ffedb463",Math.max(.48,.18*w));c.restore();
  }
  function slab(p:Point[],color:CanvasGradient,side:string,luster:string,depth:number){
    b.shape(p.map(([x,y])=>[x+depth*.21,y+depth]),"#080f19ab");
    b.shape(p.map(([x,y])=>[x,y+depth*.61]),side);
    b.shape(p,color);
    stroke(p.slice(Math.ceil(p.length*.5)),luster,1.4);
  }
  // Branching marble veins never repeat from one side to the other.
  const veining=(ink:string,highlight:string,count=26)=>{
    for(let n=0;n<count;n++) {
      let x=rnd(1800)-100,y=rnd(1100)-50,a=rnd(tau);
      const p:Point[]=[[x,y]];
      for(let k=0;k<54;k++){
        a+=j(.49);
        x+=cos(a)*(6+rnd(10));y+=sin(a)*(6+rnd(10));p.push([x+j(1.8),y+j(1.8)]);
        if(k%15===2)stroke([[x,y],[x+j(14),y+j(24)],[x+j(27),y+j(37)]],highlight,.62);
      }
      stroke(p,ink,2+rnd(2));stroke(p.map(([u,v])=>[u-.73,v-1.08]),highlight,.89);
    }
  };
  function fleck(color:string,number:number){
    c.fillStyle=color;
    for(let i=0;i<number;i++){
      const x=rnd(1600),y=rnd(1000);
      c.fillRect(x,y,.38+rnd(1.62),.46+rnd(.92));
    }
  }
  function enamel(x:number,y:number,w:number,h:number,color:string){
    const ring=brass(x,y,Math.max(w,h));
    b.oval(x+1,y+3,w+2,h+1,"#141026af");
    b.oval(x,y,w+1.5,h+1.5,ring);
    const p=around(8,(_,a)=>[x+w*Math.sin(a),y+h*Math.cos(a)]);
    b.shape(p,grad(x-w,y-h,x+w,y+h,"#d5eeee",color,"#111526"));
    for(let i=0;i<8;i+=2)b.shape([p[i],p[i+1],[x-w*.2,y-h*.25]],i===4?"#fffac265":"#09091942");
    b.oval(x-w*.21,y-h*.45,w*.19,h*.09,"#fff9ec");
    haze(x,y,w*2.3,color,.18);
  }
  // Woven maker's mark setting. Leave the middle for atelier.seal().
  function tracery(k:number,len:number,tone:string,opacity=.5){
    b.centre(()=>b.spin(k,()=>{
      const ink=brass(92,0,len);
      const width=len*Math.sin(Math.PI/k);
      const loop=new Path2D();
      loop.moveTo(94,0);
      loop.bezierCurveTo(130,-width*.37,len*.82,width*.61,len,0);
      loop.bezierCurveTo(len*.78,width*.09,len*.58,-width*.45,108,0);
      bevel(loop,ink,2.4);
      const inlay=new Path2D();
      inlay.moveTo(113,0);
      inlay.quadraticCurveTo(len*.72,-width*.27,len*.881,0);
      ribbon(inlay,tone,1.5);
      enamel(len+7,0,6,3.6,tone);
    }),opacity);
  }
  return {brass,ribbon,bevel,slab,veining,fleck,enamel,tracery,at};
}

export function wilds(b:Brush){
  const {world}=b;
  if(world==="rose")return chapel(b);
  if(world==="dune")return gate(b);
  if(world==="hive")return honey(b);
  if(world==="fen")return hollow(b);
  return lacquer(b);
}

function lacquer(b:Brush){
  const {world,c,grad,j,rnd,one,at,stroke,oval,haze,spin,shore,sin,cos}=b;
  const {brass,bevel,ribbon,fleck,tracery}=relief(b);
  const pink=world==="sakura";
  const bark=pink?"#553244":"#572824";
  // A lacquer bridge with an actual crown, darkened seams and wet specular streaks.
  c.fillStyle=grad(0,0,0,1050,pink?"#281625":"#261b20",bark,pink?"#261425":"#201720");
  c.fillRect(0,0,1600,1000);
  if(!pink){
    // Stepping stones in the autumn pass. Different cuts of slate catch
    // the last sidelight, with leaf litter collecting at the joints.
    for(let row=0;row<8;row++) {
      const y=row*143-65;
      for(let i=0;i<8;i++){
        const x=i*259-227+(row%2)*120;
        const slab:Point[]=[[x+21,y],[x+238,y],[x+257,y+17],[x+257,y+119],[x+239,y+140],
          [x+20,y+140],[x,y+121],[x,y+19]];
        b.shape(slab,"#171621");
        b.shape(slab.map(([u,v])=>[u,v-2]),grad(x,y,x+162,y+176,"#633632","#412726",one(["#2b2130","#361e29","#382629"])));
        stroke(slab.slice(0,3),"#ffc58733",1.6);
        haze(x+119,y+114,105,"#b25422",.13);
      }
    }
    relief(b).veining("#281b251f","#d7945a2e",31);
  }
  if(pink)for(let i=0;i<16;i++){
    const y=70*i-28, curve=(x:number)=>y+21*(x/800-1)**2;
    const board=around(121,(k):Point=>[k*14,curve(k*14)]);
    stroke(board,"#0f0f19",4.2);
    stroke(board.map(([x,v])=>[x,v+3]),"#ffce8d3e",2);
    const knots=[rnd(1600),rnd(1600)];
    for(let l=0;l<11;l++){
      const line=board.map(([x,v]):Point=>{
        const m=knots.reduce((a,t)=>a+Math.exp(-((x-t)**2)/5000),0);
        return [x,v+7+l*5+.9*sin(x*.035+i)+j(.78)+sin(l*.43)*m*6];
      });
      stroke(line,l%3?"#0c101c28":"#ffd9be14",.82+rnd(1.55));
    }
  }
  for(let i=0;i<22;i++)haze(rnd(1600),rnd(1000),82+rnd(296),i%2?bark:"#bba4de",.049);
  const tip=pink?"#ffcbb7":"#ffbd6c";
  tracery(pink?5:7,pink?266:235,pink?"#db8297":"#dc7836",.46);
  fleck("#f7c39735",1400);
  const petals=pink?["#d08096","#eea5b3","#b8628d","#d0a5ba"]:["#b7451b","#d25024","#e27d19","#802623"];
  function flower(x:number,y:number,r:number){
    const tone=one(petals);
    at(x,y,rnd(tau),()=>{
      oval(1,3,r*1.14,r*.82,"#140d237c");
      if(pink){
        spin(5,()=>{
          const p=new Path2D("M0 0C-1-9 4-14 8-12Q10-12 9-9Q16-12 14-6Q12-2 0 0");
          c.fillStyle=grad(-1,0,10,-12,"#5e253d",tone,"#ffe0d4");c.fill(p);
          ribbon(new Path2D("M5-4L12-7M4-5L8-11"),"#ffdac777",.61);
        });
        oval(0,0,2.8,2.8,"#a75548");spin(7,()=>oval(3.5,0,.74,.74,"#ffdb8a"));
      }else{
        for(let k=-3;k<=3;k++){
          const len=23-Math.abs(k)*4;
          b.leaf(0,0,len,6.4,k*.59,tone,"#ffb742");
          stroke([[0,0],[cos(k*.59)*len*.85,sin(k*.59)*len*.85]],"#ffe3c350",.6);
        }
      }
    },r/14);
  }
  shore((side,edge)=>{
    const rail=around(110,(k):Point=>[edge(k*10)-24,k*10]);
    const inner=rail.map(([x,y]):Point=>[x+29,y]);
    b.shape([...rail,[-10,1100],[-20,0]],grad(0,0,120,0,"#0e1727",pink?"#1a3343":"#251722","#11131b"));
    for(let i=0;i<70;i++)haze(rnd(157),rnd(1000),rnd(24)+4,pink?"#64b9dc":"#f5661f",rnd(.16));
    stroke(rail,"#150f1b",39);stroke(rail,bark,24);stroke(rail,"#d7896c83",2);
    stroke(inner,"#0f0d1aaa",3);stroke(inner.map(([x,y])=>[x-2,y]),tip+"42",2);
    for(let i=0;i<6;i++) {
      const y=62+184*i, x=edge(y);
      at(x,y,.27*sin(i+side),()=>{
        const path=new Path2D("M-172 94Q-82 73-59 33Q-41 10 2 25T87-15Q127-71 180-68");
        bevel(path,grad(-80,12,155,-18,"#1f1324","#753d43","#321824"),10);
        bevel("M-50 25Q-16 5 16-33Q34-61 42-101M43 21Q101 7 155 29L186 8",grad(0,0,31,51,"#97504e","#411f27"),4);
        for(const [a,v] of [[34,-76],[67,0],[145,23],[117,-46],[165,-67],[-31,7]]){
          const light=pink?"#d775a2":"#d44818";
          haze(a,v,84,light,.27);
          for(let j0=0;j0<12;j0++){
            const u=a+j(39),w=v+j(29);
            flower(u,w,6+rnd(12));
          }
        }
        if(i%2===1){
          bevel("M-60-67L-60 79Q-60 97-44 112L-17 106L-17-71Z",brass(-45,0,59),4.5);
          for(let m=0;m<4;m++)b.gem(-38,-53+44*m,5.3,bark);
        }
      });
    }
    for(let i=0;i<45;i++){
      const y=rnd(1000);b.leaf(edge(y)+rnd(275),y,7+rnd(9),5,rnd(tau),tip+"75");
    }
  });
}

function hollow(b:Brush){
  const {c,at,grad,oval,stroke,shore,haze,j,rnd,one,cos,sin}=b;
  const {bevel,veining}=relief(b);
  c.fillStyle=grad(0,0,0,1000,"#121728","#24334a","#261e39","#152636");c.fillRect(0,0,1600,1000);
  veining("#0a14214a","#74c4bf29",42);
  // Roots split as they leave the heart. Cut steps into the rocks so light
  // can leak through at the base of each cap.
  b.centre(()=>b.spin(9,()=>{
    bevel("M87 0Q107-14 119-7C163 24 186-7 195-14Q213-36 278-7",grad(87,0,202,0,"#367380","#51cebf","#0e4156"),2.9);
    for(let j0=0;j0<5;j0++){
      let x=131,y=1,a=j(.6);
      const p:Point[]=[[x,y]];
      for(let i=0;i<23;i++){
        x+=10*cos(a);y+=10*sin(a);a+=j(.43);p.push([x,y]);
      }
      stroke(p,"#ab85de99",1.25);
      haze(x,y,9,"#78f5d5",.7);oval(x,y,1.2,1.4,"#c3ffe8");
    }
  }),.56);
  const stems=new Path2D("M-4 7Q-14-7 1-32Q13-11 11 4Q0 13-4 7");
  shore((side,edge)=>{
    // A cap's light follows the branching strands of the colony inland.
    // Leave gaps along the strands where they dive back under the soil.
    for(let root=0;root<11;root++){
      const y=root*102+j(35),x=edge(y)+9;
      for(let strand=0;strand<4;strand++){
        const path=around(24,(k):Point=>[x+9.2*k,y+side*1.7*k+28*sin(k*.28+root)+5.1*cos(k*.75+strand)+k*(strand-2)*1.47]);
        stroke(path,"#092233",3.3);
        stroke(path,strand%2?"#3f99ab99":"#9191f56e",.98);
        const [u,v]=path[8+Math.floor(rnd(14))];
        haze(u,v,16,"#45dbdb",.32);
        oval(u,v,1.8,1.6,"#aaeee5");
      }
    }
    for(let n=0;n<22;n++){
      const y=n*49+j(21),x=edge(y);
      haze(x,y,180,"#070f1d",.6);
      for(let k=0;k<7;k++)b.pebble(x+j(81),y+j(30),12+rnd(40),one(["#323955","#4e4870","#0f373d"]));
      for(let i=0;i<5;i++)at(x+j(68),y+j(39),j(2.4),()=>{
        for(let a=-1;a<=1;a++)b.leaf(0,0,17+rnd(64),16+rnd(18),a*.5,one(["#193d4a","#3a6c68","#114344"]),one(["#78cecb","#44ae93"]));
      });
    }
    for(let n=0;n<9;n++){
      const y=n*125+side*40,x=edge(y);
      at(x,y,j(.39),()=>{
        for(let j0=0;j0<8;j0++){
          const u=j(74),v=j(50),color=one(["#6e4fc3","#8842b3","#255a9f","#0b847e"]);
          at(u,v,j(.36),()=>{
            haze(0,1,87,"#3e93fb",.48);
            c.fillStyle=grad(-8,0,12,0,"#10163c","#4378a3","#98cfcd","#215579");c.fill(stems);
            oval(0,-22,30,16,"#4bffe2");
            for(let p=0;p<18;p++)stroke([[0,-19],[29*cos(p*.182),-22+13*sin(p*.182)]],"#547cb5",1.25);
            const top=around(43,(_,a)=>[cos(a)*(32+1.6*sin(5*a)),sin(a)*20-31+2.4*cos(3*a)]);
            b.shape(top,grad(-10,-54,5,-12,"#a7c9ff",color,"#242452","#47dbcc"));
            for(let i=0;i<15;i++)oval(j(22),-34+j(11),.48+rnd(1.57),.46+rnd(.85),"#ffe5ff76");
            haze(-8,-36,25,"#b860ff",.42);
          },.28+rnd(.83));
        }
      });
    }
    for(let i=0;i<140;i++){
      const y=rnd(1000),x=edge(y)+j(188);
      haze(x,y,9,"#45ffdd",rnd(.47));oval(x,y,.53+rnd(1.35),.94,"#b2fff0");
    }
  });
}

function honey(b:Brush){
  const {c,at,grad,stroke,oval,haze,rnd,j}=b;
  const {brass,bevel,enamel,fleck}=relief(b);
  c.fillStyle=grad(0,0,520,1000,"#241725","#392227","#42261f","#191a26");c.fillRect(0,0,1600,1000);
  const radius=42;
  // Faceted, inset wax with the most energetic glints at the far edges.
  for(let i=-1;i<=27;i++)for(let k=-1;k<=15;k++){
    const x=i*radius*1.5,y=(k+(i%2)*.5)*radius*1.732;
    const relief=Math.max(.035,Math.min(1,(Math.abs(x-800)+.13*y-468+j(71))/238));
    const full=relief>.47&&rnd()>.28;
    at(x,y,0,()=>{
      c.globalAlpha=relief;
      const cell=(r:number)=>around(6,(_,a)=>polar(0,0,r,a));
      b.shape(cell(41.5),brass(0,0,69));
      b.shape(cell(39),grad(-12,-41,10,47,"#2e1413","#7a321d","#431917","#fcba4f","#794123"));
      b.shape(cell(33.6),grad(-13,-34,18,41,"#1a1014","#572317","#231627"));
      if(!full)return;
      const honey=c.createRadialGradient(-6,6,2,0,0,39);
      honey.addColorStop(0,"#ffd04f");honey.addColorStop(.5,"#e47918");honey.addColorStop(.87,"#962e0f");honey.addColorStop(1,"#43141b");
      b.shape(cell(32.2),honey);stroke(cell(28).slice(3),"#fff7b064",3);
      for(let n=0;n<8;n++){const u=j(18),v=j(17);oval(u,v,rnd(2.1),1.4,"#fff4a77c");}
      haze(-6,13,62,"#ffc331",.35);
    });
  }
  b.centre(()=>{
    b.spin(6,()=>{
      bevel("M97-12Q191-143 231-21Q210 62 161 42T97-12",brass(149,-32,117),4);
      bevel("M99-14Q196-29 230-19M123 34Q178-42 199-63",brass(92,17,131),1.15);
      enamel(246,-13,11,5,"#ff930c");
    });
  },.36);
  b.shore((side,edge)=>{
    for(let i=0;i<5;i++){
      const y=117+226*i+j(29);
      at(edge(y)+j(36),y,side*.23,()=>{
        for(let p=-2;p<=2;p++){
          b.leaf(j(20),j(10),58+rnd(61),35+rnd(29),p*1.66,"#35483a","#b8b257");
        }
        b.spin(15,(i)=>{
          const p=new Path2D("M0 0Q32-26 61-9Q67 0 57 8Q35 17 0 0");
          c.fillStyle=grad(0,0,58,0,"#873012","#e79414",i%2?"#eac786":"#fff1ad");c.fill(p);
          stroke([[1,0],[36,-3],[56,1]],"#ffef9355",1.2);
        });
        b.gem(0,0,24,"#7b301e");
        for(let j0=0;j0<42;j0++)oval(j(18),j(18),1.5,1.2,"#eeb75f");
      },.79+rnd(.36));
    }
  });
  fleck("#ffdf7746",1580);
}

function chapel(b:Brush){
  const {c,shore,grad,at,spin,stroke,shape,oval,j,rnd,one,haze}=b;
  const {brass,bevel,veining,enamel,slab}=relief(b);
  const palette=["#aa436d","#477dab","#c68265","#835299","#207c8e","#c38242"];
  const stone=["#3e3347","#39364b","#38293e","#4a2c40"];
  c.fillStyle="#201831";c.fillRect(0,0,1600,1000);
  for(let x=-83;x<1780;x+=168)for(let y=-82;y<1160;y+=138){
    const slabPoints=around(8,(_,a)=>polar(x,y,105,a,.82));
    slab(slabPoints,grad(x,y-82,x+88,y+48,"#443346",one(stone),"#2b253b"),"#20182c","#8d709551",3);
    oval(x,y,37,31,"#37293923");
  }
  veining("#190f2419","#deb0a824",27);
  // Rose glass casts its colour across violet marble. Project each pane,
  // not a repeated diamond stencil across the whole playing surface.
  for(let n=0;n<9;n++){
    const x=57+rnd(1460),y=rnd(950);
    const ink=one(palette);
    haze(x,y,236,ink,.25);
    at(x,y,-.38,()=>spin(9,()=>{
      const points:Point[]=[[0,0],[107,-30],[165,0],[106,30]];
      shape(points,ink+"29");
      stroke(points,"#ffffea0a",6);
    }),1,.54);
  }
  const glass=(radius:number)=>{
    const copper=brass(0,0,radius);
    spin(10,(i)=>{
      const w=radius*.237;
      const p=new Path2D();
      p.moveTo(radius*.17,0);p.bezierCurveTo(radius*.4,-w*.52,radius*.72,-w*1.7,radius,0);
      p.bezierCurveTo(radius*.72,w*1.7,radius*.4,w*.52,radius*.17,0);
      c.fillStyle=grad(radius*.22,0,radius,-w,"#351536",palette[i%palette.length],"#fac398");c.fill(p);
      bevel(p,copper,radius*.024);
      stroke([[radius*.33,0],[radius*.55,-w*.58],[radius*.85,0],[radius*.62,w*.33],[radius*.33,0]],"#edb67eaa",1.3);
      b.gem(radius*.74,0,radius*.051,one(palette));
    });
    enamel(0,0,radius*.19,radius*.19,"#d14468");
  };
  b.centre(()=>{
    spin(12,(i)=>{
      at(147,0,0,()=>{c.globalAlpha=.64;glass(52);});
      const path="M87 0C132-16 160-83 224-15Q246 1 266 0";
      bevel(path,brass(160,-45,173),3.4);enamel(249,-16,9,4.8,palette[i%6]);
    });
  },.47);
  shore((side,edge)=>{
    for(let i=0;i<5;i++){
      const y=62+i*247;
      at(edge(y)-4,y,-.13,()=>{
        const arch=new Path2D("M-74 126V-2Q-74-58 0-134Q74-64 74-2V126Z");
        c.fillStyle=grad(-65,0,75,0,"#101328","#345272","#15102a");c.fill(arch);
        bevel(arch,grad(-64,0,71,0,"#1c1729","#756381","#393654","#342b3d"),22);
        bevel(arch,brass(0,-34,115),3.5);
        glass(61);enamel(0,-88,12,27,one(palette));
        haze(0,-5,125,i%2?"#e36072":"#4650a8",.57);
        for(let n=-1;n<=1;n++)at(39*n,90,0,()=>{
          const p=new Path2D("M0-33Q-21-20-16 22H15V-5Q14-24 0-33");
          c.fillStyle=grad(-8,-26,13,17,"#ebb285",one(palette),"#3a2344");c.fill(p);
          bevel(p,brass(0,-12,32),2.2);
        });
      });
    }
  });
}

function gate(b:Brush){
  const {c,grad,stroke,shape,shore,haze,rnd,j,at,sin,cos,spin}=b;
  const {brass,bevel,fleck,enamel,veining}=relief(b);
  c.fillStyle=grad(0,0,1600,115,"#642e1e","#8c4e30","#42231e","#8c5130","#653b23");
  c.fillRect(0,0,1600,1000);
  // Large windward slip faces and wind-raked ripples in their lee.
  for(let k=0;k<12;k++){
    const y=k*104-60;
    const ridge=around(99,(i):Point=>[17*i,y+62*sin(i*.092+k)+22*cos(i*.17-k*.28)]);
    shape([...ridge,[1680,y+131],[-18,y+131]],grad(0,y-60,0,y+156,"#f2b36135","#e99d4e22","#59291d15","#1a102044"));
    stroke(ridge,"#ffe8a214",3);
    for(let n=0;n<11;n++) {
      const curve=ridge.map(([x,v],i):Point=>[x,v+6*n+3*sin(i*.62)+n*sin(.21*i-k*.24)]);
      stroke(curve,n%3?"#ffd68a16":"#21152327",.55+rnd(1.6));
    }
  }
  veining("#260e142f","#fbb46222",11);
  fleck("#eab25066",3300);
  b.centre(()=>{
    spin(4,()=>{
      bevel("M120 -112L247 0L116 111L167 6Z",brass(162,0,118),5);
      shape([[130,-97],[238,0],[177,0]],"#4a604e");
      shape([[130,97],[238,0],[177,0]],"#133937");
      bevel("M168 0H243",brass(212,0,67),4);
      enamel(190,0,19,7,"#39cdac");
      for(let i=0;i<7;i++) {
        const a=.073*(i-3),r=i===3?276:254;
        const u=r*cos(a),v=r*sin(a);
        stroke([[u,v],[u+15*cos(a),v+13*sin(a)]],"#fec276",i===3?3:1.6);
      }
    });
  },.47);
  shore((side,edge)=>{
    // Broken paving emerges from the lee of each gate. A thin crest of
    // windblown sand collects against the exposed turquoise inlays.
    for(let n=0;n<3;n++){
      const y=169+304*n+side*43+j(59);
      at(edge(y)+31+j(20),y,j(.67),()=>{
        c.globalAlpha=.71;
        haze(52,12,144,"#271125",.59);
        const blocks=3+Math.floor(rnd(3));
        for(let k=0;k<blocks;k++){
          const u=13+k*32,v=j(9),d=14+rnd(36);
          const rock:Point[]=[[u,v-d],[u+18,v-d-6],[u+30,v-d+5],[u+30,v+d-9],[u+16,v+d],[u,v+d-4]];
          shape(rock.map(([a,h])=>[a+6,h+8]),"#260f1aa8");
          shape(rock,grad(u,v-d,u+16,v+d,"#d28a51","#77402e","#5d3124"),"#4b2420",2);
          stroke(rock.slice(0,3),"#ffdc97c2",1.5);
          if(k<3){
            stroke([[u,v-4],[u+12,v-4],[u+26,v+4]],"#251c24",6.4);
            stroke([[u,v-6],[u+12,v-6],[u+26,v+2]],"#4ba19a",2.6);
          }
          for(let i=0;i<11;i++)b.pebble(u+j(13),v+d+j(12),2+rnd(6),"#a66736");
        }
        const lip=around(43,i=>[i*4.1,22+12*sin(i*.21)+j(1.6)]);
        shape([...lip,[181,79],[-3,91]],grad(0,19,0,75,"#dda262c5","#b16b3200"));
        stroke(lip,"#ffd38484",1.16);
      },.62+rnd(.41));
    }
    for(let n=0;n<5;n++){
      const y=n*257+48;
      at(edge(y)-8,y,-.1,()=>{
        const metal=brass(-24,0,98);
        shape([[-82,-112],[-42,-139],[63,-132],[95,-65],[83,84],[72,138],[-69,137]],grad(-95,17,91,-8,"#251724","#735234","#5b3728","#36252c"));
        shape([[49,-110],[95,-65],[84,84],[72,138],[43,111]],grad(42,27,94,45,"#a8693f","#43242a"));
        for(const x of [-58,-46,48])bevel(`M${x}-118L${x} 110`,metal,x===-46?1.6:5);
        for(let i=0;i<7;i++)at(0,-108+i*33,0,()=>{
          const sign=i%2?1:-1;
          bevel("M-31 0Q-7-24 32 0Q13 14 -31 0",metal,1.7);
          enamel(0,0,10+3*sign,6.3,"#53b7ab");
          stroke([[-21,6],[-19,12],[-10,14]],"#f2cc6c87",1.9);
        });
        for(const y0 of [-117,108])bevel(`M-65 ${y0}L69 ${y0+6}`,metal,13);
        haze(27,-41,148,"#10baae",.19);
        for(let i=0;i<58;i++){
          const x=j(75), h=130+j(20);
          b.pebble(x,h,rnd(11)+2,"#8e5d39");
        }
      });
    }
  });
}

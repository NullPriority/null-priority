import {type Brush,type Point, tau} from "./atelier";
import {starlight} from "./sky";

// The central plunge pool is excavated from blue marble. The terrace and
// aqueduct are painted back-to-front, with deep undercuts below each arch.
export function lido(b:Brush){
  const {c,stroke,shape,grad,oval,at,haze,ring,rnd,j,sin,cos,shore,centre,spin,gem}=b;
  const finish=()=>grad(0,-40,0,36,"#4d3028","#ffdc89","#ac783e","#4b3026","#f3d294");
  const marble=(a:number,b:number)=>grad(a,0,b,0,"#13242c","#47666a","#cfb893","#fbf1cf","#8d998a","#283943");
  const basin=c.createRadialGradient(785,521,71,808,535,762);
  basin.addColorStop(0,"#072f40");basin.addColorStop(.49,"#09536a");
  basin.addColorStop(.78,"#168a91");basin.addColorStop(1,"#1e4b63");
  c.fillStyle=basin;c.fillRect(0,0,1600,1000);
  for(let i=0;i<51;i++)haze(rnd(1600),rnd(1000),112+rnd(143),i%2?"#016aa9":"#64eece",.094);
  // Submerged mosaic petals align with the maker's inlay.
  centre(()=>{
    c.translate(0,-6);
    for(const r of [104,109,161,170,193,276,285])ring(0,0,r,r===170?"#fdd88b":"#96efdc",r===161?4:1.7);
    spin(24,i=>{
      shape([[110,0],[136,-11],[160,0],[136,11]],i%2?"#64bbbd":"#0f656f","#e6d39b");
      stroke([[127,0],[134,-5],[144,0],[134,5]],"#e4c673",1.7,true);
      const petal=new Path2D("M179 0 Q210 -41 276 0 Q210 41 179 0Z");
      c.fillStyle="#105c73";c.fill(petal);c.strokeStyle="#7ec4cd";c.lineWidth=1.8;c.stroke(petal);
      shape([[183,0],[208,10],[273,0],[221,4]],"#4baeb9");
      if(i%3===1)gem(211,0,5,"#9bf5d8");
    });
  },.31);
  // Banded caustic refractions with varying sharpness.
  for(let i=0;i<700;i++){
    const x=rnd(1600),y=rnd(1000),r=19+rnd(74);
    const line=Array.from({length:14},(_,k):Point=>[x+k*r/14,y+9*sin(k*.44+i)+2*sin(k*.84)]);
    stroke(line,"#c1ffff12",.6+rnd(2));
    if(i%5===0)stroke(line.map(([u,v])=>[u+5,v+4]),"#5ccede24",1.3);
  }
  for(let i=0;i<26;i++){
    const x=rnd(1780),y=rnd(390)-175;
    shape([[x,y],[x+66,y],[x-270,y+781],[x-445,y+661]],grad(x,y,x-292,y+634,"#eeffe322","#cfffff00"));
  }
  shore((side,edge)=>{
    const colors=["#073541","#0c485a","#123b4e"];
    for(let i=0;i<57;i++){
      const y=i*18;
      const x=edge(y)+j(65);
      b.pebble(x,y,13+rnd(66),b.one(colors));
      for(let k=0;k<6;k++)b.leaf(x+j(42),y+j(51),10+rnd(58),5+rnd(12),j(1.44),b.one(["#21716a","#105458","#459776"]));
    }
    const path=(d:number):Point[]=>Array.from({length:139},(_,i)=>{
      const y=i*8-36;
      return [edge(y)+14+31*sin(.016*y+side*.44)+d,y];
    });
    c.save();
    // A broken shadow between the water and the suspended causeway.
    c.shadowColor="#001827d6";c.shadowBlur=14*Number(c.canvas.width)/1600;c.shadowOffsetY=12;
    stroke(path(10),"#092533",127);c.restore();
    const course=path(0);
    for(const [width,tone] of [[117,"#463222"],[111,"#a9783e"],[106,"#ffe5a8"],[101,"#414c4a"],[90,"#bfc6a7"],[87,"#e8dcba"],[74,"#6c7768"],[68,"#573722"],[64,"#d5aa59"],[60,"#00424a"],[51,"#026e7c"],[38,"#169d9b"],[17,"#69e0ce"]] as const)stroke(course,tone,width);
    for(const d of [-21,-12,10,18])stroke(path(d),"#cffff366",1.4);
    for(let i=0;i<course.length;i+=4){
      const [x,y]=course[i], [nx,ny]=course[Math.min(i+2,course.length-1)];
      at(x,y,-Math.atan2(nx-x,ny-y),()=>{
        for(const side of [-1,1])at(side*45,0,0,()=>{
           stroke([[-12,0],[12,0]],"#442e1a",2.1);
           stroke([[-12,-1.7],[12,-1.7]],"#fff4c7",1);
           if(i%8===0)shape([[0,5],[5,15],[0,26],[-5,15]],"#835332","#f1d58d",1.1);
        });
      });
    }
    for(let i=0;i<3;i++) {
      const y=135+i*328+46*side;
      const x=edge(y)+12+31*sin(.016*y+side*.44);
      at(x,y,0,()=>{
        haze(12,19,159,"#071928",.72);
        // Gilded troughs flanked by a pair of carved stone basins.
        for(const k of [-1,1]){
          const cx=50*k;
          oval(cx,5,33,47,"#1d3433");
          oval(cx,0,32,44,marble(cx-33,cx+33),"#805227",2.8);
          oval(cx,-3,25,35,"#24424a","#ffdf9a",2.8);
          oval(cx,-4,21,31,"#105563","#7cd8d6",1.3);
          for(let n=-2;n<=2;n++)b.leaf(cx,-2,24,7,n*.83-1.53,"#52b6a1");
          gem(cx,-4,8,"#69f9ff");
        }
        const arch=new Path2D("M-67 12 C-58 -72 -23 -67 0 -88 C23 -67 58 -72 67 12");
        for(const [weight,tone] of [[26,"#031f31"],[22,"#5b412c"],[18,"#ddb969"],[15,"#67472f"],[12,"#ece4c9"],[5,"#7c8e82"],[2,"#ffe4b0"]] as const){
          c.lineWidth=weight;c.strokeStyle=tone;c.stroke(arch);
        }
        shape([[0,-104],[19,-74],[0,-49],[-19,-74]],finish(),"#fff1b1",2);
        gem(0,-74,11,"#40ffe4");
        for(let j=0;j<18;j++) {
          const x=-23+rnd(46),f=12+rnd(45);
          stroke([[x,-33+j],[x*.86,-8],[x+j*.14,f],[x+j*.4,f+16]],"#b0fff955",1+rnd(2));
          oval(x,f+21,rnd(4),rnd(2),"#d5ffeb86");
        }
        haze(2,24,69,"#6bfaff",.48);
      });
    }
  });
}
export function transit(b:Brush){
  const {c,rnd,j,oval,stroke,at,grad,haze,ring,sin,cos}=b;
  c.fillStyle=grad(0,0,1600,750,"#13152b","#11142d","#080f22","#141735");
  c.fillRect(0,0,1600,1000);
  for(let i=0;i<230;i++){
    const x=rnd(1700)-30,y=745-.39*x+68*sin(.007*x)+j(156);
    haze(x,y,60+rnd(213),i%3?"#7938ae":"#1a93b3",.016+rnd(.054));
  }
  for(let i=0;i<2450;i++){
    const r=.3+rnd()**5*1.12;
    oval(rnd(1600),rnd(1000),r,r,i%4?"#c1d0ef80":"#f6f9ffce");
  }
  starlight(b);
  const planet=(x:number,y:number,r:number,bright:string,deep:string)=>at(x,y,-.3,()=>{
    const light=c.createRadialGradient(-r*.52,-r*.66,2,-r*.35,-r*.52,r*1.41);
    light.addColorStop(0,"#fff3c7");light.addColorStop(.27,bright);light.addColorStop(.76,deep);light.addColorStop(1,"#080e1c");
    oval(0,0,r,r,light);
    c.save();c.clip();
    // Cloud banks accelerate along the bands and curl into the polar shadows.
    for(let m=-51;m<=51;m++){
      const path=Array.from({length:75},(_,i):Point=>[r*(i/36-1),r*(m/49+.117*sin(i*.041)+.012*cos(i*.31+m*.25)+.015*sin(i*.15+m*.21))]);
      stroke(path,m%2?"#03071b26":"#fae2cc19",1+rnd(r*.075));
    }
    const dusk=c.createRadialGradient(-.49*r,-.6*r,.12*r,-.27*r,-.52*r,1.53*r);
    dusk.addColorStop(0,"#ffefbb33");dusk.addColorStop(.54,"#140e2d18");dusk.addColorStop(.83,"#01061888");dusk.addColorStop(1,"#080d21ee");
    c.fillStyle=dusk;c.fillRect(-r,-r,2*r,2*r);
    c.restore();ring(0,0,r,bright,1.4,2.5,5.64);ring(0,0,r+2,bright+"69",1.1,2.8,5.25);
  });
  for(let i=0;i<9;i++){
    const r=130+51*i;
    at(800,556,-.28,()=>ring(0,0,r,"#b8b5fb22",i%2?.95:1.7),1,.66);
  }
  const belt=(front:boolean)=>at(1286,245,-.39,()=>{
    for(let i=0;i<26;i++)ring(0,0,195+2.75*i,i%2?"#efcaad8c":"#e6c4ff43",1.2+rnd(3.1),front?0:Math.PI,front?Math.PI:tau);
  },1,.235);
  haze(1253,215,336,"#9652ed",.46);
  belt(false);planet(1286,245,142,"#da8f87","#552e71");belt(true);
  planet(243,634,94,"#55c9ed","#135381");
  planet(1121,764,41,"#b584de","#603786");
  planet(1358,454,16,"#d7c398","#593352");
  haze(746,456,156,"#5fc6ef",.26);
  // A broken ribbon of local ice and sunlit fragments sets a near plane.
  for(let i=0;i<106;i++){
    const x=rnd(1600),y=1006-.33*x+cos(x*.004)*72+j(37);
    const r=.72+rnd()**5*6;
    at(x,y,j(2.6),()=>{
      oval(0,0,r,r*.62,grad(-r,-r,r,r,"#e2dad1","#936989","#282239","#101322"));
      stroke([[-r*.87,0],[-r*.35,-r*.51],[r*.43,-r*.33]],"#f6e0cd80",r*.16);
    });
  }
}

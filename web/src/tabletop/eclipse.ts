// A miniature nocturne. Engraved in card units at 3× for the deck studio,
// uploaded once per earned state and shared by every back for this seat.
export function eclipseArt(rank: number) {
  const canvas = document.createElement("canvas");
  canvas.width = 768;
  canvas.height = 1080;
  const c = canvas.getContext("2d", {willReadFrequently:true})!;
  c.scale(3, 3);
  const tau = Math.PI * 2;
  const random = (i: number) => {
    const n = Math.sin(205.19 * i + 3.71) * 18392.73;
    return n - Math.floor(n);
  };
  const sky = c.createLinearGradient(0, 0, 0, 360);
  const brass = c.createLinearGradient(36, 0, 211, 357);
  const warm = rank >= 3;
  const ink = "#06131f";
  const light = warm ? "#ffdf94" : "#86fcee";
  [ink, "#112841", warm ? "#9f494f" : "#235769", warm ? "#f6995b" : "#55bdba", "#102c3a", "#071324", ink]
    .forEach((v,i) => sky.addColorStop(i / 6, v));
  ["#a06a3b","#fff2af","#d69050","#fff6ae","#ba7743","#804225","#ffe599","#ffedb8"]
    .forEach((v,i) => brass.addColorStop(i / 7,v));
  type Paint = string | CanvasGradient;
  function path(d: string, color: Paint, line = 0) {
    const a = new Path2D(d);
    if (line) { c.strokeStyle=color; c.lineWidth=line; c.stroke(a); }
    else { c.fillStyle=color; c.fill(a); }
  }
  function disk(x:number, y:number, r:number, color:Paint, line=0) {
    c.beginPath(); c.arc(x,y,r,0,tau);
    if (line) { c.strokeStyle=color; c.lineWidth=line; c.stroke(); }
    else { c.fillStyle=color; c.fill(); }
  }
  function glow(x:number, y:number, radius:number, color:string) {
    const halo = c.createRadialGradient(x,y,0,x,y,radius);
    halo.addColorStop(0,color+"ef"); halo.addColorStop(.24,color+"70"); halo.addColorStop(1,color+"00");
    disk(x,y,radius,halo);
  }
  function star(x:number,y:number,size:number,fill:Paint) {
    c.save(); c.translate(x,y); c.scale(size,size);
    path("M0 -1 Q.04 -.07 .7 0 Q.04 .07 0 1 Q-.04 .07 -.7 0 Q-.04 -.07 0 -1",fill);
    c.restore();
  }
  c.fillStyle=ink; c.fillRect(0,0,256,360);
  c.save();
  c.beginPath(); c.roundRect(11,11,234,338,12); c.clip();
  c.fillStyle=sky; c.fillRect(10,10,236,340);
  const sunY=131;
  glow(128,sunY,102,warm?"#ffae4b":"#30bcd3");
  // Broken bands of atmospheric light fade into the high sky.
  if (rank >= 2) {
    for (let j=0; j<218; j++) {
      const x=18+j, y=66+22*Math.sin(x*.032)+9*Math.cos(x*.064);
      const dy=20+30*random(j);
      const ray=c.createLinearGradient(x,y-dy,x,y+15);
      ray.addColorStop(0,"#56eeff00"); ray.addColorStop(.78,warm?"#fcbe5d3d":"#54ffc844"); ray.addColorStop(1,"#91ffed00");
      path("M"+(x-12)+" "+(y-dy)+"L"+x+" "+(y+15),ray,1);
    }
  }
  for (let i=0; i<243; i++) {
    const x=12+232*random(i+33),y=12+166*random(i*31+1);
    disk(x,y,.21+random(i)*.54, i%4 ? "#d6eeff9c":"#fceda8e6");
    if(i%27===1) star(x,y,1.8+3*random(i),light);
  }
  // Three brass orbital ellipses pass behind the edge of the eclipse.
  c.save(); c.translate(128,sunY);
  for (let j=0; j<3; j++) {
    c.beginPath(); c.ellipse(0,0,101-j*8,32+j*12,-.32-.71*j,0,tau);
    c.strokeStyle="#ffdc9569"; c.lineWidth=.57; c.stroke();
  }
  const rings=rank>=2?[53,56,79,82]:[53,79];
  for (const r of rings) disk(0,0,r,brass,.56);
  for (let i=0;i<120;i++) {
    c.save(); c.rotate(tau*i/120);
    const major=i%5===0;
    path("M0 -80V-"+(major?88:82),brass,major?.93:.49);
    if (rank>0 && i%15===0) {
      path("M0 -100L3 -89L0 -83L-3 -89Z",brass);
      disk(0,-90,1.4,ink);
    }
    if (rank>=2) {
      const len=(warm?30:17)*random(i);
      path("M-.7 -42L0 -"+(46+len)+"L.7 -42Z",i%2?"#fff8dd96":"#ffe8be59");
    }
    c.restore();
  }
  glow(0,0,65,light);
  disk(0,0,42,"#fff7cf");
  const night=c.createRadialGradient(3,-12,2,0,0,42);
  night.addColorStop(0,"#05111f"); night.addColorStop(.78,"#091529"); night.addColorStop(1,warm?"#542427":"#183348");
  const shift=[15,10,5,0][rank]??0;
  c.save(); c.beginPath(); c.arc(0,0,42,0,tau); c.clip();
  disk(shift,-shift*.65,40,night);
  c.restore();
  disk(0,0,43,light,.88);
  if (warm) { glow(-30,29,24,"#ffbc38"); star(-30,29,17,"#fffdea"); }
  star(5,-5,rank>1?18:11,brass);
  star(-9,-18,4,light); star(18,7,5,light);
  c.restore();
  // Interlocking etched mountains and their reflected peaks.
  for (let band=0;band<4;band++) {
    const points = Array.from({length:31},(_,i)=>{
      const x=i*9, flank=Math.abs(x-128)/128;
      const y=199+band*6-flank*(36+24*random(i*31+band*19)) + 5*Math.sin(i+band*6);
      return [x,y];
    });
    const ridge="M"+points.map(pair=>pair.join(" ")).join("L");
    path(ridge+"L270 221L0 221Z",["#3a5c70","#2b435c","#122e40","#0b2230"][band]);
    path(ridge,band<2?"#e2dba599":"#9bdecd70",.55);
    for (const [i,[x,y]] of points.entries()) {
      if(i===0 || y>=points[i-1][1]) continue;
      path("M"+x+" "+y+"l-6 17 -6 3Z","#dfffea20");
    }
  }
  for(let i=0;i<259;i++){
    const x=14+random(i+71)*230,y=221+random(i+73)*86;
    const lit=Math.abs(x-128)<(13+random(i)*38);
    path("M"+x+" "+y+"h"+(2+random(i*11)*13),lit?light+"70":"#8ecac04b",.27+random(i)*.53);
  }
  path("M35 276L91 261L102 248L114 246L117 222L122 190H134L139 222L143 247L156 250L165 261L228 280L188 283L133 269L102 274Z",ink);
  path("M114 246L122 190L134 190L126 197L122 233Z",brass);
  path("M114 190L114 187L120 185L120 173L115 172L125 164L128 151L131 164L141 172L136 173L136 185L142 187V190Z",ink);
  path("M116 187H140 M117 172H139 M124 166L128 157L128 164",brass,.9);
  path("M122 174H134V184H122Z",light);
  glow(128,179,19,light);
  star(128,179,12,"#ffffee");
  for(let i=0;i<3;i++) path("M129 "+(199+i*13)+"v4",light,1.6);
  for (const side of [1,-1]) {
    c.save(); if(side<0) {c.translate(256,0); c.scale(-1,1);}
    if(rank>0) {
      path("M122 178L8 154V192L122 181Z",warm?"#fff2a540":"#b7fff740");
      path("M122 178L8 154",light+"91",.41);
    }
    path("M10 199L27 235L54 243L59 253L85 264L118 282L129 283V351H10Z",ink);
    path("M12 232Q49 278 128 283M12 248Q54 287 128 288",brass,.68);
    for(let i=0;i<7;i++){
      const y=239+i*7,x=18+i*12;
      path("M"+x+" "+y+"q-3 16 11 19q-10 -8 -11 -19",brass);
    }
    path("M20 60V25H53L27 32Z M19 294L30 326L64 339H19Z",brass,.75);
    path("M16 83Q21 32 75 16 M16 277Q20 329 73 344",brass,1.25);
    c.restore();
  }
  for(let i=0;i<4;i++){
    const x=98+20*i;
    if(rank>=i) glow(x,307,12,light);
    disk(x,307,5.2,brass,.78);
    star(x,307,7,rank>=i?"#ffffe3":"#916849");
  }
  c.fillStyle=brass; c.font="bold 10px Georgia"; c.textAlign="center";
  c.fillText("N U L L   P R I O R I T Y",128,333);
  c.restore();
  for (const inset of [5,10,15]) {
    c.beginPath(); c.roundRect(inset,inset,256-inset*2,360-inset*2,11);
    c.lineWidth=inset===10?2:.65; c.strokeStyle=brass; c.stroke();
  }
  return canvas;
}

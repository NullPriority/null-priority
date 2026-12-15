// A public, already revealed spell can outlive its image request. Render
// the same title on the held spell and the moving mesh only on failure.
export function publicSpellTitle(name: string) {
  const surface = document.createElement("canvas");
  surface.width = 384;
  surface.height = 536;
  const ctx = surface.getContext("2d", {willReadFrequently:true})!;
  const wash = ctx.createRadialGradient(192, 167, 0, 192, 200, 362);
  wash.addColorStop(0, "#1c474c");
  wash.addColorStop(1, "#050d17");
  ctx.fillStyle = wash;
  ctx.fillRect(0,0,384,536);
  ctx.strokeStyle = "#e7c68a";
  ctx.lineWidth = 3;
  ctx.beginPath();ctx.roundRect(12,12,360,512,16);ctx.stroke();
  ctx.strokeStyle = "#73cfcf80";
  ctx.lineWidth = 1.4;
  ctx.strokeRect(21,21,342,494);
  for (let i = 0; i < 8; i++) {
    ctx.beginPath();
    ctx.ellipse(192,149,79,31,i*Math.PI/8,0,2*Math.PI);
    ctx.stroke();
  }
  ctx.fillStyle="#071e25";ctx.strokeStyle="#e7c68a";ctx.lineWidth=4;
  ctx.beginPath();ctx.arc(192,149,36,0,2*Math.PI);ctx.fill();ctx.stroke();
  ctx.beginPath();ctx.moveTo(161,187);ctx.lineTo(223,111);ctx.stroke();
  ctx.textAlign="center";
  ctx.textBaseline="middle";
  ctx.fillStyle="#fff1cf";
  let size=43, lines:string[]=[];
  for (; size>=25; size-=2) {
    ctx.font="bold "+size+"px Georgia,serif";
    lines=[];
    for (const part of name.split(/\s+/)) {
      const current=lines.at(-1);
      if (current && ctx.measureText(current+" "+part).width<=316) lines[lines.length-1]+=" "+part;
      else lines.push(part);
    }
    if (lines.length*size*1.17<=175) break;
  }
  const spacing=Math.min(1.17*size,175/Math.max(1,lines.length));
  lines.forEach((line,i)=>ctx.fillText(line,192,333+(i-(lines.length-1)*.5)*spacing,316));
  ctx.fillStyle="#c0dbe1";ctx.font="500 22px system-ui";
  ctx.fillText("Art unavailable",192,472);
  return surface;
}

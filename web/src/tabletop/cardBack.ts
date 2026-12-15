let surface: HTMLCanvasElement | undefined;
let image: string | undefined;

export function meridianCardBack(): HTMLCanvasElement {
  if (surface) return surface;
  const canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 720;
  const ctx = canvas.getContext("2d", {willReadFrequently:true});
  if (!ctx) return canvas;
  ctx.scale(2, 2);

  const field = ctx.createLinearGradient(0, 0, 256, 360);
  field.addColorStop(0, "#254451");
  field.addColorStop(.52, "#0b1928");
  field.addColorStop(1, "#173548");
  ctx.fillStyle = field;
  ctx.beginPath();
  ctx.roundRect(0, 0, 256, 360, 14);
  ctx.fill();

  ctx.save();
  ctx.beginPath();
  ctx.roundRect(16, 16, 224, 328, 9);
  ctx.clip();
  ctx.strokeStyle = "#c9a8702a";
  for (let x = -360; x < 256; x += 16) {
    ctx.beginPath();
    ctx.moveTo(x, 360);
    ctx.lineTo(x + 360, 0);
    ctx.stroke();
  }
  const halo = ctx.createRadialGradient(128, 180, 15, 128, 180, 120);
  halo.addColorStop(0, "#28536a");
  halo.addColorStop(.55, "#183044");
  halo.addColorStop(1, "#101e3000");
  ctx.fillStyle = halo;
  ctx.fillRect(16, 20, 224, 320);
  ctx.restore();

  for (const [inset, color, weight] of [[6, "#d7bb84", 2.5], [13, "#806b4d", 1], [20, "#c6ab7168", 1]] as const) {
    ctx.beginPath();
    ctx.roundRect(inset, inset, 256 - 2 * inset, 360 - 2 * inset, 10);
    ctx.lineWidth = weight;
    ctx.strokeStyle = color;
    ctx.stroke();
  }

  ctx.translate(128, 180);
  ctx.strokeStyle = "#e7c687ab";
  ctx.lineWidth = 1.35;
  for (const radius of [77, 90]) {
    ctx.beginPath();
    ctx.arc(0, 0, radius, 0, 2 * Math.PI);
    ctx.stroke();
  }
  for (let position = 0; position < 24; position++) {
    ctx.save();
    ctx.rotate(position * Math.PI / 12);
    const major = position % 6 === 0;
    ctx.strokeStyle = major ? "#eacf98" : "#c6ab7182";
    ctx.lineWidth = major ? 2 : 1;
    ctx.beginPath();
    ctx.moveTo(0, 94);
    ctx.lineTo(0, major ? 108 : 99);
    ctx.stroke();
    ctx.restore();
  }

  ctx.save();
  ctx.translate(-62, -62);
  ctx.scale(1.24, 1.24);
  const foil = ctx.createLinearGradient(14, 5, 84, 90);
  foil.addColorStop(0, "#fff0bc");
  foil.addColorStop(.63, "#e6c184");
  foil.addColorStop(1, "#ae8955");
  ctx.fillStyle = foil;
  // The project's Null Priority mark, scaled into the engraved ring.
  ctx.fill(new Path2D("M62 12A40 40 0 0 0 18 74L25 64A29 29 0 0 1 55 21Z M38 88A40 40 0 0 0 82 26L75 36A29 29 0 0 1 45 79Z M74 5H88L26 95H12Z"));
  ctx.restore();

  ctx.textAlign = "center";
  ctx.font = "bold 18px Georgia";
  ctx.fillStyle = "#e7c88e";
  ctx.fillText("NULL PRIORITY", 0, 139);
  ctx.font = "600 11px system-ui";
  ctx.fillText("M E R I D I A N", 0, -124);
  return surface = canvas;
}

export function meridianCardBackImage() {
  return image ??= meridianCardBack().toDataURL();
}

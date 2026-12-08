const subtitleFont = '"Times New Roman", Georgia, serif';

export async function drawSubtitleInk(
  ctx: CanvasRenderingContext2D, text: string, anchor: number, center: number, maxWidth: number, height: number,
  alignInk = false, maxInkHeight = Infinity,
) {
  await document.fonts.load("bold 24px " + subtitleFont);
  const initialSize = Math.round(height * .025);
  ctx.fontKerning = "normal";
  ctx.textBaseline = "alphabetic";
  ctx.font = "bold " + initialSize + "px " + subtitleFont;
  const initial = ctx.measureText(text);
  const initialInkHeight = initial.actualBoundingBoxAscent + initial.actualBoundingBoxDescent + initialSize * .11;
  const size = Math.min(initialSize, Math.floor(initialSize * maxWidth / Math.max(1, initial.width)),
    Math.floor(initialSize * maxInkHeight / Math.max(1, initialInkHeight)));
  if (size < Math.round(height * (alignInk ? .012 : .014))) throw new Error("Increase the available space for this subtitle.");
  ctx.font = "bold " + size + "px " + subtitleFont;
  const metrics = ctx.measureText(text);
  const left = alignInk ? anchor + metrics.actualBoundingBoxLeft : anchor;
  const baseline = center + (metrics.actualBoundingBoxAscent - metrics.actualBoundingBoxDescent) / 2;
  ctx.shadowColor = "transparent";
  ctx.lineJoin = "round";
  ctx.lineWidth = Math.max(1, size * .11);
  ctx.strokeStyle = "#142035";
  ctx.strokeText(text, left, baseline);
  ctx.fillStyle = "#fff2cb";
  ctx.fillText(text, left, baseline);
  return { left: left - metrics.actualBoundingBoxLeft, right: left + metrics.actualBoundingBoxRight };
}

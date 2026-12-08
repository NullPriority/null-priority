export type PicturePlacement = { left: number; top: number; width: number; feather: number };
export const defaultPicturePlacement: PicturePlacement = { left: 5, top: 11, width: 90, feather: 4 };

export function drawOriginalPicture(
  ctx: CanvasRenderingContext2D, image: HTMLImageElement, placement: PicturePlacement, panelTop: number,
) {
  const { width: canvasWidth, height: canvasHeight } = ctx.canvas;
  const { left, top, width, feather } = placement;
  if (!(left >= 0 && top >= 0 && width >= 25 && left + width <= 100 && feather >= 1 && feather <= 12)) {
    throw new Error("Fit the protected source picture inside the print trim.");
  }
  const aspect = image.naturalHeight / image.naturalWidth;
  if (aspect < .4 || aspect > 1.35) throw new Error("Use the cropped picture area, without the original card frame or lettering.");
  const artWidth = Math.round(canvasWidth * width / 100);
  const artHeight = Math.round(artWidth * aspect);
  const x = Math.round(canvasWidth * left / 100);
  const y = Math.round(canvasHeight * top / 100);
  const visibleHeight = Math.min(artHeight, Math.floor(panelTop * canvasHeight) - y);
  if (visibleHeight < artHeight * .8) throw new Error("Move the source picture above the rules panel or reduce its width.");

  const patch = document.createElement("canvas");
  patch.width = artWidth;
  patch.height = visibleHeight;
  const picture = patch.getContext("2d");
  if (!picture) throw new Error("This browser could not preserve the original picture.");
  picture.imageSmoothingQuality = "high";
  picture.drawImage(image, 0, 0, artWidth, artHeight);
  // Protect the center at full opacity and blend the source only where it meets the extension.
  picture.globalCompositeOperation = "destination-in";
  const margin = feather / 100;
  for (const [endX, endY] of [[artWidth, 0], [0, visibleHeight]]) {
    const edge = picture.createLinearGradient(0, 0, endX, endY);
    edge.addColorStop(0, "transparent");
    edge.addColorStop(margin, "black");
    edge.addColorStop(1 - margin, "black");
    edge.addColorStop(1, "transparent");
    picture.fillStyle = edge;
    picture.fillRect(0, 0, artWidth, visibleHeight);
  }
  ctx.drawImage(patch, x, y);
}

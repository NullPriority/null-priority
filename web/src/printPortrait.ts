export const cardWidthMm = 63;
export const cardHeightMm = 88;
const printPixelsPerMillimetre = 24;
const printWidth = cardWidthMm * printPixelsPerMillimetre;
const printHeight = cardHeightMm * printPixelsPerMillimetre;

function matchesPrintTrim(width: number, height: number): boolean {
  return Math.abs(width * cardHeightMm - height * cardWidthMm) <= cardHeightMm / 2;
}

export function portraitCanvasSize(width: number, height: number) {
  const pixelsPerMillimetre = Math.ceil(Math.max(width / cardWidthMm, height / cardHeightMm) - 1e-9);
  return { width: cardWidthMm * pixelsPerMillimetre, height: cardHeightMm * pixelsPerMillimetre, pixelsPerMillimetre };
}
export function portraitPlacement(width: number, height: number, canvasWidth: number, canvasHeight: number) {
  const scale = Math.min(canvasWidth / width, canvasHeight / height);
  const fittedWidth = width * scale;
  const fittedHeight = height * scale;
  return {
    left: (canvasWidth - fittedWidth) / 2, top: (canvasHeight - fittedHeight) / 2,
    width: fittedWidth, height: fittedHeight,
  };
}

const physicalChunkCode = 0x70485973; // pHYs

async function atPrintDensity(png: Blob, pixelsPerMillimetre: number): Promise<Blob> {
  const pixelsPerMetre = 1000 * pixelsPerMillimetre;
  const original = new Uint8Array(await png.arrayBuffer());
  const header = new DataView(original.buffer);
  const density = new Uint8Array(21);
  const data = new DataView(density.buffer);
  data.setUint32(0, 9);
  data.setUint32(4, physicalChunkCode);
  data.setUint32(8, pixelsPerMetre);
  data.setUint32(12, pixelsPerMetre);
  density[16] = 1;

  let crc = 0xffffffff;
  for (const byte of density.subarray(4, 17)) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit++) {
      crc = (crc >>> 1) ^ ((crc & 1) ? 0xedb88320 : 0);
    }
  }
  data.setUint32(17, crc ^ 0xffffffff);

  // The browser encoded the PNG. Put pHYs after IHDR and replace any old density.
  const afterHeader = 8 + 12 + header.getUint32(8);
  const chunks = [original.subarray(0, afterHeader), density];
  for (let offset = afterHeader; offset < original.length;) {
    const end = offset + header.getUint32(offset) + 12;
    if (header.getUint32(offset + 4) !== physicalChunkCode) {
      chunks.push(original.subarray(offset, end));
    }
    offset = end;
  }
  return new Blob(chunks, { type: "image/png" });
}

function encodePrintPng(canvas: HTMLCanvasElement, pixelsPerMillimetre: number): Promise<Blob> {
  return new Promise<Blob>((resolve, reject) => {
    canvas.toBlob(result => result ? resolve(result) : reject(new Error("The print PNG could not be encoded.")), "image/png");
  }).then(png => atPrintDensity(png, pixelsPerMillimetre));
}

export async function printPngDataUrl(canvas: HTMLCanvasElement, pixelsPerMillimetre: number): Promise<string> {
  const png = await encodePrintPng(canvas, pixelsPerMillimetre);
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => typeof reader.result === "string"
      ? resolve(reader.result) : reject(new Error("This browser could not read the print PNG."));
    reader.onerror = () => reject(new Error("This browser could not read the print PNG."));
    reader.readAsDataURL(png);
  });
}

export async function fitPortraitToTrim(src: string): Promise<string> {
  const image = new Image();
  image.src = src;
  await image.decode();
  if (image.naturalWidth * cardHeightMm === image.naturalHeight * cardWidthMm) return src;

  const size = portraitCanvasSize(image.naturalWidth, image.naturalHeight);
  const canvas = document.createElement("canvas");
  canvas.width = size.width;
  canvas.height = size.height;
  if (canvas.width > 4096 || canvas.height > 4096 || canvas.width * canvas.height > 8_000_000) {
    throw new Error("The fitted PNG exceeds the card artwork size limit.");
  }
  const context = canvas.getContext("2d", { alpha: false });
  if (!context) throw new Error("This browser could not fit the PNG to card trim.");
  context.fillStyle = "#111827";
  context.fillRect(0, 0, canvas.width, canvas.height);
  const view = portraitPlacement(image.naturalWidth, image.naturalHeight, canvas.width, canvas.height);
  context.drawImage(image, view.left, view.top, view.width, view.height);
  const png = await printPngDataUrl(canvas, size.pixelsPerMillimetre);
  if ((png.length - "data:image/png;base64,".length) * .75 > 5 * 1024 * 1024 + 2) {
    throw new Error("The fitted PNG exceeds 5 MiB.");
  }
  return png;
}

export async function downloadPrintPortrait(src: string, title: string, fit = false) {
  const image = new Image();
  image.src = src;
  await image.decode();
  const legacyTrim = image.naturalWidth * 7 === image.naturalHeight * 5;
  if (!legacyTrim && !matchesPrintTrim(image.naturalWidth, image.naturalHeight) && !fit) {
    throw new Error("Fit the image to card trim before exporting the print PNG.");
  }
  const canvas = document.createElement("canvas");
  canvas.width = printWidth;
  canvas.height = printHeight;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("This browser could not render a print PNG.");
  context.imageSmoothingQuality = "high";
  const view = portraitPlacement(image.naturalWidth, image.naturalHeight, printWidth, printHeight);
  context.fillStyle = "#111827";
  context.fillRect(0, 0, printWidth, printHeight);
  context.drawImage(image, view.left, view.top, view.width, view.height);
  const png = await encodePrintPng(canvas, printPixelsPerMillimetre);
  const link = document.createElement("a");
  const name = title.replace(/[^\p{L}\p{N}-]+/gu, "-").replace(/^-+|-+$/g, "").slice(0, 80);
  const url = URL.createObjectURL(png);
  link.href = url;
  link.download = (name || "quorune-card") + "-609.6ppi.png";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

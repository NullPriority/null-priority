const pixelsPerMillimetre = 24;
const printWidth = 63 * pixelsPerMillimetre;
const printHeight = 88 * pixelsPerMillimetre;
const pixelsPerMetre = 1000 * pixelsPerMillimetre;
const physicalChunkCode = 0x70485973; // pHYs

async function atPrintDensity(png: Blob): Promise<Blob> {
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

export async function fitPortraitToTrim(src: string): Promise<string> {
  const image = new Image();
  image.src = src;
  await image.decode();
  if (image.naturalWidth * 7 === image.naturalHeight * 5) return src;

  const units = Math.ceil(Math.max(image.naturalWidth / 5, image.naturalHeight / 7));
  const canvas = document.createElement("canvas");
  canvas.width = units * 5;
  canvas.height = units * 7;
  if (canvas.width > 4096 || canvas.height > 4096 || canvas.width * canvas.height > 8_000_000) {
    throw new Error("The fitted PNG exceeds the card artwork size limit.");
  }
  const context = canvas.getContext("2d", { alpha: false });
  if (!context) throw new Error("This browser could not fit the PNG to card trim.");
  context.fillStyle = "#111827";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(image, Math.floor((canvas.width - image.naturalWidth) / 2),
    Math.floor((canvas.height - image.naturalHeight) / 2));
  const png = canvas.toDataURL("image/png");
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
  const exactTrim = image.naturalWidth * 88 === image.naturalHeight * 63;
  if (!legacyTrim && !exactTrim && !fit) {
    throw new Error("Fit the image to card trim before exporting the print PNG.");
  }
  const canvas = document.createElement("canvas");
  canvas.width = printWidth;
  canvas.height = printHeight;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("This browser could not render a print PNG.");
  context.imageSmoothingQuality = "high";
  if (legacyTrim || exactTrim) {
    // A legacy preview has a little extra height. Crop it symmetrically.
    const height = image.naturalWidth * printHeight / printWidth;
    context.drawImage(image, 0, (image.naturalHeight - height) / 2, image.naturalWidth, height,
      0, 0, printWidth, printHeight);
  } else {
    const scale = Math.min(printWidth / image.naturalWidth, printHeight / image.naturalHeight);
    const width = image.naturalWidth * scale;
    const height = image.naturalHeight * scale;
    context.fillStyle = "#111827";
    context.fillRect(0, 0, printWidth, printHeight);
    context.drawImage(image, (printWidth - width) / 2, (printHeight - height) / 2, width, height);
  }
  const png = await new Promise<Blob>((resolve, reject) => {
    canvas.toBlob(result => result ? resolve(result) : reject(new Error("The print PNG could not be encoded.")), "image/png");
  });
  const link = document.createElement("a");
  const name = title.replace(/[^\p{L}\p{N}-]+/gu, "-").replace(/^-+|-+$/g, "").slice(0, 80);
  const url = URL.createObjectURL(await atPrintDensity(png));
  link.href = url;
  link.download = (name || "quorune-card") + "-609.6ppi.png";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

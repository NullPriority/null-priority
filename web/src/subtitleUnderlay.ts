import { drawSubtitleInk } from "./subtitleInk";

const minRow = 8;
const maxRow = 25;
const minWidth = 15;
const maxWidth = 45;

export function validSubtitleArea(row: number, width: number) {
  return Number.isInteger(row) && row >= minRow && row <= maxRow
    && Number.isInteger(width) && width >= minWidth && width <= maxWidth;
}

async function decodeImage(src: string) {
  const image = new Image();
  image.src = src;
  await image.decode();
  return image;
}

type SubtitleLayout = { text: string; row: number; width: number; drop: number };

export type SubtitleProof = { image: string; overlay: string };

export async function restoreSubtitleUnderlay(draftSrc: string, sourceFile: File,
  { text, row, width, drop }: SubtitleLayout,
): Promise<SubtitleProof> {
  if (!validSubtitleArea(row, width) || !Number.isFinite(drop) || drop < 0 || drop > 1) {
    throw new Error("Enter a supported subtitle area and offset.");
  }
  if (sourceFile.size > 5 * 1024 * 1024) throw new Error("Choose a source image up to 5 MiB.");
  const sourceUrl = URL.createObjectURL(sourceFile);
  try {
    const [draft, source] = await Promise.all([decodeImage(draftSrc), decodeImage(sourceUrl)]);
    const canvas = document.createElement("canvas");
    canvas.width = draft.naturalWidth;
    canvas.height = draft.naturalHeight;
    if (canvas.width * canvas.height > 8_000_000) throw new Error("The draft image exceeds the artwork size limit.");
    const result = canvas.getContext("2d", { willReadFrequently: true });
    const sourceCanvas = document.createElement("canvas");
    const left = Math.round(canvas.width * .05);
    const bandWidth = Math.round(canvas.width * width / 100);
    const center = canvas.height * row / 100;
    const top = Math.round(center - canvas.height * .0205);
    const height = Math.round(canvas.height * .042);
    if (bandWidth < 12 || height < 12) throw new Error("The draft image is too small for a source restoration.");
    sourceCanvas.width = bandWidth;
    sourceCanvas.height = height;
    const registered = sourceCanvas.getContext("2d", { willReadFrequently: true });
    if (!result || !registered) throw new Error("This browser could not prepare the subtitle restoration.");

    const scaledWidth = source.naturalWidth * canvas.height / source.naturalHeight;
    const sourceLeft = (canvas.width - scaledWidth) / 2;
    if (left < sourceLeft || left + bandWidth > sourceLeft + scaledWidth) {
      throw new Error("The matching source art must cover the selected subtitle area.");
    }
    result.drawImage(draft, 0, 0);
    registered.imageSmoothingQuality = "high";
    registered.drawImage(source, sourceLeft - left, -top, scaledWidth, canvas.height);

    const card = result.getImageData(left, top, bandWidth, height);
    const backing = registered.getImageData(0, 0, bandWidth, height);
    const feather = Math.max(3, Math.round(canvas.width * .006));
    for (let y = 0; y < height; y++) {
      for (let x = 0; x < bandWidth; x++) {
        const offset = (y * bandWidth + x) * 4;
        const edge = Math.min(1, x / feather, y / feather, (bandWidth - 1 - x) / feather, (height - 1 - y) / feather);
        for (let channel = 0; channel < 3; channel++) {
          card.data[offset + channel] = card.data[offset + channel] * (1 - edge)
            + backing.data[offset + channel] * edge;
        }
      }
    }
    result.putImageData(card, left, top);

    const layer = document.createElement("canvas");
    layer.width = canvas.width;
    layer.height = canvas.height;
    const ink = layer.getContext("2d");
    if (!ink) throw new Error("This browser could not typeset the subtitle.");
    const textLeft = Math.round(canvas.width * .07);
    const textWidth = left + bandWidth - feather - textLeft;
    await drawSubtitleInk(ink, text, textLeft, center + canvas.height * drop / 100, textWidth, canvas.height);

    // Assemble the final draft from the same transparent PNG available for export.
    const overlay = layer.toDataURL("image/png");
    result.drawImage(await decodeImage(overlay), 0, 0);
    return { image: canvas.toDataURL("image/png"), overlay };
  } finally {
    URL.revokeObjectURL(sourceUrl);
  }
}

export function readPng(file: File): Promise<string> {
  if (file.size > 5 * 1024 * 1024) return Promise.reject(new Error("Choose a PNG image up to 5 MiB."));
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") resolve(reader.result.slice(reader.result.indexOf(",") + 1));
      else reject(new Error("Couldn’t read the selected file."));
    };
    reader.onerror = () => reject(new Error("Couldn’t read the selected file."));
    reader.readAsDataURL(file);
  });
}
export async function readIllustration(file: File) {
  const bytes = await readPng(file);
  if (file.type !== "image/jpeg" && !/\.jpe?g$/i.test(file.name)) return bytes;
  const image = new Image();
  image.src = "data:image/jpeg;base64," + bytes;
  await image.decode();
  if (image.naturalWidth > 4096 || image.naturalHeight > 4096 || image.naturalWidth * image.naturalHeight > 8_000_000) {
    throw new Error("Choose a source image under 4,096 pixels per side and 8 million pixels total.");
  }
  const canvas = document.createElement("canvas");
  canvas.width = image.naturalWidth;
  canvas.height = image.naturalHeight;
  const ctx = canvas.getContext("2d", { alpha: false });
  if (!ctx) throw new Error("This browser could not decode the source JPEG.");
  ctx.drawImage(image, 0, 0);
  const png = canvas.toDataURL("image/png").split(",")[1];
  if (png.length > Math.ceil(5 * 1024 * 1024 / 3) * 4) throw new Error("The converted artwork exceeds 5 MiB.");
  return png;
}

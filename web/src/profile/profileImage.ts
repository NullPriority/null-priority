import { useEffect, useState } from "react";
import { requestProfileImage } from "../api/client.ts";
import { mediaPath, type Media } from "./appearance";

const limit = 2 * 1024 * 1024;
const unsupported = "Choose a still JPEG, PNG or WebP image.";
const invalid = "Couldn’t read this image. Try a different file.";

// Check container and size before decoding a local preview. The server
// independently decodes and normalizes all uploads.
function dimensions(content: ArrayBuffer, type: string) {
  const bytes = new Uint8Array(content);
  const data = new DataView(content);
  const tag = (offset: number) => String.fromCharCode(...bytes.subarray(offset, offset + 4));
  if (bytes.length < 26) throw new Error(invalid);
  if (type === "image/png" && data.getUint32(0) === 0x89504e47 && data.getUint32(4) === 0x0d0a1a0a && tag(12) === "IHDR") {
    for (let i = 8; i + 12 <= bytes.length; i += 12 + data.getUint32(i)) {
      if (tag(i + 4) === "acTL") throw new Error(unsupported);
    }
    return [data.getUint32(16), data.getUint32(20)];
  }
  if (type === "image/jpeg" && data.getUint16(0) === 0xffd8) {
    let pos = 2;
    while (pos + 9 < bytes.length && bytes[pos] === 0xff) {
      if (bytes[pos + 1] === 0xff) { pos++; continue; }
      const marker = bytes[pos + 1];
      if (marker === 0xda || marker === 0xd9) break;
      if (marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker)) {
        return [data.getUint16(pos + 7), data.getUint16(pos + 5)];
      }
      pos += 2 + data.getUint16(pos + 2);
    }
  }
  if (type === "image/webp" && tag(0) === "RIFF" && tag(8) === "WEBP") {
    if (tag(12) === "VP8L") {
      const bits = data.getUint32(21, true);
      return [(bits & 0x3fff) + 1, ((bits >>> 14) & 0x3fff) + 1];
    }
    if (bytes.length >= 30 && tag(12) === "VP8 ") {
      return [data.getUint16(26, true) & 0x3fff, data.getUint16(28, true) & 0x3fff];
    }
    if (bytes.length >= 30 && tag(12) === "VP8X" && !(bytes[20] & 2)) {
      const size = (i: number) => 1 + bytes[i] + bytes[i + 1] * 256 + bytes[i + 2] * 65536;
      return [size(24), size(27)];
    }
  }
  throw new Error(unsupported);
}

export async function checkImage(file: File) {
  if (file.size > limit) throw new Error("Choose a file of 2 MiB or less.");
  const [width, height] = dimensions(await file.arrayBuffer(), file.type);
  if (!width || !height) throw new Error(invalid);
  if (width * height > 12_000_000) throw new Error("Choose an image of 12 megapixels or less.");
  const bitmap = await createImageBitmap(file).catch(() => null);
  if (!bitmap) throw new Error(invalid);
  const pixels = bitmap.width * bitmap.height;
  bitmap.close();
  if (pixels > 12_000_000) throw new Error(invalid);
}

export type ProfileImage = File | string | null | undefined;

export function useProfileImage(input: ProfileImage, field: Media) {
  const [state, setState] = useState<{ input: ProfileImage; url: string | null }>();
  useEffect(() => {
    setState(undefined);
    if (!input) return;
    const controller = new AbortController();
    let url: string | undefined;
    async function load() {
      const path = mediaPath(input, field);
      const image = input instanceof File ? input : path && await requestProfileImage(path, controller.signal);
      if (!image || !image.size) throw new Error(invalid);
      if (path) dimensions(await image.slice(0, 30).arrayBuffer(), "image/webp");
      if (controller.signal.aborted) return;
      url = URL.createObjectURL(image);
      setState({ input, url });
    }
    void load().catch(() => { if (!controller.signal.aborted) setState({ input, url: null }); });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [input, field]);
  if (!input || !state || state.input !== input) return undefined;
  return state.url;
}

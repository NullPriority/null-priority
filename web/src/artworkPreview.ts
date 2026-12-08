import { ApiError, request } from "./api";

export type ArtworkPixels = { webp?: string; png?: string | null };
export type ArtworkPreviewWidth = 488 | 976;

export function artworkPreviewPath(path: string): string {
  return path + (path.includes("?") ? "&" : "?") + "preview=true";
}

export function artworkPreviewSource(pixels: ArtworkPixels): string | undefined {
  if (pixels.webp) return "data:image/webp;base64," + pixels.webp;
  if (pixels.png) return "data:image/png;base64," + pixels.png;
}

export async function readArtworkPreview<T extends ArtworkPixels>(path: string, signal?: AbortSignal,
    width: ArtworkPreviewWidth = 976): Promise<T> {
  const url = artworkPreviewPath(path) + (width === 976 ? "" : "&preview_width=" + width);
  try {
    return await request<T>(url, { signal });
  } catch (error) {
    const retry = error instanceof TypeError || (error instanceof ApiError && [429, 502, 503, 504].includes(error.status));
    if (!retry || signal?.aborted) throw error;
    await new Promise(resolve => window.setTimeout(resolve, 1000));
    return request<T>(url, { signal });
  }
}

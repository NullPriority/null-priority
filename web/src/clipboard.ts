/**
 * Copies `text` using the async Clipboard API. Resolves `true` on success and
 * `false` when the clipboard API is unavailable or the write is rejected.
 */
export async function copyTextToClipboard(text: string): Promise<boolean> {
  if (typeof navigator === "undefined" || !navigator.clipboard?.writeText) {
    return false;
  }
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

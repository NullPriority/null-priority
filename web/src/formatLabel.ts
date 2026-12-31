import type { JsonValue } from "./generated/protocol";

export function readableLabel(
  value: JsonValue | undefined,
  options?: {
    fallback?: string;
    titleCase?: boolean;
    separators?: RegExp;
  },
): string {
  const fallback = options?.fallback ?? "";
  if (value === undefined || value === null || value === "") return fallback;
  const separators = options?.separators ?? /_+/g;
  const text = String(value).replace(separators, " ").trim();
  if (!text) return fallback;
  return options?.titleCase
    ? text.replace(/\b\w/g, (letter) => letter.toUpperCase())
    : text.replace(/^./, (letter) => letter.toUpperCase());
}

export const mediumDateTimeFormat = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
});

export function formatDurationSeconds(seconds: number): string {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

export function bytesToHex(bytes: ArrayBuffer | Uint8Array): string {
  const view = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  return Array.from(view, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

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

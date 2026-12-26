import type { JsonValue } from "./generated/protocol";

export function isJsonRecord(value: unknown): value is Record<string, JsonValue> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

export function asJsonRecord(value: JsonValue | undefined): Record<string, JsonValue> {
  return isJsonRecord(value) ? value : {};
}

export function asJsonList(value: JsonValue | undefined): JsonValue[] {
  return Array.isArray(value) ? value : [];
}

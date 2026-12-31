import type { Page } from "@playwright/test";

export type RoutableTarget = Pick<Page, "route">;

export async function abortCardImages(target: RoutableTarget) {
  await target.route("**/api/v1/cards/*/image?*", (route) => route.abort());
}

export async function abortDeckPrintings(target: RoutableTarget) {
  await target.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
}

export async function abortDeckEditorMedia(target: RoutableTarget) {
  await abortDeckPrintings(target);
  await abortCardImages(target);
}

import type { Page } from "@playwright/test";

/** The artwork editor is only shown for a model-enabled account. */
export async function allowArtwork(page: Page) {
  await page.route("**/api/v1/me/personal-models", route => route.fulfill({ json: {
    eligible: false, local_artwork: true, devices: [], ticket: null, task: null,
  } }));
}

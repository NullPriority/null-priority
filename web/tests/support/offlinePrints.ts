import type { Page } from "@playwright/test";

const printCardIds = {
  "Goreclaw": "befb211f",
  "Mountain": "a3fb7228",
  "Faithless Looting": "3d6fa57a",
  "Sol Ring": "6ad8011d",
  "Yargle and Multani": "980e1721",
  "Swamp": "56719f6a",
};
// Synthetic 488 × 680 WebP for print layout checks with the compact CI database.
const offlinePrint = Buffer.from(
  "UklGRkIAAABXRUJQVlA4TDYAAAAv58GpAA9wl6ej5HwmbP6jBYoiSY04/HvCGQJ4Jx3R/wmId/LszeY//uM//uO/fzz+53/+d24=", "base64",
);

export async function serveOfflinePrints(page: Page, ...cards: (keyof typeof printCardIds)[]) {
  for (const card of cards) {
    await page.route(`**/api/v1/cards/${printCardIds[card]}/image?**`, route =>
      route.fulfill({ contentType: "image/webp", body: offlinePrint }));
  }
}

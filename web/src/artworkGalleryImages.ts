const previews = import.meta.glob<string>("./assets/artwork-recipe-previews/*.webp", {
  eager: true, query: "?url", import: "default",
});

export function artworkGalleryImage(id: string): string | undefined {
  return previews["./assets/artwork-recipe-previews/" + id + ".webp"];
}

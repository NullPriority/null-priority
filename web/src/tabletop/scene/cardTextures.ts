import { ShaderChunk, type Material } from "three";

export const mainBoardTextureBudget = 256 * 1024 * 1024;

// Hardware can resolve fine impact detail at 2x where the four-megapixel
// budget allows. Larger boards stay at least native. On CPU WebGL the
// DOM stays native while the scene may scale down to preserve input latency.
export function boardPixelRatio(width: number, height: number, software: boolean) {
  const pixels = Math.max(1, width * height);
  return Math.max(software ? .625 : 1, Math.min(software ? 1.5 : 2, Math.sqrt((software ? 640_000 : 4_000_000) / pixels)));
}

export function rgbaTextureBytes(width: number, height: number) {
  let bytes = 0;
  while (width > 0 && height > 0) {
    bytes += width * height * 4;
    if (width === 1 && height === 1) break;
    width = Math.max(1, Math.floor(width / 2));
    height = Math.max(1, Math.floor(height / 2));
  }
  return bytes;
}

// Preserve a sharper mip level for printed details minified by the board camera.
const printedFaceFragment = ShaderChunk.map_fragment.replace("texture2D( map, vMapUv )", "texture2D( map, vMapUv, -0.8 )");

export const samplePrintedFace: Material["onBeforeCompile"] = shader => {
  shader.fragmentShader = shader.fragmentShader.replace("#include <map_fragment>", printedFaceFragment);
};

// Match previews remain full resolution in the authorized image cache and
// inspector. This controls only the copies used by the physical scene.
export const printWidth = 976;
const sizes = [976, 864, 768, 680, 608, 544, 488, 432, 384, 340, 304, 272, 244, 216, 192, 168, 144, 128];
const cost = new Map(sizes.map(width => [width, rgbaTextureBytes(width, Math.ceil(width * 88 / 63))]));

// Use a quantized set of widths so a small resize doesn't rebuild the whole
// scene. Each distinct print is charged once, at its largest displayed size.
export function planPrintWidths(footprints: ReadonlyMap<string, number>, spare: number, budget: number) {
  const full = cost.get(printWidth)!;
  // Leave space for at least two travelling cards. A large wipe mostly
  // reuses faces from the field, plus a few transient images.
  const available = Math.max(0, budget - Math.min(full * 2, budget * .12));
  const widths = new Map<string, number>();
  let used = 0;
  if (footprints.size * full <= available) {
    for (const key of footprints.keys()) widths.set(key, printWidth);
    used = footprints.size * full;
  } else {
    let largest = 1;
    for (const edge of footprints.values()) largest = Math.max(largest,edge);
    const weights = Array.from(footprints, ([key,edge])=>[key, Math.max(.52,edge/largest)] as const);
    let lower = 0, upper = printWidth * 2;
    for (let pass = 0; pass < 12; pass++) {
      const quality = (lower + upper) / 2;
      let bytes = 0;
      for (const [,weight] of weights) {
        const width = sizes.find(w => w <= weight * quality) ?? sizes[sizes.length-1];
        bytes += cost.get(width)!;
      }
      if (bytes <= available) lower = quality;
      else upper = quality;
    }
    for (const [key,weight] of weights) {
      const width = sizes.find(w => w <= weight * lower) ?? sizes[sizes.length-1];
      widths.set(key,width);
      used += cost.get(width)!;
    }
  }
  const extraWidth = sizes.find(w => (cost.get(w)! * spare) <= budget - used) ?? 0;
  return { widths, extraWidth };
}

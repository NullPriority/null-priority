import { ShaderChunk, type Material } from "three";

export const mainBoardTextureBudget = 256 * 1024 * 1024;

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

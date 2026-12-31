import {
  CanvasTexture,
  Color,
  Float32BufferAttribute,
  MeshStandardMaterial,
  PlaneGeometry,
  RepeatWrapping,
  SRGBColorSpace,
} from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";

export const noPicking = () => undefined;
export const skipMeasurement = () => undefined;

export function createSurface(kind: "cloth" | "shadow") {
  const canvas = document.createElement("canvas");
  canvas.width = 128;
  canvas.height = 128;
  const brush = canvas.getContext("2d")!;
  if (kind === "cloth") {
    brush.fillStyle = "#2d5056";
    brush.fillRect(0, 0, 128, 128);
    for (let y = 0; y < 128; y += 2) {
      brush.fillStyle = y % 4 ? "#7e9da810" : "#08111815";
      brush.fillRect(0, y, 128, 1);
    }
    for (let x = 0; x < 128; x += 3) {
      brush.fillStyle = x % 2 ? "#bcd9e006" : "#0a131509";
      brush.fillRect(x, 0, 1, 128);
    }
  } else {
    const shadow = brush.createRadialGradient(64, 64, 24, 64, 64, 64);
    shadow.addColorStop(0, "#030911b7");
    shadow.addColorStop(0.67, "#03091197");
    shadow.addColorStop(1, "#03091100");
    brush.fillStyle = shadow;
    brush.fillRect(0, 0, 128, 128);
  }
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  if (kind === "cloth") {
    texture.wrapS = RepeatWrapping;
    texture.wrapT = RepeatWrapping;
  }
  return texture;
}

export function createCardSlab(palette: readonly string[]) {
  const slab = new RoundedBoxGeometry(1, 1, 1, 1, .045);
  const vertices = slab.attributes.position.count;
  const rgb = new Float32Array(vertices * 3);
  const metalness = new Float32Array(vertices);
  const color = new Color();
  // The rounded box has one non-indexed vertex range per face. Bake
  // the former material groups into attributes for a single draw.
  for (const { start, count, materialIndex = 0 } of slab.groups) {
    color.set(palette[materialIndex]);
    for (let vertex = start; vertex < start + count; vertex++) {
      color.toArray(rgb, vertex * 3);
      metalness[vertex] = materialIndex === 2 ? .05 : .24;
    }
  }
  slab.setAttribute("color", new Float32BufferAttribute(rgb, 3));
  slab.setAttribute("slabMetalness", new Float32BufferAttribute(metalness, 1));
  slab.clearGroups();
  return slab;
}

export function createCardSlabMaterial() {
  const material = new MeshStandardMaterial({ roughness: .7, vertexColors: true });
  material.onBeforeCompile = shader => {
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nattribute float slabMetalness;\nvarying float vSlabMetalness;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvSlabMetalness = slabMetalness;");
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", "#include <common>\nvarying float vSlabMetalness;")
      .replace("#include <metalnessmap_fragment>", "float metalnessFactor = vSlabMetalness;");
  };
  return material;
}

export function commandHalf(side: 0 | 1) {
  const geometry = new PlaneGeometry(1, 1);
  const uv = geometry.getAttribute("uv");
  for (let index = 0; index < uv.count; index++) uv.setX(index, (uv.getX(index) + side) / 2);
  return geometry;
}

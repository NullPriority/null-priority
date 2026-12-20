import {
  AmbientLight, BoxGeometry, CylinderGeometry, DirectionalLight, IcosahedronGeometry,
  Mesh, MeshLambertMaterial, OrthographicCamera, Scene, TetrahedronGeometry,
} from "three";
import type { Outcome } from "./outcomes";
import { SVGRenderer } from "three/examples/jsm/renderers/SVGRenderer.js";

// A private Three scene, rendered as paths. No GPU context, controls, picking,
// battlefield state or randomness. Only the accompanying DOM reports values.
export function toss(host: HTMLElement, entries: readonly Outcome[], done: () => void) {
  const count = entries.length;
  const sides = entries[0].kind === "die" ? entries[0].sides : undefined;
  const scene = new Scene();
  const width = count === 1 ? 2 : Math.min(12, Math.max(4, count));
  const camera = new OrthographicCamera(-width / 2, width / 2, 1, -1, .1, 30);
  camera.position.z = 8;
  const key = new DirectionalLight(0xffecc2, 1.28);
  key.position.set(-4, 7, 5);
  scene.add(key, new AmbientLight(0xe0f6ff, .38));
  const renderer = new SVGRenderer();
  renderer.setSize(width * 30, 60);
  renderer.setPrecision(2);
  const svg = renderer.domElement;
  host.replaceChildren(svg);
  const coin = sides === undefined;
  const geometry = coin ? new CylinderGeometry(.42, .42, .095, 32)
    : sides === 6 ? new BoxGeometry(.63, .63, .63)
    : sides === 4 ? new TetrahedronGeometry(.49) : new IcosahedronGeometry(.49);
  const material = new MeshLambertMaterial({ color: coin ? 0xe4aa47 : 0x62d4c7, flatShading: true });
  const waves = count > 48 ? 1 : Math.ceil(count / 12);
  const meshes = Array.from({ length: Math.min(count, 12) }, () => new Mesh(geometry, material));
  scene.add(...meshes);
  // Keep the imprint attached to the landing piece in the orthographic pass.
  // A total never substitutes for the face, including totals in range.
  const imprints = meshes.map(() => {
    const text = document.createElementNS("http://www.w3.org/2000/svg", "text");
    text.setAttribute("text-anchor", "middle");
    text.setAttribute("dominant-baseline", "central");
    text.setAttribute("font-size", count === 1 ? "16" : "10");
    text.setAttribute("font-weight", "900");
    text.setAttribute("fill", coin ? "#553108" : "#092b32");
    return text;
  });
  const start = performance.now();
  const duration = waves > 1 ? 1200 : 720;
  let frame = 0;
  function draw(now: number) {
    const progress = Math.max(0, (now - start) / duration);
    if (progress >= 1) {
      done();
      return;
    }
    const wave = Math.floor(progress * waves);
    const size = Math.min(count - wave * 12, meshes.length);
    const t = progress * waves - wave;
    meshes.forEach((mesh, i) => {
      mesh.visible = i < size;
      const spin = (1 - t) ** 2 * Math.PI * 2;
      const rise = Math.abs(Math.sin(t * Math.PI * 2)) * (1 - t) * (.77 + .08 * (i % 3));
      const single = count === 1;
      mesh.scale.setScalar(single ? 1.4 + t * .23 : 1);
      mesh.position.set(i - (size - 1) / 2 - (single ? .23 * (1 - t) : 0), rise - (single ? .14 * (1 - t) : .4), 0);
      mesh.rotation.set((coin ? 1.29 : .34) + spin, coin ? .15 : .46 + spin, .14 * (i % 3 - 1));
    });
    renderer.render(scene, camera);
    if (count === 1) host.style.opacity = String(Math.min(1, (1 - progress) * 6));
    if (t >= .55) meshes.forEach((mesh, i) => {
      if (!mesh.visible) return;
      const result = entries[wave * 12 + i];
      const label = result.kind === "die" ? result.natural :
        result.kind === "coin" ? result.face?.[0].toUpperCase() ?? "✦" : undefined;
      if (label === undefined) return;
      const text = imprints[i];
      text.textContent = String(label);
      text.setAttribute("opacity", String(Math.min(1, (t - .55) * 6)));
      text.setAttribute("transform", `translate(${mesh.position.x * 30} ${-mesh.position.y * 30}) rotate(${(1 - t) * -30})`);
      svg.append(text);
    });
    frame = requestAnimationFrame(draw);
  }
  draw(start);
  return () => {
    cancelAnimationFrame(frame);
    svg.remove();
    geometry.dispose();
    material.dispose();
  };
}

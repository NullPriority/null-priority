import { useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import { useFrame } from "@react-three/fiber";
import type { ShaderMaterial } from "three";
import { prefersReducedMotion } from "../../reducedMotion";

const vertex = `
  varying vec2 at;
  void main() {
    at = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
  }`;

// Three currents of ink with a narrow, moving silver edge. Coordinates
// follow the printed face, including a tapped or airborne permanent.
// Keep the title, rules and bottom corners outside the vortex.
const fragment = `
  uniform float clock;
  uniform float offset;
  uniform float release;
  varying vec2 at;

  void main() {
    vec2 p = (at - vec2(.5, .662)) * vec2(2.24, 3.58);
    float rad = length(p) * (1. + .48 * release);
    if (rad > 1.03) discard;
    float t = clock * .48 + offset + .38 * release;
    float a = atan(p.y, p.x + .00001);
    float tide = sin(2. * a + rad * 5. - t);
    float r = rad * (1. + .044 * tide + .036 * sin(3. * a + t));
    float sweep = a + 3.25 * log(.12 + r) + t;
    float phase = 3. * sweep + .48 * sin(a - t * 1.3 - 3. * r) + .24 * tide;
    float shade = .5 + .5 * sin(phase + .36);
    float curl = .5 + .5 * cos(phase);
    float wisps = .5 + .5 * cos(phase * 2. + .7 * tide + r * 3. - t);
    float aa = max(.008, fwidth(rad));
    float eye = 1. - smoothstep(.025, .155 + aa, r);
    float veil = (1. - smoothstep(.56, 1., r)) * smoothstep(.01, .19 + aa, r);
    float fray = .54 + .28 * cos(2. * sweep + r * 4.) + .18 * tide;
    float edge = pow(curl, 15.) * (.56 + .44 * wisps);
    float light = veil * (.12 + .88 * fray) * (edge * .47 + .10 * pow(wisps, 6.) * curl);
    float ink = eye * .48 + veil * (.12 + .47 * pow(shade, 1.45) + .10 * wisps);
    vec3 dark = vec3(.004, .006, .016);
    vec3 pearl = mix(vec3(.32,.34,.49), vec3(.74,.87,1.), .5 + .5 * tide);
    float alpha = light + ink * (1. - light);
    gl_FragColor = vec4(mix(dark, pearl, light / max(.001,alpha)), alpha * (1. - release));
    #include <colorspace_fragment>
  }`;

type Props = {
  active: boolean;
  animate: boolean;
  clock: RefObject<{seconds: number}>;
  size: [number, number];
  rotation: [number, number, number];
  id: string;
};

// A change of controller or granted haste can clear the effect while a
// creature remains on the table. The public state takes effect at once.
// Only the outgoing ink persists, never a pointer target or a stale card.
export function SummoningVortex(props: Props) {
  const [retained, retain] = useState(props.active);
  useLayoutEffect(() => {
    if (props.active || !props.animate) retain(props.active);
  }, [props.active, props.animate]);
  if (!props.active && (!props.animate || !retained)) return null;
  return <Ink {...props} onRest={() => retain(false)}/>;
}

function Ink({clock, size, rotation, id, active, onRest}: Props & {onRest: () => void}) {
  const material = useRef<ShaderMaterial>(null);
  const uniforms = useMemo(() => ({
    clock: {value: 0},
    release: {value: 0},
    offset: {value: Array.from(id).reduce((n, c) => (n * 31 + c.charCodeAt(0)) % 223, 0) * .113},
  }), [id]);
  const start = useRef<number | null>(null);
  useFrame(({gl, invalidate, clock: frames}) => {
    if (!material.current) return;
    const shader = material.current.uniforms;
    if (active) {
      start.current = null;
      shader.clock.value = clock.current.seconds;
      shader.release.value = 0;
      return;
    }
    const doc = gl.domElement.ownerDocument;
    if (start.current === null) start.current = frames.elapsedTime;
    const t = doc.hidden || prefersReducedMotion(doc.defaultView!)
      ? 1 : Math.min(1, (frames.elapsedTime - start.current) / .32);
    shader.release.value = t * t * (3 - 2 * t);
    if (t < 1) invalidate();
    else onRest();
  });
  return <mesh rotation={rotation} position={[0,.12,0]} raycast={() => undefined} renderOrder={2}>
    <planeGeometry args={size}/>
    <shaderMaterial ref={material} uniforms={uniforms} vertexShader={vertex} fragmentShader={fragment}
      transparent depthWrite={false} toneMapped={false}/>
  </mesh>;
}

import type { Material } from "three";
import { samplePrintedFace } from "../../tabletop/scene/cardTextures";

export function foilFinish() {
  const glint = { value: -.2 };
  const compile: Material["onBeforeCompile"] = shader => {
    shader.uniforms.emberSweep = glint;
    shader.fragmentShader = "uniform float emberSweep;\n" + shader.fragmentShader.replace("#include <opaque_fragment>",`
      // Metallic ink is more reflective than the picture and the dark paper.
      float printed = smoothstep(0.07, .35, diffuseColor.r - diffuseColor.b);
      float across = vMapUv.x + .32*vMapUv.y + .044*normal.x;
      float stripe = max(0., 1. - 5.5*abs(across-emberSweep));
      float line = max(0., 1. - 23.*abs(across-emberSweep-.035));
      vec3 interference = vec3(.7) + .3*cos(vec3(0.,2.1,4.2) + 21.*across);
      vec3 reflection = mix(interference,vec3(1.,.84,.46),printed);
      outgoingLight += reflection * (.062 * stripe + printed * (.13 + .58*stripe + .29*line));
      #include <opaque_fragment>
    `);
  };
  return { glint, compile };
}

export function printFinish() {
  const shine = { value: -1 };
  const exposure = { value: 1 };
  const compile: Material["onBeforeCompile"] = (shader, renderer) => {
    samplePrintedFace(shader,renderer);
    shader.uniforms.emberShine = shine;
    shader.uniforms.emberExposure = exposure;
    shader.fragmentShader = "uniform float emberShine; uniform float emberExposure;\n" +
      shader.fragmentShader.replace("#include <opaque_fragment>",`
        vec2 boundary = (abs(vMapUv - .5) - vec2(.452,.466)) * vec2(1.,1.4);
        if(length(max(boundary, vec2(0.))) > .047) discard;
        float rim = smoothstep(-.058,.026,max(boundary.x,boundary.y));
        float sweep = max(0.,1.-3.6*abs(vMapUv.x-.32*vMapUv.y-emberShine));
        outgoingLight *= emberExposure;
        outgoingLight += vec3(1.,.88,.64) * sweep * sweep * (.09+.27*rim);
        #include <opaque_fragment>
      `);
  };
  return { shine, exposure, compile };
}

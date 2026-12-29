import type { Material, Texture } from "three";
import { samplePrintedFace } from "../../tabletop/scene/cardTextures";

export function foilFinish(liner: Texture) {
  const glint = { value: -.2 };
  const compile: Material["onBeforeCompile"] = shader => {
    shader.uniforms.emberSweep = glint;
    shader.uniforms.emberInside = { value: liner };
    shader.vertexShader = "varying vec3 sheetNormal;\n" + shader.vertexShader.replace("#include <begin_vertex>",`
      #include <begin_vertex>
      sheetNormal = normalMatrix * normal;
    `);
    shader.fragmentShader = "uniform float emberSweep; uniform sampler2D emberInside; varying vec3 sheetNormal;\n" +
      shader.fragmentShader.replace("#include <opaque_fragment>",`
      // A thin, double-sided printed sheet. The same draw handles the unprinted metallic liner.
      vec3 n = normalize(sheetNormal) * (gl_FrontFacing ? 1. : -1.);
      float ridges = pow(max(0.,dot(n,normalize(vec3(-.22,.34,1.)))),15.);
      float key = max(0., dot(n,normalize(vec3(-.33,.6,1.))));
      if (!gl_FrontFacing) outgoingLight = texture2D(emberInside, vMapUv).rgb;
      outgoingLight *= .41 + key*.57;
      outgoingLight += vec3(.94,.85,.72) * ridges * (gl_FrontFacing ? .16 : .6);
      // Metallic ink is more reflective than the picture and the dark paper.
      float printed = gl_FrontFacing ? smoothstep(0.07, .35, diffuseColor.r - diffuseColor.b) : .08;
      float across = vMapUv.x + .32*vMapUv.y + .044*n.x;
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

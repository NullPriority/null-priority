import { AdditiveBlending, Color, Mesh, ShaderMaterial, SphereGeometry, type Group } from "three";

// A small shell around the luminous stone shades only its immediate neighborhood.
// View-space falloff keeps it soft at orbit angles without a scene light or bloom pass.
export function halo(parent:Group,radius:number,color:string,intensity:number){
  const material=new ShaderMaterial({
    transparent:true,blending:AdditiveBlending,depthWrite:false,
    uniforms:{tint:{value:new Color(color)},intensity:{value:intensity}},
    vertexShader:`
      varying float facing;
      void main(){
        facing=clamp(dot(normalize(normalMatrix*normal),vec3(0.,0.,1.)),0.,1.);
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
    fragmentShader:`
      varying float facing;
      uniform vec3 tint;
      uniform float intensity;
      void main(){
        gl_FragColor=vec4(tint,pow(facing,4.8)*intensity);
        #include <colorspace_fragment>
      }`,
  });
  const mesh=new Mesh(new SphereGeometry(radius,24,16),material);
  mesh.name="ambient-halo";
  mesh.raycast=()=>undefined;
  parent.add(mesh);
}

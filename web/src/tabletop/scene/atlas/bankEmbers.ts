import {DoubleSide, Group, InstancedMesh, PlaneGeometry, ShaderMaterial} from "three";
import type { LivingCue } from "./livingTypes";

// A single depth-tested batch. The updraft stays rooted in the branches or
// furnace as the camera tilts; no transparent layer covers the playing field.
export function bankEmbers(parent: Group, kiln = false) {
  const uniforms = {phase:{value:0}, time:{value:0}, kiln:{value:kiln?1:0}, smoke:{value:0}};
  const material = new ShaderMaterial({
    uniforms, transparent:true, depthWrite:false, side:DoubleSide, toneMapped:false,
    vertexShader:`
      uniform float phase, time, kiln, smoke;
      varying float life, seed, weight;
      varying vec2 plane;
      float hash(float i){return fract(sin(78.233*i+1.29)*1534.31);}
      void main() {
        float i=float(gl_InstanceID);
        seed=hash(i);
        float spin=hash(i+82.)*6.283;
        float z=kiln>.5 ? 11.*cos(spin) : (hash(i+49.)-.5)*410.;
        float x=kiln>.5 ? 10.*sin(spin) : 11.*sin(.041*z)+14.*sin(spin);
        float front=clamp((phase-abs(z)*.001)/.72,0.,1.);
        weight=smoke>.5 ? smoothstep(0.,.17,phase)*(1.-smoothstep(.33,.8,phase))
          : kiln>.5 ? 1.-smoothstep(.0,.2,phase)+smoothstep(.78,1.,phase) : sin(3.14159*front);
        life=fract(time*(.7+seed*.64)+hash(i+45.));
        float radius=smoke>.5 ? 5.+life*11. : seed<.58 ? .52+seed : (1.-life)*8.+.5;
        float lift=life*(smoke>.5 ? 46. : 32.);
        vec3 centre=vec3(x+life*(7.*sin(spin+2.*time)+6.*life),16.+lift,z+life*(13.*sin(spin)-5.));
        vec4 eye=modelViewMatrix*vec4(centre,1.);
        eye.xy+=position.xy*vec2(1.,1.55)*radius*2.*length(modelViewMatrix[0].xyz);
        plane=uv*2.-1.;
        gl_Position=projectionMatrix*eye;
      }`,
    fragmentShader:`
      varying float life, seed, weight;
      varying vec2 plane;
      uniform float smoke;
      void main() {
        float r=dot(plane,plane);
        float alpha=max(0.,1.-r)*weight*(1.-life);
        vec3 fire=mix(vec3(1.,.85,.34),vec3(1.,.21,.03),smoothstep(.05,.67,life));
        gl_FragColor=smoke>.5 ? vec4(.39,.42,.46,alpha*.21) : vec4(fire,alpha*alpha*.84);
        #include <colorspace_fragment>
      }`,
  });
  material.forceSinglePass=true;
  const mesh=new InstancedMesh(new PlaneGeometry(),material,kiln?48:128);
  mesh.frustumCulled=false;
  mesh.visible=kiln;
  mesh.raycast=()=>undefined;
  parent.add(mesh);
  return (time:number, kind:LivingCue, p:number)=>{
    mesh.visible=kiln || kind==="burn";
    uniforms.phase.value=p;
    uniforms.smoke.value=kind==="wrath"?1:0;
    uniforms.time.value=time;
  };
}

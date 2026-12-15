import type {MeshStandardMaterial,Vector3} from "three";
import type {World} from "../worlds";

// Borrow the clock already driving the floor. Emit only from inset glass,
// mineral seams and incandescent pieces of the model. No overlay on cards.
export type BankLight = {
  uRimPhase:{value:number};
  uWake:{value:Vector3};
  uWorldEnergy:{value:number};
};

export function lightCourse(material:MeshStandardMaterial,world:World,light:BankLight) {
  const prepare=material.onBeforeCompile;
  const liquid=["tide","reef","lido","jade"].includes(world);
  const direction=world==="forge"||world==="hive"?-1:1;
  const speed=world==="storm"?3.2:liquid?1.38:.89;
  const spillway=world==="lido";
  material.customProgramCacheKey=()=>"course-"+direction+"-"+speed+"-"+spillway;
  material.onBeforeCompile=(shader,renderer)=>{
    prepare.call(material,shader,renderer);
    shader.uniforms.bankPhase=light.uRimPhase;
    shader.uniforms.bankWake=light.uWake;
    shader.uniforms.bankEnergy=light.uWorldEnergy;
    shader.fragmentShader=`
      uniform float bankPhase,bankEnergy;
      uniform vec3 bankWake;
    `+shader.fragmentShader.replace("#include <opaque_fragment>",`
      if(patina.z>.01){
        float key=bankPhase*${speed.toFixed(2)};
        float cell=local.z*.027+abs(local.x)*.022;
        float running=.5+.5*sin(cell+key*${direction.toFixed(1)}+.67*sin(key*.78+local.z*.018));
        float dist=abs((.5-local.z*.001)-bankWake.y);
        float front=bankWake.z*1.09-.041;
        float path=exp(-abs(front-dist)*10.)*(1.-smoothstep(.64,1.,bankWake.z));
        float flare=bankEnergy*(.32+1.19*path);
        float pulse=running*running*running;
        outgoingLight*=.83+.27*pulse;
        outgoingLight+=patina.z*uGlass*(.16*pulse+flare*.95);
        ${spillway?`
          // Reserve bright reflections for narrow, intermittent caustics.
          float along=local.z*.062-key*.84;
          float flow=sin(along*1.82+sin(local.x*.118+key*.47))
                    +cos(local.x*.226+along*.78-key*.63);
          float foam=smoothstep(1.35,1.99,flow);
          float band=.5+.5*sin(local.z*.048+1.62*sin(local.x*.16)-key);
          float gleam=foam*band*band;
          float sidelight=smoothstep(-24.,-16.,local.y);
          vec3 water=mix(vec3(.003,.021,.03),vec3(.005,.072,.081),band*sidelight);
          outgoingLight=mix(outgoingLight,water,.915);
          outgoingLight+=vec3(.11,.61,.66)*(.16*gleam+.14*flare*(.25+.75*band));
        `:""}
      }
      #include <opaque_fragment>
    `);
  };
}

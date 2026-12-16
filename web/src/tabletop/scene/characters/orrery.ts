import { gold, ink, metal, shine, sides, tau, type Sculpt } from "./sculpt";
import { halo } from "./light";

const pearl=metal("#fff0cb"), deep=metal("#15375c"), arc=shine("#4ceeff");

// Eight ceramic shutters, each built around the common optical axis.
// All of a shutter's inlays share its draw and parent transform.
export function orrery(face:Sculpt){
  const eye=face.branch("sun-eye",[0,.02,.074]);
  eye.oval(ink,[0,0,0],[.138,.138,.133]);
  eye.bezel(gold,[0,0,.078],.119,.119,.009);
  eye.bezel(arc,[0,0,.11],.092,.092,.009);
  eye.gem(shine("#057dd9"),[0,0,.119],[.081,.081,.04],0,12);
  eye.gem(arc,[0,0,.147],[.062,.078,.02],0,8);
  eye.gem(ink,[0,0,.163],[.034,.069,.014],0,4);
  eye.oval(shine("#ffffff"),[-.024,.028,.176],[.016,.016,.01]);
  halo(eye.bone,.218,"#05cfff",.38);
  eye.close();
  const ring=face.branch("sun-ring",[0,.02,-.028]);
  ring.bezel(gold,[0,0,0],.313,.313,.009);
  ring.bezel(deep,[0,0,0],.284,.284,.019);
  ring.bezel(arc,[0,0,0],.209,.209,.006);
  for(let i=0;i<32;i++){
    const a=i*tau/32;
    ring.gem(i%4?gold:arc,[.31*Math.sin(a),.31*Math.cos(a),.008],[.009,i%4?.02:.054,.013],-a,4);
  }
  ring.close();
  for(let i=0;i<8;i++){
    const ray=face.branch("sun-ray",[0,.02,0]);
    ray.bone.userData.angle=i*tau/8;
    const h=i%2?.325:i===4?.25:.37;
    ray.gem(deep,[0,.209,.064],[.095,.108,.108],0,8);
    ray.leaf(gold,[[-.046,.126,.145],[-.086,.231,.112],[0,h,.014],[.086,.231,.112],[.046,.126,.145]],.064);
    ray.leaf(i%2?deep:pearl,[[-.038,.135,.157],[-.074,.228,.131],[0,h-.014,.056],[.074,.228,.131],[.038,.135,.157]],.066);
    ray.gem(gold,[0,.204,.18],[.036,.064,.024],0,4);
    ray.gem(i%2?arc:deep,[0,.204,.202],[.023,.046,.013],0,4);
    ray.close();
  }
  for(const s of sides){
    face.sweep(gold,[[.1,-.14,-.1,.006],[.277,-.025,-.092,.039],[.312,.151,-.087,.024],[.241,.344,-.066,.001]],s);
  }
}

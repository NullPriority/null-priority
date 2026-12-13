import {AdditiveBlending,BufferGeometry,Color,Float32BufferAttribute,ShaderMaterial} from "three";
import {floorDepth} from "./threads";

// Two tapered shafts share the exact transform and optical axis of the
// rotating lens pair. The volume reaches the wood at the far end. Give
// the effect the depth of the deck so it cannot wash over a card face.
export function beaconShafts() {
  const positions:number[]=[],axis:number[]=[],faces:number[]=[];
  const sides=14, steps=10;
  for(const side of [-1,1])for(let j=0;j<=steps;j++){
    const t=j/steps;
    const x=side*(21+119*t), y=-40*t, r=6.2+23*t;
    const base=positions.length/3;
    for(let i=0;i<sides;i++){
      const angle=i*Math.PI*2/sides;
      const u=Math.cos(angle),v=Math.sin(angle);
      positions.push(x,y+r*u,r*v);
      axis.push(t,u,v);
      if(j===steps)continue;
      const a=base+i,b=base+(i+1)%sides,c=a+sides,d=b+sides;
      if(side===1)faces.push(a,b,c,c,b,d);
      else faces.push(a,c,b,c,d,b);
    }
  }
  const geometry=new BufferGeometry();
  geometry.setAttribute("position",new Float32BufferAttribute(positions,3));
  geometry.setAttribute("beam",new Float32BufferAttribute(axis,3));
  geometry.setIndex(faces);
  geometry.computeBoundingSphere();
  return geometry;
}

export function beaconGlass(color:string) {
  return new ShaderMaterial({
    transparent:true,depthWrite:false,blending:AdditiveBlending,
    uniforms:{lightTint:{value:new Color(color)},signal:{value:0}},
    vertexShader:`
      attribute vec3 beam;
      varying vec2 vBeam;
      uniform float signal;
      void main() {
        vec3 local=position;
        local.x+=sign(local.x)*beam.x*signal*54.;
        mat4 lens=modelMatrix*instanceMatrix;
        vec3 p=(lens*vec4(local,1.)).xyz;
        vec3 axis=normalize(mat3(lens)*vec3(0.,beam.yz));
        vec3 viewDir=isOrthographic?vec3(viewMatrix[0][2],viewMatrix[1][2],viewMatrix[2][2]):normalize(cameraPosition-p);
        vBeam=vec2(beam.x,dot(axis,viewDir));
        ${floorDepth}
      }`,
    fragmentShader:`
      uniform vec3 lightTint;
      uniform float signal;
      varying vec2 vBeam;
      void main() {
        float t=vBeam.x;
        float falloff=pow(max(0.,vBeam.y),2.6)*(1.-smoothstep(.0,1.,t));
        float inner=exp(-t*7.);
        vec3 glow=mix(lightTint,vec3(1.,.76,.4),inner);
        gl_FragColor=vec4(glow,falloff*(.095+.21*signal+.39*inner));
        #include <colorspace_fragment>
      }`,
  });
}

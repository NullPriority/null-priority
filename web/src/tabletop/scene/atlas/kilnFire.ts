import {AdditiveBlending,BoxGeometry,InstancedMesh,ShaderMaterial} from "three";

// The grate defines a small volume. Integrate just the portion of each
// camera ray inside that volume, in the local frame of each individual fire.
// The pedestal, grate and coals are opaque and drawn by the bank assembly.
export function kilnFire(){
  const stone=new BoxGeometry(54,62,54);
  stone.translate(0,30,0);
  const material=new ShaderMaterial({
    transparent:true,depthWrite:false,blending:AdditiveBlending,
    uniforms:{time:{value:0},draught:{value:0}},
    vertexShader:`
      varying vec3 origin, direction;
      varying float seed;
      void main(){
        mat4 frame=modelMatrix*instanceMatrix;
        vec4 p=frame*vec4(position,1.);
        vec3 ray=isOrthographic ? -vec3(viewMatrix[0][2],viewMatrix[1][2],viewMatrix[2][2]) : p.xyz-cameraPosition;
        direction=inverse(mat3(frame))*ray;
        origin=position;
        seed=float(gl_InstanceID)*3.83;
        gl_Position=projectionMatrix*viewMatrix*p;
      }`,
    fragmentShader:`
      varying vec3 origin,direction;
      varying float seed;
      uniform float time,draught;

      float noise3(vec3 p) {
        vec3 a=floor(p),b=fract(p);
        b=b*b*(3.-2.*b);
        float n=dot(a,vec3(1.,73.,157.));
        vec4 v=n+vec4(0.,1.,73.,74.);
        vec4 q=mix(fract(sin(v)*19317.43),fract(sin(v+157.)*19317.43),b.z);
        return mix(mix(q.x,q.y,b.x),mix(q.z,q.w,b.x),b.y);
      }

      void main() {
        vec3 d=normalize(direction);
        vec3 back=mix(vec3(-27.,-1.,-27.),vec3(27.,61.,27.),step(vec3(0.),d));
        vec3 farEdge=abs(back-origin)/max(vec3(.00001),abs(d));
        float span=min(farEdge.x,min(farEdge.y,farEdge.z));
        float dt=span/23.;
        float phase=time*1.63+seed;
        float tip=38.+9.*draught+2.6*sin(phase*1.62);
        float light=0.,hot=0.;
        vec3 p=origin+d*dt*.5;
        for(int i=0;i<23;i++,p+=d*dt) {
          float t=p.y/tip;
          if(t<0.||t>1.41)continue;
          vec2 curl=t*vec2(6.*sin(2.*phase-t*5.)+3.,4.*cos(1.43*phase-6.*t));
          vec2 q=p.xz-curl;
          float r=length(q);
          if(r>23.)continue;
          vec3 plume=vec3(q*.147,t*2.-phase*1.62);
          float n=noise3(plume+vec3(2.,seed,0.));
          float fine=noise3(2.31*plume+vec3(0.,4.,phase*.56));
          float f=1.-t*.98-r*.053+(.79*n+.42*fine-.57)*(.82+.78*t);
          float fade=smoothstep(0.,.08,t)*(1.-smoothstep(.99,1.39,t));
          float shell=smoothstep(-.12,.24,f)*fade;
          light+=shell*dt;
          hot+=smoothstep(.18,.79,f)*dt*fade;
        }
        vec3 radiance=vec3(.93,.064,.006)*(1.-exp(-.136*light));
        radiance+=vec3(.38,.48,.036)*(1.-exp(-.118*hot));
        radiance+=vec3(.08,.33,.34)*smoothstep(6.,16.,hot);
        gl_FragColor=vec4(radiance,.95);
        #include <colorspace_fragment>
      }`,
  });
  return new InstancedMesh(stone,material,8);
}

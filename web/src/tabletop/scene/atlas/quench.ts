import {DoubleSide, InstancedMesh, Mesh, PlaneGeometry, ShaderMaterial, type Group} from "three";

// The stock remains depth-tested against the tank walls while below the
// translucent surface. Steam and droplets share one fixed-size particle batch.
export function quench(root:Group,z:number) {
  const uniforms={time:{value:0},dunk:{value:0}};
  const surface=new Mesh(new PlaneGeometry(45,52,16,16),new ShaderMaterial({
    uniforms, transparent:true,depthWrite:false,
    vertexShader:`
      uniform float time,dunk;
      varying vec2 p;
      void main(){
        p=position.xy;
        vec3 v=position;
        v.z=.28*sin(time*4.+p.x*.47)+dunk*.7*sin(length(p)*.8-time*12.);
        gl_Position=projectionMatrix*modelViewMatrix*vec4(v,1.);
      }`,
    fragmentShader:`
      uniform float time,dunk;
      varying vec2 p;
      void main(){
        float radius=length(vec2(abs(p.x)-16.,p.y));
        float swell=sin(radius*1.28-time*8.)+.56*cos(p.x*.52+time*2.)+.4*sin(p.y*.7-time*2.);
        float foam=exp(-.18*radius)*(1.+swell*.54);
        float shock=pow(max(0.,sin(length(p)*.8-time*12.)),6.)*dunk;
        vec3 water=mix(vec3(.005,.055,.105),vec3(.026,.52,.48),.48+.15*swell);
        // Copper return at the tank walls and a broken meniscus highlight.
        vec2 edge=vec2(22.5,26.)-abs(p);
        float wall=min(edge.x,edge.y);
        float rim=exp(-1.4*wall)*(.66+.22*swell);
        float glint=pow(max(0.,.46*swell),5.);
        water+=vec3(.31,.13,.045)*exp(-.36*wall);
        vec3 reflection=vec3(.56,.84,1.)*(foam+.19*shock+.47*rim+.38*glint);
        gl_FragColor=vec4(water+reflection,min(1.,.62+.28*foam+.09*shock+.24*rim));
        #include <colorspace_fragment>
      }`,
  }));
  surface.position.set(0,12.4,z);surface.rotation.x=-Math.PI/2;
  root.add(surface);
  const vapor=new InstancedMesh(new PlaneGeometry(),new ShaderMaterial({
    uniforms,transparent:true,depthWrite:false,side:DoubleSide,forceSinglePass:true,
    vertexShader:`
      uniform float time,dunk;
      varying vec2 p;
      varying float opacity;
      varying float mist;
      float h(float n){return fract(sin(n*31.1)*4278.49);}
      void main(){
        float i=float(gl_InstanceID),r=h(i+1.),a=6.283*h(i+3.);
        float t=fract(time*(.62+.33*r)+r);
        mist=step(12.,i);
        vec3 base=vec3(cos(a)*12.,0.,sin(a)*11.);
        vec3 cloud=vec3(6.*sin(t*4.+a)*t,t*(18.+r*21.),(r-.5)*t*12.);
        vec3 drop=vec3(8.*t*cos(a),42.*t*(1.-t),10.*t*sin(a));
        float diameter=mix(1.2,6.+22.*t,mist);
        vec4 eye=modelViewMatrix*vec4(base+mix(drop,cloud,mist),1.);
        eye.xy+=position.xy*diameter*length(modelViewMatrix[0].xyz);
        gl_Position=projectionMatrix*eye;
        opacity=sin(t*3.14159)*dunk*mix(.85,.28,mist);
        p=uv*2.-1.;
      }`,
    fragmentShader:`
      varying vec2 p;
      varying float opacity,mist;
      void main(){
        float feather=max(0.,1.-dot(p,p));
        gl_FragColor=vec4(.72,.88,.95,opacity*feather*feather);
        #include <colorspace_fragment>
      }`,
  }),44);
  vapor.position.set(0,13,z);vapor.frustumCulled=false;vapor.renderOrder=1;
  root.add(vapor);
  return (time:number,amount:number)=>{
    // Ten complete base waves per 32-second conveyor loop.
    uniforms.time.value=time*10*Math.PI/32;uniforms.dunk.value=amount;vapor.visible=amount>.001;
  };
}

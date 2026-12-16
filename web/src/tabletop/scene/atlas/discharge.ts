import {AdditiveBlending, BufferGeometry, Color, DoubleSide, Float32BufferAttribute, Group, Mesh, ShaderMaterial, Vector3} from "three";
import type {V} from "../characters/sculpt";

// A leader subdivides from electrode to electrode. Branches originate at
// the subdivided points, so the return stroke never detaches from its path.
export function discharge(parent: Group, anchors: V[], hue: string) {
  const positions:number[]=[], directions:number[]=[], marks:number[]=[], triangles:number[]=[];
  let seed=19191;
  const random=()=>((seed=Math.imul(seed,1664525)+1013904223|0)>>>0)/4294967296;
  const between=(a:Vector3,b:Vector3,steps:number)=>{
    let line=[a,b];
    for(let level=0;level<steps;level++){
      const split=[a];
      for(let i=1;i<line.length;i++){
        const left=line[i-1], right=line[i], span=left.distanceTo(right);
        const mid=left.clone().lerp(right,.39+.22*random());
        mid.x+=span*(random()-.5)*.26;
        mid.y+=span*(random()-.39)*.15;
        split.push(mid,right);
      }
      line=split;
    }
    return line;
  };
  function ribbon(line:Vector3[],start:number,length:number,width:number,stroke:number,branch:boolean){
    for(let i=0;i<line.length;i++){
      const u=i/(line.length-1);
      const tangent=line[Math.min(line.length-1,i+1)].clone().sub(line[Math.max(0,i-1)]).normalize();
      const index=positions.length/3;
      const r=width*(branch?1-.93*u:.87+.13*random());
      for(const side of [-1,1]){
        positions.push(...line[i].toArray());
        directions.push(...tangent.toArray());
        marks.push(side,start+length*u,r,stroke);
      }
      if(i)triangles.push(index-2,index-1,index,index,index-1,index+1);
    }
  }
  for(let strike=0;strike<2;strike++){
    for(let segment=0;segment<anchors.length-1;segment++){
      const line=between(new Vector3(...anchors[segment]),new Vector3(...anchors[segment+1]),5);
      const span=1/(anchors.length-1),start=span*segment;
      ribbon(line,start,span,1,strike,false);
      for(let i=4;i<30;i+=5+Math.floor(random()*6)){
        const a=line[i], b=a.clone().add(new Vector3((random()>.5?1:-1)*(6+random()*10),-6-random()*8,7+random()*11));
        const fork=between(a,b,3);
        ribbon(fork,start+span*i/32,span*.29,.51,strike,true);
        ribbon(between(fork[4],fork[4].clone().add(new Vector3((random()-.5)*12,-5,6)),2),
          start+span*(i/32+.145),span*.14,.27,strike,true);
      }
    }
  }
  const geometry=new BufferGeometry();
  geometry.setAttribute("position",new Float32BufferAttribute(positions,3));
  geometry.setAttribute("axis",new Float32BufferAttribute(directions,3));
  geometry.setAttribute("mark",new Float32BufferAttribute(marks,4));
  geometry.setIndex(triangles);
  const uniforms={age:{value:0},tint:{value:new Color(hue)}};
  const material=new ShaderMaterial({
    uniforms,transparent:true,depthWrite:false,side:DoubleSide,blending:AdditiveBlending,toneMapped:false,
    vertexShader:`
      attribute vec3 axis;
      attribute vec4 mark;
      varying vec4 trail;
      void main(){
        vec4 point=modelViewMatrix*vec4(position,1.);
        vec3 line=mat3(modelViewMatrix)*axis;
        vec2 normal=vec2(-line.y,line.x)/max(.0001,length(line.xy));
        point.xy+=normal*mark.x*8.*mark.z*length(modelViewMatrix[0].xyz);
        gl_Position=projectionMatrix*point;
        trail=mark;
      }`,
    fragmentShader:`
      uniform float age;
      uniform vec3 tint;
      varying vec4 trail;
      void main(){
        float t=age-trail.w*.51;
        float channel=clamp(trail.y,0.,1.);
        float head=t-.19*channel;
        if(head<0.)discard;
        float arc=max(0., t-.19-.048*(1.-channel));
        float energy=(.36+1.28*smoothstep(.18,.25,t))*exp(-8.*arc);
        energy*=mix(1.,.57,trail.w)*smoothstep(0.,.024,head);
        float x=abs(trail.x);
        float width=max(fwidth(x)*.48,.04);
        float core=1.-smoothstep(.032,.032+width,x);
        float halo=exp(-5.8*x)*(1.-x);
        vec3 radiance=(vec3(.87,.96,1.)*core*.94+tint*halo*.81)*energy;
        gl_FragColor=vec4(radiance,trail.z);
        #include <colorspace_fragment>
      }`,
  });
  material.forceSinglePass=true;
  const mesh=new Mesh(geometry,material);
  mesh.visible=false;mesh.raycast=()=>undefined;
  parent.add(mesh);
  return (seconds:number)=>{
    mesh.visible=seconds>0&&seconds<1.65;
    if(mesh.visible)uniforms.age.value=seconds;
  };
}

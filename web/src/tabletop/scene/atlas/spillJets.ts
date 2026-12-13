import { BufferAttribute, BufferGeometry, Color, DoubleSide, DynamicDrawUsage, MeshStandardMaterial } from "three";
import { floorDepth } from "./threads.ts";
import { clamp } from "./motionMath.ts";

// Travel, height, opening time and nozzle coordinates. Uneven spacing
// leaves a broad arch over smaller crossing jets at the foot of the pool.
const spouts=[
  [62, 3, 109, .097, -11, -3],
  [-89,-28,80,.042,9,1],
  [95,-19,58,.163,-6,5],
  [-43,34,89,.142,5,-5],
  [-63,-17,39,.218,9,8],
  [33,-47,63,.19,-9,11],
  [65,43,46,.124,4,-8],
];
export function jet(i:number,serial:number){
  const hand=serial%2===0?-1:1;
  const [distance,dz,height,start,x,sourceZ]=spouts[i];
  return {dx:hand*distance,dz,height,start,flight:.44*Math.sqrt(height/122),sourceX:hand*x,sourceZ};
}

// One dynamic mesh, with the same clock as the falling spray.
export function spillJets() {
  const streams=7, segments=24, sides=7;
  const count=streams*(segments+1)*sides;
  const geometry=new BufferGeometry();
  const position=new BufferAttribute(new Float32Array(count*3),3).setUsage(DynamicDrawUsage);
  const water=new BufferAttribute(new Float32Array(count*2),2).setUsage(DynamicDrawUsage);
  geometry.setAttribute("stream",water);
  const color=new BufferAttribute(new Float32Array(count*3),3);
  geometry.setAttribute("position",position);
  geometry.setAttribute("color",color);
  const rim=new Color("#67c1b8"), deep=new Color("#0a475d");
  const indices:number[]=[];
  const radial=Array.from({length:sides},(_,i)=>[Math.sin(i*Math.PI*2/sides),Math.cos(i*Math.PI*2/sides)]);
  for(let i=0;i<streams;i++) for(let j=0;j<=segments;j++) for(let k=0;k<sides;k++){
    const offset=(i*(segments+1)+j)*sides, here=offset+k, next=offset+(k+1)%sides;
    const ink=k===1||k===4?rim:deep;
    color.setXYZ(here,ink.r,ink.g,ink.b);
    if (j) indices.push(here-sides,next-sides,here,next-sides,next,here);
  }
  geometry.setIndex(indices);
  const material=new MeshStandardMaterial({vertexColors:true,side:DoubleSide,transparent:true,
    depthWrite:false,roughness:.23,metalness:.09,forceSinglePass:true});
  material.customProgramCacheKey=()=>"lido-runnels";
  material.onBeforeCompile=shader=>{
    shader.vertexShader="attribute vec2 stream; varying vec2 flow;\n"+shader.vertexShader.replace("#include <project_vertex>",
      "#include <project_vertex>\n flow=stream;\n{vec3 p=(modelMatrix*vec4(transformed,1.)).xyz;"+floorDepth+"}");
    shader.fragmentShader="varying vec2 flow;\n"+shader.fragmentShader.replace("#include <opaque_fragment>",`
      float rim=pow(1.-abs(normal.z),1.65);
      float west=pow(abs(dot(normal,normalize(vec3(.65,-.63,.43)))),12.);
      float fleck=smoothstep(.08,.89,sin(flow.y+.86*cos(flow.y*.61)));
      float beads=smoothstep(.46,.85,flow.x);
      float spark=smoothstep(.52,.95,west+.68*rim+fleck*.4);
      outgoingLight=mix(diffuseColor.rgb,vec3(.87,.99,.96),spark);
      diffuseColor.a*=(.24+.46*rim+.25*west+.3*fleck)*mix(1.,fleck,beads);
      #include <opaque_fragment>
    `);
  };
  const pipes=[0,1].map((_,serial)=>Array.from({length:streams},(_,i)=>jet(i,serial)));
  function pose(t:number,serial:number){
    let cursor=0;
    const n=serial%3===0?7:5;
    for(let i=0;i<n;i++){
      const {dx,dz,height,flight,start,sourceX,sourceZ}=pipes[serial%2][i];
      const length=Math.hypot(dx,dz);
      const x=dx/length,z=dz/length;
      const head=clamp((t-start)/flight);
      const tail=clamp((t-start-.30)/flight);
      if(head<=tail) continue;
      for(let j=0;j<=segments;j++){
        const u=tail+(head-tail)*j/segments;
        const dy=4*height*(1-2*u);
        const scale=1/Math.hypot(dy,length);
        const age=28*(t-flight*u)+i;
        const surge=.91+.17*Math.sin(age)+.14*Math.cos(14*u+3*age);
        const taper=Math.sqrt(Math.max(0, Math.min(1,(head-u)*14,(u-tail)*16)));
        const r=(i===0?4.3:3.1)*surge*taper*(1.12-.53*u)*Math.sqrt(length*scale);
        const glitter=age*2.4;
        for (const [a,b] of radial) {
          const along=r*b*dy*scale;
          water.setXY(cursor,u,glitter);
          position.setXYZ(cursor++, dx*u+along*x-r*a*z+sourceX,
            1+4*height*u*(1-u)+r*b*length*scale, dz*u+along*z+r*a*x+sourceZ);
        }
      }
    }
    geometry.setDrawRange(0,cursor/(segments+1)*segments*6);
    position.clearUpdateRanges();
    if(cursor){
      position.addUpdateRange(0,cursor*3);
      water.clearUpdateRanges();
      water.addUpdateRange(0,cursor*2);
      water.needsUpdate=position.needsUpdate=true;
      geometry.computeVertexNormals();
    }
  }
  return {geometry,material,pose,dispose(){geometry.dispose();material.dispose();}};
}

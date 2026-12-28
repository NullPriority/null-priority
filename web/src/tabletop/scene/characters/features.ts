import { Mesh } from "three";
import { gold, ink, shine, type Paint, type Sculpt, type V } from "./sculpt";

/** Dark outer lid, luminous raised iris, pupil, lower bounce and asymmetric catchlight. */
export function eye(head:Sculpt,s:number,center:V,w:number,h:number,hue:string,angle=0,
                      kind:"round"|"slit"|"flame"|"star"="round"){
  const [x,y,z]=center;
  const swivel=head.branch("eye-socket",[s*x,y,z]);
  swivel.bone.rotation.set(0,s*(w<.1?.386:.228),s*angle,"YXZ");
  const eye=swivel.branch("iris",[s*.001,0,0]);
  const depth=w*.36;
  eye.oval(ink,[0,0,0],[w*1.13,h*1.16,depth],undefined,20);
  const lidVertices=eye.vertexCount;
  if(kind==="flame"){
    eye.sweep(shine(hue),[[-w*.94,-.006,depth*.71,.001],[0,0,depth,.75*h,.009],[w*.99,.009,depth*.53,.001]],s);
    eye.oval(shine("#fff8b4"),[-s*.19*w,0,depth+.01],[w*.46,h*.33,.008]);
  } else {
    eye.oval(shine(hue,.41),[0,-.03*h,depth*.44],[w*.888,h*.899,depth*.83],undefined,20);
    eye.oval(shine(hue,.93),[0,-h*.34,depth*.836],[w*.726,h*.485,depth*.567]);
    eye.oval(["#0c0c21",.22,.03],[-s*w*.067,h*.104,depth*.89],
      [w*(kind==="slit"?.217:.597),h*.732,depth*.693],undefined,20);
    eye.oval(shine("#fcffff",1),[-w*.293,h*.338,depth*1.488],[w*.191,w*.174,w*.056]);
    eye.oval(shine("#fffacd",1),[w*.267,-h*.26,depth*1.524],[w*.066,w*.067,w*.026]);
    if(kind==="star") eye.gem(shine("#ffea9a",1),[0,0,depth*1.618],[w*.189,h*.676,.006],0,4);
  }
  // Close toward a curved lid, drawing the bright iris and highlights
  // behind its dark edge. A vertical squash alone leaves a glowing slit.
  const mesh=eye.close().children[0] as Mesh;
  const geometry=mesh.geometry;
  const base=geometry.getAttribute("position");
  const narrow=base.clone(),closed=base.clone(),smile=base.clone();
  for(let i=0;i<base.count;i++){
    const x=base.getX(i),y=base.getY(i),z=base.getZ(i);
    const arc=h*(.316*(x/w)**2-.168);
    const edge=i<lidVertices;
    // The iris stays in front while the lids narrow. Retreat only in
    // the last fifth of a blink so a squint still has a visible pupil.
    narrow.setXYZ(i,x,.8*arc+.28*y,z);
    closed.setXYZ(i,x,arc+y*(edge?.097:.033),edge?z+.46*depth:z*.19);
    smile.setXYZ(i,x,-arc+y*(edge?.124:.026),edge?z+.46*depth:z*.18);
  }
  geometry.morphAttributes.position=[narrow,closed,smile];
  geometry.computeBoundingSphere();
  mesh.updateMorphTargets();
  eye.bone.userData.closeLid=(amount:number)=>{
    eye.bone.userData.blink=amount;
    eye.bone.userData.smileWeight=0;
    const close=Math.max(0,5*amount-4);
    mesh.morphTargetInfluences![0]=Math.min(amount/.8,1)-close;
    mesh.morphTargetInfluences![1]=close;
    mesh.morphTargetInfluences![2]=0;
  };
  eye.bone.userData.smile=(weight:number)=>{
    eye.bone.userData.smileWeight=weight;
    const influences=mesh.morphTargetInfluences!;
    influences[0]*=1-weight;
    influences[1]*=1-weight;
    influences[2]=weight;
  };
}
export function earBlade(head:Sculpt,s:number,base:V,outline:V[],inside:V[],coat:Paint,tint:Paint){
  const ear=head.branch("ear",[base[0]*s,base[1],base[2]]);
  ear.leaf(coat,outline,.042,s);
  ear.leaf(tint,inside,.016,s);
  return ear.close();
}
export function crown(head:Sculpt,y:number,z:number,size:number,hue:string) {
  head.gem(gold,[0,y,z],[size*.747,size,.018],0,4);
  head.gem(ink,[0,y,z+.012],[size*.562,size*.802,.016],0,4);
  head.gem(shine(hue,.77),[0,y,z+.022],[size*.414,size*.628,.016],0,4);
}

export function nose(head:Sculpt,y:number,z:number,size:number,color:Paint=ink){
  head.loft(color,[
    [y-.031*size,.006,.006,z+.015],[y-.021*size,.025*size,.016,z+.012],
    [y,.055*size,.032,z],[y+.021*size,.046*size,.023,z],[y+.029*size,.01,.009,z],
  ],undefined,undefined,16);
  head.oval(["#b8b9cb",.23,.2],[0,y+.013*size,z+.026],[.018*size,.004,.004]);
}

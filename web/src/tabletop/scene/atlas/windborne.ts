import {BufferAttribute,BufferGeometry,Color,DoubleSide,DynamicDrawUsage,MeshStandardMaterial,Vector3} from "three";
import type {World} from "../worlds";
import {hash} from "./motionMath.ts";
import {floorDepth} from "./threads.ts";
import {spillJets} from "./spillJets.ts";
import {contacts,speed,stoneHeight} from "./moonSkip.ts";

// The canopy, archive and glasshouse shed small pieces of the material
// already at the margin. Keep these in one dynamic indexed surface. Its
// lighting, crease normals and perspective come from the actual table camera.
const {sin,cos,pow,abs,PI,min,max}=Math;
const tau=PI*2;
const sat=(v:number)=>max(0,min(1,v));
const ease=(v:number)=>v*v*(3-2*v);
const palettes:Partial<Record<World,string[]>>={
  maple:["#9a240d","#eb6424","#ffc057","#d04a15"],
  sakura:["#db5570","#f391ac","#ffe4ce","#ffa3bd"],
  jade:["#366535","#66a642","#becc54","#7ec491"],
  library:["#805337","#ba8054","#ecd08d","#dab283"],
  paper:["#a75135","#f69551","#ffe1b1","#faf2db"],
  rose:["#ba434f","#77d2d7","#ffc55b","#bf76ab"],
  hive:["#6d320f","#b1570b","#f6ac30","#d49b48"],
  tide:["#244859","#61928d","#87ded7","#f2f2ce"],
  reef:["#29a4b9","#62eec9","#a6f4fc","#fadea1"],
};
export function windborne(world:World){
  if (world==="lido") return spillJets();
  const palette=palettes[world];
  if(!palette)return;
  const ink=palette.map(c=>new Color(c));
  const pool=world==="tide", book=world==="library", paper=world==="paper", rose=world==="rose",
    bubble=world==="reef", comb=world==="hive", maple=world==="maple", reed=world==="jade";
  const rows=book||paper?23:comb?7:6;
  const cols=maple?30:paper?64:book?18:comb?6:12;
  const count=pool?29:book?3:paper?1:rose?7:comb?10:maple?8:reed?9:16;
  const cap=(rows+1)*(cols+1)*count;
  const geometry=new BufferGeometry();
  const position=new BufferAttribute(new Float32Array(cap*3),3).setUsage(DynamicDrawUsage);
  const color=new BufferAttribute(new Float32Array(cap*3),3).setUsage(DynamicDrawUsage);
  geometry.setAttribute("position",position);
  geometry.setAttribute("color",color);
  const ids:number[]=[];
  for(let i=0;i<count;i++)for(let v=0;v<rows;v++)for(let u=0;u<cols;u++){
    const k=(i*(rows+1)+v)*(cols+1)+u;
    ids.push(k,k+1,k+1+cols,k+1,k+cols+2,k+cols+1);
  }
  geometry.setIndex(ids);
  if(book||paper){
    const uv=new Float32Array(cap*2);
    for(let k=0;k<cap;k++){
      uv[k*2]=(k%(cols+1))/cols;
      uv[k*2+1]=Math.floor(k/(cols+1))%(rows+1)/rows;
    }
    geometry.setAttribute("uv",new BufferAttribute(uv,2));
  }
  const material=new MeshStandardMaterial({vertexColors:true,side:DoubleSide,roughness:rose||bubble?.17:.62,
    metalness:comb||rose?.36:.04,transparent:true,depthWrite:book||paper||comb||pool,forceSinglePass:true});
  // Curvature and shadows use the full model, while its depth stays behind
  // any cards in front. Vellum and bubble film each have their own finish.
  material.customProgramCacheKey=()=>world+"-lift";
  material.onBeforeCompile=shader=>{
    shader.vertexShader=shader.vertexShader.replace("#include <project_vertex>",
      "#include <project_vertex>\n{vec3 p=(modelMatrix*vec4(transformed,1.)).xyz;"+floorDepth+"}");
    if(bubble){
      shader.fragmentShader=shader.fragmentShader.replace("#include <opaque_fragment>",`
        float rim=pow(1.-abs(normal.z),2.);
        float glint=pow(max(0.,dot(normal,normalize(vec3(-.57,.63,.65)))),16.);
        outgoingLight=mix(vec3(.16,.69,.8),vec3(.97,.81,.53),rim)+glint;
        diffuseColor.a*=.035+.84*rim+.86*glint;
        #include <opaque_fragment>
      `);
    }
    if(book||paper){
      shader.vertexShader="varying vec2 sheet;\n"+shader.vertexShader
        .replace("#include <begin_vertex>","#include <begin_vertex>\n sheet=uv;");
      const pattern=book?`
        float row=floor(sheet.y*18.);
        float mark=fract(sin(74.*row)*139.2);
        float pen=abs(fract(sheet.y*18.+.08*sin(sheet.x*65.))-.5);
        float lines=step(.15,sheet.x)*step(sheet.x,.65+.24*mark)*step(3.,row)*step(row,15.);
        diffuseColor.rgb*=1.-.63*lines*(1.-smoothstep(.08,.24,pen))*(.77+.23*cos(131.*sheet.x+row));
        float seal=length((sheet-vec2(.21,.22))*vec2(.72,1.));
        diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.52,.078,.015),1.-smoothstep(.044,.059,seal));
      `:`
        // The wave is printed across alternating mountain and valley folds.
        // Below the paper skirt only the lacquered sticks carry the fabric.
        float pleat=abs(fract(sheet.x*16.)-.5)*2.;
        float guard=min(sheet.x,1.-sheet.x);
        float rib=smoothstep(.76,.96,pleat);
        float trim=1.-smoothstep(.007,.018,guard);
        vec3 lacquer=vec3(.082,.026,.018),leaf=vec3(.71,.37,.096);
        if(sheet.y<.32){
          if(sheet.y>.085 && guard>.023 && rib<.21)discard;
          diffuseColor.rgb=mix(lacquer,leaf,.21+.52*pleat);
        }else{
          float sun=length((sheet-vec2(.64,.722))*vec2(1.79,1.));
          vec3 sky=mix(vec3(.83,.61,.35),vec3(.71,.14,.046),1.-smoothstep(.10,.113,sun));
          float flow=.56+.044*sin(sheet.x*10.)+.021*sin(sheet.x*25.)+.042*cos(sheet.x*18.);
          float water=sheet.y-flow;
          float line=pow(max(0.,cos(86.*water+sin(sheet.x*18.))),6.);
          vec3 ink=mix(vec3(.009,.078,.099),vec3(.062,.37,.315),.57+.43*sin(water*22.+sheet.x*9.));
          diffuseColor.rgb=mix(ink+.18*line*leaf,sky,smoothstep(-.006,.012,water));
          if(abs(water)<.012 || sheet.y>.966 || abs(sheet.y-.348)<.015)diffuseColor.rgb=leaf;
          diffuseColor.rgb*=.77+.28*pleat;
        }
        diffuseColor.rgb=mix(diffuseColor.rgb,lacquer,trim);
        if(guard<.004 || sheet.y<.045)diffuseColor.rgb=leaf;
      `;
      shader.fragmentShader="varying vec2 sheet;\n"+shader.fragmentShader
        .replace("#include <color_fragment>","#include <color_fragment>\n"+pattern);
    }
  };
  const p=new Vector3();
  const base=new Color();
  // Column and row on a flat-topped hexagonal lattice. The first seven
  // form one rosette. Three more grow off its sides on the longer gesture.
  const cells = [[0,0],[-1,0],[1,0],[0,-1],[0,1],[-1,-1],[1,-1],[2,0],[2,-1],[-2,0]];
  const cellR=[16,15.9,15.48,14.2,13.4,13.2,10,.001];
  const cellH=[0,.82,1,.99,.92];
  function pose(t:number,serial:number){
    const rare=serial%3===0,dir=serial%2===0?-1:1;
    const n=rare?count:pool?17:comb?7:Math.ceil(count*.68);
    material.opacity=pool ? .96*ease(sat(t/.029))*ease(sat((.81-t)/.11))
      : (bubble?.67:rose?.89:.96)*ease(sat(t/.17))*ease(sat((1-t)/.27));
    if (pool && t>=.81) {
      geometry.setDrawRange(0,0);
      return;
    }
    geometry.setDrawRange(0,n*rows*cols*6);
    let index=0;
    for(let i=0;i<n;i++){
      const phase=hash(831+i*47+serial*37), variety=hash(83+i*157+serial);
      const spread=hash(331+i*33+serial*18);
      const stagger=(book?.073*i:paper?0:.20*phase);
      const k=sat((t-stagger)/(paper?.95:.71+variety*.09)), travel=ease(k);
      const life=sin(k*PI), sway=sin(tau*(1.4*k+phase));
      const spin=(phase+.6*travel)*tau;
      const size=max(.001,min(1,life*3.4))*(.72+variety*.44);
      for(let j=0;j<=rows;j++)for(let h=0;h<=cols;h++){
        const u=h/cols,v=j/rows,s=u-.5,r=v-.5;
        let pigment=1;
        base.copy(ink[i%3+1]);
        if(pool){
          // One weathered stone, then small arc-shaped sprays at each hit.
          const a=tau*u, arc=sin(v*PI);
          if(i===0) {
            const fade=sat((contacts[3]+.028-t)/.04);
            const roll=t*23;
            p.set(7.8*arc*cos(a),3.6*cos(PI*v),5.8*arc*sin(a));
            p.applyAxisAngle(across,roll);
            p.multiplyScalar(fade);
            p.x+=speed*min(t,contacts[3]);
            p.y+=stoneHeight(t)+.48*fade;
            base.copy(ink[j===2||j===3 ? 1 : j===4 ? 2 : 0]);
            pigment=.62+.22*sin(11*u+v*7)+.36*v;
          } else {
            const impact=(i-1)%contacts.length;
            const start=contacts[impact], age=t-start;
            const span=(.115+.075*phase)*(1-impact*.135);
            const f=sat(age/span);
            const angle=tau*variety, radius=(14+22*spread)*f;
            const drop=(1.25+1.95*spread)*sin(PI*f)**.52;
            p.set(speed*start+radius*cos(angle)+11*f+drop*arc*cos(a),
              4*f*(1-f)*(16+21*phase)*(1-impact*.188)+1.42*drop*cos(PI*v),
              radius*sin(angle)+drop*arc*sin(a));
            base.copy(ink[i%3===0 ? 3 : 2]);
            pigment=.48+.72*(1-v);
          }
        }else if(book){
          // A leaf turns about its sewn edge. A diagonal curl reaches
          // the free corner first, carrying the gilt border round the fold.
          const bend=PI*travel+r*life*.84+sin(PI*u)*life*.81;
          p.set(-dir*48*u*cos(bend)+13*r,1+48*life*u*max(0,sin(bend))+i*.39,74*r);
          base.copy(ink[3]);
          if(h===1||h===cols-1||j===1||j===rows-1)base.copy(ink[1]);
          pigment=.71+.22*u;
          p.multiplyScalar(min(1,life*3.1));
        }else if(paper){
          // A single floating pivot and two folding guards. Each interval
          // contains four facets, including the narrow crest of each rib.
          const opening=ease(sat(k/.32))*ease(sat((1-k)/.28));
          const radius=91*v+2;
          const theta=s*(.12+2.21*opening);
          const fold=h%4===0 ? 1 : h%4===2 ? -1 : .36;
          const crease=fold*v*(2.9-1.55*opening);
          const guard=h<2||h>cols-2;
          const heel=guard ? 2.2 : .3;
          const tilt=.2+.38*life;
          const turn=dir*(.57-.97*travel+.084*sin(k*tau*1.6));
          const distance=cos(theta)*radius;
          p.set(sin(theta)*radius,heel+crease+distance*sin(tilt),-distance*cos(tilt));
          p.applyAxisAngle(up,turn);
          p.x+=dir*(travel-.5)*43;
          p.z+=32+12*sin(k*tau-.3);
          p.y+=4+16*life;
          p.multiplyScalar(ease(sat(life*3.1)));
        } else if(rose){
          // A lancet tilts into the light, exposing each coloured pane.
          const phi=(i-3)*.38,w=1.1*life*(1+variety);
          const x=s*18*size*pow(sin(v*PI),.7),z=68*v*size;
          p.set(dir*(z*cos(phi)-x*sin(phi)),1+v*w*12+abs(x)*.34,z*sin(phi)+x*cos(phi));
          if(h===0||h===cols||j===1||j===rows-1)base.copy(ink[2]);
          pigment=.61+.33*sin(v*18+9*k);
        }else if(comb){
          // Contiguous shared-size bases. Cells rise in a wave, open into
          // shadow, then fill from below until the amber meniscus domes.
          const theta=u*tau, radius=cellR[j];
          const [x,row]=cells[i], z=row+(abs(x)%2)*.5;
          // Evaluate the rise at the corner, not the cell center. Adjacent
          // walls therefore meet on the same seam at every stage of growth.
          const seam=24*x+16*cos(theta);
          const grow=ease(sat((t-.001*abs(seam))/.165))*ease(sat((1-t)/.24));
          const wall=(10.5+1.1*sin(seam*.074))*grow;
          const pour=ease(sat((t-.14-.052*(dir*x+2)-.08*variety)/.275));
          const level=i%4===0 ? .14 : .42+.45*variety;
          const liquid=wall*(.17+.79*level*pour);
          const y=j<5 ? wall*cellH[j] : j===5 ? liquid : liquid+pour*grow*level*(j===6?1.3:4.6);
          p.set(24*x+radius*cos(theta),.38+y,z*16*Math.sqrt(3)+radius*sin(theta));
          p.applyAxisAngle(up,.28*dir);
          base.copy(ink[j<2?0:j<4?3:j<5?0:j===6?2:1]);
          const sheen=.5+.5*cos(theta+4*phase+t*7);
          const core=(.16+1.1*level*pour)*(.36+.98*sheen);
          pigment=(j<2?.53:j===2?1:j===3?.57:j===4?.23:j===6?1.21*core:core)*(.62+.38*grow);
        }else if(bubble){
          const radius=(3+variety*6)*size,theta=u*tau;
          p.set((phase-.5)*107+12*sway+radius*sin(theta)*sin(v*PI),
            1+travel*(77+49*variety)+radius*cos(v*PI),(variety-.5)*92+radius*cos(theta)*sin(v*PI));
          pigment=.13+.7*abs(sin(PI*v))**8;
          if(h===2&&j===1)pigment=1.3;
        }else {
          const a=u*tau;
          if(maple){
            // Five tapered lobes about a cupped vein.
            const fan=sin((u*.86+.07)*PI), lobe=pow(.5+.5*cos(5*a),1.85);
            const d=(7+10*lobe)*fan*v*size;
            p.set(sin(a)*d,abs(sin(a)*d)*.28+2*v*v,cos(a)*d+1.8*v);
            pigment=.66+.35*v+.17*cos(5*a);
          }else{
            const width=reed?4:6.6;
            p.set(width*sin(a)*v*size,(1.7*v*v+1.1*sin(a))*size*v,(reed?18:9)*v*(cos(a)-(!reed&&abs(cos(a))>.98?.21:0))*size);
            pigment=.5+.58*v+.18*cos(2*a);
          }
          p.applyAxisAngle(across,2*phase+travel*PI+.26*sway);
          p.applyAxisAngle(up,spin);
          p.x+=dir*((travel-.49)*(reed?96:134)+(spread-.5)*81+19*life*sway);
          p.y+=6+life*(reed?9:34+38*variety);
          p.z+=(variety-.5)*105+sin(phase*8+travel*6)*(reed?28:19);
        }
        position.setXYZ(index,p.x,p.y,p.z);
        color.setXYZ(index++,base.r*pigment,base.g*pigment,base.b*pigment);
      }
    }
    position.needsUpdate=color.needsUpdate=true;
    geometry.computeVertexNormals();
  }
  return {geometry,material,pose,dispose(){geometry.dispose();material.dispose();}};
}
const across=new Vector3(1,0,0),up=new Vector3(0,1,0);

import type { World } from "../worlds";

// The floor already has its own UVs, depth test, grain and shadow receiver.
// Piggyback on those samples instead of compositing light over the cards.
export const rimLights:Record<World,readonly [finish:number,tint:string,speed:number]>={
  tide:   [0,"#68caff",.76], reef:   [0,"#78ecff",1.13], jade:   [0,"#8af4b7",1.34], lido:[0,"#82ffe0",.88],
  maple:  [1,"#ffb655",.72], grove:  [1,"#d6f379",.81],  sakura: [1,"#ffb8d4",.65], hive:[1,"#ffbf61",.93],
  transit:[2,"#b2caff",.38], eclipse:[2,"#ffb27b",.57],  orrery:[2,"#9bdeff",.47],
  clock:  [3,"#fbd691",.82], library:[3,"#fba95e",1.21], dune:   [3,"#ffd88b",.57], paper:[3,"#ffe0a7",.72],
  fen:    [4,"#45ffd9",.98], crypt:  [4,"#70e5cb",.59],  rose:   [4,"#f1a7ff",.48],
  glacier:[5,"#8defff",.74], storm:  [5,"#93c8ff",1.3],  voyage: [5,"#a1dfff",.58],
  forge:  [6,"#ff782b",1.32],
};

// The animated band follows the narrowing banks of the perspective camera.
// It stops short of the inner maker's seal. No extra texture fetches.
export const rimLightShader = `
  float bank = smoothstep(.263,.46,abs(p.x-.5)+.096*(1.-p.y));
  if (uRimPhase>0. && bank>.001) {
    float phase = uRimPhase;
    float tilt = p.x*1.6+p.y*.35;
    float roll = sin(tilt*14. + phase + 1.8*sin(p.y*9.1-.72*phase));
    float curl = cos(p.y*22. + 1.2*roll + phase*1.48);
    float sweep = smoothstep(.05,1.97,roll+curl);
    float light = max(max(diffuseColor.r,diffuseColor.g),diffuseColor.b);
    vec3 tint = uRimTint;
    float glint;
    if(uFinish < .5){
      // Reflected crests separate and overlap over the marble or coral bed.
      float swell = sin(42.*tilt + 3.1*roll + phase*2.4) + sin(74.*p.y + 2.2*curl-phase*1.6);
      float lenses = abs(sin(58.*tilt+2.8*roll+phase*1.9)+cos(56.*p.y+curl-phase*2.));
      float crest = smoothstep(1.06,1.95,swell)+.56*exp(-13.*lenses);
      glint = (.026+light*.25)*crest*(.35+sweep);
      diffuseColor.rgb *= 1.+bank*(.12*roll+.12*curl);
    }else if(uFinish < 1.5){
      // Dappled light on the leaves, lacquer and honeycomb.
      float wind = sin(tilt*32.+curl*1.75+roll*2.6-phase);
      glint = smoothstep(.42,1.94,roll+wind)*(.014+.32*light);
      diffuseColor.rgb *= 1.+bank*(.13*wind+.13*curl);
    }else if(uFinish < 2.5){
      // A veil of lit dust, visible chiefly where a star breaks through.
      glint = sweep*(.014+.56*light);
      diffuseColor.rgb *= 1.+bank*roll*.23;
    }else if(uFinish < 3.5){
      // Grazing reflections along polished gold and the high ridges of sand.
      float ray = smoothstep(.58,1.,cos(tilt*19.+.4*curl+phase));
      glint = (.012 + .28*light)*ray*(.34+.66*sweep);
      diffuseColor.rgb *= 1.+bank*.21*roll;
    }else if(uFinish < 4.5){
      // Further bands of cold light pass under the glass or through the gills.
      tint=mix(tint,tint.brg,.37*(1.+curl));
      glint = sweep*(.015+.34*light);
    }else if(uFinish < 5.5){
      // Glacial facets and rain-wet surfaces catch a passing break in cloud.
      glint = smoothstep(.65,1.8,roll+.84*curl)*(.015+.28*light);
      diffuseColor.rgb *= 1.+bank*(.08*roll+.16*curl);
    }else{
      // Heat travels upwards through the hot material only.
      float hot = smoothstep(.036,.26,diffuseColor.r-diffuseColor.b);
      glint = hot*(.24+.15*sin(41.*p.y+curl*1.8-phase*3.)+.12*roll);
    }
    totalEmissiveRadiance += tint*bank*glint;
  }
`;
